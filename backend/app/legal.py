"""hardening: public privacy policy, terms and data-deletion pages (frontend/*.html).

The pages are static files, but the grievance contact is filled in here from the environment so no
personal email is ever hardcoded:
  PRIVACY_CONTACT_EMAIL, PRIVACY_CONTACT_NAME   (both optional)
With neither set the pages say "Contact the operator through the helpdesk" and a warning is logged.
"""
import html
import logging
import re
from typing import Optional

from .config import _get, settings

log = logging.getLogger("hisaab")

PAGES = ("privacy.html", "terms.html", "data-deletion.html")
_EMAIL = re.compile(r"^[^\s@<>\"']+@[^\s@<>\"']+\.[^\s@<>\"']+$")
_warned = False

FALLBACK = {"en": "Contact the operator through the helpdesk.",
            "hi": "हेल्पडेस्क के माध्यम से ऑपरेटर से संपर्क करें।"}
LABEL = {"en": ("Grievance contact", "Email"), "hi": ("शिकायत के लिए संपर्क", "ईमेल")}


def contact() -> dict:
    name = _get("PRIVACY_CONTACT_NAME")[:120]
    email = _get("PRIVACY_CONTACT_EMAIL")[:160]
    if email and not _EMAIL.match(email):
        email = ""
    return {"name": name, "email": email}


def contact_html(lang: str) -> str:
    global _warned
    c = contact()
    if not c["name"] and not c["email"]:
        if not _warned:
            log.warning("PRIVACY_CONTACT_EMAIL / PRIVACY_CONTACT_NAME are not set: the privacy pages tell "
                        "people to contact the operator through the helpdesk. Set them before a public launch.")
            _warned = True
        return f"<b>{html.escape(FALLBACK[lang])}</b>"
    who, mail = LABEL[lang]
    parts = [f"<b>{html.escape(who)}:</b>"]
    if c["name"]:
        parts.append(html.escape(c["name"]))
    if c["email"]:
        e = html.escape(c["email"], quote=True)
        parts.append(f'{html.escape(mail)}: <a href="mailto:{e}">{e}</a>')
    if not (c["name"] and c["email"]):
        parts.append(html.escape(FALLBACK[lang]))
    return "<br>".join(parts)


def render(name: str) -> Optional[str]:
    if name not in PAGES:
        return None
    p = settings.frontend_dir / name
    if not p.is_file():
        return None
    return (p.read_text(encoding="utf-8")
            .replace("{{CONTACT_EN}}", contact_html("en"))
            .replace("{{CONTACT_HI}}", contact_html("hi")))
