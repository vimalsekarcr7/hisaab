"""Auth placeholders. The identity agent implements these two functions; every
worker-scoped route already calls require_worker_access, and caseworker routes
should depend on require_caseworker."""
from fastapi import Request


def require_worker_access(request: Request, worker_id: int) -> None:
    """Raise HTTPException(401/403) unless the caller may act on this worker. No-op for now."""
    return None


def require_caseworker(request: Request) -> dict:
    """Return the authenticated caseworker, or raise HTTPException(401/403)."""
    return {"id": 0, "org": "demo", "name": "Demo caseworker"}
