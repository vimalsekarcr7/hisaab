"""Feature router: voice agent.

POST /api/agent/turn      one conversational turn (audio or text) -> spoken reply + actions
GET  /api/agent/examples  "What can I say?" data built from the registered tools
GET  /api/agent/session/{id}  (debug) stored state + turn log

Contract: docs/dev/FEATURE_CONTRACT.md. The brain lives in app/voice_agent.py.
"""
import json
import logging
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .. import agent_tools, audio, auth, db, langdetect, number_words, sarvam, usage, usage_text, voice_agent  # hardening: +usage  # langdetect: +langdetect
from ..config import settings
from ..voice_agent_text import LANG_NAMES, tx

log = logging.getLogger("hisaab.voice_agent.route")
router = APIRouter()

SESSION_TTL = timedelta(minutes=10)     # an unanswered question / confirmation expires after this
_TTS_CACHE: "OrderedDict[tuple, str]" = OrderedDict()
_TTS_MAX = 64


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _tts(text: str, lang: str) -> Optional[str]:
    """Sarvam TTS with a small LRU cache for repeated (fixed) phrases. None -> browser speech."""
    if not text or not settings.sarvam_key_set:
        return None
    text = number_words.speakable(text, lang)       # voice-accuracy: "400" -> "चार सौ" where we can
    key = (text, lang)
    if key in _TTS_CACHE:
        _TTS_CACHE.move_to_end(key)
        return _TTS_CACHE[key]
    try:
        b64 = sarvam.tts(text, lang)
    except (sarvam.SarvamError, sarvam.KeyNotSet) as exc:
        log.warning("agent TTS failed, browser speech will be used: %s", exc)
        return None
    if len(text) <= 160:
        _TTS_CACHE[key] = b64
        while len(_TTS_CACHE) > _TTS_MAX:
            _TTS_CACHE.popitem(last=False)
    return b64


def _load_session(conn, session_id: Optional[str], worker_id: int, lang: str):
    row = None
    if session_id:
        row = conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,)).fetchone()
        if row and row["worker_id"] != worker_id:
            row = None
    if row is None:
        sid = uuid.uuid4().hex
        now = _now()
        conn.execute("INSERT INTO agent_sessions (id, worker_id, language, state, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?)", (sid, worker_id, lang, json.dumps(voice_agent.new_state()), now, now))
        return sid, voice_agent.new_state()
    try:
        st = json.loads(row["state"] or "{}")
    except ValueError:
        st = {}
    st = {**voice_agent.new_state(), **st}
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(row["updated_at"])
        if age > SESSION_TTL:
            st["pending"] = st["task"] = None
    except (ValueError, TypeError):
        pass
    return row["id"], st


def _save_session(conn, sid: str, st: dict, lang: str) -> None:
    conn.execute("UPDATE agent_sessions SET state = ?, language = ?, updated_at = ? WHERE id = ?",
                 (json.dumps(st, ensure_ascii=False, default=str), lang, _now(), sid))


def _log_turn(conn, sid: str, role: str, text: str, tool: Optional[str] = None) -> None:
    conn.insert("INSERT INTO agent_turns (session_id, role, text, tool, at) VALUES (?,?,?,?,?)",
                (sid, role, text or "", tool, _now()))


def _truthy(v) -> bool:  # langdetect:
    return str(v).strip().lower() in ("1", "true", "yes", "on")


async def _read_input(request: Request) -> dict:
    ctype = request.headers.get("content-type", "")
    if "json" in ctype:
        body = await request.json()
        return {"text": body.get("text"), "worker_id": body.get("worker_id"),
                "session_id": body.get("session_id"), "language": body.get("language"),
                "intent": body.get("intent"), "speak": body.get("speak", True), "audio": None,
                "keypad_amount": body.get("keypad_amount"), "auto_detect": _truthy(body.get("auto_detect")),
                "stt": body.get("stt") if isinstance(body.get("stt"), dict) else None,   # voicenav: STT meta of an earlier stt_only call
                "stt_only": False, "filename": None, "content_type": None}
    form = await request.form()
    up = form.get("audio")
    raw = None
    if up is not None and hasattr(up, "read"):
        raw = await up.read()
    return {"text": form.get("text"), "worker_id": form.get("worker_id"),
            "session_id": form.get("session_id"), "language": form.get("language"),
            "intent": form.get("intent"), "speak": str(form.get("speak", "true")).lower() != "false",
            "keypad_amount": form.get("keypad_amount"), "auto_detect": _truthy(form.get("auto_detect")),
            "stt_only": _truthy(form.get("stt_only")), "stt": None,   # voicenav: transcribe only, the client matches buttons first
            "audio": raw or None, "filename": getattr(up, "filename", None) if up is not None else None,
            "content_type": getattr(up, "content_type", None) if up is not None else None}


def _turn(inp: dict) -> dict:
    """The synchronous body of one turn (runs in a worker thread)."""
    t0 = time.perf_counter()
    timings = {}
    with db.get_conn() as conn:
        worker = db.get_worker(conn, inp["worker_id"])
        if not worker:
            raise HTTPException(404, "worker not found")
        lang = inp["language"] if inp["language"] in LANG_NAMES else worker["language"]
        sid, st = _load_session(conn, inp["session_id"], worker["id"], lang)

        transcript = (inp["text"] or "").strip()
        resp = {"session_id": sid, "transcript": "", "reply_lang": lang, "reply_audio_base64": None,
                "pending": None, "ui": {}, "tool_result": None, "tool": None, "source": None,
                "detected_language": None, "language_used": lang}
        forced = inp["intent"] if inp["intent"] in ("yes", "no", "cancel") else None
        low_conf = False

        if inp.get("keypad_amount") not in (None, ""):          # voice-accuracy: amount typed on the keypad
            _log_turn(conn, sid, "worker", "[keypad]")
            try:
                r = voice_agent.process_keypad(conn, worker, st, inp["keypad_amount"], lang)
            except HTTPException:
                raise
            except Exception:
                log.exception("keypad turn failed")
                r = voice_agent.Reply(tx("error", lang), "error", error="internal")
            resp.update(reply_text=r.text, state=r.state, pending=r.pending, ui=r.ui, tool=r.tool,
                        tool_result=r.tool_result, source=r.source)
            if r.error:
                resp["error"] = r.error
            return _finish(conn, sid, st, lang, resp, r.text, inp, t0, timings)

        if inp["audio"] and not transcript:
            if not settings.sarvam_key_set:
                text = tx("need_key", lang)
                resp.update(reply_text=text, state="error", error="key_not_set")
                return _finish(conn, sid, st, lang, resp, text, inp, t0, timings)
            t = time.perf_counter()
            try:
                data, name, mime = audio.to_wav16k(inp["audio"], inp["filename"] or "audio.webm")
                auto = bool(inp.get("auto_detect"))   # langdetect: hint "unknown" and decide the language per turn
                stt = sarvam.stt(data, name, mime, "unknown" if auto else lang)
            except sarvam.SarvamError as exc:
                log.warning("agent STT failed: %s", exc)
                if isinstance(exc, sarvam.SarvamUnavailable):   # hardening: quota / budget / degraded
                    text = usage_text.for_reason(exc.reason, lang)
                    resp.update(reply_text=text, state="error", error="voice_limited", voice_reason=exc.reason)
                    return _finish(conn, sid, st, lang, resp, text, inp, t0, timings)
                text = tx("error", lang)
                resp.update(reply_text=text, state="error", error="stt_failed")
                return _finish(conn, sid, st, lang, resp, text, inp, t0, timings)
            timings["stt_ms"] = int((time.perf_counter() - t) * 1000)
            transcript = stt["transcript"]
            resp["detected_language"] = stt.get("language_code")
            prob = stt.get("language_probability")
            low_conf = isinstance(prob, (int, float)) and prob < 0.6        # voice-accuracy: unsure STT
            if auto:                                                         # langdetect:
                r = langdetect.resolve(lang, stt.get("language_code"), prob, transcript, sticky=st.get("lang_used"))
                resp.update(language_used=r["language_used"], language_probability=prob, language_reason=r["reason"])
                lang = r["language_used"]
                st["lang_used"] = lang
                resp["reply_lang"] = lang
            if inp.get("stt_only") and transcript.strip() and not voice_agent.too_short(transcript):   # voicenav:
                _save_session(conn, sid, st, lang)
                return {**resp, "stt_only": True, "transcript": transcript, "language_probability": prob,
                        "reply_text": "", "state": "done", "key_set": settings.sarvam_key_set}
        elif transcript and isinstance(inp.get("stt"), dict):                # voicenav: the audio was transcribed by the stt_only call
            _m = inp["stt"]
            prob = _m.get("probability")
            resp["detected_language"] = _m.get("language_code")
            low_conf = isinstance(prob, (int, float)) and prob < 0.6
            if inp.get("auto_detect"):
                r = langdetect.resolve(lang, _m.get("language_code"), prob, transcript, sticky=st.get("lang_used"))
                resp.update(language_used=r["language_used"], language_probability=prob, language_reason=r["reason"])
                lang = r["language_used"]
                st["lang_used"] = lang
                resp["reply_lang"] = lang
        resp["transcript"] = transcript

        if (not transcript or voice_agent.too_short(transcript)) and not forced:
            again = voice_agent.reprompt(st, lang)                 # voice-accuracy: ask the open question again
            if again is not None:
                resp.update(reply_text=again.text, state=again.state, pending=again.pending, error="no_speech")
                return _finish(conn, sid, st, lang, resp, again.text, inp, t0, timings)
            if not transcript:
                text = tx("no_speech", lang)
                resp.update(reply_text=text, state="error", error="no_speech")
                return _finish(conn, sid, st, lang, resp, text, inp, t0, timings)

        _log_turn(conn, sid, "worker", transcript or forced)
        t = time.perf_counter()
        try:
            r = voice_agent.process(conn, worker, st, transcript, lang, forced=forced, low_conf=low_conf)
        except HTTPException:
            raise
        except Exception:
            log.exception("agent turn failed")
            r = voice_agent.Reply(tx("error", lang), "error", error="internal")
        timings["understand_ms"] = int((time.perf_counter() - t) * 1000)
        resp.update(reply_text=r.text, state=r.state, pending=r.pending, ui=r.ui, tool=r.tool,
                    tool_result=r.tool_result, source=r.source)
        if r.error:
            resp["error"] = r.error
        return _finish(conn, sid, st, lang, resp, r.text, inp, t0, timings)


def _finish(conn, sid, st, lang, resp, text, inp, t0, timings) -> dict:
    if resp.get("error") != "no_speech":
        st["last_reply"] = text
    if inp.get("speak", True):
        t = time.perf_counter()
        resp["reply_audio_base64"] = _tts(text, lang)
        timings["tts_ms"] = int((time.perf_counter() - t) * 1000)
    _log_turn(conn, sid, "agent", text, resp.get("tool"))
    _save_session(conn, sid, st, lang)
    timings["total_ms"] = int((time.perf_counter() - t0) * 1000)
    resp["timings"] = timings
    resp["key_set"] = settings.sarvam_key_set
    return resp


@router.post("/agent/turn")
async def agent_turn(request: Request):
    inp = await _read_input(request)
    try:
        inp["worker_id"] = int(inp["worker_id"])
    except (TypeError, ValueError):
        raise HTTPException(422, "worker_id is required")
    auth.require_worker_access(request, inp["worker_id"])
    usage.rate_limit(request, "agent", inp["worker_id"], inp["language"] if inp["language"] in usage_text.LIMIT else None)  # hardening:
    if not inp["audio"] and not (inp["text"] or "").strip() and inp["intent"] not in ("yes", "no", "cancel") \
            and inp.get("keypad_amount") in (None, ""):
        raise HTTPException(400, "send audio or text")
    return await run_in_threadpool(_turn, inp)


@router.post("/agent/tts")
async def agent_tts(request: Request):
    """voice-speed: the reply's voice, fetched right after the text is shown (the turn is sent with speak=false).
    Same speakable numbers and phrase cache as the in-turn voice. {audio_base64: null} -> browser speech."""
    try:
        body = await request.json()
        wid = int(body.get("worker_id"))
    except (TypeError, ValueError):
        raise HTTPException(422, "worker_id is required")
    auth.require_worker_access(request, wid)
    text = str(body.get("text") or "")[:600]
    lang = body.get("language") or "hi-IN"
    if not text.strip():
        return {"audio_base64": None}
    t = time.perf_counter()
    b64 = await run_in_threadpool(_tts, text, lang)
    return {"audio_base64": b64, "tts_ms": int((time.perf_counter() - t) * 1000)}


@router.get("/agent/examples")
def agent_examples(language: str = "hi-IN"):
    return {"language": language, "groups": voice_agent.help_examples(language),
            "tools": sorted(agent_tools.TOOLS)}


@router.get("/agent/session/{session_id}")
def agent_session(session_id: str, request: Request):
    with db.get_conn() as conn:
        row = conn.execute("SELECT * FROM agent_sessions WHERE id = ?", (session_id,)).fetchone()
        if not row:
            raise HTTPException(404, "session not found")
        auth.require_worker_access(request, row["worker_id"])
        turns = conn.execute("SELECT role, text, tool, at FROM agent_turns WHERE session_id = ? ORDER BY id",
                             (session_id,)).fetchall()
    return {"id": row["id"], "worker_id": row["worker_id"], "state": json.loads(row["state"] or "{}"),
            "turns": turns}


@router.get("/voice-agent/ping")
def ping():
    return {"module": "voice_agent", "ok": True, "tools": len(agent_tools.TOOLS)}
