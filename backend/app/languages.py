"""lang: the ONE registry of worker languages.

Everything that needs "which languages do we support / which script / does Sarvam speak it" reads this
(i18n.WORKER_LANGUAGES, langdetect, sarvam.TTS_LANGS, voice-agent names, WhatsApp menu ...).
Sarvam capabilities are as documented on docs.sarvam.ai on 2026-12-11 (see docs/dev/LANGUAGES.md).

  stt        Saaras can transcribe it            tts   Bulbul can speak it (else: on-screen text + browser speech)
  translate  Sarvam Translate supports it        fallback  languages tried when a text key is missing
  reviewed   False = strings written by Claude, need native-speaker review (docs/dev/LANGUAGES.md)
"""
from typing import Optional

# code, short, native label, English name, script block, stt, tts, translate, fallback chain, reviewed
_ROWS = [
    ("hi-IN", "hi", "हिन्दी / भोजपुरी", "Hindi", (0x0900, 0x097F), True, True, True, ("en-IN",), True),
    ("bn-IN", "bn", "বাংলা", "Bengali", (0x0980, 0x09FF), True, True, True, ("en-IN",), True),
    ("od-IN", "od", "ଓଡ଼ିଆ", "Odia", (0x0B00, 0x0B7F), True, True, True, ("en-IN",), True),
    ("ta-IN", "ta", "தமிழ்", "Tamil", (0x0B80, 0x0BFF), True, True, True, ("en-IN",), True),
    ("te-IN", "te", "తెలుగు", "Telugu", (0x0C00, 0x0C7F), True, True, True, ("en-IN",), True),
    ("kn-IN", "kn", "ಕನ್ನಡ", "Kannada", (0x0C80, 0x0CFF), True, True, True, ("en-IN",), True),
    ("ml-IN", "ml", "മലയാളം", "Malayalam", (0x0D00, 0x0D7F), True, True, True, ("en-IN",), True),
    ("en-IN", "en", "English", "English", None, True, True, True, (), True),
    # lang: new languages. A missing key falls back to Hindi, then English (never an error).
    ("mr-IN", "mr", "मराठी", "Marathi", (0x0900, 0x097F), True, True, True, ("hi-IN", "en-IN"), False),
    ("gu-IN", "gu", "ગુજરાતી", "Gujarati", (0x0A80, 0x0AFF), True, True, True, ("hi-IN", "en-IN"), False),
    ("pa-IN", "pa", "ਪੰਜਾਬੀ", "Punjabi", (0x0A00, 0x0A7F), True, True, True, ("hi-IN", "en-IN"), False),
    ("as-IN", "as", "অসমীয়া", "Assamese", (0x0980, 0x09FF), True, False, True, ("hi-IN", "en-IN"), False),
]

LANGUAGES = [dict(code=c, short=s, label=l, name=n, script=sc, stt=stt, tts=tts, translate=tr,
                  fallback=fb, reviewed=rv)
             for c, s, l, n, sc, stt, tts, tr, fb, rv in _ROWS]
BY_CODE = {l["code"]: l for l in LANGUAGES}
CODES = tuple(l["code"] for l in LANGUAGES)
NEW_CODES = tuple(l["code"] for l in LANGUAGES if not l["reviewed"])
SHORT = {l["code"]: l["short"] for l in LANGUAGES}
TTS_CODES = frozenset(l["code"] for l in LANGUAGES if l["tts"])
TRANSLATE_CODES = frozenset(l["code"] for l in LANGUAGES if l["translate"])
SCRIPT = {l["code"]: l["script"] for l in LANGUAGES if l["script"]}

# Sarvam Bulbul v3 speaker per language. v3 speakers are multilingual, so every language uses the default
# voice (config.tts_speaker) today; an entry here overrides it for one language once a native speaker has
# picked a better voice.
SPEAKER: dict = {}


def chain(code: Optional[str]) -> tuple:
    """Lookup order for a language: itself, then its fallbacks."""
    return (code,) + BY_CODE.get(code or "", {}).get("fallback", ("en-IN",))


# Translations of the new languages live OUTSIDE the existing text tables (those belong to other features and
# have completeness tests of their own): register(table, {lang: text}) attaches an overlay to one table object,
# pick() consults it. A table with no overlay and no entry for the language falls through the chain
# (language -> Hindi -> English), so an untranslated table answers in Hindi, never with an error.
_EXTRA: dict = {}   # id(table) -> (table, overlay)


def register(table: dict, overlay: dict) -> None:
    prev = _EXTRA.get(id(table))
    _EXTRA[id(table)] = (table, {**(prev[1] if prev else {}), **overlay})


def pick(table: dict, code: Optional[str], default=None):
    """First hit of `table` (keyed by full code 'mr-IN' or short 'mr') along the language's fallback chain.
    For each language in the chain the registered overlay is tried before the table itself."""
    ov = (_EXTRA.get(id(table)) or (None, {}))[1]
    for c in chain(code):
        for k in (c, SHORT.get(c)):
            if k is None:
                continue
            if k in ov:
                return ov[k]
            if k in table:
                return table[k]
    return default


def has_overlay(table: dict) -> bool:
    return id(table) in _EXTRA


def has_entry(table: dict, code: Optional[str]) -> bool:
    """True when `table` (or its overlay) has text for exactly this language (no fallback)."""
    ov = (_EXTRA.get(id(table)) or (None, {}))[1]
    return any(k is not None and (k in table or k in ov) for k in (code, SHORT.get(code or "")))
