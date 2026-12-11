"""Per-turn spoken-language detection policy (Sarvam STT with language_code "unknown").

STT returns `language_code` and `language_probability` (0..1). This module decides the *working
language* of one voice turn (used for extraction, the read-back text and the TTS voice):

  1. Detection off, missing/unsupported code, empty or one-word transcript -> the UI language.
  2. Probability below MIN_PROB (0.6; missing probability counts as 0.6) -> the UI language.
  3. Script check: if the transcript is in an Indic script that is not the detected language's
     script (e.g. "ta-IN" but Devanagari text) -> the UI language.
  4. English guard (anti flip-flop on code-mixed speech): when the UI is not English and the
     detection is en-IN, switch only if probability >= EN_MIN_PROB (0.85) AND the transcript is
     clearly English: Latin letters only and fewer than 15% of its words are common Hinglish
     words (hai, kya, kaam, mila, ...). Hinglish in a Hindi UI therefore stays Hindi.
  5. lang: between sibling languages (hi/mr, bn/as) a switch needs probability >= 0.9.
  6. Otherwise the detected language is used.

The UI language itself is never changed here; the client offers a "switch app to X" chip instead.
"""
import re
from typing import Optional

from . import languages  # lang: registry

SUPPORTED = languages.CODES   # lang: registry (8 original languages first, then mr, gu, pa, as)
MIN_PROB = 0.6
EN_MIN_PROB = 0.85
HINGLISH_SHARE = 0.15
# lang: languages that share a script and are often confused by STT (Hindi/Marathi/Bhojpuri, Bengali/Assamese):
# switching between them needs a high probability, so a Bhojpuri speaker in a Hindi UI is not flipped to Marathi.
SIBLING_MIN_PROB = 0.9
_SIBLINGS = (frozenset({"hi-IN", "mr-IN"}), frozenset({"bn-IN", "as-IN"}))

# Unicode block of each language's script (Hindi uses Devanagari; English has none)
_SCRIPT = dict(languages.SCRIPT)   # lang: from the registry (mr shares Devanagari with hi, as shares the Bengali block)

# Romanised Hindi/Hinglish function words and wage-diary words; a transcript rich in these is not English.
# (words that are also common English words - the, me, to, is, us, main, site - are left out on purpose)
HINGLISH_WORDS = frozenset("""
hai hain ho tha thi kya kyun kaise kab kahan nahi nahin haan han ji mera meri mere mai hum
aap tum tu ye yeh woh wo ka ki ke ko se mein par pe aur ya bhi toh kaam kiya kiye karna
kar kara karke aaj kal subah shaam raat din ghante ghanta baje rupaye rupay paisa paise mila mile
diye diya liya liye baaki baki bacha thekedar malik sahab sab kuch kitna kitne bhai bhaiya ne wala wali
pe tak abhi phir lekin magar agar chahiye chahie dena lena aya aaya gaya gayi tha
""".split())


def _letters(text: str) -> list:
    return [c for c in text if c.isalpha()]


def _in_block(c: str, block: tuple) -> bool:
    return block[0] <= ord(c) <= block[1]


def _script_ok(detected: str, transcript: str) -> bool:
    """False when the transcript is mostly in a different Indic script than `detected` uses."""
    letters = _letters(transcript)
    indic = [c for c in letters if ord(c) >= 0x0900]
    if not indic:
        return True                      # Latin (romanised) text: cannot contradict the code
    if detected == "en-IN":
        return False                     # English never comes back in an Indic script
    block = _SCRIPT.get(detected)
    return bool(block) and sum(1 for c in indic if _in_block(c, block)) / len(indic) >= 0.6


def clearly_english(transcript: str) -> bool:
    letters = _letters(transcript)
    if not letters or any(ord(c) >= 0x0900 for c in letters):
        return False
    words = re.findall(r"[a-z']+", transcript.lower())
    if len(words) < 2:
        return False
    hing = sum(1 for w in words if w in HINGLISH_WORDS)
    return hing / len(words) < HINGLISH_SHARE


def resolve(ui_lang: str, detected: Optional[str], probability, transcript: str = "",
            enabled: bool = True, sticky: Optional[str] = None) -> dict:
    """Return {"language_used", "language_code" (detected), "language_probability", "reason"}.
    `sticky` (optional) is the language used on the previous turn of the same conversation: it is the
    fallback for very short utterances ("haan") instead of the UI language."""
    ui = ui_lang if ui_lang in SUPPORTED else "hi-IN"
    base = {"language_code": detected, "language_probability": probability}

    def out(lang, reason):
        return {**base, "language_used": lang, "reason": reason}

    if not enabled:
        return out(ui, "off")
    if detected not in SUPPORTED:
        return out(ui, "unsupported")
    words = [w for w in re.split(r"\s+", (transcript or "").strip()) if w]
    if len(words) < 2:
        return out(sticky if sticky in SUPPORTED else ui, "too_short")
    prob = probability if isinstance(probability, (int, float)) else MIN_PROB
    if prob < MIN_PROB:
        return out(ui, "low_confidence")
    if detected == ui:
        return out(ui, "same")
    if not _script_ok(detected, transcript):
        return out(ui, "script_mismatch")
    if frozenset({ui, detected}) in _SIBLINGS and prob < SIBLING_MIN_PROB:   # lang:
        return out(ui, "sibling_language")
    if detected == "en-IN" and ui != "en-IN":
        if prob >= EN_MIN_PROB and clearly_english(transcript):
            return out("en-IN", "clearly_english")
        return out(ui, "code_mixed")
    return out(detected, "detected")
