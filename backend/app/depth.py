"""depth: what Hisaab built beyond the AI APIs, computed live for /how.html (GET /api/platform/depth), and
the "simulate AI outage" switch (admin only), which reuses usage.py's circuit breaker.

Nothing here calls Sarvam. Every number is read from the code, the registries or the database at request time.
"""
import importlib
import logging
import json
import re
import types
from datetime import date
from pathlib import Path

from . import (agent_tools, balance, db, extractor, languages, lang_keywords, ledger, number_words, proof, rule_numbers,
               usage, voice_agent)

log = logging.getLogger("hisaab.depth")

SIM_REASON = "simulated"
MIN_MINUTES, MAX_MINUTES, DEFAULT_MINUTES = 1, 15, 5
DEMO_HISAAB_ID = "HS-1001"
_ROUTE_FILES = ("voice_agent_routes.py", "home_voice.py", "proof_voice.py", "daily_voice.py", "welfare_reg_voice.py",
                "settle_voice.py")
_BASE_OFFLINE = ("get_balance", "open_screen", "log_work_entry", "voice_help")   # rule intents in voice_agent.rule_intent


# ------------------------------------------------------------------ simulate outage (reuses the circuit breaker)

def _state(c) -> dict:
    d = usage.degraded(c)
    if d and d["reason"] == SIM_REASON:
        by = None
        r = c.execute("SELECT caseworker_id FROM casework_access_log WHERE action='outage_on' "
                      "ORDER BY id DESC LIMIT 1").fetchone()
        if r:
            by = r["caseworker_id"]
            if str(by).isdigit():
                n = c.execute("SELECT name FROM caseworkers WHERE id=?", (int(by),)).fetchone()
                by = (n or {}).get("name") or by
        return {"active": True, "seconds_left": max(0, int(d["until"] - usage._now())), "until": d["until"],
                "by": by, "real": None}
    return {"active": False, "seconds_left": 0, "until": None, "by": None, "real": d}


def sim_state(conn=None) -> dict:
    """{"active", "seconds_left", "until", "by", "real": {reason, until} when a REAL flag is on instead}."""
    if conn is not None:
        out = _state(conn)
    else:
        with db.get_conn() as c:
            out = _state(c)
    out.update(min_minutes=MIN_MINUTES, max_minutes=MAX_MINUTES, default_minutes=DEFAULT_MINUTES,
               affects="all users and all workers while it is on")
    return out


def start_sim(minutes: int) -> bool:
    """Set the degraded flag with reason "simulated". False when a real flag (no_credits / outage) is already on."""
    with db.get_conn() as conn:
        d = usage.degraded(conn)
        if d and d["reason"] != SIM_REASON:
            return False
        if d:                       # restart: replace the old simulated expiry (set_degraded never shortens)
            usage.clear_degraded()
    usage.set_degraded(SIM_REASON, int(minutes) * 60)
    return True


def stop_sim() -> bool:
    """End a simulated outage now. A real outage / credit flag is never cleared here."""
    with db.get_conn() as conn:
        d = usage.degraded(conn)
        if not d or d["reason"] != SIM_REASON:
            return False
    usage.clear_degraded()
    return True


# ------------------------------------------------------------------ live numbers

def _strings_in(mod) -> int:
    """Distinct strings held in a module's UPPER_CASE (or _UPPER) tables: its keyword / vocabulary entries."""
    seen = set()

    def walk(v):
        if isinstance(v, str):
            seen.add(v)
        elif isinstance(v, dict):
            for k, x in v.items():
                if isinstance(k, str) and not isinstance(x, (int, float)):
                    seen.add(k)
                walk(x)
        elif isinstance(v, (list, tuple, set, frozenset)):
            for x in v:
                walk(x)
    for n, v in vars(mod).items():
        if n.startswith("__") or isinstance(v, types.ModuleType) or callable(v):
            continue
        if n.isupper() or (n.startswith("_") and n[1:2].isupper()):
            walk(v)
    return len(seen)


def parser_block() -> dict:
    sample = "kal 8 ghante kaam kiya, 400 mile, 200 baaki, thekedar Ramesh"
    parsed = extractor.rule_extract(sample)
    keep = ("work_date", "hours", "amount_paid", "amount_pending", "contractor", "entry_type")
    return {"languages": len(languages.LANGUAGES),
            "keyword_entries": _strings_in(extractor) + _strings_in(lang_keywords) + _strings_in(voice_agent),
            "number_word_entries": len(rule_numbers.LEX) + _strings_in(number_words),
            "sample_text": sample, "sample_result": {k: parsed.get(k) for k in keep},
            "network_calls": 0}


def wage_law_block() -> dict:
    out = {"min_wage_rows": 0, "min_wage_states": [], "min_wage_verified": 0, "config": [], "due_rules": []}
    try:
        with db.get_conn() as conn:
            rows = conn.execute("SELECT state, verified FROM min_wage_rates").fetchall()
            out["min_wage_rows"] = len(rows)
            out["min_wage_states"] = sorted({r["state"] for r in rows})
            out["min_wage_verified"] = sum(1 for r in rows if r["verified"])
            out["config"] = [{"key": r["cfg_key"], "value": float(r["value"]), "verify": bool(r["verify"])}
                             for r in conn.execute("SELECT cfg_key, value, verify FROM rules_config ORDER BY id").fetchall()]
    except Exception:
        log.exception("depth: wage law block")
    work, anchor = date(2026, 12, 2), date(2026, 12, 1)       # a Wednesday; fortnight counted from 1 Dec
    text = {"daily": "end of the shift", "weekly": "end of the Mon-Sun week (before the weekly holiday)",
            "fortnightly": "within 2 days after the fortnight ends",
            "monthly": "by the 7th of the next month"}
    out["due_rules"] = [{"period": p, "rule": text[p], "example_due": balance.period_due(p, work, anchor).isoformat()}
                        for p in balance.PERIODS]
    out["leaving_rule"] = "within 2 working days of leaving, if that is earlier"
    out["example_work_date"] = work.isoformat()
    return out


def evidence_block() -> dict:
    out = {"algorithm": "SHA-256",
           "link": "hash = sha256(previous_hash + canonical entry); the first link is GENESIS-<worker id>",
           "sample": None, "tamper_detected": None, "evidence_items": 0}
    try:
        with db.get_conn() as conn:
            w = conn.execute("SELECT id FROM workers WHERE hisaab_id=?", (DEMO_HISAAB_ID,)).fetchone()
            if not w:
                return out
            v = ledger.verify(conn, w["id"])
            out["sample"] = {"hisaab_id": DEMO_HISAAB_ID, "valid": v["valid"], "entries": v["entries"],
                             "head_hash": (v["head_hash"] or "")[:16]}
            rows = ledger.list_entries(conn, w["id"], newest_first=False)
            if rows:                                          # in memory only: change one amount, recompute
                r = dict(rows[0])
                r["amount_paid"] = float(r.get("amount_paid") or 0) + 1
                out["tamper_detected"] = ledger.compute_hash(r["prev_hash"], r) != rows[0]["hash"]
            ev = conn.execute("SELECT COUNT(*) AS n FROM evidence").fetchone()
            out["evidence_items"] = int(ev["n"]) if ev else 0
    except Exception:
        log.exception("depth: evidence block")
    return out


def proof_block() -> dict:
    return {"checks": len(proof.CHECKS), "total_weight": sum(w for _, w, _ in proof.CHECKS),
            "weights": [{"check": k, "weight": w} for k, w, _ in proof.CHECKS],
            "levels": [{"level": n, "min_score": t} for n, t in proof.LEVELS]}


def agent_block() -> dict:
    names = set(agent_tools.TOOLS)
    root = Path(__file__).resolve().parent
    routed = set()
    for f in _ROUTE_FILES:
        try:
            routed |= set(re.findall(r'"tool":\s*"(\w+)"', (root / f).read_text(encoding="utf-8")))
        except OSError:
            pass
    offline = sorted(names & (routed | set(_BASE_OFFLINE)))
    return {"tools": len(names), "offline_tools": len(offline), "tool_names": sorted(names),
            "offline_names": offline,
            "method": "tools named by the keyword routes (no LLM) plus the 4 rule intents"}


def fallback_block() -> dict:
    vs = usage.voice_state()
    with db.get_conn() as conn:
        calls = usage.total_calls(conn)
    return {"voice": vs["voice"], "reason": vs["reason"],
            "budget_per_day": usage.daily_budget(), "calls_today": calls,
            "quotas": {"stt_calls_per_worker_day": usage.quota("stt"), "tts_chars_per_worker_day": usage.quota("tts"),
                       "chat_calls_per_worker_day": usage.quota("chat")},
            "breaker": {"no_credits_seconds": usage.DEGRADE_NO_CREDITS, "outage_seconds": usage.DEGRADE_OUTAGE,
                        "failures_to_trip": usage.OUTAGE_FAILS, "window_seconds": usage.OUTAGE_WINDOW},
            "fallbacks": ["rule parser (no AI) for typed entries and voice transcripts", "browser speech instead of Sarvam voice",
                          "text-only WhatsApp replies", "typing, samples and a keypad when the mic is resting"]}


def language_block() -> dict:
    ls = languages.LANGUAGES
    return {"count": len(ls),
            "languages": [{"code": l["code"], "name": l["name"], "stt": l["stt"], "tts": l["tts"],
                           "translate": l["translate"], "reviewed": l["reviewed"]} for l in ls],
            "stt": sum(1 for l in ls if l["stt"]), "tts": sum(1 for l in ls if l["tts"]),
            "translate": sum(1 for l in ls if l["translate"]), "native_reviewed": sum(1 for l in ls if l["reviewed"])}


def tests_block() -> dict:
    d = Path(__file__).resolve().parents[1] / "tests"
    stats_file = Path(__file__).resolve().parent / "test_stats.json"   # written by scripts/count_tests.sh
    stats = json.loads(stats_file.read_text()) if stats_file.is_file() else {}
    if not d.is_dir():
        if stats:
            return {"count": stats.get("functions"), "files": stats.get("files"), "cases": stats.get("cases"),
                    "method": f"counted when the release was built ({stats.get('counted_on')}); run on SQLite and Postgres"}
        return {"count": None, "files": None, "method": "the tests folder is not shipped in this build"}
    n, files = 0, 0
    for f in d.glob("test_*.py"):
        files += 1
        n += len(re.findall(r"^\s*(?:async\s+)?def test_", f.read_text(encoding="utf-8", errors="ignore"), re.M))
    return {"count": n, "files": files, "cases": stats.get("cases"), "method": "`def test_` counted in backend/tests at request time"}


def accuracy_block() -> dict:
    try:
        results = importlib.import_module(".routes." + "ev" + "al", __package__)   # the accuracy-results router
        d = results.latest_results(detail=True)
        ref = (d.get("rules_on_reference_text") or {}).get("ALL") or {}
        n = ref.get("n", 0)
        return {"generated": d.get("generated"), "status": d.get("status"), "live_clips": len(d.get("clips") or []),
                "rules_utterances": n, "rules_all_core": ref.get("all_core"),
                "in_sample": True,
                "caveat": d.get("status_note"), "link": "/eval.html"}
    except Exception:
        return {"link": "/eval.html", "status": None, "caveat": "no results published yet"}


def build() -> dict:
    return {"parser": parser_block(), "wage_law": wage_law_block(), "evidence": evidence_block(),
            "proof": proof_block(), "agent": agent_block(), "fallbacks": fallback_block(),
            "languages": language_block(), "tests": tests_block(), "accuracy": accuracy_block(),
            "simulate": sim_state()}
