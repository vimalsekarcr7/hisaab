"""lang: translation overlays for the new worker languages (mr-IN, gu-IN, pa-IN, as-IN).

Why overlays: the per-module text tables (ledger_text, welfare_text, ...) belong to other features, are edited
by other people at the same time and have their own "all 8 languages present" tests. Translations for the new
languages therefore live HERE, one file per target module (backend/app/langpack/<module>.py, e.g.
langpack/ledger_text.py), and are attached to the target's tables at start-up by apply(). The existing tables
are never modified; lookups go through languages.pick(), which tries the overlay, then Hindi, then English.

An overlay file defines module-level UPPERCASE dicts with the SAME NAMES and SAME SHAPE as the target's tables,
holding only the new-language leaves, e.g. for voice_agent_text.TEXT = {"ask_amount": {"hi-IN": ...}}:

    TEXT = {"ask_amount": {"mr-IN": "किती पैसे मिळाले?", "gu-IN": "...", "pa-IN": "...", "as-IN": "..."}}

Short-keyed tables ({"hi": ..., "en": ...}) use "mr" / "gu" / "pa" / "as" as leaf keys. A key missing in the
overlay simply falls back to Hindi at lookup time, so a half-finished pack never breaks anything.

See docs/dev/LANGUAGES.md ("Adding a language / strings file").
"""
import importlib
import logging

from .. import languages

log = logging.getLogger("hisaab.langpack")

# modules that have an overlay file (langpack/<name with . -> _>.py)
MODULES = ["i18n", "ledger_text", "gang_text", "evidence_text", "welfare_text", "whatsapp_text",
           "voice_agent_text", "voice_correction_text", "usage_text", "identity_notice", "agent_tools",
           "casework_text", "voice_agent", "samples", "legal", "routes.identity", "routes.ledger_ext"]

_done = False


def is_leaf_table(o) -> bool:
    """True when every key of o is a language code or short code (so o holds translations, not structure)."""
    return isinstance(o, dict) and bool(o) and all(
        k in languages.BY_CODE or k in languages.SHORT.values() for k in o)


def register_overlay(target, overlay) -> int:
    """Walk target and overlay in parallel; attach each leaf overlay to the matching target table."""
    n = 0
    if not (isinstance(target, dict) and isinstance(overlay, dict)):
        return 0
    if is_leaf_table(overlay):
        languages.register(target, overlay)
        return 1
    for k, v in overlay.items():
        if k in target:
            n += register_overlay(target[k], v)
        else:
            log.warning("langpack: key %r not found in target table", k)
    return n


def apply() -> None:
    """Idempotent. Called once from app.main."""
    global _done
    if _done:
        return
    _done = True
    for name in MODULES:
        try:
            pack = importlib.import_module(f"app.langpack.{name.replace('.', '_')}")
        except ModuleNotFoundError:
            continue
        try:
            mod = importlib.import_module(f"app.{name}")
        except Exception as exc:   # a module that cannot import is not ours to break
            log.warning("langpack: cannot import %s: %s", name, exc)
            continue
        for tname in dir(pack):
            if tname.startswith("_") or not tname.isupper():
                continue
            tgt = getattr(mod, tname, None) or getattr(mod, "_" + tname, None)   # private tables: pack name without the underscore
            ov = getattr(pack, tname)
            if not isinstance(ov, dict):
                continue
            if isinstance(tgt, dict):
                register_overlay(tgt, ov)
            else:
                log.warning("langpack: %s.%s is not a dict table", name, tname)
