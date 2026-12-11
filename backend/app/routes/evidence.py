"""Feature router: evidence (original voice, photos, witnesses, custody, anchors, certificate).
Mounted under /api by main.py. Logic lives in app/evidence.py."""
import logging
import time
from collections import defaultdict, deque
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import HTMLResponse

from .. import agent_tools, auth, db, evidence as ev, evidence_text as txt, hooks, usage  # hardening: +usage

log = logging.getLogger("hisaab.evidence")
router = APIRouter()


def _worker(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


def _guard(request: Request, worker_id: int) -> None:
    auth.require_worker_access(request, worker_id)


# ------------------------------------------------------------------ hooks

def _after_transcribe(raw_audio: bytes, mime, worker_id, result: dict) -> None:
    """Keep the original upload, exactly as received (before ffmpeg conversion)."""
    client_hash = result.pop("_client_sha256", None)
    if worker_id is None:
        return
    if len(raw_audio) > ev.MAX_AUDIO_BYTES:
        result["audio_id"] = None
        result["audio_error"] = "too_large"
        return
    with db.get_conn() as conn:
        rec = ev.store_evidence(conn, int(worker_id), "voice", raw_audio, mime or "audio/webm",
                                client_sha256=client_hash, actor="system:transcribe")
    result["audio_id"] = rec["id"]
    result["audio_sha256"] = rec["sha256"]
    result["audio_hash_match"] = rec["hash_match"]
    result["audio_received_at"] = rec["received_at"]


def _complaint_section(conn, worker: dict, official_lang: str) -> str:
    return ev.annex_html(conn, worker, official_lang)


hooks.after_transcribe.append(_after_transcribe)
hooks.before_entry_save.append(ev.before_entry_save)
hooks.after_entry_save.append(ev.after_entry_save)
hooks.complaint_sections.append(_complaint_section)


# ------------------------------------------------------------------ routes: evidence

@router.get("/evidence/ping")
def ping():
    return {"module": "evidence", "ok": True}


def _sniff_image(data: bytes) -> Optional[str]:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"heif"):
        return "image/heic"
    return None


@router.post("/workers/{worker_id}/evidence/photo")
async def upload_photo(worker_id: int, request: Request, file: UploadFile = File(...),
                       kind: str = Form("other"), caption: Optional[str] = Form(None),
                       entry_id: Optional[int] = Form(None), engagement_id: Optional[int] = Form(None),
                       client_sha256: Optional[str] = Form(None)):
    _guard(request, worker_id)
    if kind not in ev.PHOTO_KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(ev.PHOTO_KINDS)}")
    data = await file.read(ev.MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(400, "empty upload")
    if len(data) > ev.MAX_PHOTO_BYTES:
        raise HTTPException(413, "photo too large (max 3 MB); compress it first")
    mime = _sniff_image(data)
    if mime is None:
        raise HTTPException(415, "only JPEG, PNG, WebP or HEIC photos are accepted")
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        if entry_id is not None:
            e = conn.execute("SELECT worker_id FROM entries WHERE id=?", (entry_id,)).fetchone()
            if not e or e["worker_id"] != worker_id:
                raise HTTPException(404, "entry not found")
        with conn.transaction():
            return ev.store_evidence(conn, worker_id, "photo", data, mime, subkind=kind,
                                     client_sha256=client_sha256, caption=caption, entry_id=entry_id,
                                     engagement_id=engagement_id, actor=f"worker:{worker_id}")


@router.get("/workers/{worker_id}/evidence")
def list_evidence(worker_id: int, request: Request, entry_id: Optional[int] = None,
                  include_withdrawn: bool = False):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return ev.list_evidence(conn, worker_id, entry_id, include_withdrawn)


@router.get("/workers/{worker_id}/evidence/summary")
def evidence_summary(worker_id: int, request: Request):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return ev.summary(conn, worker_id)


@router.get("/workers/{worker_id}/evidence/certificate", response_class=HTMLResponse)
def certificate(worker_id: int, request: Request):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        worker = _worker(conn, worker_id)
        with conn.transaction():
            return HTMLResponse(ev.certificate_html(conn, worker))


@router.get("/workers/{worker_id}/evidence/{evidence_id}")
def evidence_meta(worker_id: int, evidence_id: int, request: Request):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        row = ev.get_with_data(conn, worker_id, evidence_id)
        row.pop("data")
        return ev._public(row)


@router.get("/workers/{worker_id}/evidence/{evidence_id}/file")
def evidence_file(worker_id: int, evidence_id: int, request: Request, quiet: bool = False):
    """Stream the stored bytes back. `quiet=1` (timeline thumbnails) skips the 'viewed' log line."""
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        row = ev.get_with_data(conn, worker_id, evidence_id)
        if not quiet:
            ev.custody(conn, evidence_id, "viewed", f"worker:{worker_id}")
    mime = (row["mime"] or "").split(";")[0].strip().lower()
    safe = mime if (mime.startswith("audio/") or mime in ev.PHOTO_MIMES) else "application/octet-stream"
    # the stored mime is client supplied: never let a browser sniff or run it
    headers = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
               "Cache-Control": "private, max-age=3600", "X-Evidence-SHA256": row["sha256"],
               "Content-Disposition": f'inline; filename="evidence-{evidence_id}"'}
    return Response(content=row["data"], media_type=safe, headers=headers)


@router.post("/workers/{worker_id}/evidence/{evidence_id}/withdraw")
def withdraw_evidence(worker_id: int, evidence_id: int, request: Request):
    """Soft delete only. The bytes and hashes stay (deletion escrow is the identity feature)."""
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        with conn.transaction():
            return ev.withdraw(conn, worker_id, evidence_id, f"worker:{worker_id}")


@router.get("/workers/{worker_id}/evidence/{evidence_id}/custody")
def evidence_custody(worker_id: int, evidence_id: int, request: Request):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return ev.custody_log(conn, worker_id, evidence_id)


# ------------------------------------------------------------------ routes: witnesses

@router.post("/workers/{worker_id}/entries/{entry_id}/witness")
def request_witness(worker_id: int, entry_id: int, request: Request, lang: Optional[str] = None):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        return ev.create_witness(conn, _worker(conn, worker_id), entry_id, lang)


@router.get("/workers/{worker_id}/entries/{entry_id}/witnesses")
def entry_witnesses(worker_id: int, entry_id: int, request: Request):
    _guard(request, worker_id)
    with db.get_conn() as conn:
        _worker(conn, worker_id)
        return ev.witnesses_for_entry(conn, worker_id, entry_id)


_fails = defaultdict(deque)   # ip -> timestamps of unknown-code lookups
_FAIL_LIMIT, _FAIL_WINDOW = 30, 600


def _rate_check(request: Request) -> str:
    ip = (request.client.host if request.client else "?")
    q = _fails[ip]
    now = time.time()
    while q and now - q[0] > _FAIL_WINDOW:
        q.popleft()
    if len(q) >= _FAIL_LIMIT:
        raise HTTPException(429, "too many wrong codes, try again later")
    return ip


def _witness_call(request: Request, fn):
    usage.rate_limit(request, "witness", None, "hi-IN")  # hardening: DB-backed, shared across instances
    ip = _rate_check(request)
    try:
        return fn()
    except HTTPException as exc:
        if exc.status_code == 404:
            _fails[ip].append(time.time())
        raise


@router.get("/witness/{code}")
def witness_info(code: str, request: Request):
    """Public: unguessable code only; returns the entry's own summary and nothing else."""
    def go():
        with db.get_conn() as conn:
            return ev.witness_public(conn, code)
    return _witness_call(request, go)


@router.post("/witness/{code}/confirm")
async def witness_confirm(code: str, request: Request, name: str = Form(""),
                          phone: Optional[str] = Form(None), voice: Optional[UploadFile] = File(None),
                          client_sha256: Optional[str] = Form(None)):
    audio = await voice.read(ev.MAX_AUDIO_BYTES + 1) if voice is not None else None
    if audio is not None and len(audio) > ev.MAX_AUDIO_BYTES:
        raise HTTPException(413, "voice confirmation too large (max 2 MB)")
    mime = (voice.content_type if voice is not None else None) or "audio/webm"

    def go():
        with db.get_conn() as conn:
            return ev.witness_confirm(conn, code, name, phone, audio or None, mime, client_sha256)
    return _witness_call(request, go)


# ------------------------------------------------------------------ routes: anchors

@router.get("/evidence/anchors")
def anchors(limit: int = 60):
    with db.get_conn() as conn:
        ev.ensure_anchors(conn)
        return {"anchors": ev.list_anchors(conn, max(1, min(limit, 400))),
                "today_provisional": ev.provisional_today(conn),
                "signing_key_is_dev_key": ev.dev_key_in_use()}


@router.post("/evidence/anchors/seal")
def seal_anchors():
    """Seal every unsealed day including today (cron / manual). Idempotent."""
    with db.get_conn() as conn:
        ev.ensure_anchors(conn, include_today=True)
        return {"anchors": ev.list_anchors(conn, 5)}


# ------------------------------------------------------------------ voice agent tools

def _lang(worker: dict, args: dict) -> str:
    return args.get("language") or worker["language"]


def _add_photo(conn, worker, args):
    kind = args.get("kind") if args.get("kind") in ev.PHOTO_KINDS else "other"
    return {"ok": True, "speak": dict(txt.SPEAK["photo_open"]),
            "ui": {"go": "evidence", "evidence_action": "add_photo", "kind": kind},
            "data": {"kind": kind}}


def _list_evidence(conn, worker, args):
    s = ev.summary(conn, worker["id"])
    t = s["totals"]
    if not (t["voice"] or t["photo"] or t["witnesses"]):
        return {"ok": True, "speak": dict(txt.SPEAK["list_none"]), "data": s}
    speak = {code: txt.say("list_counts", code, v=t["voice"], p=t["photo"], w=t["witnesses"])
             for code in txt.LANGS}
    return {"ok": True, "speak": speak, "ui": {"go": "evidence"}, "data": s}


def _latest_entry(conn, worker_id: int, entry_id=None):
    if entry_id:
        return conn.execute("SELECT id, work_date FROM entries WHERE id=? AND worker_id=?",
                            (entry_id, worker_id)).fetchone()
    return conn.execute("SELECT id, work_date FROM entries WHERE worker_id=? ORDER BY id DESC LIMIT 1",
                        (worker_id,)).fetchone()


def _witness_preview(conn, worker, args):
    entry = _latest_entry(conn, worker["id"], args.get("entry_id"))
    if not entry:
        return {"ok": False, "speak": dict(txt.SPEAK["witness_noentry"]), "data": {}}
    speak = {c: txt.say("witness_ask", c, date=entry["work_date"]) for c in txt.LANGS}
    return {"ok": True, "speak": speak,
            "data": {"needs_confirmation": True,
                     "pending": {"tool": "request_witness", "args": {"entry_id": entry["id"]}}}}


def _witness_commit(conn, worker, args):
    entry = _latest_entry(conn, worker["id"], args.get("entry_id"))
    if not entry:
        return {"ok": False, "speak": dict(txt.SPEAK["witness_noentry"]), "data": {}}
    w = ev.create_witness(conn, worker, entry["id"])
    spaced = " ".join(w["code"])
    speak = {c: txt.say("witness_code", c, code=spaced) for c in txt.LANGS}
    return {"ok": True, "speak": speak,
            "ui": {"go": "evidence", "evidence_action": "share_witness", "code": w["code"],
                   "share_path": w["share_path"], "entry_id": entry["id"]},
            "data": w}


def _play_voice(conn, worker, args):
    eid = args.get("evidence_id")
    if eid:
        row = conn.execute("SELECT id FROM evidence WHERE id=? AND worker_id=? AND kind='voice' "
                           "AND withdrawn=0", (eid, worker["id"])).fetchone()
    else:
        row = conn.execute("SELECT id FROM evidence WHERE worker_id=? AND kind='voice' AND withdrawn=0 "
                           "ORDER BY id DESC LIMIT 1", (worker["id"],)).fetchone()
    if not row:
        return {"ok": False, "speak": dict(txt.SPEAK["play_none"]), "data": {}}
    return {"ok": True, "speak": dict(txt.SPEAK["play_open"]),
            "ui": {"go": "evidence", "evidence_action": "play", "evidence_id": row["id"]},
            "data": {"evidence_id": row["id"]}}


agent_tools.register(agent_tools.Tool(
    name="add_photo_evidence",
    description="Open the camera so the worker can photograph evidence: a UPI payment receipt, wage "
                "slip, site board, attendance register, notice board or an injury.",
    parameters={"type": "object", "properties": {
        "kind": {"type": "string", "enum": list(ev.PHOTO_KINDS)}}, "required": []},
    handler=_add_photo,
    examples=["UPI ka screenshot save karo", "फोटो खींचना है", "take a photo of my payment slip",
              "சம்பள சீட்டை படம் எடு"]))

agent_tools.register(agent_tools.Tool(
    name="list_evidence",
    description="Tell the worker how many voice notes, photos and co-worker confirmations are saved.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_list_evidence,
    examples=["Mere paas kitne saboot hain?", "मेरे सबूत दिखाओ", "How much evidence do I have?"]))

agent_tools.register(agent_tools.Tool(
    name="request_witness",
    description="Create a short code and share link so a co-worker can confirm the worker's entry "
                "(latest entry unless entry_id is given). Read back and wait for yes before creating.",
    parameters={"type": "object", "properties": {"entry_id": {"type": "integer"}}, "required": []},
    handler=_witness_preview, commit=_witness_commit, confirm=True,
    examples=["Saathi se confirm karwana hai", "साथी से पुष्टि करवाओ", "Ask my co-worker to confirm"]))

agent_tools.register(agent_tools.Tool(
    name="play_my_voice_note",
    description="Play back the worker's saved original voice note (latest one unless evidence_id is given).",
    parameters={"type": "object", "properties": {"evidence_id": {"type": "integer"}}, "required": []},
    handler=_play_voice,
    examples=["Meri awaaz sunao", "मेरा आवाज़ नोट चलाओ", "Play my voice note"]))
