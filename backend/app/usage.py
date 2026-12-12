"""hardening: Sarvam usage metering, per-worker quotas, global daily budget, credit/outage circuit
breaker and DB-backed rate limits (shared across instances; SQLite + Postgres).

Everything here FAILS OPEN on a database error: protection must never take the app down.

sarvam.py calls `preflight()` before every Sarvam request, `record()` after it and `note_failure()`
when it fails. Routes call `rate_limit()` for public / costly endpoints.
"""
import contextvars
import hashlib
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request

from . import db, usage_text
from .config import _get

log = logging.getLogger("hisaab.usage")

IST = timezone(timedelta(hours=5, minutes=30))
KINDS = ("stt", "tts", "chat", "translate")
STATE_KEY = "sarvam"
DEGRADE_NO_CREDITS = 15 * 60       # HTTP 402
DEGRADE_OUTAGE = 2 * 60            # repeated 5xx / timeouts
OUTAGE_FAILS = 3                   # failures within OUTAGE_WINDOW seconds -> degraded
OUTAGE_WINDOW = 60

RATE_LIMITS_ENABLED = True         # tests switch this off globally and on for their own cases

_worker: contextvars.ContextVar = contextvars.ContextVar("usage_worker", default=None)


def _now() -> float:               # tests monkeypatch this to move the clock
    return time.time()


def today() -> str:
    return datetime.fromtimestamp(_now(), IST).date().isoformat()


def _int(name: str, default: int) -> int:
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default


# ------------------------------------------------------------------ limits (env, read lazily)

def quota(kind: str) -> int:
    return {"stt": _int("VOICE_TURNS_PER_WORKER_DAY", 80),
            "tts": _int("TTS_CHARS_PER_WORKER_DAY", 20000),
            "chat": _int("CHAT_CALLS_PER_WORKER_DAY", 120)}.get(kind, 0)


def daily_budget() -> int:
    return _int("SARVAM_DAILY_CALL_BUDGET", 3000)


# per-minute defaults: (per IP, per worker). IP limits are generous because a whole camp or a
# stage-demo audience can share one NAT address. Override with RATE_LIMIT_<NAME>_IP / _WORKER.
RATE_DEFAULTS = {"transcribe": (120, 20), "tts": (200, 40), "agent": (150, 30), "extract": (150, 30),
                 "witness": (60, 0), "register": (30, 0)}


# ------------------------------------------------------------------ worker context

def set_worker(worker_id) -> None:
    try:
        _worker.set(int(worker_id) if worker_id is not None else None)
    except (TypeError, ValueError):
        pass


def current_worker() -> Optional[int]:
    return _worker.get()


# ------------------------------------------------------------------ metering

def record(kind: str, worker_id: Optional[int], calls: int = 1, units: int = 0) -> None:
    try:
        with db.get_conn() as conn:
            conn.execute(
                "INSERT INTO sarvam_usage (day, kind, worker_id, calls, units) VALUES (?,?,?,?,?) "
                "ON CONFLICT (day, kind, worker_id) DO UPDATE SET "
                "calls = sarvam_usage.calls + excluded.calls, units = sarvam_usage.units + excluded.units",
                (today(), kind, worker_id or 0, calls, max(0, int(units))))
    except Exception:
        log.exception("usage record failed (ignored)")


def total_calls(conn) -> int:
    r = conn.execute("SELECT COALESCE(SUM(calls),0) AS n FROM sarvam_usage WHERE day=?", (today(),)).fetchone()
    return int(r["n"] or 0)


def worker_usage(conn, worker_id: int) -> dict:
    rows = conn.execute("SELECT kind, calls, units FROM sarvam_usage WHERE day=? AND worker_id=?",
                        (today(), worker_id)).fetchall()
    return {r["kind"]: {"calls": int(r["calls"]), "units": int(r["units"])} for r in rows}


# ------------------------------------------------------------------ circuit breaker

def degraded(conn) -> Optional[dict]:
    """The active degraded flag {"reason","until"} or None (expired flags are ignored)."""
    r = conn.execute("SELECT reason, until_ts FROM sarvam_state WHERE key=?", (STATE_KEY,)).fetchone()
    if r and int(r["until_ts"]) > _now():
        return {"reason": r["reason"], "until": int(r["until_ts"])}
    return None


def set_degraded(reason: str, seconds: int) -> None:
    try:
        until = int(_now() + seconds)
        with db.get_conn() as conn:
            cur = degraded(conn)
            if cur and cur["until"] > until:       # never shorten a longer active flag (no_credits wins)
                return
            conn.execute(
                "INSERT INTO sarvam_state (key, reason, until_ts, updated_at) VALUES (?,?,?,?) "
                "ON CONFLICT (key) DO UPDATE SET reason = excluded.reason, until_ts = excluded.until_ts, "
                "updated_at = excluded.updated_at",
                (STATE_KEY, reason, until, datetime.fromtimestamp(_now(), timezone.utc).isoformat()))
        log.warning("Sarvam marked degraded (%s) for %ss: app uses fallbacks", reason, seconds)
    except Exception:
        log.exception("set_degraded failed (ignored)")


def clear_degraded() -> None:
    try:
        with db.get_conn() as conn:
            conn.execute("DELETE FROM sarvam_state WHERE key=?", (STATE_KEY,))
    except Exception:
        log.exception("clear_degraded failed (ignored)")


def note_failure(status: Optional[int]) -> None:
    """Called by sarvam.py when a request failed. 402 -> degraded 15 min; repeated 5xx / timeouts
    / 429 (status None = network or timeout) -> degraded 2 min."""
    if status == 402:
        set_degraded("no_credits", DEGRADE_NO_CREDITS)
        return
    if status is not None and 400 <= status < 500 and status != 429:
        return                                     # our bad request, not an outage
    try:
        n = _bump("sarvam_fail", OUTAGE_WINDOW)
        if n >= OUTAGE_FAILS:
            set_degraded("outage", DEGRADE_OUTAGE)
    except Exception:
        log.exception("note_failure failed (ignored)")


def preflight(kind: str, worker_id: Optional[int]) -> Optional[str]:
    """None when the call may go ahead, else the reason: degraded | over_budget | quota_<kind>."""
    try:
        with db.get_conn() as conn:
            if degraded(conn):
                return "degraded"
            if total_calls(conn) >= daily_budget():
                return "over_budget"
            if worker_id and kind in ("stt", "tts", "chat"):
                u = worker_usage(conn, worker_id).get(kind, {"calls": 0, "units": 0})
                used = u["units"] if kind == "tts" else u["calls"]
                from . import sandbox  # sandbox: lower STT / LLM quota for sandbox workers
                if used >= sandbox.quota_cap(conn, worker_id, kind, quota(kind)):  # sandbox:
                    return "quota_" + kind
    except Exception:
        log.exception("usage preflight failed (allowing the call)")
    return None


def voice_state() -> dict:
    """{"voice": "ok"|"degraded"|"over_budget", "reason", "until"} for health / info / dashboard."""
    try:
        with db.get_conn() as conn:
            d = degraded(conn)
            if d:
                return {"voice": "degraded", "reason": d["reason"], "until": d["until"]}
            if total_calls(conn) >= daily_budget():
                return {"voice": "over_budget", "reason": "daily_budget", "until": None}
    except Exception:
        log.exception("voice_state failed")
    return {"voice": "ok", "reason": None, "until": None}


def voice_flag() -> str:
    return voice_state()["voice"]


# ------------------------------------------------------------------ rate limiting

def _bump(bucket: str, window: int) -> int:
    """Increment the fixed-window counter of `bucket` and return its new count (atomic UPSERT)."""
    start = int(_now() // window) * window
    with db.get_conn() as conn:
        conn.execute("INSERT INTO rate_limits (bucket, window_start, count) VALUES (?,?,1) "
                     "ON CONFLICT (bucket, window_start) DO UPDATE SET count = rate_limits.count + 1",
                     (bucket, start))
        n = conn.execute("SELECT count FROM rate_limits WHERE bucket=? AND window_start=?",
                         (bucket, start)).fetchone()["count"]
        if int(_now()) % 50 == 0:                  # opportunistic cleanup of old windows
            conn.execute("DELETE FROM rate_limits WHERE window_start < ?", (int(_now()) - 3600,))
    return int(n)


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    ip = fwd.split(",")[0].strip() if fwd else ""
    return ip or (request.client.host if request.client else "unknown")


def _ip_key(ip: str) -> str:
    salt = _get("RATE_LIMIT_SALT", "hisaab")
    return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()[:16]


def _limit(name: str, which: int) -> int:
    d = RATE_DEFAULTS[name][which]
    return _int(f"RATE_LIMIT_{name.upper()}_{'WORKER' if which else 'IP'}", d)


def _worker_lang(worker_id) -> str:
    try:
        with db.get_conn() as conn:
            w = db.get_worker(conn, worker_id)
            return (w or {}).get("language") or "hi-IN"
    except Exception:
        return "hi-IN"


def rate_limit(request: Request, name: str, worker_id: Optional[int] = None, lang: Optional[str] = None) -> None:
    """Per-minute limits per client IP and per worker. Raises 429 {error:"rate_limited", retry_after}."""
    if not RATE_LIMITS_ENABLED:
        return
    try:
        window = 60
        retry = window - int(_now() % window) or 1
        over = False
        ip_lim = _limit(name, 0)
        if ip_lim and _bump(f"{name}:ip:{_ip_key(client_ip(request))}", window) > ip_lim:
            over = True
        w_lim = _limit(name, 1)
        if worker_id and w_lim and _bump(f"{name}:w:{worker_id}", window) > w_lim:
            over = True
    except Exception:
        log.exception("rate limit check failed (allowing)")
        return
    if over:
        lang = lang or (_worker_lang(worker_id) if worker_id else "hi-IN")
        raise HTTPException(429, {"error": "rate_limited", "retry_after": retry,
                                  "message": usage_text.rate_msg(lang)})


# ------------------------------------------------------------------ admin report

def mask(worker_id: int, name: str = "") -> str:
    first = (name or "").strip()[:1]
    return f"{first}*** #{worker_id}" if first else f"#{worker_id}"


def report() -> dict:
    """Everything the dashboard card needs. No secrets, workers masked."""
    with db.get_conn() as conn:
        day = today()
        by_kind = {k: {"calls": 0, "units": 0} for k in KINDS}
        for r in conn.execute("SELECT kind, SUM(calls) AS c, SUM(units) AS u FROM sarvam_usage "
                              "WHERE day=? GROUP BY kind", (day,)).fetchall():
            by_kind[r["kind"]] = {"calls": int(r["c"] or 0), "units": int(r["u"] or 0)}
        top = conn.execute(
            "SELECT u.worker_id AS worker_id, SUM(u.calls) AS c, w.name AS name FROM sarvam_usage u "
            "LEFT JOIN workers w ON w.id = u.worker_id WHERE u.day=? AND u.worker_id > 0 "
            "GROUP BY u.worker_id, w.name ORDER BY c DESC LIMIT 5", (day,)).fetchall()
        total = total_calls(conn)
        budget = daily_budget()
        d = degraded(conn)
    vs = voice_state()
    return {"day": day, "voice": vs["voice"], "degraded_reason": (d or {}).get("reason"),
            "degraded_until": (d or {}).get("until"), "credits_exhausted": bool(d and d["reason"] == "no_credits"),
            "calls_by_kind": by_kind, "total_calls": total, "budget": budget,
            "budget_used_pct": round(100.0 * total / budget, 1) if budget else 0.0,
            "top_workers": [{"worker": mask(r["worker_id"], r["name"]), "calls": int(r["c"])} for r in top],
            "quotas": {"stt_calls": quota("stt"), "tts_chars": quota("tts"), "chat_calls": quota("chat")}}


def reset_worker_today(conn, worker_id: int) -> None:
    """demo reset: clear this worker's counters for today (never anyone else's)."""
    conn.execute("DELETE FROM sarvam_usage WHERE day=? AND worker_id=?", (today(), worker_id))
    conn.execute("DELETE FROM rate_limits WHERE bucket=?", (f"agent:w:{worker_id}",))
    for n in ("transcribe", "tts", "extract"):
        conn.execute("DELETE FROM rate_limits WHERE bucket=?", (f"{n}:w:{worker_id}",))
