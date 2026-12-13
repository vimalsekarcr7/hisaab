"""Hisaab FastAPI app: JSON API under /api, static frontend at /."""
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import (__version__, audio, auth, casework, complaint, db, extractor, hooks, i18n, identity,
               ledger,
               langdetect, sarvam, seed, usage, usage_text, wages)  # hardening: +usage, usage_text
from .config import settings
from .models import EntryIn, ExtractIn, TtsIn, WorkerIn
from .routes import ROUTERS
from .routes import platform as platform_routes
from .samples import public_samples
from . import langpack  # lang: new-language text overlays + Hindi fallback

langpack.apply()  # lang:

log = logging.getLogger("hisaab")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    if settings.demo_seed:
        try:
            seed.seed_demo()
        except Exception:  # never block startup on demo data
            log.exception("demo seed failed")
        try:
            identity.seed_identity()  # demo Hisaab ID/PIN + demo helpdesk caseworker
        except Exception:
            log.exception("identity seed failed")
        try:
            casework.ensure_demo()    # demo helpdesk link + two cases for the dashboard
        except Exception:
            log.exception("casework demo seed failed")
    yield


app = FastAPI(title="Hisaab", version=__version__, lifespan=lifespan)
api = APIRouter(prefix="/api")


@app.middleware("http")
async def _doc_back_bar(request: Request, call_next):
    """docnav: every printable page under /api gets a "Back to Hisaab" button (see docnav.py)."""
    resp = await call_next(request)
    if not request.url.path.startswith("/api/") or "text/html" not in resp.headers.get("content-type", ""):
        return resp
    from starlette.responses import Response
    from . import docnav
    body = b"".join([chunk async for chunk in resp.body_iterator])
    try:
        html = docnav.inject(body.decode("utf-8"))
        body = html.encode("utf-8")
    except UnicodeDecodeError:
        pass
    out = Response(body, status_code=resp.status_code)
    out.raw_headers = [(k, v) for k, v in resp.raw_headers if k.lower() != b"content-length"] + \
        [(b"content-length", str(len(body)).encode())]
    return out


# ------------------------------------------------------------ error handling

@app.exception_handler(sarvam.KeyNotSet)
async def _key_not_set(_: Request, exc: sarvam.KeyNotSet):
    return JSONResponse(status_code=503, content={
        "error": "key_not_set", "message": "SARVAM_API_KEY not set — use a demo sample"})


@app.exception_handler(sarvam.SarvamUnavailable)  # hardening: degraded / over budget / quota
async def _voice_limited(_: Request, exc: sarvam.SarvamUnavailable):
    return _voice_limited_response(exc.reason, None)


def _voice_limited_response(reason: str, lang):  # hardening:
    lang = lang or "hi-IN"
    return JSONResponse(status_code=429, content={
        "error": "voice_limited", "reason": reason, "message": usage_text.for_reason(reason, lang)})


@app.exception_handler(sarvam.SarvamError)
async def _provider_error(_: Request, exc: sarvam.SarvamError):
    return JSONResponse(status_code=502, content={"error": "provider_error", "message": str(exc)})


@app.exception_handler(HTTPException)
async def _http_error(_: Request, exc: HTTPException):
    if isinstance(exc.detail, dict):  # structured errors, e.g. {"error": "duplicate", "entry_id": 7}
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(status_code=exc.status_code,
                        content={"error": "http_error", "message": str(exc.detail)})


def _worker_or_404(conn, worker_id: int) -> dict:
    w = db.get_worker(conn, worker_id)
    if not w:
        raise HTTPException(404, "worker not found")
    return w


# ------------------------------------------------------------------ meta

@api.get("/health")
def health():
    from . import whatsapp  # whatsapp:
    return {"status": "ok", "sarvam_key_set": settings.sarvam_key_set, "version": __version__,
            "whatsapp": whatsapp.enabled(), "voice": usage.voice_flag()}  # hardening: voice ok|degraded|over_budget


@api.get("/config")
def config():
    return {"worker_languages": i18n.WORKER_LANGUAGES, "cities": wages.CITIES,
            "sarvam_key_set": settings.sarvam_key_set,
            "keypad_threshold": settings.keypad_threshold,   # voice-accuracy
            "min_wage_note": wages.MIN_WAGE_NOTE}


@api.get("/samples")
def samples():
    return public_samples()


# ------------------------------------------------------------------ workers

@api.get("/workers")
def list_workers():
    with db.get_conn() as conn:
        return conn.execute("SELECT * FROM workers WHERE deletion_requested_at IS NULL AND hidden=0 "
                            "ORDER BY id").fetchall()


@api.post("/workers")
def create_worker(body: WorkerIn):
    city = wages.city_info(body.city)["name"]  # normalise; unknown -> Bengaluru
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    with db.get_conn() as conn:
        new_id = conn.insert(
            "INSERT INTO workers (name, language, city, phone, created_at) VALUES (?,?,?,?,?)",
            (body.name.strip(), body.language, city, body.phone, now))
        return db.get_worker(conn, new_id)


@api.get("/workers/{worker_id}")
def get_worker(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return _worker_or_404(conn, worker_id)


# ------------------------------------------------------------------ speech

@api.post("/transcribe")
async def transcribe(request: Request, audio_file: UploadFile = File(..., alias="audio"),
                     language: str = Form("unknown"), worker_id: Optional[int] = Form(None),
                     client_sha256: Optional[str] = Form(None),
                     auto_detect: bool = Form(False)):  # langdetect: client setting "detect my language"
    if worker_id is not None:
        auth.require_worker_access(request, worker_id)
    else:
        _attach_principal(request)  # hardening:
    usage.rate_limit(request, "transcribe", worker_id, language if language in usage_text.LIMIT else None)  # hardening:
    if not settings.sarvam_key_set:
        raise sarvam.KeyNotSet()
    raw = await audio_file.read()
    if not raw:
        raise HTTPException(400, "empty audio upload")
    if len(raw) > 2 * 1024 * 1024:  # evidence feature keeps the original; Vercel body limit is 4.5 MB
        raise HTTPException(413, "audio too large (max 2 MB, about 30 s)")
    data, name, mime = audio.to_wav16k(raw, audio_file.filename or "audio.webm")
    try:  # hardening: quota / budget / degraded -> friendly 429 in the worker's language, no Sarvam call
        result = sarvam.stt(data, name, mime, "unknown" if auto_detect else language)  # langdetect:
    except sarvam.SarvamUnavailable as exc:
        return _voice_limited_response(exc.reason, language if language in usage_text.LIMIT else _wlang(worker_id))
    out = {"transcript": result["transcript"], "language_code": result["language_code"],
           "source": "sarvam"}
    if auto_detect:  # langdetect: decide the working language of this turn (policy in langdetect.py)
        r = langdetect.resolve(language, result["language_code"], result.get("language_probability"),
                               result["transcript"])
        out.update(language_used=r["language_used"], language_probability=r["language_probability"],
                   language_reason=r["reason"])
    else:
        out["language_used"] = language if language in langdetect.SUPPORTED else None
    if client_sha256:
        out["_client_sha256"] = client_sha256  # read (and removed) by the evidence hook
    hooks.run_after_transcribe(raw, audio_file.content_type or mime, worker_id, out)
    out.pop("_client_sha256", None)
    return out


def _attach_principal(request: Request):  # hardening: attribute usage to the logged-in worker (token)
    try:
        p = auth.principal(request)
        if p and p["kind"] == "worker":
            usage.set_worker(p["id"])
    except Exception:
        pass


def _wlang(worker_id):  # hardening:
    return usage._worker_lang(worker_id) if worker_id else None


@api.post("/tts")
def tts(body: TtsIn, request: Request):
    """Without a key (or on provider failure) tell the client to use browser speech."""
    _attach_principal(request)
    usage.rate_limit(request, "tts", usage.current_worker(), body.language if body.language in usage_text.LIMIT else None)  # hardening:
    if not settings.sarvam_key_set or not body.text.strip():
        return {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}
    try:
        return {"audio_base64": sarvam.tts(body.text, body.language), "mime": "audio/wav",
                "fallback": None}
    except sarvam.SarvamError as exc:
        log.warning("TTS failed, falling back to browser: %s", exc)
        return {"audio_base64": None, "mime": "audio/wav", "fallback": "browser"}


# ------------------------------------------------------------------ extract + save

@api.post("/extract")
def extract(body: ExtractIn, request: Request):
    auth.require_worker_access(request, body.worker_id)
    usage.rate_limit(request, "extract", body.worker_id)  # hardening:
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, body.worker_id)
    # read back in the language the worker spoke (UI language), so text and voice match
    worker_codes = {l["code"] for l in i18n.WORKER_LANGUAGES}
    lang = body.language if body.language in worker_codes else worker["language"]
    draft, source = extractor.extract(body.transcript, lang)
    with db.get_conn() as rconn:  # rules: table lookup, same figure by default
        min_daily = wages.min_daily_wage(rconn, worker["city"], draft.get("work_date"))
    day_wage = (draft["amount_paid"] or 0) + (draft["amount_pending"] or 0)
    check = wages.wage_check(min_daily, draft["hours"], day_wage)
    text = i18n.confirmation_text(lang, draft, check["shortfall"])
    if draft.get("entry_type") not in (None, "work"):   # money-flow types read back in their own words
        from . import ledger_text
        text = ledger_text.read_back(lang, draft["entry_type"], draft)
    return {"draft": draft, "missing_fields": extractor.missing_fields(draft),
            "confirmation_text": text, "source": source, "wage_check": check}


@api.post("/entries")
def save_entry(body: EntryIn, request: Request):
    auth.require_worker_access(request, body.worker_id)
    data = body.model_dump()
    if data.get("entry_type") == "injury":   # must go through /workers/{id}/injuries (writes the record too)
        raise HTTPException(422, "record injuries via /api/workers/{id}/injuries")
    ledger.validate_entry(data)  # fail fast (422) before touching the DB
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, body.worker_id)
        return ledger.save_entry(conn, worker, data)


@api.get("/workers/{worker_id}/entries")
def entries(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker_or_404(conn, worker_id)
        return ledger.list_entries(conn, worker_id)


@api.get("/workers/{worker_id}/summary")
def summary(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        return ledger.summary(conn, _worker_or_404(conn, worker_id))


@api.get("/workers/{worker_id}/verify")
def verify(worker_id: int, request: Request):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        _worker_or_404(conn, worker_id)
        return ledger.verify(conn, worker_id)


# ------------------------------------------------------------------ complaint

def _official_lang(worker: dict, requested):
    if requested in wages.OFFICIAL_LANGUAGES:
        return requested
    return wages.city_info(worker["city"])["official_language"]


def _period(entries_list):
    dates = [e["work_date"] for e in entries_list]
    return (min(dates), max(dates)) if dates else ("-", "-")


@api.get("/workers/{worker_id}/complaint", response_class=HTMLResponse)
def complaint_page(worker_id: int, request: Request, official_language: str = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, worker_id)
        rows = ledger.list_entries(conn, worker_id, newest_first=False)
        summ = ledger.summary(conn, worker)
        ver = ledger.verify(conn, worker_id)
        official = _official_lang(worker, official_language)
        extra_html = hooks.run_complaint_sections(conn, worker, official)
        ctx = casework.claim_context(conn, worker, rows, summ)   # who employed whom, s.17, wage dataset
    start, end = _period(rows)
    stmts = complaint.build_statements(worker, summ, start, end, official, ctx["employer"])
    return HTMLResponse(complaint.render(worker, rows, summ, ver, official, stmts,
                                         extra_html=extra_html, ctx=ctx))


@api.post("/workers/{worker_id}/complaint/link")
def complaint_link(worker_id: int, request: Request, official_language: str = None):
    """pdflink: a short-lived signed URL for the printable complaint, so a new tab (or the phone's
    browser, from the Android app) can open it without the bearer token."""
    auth.require_worker_access(request, worker_id)
    from . import whatsapp as _wa
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, worker_id)
        official = _official_lang(worker, official_language)
    return {"url": f"/api/whatsapp/view/{_wa.make_token(worker_id, 'claim:' + official, ttl=600)}", "expires_in": 600}


@api.get("/workers/{worker_id}/complaint/summary")
def complaint_summary(worker_id: int, request: Request, official_language: str = None):
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        worker = _worker_or_404(conn, worker_id)
        rows = ledger.list_entries(conn, worker_id, newest_first=False)
        summ = ledger.summary(conn, worker)
        employer = casework.engagement_info(conn, worker_id, rows)
    start, end = _period(rows)
    return {"spoken_summary": i18n.complaint_spoken(worker["language"], summ),
            "whatsapp_text": complaint.whatsapp_text(worker, summ, start, end, worker["language"], employer),
            "official_language": _official_lang(worker, official_language)}


app.include_router(api)
for _r in ROUTERS:  # feature routers (backend/app/routes/*), all under /api
    app.include_router(_r, prefix="/api")
app.include_router(platform_routes.root_router)  # /sw.js and /manifest.webmanifest at the root


# ------------------------------------------------------------------ frontend

_front = settings.frontend_dir
if _front.is_dir():
    # html=True serves index.html for "/" and for directory paths
    app.mount("/", StaticFiles(directory=str(_front), html=True), name="frontend")
else:
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def no_frontend():
        return ("<h1>Hisaab API is running</h1><p>Frontend folder not found "
                f"({_front}). See <a href='/docs'>/docs</a>.</p>")
