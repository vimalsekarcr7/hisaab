"""utr: UPI / bank payment reference number (UTR) on payment entries.

A UPI payment has a transaction reference (the UPI RRN, usually 12 digits). NEFT / IMPS / RTGS references
(UTRs) are 16-22 letters and digits. A bank, labour office or police can check such a number with the bank;
a screenshot can be faked. The worker may attach it to every payment they log.

Storage: inside the entry's `meta` (meta["utr"]), which the ledger hash (v2) already covers, so the number is
tamper-evident together with the entry. No migration. Optional: entries without a UTR are exactly as before.

  validate / normalize   12 digits (RRN) or 16-22 letters+digits (uppercase, spaces / dashes / underscores removed)
  find                   rule parser: UTR said or typed after a keyword (any of the 12 languages + romanised Hindi)
  hook                   before_entry_save: moves data["utr"] into meta, validates, drops it where no money was received
  duplicates / listing   helpers for the ledger warning, the proof meter, the packet and the full-record export
"""
import re
from typing import Optional

from fastapi import APIRouter, HTTPException, Request

from . import auth, db, hooks, number_words

router = APIRouter()

RRN_RE = re.compile(r"\d{12}")
UTR_RE = re.compile(r"[A-Z0-9]{16,22}")
MIN_DIGITS_FOR_ATTEMPT = 6        # fewer digits after a keyword is not an attempt at a reference number
MONEY_IN_TYPES = ("payment", "settlement")


# ------------------------------------------------------------------ validation

def normalize(raw) -> Optional[str]:
    """Canonical UTR (uppercase, no spaces / dashes) or None when `raw` is not a valid reference number."""
    if raw is None:
        return None
    v = re.sub(r"[\s\-_]+", "", str(raw)).upper()
    if RRN_RE.fullmatch(v) or UTR_RE.fullmatch(v):
        return v
    return None


def error_message(lang: Optional[str] = None) -> str:
    from .utr_text import tt
    return tt(lang, "invalid")


def last4(utr: Optional[str]) -> str:
    return (utr or "")[-4:]


def mask(utr: Optional[str]) -> str:
    return "••••" + last4(utr) if utr else ""


def meta_utr(meta) -> Optional[str]:
    """The valid UTR stored in an entry's meta (dict or JSON text), else None."""
    if isinstance(meta, str):
        import json
        try:
            meta = json.loads(meta)
        except ValueError:
            return None
    if isinstance(meta, dict):
        return normalize(meta.get("utr"))
    return None


def eligible(data: dict) -> bool:
    """Does this entry record money received (a payment, a settlement, or a work day with money paid)?"""
    t = data.get("entry_type") or "work"
    if t in MONEY_IN_TYPES:
        return True
    try:
        paid = float(data.get("amount_paid") or 0)
    except (TypeError, ValueError):
        paid = 0.0
    return t in ("work", "piece_work") and paid > 0


# ------------------------------------------------------------------ rule parser

# Keywords that introduce a reference number. ASCII ones need word edges; Indic ones are plain substrings.
_ASCII_KW = (r"utr|rrn|refer[ae]n[cs]e|refrence|ref|txn|trans(?:action|ction)?|transaction\s*id|sandarbh|sandharbh|"
             r"lenden|lendan|reference\s*no|upi\s*ref")
_INDIC_KW = ("यूटीआर यू टी आर रेफरेंस रेफ़रेंस रेफरन्स रेफ़रन्स संदर्भ सन्दर्भ ट्रांजैक्शन ट्रांजेक्शन ट्रांज़ैक्शन ट्रांजैकशन लेनदेन "
             "ইউটিআর রেফারেন্স ট্রানজেকশন ট্রানজ্যাকশন লেনদেন ইউটিআৰ ৰেফাৰেন্স "
             "ୟୁଟିଆର ଯୁଟିଆର ରେଫରେନ୍ସ ଟ୍ରାନଜାକସନ ଟ୍ରାଞ୍ଜାକ୍ସନ ଲେନଦେନ "
             "யூடிஆர் ரெஃபரன்ஸ் ரெபரன்ஸ் ரெஃபரன்ஸ் பரிவர்த்தனை டிரான்சாக்ஷன் "
             "యుటిఆర్ రిఫరెన్స్ రెఫరెన్స్ లావాదేవీ ట్రాన్సాక్షన్ "
             "ಯುಟಿಆರ್ ರೆಫರೆನ್ಸ್ ವಹಿವಾಟು ಟ್ರಾನ್ಸಾಕ್ಷನ್ "
             "യുടിആർ റഫറൻസ് റെഫറൻസ് ഇടപാട് ട്രാൻസാക്ഷൻ "
             "વ્યવહાર યુટીઆર રેફરન્સ ટ્રાન્ઝેક્શન ਯੂਟੀਆਰ ਰੈਫਰੈਂਸ ਲੈਣ-ਦੇਣ ਲੈਣਦੇਣ ਟ੍ਰਾਂਜੈਕਸ਼ਨ").split()
_KW_RE = re.compile(r"(?<![A-Za-z0-9])(?:" + _ASCII_KW + r")(?![A-Za-z])|" + "|".join(
    re.escape(w) for w in sorted(_INDIC_KW, key=len, reverse=True)), re.IGNORECASE)

# words that may sit between the keyword and the digits ("UTR number is ...", "रेफरेंस नंबर है ...")
_FILL_WORDS = set("""no number num nbr id is was hai hain tha thi ka ki ke de and
क्रमांक नंबर नम्बर संख्या आईडी आइडी नं है हैं था थी का की के आयडी
নম্বর নং আইডি আছে ନମ୍ବର ଆଇଡି ଅଟେ எண் நம்பர் ஐடி ఉంది నంబర్ ఐడి ನಂಬರ್ ಐಡಿ ಇದೆ നമ്പർ ഐഡി ആണ് ક્રમાંક નંબર આઈડી છે ਨੰਬਰ ਆਈਡੀ ਹੈ""".split())
_STRIP = ",.;।!?:()\"'“”‘’#=|/"
_TOKEN = re.compile(r"\S+")


def _pieces(tail: str) -> list:
    """Consecutive digit-ish tokens after a keyword: [(digits_or_alnum, end_offset_in_tail), ...]."""
    out, skipped, mult = [], 0, 1
    for m in _TOKEN.finditer(tail):
        tok = m.group()
        core = tok.strip(_STRIP)
        low = core.casefold()
        end = m.start() + len(tok.rstrip(_STRIP))
        if not core:
            if not out:
                continue
            break
        if not out and low in _FILL_WORDS and skipped < 5:
            skipped += 1
            continue
        pure = low.replace("-", "")
        dg = number_words.digit_token(pure) if pure else None
        if dg is not None:
            out.append((dg * mult, end))
            mult = 1
        elif out and low in ("and", "aur", "और"):
            continue
        elif number_words.digit_multiplier(low) > 1:
            mult = number_words.digit_multiplier(low)
        elif re.fullmatch(r"[A-Za-z0-9]{4,}", core) and re.search(r"\d", core):
            out.append((core.upper(), end))
            break                     # an alphanumeric UTR is one token
        else:
            break
    return out


def extract(text: str):
    """(utr_or_None, text_with_the_reference_blanked). The blanked text is what amount / hours / name parsing sees,
    so reference digits are never mistaken for money or hours. `utr` is None when what followed the keyword was
    not a valid number (the digits are still blanked)."""
    if not text:
        return None, text
    for km in _KW_RE.finditer(text):
        tail = text[km.end():]
        pieces = _pieces(tail)
        if not pieces or sum(len(p[0]) for p in pieces) < MIN_DIGITS_FOR_ATTEMPT:
            continue
        chosen = None
        for k in range(len(pieces), 0, -1):          # longest valid prefix: "UTR 412345678901 400 mile" keeps 400
            cand = normalize("".join(p[0] for p in pieces[:k]))
            if cand:
                chosen = (cand, k)
                break
        k = chosen[1] if chosen else len(pieces)
        end = km.end() + pieces[k - 1][1]
        blanked = text[:km.start()] + " " * (end - km.start()) + text[end:]
        return (chosen[0] if chosen else None), blanked
    return None, text


def find(text: str) -> Optional[str]:
    """The valid UTR a transcript mentions after a reference keyword, or None."""
    from .extractor import normalize_digits
    import unicodedata
    return extract(normalize_digits(unicodedata.normalize("NFC", text or "")))[0]


# ------------------------------------------------------------------ save hook

def _before_entry_save(conn, worker: dict, data: dict) -> None:
    """data["utr"] (draft / form field) or data["meta"]["utr"] -> validated meta["utr"]; dropped when no money was
    received. An invalid typed value is a clear 422, never silently stored."""
    top = data.pop("utr", None)
    meta = data.get("meta")
    if isinstance(meta, str):
        import json
        try:
            meta = json.loads(meta)
        except ValueError:
            meta = None
    meta = dict(meta) if isinstance(meta, dict) else {}
    raw = top if top not in (None, "") else meta.get("utr")
    if raw in (None, ""):
        if "utr" in meta:
            meta.pop("utr")
            data["meta"] = meta or None
        return
    v = normalize(raw)
    if v is None:
        raise HTTPException(422, error_message(data.get("language") or worker.get("language")))
    if not eligible(data):
        meta.pop("utr", None)
        data["meta"] = meta or None
        return
    meta["utr"] = v
    data["meta"] = meta


hooks.before_entry_save.append(_before_entry_save)


# ------------------------------------------------------------------ queries

def worker_utrs(conn, worker_id: int, engagement_id: Optional[int] = None, newest_first: bool = False) -> list:
    """[{entry_id, work_date, utr, amount, engagement_id}] for every entry of the worker that carries a valid UTR."""
    rows = conn.execute("SELECT id, work_date, entry_type, amount_paid, amount, engagement_id, meta FROM entries "
                        "WHERE worker_id=? AND meta IS NOT NULL ORDER BY id", (worker_id,)).fetchall()
    out = []
    for r in rows:
        u = meta_utr(r["meta"])
        if not u or (engagement_id is not None and r["engagement_id"] != engagement_id):
            continue
        out.append({"entry_id": r["id"], "work_date": r["work_date"], "utr": u, "engagement_id": r["engagement_id"],
                    "amount": float(r["amount_paid"] or r["amount"] or 0)})
    return list(reversed(out)) if newest_first else out


def duplicate_of(conn, worker_id: int, utr: str, exclude_entry_id: Optional[int] = None) -> Optional[dict]:
    """The earliest other entry of this worker that already carries `utr`."""
    for u in worker_utrs(conn, worker_id):
        if u["utr"] == utr and u["entry_id"] != exclude_entry_id:
            if exclude_entry_id is None or u["entry_id"] < exclude_entry_id:
                return u
    return None


# ------------------------------------------------------------------ API

@router.get("/workers/{worker_id}/utr/check")
def check(worker_id: int, request: Request, utr: str = ""):
    """Live check for the confirm screen: is it valid, canonical form, and is it already on another entry?"""
    auth.require_worker_access(request, worker_id)
    with db.get_conn() as conn:
        w = db.get_worker(conn, worker_id)
        if not w:
            raise HTTPException(404, "worker not found")
        v = normalize(utr)
        if v is None:
            return {"valid": False, "utr": None, "message": error_message(w["language"]), "duplicate": None}
        return {"valid": True, "utr": v, "message": None, "duplicate": duplicate_of(conn, worker_id, v)}
