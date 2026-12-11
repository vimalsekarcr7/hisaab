"""Feature router: platform (PWA assets, offline-sync idempotency, runtime info).
Mounted under /api by main.py; `root_router` is mounted at the site root (sw.js, manifest)."""
import contextvars
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from .. import __version__, auth, db, hooks, legal, usage  # hardening: +auth, legal, usage
from ..config import settings

router = APIRouter()
root_router = APIRouter()

# client_id of the entry being saved in this request (add_entry drops unknown keys)
_pending_cid = contextvars.ContextVar("hisaab_pending_client_id", default=None)


# ------------------------------------------------------------ offline sync idempotency

def _client_id(data: dict):
    cid = data.get("client_id")
    if cid is None or str(cid).strip() == "":
        return None
    cid = str(cid).strip()
    if len(cid) > 80:
        raise HTTPException(422, "client_id too long")
    return cid


def reject_duplicate(conn, worker, data):
    """before_entry_save: an entry queued offline may be retried; never save it twice."""
    cid = _client_id(data)
    _pending_cid.set(cid)
    if not cid:
        return
    row = conn.execute("SELECT id FROM entries WHERE client_id=?", (cid,)).fetchone()
    if row:
        _pending_cid.set(None)
        raise HTTPException(409, {"error": "duplicate", "message": "already saved",
                                  "entry_id": row["id"]})


def store_client_id(conn, worker, saved):
    """after_entry_save (same transaction): remember client_id. Not part of the hash chain."""
    cid = _pending_cid.get()
    _pending_cid.set(None)
    if cid:
        conn.execute("UPDATE entries SET client_id=? WHERE id=?", (cid, saved["id"]))
        saved["client_id"] = cid


hooks.before_entry_save.append(reject_duplicate)
hooks.after_entry_save.append(store_client_id)


# ------------------------------------------------------------ info

def _build() -> str:
    for k in ("HISAAB_BUILD", "VERCEL_GIT_COMMIT_SHA", "GIT_COMMIT"):
        v = os.environ.get(k, "").strip()
        if v:
            return v[:12]
    return "dev"


@router.get("/platform/info")
def info():
    """Which database is live, app version and build. No secrets."""
    with db.get_conn() as conn:
        dialect = conn.dialect
    from .. import whatsapp  # whatsapp:
    return {"db": dialect, "version": __version__, "build": _build(), "whatsapp": whatsapp.enabled(),
            "voice": usage.voice_flag()}  # hardening: ok | degraded | over_budget


@router.get("/platform/usage")  # hardening: admin helpdesk only
def sarvam_usage(request: Request):
    cw = auth.require_caseworker(request)
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    return usage.report()


@router.get("/platform/ping")
def ping():
    return {"module": "platform", "ok": True}


# ------------------------------------------------------------ PWA files at the site root

def _front_file(name: str) -> Path:
    p = settings.frontend_dir / name
    if not p.is_file():
        raise HTTPException(404, "not found")
    return p


@root_router.get("/sw.js", include_in_schema=False)
def service_worker():
    # never cached: browsers re-check it to roll out a new app version
    return FileResponse(_front_file("sw.js"), media_type="application/javascript",
                        headers={"Cache-Control": "no-cache, max-age=0",
                                 "Service-Worker-Allowed": "/"})


@root_router.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(_front_file("manifest.webmanifest"),
                        media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


# hardening: public legal pages (contact filled in from PRIVACY_CONTACT_EMAIL / PRIVACY_CONTACT_NAME)
def _legal_page(name: str):
    def page():
        body = legal.render(name)
        if body is None:
            raise HTTPException(404, "not found")
        return HTMLResponse(body, headers={"Cache-Control": "public, max-age=300"})
    return page


for _n in legal.PAGES:
    root_router.add_api_route("/" + _n, _legal_page(_n), methods=["GET"], include_in_schema=False)
