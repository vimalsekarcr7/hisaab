"""Feature routers; each module exposes `router`. main.py includes all of them under /api."""
from . import casework, evidence, gang, identity, ledger_ext, platform, voice_agent  # gang: additive
from . import welfare  # welfare:
from . import eval as eval_routes  # accuracy results page
from . import whatsapp  # whatsapp:
from . import proof  # proof:
from . import rules as rules_routes  # rules:
from . import claim as claim_routes  # claim:
from . import welfare_reg  # welfare-reg:
from . import access  # access:
from . import chain  # chain:
from . import fix5  # fix5:
from . import daily as daily_routes  # daily:
from . import settle  # settle:
from . import home  # home:
from .. import utr as utr_mod  # utr:
from . import depth as depth_routes  # depth:
from . import voiceonb as voiceonb_routes  # voiceonb:
from . import sandbox as sandbox_routes  # sandbox:
from . import slip as slip_routes  # slip:

ROUTERS = [ledger_ext.router, evidence.router, identity.router, casework.router,
           voice_agent.router, platform.router,
           welfare.router,  # welfare:
           gang.router,  # gang: additive
           eval_routes.router,
           whatsapp.router,  # whatsapp:
           proof.router,  # proof:
           rules_routes.router,  # rules:
           welfare_reg.router,  # welfare-reg:
           access.router,  # access:
           chain.router,  # chain:
           claim_routes.router,  # claim:
           fix5.router,  # fix5:
           daily_routes.router,  # daily:
           settle.router,  # settle:
           home.router,  # home:
           utr_mod.router,  # utr:
           depth_routes.router,  # depth:
           voiceonb_routes.router,  # voiceonb:
           sandbox_routes.router,  # sandbox:
           slip_routes.router]  # slip:
