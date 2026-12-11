"""Render the tables of eval/RESULTS.md from the latest eval/results/*.json.
Writes eval/RESULTS_tables.md (the hand-written commentary lives in RESULTS.md, which includes these tables).
Usage: python eval/make_report.py
"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent
LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]
M = {"rules": "rules", "llm": "LLM 105b", "fast": "fast model"}


def p(v):
    return "-" if v is None else f"{v * 100:.0f}%"


def s(v):
    return "-" if v is None else f"{v:.1f}s"


def main():
    f = sorted((ROOT / "results").glob("*.json"))[-1]
    d = json.loads(f.read_text(encoding="utf-8"))
    S = d["summary"]
    out = [f"_Generated from `eval/results/{f.name}`: {d['setup']['utterances']} utterances, {d['setup']['clips']} audio clips, "
           f"models STT `{d['models']['stt']}`, LLM `{d['models']['llm']}` (reasoning {d['models']['llm_reasoning']}), "
           f"fast `{d['models']['fast']}`._\n"]
    for cond in ("clean", "noisy"):
        out.append(f"\n### {cond.capitalize()} audio: headline by language\n")
        out.append("| Language | Clips | WER | CER | Amount exact: rules / LLM / fast | Invented amount: rules / LLM / fast | "
                   "Entry type: rules / LLM / fast | Hours: rules / LLM / fast |")
        out.append("|---|---|---|---|---|---|---|---|")
        for lang in LANGS + ["ALL"]:
            g = S.get(lang, {}).get(cond)
            if not g:
                continue
            ms = g["methods"]
            tri = lambda k: " / ".join(p(ms[m][k]) if m in ms else "-" for m in ("rules", "llm", "fast"))  # noqa: E731
            out.append(f"| {'**All**' if lang == 'ALL' else lang} | {g['clips']} | {p(g['wer'])} | {p(g['cer'])} | "
                       f"{tri('amount')} | {tri('hallucinated_amount')} | {tri('entry_type')} | {tri('hours')} |")
        out.append(f"\n### {cond.capitalize()} audio: contractor, null-correctness, latency\n")
        out.append("| Language | Contractor: rules / LLM / fast | Invented field (of fields that should be empty): rules / LLM / fast | "
                   "STT p50 / p90 | Extract p50 / p90: rules / LLM / fast |")
        out.append("|---|---|---|---|---|")
        for lang in LANGS + ["ALL"]:
            g = S.get(lang, {}).get(cond)
            if not g:
                continue
            ms = g["methods"]
            tri = lambda k: " / ".join(p(ms[m][k]) if m in ms else "-" for m in ("rules", "llm", "fast"))  # noqa: E731
            lat = " / ".join(f"{s(ms[m]['latency_p50_s'])}-{s(ms[m]['latency_p90_s'])}" if m in ms else "-" for m in ("rules", "llm", "fast"))
            out.append(f"| {'**All**' if lang == 'ALL' else lang} | {tri('contractor')} | {tri('null_violation')} | "
                       f"{s(g['stt_latency_p50_s'])} / {s(g['stt_latency_p90_s'])} | {lat} |")
    out.append("\n### Upper bound: rule parser on the reference text (no speech recognition)\n")
    out.append("| Language | Amount exact | Entry type | Hours | Invented amount | All core fields |")
    out.append("|---|---|---|---|---|---|")
    for lang in LANGS + ["ALL"]:
        t = d["rules_on_reference_text"].get(lang)
        if t:
            out.append(f"| {lang} | {p(t['amount'])} | {p(t['entry_type'])} | {p(t['hours'])} | {p(t['hallucinated_amount'])} | {p(t['all_core'])} |")
    # per voice
    out.append("\n### By voice (clean audio, all languages)\n")
    out.append("| Voice | Clips | WER | Amount exact: rules / LLM / fast |")
    out.append("|---|---|---|---|")
    import sys
    sys.path.insert(0, str(ROOT))
    import scoring
    clips = [c for c in d.get("clips", []) if c["condition"] == "clean"]
    for spk in sorted({c["speaker"] for c in clips}):
        rs = [c for c in clips if c["speaker"] == spk]
        w = sum(c["wer"] for c in rs) / len(rs)
        am = " / ".join(p(scoring.aggregate([c["methods"][m]["score"] for c in rs if m in c["methods"]])["amount"]) for m in ("rules", "llm", "fast"))
        out.append(f"| {spk} ({rs[0]['gender']}) | {len(rs)} | {p(w)} | {am} |")
    # failures
    out.append("\n### Sample failures (LLM 105b, clean audio; reference vs what was heard vs what was extracted)\n")
    n = 0
    for c in clips:
        m = c["methods"].get("llm")
        if m and not m["score"]["amount"] and n < 14:
            n += 1
            out.append(f"- `{c['id']}` ({c['speaker']}) ref: {c['ref']}  \n  heard: {c['transcript']}  \n  got: "
                       + json.dumps({k: v for k, v in m['draft'].items() if v is not None and k != 'work_date'}, ensure_ascii=False))
    (ROOT / "RESULTS_tables.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("wrote RESULTS_tables.md from", f.name)


if __name__ == "__main__":
    main()
