"""lang: every per-language text table has translations for the new languages (mr, gu, pa, as), with the same
{placeholders} as the Hindi text. Overlays live in backend/app/langpack/<module>.py (see its docstring).

`python -m pytest tests/test_lang_coverage.py -q -k <module>` lists what is still missing for one module.
Tables not translated yet answer in Hindi (never an error). A pack file that sets COMPLETE = True promises it
covers everything in its module; the test then fails on any gap.
"""
import importlib
import re

import pytest

from app import langpack, languages
import app.main  # noqa: F401  (runs langpack.apply())

NEW = languages.NEW_CODES
NEW_SHORT = tuple(languages.SHORT[c] for c in NEW)
_PH = re.compile(r"\{(\w+)\}")

def _leaf_tables(mod):
    """Yield (path, table) for every dict in the module whose keys are the 8 original full codes or shorts."""
    seen = set()
    full8 = {"hi-IN", "en-IN", "bn-IN", "ta-IN"}
    short8 = {"hi", "en", "bn", "ta"}

    def walk(path, v, depth=0):
        if id(v) in seen or depth > 6:
            return
        seen.add(id(v))
        if isinstance(v, dict):
            ks = set(v)
            if full8 <= ks or short8 <= ks:
                yield path, v
                return
            for k, x in v.items():
                yield from walk(f"{path}[{k!r}]", x, depth + 1)

    for name, val in vars(mod).items():
        if name.startswith("_") or not name.isupper() or name in ("LANG_NAMES", "LANG_SHORT"):   # these come from languages.py
            continue
        yield from walk(name, val)


def _texts(v):
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [t for x in v for t in _texts(x)]
    if isinstance(v, dict):
        return [t for x in v.values() for t in _texts(x)]
    return []


def _missing(modname):
    mod = importlib.import_module(f"app.{modname}")
    out = []
    for path, table in _leaf_tables(mod):
        full = "hi-IN" in table
        keys = NEW if full else NEW_SHORT
        hi = table["hi-IN" if full else "hi"]
        for code in keys:
            # an overlay hit, not the Hindi fallback
            ov = languages._EXTRA.get(id(table))
            if not ov or code not in ov[1]:
                out.append((path, code, "missing"))
                continue
            a, b = sorted(_PH.findall(" ".join(_texts(hi)))), sorted(_PH.findall(" ".join(_texts(ov[1][code]))))
            if a != b:
                out.append((path, code, f"placeholders {b} != {a}"))
    return out


@pytest.mark.parametrize("modname", langpack.MODULES)
def test_new_languages_cover_module(modname):
    """An overlay file that sets COMPLETE = True must leave nothing untranslated; placeholders must always match."""
    miss = _missing(modname)
    bad = [m for m in miss if m[2] != "missing"]
    assert not bad, bad[:10]
    try:
        pack = importlib.import_module(f"app.langpack.{modname.replace('.', '_')}")
    except ModuleNotFoundError:
        pack = None
    if pack is not None and getattr(pack, "COMPLETE", False):
        assert not miss, f"{modname}: {len(miss)} untranslated entries, e.g. {miss[:5]}"
    elif miss:
        pytest.skip(f"{modname}: {len(miss)} entries still answer in Hindi (set COMPLETE = True when done)")
