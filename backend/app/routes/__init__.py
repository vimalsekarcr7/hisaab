"""Feature routers; each module exposes `router`. main.py includes all of them under /api."""
from . import casework, evidence, gang, identity, ledger_ext, platform, voice_agent  # gang: additive

ROUTERS = [ledger_ext.router, evidence.router, identity.router, casework.router,
           voice_agent.router, platform.router,
           gang.router]  # gang: additive
