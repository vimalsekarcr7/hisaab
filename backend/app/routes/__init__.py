"""Feature routers; each module exposes `router`. main.py includes all of them under /api."""
from . import casework, evidence, identity, ledger_ext, platform, voice_agent
from . import welfare  # welfare:

ROUTERS = [ledger_ext.router, evidence.router, identity.router, casework.router,
           voice_agent.router, platform.router,
           welfare.router]  # welfare:
