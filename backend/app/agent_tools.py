"""VOICE AGENT TOOL REGISTRY.

The voice agent (an LLM) is shown `tool_specs()` and may call tools by name. Any
feature can add tools: build a `Tool` and call `register(tool)` at import time
(typically in your routes/<feature>.py). See docs/dev/FEATURE_CONTRACT.md.

Handler contract
----------------
    handler(conn, worker: dict, args: dict) -> dict

    {"ok": bool,                         # False = could not do it (speak says why)
     "speak": str | {lang_code: str},    # what to say aloud; a plain str is already in the
                                         #   worker's language; a dict is keyed by lang code
     "ui": {"go": "<screen>", ...},      # optional UI instruction for the frontend
     "data": {...}}                      # optional machine-readable payload

Tools with `confirm=True` write money records. For these:
  * handler  = PREVIEW step. Must NOT write. Returns the draft + the read-back text in
               `speak`, and `data["pending"] = {"tool": name, "args": {...}}` holding exactly
               what `commit` needs.
  * commit   = performs the write, called only after the worker said yes.
Always execute tools through `run_tool(...)`, which enforces this.
"""
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional

from . import languages  # lang: registry
from . import extractor, i18n, ledger, wages

Handler = Callable[[object, dict, dict], dict]


@dataclass
class Tool:
    name: str
    description: str                      # English, written for the LLM
    parameters: dict                      # JSON schema (type: object)
    handler: Handler
    confirm: bool = False                 # True -> read back + wait for yes before commit
    examples: List[str] = field(default_factory=list)   # sample utterances, several languages
    commit: Optional[Handler] = None      # required when confirm=True
    group: str = ""                       # optional help-screen group: money|diary|navigation|evidence|safety|legal|other


TOOLS: Dict[str, Tool] = {}


def register(tool: Tool) -> Tool:
    if not tool.name or not isinstance(tool.parameters, dict):
        raise ValueError("tool needs a name and a JSON-schema parameters dict")
    if tool.confirm and tool.commit is None:
        raise ValueError(f"tool {tool.name}: confirm=True requires a commit handler")
    TOOLS[tool.name] = tool
    return tool


def tool_specs() -> list:
    """Tool list in the shape LLM function-calling APIs expect."""
    return [{"type": "function", "function": {"name": t.name, "description": t.description,
                                              "parameters": t.parameters}}
            for t in TOOLS.values()]


def run_tool(name: str, conn, worker: dict, args: Optional[dict] = None,
             confirmed: bool = False) -> dict:
    """Execute a tool. confirm-tools: confirmed=False -> preview, confirmed=True -> commit."""
    tool = TOOLS.get(name)
    if tool is None:
        return {"ok": False, "speak": "", "data": {"error": "unknown_tool", "tool": name}}
    args = dict(args or {})
    fn = tool.commit if (tool.confirm and confirmed) else tool.handler
    return fn(conn, worker, args)


def speak_text(result: dict, lang: str) -> str:
    """Resolve result['speak'] (str or dict) to text for one language."""
    sp = result.get("speak") or ""
    if isinstance(sp, dict):
        return languages.pick(sp, lang) or next(iter(sp.values()), "")   # lang: lang -> hi -> en
    return sp


# ------------------------------------------------------------ starter tools

def _get_balance(conn, worker: dict, args: dict) -> dict:
    s = ledger.summary(conn, worker)
    q = str(args.get("question") or "")
    speak = _balance_detail(worker["language"], s, q) if _wants_detail(q) else _balance_short(worker["language"], s)
    keys = ("net_owed", "total_earned", "total_paid", "total_pending", "total_advance", "total_shortfall",
            "days_worked", "total_hours", "underpaid_days", "chain_valid")
    return {"ok": True, "speak": speak, "data": {k: s[k] for k in keys}}


def _kw_in(text: str, words) -> bool:
    import unicodedata
    t = unicodedata.normalize("NFKC", text or "").lower()
    n = " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in t).split())
    toks, padded = set(n.split()), f" {n} "
    return any((f" {w} " in padded if " " in w else w in toks) if w.isascii() else w in n for w in words)


def _wants_detail(question: str) -> bool:
    """'How much did I earn / was I paid / is pending / how many days' wants the breakdown;
    'how much is owed / mera baaki' keeps the one-line answer."""
    from .voice_agent_text import DETAIL_WORDS
    return bool(question) and _kw_in(question, DETAIL_WORDS)


def _balance_detail(lang: str, s: dict, question: str) -> str:
    """Days, hours, earned, paid, pending, advance, then the bottom line (and underpayment)."""
    from .voice_agent_text import EARN_WORDS
    t = languages.pick(i18n.SUMMARY, lang, i18n.SUMMARY["en"])
    if not s["days_worked"] and not s["total_advance"]:
        return t["none"]
    out = []
    if _kw_in(question, EARN_WORDS) and t.get("earned"):
        out.append(t["earned"].format(earned=i18n.num(s.get("total_earned") or 0)))
    out.append(t["main"].format(days=i18n.num(s["days_worked"]), hours=i18n.num(s["total_hours"]),
                                paid=i18n.num(s["total_paid"]), pending=i18n.num(s["total_pending"]),
                                advance=i18n.num(s["total_advance"])))
    out.append(_balance_short(lang, s))
    return " ".join(out)


def _balance_short(lang: str, s: dict) -> str:
    """Voice-length answer: the bottom line (owed / over-advanced / even) + the underpayment, if any.
    The full multi-sentence summary stays on the Home screen (`spoken_summary`)."""
    t = languages.pick(i18n.SUMMARY, lang, i18n.SUMMARY["en"])   # lang: fallback chain
    if not s["days_worked"] and not s["total_advance"]:
        return t["none"]
    net = s["net_owed"]
    out = [t["owed"].format(net=i18n.num(net)) if net > 0 else
           t["over"].format(net=i18n.num(-net)) if net < 0 else t["even"]]
    if s["underpaid_days"]:
        out.append(t["short"].format(u=i18n.num(s["underpaid_days"]), s=i18n.num(s["total_shortfall"])))
    return " ".join(out)


_NEED_DETAILS = {
    "hi-IN": "कितने घंटे काम किया या कितने पैसे मिले, बताइए।",
    "bn-IN": "কত ঘণ্টা কাজ করেছেন বা কত টাকা পেয়েছেন, বলুন।",
    "od-IN": "କେତେ ଘଣ୍ଟା କାମ କଲେ କିମ୍ବା କେତେ ଟଙ୍କା ମିଳିଲା, କୁହନ୍ତୁ।",
    "ta-IN": "எத்தனை மணி நேரம் வேலை செய்தீர்கள் அல்லது எவ்வளவு பணம் கிடைத்தது என்று சொல்லுங்கள்.",
    "te-IN": "ఎన్ని గంటలు పని చేశారు లేదా ఎంత డబ్బు వచ్చింది చెప్పండి.",
    "kn-IN": "ಎಷ್ಟು ಗಂಟೆ ಕೆಲಸ ಮಾಡಿದಿರಿ ಅಥವಾ ಎಷ್ಟು ಹಣ ಸಿಕ್ಕಿತು ಹೇಳಿ.",
    "ml-IN": "എത്ര മണിക്കൂർ ജോലി ചെയ്തു അല്ലെങ്കിൽ എത്ര പണം കിട്ടി എന്ന് പറയൂ.",
    "en-IN": "Please tell me how many hours you worked or how much you were paid.",
}

_DRAFT_FIELDS = ("work_date", "site", "contractor", "start_time", "end_time", "hours",
                 "amount_paid", "amount_pending", "advance", "notes", "kharchi", "utr")   # polish: keep kharchi; utr: keep the reference


def _log_work_preview(conn, worker: dict, args: dict) -> dict:
    lang = args.get("language") or worker["language"]
    transcript = (args.get("transcript") or "").strip()
    draft, source = extractor.extract(transcript, lang) if transcript else (
        extractor.Draft().model_dump(), "none")
    for k in _DRAFT_FIELDS:                      # explicit values from the LLM win
        if args.get(k) is not None:
            draft[k] = args[k]
    check_data = {**draft, "entry_type": "work"}
    if not ledger.entry_has_content(check_data):
        return {"ok": False, "speak": languages.pick(_NEED_DETAILS, lang, _NEED_DETAILS["en-IN"]),
                "data": {"draft": draft, "missing_fields": extractor.missing_fields(draft)}}
    min_daily = wages.min_daily_wage(conn, worker["city"], draft.get("work_date"))  # rules: table lookup, same figure by default
    day_wage = (draft["amount_paid"] or 0) + (draft["amount_pending"] or 0)
    check = wages.wage_check(min_daily, draft["hours"], day_wage)
    pending_args = {"draft": draft, "transcript": transcript, "language": lang}
    return {"ok": True,
            "speak": i18n.confirmation_text(lang, draft, check["shortfall"]),
            "data": {"draft": draft, "wage_check": check, "source": source,
                     "missing_fields": extractor.missing_fields(draft),
                     "needs_confirmation": True,
                     "pending": {"tool": "log_work_entry", "args": pending_args}}}


def _log_work_commit(conn, worker: dict, args: dict) -> dict:
    """Save a previously previewed draft (args = the preview's data.pending.args)."""
    draft = dict(args.get("draft") or {})
    if not draft:
        return {"ok": False, "speak": "", "data": {"error": "no_draft"}}
    lang = args.get("language") or worker["language"]
    data = {**draft, "transcript": args.get("transcript") or "", "language": lang,
            "entry_type": "work"}
    kharchi = 0.0
    try:
        kharchi = float(data.pop("kharchi", 0) or 0)      # polish: "8 ghante kaam, 200 kharchi" = work + own kharchi entry
    except (TypeError, ValueError):
        pass
    with conn.transaction():
        saved = ledger.save_entry(conn, worker, data)
        if kharchi > 0:
            ledger.save_entry(conn, worker, {
                "entry_type": "kharchi", "amount": kharchi, "work_date": data.get("work_date"),
                "contractor": data.get("contractor"), "site": data.get("site"),
                "engagement_id": saved.get("engagement_id"), "transcript": data["transcript"],
                "language": lang})
    s = ledger.summary(conn, worker)
    return {"ok": True, "speak": s["spoken_summary"], "ui": {"go": "home"},
            "data": {"entry": saved, "net_owed": s["net_owed"]}}


SCREEN_LABELS = {  # spoken names of the four main screens
    "home": {"hi-IN": "होम", "bn-IN": "হোম", "od-IN": "ହୋମ", "ta-IN": "முகப்பு", "te-IN": "హోమ్",
             "kn-IN": "ಮುಖಪುಟ", "ml-IN": "ഹോം", "en-IN": "Home"},
    "ledger": {"hi-IN": "बही-खाता", "bn-IN": "খাতা", "od-IN": "ଖାତା", "ta-IN": "கணக்கு", "te-IN": "లెక్క",
               "kn-IN": "ಲೆಕ್ಕ", "ml-IN": "കണക്ക്", "en-IN": "Ledger"},
    "complaint": {"hi-IN": "शिकायत", "bn-IN": "অভিযোগ", "od-IN": "ଅଭିଯୋଗ", "ta-IN": "புகார்",
                  "te-IN": "ఫిర్యాదు", "kn-IN": "ದೂರು", "ml-IN": "പരാതി", "en-IN": "Complaint"},
    "more": {"hi-IN": "और", "bn-IN": "আরও", "od-IN": "ଅଧିକ", "ta-IN": "மேலும்", "te-IN": "మరిన్ని",
             "kn-IN": "ಇನ್ನಷ್ಟು", "ml-IN": "കൂടുതൽ", "en-IN": "More"},
}


# voicenav: every parameterless screen can be opened by voice (35 ids); the four above keep their short names
from . import voicenav as _vn, voicenav_text as _vnt  # voicenav:
for _sid in _vnt.SCREEN_IDS:  # voicenav:
    SCREEN_LABELS.setdefault(_sid, dict(_vnt.TITLES[_sid]))  # voicenav:


def _open_screen(conn, worker: dict, args: dict) -> dict:
    screen = args.get("screen")
    if screen not in SCREEN_LABELS:
        return {"ok": False, "speak": "", "data": {"error": "unknown_screen", "allowed": list(SCREEN_LABELS)}}
    return {"ok": True, "speak": _vn.label_for(conn, worker, screen, worker.get("language"), SCREEN_LABELS),  # voicenav:
            "ui": {"go": screen}, "data": {"screen": screen}}


register(Tool(
    name="get_balance",
    description="Tell the worker how much money they are owed: wages earned, paid, pending, advances "
                "taken, days and hours worked and any underpayment. Use for 'how much do I get', 'mera hisaab', "
                "'how much did I earn', 'how much is pending', 'kitne din kaam kiya'.",
    parameters={"type": "object", "properties": {
        "question": {"type": "string", "description": "the worker's question, word for word"}}, "required": []},
    handler=_get_balance,
    examples=["Mera kitna baaki hai?", "मेरा हिसाब बताओ", "আমার কত পাওনা আছে?",
              "எனக்கு எவ்வளவு பாக்கி இருக்கிறது?", "How much am I owed?"],
))

register(Tool(
    name="log_work_entry",
    description="Record one day of work from what the worker said (hours, site, contractor, "
                "money paid / pending / advance). Pass the worker's own words in `transcript`; "
                "other fields are optional overrides. Always read the draft back and wait for "
                "a yes before saving. If other people worked too ('main aur Sunita', 'hum dono', "
                "'meri biwi aur maine') use log_team_work instead.",   # polish
    parameters={"type": "object", "properties": {
        "transcript": {"type": "string", "description": "the worker's words, any Indian language"},
        "work_date": {"type": "string", "description": "YYYY-MM-DD"},
        "site": {"type": "string"}, "contractor": {"type": "string"},
        "start_time": {"type": "string", "description": "HH:MM 24h"},
        "end_time": {"type": "string", "description": "HH:MM 24h"},
        "hours": {"type": "number"}, "amount_paid": {"type": "number"},
        "amount_pending": {"type": "number"}, "advance": {"type": "number"},
    }, "required": ["transcript"]},
    handler=_log_work_preview, commit=_log_work_commit, confirm=True,
    examples=["Aaj 8 ghante kaam kiya, 600 mile, 200 baaki hai", "आज सुरेश ठेकेदार के साथ 9 घंटे काम किया",
              "இன்று 8 மணி நேரம் வேலை செய்தேன், 500 கிடைத்தது", "Worked 8 hours today, got 600"],
))

register(Tool(
    name="open_screen",
    description="Open any screen of the app by id: home, ledger (the diary of entries), complaint (wage "  # voicenav:
                "complaint / legal help), more (menu), settle (letter asking for pay owed), rules (check my pay), "
                "chain (chain and promises), team, proof (who is my contractor), evidence (my photos and proof), "
                "checkin (site check-in), export (download my record), mycase (my case), callback (call me back), "
                "help (helpdesk help), injury, injury_new (report an injury), wreg (government registrations), "
                "benefits, ration (ration card away from home), safety, privatehelp, family (family access), "
                "familysum (summary for home), privacy, voice_help, whatsapp, langdetect, people, langreport, "
                "claimguide (where to file), anon (report without my name), bonded, team_claim, install, "
                "slip (weekly / monthly wage slip: work money, received, balance).",
    parameters={"type": "object", "properties": {
        "screen": {"type": "string", "enum": list(SCREEN_LABELS)}},  # voicenav: all screen ids
        "required": ["screen"]},
    handler=_open_screen,
    examples=["Bahi khata kholo", "शिकायत वाला पेज खोलो", "ledger dikhao", "Open my complaint",
              "परिवार की पहुँच खोलो", "open my case", "मेरी सुरक्षा खोलो", "go to ration card"],  # voicenav:
))
