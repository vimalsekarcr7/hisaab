"""WhatsApp channel for Hisaab (Meta WhatsApp Cloud API). See docs/dev/WHATSAPP.md.

A worker sends voice notes / text / photos / location to the Hisaab number. Every turn goes through
the SAME voice agent the app uses (routes.voice_agent._turn), so tools registered by any feature are
available here too. Nothing in this module talks to Meta except through `graph` (a thin httpx client
that tests replace), and nothing talks to Sarvam except through app.sarvam (mocked in tests).

Disabled gracefully when WHATSAPP_TOKEN is unset: the webhook still answers the verification
handshake, `enabled()` is False and no message is processed.
"""
import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Optional

import httpx

from . import access, audio, db, engagements, evidence as ev, hooks, identity, ledger, sarvam, usage, usage_text, voice_agent, wages  # hardening: +usage; access: +access
from .config import settings
from .voice_agent_text import tx
from .whatsapp_text import ALL_LANGS, LANG_ROWS, LANG_ROWS_MORE, LANGS, MORE_ROW, wt  # lang: +ALL_LANGS, LANG_ROWS_MORE, MORE_ROW

log = logging.getLogger("hisaab.whatsapp")

DEFAULT_GRAPH_VERSION = "v27.0"          # current in the Cloud API docs (checked Dec 2026)
WINDOW = timedelta(hours=24)             # customer service window
WHO_TTL = timedelta(hours=6)             # "who is speaking" choice lasts one session
PHOTO_LINK_WINDOW = timedelta(minutes=10)
LINK_CODE_TTL = timedelta(minutes=10)
VIEW_TTL_SECONDS = 24 * 3600
MAX_REMINDERS_PER_RUN = 100

# modules (e.g. the injury feature) may register extra secure-view renderers: kind -> fn(conn, worker) -> html
view_renderers: Dict[str, Callable] = {}


# ------------------------------------------------------------------ configuration (env, read lazily)

def _env(name: str, default: str = "") -> str:
    v = os.environ.get(name)
    return default if v is None or not v.strip() else v.strip()


def token() -> str:
    return _env("WHATSAPP_TOKEN")


def phone_id() -> str:
    return _env("WHATSAPP_PHONE_NUMBER_ID")


def verify_token() -> str:
    return _env("WHATSAPP_VERIFY_TOKEN")


def app_secret() -> str:
    return _env("WHATSAPP_APP_SECRET")


def graph_version() -> str:
    return _env("WHATSAPP_GRAPH_VERSION", DEFAULT_GRAPH_VERSION)


def reminder_template() -> str:
    return _env("WHATSAPP_REMINDER_TEMPLATE")


def bot_number() -> str:
    """Digits of the business number, for the wa.me link in the app (optional)."""
    return "".join(c for c in _env("WHATSAPP_BOT_NUMBER") if c.isdigit())


def public_base() -> str:
    return _env("WHATSAPP_PUBLIC_BASE", "https://hisaab-indol-six.vercel.app").rstrip("/")


def enabled() -> bool:
    return bool(token())


def demo_link_enabled() -> bool:
    return _env("WHATSAPP_DEMO_LINK", "false").lower() in ("1", "true", "yes", "on") and settings.demo_seed


def link_secret() -> bytes:
    s = _env("WHATSAPP_LINK_SECRET")
    if s:
        return s.encode()
    if app_secret():
        return hmac.new(app_secret().encode(), b"hisaab-wa-link", hashlib.sha256).digest()
    return hmac.new(ev.signing_key(), b"hisaab-wa-link", hashlib.sha256).digest()


def now_dt() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def now_iso(delta: Optional[timedelta] = None) -> str:
    return (now_dt() + (delta or timedelta())).isoformat()


# ------------------------------------------------------------------ Graph API client

class GraphError(Exception):
    pass


class Graph:
    """Minimal Cloud API client (messages, media upload, media download)."""
    timeout = httpx.Timeout(30.0, connect=10.0)

    def _url(self, path: str) -> str:
        return f"https://graph.facebook.com/{graph_version()}/{path.lstrip('/')}"

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {token()}"}

    def _check(self, resp) -> dict:
        if resp.status_code >= 400:
            raise GraphError(f"Graph {resp.status_code}: {resp.text[:300]}")
        try:
            return resp.json()
        except ValueError as exc:
            raise GraphError("Graph returned invalid JSON") from exc

    def send(self, payload: dict) -> dict:
        try:
            r = httpx.post(self._url(f"{phone_id()}/messages"), json=payload, headers=self._headers(),
                           timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise GraphError(f"send failed: {exc.__class__.__name__}") from exc
        return self._check(r)

    def upload(self, data: bytes, mime: str, filename: str) -> str:
        try:
            r = httpx.post(self._url(f"{phone_id()}/media"), headers=self._headers(),
                           data={"messaging_product": "whatsapp"}, files={"file": (filename, data, mime)},
                           timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise GraphError(f"upload failed: {exc.__class__.__name__}") from exc
        mid = self._check(r).get("id")
        if not mid:
            raise GraphError("upload returned no media id")
        return mid

    def download(self, media_id: str) -> tuple:
        """media id -> short-lived URL (5 min) -> bytes. Returns (bytes, mime)."""
        try:
            meta = self._check(httpx.get(self._url(media_id), headers=self._headers(), timeout=self.timeout))
            url = meta.get("url")
            if not url:
                raise GraphError("media has no url")
            r = httpx.get(url, headers=self._headers(), timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise GraphError(f"download failed: {exc.__class__.__name__}") from exc
        if r.status_code >= 400:
            raise GraphError(f"media download {r.status_code}")
        return r.content, meta.get("mime_type") or r.headers.get("content-type", "")


graph = Graph()           # tests replace this object


# ------------------------------------------------------------------ meta (status page)

def set_meta(conn, k: str, v: str) -> None:
    now = now_iso()
    cur = conn.execute("UPDATE wa_meta SET v=?, updated_at=? WHERE k=?", (v, now, k))
    if cur.rowcount == 0:
        try:
            conn.execute("INSERT INTO wa_meta (k, v, updated_at) VALUES (?,?,?)", (k, v, now))
        except Exception:
            conn.execute("UPDATE wa_meta SET v=?, updated_at=? WHERE k=?", (v, now, k))


def get_meta(conn, k: str) -> Optional[dict]:
    return conn.execute("SELECT v, updated_at FROM wa_meta WHERE k=?", (k,)).fetchone()


def record_error(msg: str) -> None:
    try:
        with db.get_conn() as conn:
            set_meta(conn, "last_error", str(msg)[:300])
    except Exception:
        log.exception("could not record whatsapp error")


# ------------------------------------------------------------------ sending

def _addr(wa_id: str) -> dict:
    # users with a username may have no phone number: Meta then gives a BSUID ("US.123...")
    return {"to": wa_id} if wa_id.isdigit() else {"recipient": wa_id}


def _send(wa_id: str, body: dict) -> bool:
    payload = {"messaging_product": "whatsapp", "recipient_type": "individual", **_addr(wa_id), **body}
    try:
        graph.send(payload)
        return True
    except GraphError as exc:
        log.warning("whatsapp send failed: %s", exc)
        record_error(exc)
        return False


def send_text(wa_id: str, text: str) -> bool:
    if not text:
        return False
    return _send(wa_id, {"type": "text", "text": {"body": text[:4000], "preview_url": False}})


def send_buttons(wa_id: str, body: str, buttons: list) -> bool:
    """buttons: [(id, title)], max 3, title <= 20 chars (Cloud API limits)."""
    btns = [{"type": "reply", "reply": {"id": i[:256], "title": t[:20]}} for i, t in buttons[:3]]
    return _send(wa_id, {"type": "interactive", "interactive": {
        "type": "button", "body": {"text": body[:1024]}, "action": {"buttons": btns}}})


def send_list(wa_id: str, body: str, button: str, rows: list, section: str = "") -> bool:
    """rows: [(id, title, description?)]; <= 10 rows, title <= 24, description <= 72, button <= 20."""
    rr = []
    for r in rows[:10]:
        row = {"id": r[0][:200], "title": r[1][:24]}
        if len(r) > 2 and r[2]:
            row["description"] = r[2][:72]
        rr.append(row)
    sec = {"title": (section or button)[:24], "rows": rr}
    return _send(wa_id, {"type": "interactive", "interactive": {
        "type": "list", "body": {"text": body[:4096]},
        "action": {"button": button[:20], "sections": [sec]}}})


def send_template(wa_id: str, name: str, lang_short: str, params: Optional[list] = None) -> bool:
    tpl = {"name": name, "language": {"code": lang_short}}
    if params:
        tpl["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in params]}]
    return _send(wa_id, {"type": "template", "template": tpl})


def mark_read(message_id: str) -> None:
    """Blue ticks + typing indicator (shown until we reply, max 25 s)."""
    try:
        graph.send({"messaging_product": "whatsapp", "status": "read", "message_id": message_id,
                    "typing_indicator": {"type": "text"}})
    except GraphError as exc:
        log.info("mark_read failed: %s", exc)


def wav_to_ogg_opus(wav: bytes) -> Optional[bytes]:
    """WhatsApp voice notes must be OGG/Opus, mono (docs: audio messages). None if ffmpeg fails."""
    if not audio.ffmpeg_available():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.wav", Path(tmp) / "out.ogg"
        src.write_bytes(wav)
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1",
                            "-ar", "16000", "-c:a", "libopus", "-b:a", "24k", "-application", "voip",
                            "-f", "ogg", str(dst)], check=True, capture_output=True, timeout=60)
            return dst.read_bytes()
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("ogg/opus conversion failed: %s", exc)
            return None


def send_voice(wa_id: str, wav_b64: Optional[str]) -> bool:
    """Send a base64 WAV (Sarvam TTS) as a WhatsApp voice note. Silent no-op on any failure."""
    if not wav_b64:
        return False
    try:
        ogg = wav_to_ogg_opus(base64.b64decode(wav_b64))
        if not ogg:
            return False
        mid = graph.upload(ogg, "audio/ogg", "voice.ogg")
    except (GraphError, ValueError) as exc:
        log.warning("voice upload failed: %s", exc)
        record_error(exc)
        return False
    return _send(wa_id, {"type": "audio", "audio": {"id": mid, "voice": True}})


def tts_b64(text: str, lang: str) -> Optional[str]:
    from .routes import voice_agent as va       # cached Sarvam TTS; None when no key / provider error
    try:
        return va._tts(text, lang)
    except Exception:
        log.exception("tts failed")
        return None


def say(wa_id: str, text: str, lang: str, voice: bool = True) -> None:
    """Text, plus the same words as a voice note."""
    if voice:
        send_voice(wa_id, tts_b64(text, lang))
    send_text(wa_id, text)


# ------------------------------------------------------------------ signed secure links

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def make_token(worker_id: int, kind: str, ttl: int = VIEW_TTL_SECONDS) -> str:
    body = _b64(json.dumps({"w": int(worker_id), "k": kind, "e": int(time.time()) + ttl},
                           separators=(",", ":")).encode())
    sig = _b64(hmac.new(link_secret(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{sig}"


def read_token(tok: str) -> Optional[dict]:
    """Verified payload {w, k, e} or None (bad signature, malformed or expired)."""
    try:
        body, sig = tok.split(".", 1)
        good = _b64(hmac.new(link_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        p = json.loads(_unb64(body))
        if int(p["e"]) < time.time():
            return None
        return {"w": int(p["w"]), "k": str(p["k"]), "e": int(p["e"])}
    except (ValueError, KeyError, TypeError):
        return None


def view_url(worker_id: int, kind: str) -> str:
    return f"{public_base()}/api/whatsapp/view/{make_token(worker_id, kind)}"


def render_view(conn, worker_id: int, kind: str) -> Optional[str]:
    """HTML for a secure link; the same renderers the app uses. None = unknown / unavailable."""
    worker = db.get_worker(conn, worker_id)
    if not worker or worker.get("deletion_requested_at"):
        return None
    if kind == "claim" or kind.startswith("claim:"):   # pdflink: "claim:<official language>" from the app's PDF button
        from . import casework, complaint, main      # late import: main imports this package
        rows = ledger.list_entries(conn, worker_id, newest_first=False)
        summ = ledger.summary(conn, worker)
        ver = ledger.verify(conn, worker_id)
        official = main._official_lang(worker, kind.split(":", 1)[1] if ":" in kind else None)
        extra = hooks.run_complaint_sections(conn, worker, official)
        ctx = casework.claim_context(conn, worker, rows, summ)
        start, end = main._period(rows)
        stmts = complaint.build_statements(worker, summ, start, end, official, ctx["employer"])
        return complaint.render(worker, rows, summ, ver, official, stmts, extra_html=extra, ctx=ctx)
    if kind == "certificate":
        return ev.certificate_html(conn, worker, mark_exported=False)
    fn = view_renderers.get(kind)
    if fn is None and kind == "injury":
        from . import welfare as _welfare              # injury record page lives in the welfare feature
        fn = _welfare.record_html
    return fn(conn, worker) if fn else None


# ------------------------------------------------------------------ sessions + links

_locks: Dict[str, threading.Lock] = defaultdict(threading.Lock)
_locks_guard = threading.Lock()


def _lock(wa_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks[wa_id]


def load_session(conn, wa_id: str) -> dict:
    row = conn.execute("SELECT state FROM wa_sessions WHERE wa_id=?", (wa_id,)).fetchone()
    try:
        return json.loads(row["state"]) if row else {}
    except ValueError:
        return {}


def save_session(conn, wa_id: str, st: dict) -> None:
    txt = json.dumps(st, ensure_ascii=False, default=str)
    cur = conn.execute("UPDATE wa_sessions SET state=?, updated_at=? WHERE wa_id=?", (txt, now_iso(), wa_id))
    if cur.rowcount == 0:
        try:
            conn.insert("INSERT INTO wa_sessions (wa_id, state, updated_at) VALUES (?,?,?)",
                        (wa_id, txt, now_iso()))
        except Exception:
            conn.execute("UPDATE wa_sessions SET state=?, updated_at=? WHERE wa_id=?", (txt, now_iso(), wa_id))


def drop_session(conn, wa_id: str) -> None:
    conn.execute("DELETE FROM wa_sessions WHERE wa_id=?", (wa_id,))


def active_links(conn, wa_id: str) -> list:
    return conn.execute(
        "SELECT l.worker_id AS worker_id, l.language AS language, w.name AS name, w.hisaab_id AS hisaab_id "
        "FROM wa_links l JOIN workers w ON w.id=l.worker_id "
        "WHERE l.wa_id=? AND l.active=1 AND w.deletion_requested_at IS NULL ORDER BY l.id", (wa_id,)).fetchall()


def link_worker(conn, wa_id: str, worker_id: int, lang: str) -> None:
    row = conn.execute("SELECT id FROM wa_links WHERE wa_id=? AND worker_id=?", (wa_id, worker_id)).fetchone()
    if row:
        conn.execute("UPDATE wa_links SET active=1, language=?, linked_at=?, last_inbound_at=? WHERE id=?",
                     (lang, now_iso(), now_iso(), row["id"]))
    else:
        conn.insert("INSERT INTO wa_links (wa_id, worker_id, language, linked_at, last_inbound_at, active) "
                    "VALUES (?,?,?,?,?,1)", (wa_id, worker_id, lang, now_iso(), now_iso()))


def mask(wa_id: str) -> str:
    return ("+" + "•" * max(0, len(wa_id) - 4) + wa_id[-4:]) if wa_id.isdigit() else "•••"


# ------------------------------------------------------------------ one-time link codes (app -> WhatsApp)

def _code_hash(code: str) -> str:
    return hmac.new(link_secret(), f"code:{code}".encode(), hashlib.sha256).hexdigest()


def create_link_code(conn, worker_id: int) -> dict:
    conn.execute("UPDATE wa_link_codes SET used_at=? WHERE worker_id=? AND used_at IS NULL",
                 (now_iso(), worker_id))
    for _ in range(20):
        code = f"{secrets.randbelow(10 ** 6):06d}"
        h = _code_hash(code)
        if not conn.execute("SELECT 1 AS x FROM wa_link_codes WHERE code_hash=? AND used_at IS NULL AND "
                            "expires_at>?", (h, now_iso())).fetchone():
            break
    conn.insert("INSERT INTO wa_link_codes (worker_id, code_hash, expires_at, created_at) VALUES (?,?,?,?)",
                (worker_id, h, now_iso(LINK_CODE_TTL), now_iso()))
    return {"code": code, "expires_in": int(LINK_CODE_TTL.total_seconds())}


def linked_numbers(conn, worker_id: int) -> list:
    rows = conn.execute("SELECT wa_id, linked_at FROM wa_links WHERE worker_id=? AND active=1 ORDER BY id",
                        (worker_id,)).fetchall()
    return [{"number": mask(r["wa_id"]), "linked_at": r["linked_at"]} for r in rows]


def unlink_worker(conn, worker_id: int) -> int:
    return conn.execute("UPDATE wa_links SET active=0 WHERE worker_id=? AND active=1", (worker_id,)).rowcount


# ------------------------------------------------------------------ polish: one-time "set your PIN" links

SETPIN_TTL = timedelta(minutes=10)
PIN_WORDS = {"pin", "पिन", "পিন", "ପିନ", "ପିନ୍", "பின்", "பின", "పిన్", "పిన", "ಪಿನ್", "ಪಿನ", "പിൻ", "പിന്",
             "set pin", "setpin", "pin set", "pin set karo", "pin badlo", "pin bhool gaya", "pin bhul gaya",
             "पिन सेट", "पिन सेट करो", "पिन बदलो", "पिन भूल गया"}


def _nonce_hash(nonce: str) -> str:
    return hmac.new(link_secret(), f"setpin:{nonce}".encode(), hashlib.sha256).hexdigest()


def create_setpin_link(conn, worker_id: int) -> str:
    """New 10-minute, single-use link to /setpin.html (older unused links stop working). The token
    rides in the URL fragment so it is not sent to servers in Referer or access logs."""
    now = now_iso()
    conn.execute("UPDATE wa_setpin_links SET used_at=? WHERE worker_id=? AND used_at IS NULL", (now, worker_id))
    nonce = secrets.token_urlsafe(16)
    exp = now_iso(SETPIN_TTL)
    conn.insert("INSERT INTO wa_setpin_links (worker_id, nonce_hash, expires_at, created_at) VALUES (?,?,?,?)",
                (worker_id, _nonce_hash(nonce), exp, now))
    body = _b64(json.dumps({"w": int(worker_id), "k": "setpin", "n": nonce,
                            "e": int(time.time() + SETPIN_TTL.total_seconds())}, separators=(",", ":")).encode())
    sig = _b64(hmac.new(link_secret(), body.encode(), hashlib.sha256).digest())
    return f"{public_base()}/setpin.html#t={body}.{sig}"


def _setpin_row(conn, tok: str) -> Optional[dict]:
    """The live (unused, unexpired, correctly signed) link row for a token, else None."""
    try:
        body, sig = (tok or "").split(".", 1)
        good = _b64(hmac.new(link_secret(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        p = json.loads(_unb64(body))
        if p.get("k") != "setpin" or int(p["e"]) < time.time():
            return None
        row = conn.execute("SELECT * FROM wa_setpin_links WHERE nonce_hash=? AND worker_id=?",
                           (_nonce_hash(str(p["n"])), int(p["w"]))).fetchone()
    except (ValueError, KeyError, TypeError):
        return None
    if not row or row["used_at"] or row["expires_at"] <= now_iso():
        return None
    return row


def setpin_info(conn, tok: str) -> Optional[dict]:
    """Non-consuming check for the page: {language, hisaab_id} or None."""
    row = _setpin_row(conn, tok)
    w = db.get_worker(conn, row["worker_id"]) if row else None
    if not w or w.get("deletion_requested_at"):
        return None
    return {"language": w["language"], "hisaab_id": w["hisaab_id"]}


def consume_setpin(conn, tok: str, pin: str) -> Optional[dict]:
    """Set the PIN and burn the link atomically. Returns the worker, or None (bad/used/expired link)."""
    with conn.transaction():
        row = _setpin_row(conn, tok)
        w = db.get_worker(conn, row["worker_id"]) if row else None
        if not w or w.get("deletion_requested_at"):
            return None
        if conn.execute("UPDATE wa_setpin_links SET used_at=? WHERE id=? AND used_at IS NULL",
                        (now_iso(), row["id"])).rowcount != 1:
            return None                                  # lost a race: someone else just used it
        identity.set_pin(conn, w["id"], pin)
        identity.clear_failures(conn, f"w:{w['id']}")
        identity.revoke_subject(conn, "worker", w["id"])  # old sessions end; the new PIN is the way in
        identity.audit(conn, "worker", w["id"], w["id"], "pin_set", "via whatsapp link")
    return w


def send_setpin_link(conn, wa_id: str, worker: dict, lang: str) -> None:
    send_text(wa_id, wt("setpin_link", lang, url=create_setpin_link(conn, worker["id"])))
    identity.audit(conn, "worker", worker["id"], worker["id"], "pin_link_sent", mask(wa_id))


# ------------------------------------------------------------------ webhook plumbing

def valid_signature(raw: bytes, header: Optional[str]) -> bool:
    """X-Hub-Signature-256 = 'sha256=' + HMAC-SHA256(app secret, raw request body)."""
    secret = app_secret()
    if not secret:
        return True                   # not configured: accepted (docs tell the operator to set it)
    if not header or not header.startswith("sha256="):
        return False
    good = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[7:].strip().lower(), good)


def parse_events(payload: dict) -> tuple:
    """-> (messages [(msg, profile_name)], statuses [status dict])."""
    msgs, stats = [], []
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        return msgs, stats
    for entry in payload.get("entry") or []:
        for ch in entry.get("changes") or []:
            if ch.get("field") not in (None, "messages"):
                continue
            val = ch.get("value") or {}
            names = {}
            for c in val.get("contacts") or []:
                names[c.get("wa_id") or c.get("user_id")] = (c.get("profile") or {}).get("name")
            for m in val.get("messages") or []:
                msgs.append((m, names.get(m.get("from") or m.get("from_user_id"))))
            stats.extend(val.get("statuses") or [])
    return msgs, stats


def note_webhook(statuses: list) -> None:
    try:
        with db.get_conn() as conn:
            set_meta(conn, "last_webhook", now_iso())
            for s in statuses:
                if s.get("status") == "failed":
                    errs = s.get("errors") or [{}]
                    msg = f"delivery failed {errs[0].get('code')}: {errs[0].get('title') or errs[0].get('message')}"
                    log.warning("whatsapp %s (to %s)", msg, mask(str(s.get("recipient_id") or "")))
                    set_meta(conn, "last_error", msg[:300])
    except Exception:
        log.exception("note_webhook failed")


def _claim(conn, mid: str, wa_id: str, kind: str) -> bool:
    """Idempotency: True the first time a wa_message_id is seen (Meta retries for up to 7 days)."""
    if conn.execute("SELECT 1 AS x FROM wa_messages WHERE wa_message_id=?", (mid,)).fetchone():
        return False
    try:
        conn.insert("INSERT INTO wa_messages (wa_message_id, wa_id, kind, received_at) VALUES (?,?,?,?)",
                    (mid, wa_id, kind, now_iso()))
        return True
    except Exception:
        if conn.execute("SELECT 1 AS x FROM wa_messages WHERE wa_message_id=?", (mid,)).fetchone():
            return False
        raise


def process_message(msg: dict, profile_name: Optional[str] = None) -> None:
    """Entry point for the background task. Never raises."""
    if not enabled():
        return
    wa_id = str(msg.get("from") or msg.get("from_user_id") or "")
    mid = msg.get("id")
    if not wa_id or not mid:
        return
    usage.set_worker(None)   # hardening: no worker until the message is resolved to one
    try:
        with _lock(wa_id):
            with db.get_conn() as conn:
                if not _claim(conn, mid, wa_id, msg.get("type") or "?"):
                    return
                mark_read(mid)
                st = load_session(conn, wa_id)
                try:
                    _handle(conn, wa_id, st, msg)
                finally:
                    if st:                       # STOP / declined onboarding clear the state and the row
                        save_session(conn, wa_id, st)
    except Exception as exc:
        log.exception("whatsapp message failed")
        record_error(f"{exc.__class__.__name__}: {exc}")


# ------------------------------------------------------------------ message handling

LINK_RE = re.compile(r"^link\s*([\d\s]{6,9})$")
STOP_WORDS = {"stop", "unlink", "band karo", "band kar", "बंद करो", "बंद करें", "बंद कर दो", "bandh karo"}
WHO_WORDS = {"who", "kaun", "कौन", "who am i", "switch"}
NEW_WORDS = {"new", "naya", "नया"}
LANG_NAMES_IN = {"hindi": "hi-IN", "bengali": "bn-IN", "bangla": "bn-IN", "odia": "od-IN", "oriya": "od-IN",
                 "tamil": "ta-IN", "telugu": "te-IN", "kannada": "kn-IN", "malayalam": "ml-IN",
                 "english": "en-IN",
                 "marathi": "mr-IN", "gujarati": "gu-IN", "punjabi": "pa-IN", "punjabi.": "pa-IN",
                 "assamese": "as-IN", "asomiya": "as-IN", "bhojpuri": "hi-IN", "maithili": "hi-IN",
                 "magahi": "hi-IN"}   # lang: new languages; Bhojpuri/Maithili/Magahi use the Hindi pipeline
KIND_ORDER = ["upi_receipt", "site_board", "wage_slip", "attendance_register", "notice_board", "injury", "other"]


def _cmd(text: str) -> str:
    return voice_agent.norm(text)


def _lang_from_text(text: str) -> Optional[str]:
    n = _cmd(text)
    if n.isdigit() and 1 <= int(n) <= len(LANG_ROWS):
        return LANG_ROWS[int(n) - 1][0]
    for code, label in LANG_ROWS + LANG_ROWS_MORE:   # lang:
        if n == _cmd(label):
            return code
    return LANG_NAMES_IN.get(n)


def _yn_text(text: str) -> Optional[str]:
    r = voice_agent.rule_intent(text or "")
    return r["intent"] if r and r["intent"] in ("yes", "no") else None


def _first_lang(st: dict, links: list) -> str:
    return (links[0]["language"] if links else (st.get("ob") or {}).get("lang")) or "hi-IN"


def _handle(conn, wa_id: str, st: dict, msg: dict) -> None:
    typ = msg.get("type")
    text = (msg.get("text") or {}).get("body", "") if typ == "text" else ""
    rid = None
    if typ == "interactive":
        it = msg.get("interactive") or {}
        rid = (it.get("button_reply") or it.get("list_reply") or {}).get("id")
    cmd = _cmd(text)
    links = active_links(conn, wa_id)
    conn.execute("UPDATE wa_links SET last_inbound_at=? WHERE wa_id=? AND active=1", (now_iso(), wa_id))
    if links:  # claim: the 24 h window is open again, send case updates that were waiting
        try:
            from . import claim
            claim.flush_queue(conn, wa_id)
        except Exception:
            log.exception("claim flush failed")

    from . import home  # home: family number (FAMILY_SUMMARY_BOT only); lazy: home imports whatsapp helpers
    if typ == "text" and home.wa_family_message(conn, wa_id, cmd, text):  # home:
        return
    if typ == "text" and cmd in STOP_WORDS:
        return _stop(conn, wa_id, st, links)
    m = LINK_RE.match(cmd) if typ == "text" else None
    if m:
        return _do_link(conn, wa_id, st, re.sub(r"\s", "", m.group(1)), links)
    if typ == "text" and cmd == "demo" and demo_link_enabled():
        return _do_demo(conn, wa_id, st)
    if typ == "text" and cmd in access.RECOVER_WORDS:   # access: account recovery by one-time set-PIN link
        return access.wa_recover(conn, wa_id, st, links)
    if typ == "text" and links and cmd in access.FAMILY_STOP_WORDS:   # fix5: STOP-FAMILY cancels family access
        return access.wa_stop_family(conn, wa_id, links)
    if typ == "text" and cmd in NEW_WORDS and links:
        st["ob"] = {"step": "lang"}
        return _ask_language(wa_id)
    if not links or (st.get("ob") and not rid_is_chat(rid)):
        return _onboard(conn, wa_id, st, msg, rid, text)

    # ---- who is speaking (shared phones)
    if rid and rid.startswith("who:"):
        wid = int(rid[4:]) if rid[4:].isdigit() else 0
        pick = next((l for l in links if l["worker_id"] == wid), None)
        if pick:
            st["who"], st["who_at"] = wid, now_iso()
            say(wa_id, wt("who_set", pick["language"], name=pick["name"]), pick["language"], voice=False)
        return
    if typ == "text" and cmd in WHO_WORDS and len(links) > 1:
        st.pop("who", None)
    link = _pick_worker(wa_id, st, links, resend=(typ != "interactive"))
    if link is None:
        return
    wid, lang = link["worker_id"], link["language"]
    worker = db.get_worker(conn, wid)
    if not worker:
        return
    usage.set_worker(wid)   # hardening: attribute Sarvam usage of this message to the worker
    st["who_at"] = now_iso()

    if typ == "text" and cmd in PIN_WORDS:      # polish: send the set-PIN link (never the PIN)
        return send_setpin_link(conn, wa_id, worker, lang)
    if rid:
        if rid.startswith("yn:"):
            return _agent(conn, wa_id, st, worker, lang, intent=rid[3:])
        if rid.startswith("kind:"):
            return _set_kind(conn, wa_id, st, worker, lang, rid[5:])
        if rid.startswith("loc:"):
            return _loc_answer(conn, wa_id, st, worker, lang, rid == "loc:yes")
        return
    if typ == "text":
        return _agent(conn, wa_id, st, worker, lang, text=_numeric_or_text(st, text))
    if typ == "audio":
        return _on_audio(conn, wa_id, st, worker, lang, msg)
    if typ == "image":
        return _on_image(conn, wa_id, st, worker, lang, msg)
    if typ == "location":
        return _on_location(conn, wa_id, st, worker, lang, msg)
    send_text(wa_id, wt("unsupported", lang))


def rid_is_chat(rid: Optional[str]) -> bool:
    """Interactive replies that belong to the normal chat, not to onboarding."""
    return bool(rid) and rid.split(":", 1)[0] in ("who", "yn", "kind", "loc")


def _pick_worker(wa_id: str, st: dict, links: list, resend: bool = True) -> Optional[dict]:
    if len(links) == 1:
        st["who"] = links[0]["worker_id"]
        return links[0]
    who, at = st.get("who"), st.get("who_at")
    try:
        fresh = at and now_dt() - datetime.fromisoformat(at) < WHO_TTL
    except ValueError:
        fresh = False
    pick = next((l for l in links if l["worker_id"] == who), None)
    if pick and fresh:
        return pick
    lang = links[0]["language"]
    rows = [(f"who:{l['worker_id']}", l["name"], l["hisaab_id"] or "") for l in links]
    send_list(wa_id, wt("who_body", lang), wt("who_button", lang), rows)
    if resend:
        send_text(wa_id, wt("who_again", lang))
    return None


def _numeric_or_text(st: dict, text: str) -> str:
    if st.pop("await_number", False):
        t = re.sub(r"[\s,₹]", "", text or "")
        if re.fullmatch(r"\d+(\.\d+)?", t):
            st["_keypad_value"] = t   # sent to the voice agent as keypad_amount, not as speech text
            return t
    return text


# ------------------------------------------------------------------ STOP / LINK / DEMO

def _stop(conn, wa_id: str, st: dict, links: list) -> None:
    lang = _first_lang(st, links)
    conn.execute("UPDATE wa_links SET active=0 WHERE wa_id=?", (wa_id,))
    for l in links:
        identity.audit(conn, "worker", l["worker_id"], l["worker_id"], "whatsapp_unlinked", mask(wa_id))
    st.clear()
    drop_session(conn, wa_id)
    send_text(wa_id, wt("stop_ok", lang))


def _after_link(conn, wa_id: str, st: dict, worker: dict) -> None:
    lang = worker["language"]
    st.pop("ob", None)
    st["who"], st["who_at"] = worker["id"], now_iso()
    identity.audit(conn, "worker", worker["id"], worker["id"], "whatsapp_linked", mask(wa_id))
    send_text(wa_id, wt("link_ok", lang, name=worker["name"]) + "\n" + wt("delete_note", lang))


def _do_link(conn, wa_id: str, st: dict, code: str, links: list) -> None:
    lang = _first_lang(st, links)
    key = f"wa:{wa_id}"
    if identity.lock_remaining(conn, key):
        return send_text(wa_id, wt("link_locked", lang))
    row = conn.execute("SELECT * FROM wa_link_codes WHERE code_hash=? AND used_at IS NULL AND expires_at>? "
                       "ORDER BY id DESC", (_code_hash(code), now_iso())).fetchone()
    worker = db.get_worker(conn, row["worker_id"]) if row else None
    if not row or not worker or worker.get("deletion_requested_at"):
        left = identity.record_failure(conn, key)
        return send_text(wa_id, wt("link_locked" if left <= 0 else "link_bad", lang))
    conn.execute("UPDATE wa_link_codes SET used_at=? WHERE id=?", (now_iso(), row["id"]))
    identity.clear_failures(conn, key)
    link_worker(conn, wa_id, worker["id"], worker["language"])
    _after_link(conn, wa_id, st, worker)


def _do_demo(conn, wa_id: str, st: dict) -> None:
    worker = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    if not worker:
        return
    link_worker(conn, wa_id, worker["id"], worker["language"])
    _after_link(conn, wa_id, st, worker)


# ------------------------------------------------------------------ onboarding (nothing about wages stored before consent)

def _ask_language(wa_id: str) -> None:
    body = ("भाषा चुनें / Choose your language\n"
            "Hisaab app? Send: LINK 123456")
    send_list(wa_id, body, "भाषा / Language", [(f"lang:{c}", label) for c, label in LANG_ROWS] + [MORE_ROW])  # lang: 9 rows


def _ask_more_languages(wa_id: str) -> None:   # lang:
    send_list(wa_id, "भाषा चुनें / Choose your language", "भाषा / Language",
              [(f"lang:{c}", label) for c, label in LANG_ROWS_MORE])


def _ask_consent(wa_id: str, lang: str) -> None:
    notice = identity.notice_text(lang)
    send_voice(wa_id, tts_b64(notice, lang))
    send_text(wa_id, f"*{wt('notice_head', lang)}*\n\n{notice}")
    send_buttons(wa_id, wt("agree_q", lang), [("ob:agree", wt("btn_agree", lang)), ("ob:no", wt("btn_no", lang))])


def _ask_age(wa_id: str, lang: str) -> None:
    send_buttons(wa_id, wt("age_q", lang), [("ob:age_yes", wt("btn_yes", lang)), ("ob:age_no", wt("btn_no", lang))])


def _ask_city(wa_id: str, lang: str) -> None:
    rows = [(f"city:{c['name']}", c["name"], c["state"]) for c in wages.CITIES]
    send_list(wa_id, wt("ask_city", lang), wt("list_choose", lang), rows)


def _voice_to_text(wa_id: str, msg: dict, lang: str) -> Optional[str]:
    """STT for answers during onboarding (nothing is stored: the worker does not exist yet)."""
    try:
        data, _ = graph.download((msg.get("audio") or {}).get("id"))
        wav, name, mime = audio.to_wav16k(data, "voice.ogg")
        return sarvam.stt(wav, name, mime, lang)["transcript"] or None
    except (GraphError, sarvam.SarvamError, sarvam.KeyNotSet) as exc:
        log.info("onboarding STT failed: %s", exc)
        return None


def _onboard(conn, wa_id: str, st: dict, msg: dict, rid: Optional[str], text: str) -> None:
    ob = st.get("ob")
    if not ob:
        st["ob"] = {"step": "lang"}
        return _ask_language(wa_id)
    step, lang = ob["step"], ob.get("lang") or "hi-IN"
    if step == "lang":
        code = rid[5:] if rid and rid.startswith("lang:") else _lang_from_text(text)
        if code == "more" or _cmd(text or "") in ("more", "और"):   # lang: second page of languages
            return _ask_more_languages(wa_id)
        if code not in ALL_LANGS:   # lang:
            return _ask_language(wa_id)
        ob.update(lang=code, step="consent")
        return _ask_consent(wa_id, code)
    yn = {"ob:agree": "yes", "ob:no": "no", "ob:age_yes": "yes", "ob:age_no": "no"}.get(rid or "") or (
        _yn_text(text) if not rid else None)
    if step == "consent":
        if yn == "yes":
            ob["step"] = "age"
            return _ask_age(wa_id, lang)
        if yn == "no":
            st.clear(); drop_session(conn, wa_id)
            return send_text(wa_id, wt("declined", lang))
        return send_buttons(wa_id, wt("agree_q", lang), [("ob:agree", wt("btn_agree", lang)),
                                                         ("ob:no", wt("btn_no", lang))])
    if step == "age":
        if yn == "yes":
            ob["step"] = "name"
            return say(wa_id, wt("ask_name", lang), lang)
        if yn == "no":
            st.clear(); drop_session(conn, wa_id)
            return send_text(wa_id, wt("under_age", lang))
        return _ask_age(wa_id, lang)
    if step == "name":
        raw = text if msg.get("type") == "text" else (_voice_to_text(wa_id, msg, lang) if msg.get("type") == "audio" else None)
        name = " ".join((raw or "").split())[:60]
        if not any(c.isalpha() for c in name):
            return say(wa_id, wt("ask_name", lang), lang, voice=False)
        ob.update(name=name, step="city")
        return _ask_city(wa_id, lang)
    if step == "city":
        city_txt = rid[5:] if rid and rid.startswith("city:") else (
            text if msg.get("type") == "text" else _voice_to_text(wa_id, msg, lang))
        if not city_txt:
            return _ask_city(wa_id, lang)
        return _create_worker(conn, wa_id, st, ob, wages.city_info(city_txt)["name"])
    st.pop("ob", None)


def _create_worker(conn, wa_id: str, st: dict, ob: dict, city: str) -> None:
    lang = ob["lang"]
    pin = f"{secrets.randbelow(10000):04d}"          # random and never shown: the PIN is set later, in the app
    with conn.transaction():
        w = identity.create_worker(conn, ob["name"], lang, city, None, pin)
        for p in identity.PURPOSES:
            identity.record_consent(conn, w["id"], p, identity.DEFAULT_CONSENT[p], lang, "whatsapp")
        identity.audit(conn, "worker", w["id"], w["id"], "registered", "whatsapp")
        link_worker(conn, wa_id, w["id"], lang)
    st.pop("ob", None)
    st["who"], st["who_at"] = w["id"], now_iso()
    welcome = wt("welcome", lang, name=w["name"], hid=w["hisaab_id"])
    send_voice(wa_id, tts_b64(welcome, lang))
    send_text(wa_id, welcome + "\n\n" + wt("delete_note", lang)
              + f"\n\n🔒 {public_base()}/privacy.html?lang={lang}")   # hardening: privacy policy link
    send_setpin_link(conn, wa_id, w, lang)       # polish: so the worker can also log in to the app


# ------------------------------------------------------------------ agent turns

def _keypad_wanted(resp: dict) -> bool:
    ui = resp.get("ui") or {}
    tr = resp.get("tool_result") if isinstance(resp.get("tool_result"), dict) else {}
    pend = resp.get("pending") if isinstance(resp.get("pending"), dict) else {}
    kp = pend.get("keypad") if isinstance(pend.get("keypad"), dict) else {}
    # the voice agent's real shape: pending.keypad = {required, reason, digits, tries}
    return bool(kp.get("required") or ui.get("keypad") or ui.get("input") in ("keypad", "number")
                or resp.get("keypad") or resp.get("state") == "keypad" or tr.get("keypad"))


def _attach_audio(conn, worker_id: int, entry: dict, audio_ids: list) -> None:
    """Link the original voice note(s) to the entry the worker just confirmed."""
    if not audio_ids or not entry or entry.get("id") is None:
        return
    conn.execute("UPDATE entries SET audio_id=? WHERE id=? AND worker_id=? AND audio_id IS NULL",
                 (audio_ids[0], entry["id"], worker_id))
    for eid in audio_ids:
        conn.execute("UPDATE evidence SET entry_id=?, engagement_id=COALESCE(engagement_id, ?) "
                     "WHERE id=? AND worker_id=? AND entry_id IS NULL",
                     (entry["id"], entry.get("engagement_id"), eid, worker_id))


def _agent(conn, wa_id: str, st: dict, worker: dict, lang: str, text: Optional[str] = None,
           intent: Optional[str] = None) -> None:
    from .routes import voice_agent as va
    sids = st.setdefault("agent_sids", {})
    inp = {"text": text, "worker_id": worker["id"], "session_id": sids.get(str(worker["id"])),
           "language": lang, "intent": intent, "speak": True, "audio": None, "filename": None,
           "content_type": None}
    kp_value = st.pop("_keypad_value", None)
    if kp_value is not None:   # the worker typed the amount the voice agent asked to double-check
        inp["keypad_amount"], inp["text"] = kp_value, None
    try:
        resp = va._turn(inp)
    except Exception:
        log.exception("agent turn failed")
        return send_text(wa_id, tx("error", lang))
    sids[str(worker["id"])] = resp.get("session_id")
    reply = resp.get("reply_text") or ""
    state = resp.get("state")
    tr = resp.get("tool_result") if isinstance(resp.get("tool_result"), dict) else {}
    if state == "done" and isinstance(tr.get("entry"), dict):
        _attach_audio(conn, worker["id"], tr["entry"], st.get("audio_ids") or [])
    if state in ("done", "error"):
        st["audio_ids"] = []
    if resp.get("reply_audio_base64"):
        send_voice(wa_id, resp["reply_audio_base64"])
    if state == "confirm":
        send_buttons(wa_id, reply or tx("ask_yes_no", lang), [
            ("yn:yes", wt("btn_yes", lang)), ("yn:no", wt("btn_no", lang)), ("yn:cancel", wt("btn_cancel", lang))])
    elif reply:
        send_text(wa_id, reply)
    if _keypad_wanted(resp):
        st["await_number"] = True
        send_text(wa_id, wt("keypad", lang))
    _ui_hints(conn, wa_id, worker, lang, resp.get("ui") or {})


def _ui_hints(conn, wa_id: str, worker: dict, lang: str, ui: dict) -> None:
    go, act = ui.get("go"), ui.get("evidence_action")
    wid = worker["id"]
    if go == "complaint" or go == "claim":
        send_text(wa_id, wt("link_claim", lang, url=view_url(wid, "claim")))
    elif go in ("injury", "injury_record") or ui.get("injury_record"):
        send_text(wa_id, wt("link_injury", lang, url=view_url(wid, "injury")))
    elif act == "certificate" or go == "certificate":
        send_text(wa_id, wt("link_certificate", lang, url=view_url(wid, "certificate")))
    elif act == "share_witness" and str(ui.get("share_path") or "").startswith("/"):
        send_text(wa_id, wt("link_witness", lang, url=public_base() + ui["share_path"]))
    elif go == "voice_help":
        lines = []
        for g in voice_agent.help_examples(lang)[:5]:
            ex = (g["tools"][0]["examples"] or [""])[0] if g["tools"] else ""
            if ex:
                lines.append(f"- {ex}")
        if lines:
            send_text(wa_id, "\n".join(lines))


# ------------------------------------------------------------------ voice notes

def _on_audio(conn, wa_id: str, st: dict, worker: dict, lang: str, msg: dict) -> None:
    a = msg.get("audio") or {}
    if not settings.sarvam_key_set:
        return send_text(wa_id, tx("need_key", lang))
    try:
        data, _ = graph.download(a.get("id"))
    except GraphError as exc:
        record_error(exc)
        return send_text(wa_id, wt("voice_failed", lang))
    sha = hashlib.sha256(data).hexdigest()
    try:
        wav, name, mime = audio.to_wav16k(data, "voice.ogg")
        auto = settings.lang_detect                              # langdetect: per-turn language
        stt = sarvam.stt(wav, name, mime, "unknown" if auto else lang)
    except (sarvam.SarvamError, sarvam.KeyNotSet) as exc:       # includes 402 "no credits": text only, no crash
        log.warning("whatsapp STT failed: %s", exc)
        if isinstance(exc, sarvam.SarvamUnavailable):           # hardening: quota / budget / degraded
            return send_text(wa_id, usage_text.for_reason(exc.reason, lang))
        return send_text(wa_id, wt("voice_failed", lang))
    out = {"transcript": stt["transcript"], "language_code": stt.get("language_code"), "source": "sarvam"}
    if auto:  # langdetect: reply (text, voice, extraction) in the language the worker actually spoke
        from . import langdetect
        lang = langdetect.resolve(lang, stt.get("language_code"), stt.get("language_probability"),
                                  stt["transcript"])["language_used"]
    if identity.has_consent(conn, worker["id"], "voice_recordings"):
        out["_client_sha256"] = sha                      # same hook the app's /api/transcribe uses
        hooks.run_after_transcribe(data, a.get("mime_type") or "audio/ogg", worker["id"], out)
        if out.get("audio_id"):
            st.setdefault("audio_ids", []).append(out["audio_id"])
    if not out["transcript"]:
        return send_text(wa_id, tx("no_speech", lang))
    _agent(conn, wa_id, st, worker, lang, text=_numeric_or_text(st, out["transcript"]))


# ------------------------------------------------------------------ photos + location

def _shrink_jpeg(data: bytes) -> Optional[bytes]:
    """Oversized photo: scale to <= 1600 px and re-encode with ffmpeg (no Pillow dependency)."""
    if not audio.ffmpeg_available():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.img", Path(tmp) / "out.jpg"
        src.write_bytes(data)
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf",
                            "scale='min(1600,iw)':'min(1600,ih)':force_original_aspect_ratio=decrease",
                            "-q:v", "4", str(dst)], check=True, capture_output=True, timeout=60)
            return dst.read_bytes()
        except (subprocess.SubprocessError, OSError):
            return None


def _on_image(conn, wa_id: str, st: dict, worker: dict, lang: str, msg: dict) -> None:
    wid = worker["id"]
    if not identity.has_consent(conn, wid, "photos"):
        return send_text(wa_id, wt("photo_noconsent", lang))
    img = msg.get("image") or {}
    try:
        data, _ = graph.download(img.get("id"))
    except GraphError as exc:
        record_error(exc)
        return send_text(wa_id, wt("photo_fail", lang))
    from .routes.evidence import _sniff_image
    if len(data) > ev.MAX_PHOTO_BYTES:
        data = _shrink_jpeg(data) or b""
    mime = _sniff_image(data) if data else None
    if not mime or len(data) > ev.MAX_PHOTO_BYTES:
        return send_text(wa_id, wt("photo_fail", lang))
    entry_id = eng_id = None
    last = conn.execute("SELECT id, engagement_id, created_at FROM entries WHERE worker_id=? ORDER BY id DESC "
                        "LIMIT 1", (wid,)).fetchone()
    try:
        if last and now_dt() - datetime.fromisoformat(last["created_at"]) <= PHOTO_LINK_WINDOW:
            entry_id, eng_id = last["id"], last["engagement_id"]
    except ValueError:
        pass
    if entry_id is None:
        cur = engagements.current(conn, wid)
        eng_id = cur["id"] if cur else None
    with conn.transaction():
        rec = ev.store_evidence(conn, wid, "photo", data, mime, subkind="other",
                                client_sha256=hashlib.sha256(data).hexdigest(), caption=img.get("caption"),
                                entry_id=entry_id, engagement_id=eng_id, actor=f"whatsapp:{mask(wa_id)}")
    st["photo_ev"] = rec["id"]
    rows = [(f"kind:{k}", wt(f"kind_{k}", lang)) for k in KIND_ORDER]
    send_list(wa_id, wt("kind_q", lang), wt("list_choose", lang), rows)


def _set_kind(conn, wa_id: str, st: dict, worker: dict, lang: str, kind: str) -> None:
    eid = st.pop("photo_ev", None)
    if eid is None or kind not in ev.PHOTO_KINDS:
        return
    conn.execute("UPDATE evidence SET subkind=? WHERE id=? AND worker_id=? AND kind='photo'",
                 (kind, eid, worker["id"]))
    send_text(wa_id, wt("photo_saved", lang, kind=wt(f"kind_{kind}", lang)))


def _apply_location(conn, wa_id: str, worker: dict, lang: str, loc: dict) -> None:
    eng = engagements.get(conn, worker["id"], loc.get("eng"))
    if not eng:
        return send_text(wa_id, wt("loc_no_job", lang))
    engagements.update(conn, worker["id"], eng["id"], {"site_lat": loc["lat"], "site_lng": loc["lng"]})
    send_text(wa_id, wt("loc_saved", lang, site=eng.get("site_name") or engagements.label(eng)))


def _on_location(conn, wa_id: str, st: dict, worker: dict, lang: str, msg: dict) -> None:
    l = msg.get("location") or {}
    try:
        loc = {"lat": float(l["latitude"]), "lng": float(l["longitude"])}
    except (KeyError, TypeError, ValueError):
        return send_text(wa_id, wt("unsupported", lang))
    eng = engagements.current(conn, worker["id"])
    if not eng:
        return send_text(wa_id, wt("loc_no_job", lang))
    loc["eng"] = eng["id"]
    if identity.has_consent(conn, worker["id"], "location"):
        return _apply_location(conn, wa_id, worker, lang, loc)
    st["pending_loc"] = loc                              # nothing is saved until the worker says yes
    send_buttons(wa_id, wt("loc_ask", lang), [("loc:yes", wt("btn_yes", lang)), ("loc:no", wt("btn_no", lang))])


def _loc_answer(conn, wa_id: str, st: dict, worker: dict, lang: str, yes: bool) -> None:
    loc = st.pop("pending_loc", None)
    if not loc:
        return
    if not yes:
        return send_text(wa_id, wt("loc_declined", lang))
    identity.record_consent(conn, worker["id"], "location", True, lang, "whatsapp")
    _apply_location(conn, wa_id, worker, lang, loc)


# ------------------------------------------------------------------ reminders

SHORT = {"hi-IN": "hi", "bn-IN": "bn", "od-IN": "or", "ta-IN": "ta", "te-IN": "te", "kn-IN": "kn",
         "ml-IN": "ml", "en-IN": "en"}


def run_reminders(conn, limit: int = MAX_REMINDERS_PER_RUN) -> dict:
    """Overdue-wage nudges. Free-form only inside the 24 h customer service window; otherwise the
    approved template (WHATSAPP_REMINDER_TEMPLATE) or nothing. One per worker per day."""
    out = {"sent_text": 0, "sent_template": 0, "skipped_window": 0, "skipped_dup": 0, "skipped_none": 0,
           "failed": 0, "capped": False}
    if not enabled():
        out["disabled"] = True
        return out
    today = date.today().isoformat()
    try:  # fix5: hearing reminders first (day before / morning of): time-critical, one WhatsApp per worker per day
        from . import fix5
        out["hearing"] = fix5.run_hearing_reminders(conn)
    except Exception:
        log.exception("hearing reminders failed")
    links = conn.execute("SELECT l.* FROM wa_links l JOIN workers w ON w.id=l.worker_id "
                         "WHERE l.active=1 AND w.deletion_requested_at IS NULL ORDER BY l.id").fetchall()
    sent = 0
    for l in links:
        worker = db.get_worker(conn, l["worker_id"])
        if not worker:
            continue
        if conn.execute("SELECT 1 AS x FROM wa_reminders WHERE worker_id=? AND day=?",
                        (worker["id"], today)).fetchone():
            out["skipped_dup"] += 1
            continue
        amount = ledger.summary(conn, worker)["overdue"]["amount"]
        if not amount or amount <= 0:
            out["skipped_none"] += 1
            continue
        try:
            in_window = bool(l["last_inbound_at"]) and now_dt() - datetime.fromisoformat(l["last_inbound_at"]) < WINDOW
        except ValueError:
            in_window = False
        if not in_window and not reminder_template():
            out["skipped_window"] += 1
            continue
        if sent >= limit:
            out["capped"] = True
            break
        try:
            conn.insert("INSERT INTO wa_reminders (worker_id, wa_id, day, mode, sent_at) VALUES (?,?,?,?,?)",
                        (worker["id"], l["wa_id"], today, "text" if in_window else "template", now_iso()))
        except Exception:
            out["skipped_dup"] += 1
            continue
        lang = l["language"]
        amt = f"{int(round(amount)):,}"
        if in_window:
            ok = send_text(l["wa_id"], wt("reminder", lang, amt=amt))
        else:
            params = [amt] if _env("WHATSAPP_REMINDER_TEMPLATE_PARAMS", "0") in ("1", "true") else None
            ok = send_template(l["wa_id"], reminder_template(), SHORT.get(lang, "en"), params)
        if ok:
            sent += 1
            out["sent_text" if in_window else "sent_template"] += 1
        else:
            conn.execute("DELETE FROM wa_reminders WHERE worker_id=? AND day=?", (worker["id"], today))
            out["failed"] += 1
    try:  # welfare-reg: renewal / "you can apply" nudges, same rules (window, one per day, STOP)
        from . import welfare_reg
        out["welfare_reg"] = welfare_reg.run_reminders(conn)
    except Exception:
        log.exception("welfare_reg reminders failed")
    try:  # home: monthly family summary pass (no-op unless FAMILY_SUMMARY_BOT=1)
        from . import home
        out["home"] = home.run_monthly(conn)
    except Exception:
        log.exception("home family summary pass failed")
    return out


# ------------------------------------------------------------------ status

def status(conn) -> dict:
    n = conn.execute("SELECT COUNT(DISTINCT wa_id) AS n FROM wa_links WHERE active=1").fetchone()["n"]
    lw, le = get_meta(conn, "last_webhook"), get_meta(conn, "last_error")
    return {"configured": enabled(), "graph_version": graph_version(), "phone_number_id_set": bool(phone_id()),
            "app_secret_set": bool(app_secret()), "verify_token_set": bool(verify_token()),
            "reminder_template": reminder_template() or None, "demo_link": demo_link_enabled(),
            "linked_numbers": n, "last_webhook_at": lw["v"] if lw else None,
            "last_error": le["v"] if le else None, "last_error_at": le["updated_at"] if le else None,
            "link_secret_dedicated": bool(_env("WHATSAPP_LINK_SECRET") or app_secret() or not ev.dev_key_in_use())}
