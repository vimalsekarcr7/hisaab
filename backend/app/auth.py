"""Authentication guards. Every worker-scoped route calls require_worker_access; caseworker
routes call require_caseworker. Both read `Authorization: Bearer <token>` (tokens are issued by
routes/identity.py and stored hashed in `sessions`).

ENFORCE=False turns both guards into no-ops (tests set it in conftest, see the `auth` marker).
Call these through the module (`auth.require_worker_access(...)`) so they can be monkeypatched.
"""
from typing import Optional

from fastapi import HTTPException, Request

from . import db, identity, usage  # hardening: +usage

ENFORCE = True


def bearer_token(request: Request) -> Optional[str]:
    h = request.headers.get("authorization") or ""
    if h[:7].lower() == "bearer " and h[7:].strip():
        return h[7:].strip()
    return None


def principal(request: Request) -> Optional[dict]:
    """{'kind': 'worker'|'caseworker', 'id': int, 'token': str} for a valid, unexpired token."""
    cached = getattr(request.state, "principal", False)
    if cached is not False:
        return cached
    p = None
    tok = bearer_token(request)
    if tok:
        with db.get_conn() as conn:
            s = identity.lookup_session(conn, tok)
        if s:
            p = {"kind": s["kind"], "id": s["subject_id"], "token": tok}
    request.state.principal = p
    return p


def _export_or_view(request: Request) -> str:
    path = request.url.path
    return "export" if ("complaint" in path or "export" in path or "evidence" in path) else "view"


def _access_gate(worker_id: int) -> None:  # access:
    from . import access  # lazy: access imports auth-adjacent modules
    access.gate(worker_id)


def require_worker_access(request: Request, worker_id: int) -> None:
    """Allow the worker's own token, or a caseworker whose org has an active consented link."""
    usage.set_worker(worker_id)   # hardening: attribute Sarvam usage in this request to the worker
    if not ENFORCE:
        return None
    p = principal(request)
    if not p:
        raise HTTPException(401, "auth_required")
    if p["kind"] == "worker":
        if p["id"] != worker_id:
            raise HTTPException(403, "forbidden")
        _access_gate(worker_id)  # access: a temporary PIN must be changed first
        return None
    with db.get_conn() as conn:
        cw = identity.caseworker_dict(conn, p["id"])
        if not cw:
            raise HTTPException(401, "auth_required")
        if not identity.caseworker_can_access(conn, cw, worker_id):
            raise HTTPException(403, "no_consented_link")
        identity.audit(conn, "caseworker", cw["id"], worker_id, _export_or_view(request),
                       f"{request.method} {request.url.path}", dedupe_seconds=60)


def require_worker_self(request: Request, worker_id: int) -> None:
    """Only the worker themself (a caseworker token is not enough): consent, PIN, deletion."""
    if not ENFORCE:
        return None
    p = principal(request)
    if not p:
        raise HTTPException(401, "auth_required")
    if p["kind"] != "worker" or p["id"] != worker_id:
        raise HTTPException(403, "forbidden")
    _access_gate(worker_id)  # access: a temporary PIN must be changed first


def require_caseworker(request: Request) -> dict:
    """Return {id, org, org_id, name, org_name, is_admin} or raise 401."""
    if not ENFORCE:
        with db.get_conn() as conn:
            return identity.demo_caseworker(conn)
    p = principal(request)
    if not p or p["kind"] != "caseworker":
        raise HTTPException(401, "auth_required")
    with db.get_conn() as conn:
        cw = identity.caseworker_dict(conn, p["id"])
    if not cw:
        raise HTTPException(401, "auth_required")
    return cw
