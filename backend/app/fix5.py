"""fix5: five small real-life gaps (see docs/dev/PROOF.md, CLAIM.md, ACCESS.md, FINALE_DEMO.md).

  1. "Who is Suresh?" / "who is my contractor?"  -> who_match + who_is_tool (no LLM needed)
  2. spoken phone numbers                          -> number_words.parse_phone (used by proof / access / chain / gang)
  3. case status without the LLM                   -> case_match (answered by the existing get_case_status tool)
  4. hearing reminders (WhatsApp pass + in-app banner)
  5. family-access cooling-off                     -> in access.py; texts in fix5_text.py

All keyword lists are Claude-written; hi / en reviewed, the rest need a native speaker's review.
"""
import logging
import unicodedata
from datetime import date, datetime, timedelta
from typing import Optional

from . import agent_tools, db, engagements, i18n, languages, ledger
from .fix5_text import t

log = logging.getLogger("hisaab.fix5")


# ====================================================================== text helpers

def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def _prep(words) -> set:
    return {_norm(w) for w in words if _norm(w)}


def _hit(n: str, words) -> bool:
    """Any keyword in the normalised text: ASCII words as whole tokens (or phrases), native words as substrings."""
    padded = f" {n} "
    for w in words:
        if w.isascii():
            if f" {w} " in padded:
                return True
        elif w in n:
            return True
    return False


# ====================================================================== 1. "who is <name>?"

WHO = _prep([
    "kaun", "kon", "koun", "kaaun", "who", "whos", "कौन", "कोन", "কে", "କିଏ", "யார்", "யார", "ఎవరు", "ఎవరూ", "ಯಾರು",
    "ആരാണ്", "ആര്", "ആരാ", "कोण", "કોણ", "ਕੌਣ", "ਕੋਣ", "কোন"])
# words around the name that carry no name: copula, politeness, "tell me", "my"
NOISE = _prep([
    "hai", "hain", "he", "ho", "hoon", "h", "is", "s", "are", "the", "tell", "me", "batao", "bataiye", "bata", "do",
    "ji", "please", "ye", "yeh", "ya", "wo", "woh", "वो", "वह", "ये", "यह", "है", "हैं", "हो", "जी", "बताओ", "बताइए",
    "बताइये", "बता", "दो", "আছে", "হয়", "হন", "বলো", "বলুন", "ଅଟେ", "କୁହ", "ଅଛନ୍ତି", "ஆவார்", "சொல்லுங்கள்", "உள்ளார்",
    "ఉన్నారు", "చెప్పండి", "ಇದ್ದಾರೆ", "ಹೇಳಿ", "ആണ്", "പറയൂ", "आहे", "आहेत", "सांगा", "છે", "કહો", "ਹੈ", "ਹਨ", "ਦੱਸੋ",
    "হয়", "কওক",
    "mera", "meri", "mere", "my", "मेरा", "मेरी", "मेरे", "আমার", "ଆମ", "ମୋ", "ମୋର", "என்", "எனது", "నా", "ನನ್ನ",
    "എന്റെ", "माझा", "माझे", "माझी", "મારો", "મારા", "મારી", "ਮੇਰਾ", "ਮੇਰੇ", "ਮੇਰੀ", "মোৰ", "আমাৰ"])
CONTRACTOR = _prep([
    "thekedar", "thekedaar", "thekadar", "thekedar", "contractor", "mestri", "maistry", "mestry", "mukadam", "ठेकेदार",
    "ठिकेदार", "मेस्त्री", "मुकादम", "ঠিকাদার", "ঠিকাদাৰ", "ଠିକାଦାର", "ஒப்பந்தக்காரர்", "ஒப்பந்ததாரர்", "காண்ட்ராக்டர்",
    "கான்ட்ராக்டர்", "కాంట్రాక్టర్", "గుత్తేదారు", "ಗುತ್ತಿಗೆದಾರ", "ಕಾಂಟ್ರಾಕ್ಟರ್", "കരാറുകാരൻ", "കരാറുകാരന",
    "കോൺട്രാക്ടർ", "कंत्राटदार", "કોન્ટ્રાક્ટર", "ઠેકેદાર", "ਠੇਕੇਦਾਰ", "ਕੰਟਰੈਕਟਰ"])
# a question like these is not "who is <name>"
DISQUAL = _prep(["main", "mai", "i", "am", "you", "aap", "tum", "this", "that", "sa", "si", "se", "kya", "मैं", "आप",
                 "तुम", "सा", "सी", "क्या", "which", "kitna", "kitne", "baaki", "balance", "बाकी", "कितना", "कितने"])


def who_match(text: str) -> Optional[dict]:
    """{'name': 'सुरेश'} for 'सुरेश कौन है?', {'name': ''} for 'मेरा ठेकेदार कौन है?', else None."""
    n = _norm(text)
    if not n or any(c.isdigit() for c in n):
        return None
    toks = n.split()
    if len(toks) > 8:
        return None
    who_n = sum(1 for tk in toks if tk in WHO)
    if "কোন" in toks and len(toks) > 3:      # Bengali "which" / Assamese "who": only a very short question counts
        return None
    if who_n != 1:               # "kaun kaun" = who all (the chain / team lists), no "who" = not this question
        return None
    rest = [tk for tk in toks if tk not in WHO and tk not in NOISE]
    if any(tk in DISQUAL for tk in rest):
        return None
    has_c = any(tk in CONTRACTOR or any((not w.isascii()) and tk.startswith(w) for w in CONTRACTOR) for tk in rest)
    name_toks = [tk for tk in rest if not (tk in CONTRACTOR or any((not w.isascii()) and tk.startswith(w) for w in CONTRACTOR))]
    if not name_toks:
        return {"name": ""} if has_c else None
    if len(name_toks) > 3 or any(len(tk) < 2 for tk in name_toks):
        return None
    orig = {_norm(w): w.strip("?.,!।॥:;") for w in (text or "").split()}      # keep the worker's own spelling / case
    return {"name": " ".join(orig.get(tk, tk) for tk in name_toks)}


def _sk(w: str) -> str:
    return engagements.sound_key(w.replace("ৰ", "র").replace("ৱ", "ব"))     # Assamese RA / WA -> the Bengali letters


def _keys(name: str) -> set:
    return {k for k in (_sk(w) for w in name.split()) if len(k) >= 2}


def resolve_contractor(conn, worker_id: int, name: str) -> Optional[dict]:
    """The worker's engagement whose contractor name sounds like `name` (latest first)."""
    want = _keys(name)
    if not want:
        return None
    for e in reversed(engagements.list_for(conn, worker_id)):
        if want & _keys(engagements.norm_name(e.get("contractor_name")) or ""):
            return e
    return None


def resolve_member(conn, worker_id: int, name: str) -> Optional[dict]:
    from . import gang
    want = _keys(name)
    if not want:
        return None
    for m in gang.list_members(conn, worker_id):
        if want & _keys(m.get("name") or ""):
            return m
    return None


def _level_word(level: str, lang: str) -> str:
    return t("lv_" + level, lang) if level in ("strong", "fair", "weak") else level


def who_is_tool(conn, worker: dict, args: dict) -> dict:
    lang = args.get("language") or worker["language"]
    name = " ".join(str(args.get("name") or "").split())
    if not name and args.get("transcript"):
        m = who_match(args["transcript"])
        name = (m or {}).get("name") or ""
    rows = engagements.list_for(conn, worker["id"])
    if name:
        eng = resolve_contractor(conn, worker["id"], name)
        if not eng:
            member = resolve_member(conn, worker["id"], name)
            if member:                                   # a team member: the existing team answer
                return agent_tools.run_tool("get_team_balance", conn, worker, {"name": member["name"]})
            return {"ok": False, "speak": t("who_none", lang, name=name), "data": {"error": "not_found", "name": name}}
    else:
        eng = engagements.current(conn, worker["id"]) or next(
            (e for e in reversed(rows) if e["status"] == "active"), None) or (rows[-1] if rows else None)
        if not eng:
            return {"ok": False, "speak": t("who_nobody", lang), "data": {"error": "no_engagement"}}
    from . import proof
    a = proof.assess(conn, worker, eng, lang)
    cname = " ".join(str(eng.get("contractor_name") or name).split())
    speak = t("who_found", lang, name=cname)
    firm = (eng.get("contractor_firm") or "").strip()
    emp = (eng.get("principal_employer") or "").strip()
    if firm:
        speak += t("who_firm", lang, firm=firm)
    if emp:
        speak += t("who_emp", lang, emp=emp)
    speak += t("who_level", lang, level=_level_word(a["level"], lang))
    return {"ok": True, "speak": speak, "ui": {"go": "proof", "engagement_id": eng["id"]},
            "data": {"engagement_id": eng["id"], "level": a["level"], "score": a["score"]}}


agent_tools.register(agent_tools.Tool(
    name="who_is_contractor",
    description="Answer 'who is <name>?' / 'who is my contractor?': the contractor's name, firm, principal employer and "
                "how strong the proof is, and open the 'Who is my contractor?' screen for that engagement. Pass the "
                "person's name in `name` (empty for 'my contractor').",
    parameters={"type": "object", "properties": {"name": {"type": "string"}}, "required": []},
    handler=who_is_tool, group="evidence",
    examples=["सुरेश कौन है?", "मेरा ठेकेदार कौन है?", "Who is Suresh?", "Suresh kaun hai", "சுரேஷ் யார்?"]))


# ====================================================================== 3. case status without the LLM

CASE = _prep([
    "case", "kes", "केस", "मामला", "मामले", "मुकदमा", "মামলা", "কেস", "ମାମଲା", "କେସ୍", "வழக்கு", "கேஸ்", "కేసు", "కేస్",
    "ಕೇಸ್", "ಪ್ರಕರಣ", "കേസ്", "खटला", "केस", "કેસ", "ਕੇਸ", "ਮਾਮਲਾ", "গোচৰ", "কেছ"])
STATUS = _prep([
    "kya hua", "kahan tak", "kahaan tak", "kidhar", "status", "update", "what happened", "where is", "where has",
    "pahuncha", "pahunch", "hua", "haal", "kaisa", "how is", "क्या हुआ", "कहाँ तक", "कहां तक", "पहुँचा", "पहुंचा",
    "स्थिति", "हाल", "क्या हाल", "অবস্থা", "কী হল", "কি হল", "কী হলো", "কি হলো", "কোথায়", "ସ୍ଥିତି", "କଣ ହେଲା", "କ'ଣ ହେଲା",
    "ଅବସ୍ଥା", "நிலை", "என்ன ஆனது", "என்னாச்சு", "ఏమైంది", "స్థితి", "ಏನಾಯಿತು", "ಸ್ಥಿತಿ", "എന്തായി", "നില", "എന്ത് സംഭവിച്ചു",
    "काय झाले", "काय झालं", "स्थिती", "શું થયું", "સ્થિતિ", "ਕੀ ਹੋਇਆ", "ਸਥਿਤੀ", "কি হ'ল", "কি হল", "স্থিতি"])
HEARING = _prep([
    "hearing", "peshi", "sunwai", "sunvai", "पेशी", "सुनवाई", "शुनानि", "শুনানি", "শুনানী", "ଶୁଣାଣି", "விசாரணை",
    "విచారణ", "ವಿಚಾರಣೆ", "ഹിയറിംഗ്", "വിചാരണ", "सुनावणी", "સુનાવણી", "ਸੁਣਵਾਈ"])
TARIKH = _prep([
    "date", "tarikh", "tareekh", "tarik", "तारीख", "तारिख", "তারিখ", "ତାରିଖ", "தேதி", "తేదీ", "ದಿನಾಂಕ", "തീയതി",
    "તારીખ", "ਤਾਰੀਖ", "ਤਾਰੀਕ", "তাৰিখ", "तारिख"])
NEXT = _prep([
    "next", "upcoming", "agli", "agla", "agle", "aane wali", "अगली", "अगला", "अगले", "आने वाली", "আগামী", "পরের",
    "ପରବର୍ତ୍ତୀ", "ଆଗାମୀ", "அடுத்த", "తదుపరి", "ಮುಂದಿನ", "അടുത്ത", "पुढील", "पुढची", "આગામી", "હવે પછીની", "ਅਗਲੀ",
    "ਅਗਲਾ", "পৰৱৰ্তী", "অহা"])
WHEN = _prep([
    "kab", "when", "कब", "কবে", "କେବେ", "எப்போது", "ఎప్పుడు", "ಯಾವಾಗ", "എപ്പോൾ", "केव्हा", "ક્યારે", "ਕਦੋਂ", "কেতিয়া"])
# words that mean the sentence is about something else
NOT_CASE = _prep(["balance", "baaki", "बाकी", "kitna", "कितना", "complaint", "shikayat", "शिकायत", "banao", "बनाओ"])


def case_match(text: str) -> bool:
    n = _norm(text)
    if not n or len(n.split()) > 12 or any(c.isdigit() for c in n):
        return False
    if _hit(n, NOT_CASE):
        return False
    c, s = _hit(n, CASE), _hit(n, STATUS)
    h, d, nx, w = _hit(n, HEARING), _hit(n, TARIKH), _hit(n, NEXT), _hit(n, WHEN)
    return bool((c and s) or (h and (w or nx or s)) or (d and nx and (w or c or h)) or (c and (w or nx) and d))


# ====================================================================== voice rule (voice_agent.EXTRA_RULES)

def rule_match(conn, worker: dict, text: str) -> Optional[dict]:
    """Deterministic routes tried before the LLM / work-log rules: 'who is X?' and 'what happened to my case?'."""
    if case_match(text) and "get_case_status" in agent_tools.TOOLS:
        return {"tool": "get_case_status", "args": {}}
    m = who_match(text)
    if m is not None and "who_is_contractor" in agent_tools.TOOLS:
        return {"tool": "who_is_contractor", "args": {"name": m["name"], "transcript": text}}
    return None


# ====================================================================== 4. hearing reminders

QUIET_FROM, QUIET_TO = 20, 8          # no WhatsApp from 20:00 to 08:00 IST
_CLOSED = ("resolved", "closed_unresolved")


def today_ist() -> date:
    from . import welfare
    return welfare.today_ist()


def shared_hearings(conn, worker_id: int) -> list:
    """[(case, 'YYYY-MM-DD')]: each open case's CURRENT hearing date, only if the caseworker shared it with the
    worker (the latest 'hearing' case update; a rescheduled hearing replaces the old date)."""
    out = []
    for c in conn.execute("SELECT * FROM cases WHERE worker_id=? ORDER BY id", (worker_id,)).fetchall():
        if c["status"] in _CLOSED:
            continue
        u = conn.execute("SELECT hearing_date FROM case_updates WHERE case_id=? AND kind='hearing' AND "
                         "hearing_date IS NOT NULL ORDER BY id DESC LIMIT 1", (c["id"],)).fetchone()
        if not u:
            continue
        try:
            date.fromisoformat(u["hearing_date"])
        except (TypeError, ValueError):
            continue
        out.append((c, u["hearing_date"]))
    return out


def due_hearings(conn, worker_id: int, today: date) -> list:
    """[{case, date, kind}] where kind is 'd1' (the day before) or 'd0' (the morning of)."""
    out = []
    for c, hd in shared_hearings(conn, worker_id):
        d = date.fromisoformat(hd)
        if d == today:
            out.append({"case": c, "date": hd, "kind": "d0"})
        elif d == today + timedelta(days=1):
            out.append({"case": c, "date": hd, "kind": "d1"})
    return out


def _sent(conn, worker_id: int, d: dict) -> bool:
    return bool(conn.execute("SELECT 1 AS x FROM hearing_reminders WHERE worker_id=? AND case_id=? AND hearing_date=? "
                             "AND kind=?", (worker_id, d["case"]["id"], d["date"], d["kind"])).fetchone())


def reminder_text(conn, d: dict, lang: str) -> str:
    from . import casework
    org = casework.org_name(conn, d["case"]["org_id"])
    return t("hear_" + d["kind"], lang, date=i18n.spoken_date(lang, d["date"]), org=org)


def _quiet(now: datetime) -> bool:
    return now.hour >= QUIET_FROM or now.hour < QUIET_TO


def run_hearing_reminders(conn, now_ist: Optional[datetime] = None, limit: int = 100) -> dict:
    """WhatsApp pass, called at the start of whatsapp.run_reminders (the daily cron). For a hearing date shared with
    the worker (claim case updates): one text the day before and one on the morning of. Inside the 24 h window it is
    sent now; outside it is queued in claim_wa_queue and goes out on the worker's next message (as claim updates do).
    Never in quiet hours (20:00 to 08:00 IST), at most one WhatsApp reminder per worker per day (shared with the
    overdue-wage and welfare-registration passes through wa_reminders), each reminder once (hearing_reminders),
    only to active links (STOP unlinks). The text has the date, the helpdesk name and what to bring, nothing else."""
    from . import whatsapp
    out = {"sent": 0, "queued": 0, "skipped_quiet": 0, "skipped_dup": 0, "failed": 0}
    if not whatsapp.enabled():
        out["disabled"] = True
        return out
    from . import welfare
    now = now_ist or datetime.now(welfare.IST)
    if _quiet(now):
        out["skipped_quiet"] = 1
        return out
    today = now.date()
    day = today.isoformat()
    links = conn.execute("SELECT l.* FROM wa_links l JOIN workers w ON w.id=l.worker_id "
                         "WHERE l.active=1 AND w.deletion_requested_at IS NULL ORDER BY l.id").fetchall()
    done, n = set(), 0
    for l in links:
        wid = l["worker_id"]
        if wid in done:
            continue
        worker = db.get_worker(conn, wid)
        if not worker:
            continue
        todo = [d for d in due_hearings(conn, wid, today) if not _sent(conn, wid, d)]
        if not todo:
            continue
        if conn.execute("SELECT 1 AS x FROM wa_reminders WHERE worker_id=? AND day=?", (wid, day)).fetchone():
            out["skipped_dup"] += 1
            continue
        if n >= limit:
            break
        todo.sort(key=lambda d: (d["kind"] != "d0", d["date"]))      # today's hearing first
        d = todo[0]
        try:
            in_window = bool(l["last_inbound_at"]) and \
                whatsapp.now_dt() - datetime.fromisoformat(l["last_inbound_at"]) < whatsapp.WINDOW
        except ValueError:
            in_window = False
        try:
            conn.insert("INSERT INTO wa_reminders (worker_id, wa_id, day, mode, sent_at) VALUES (?,?,?,?,?)",
                        (wid, l["wa_id"], day, "hearing", ledger.now_iso()))
        except Exception:
            out["skipped_dup"] += 1
            continue
        lang = l["language"] or worker.get("language") or "hi-IN"
        text = reminder_text(conn, d, lang)
        ok = False
        if in_window:
            ok = bool(whatsapp.send_text(l["wa_id"], text))
        else:
            conn.insert("INSERT INTO claim_wa_queue (worker_id, wa_id, update_id, text, created_at) VALUES (?,?,?,?,?)",
                        (wid, l["wa_id"], None, text, ledger.now_iso()))
            ok = True
        if ok:
            conn.insert("INSERT INTO hearing_reminders (worker_id, case_id, hearing_date, kind, sent_at) "
                        "VALUES (?,?,?,?,?)", (wid, d["case"]["id"], d["date"], d["kind"], ledger.now_iso()))
            n += 1
            done.add(wid)
            out["sent" if in_window else "queued"] += 1
        else:
            conn.execute("DELETE FROM wa_reminders WHERE worker_id=? AND day=? AND mode=?", (wid, day, "hearing"))
            out["failed"] += 1
    return out


def hearing_banners(conn, worker: dict, today: Optional[date] = None) -> list:
    """In-app home banner: shared hearings today or tomorrow. [{case_id, date, when: 'today'|'tomorrow'}]"""
    today = today or today_ist()
    return [{"case_id": d["case"]["id"], "date": d["date"], "when": "today" if d["kind"] == "d0" else "tomorrow"}
            for d in sorted(due_hearings(conn, worker["id"], today), key=lambda d: d["kind"] != "d0")]
