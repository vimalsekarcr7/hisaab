"""Run the real Hisaab pipeline over the synthetic gold audio and score it.

  audio -> Sarvam STT (same settings as POST /api/transcribe: ffmpeg 16 kHz wav, saaras:v4, UI language)
        -> extraction three ways: (a) rule parser, (b) default LLM (settings.llm_model),
           (c) the voice agent's fast model (settings.agent_model, reasoning off)
  (+ the rule parser on the reference text itself, as an STT-free upper bound)

Run inside the app image with SARVAM_API_KEY in the environment, eval/ mounted at /app/eval:
    python /app/eval/run_eval.py [--langs hi-IN,en-IN] [--limit N] [--max-calls 2500] [--dry]

STT results and LLM drafts are cached on disk (eval/cache, keyed by audio sha256 / transcript hash),
so reruns only pay for what changed. All Sarvam calls go through one rate limiter (~100/min).
"""
import argparse
import hashlib
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from common import (AUDIO_DIR, COUNTER, RESULTS_DIR, RateLimiter, cache_get, cache_put, sha256_text)
import scoring
from app import audio, extractor, sarvam
from app.config import settings

LIMIT = RateLimiter(per_min=100)
_tl = threading.local()
MAX_CALLS = 2500
_orig_post = sarvam._post


def _counted_post(path, **kw):
    """Rate-limit + count + retry every Sarvam call made by the app's own code."""
    for attempt in range(4):
        if sum(COUNTER.n.values()) >= MAX_CALLS:
            raise RuntimeError("call budget exhausted")
        t0 = time.monotonic()
        LIMIT.wait()
        _tl.waited = getattr(_tl, "waited", 0.0) + (time.monotonic() - t0)
        COUNTER.add(path)
        try:
            return _orig_post(path, **kw)
        except sarvam.SarvamError as exc:
            if ("429" in str(exc) or "(5" in str(exc) or "reach" in str(exc)) and attempt < 3:
                time.sleep(4 + attempt * 6)
                _tl.waited = getattr(_tl, "waited", 0.0) + 4 + attempt * 6
                continue
            raise


sarvam._post = _counted_post


def timed(fn, *a, **k):
    """Return (result_or_exc, seconds excluding rate-limiter waits)."""
    _tl.waited = 0.0
    t0 = time.monotonic()
    try:
        res = fn(*a, **k)
    except Exception as exc:  # noqa: BLE001
        res = exc
    return res, max(time.monotonic() - t0 - _tl.waited, 0.0)


# ------------------------------------------------------------------ stages

def do_stt(clip, lang):
    raw = (AUDIO_DIR / clip["file"]).read_bytes()
    key = clip["sha256"] + "_" + lang
    hit = cache_get("stt", key)
    if hit:
        return hit
    data, name, mime = audio.to_wav16k(raw, "audio.wav")        # exactly what /api/transcribe does
    res, secs = timed(sarvam.stt, data, name, mime, lang)
    if isinstance(res, Exception):
        return {"transcript": "", "error": str(res)[:200], "seconds": secs}
    out = {"transcript": res["transcript"], "language_code": res["language_code"], "seconds": secs}
    cache_put("stt", key, out)
    return out


_PROMPT_SHA = hashlib.sha256(extractor.SYSTEM_PROMPT.encode()).hexdigest()[:10]


def do_llm(kind, transcript, lang):
    model = settings.llm_model if kind == "llm" else settings.agent_model
    key = sha256_text("|".join([kind, model, settings.llm_reasoning if kind == "llm" else settings.agent_reasoning,
                                _PROMPT_SHA, lang, transcript]))
    hit = cache_get("llm", key)
    if hit:
        return hit
    today = scoring.EVAL_TODAY

    def call():
        if kind == "fast":
            with sarvam.chat_override(model=settings.agent_model, reasoning=settings.agent_reasoning):
                return extractor.llm_extract(transcript, lang, today)
        return extractor.llm_extract(transcript, lang, today)

    res, secs = timed(call)
    if isinstance(res, Exception):
        out = {"draft": None, "error": f"{type(res).__name__}: {str(res)[:160]}", "seconds": secs}
    else:
        res["work_date"] = res.get("work_date") or today.isoformat()
        out = {"draft": res, "seconds": secs}
        cache_put("llm", key, out)      # failures are not cached: they get retried next run
    return out


def do_rules(transcript):
    res, secs = timed(lambda: extractor.Draft(**extractor.rule_extract(transcript, scoring.EVAL_TODAY)).model_dump())
    return res, secs


KEEP = ("entry_type", "hours", "start_time", "end_time", "amount_paid", "amount_pending", "advance", "amount",
        "contractor", "site", "work_date")


def slim(d):
    return {k: d.get(k) for k in KEEP} if d else None


def run_clip(item):
    row, clip = item
    lang = row["lang"]
    stt = do_stt(clip, lang)
    tr = stt.get("transcript", "")
    rec = {"id": row["id"], "lang": lang, "speaker": clip["speaker"], "gender": clip["gender"],
           "condition": clip["condition"], "ref": row["text"], "transcript": tr,
           "wer": round(scoring.wer(row["text"], tr), 4), "cer": round(scoring.cer(row["text"], tr), 4),
           "stt_s": round(stt.get("seconds", 0), 3), "stt_error": stt.get("error"), "methods": {}}
    # rules on the transcript
    d, secs = do_rules(tr)
    rec["methods"]["rules"] = {"draft": slim(d), "score": scoring.score(row["expect"], d), "seconds": round(secs, 5)}
    if tr:
        for kind in ("llm", "fast"):
            out = do_llm(kind, tr, lang)
            fallback = out["draft"] is None
            d = out["draft"] or extractor.Draft(**extractor.rule_extract(tr, scoring.EVAL_TODAY)).model_dump()
            rec["methods"][kind] = {"draft": slim(d), "score": scoring.score(row["expect"], d),
                                    "seconds": round(out.get("seconds", 0), 3), "fallback_to_rules": fallback,
                                    "error": out.get("error")}
    return rec


# ------------------------------------------------------------------ aggregation

def pct(vals, p):
    vals = sorted(vals)
    if not vals:
        return None
    i = min(len(vals) - 1, max(0, int(round(p / 100 * (len(vals) - 1)))))
    return round(vals[i], 3)


def summarise(recs):
    out = {}
    groups = {}
    for r in recs:
        for key in ((r["lang"], r["condition"]), ("ALL", r["condition"]), (r["lang"], "all"), ("ALL", "all")):
            groups.setdefault(key, []).append(r)
    for (lang, cond), rs in groups.items():
        g = {"clips": len(rs), "wer": round(statistics.mean(r["wer"] for r in rs), 4),
             "cer": round(statistics.mean(r["cer"] for r in rs), 4), "methods": {}}
        for m in ("rules", "llm", "fast"):
            ms = [r["methods"][m] for r in rs if m in r["methods"]]
            if not ms:
                continue
            a = scoring.aggregate([x["score"] for x in ms])
            a["fallback_rate"] = round(sum(bool(x.get("fallback_to_rules")) for x in ms) / len(ms), 4)
            a["latency_p50_s"] = pct([x["seconds"] for x in ms], 50)
            a["latency_p90_s"] = pct([x["seconds"] for x in ms], 90)
            g["methods"][m] = a
        g["stt_latency_p50_s"] = pct([r["stt_s"] for r in rs if r["stt_s"]], 50)
        g["stt_latency_p90_s"] = pct([r["stt_s"] for r in rs if r["stt_s"]], 90)
        out.setdefault(lang, {})[cond] = g
    return out


def main():
    global MAX_CALLS
    ap = argparse.ArgumentParser()
    ap.add_argument("--langs", default=",".join(scoring.LANGS))
    ap.add_argument("--limit", type=int, default=0, help="max utterances per language")
    ap.add_argument("--max-calls", type=int, default=2500)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--threads", type=int, default=6)
    a = ap.parse_args()
    MAX_CALLS = a.max_calls
    if not settings.sarvam_key_set:
        sys.exit("SARVAM_API_KEY not set")
    langs = a.langs.split(",")
    gold = {r["id"]: r for r in scoring.load_goldset(langs)}
    manifest = json.loads((AUDIO_DIR / "manifest.json").read_text(encoding="utf-8"))
    items = []
    per_lang = {}
    for clip in manifest:
        if clip["id"] not in gold:
            continue
        per_lang[clip["lang"]] = per_lang.get(clip["lang"], set())
        if a.limit and clip["id"] not in per_lang[clip["lang"]] and len(per_lang[clip["lang"]]) >= a.limit:
            continue
        per_lang[clip["lang"]].add(clip["id"])
        items.append((gold[clip["id"]], clip))
    # budget estimate (uncached calls only)
    new_stt = sum(1 for _, c in items if not cache_get("stt", c["sha256"] + "_" + c["lang"]))
    print(f"clips={len(items)} (utterances={len(per_lang and set().union(*per_lang.values()))}); "
          f"uncached STT calls <= {new_stt}; LLM calls <= {2 * len(items)} (default + fast model), "
          f"minus cache hits; budget {MAX_CALLS}")
    if a.dry:
        return
    t0 = time.time()
    recs = []
    with ThreadPoolExecutor(a.threads) as ex:
        for i, rec in enumerate(ex.map(run_clip, items), 1):
            recs.append(rec)
            if i % 25 == 0:
                print(f"  {i}/{len(items)} done, {sum(COUNTER.n.values())} sarvam calls, {time.time() - t0:.0f}s", flush=True)
    # STT-free upper bound: rule parser on the reference text
    text_rows = []
    for row in gold.values():
        d, _ = do_rules(row["text"])
        text_rows.append({"lang": row["lang"], "score": scoring.score(row["expect"], d)})
    text_summary = {}
    for lang in langs + ["ALL"]:
        sc = [t["score"] for t in text_rows if lang == "ALL" or t["lang"] == lang]
        text_summary[lang] = scoring.aggregate(sc)
    recs.sort(key=lambda r: (r["lang"], r["id"], r["speaker"], r["condition"]))
    result = {
        "generated": date.today().isoformat(),
        "models": {"stt": settings.stt_model, "tts": settings.tts_model, "llm": settings.llm_model,
                   "llm_reasoning": settings.llm_reasoning, "fast": settings.agent_model,
                   "fast_reasoning": settings.agent_reasoning},
        "setup": {"utterances": len(gold), "clips": len(recs), "speakers": sorted({r["speaker"] for r in recs}),
                  "conditions": sorted({r["condition"] for r in recs}),
                  "eval_today": scoring.EVAL_TODAY.isoformat(),
                  "noise": "noisy = 8 kHz telephone band (300-3400 Hz) + pink noise (~10-15 dB SNR), shubh voice only",
                  "synthetic": True},
        "sarvam_calls_this_run": dict(COUNTER.n),
        "summary": summarise(recs),
        "rules_on_reference_text": text_summary,
        "clips": recs,
    }
    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"{date.today().isoformat()}.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", out, "| calls this run:", sum(COUNTER.n.values()), dict(COUNTER.n))


if __name__ == "__main__":
    main()
