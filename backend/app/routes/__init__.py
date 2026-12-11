"""Feature routers; each module exposes `router`. main.py includes all of them under /api."""
from . import casework, evidence, gang, identity, ledger_ext, platform, voice_agent  # gang: additive
from . import welfare  # welfare:
from . import eval as eval_routes  # accuracy results page
from . import whatsapp  # whatsapp:
from . import welfare_reg  # welfare-reg:

ROUTERS = [ledger_ext.router, evidence.router, identity.router, casework.router,
           voice_agent.router, platform.router,
           welfare.router,  # welfare:
           gang.router,  # gang: additive
           eval_routes.router,
           welfare_reg.router,  # welfare-reg:
           whatsapp.router]  # whatsapp:
