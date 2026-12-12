"""voicenav: open ANY screen by voice without the AI (rules only, no LLM). Speech-to-text still needs the network;
a typed command is matched on the phone (frontend voicenav.js) with no network at all.

    match_screen("परिवार की पहुँच खोलो")            -> "family"        (explicit: open verb + a screen name)
    match_screen("सुरक्षा", bare=True)               -> "safety"        (just the name, only when nothing is open)

How it stays safe (it must never steal the specific voice lines, see docs/dev/VOICENAV.md):
  * explicit form: after removing the open/show/go verbs and filler words ("मेरा", "my", "पर", "page" ...)
    what is left must COVER one screen name completely, in both directions. "मेरा सबूत कितना पक्का है"
    leaves "सबूत कितना पक्का" which is not a screen name, so it is not touched.
  * bare form: only for screens whose name is a plain noun (not an action such as "call me back"), only when no
    question / confirmation is open, and only when no keyword tool route (voice_agent_routes) wants the text.
Used by voice_agent.rule_intent (explicit) and voice_agent.process (bare), and by agent_tools.open_screen.
"""
import unicodedata
from typing import Dict, List, Optional, Tuple

from . import languages  # lang: registry + fallback chain
from .voicenav_text import BARE_OFF, BARE_WORDS_OFF, SCREEN_IDS, SYNONYMS, TITLES
from .voicenav_words import FILLER_TOKENS, OPEN_STEMS, OPEN_TOKENS

# Sensitive screens are named neutrally aloud while discreet mode is on (the phone may be next to someone else).
QUIET_OK = {"home", "ledger", "more"}
NEUTRAL = {"hi-IN": "यह पेज", "bn-IN": "এই পেজ", "od-IN": "ଏହି ପୃଷ୍ଠା", "ta-IN": "இந்தப் பக்கம்",
           "te-IN": "ఈ పేజీ", "kn-IN": "ಈ ಪುಟ", "ml-IN": "ഈ പേജ്", "en-IN": "the page", "mr-IN": "हे पेज",
           "gu-IN": "આ પેજ", "pa-IN": "ਇਹ ਪੇਜ", "as-IN": "এই পেজ"}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = text.replace("़", "")                      # devanagari nukta: "ज़" == "ज"
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


_FILLERS = {_norm(w) for w in FILLER_TOKENS} | {"le", "ले"}
_BARE_WORDS_OFF = {_norm(w) for w in BARE_WORDS_OFF}


def is_verb(tok: str) -> bool:
    return tok in OPEN_TOKENS or any(tok.startswith(s) for s in OPEN_STEMS)


def _content(text: str) -> Tuple[List[str], bool]:
    """(content tokens, had an open verb)."""
    toks = _norm(text).split()
    verb = any(is_verb(t) for t in toks)
    return [t for t in toks if not is_verb(t) and t not in _FILLERS], verb


def _tok_eq(a: str, b: str) -> int:
    """2 = same word, 1 = same stem (suffixed form: "अणुकल" vs "अणुकलै"), 0 = different."""
    if a == b:
        return 2
    m = min(len(a), len(b))
    if m < 3:
        return 0
    k = 0
    while k < m and a[k] == b[k]:
        k += 1
    return 1 if k >= max(3, m - 1) and abs(len(a) - len(b)) <= 3 else 0


def _cover(rem: List[str], name: List[str]) -> int:
    """How well `rem` equals `name` as a bag of words (both directions). 0 = no."""
    if len(rem) != len(name):
        return 0
    left, score = list(name), 0
    for t in rem:
        best, bi = 0, -1
        for i, n in enumerate(left):
            s = _tok_eq(t, n)
            if s > best:
                best, bi = s, i
        if not best:
            return 0
        score += best
        left.pop(bi)
    return score


_REG: Optional[List[Tuple[str, List[str], bool]]] = None


def registry() -> List[Tuple[str, List[str], bool]]:
    """[(screen id, name tokens, may_be_said_bare)] for every title (12 languages) and synonym."""
    global _REG
    if _REG is None:
        reg, seen = [], set()
        for sid in SCREEN_IDS:
            names = list(TITLES.get(sid, {}).values()) + list(SYNONYMS.get(sid, []))
            for nm in names:
                toks = [t for t in _norm(nm).split() if t not in _FILLERS and not is_verb(t)]
                if not toks or (sid, tuple(toks)) in seen:
                    continue
                seen.add((sid, tuple(toks)))
                bare_ok = sid not in BARE_OFF and " ".join(toks) not in _BARE_WORDS_OFF and len(toks) >= 1
                reg.append((sid, toks, bare_ok))
        _REG = reg
    return _REG


def screen_ids() -> List[str]:
    return list(SCREEN_IDS)


def match_screen(text: str, bare: bool = False) -> Optional[str]:
    """The screen id the worker asked for, or None.

    bare=False: needs an open/show/go verb ("परिवार की पहुँच खोलो", "open my case", "go to home").
    bare=True : no verb, the whole utterance is just the screen's name ("सुरक्षा", "my case")."""
    n = _norm(text)
    if not n or any(c.isdigit() for c in n):
        return None
    toks = n.split()
    if len(toks) > 9:
        return None
    rem, verb = _content(text)
    if not rem or len(rem) > 6:
        return None
    if not bare and not verb:
        return None
    if bare:
        if verb:
            return None
        # a keyword tool route (injury, benefits, team, who-is, check-in ...) owns its own phrases
        try:
            from . import voice_agent_routes
            if voice_agent_routes.match(text):
                return None
        except Exception:      # a broken route table must never break navigation
            pass
    best: Dict[str, int] = {}
    for sid, name, bare_ok in registry():
        if bare and not bare_ok:
            continue
        s = _cover(rem, name)
        if s:
            best[sid] = max(best.get(sid, 0), s * 10 + (5 if s == 2 * len(name) else 0))
    if not best:
        return None
    top = max(best.values())
    winners = [k for k, v in best.items() if v == top]
    return winners[0] if len(winners) == 1 else None


def label_for(conn, worker: dict, screen: str, lang: str, labels: dict) -> dict:
    """What to say aloud: the screen's name, or a neutral word for sensitive screens in discreet mode."""
    try:
        from . import home
        if screen not in QUIET_OK and home._is_discreet(conn, worker["id"]):
            return dict(NEUTRAL)
    except Exception:
        pass
    return dict(labels[screen])
