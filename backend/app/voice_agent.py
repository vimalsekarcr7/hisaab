"""Voice agent brain: understand -> (ask / confirm) -> act -> reply.

`process(conn, worker, state, text, lang, forced_intent)` runs ONE conversational turn and returns
a `Reply`; the HTTP layer (routes/voice_agent.py) does STT before it and TTS after it.

Understanding has two layers:
  1. rules  - instant keyword intents in all 8 languages (yes/no/cancel/help/repeat/balance/open
              a screen, and "this sounds like a work log"); no LLM, no network.
  2. LLM    - Sarvam chat is shown `agent_tools.tool_specs()` and answers strict JSON
              {"tool","args","missing","reply","intent","language"}.
Money records are never written without an explicit yes (confirm tools: preview -> read back ->
commit). Conversation state (pending confirmation / task being slot-filled) lives in the session.
"""
import json
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from . import agent_tools, extractor, i18n, sarvam
from . import languages  # lang: registry + fallback chain
from . import voice_correction as vc
from . import voice_agent_routes as vroutes  # polish
from .voice_correction_text import FIX_EXAMPLES, FIX_TITLE
from .config import settings
from .voice_agent_text import (BALANCE, DETAIL_WORDS, HOW_MUCH, CANCEL, COMPLAINT_VERBS, FILLER, HELP, LANG_NAMES, NAME_FILLER, NO, OPEN_VERBS,
                               HOUR_WORDS, OTHER_MONEY_WORDS, REPEAT, SCREEN_WORDS, SKIP_WORDS, WORK_WORDS, YES,
                               ZERO_WORDS, TEXT, tx)

log = logging.getLogger("hisaab.voice_agent")

LOG_TOOL = "log_work_entry"
EXTRA_RULES: list = []   # chain: fn(conn, worker, text) -> {"tool","args"} | None, tried before the work-log rules


@dataclass
class Reply:
    text: str = ""
    state: str = "done"                    # done | need_info | confirm | error
    pending: Optional[dict] = None
    ui: dict = field(default_factory=dict)
    tool: Optional[str] = None
    tool_result: Optional[dict] = None
    source: str = "rules"                  # rules | llm | task
    error: Optional[str] = None


# ------------------------------------------------------------------ text helpers

def norm(text: str) -> str:
    """Lower-case, NFKC, punctuation -> space (letters, marks and digits are kept)."""
    text = unicodedata.normalize("NFKC", text or "").lower()
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def _kw(ntext: str, toks: set, words) -> bool:
    padded = f" {ntext} "
    for w in words:
        if w.isascii():
            if (" " in w and f" {w} " in padded) or w in toks:
                return True
        elif w in ntext:
            return True
    return False


def _has_digit(text: str) -> bool:
    return any(c.isdigit() for c in text)


def rule_intent(text: str) -> Optional[dict]:
    """Instant intent from keywords. Returns {"intent": ..., "screen"?: ...} or None."""
    n = norm(text)
    if not n:
        return None
    toks_l = n.split()
    toks = set(toks_l)
    short = len(toks_l) <= 4
    if short and _kw(n, toks, CANCEL):
        return {"intent": "cancel"}
    if short and toks_l and all(t in YES or t in NO or t in FILLER for t in toks_l):
        y, no = any(t in YES for t in toks_l), any(t in NO for t in toks_l)
        if y and not no:
            return {"intent": "yes"}
        if no and not y:
            return {"intent": "no"}
    if len(toks_l) <= 9 and not _has_digit(n):           # voicenav: "<screen> खोलो / open <screen>" for ANY screen
        from . import voicenav
        _sid = voicenav.match_screen(text)
        if _sid:
            return {"intent": "open", "screen": _sid}
    if len(toks_l) <= 6 and _kw(n, toks, HELP):
        return {"intent": "help"}
    if len(toks_l) <= 3 and _kw(n, toks, REPEAT):
        return {"intent": "repeat"}
    digits = _has_digit(n)
    if not digits and len(toks_l) <= 7 and not _kw(n, toks, WORK_WORDS[:3]):
        if _kw(n, toks, BALANCE) or ({"kitna", "kitne"} & toks and
                                    {"milega", "milna", "paise", "paisa", "dena"} & toks):
            return {"intent": "balance"}
    if not digits and len(toks_l) <= 10 and _kw(n, toks, HOW_MUCH) and _kw(n, toks, DETAIL_WORDS):
        return {"intent": "balance"}      # "how much did I earn / is pending", "kitne din kaam kiya"
    if not digits and len(toks_l) <= 7:   # fix: "I want to make a complaint" is 6 words
        for screen, words in SCREEN_WORDS.items():
            if screen in agent_tools.SCREEN_LABELS and _kw(n, toks, words) and (
                    len(toks_l) <= 2 or _kw(n, toks, OPEN_VERBS)
                    or (screen == "complaint" and _kw(n, toks, COMPLAINT_VERBS))):   # fix: "make a complaint"
                return {"intent": "open", "screen": screen}
    if _kw(n, toks, WORK_WORDS) and not _kw(n, toks, OTHER_MONEY_WORDS):
        if digits or _kw(n, toks, HOUR_WORDS):
            return {"intent": "log"}
    return None


def _looks_like_log_nokey(text: str) -> bool:
    """With no LLM key anything with a number and work/money words is still tried as a work log."""
    n = norm(text)
    return _has_digit(n) and len(n.split()) >= 3


# ------------------------------------------------------------------ state helpers

def new_state() -> dict:
    return {"pending": None, "task": None, "last_reply": "", "fix": None}


def _lang_ok(lang: str) -> str:
    return lang if lang in LANG_NAMES else "hi-IN"


def _speak(res: dict, lang: str) -> str:
    return agent_tools.speak_text(res, lang)


def _slip_hint(res: dict, text: str) -> dict:
    """slip: "इस महीने की पर्ची दिखाओ" opens the slip on the month, "पिछले हफ़्ते..." on last week."""
    ui = res.get("ui") if isinstance(res, dict) else None
    if isinstance(ui, dict) and ui.get("go") == "slip":
        from . import slip
        p = slip.voice_period(text)
        if p:
            res["ui"] = {**ui, "slip_period": p}
    return res


def _clean_ui(res: dict) -> dict:
    ui = res.get("ui")
    return dict(ui) if isinstance(ui, dict) else {}


# ------------------------------------------------------------------ tool execution

def _run(conn, worker, name: str, args: dict, confirmed: bool = False) -> dict:
    try:
        if name == LOG_TOOL and not confirmed and args.get("transcript") and settings.sarvam_key_set:
            # the work-log preview extracts fields with an LLM; use the fast model on the voice path
            with sarvam.chat_override(model=settings.agent_model, reasoning=settings.agent_reasoning):
                return agent_tools.run_tool(name, conn, worker, args, confirmed=confirmed)
        return agent_tools.run_tool(name, conn, worker, args, confirmed=confirmed)
    except Exception as exc:  # a tool bug must never break the conversation
        log.exception("tool %s failed: %s", name, exc)
        return {"ok": False, "speak": "", "data": {"error": "tool_failed", "detail": str(exc)[:200]}}


def _pub(pend: dict) -> dict:
    """The pending confirmation as the client sees it (the keypad block never carries the amount)."""
    out = {"tool": pend["tool"], "args": pend.get("args") or {}, "preview": pend.get("speak", "")}
    kp = pend.get("keypad")
    if kp:
        out["keypad"] = {"required": not kp.get("ok"), "reason": kp.get("reason"),
                         "digits": len(str(int(kp["amount"]))), "tries": kp.get("tries", 0)}
    return out


def _confirm_text(pend: dict, lang: str) -> str:
    text = pend.get("speak", "")
    if text and "?" not in text[-3:] and "？" not in text[-3:]:
        text = f"{text} {tx('is_right', lang)}"
    kp = pend.get("keypad")
    if kp and not kp.get("ok"):
        text = f"{text} {tx('keypad_ask_doubt' if kp.get('reason') == 'doubt' else 'keypad_ask', lang)}"
    return text


def _finish_tool(st: dict, tool_name: str, res: dict, lang: str, source: str, heard: str = "",
                 only: Optional[list] = None, trusted: Optional[tuple] = None) -> Reply:
    """Turn one tool result into a Reply (confirm tools -> state 'confirm').
    heard = what the worker said for this draft (amount double-check); only = amount fields a correction
    touched; trusted = (field, amount) the worker already typed on the keypad."""
    tool = agent_tools.TOOLS.get(tool_name)
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    text = _speak(res, lang) or ""
    if not res.get("ok"):
        if data.get("error") in ("tool_failed", "unknown_tool"):
            return Reply(tx("error", lang), "error", tool=tool_name, tool_result=data, source=source,
                         error=data.get("error"))
        need = data.get("missing") or data.get("missing_fields")
        return Reply(text or tx("error", lang), "need_info" if need else "error", ui=_clean_ui(res),
                     tool=tool_name, tool_result=data, source=source)
    pend = data.get("pending")
    if tool and tool.confirm and isinstance(pend, dict) and pend.get("tool"):
        pending = {"tool": pend["tool"], "args": pend.get("args") or {}, "speak": text}
        kp = vc.keypad_need(pending["args"], heard, bool(st.get("low")), only)
        if kp and trusted and trusted == (kp["field"], kp["amount"]):
            kp = None
        if kp:
            pending["keypad"] = kp
        st["pending"] = pending
        st["task"] = None
        text = _confirm_text(pending, lang)
        return Reply(text, "confirm", pending={**_pub(pending), "preview": text}, ui=_clean_ui(res),
                     tool=tool_name, tool_result=data, source=source)
    st["task"] = None
    if tool_name == "open_screen" and text:
        text = tx("opening", lang, screen=text)
    return Reply(text, "done", ui=_clean_ui(res), tool=tool_name, tool_result=data, source=source)


def _commit(conn, worker, st: dict, lang: str) -> Reply:
    pend = st.get("pending")
    st["pending"] = None                      # cleared first: a double "yes" can never commit twice
    if not pend:
        return Reply(tx("nothing_pending", lang), "done")
    res = _run(conn, worker, pend["tool"], pend.get("args") or {}, confirmed=True)
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    if not res.get("ok"):
        return Reply(_speak(res, lang) or tx("error", lang), "error", tool=pend["tool"], tool_result=data,
                     error=data.get("error") or "commit_failed")
    ui = _clean_ui(res)
    ui["refresh"] = True
    body = _speak(res, lang)
    text = tx("saved", lang) + (" " + body if body and len(body) <= 120 else "")
    return Reply(text, "done", ui=ui, tool=pend["tool"], tool_result=data)


# ------------------------------------------------------------------ work log (slot filling)

def _parse_name(answer: str) -> Optional[str]:
    words = []
    for w in (answer or "").split():
        w = w.strip(",.;:!?।|\"'()")
        if not w or _has_digit(w) or w.lower() in NAME_FILLER or w in NAME_FILLER:
            continue
        words.append(w)
    name = " ".join(words[:3])
    if name and name.isascii():
        name = name.title()
    return name or None


def _parse_amount(answer: str) -> dict:
    text = extractor.normalize_digits(answer or "")
    amt = extractor._amounts(text)
    out = {}
    if amt["paid"] is not None:
        out["amount_paid"] = amt["paid"]
    if amt["pending"] is not None:
        out["amount_pending"] = amt["pending"]
    if amt["advance"] is not None:
        out["advance"] = amt["advance"]
    if out:
        return out
    m = extractor.NUM_RE.search(text)
    if m:
        try:
            return {"amount_paid": float(m.group().replace(",", ""))}
        except ValueError:
            pass
    n = norm(text)
    if _kw(n, set(n.split()), ZERO_WORDS) or (set(n.split()) & NO):
        return {"amount_paid": 0.0}
    return {}


def _log_args(task: dict, lang: str) -> dict:
    full = " ".join(task["raw"])
    if task.get("draft") is None:
        return {"transcript": full, "language": lang}
    explicit = {k: v for k, v in task["draft"].items() if v is not None}
    return {**explicit, "transcript": "", "language": lang}


def _log_step(conn, worker, st: dict, task: dict, lang: str) -> Reply:
    """Run the work-log preview; ask ONE missing thing, or hand over to the confirmation."""
    res = _run(conn, worker, LOG_TOOL, _log_args(task, lang))
    data = res.get("data") if isinstance(res.get("data"), dict) else {}
    if not res.get("ok"):
        task["draft"], task["field"] = None, "details"
        st["task"] = task
        if data.get("error"):
            return _finish_tool(st, LOG_TOOL, res, lang, "task")
        return Reply(_speak(res, lang), "need_info", tool=LOG_TOOL, tool_result=data, source="task")
    draft = data.get("draft") or {}
    if draft.get("start_time") and not draft.get("end_time"):
        draft["start_time"] = None            # a lone start time next to "N hours" is a model guess
    task["draft"] = draft = dict(draft)
    if task.get("team") and draft.get("contractor"):     # polish: "main aur Sunita ne" is not a contractor
        c = str(draft["contractor"]).casefold()
        if any(c == n.casefold() or c in n.casefold() or n.casefold() in c for n in task["team"]["names"]):
            draft["contractor"] = None
    asked = task["asked"]
    q = None
    if not draft.get("contractor") and "contractor" not in asked:
        asked.append("contractor"); task["field"] = "contractor"; q = tx("ask_contractor", lang)
    elif all(draft.get(k) is None for k in ("amount_paid", "amount_pending", "advance")) \
            and "amount" not in asked:
        asked.append("amount"); task["field"] = "amount"; q = tx("ask_amount", lang)
    if q:
        st["task"] = task
        return Reply(q, "need_info", tool=LOG_TOOL, tool_result={"draft": draft}, source="task")
    if task.get("team") and "log_team_work" in agent_tools.TOOLS:      # polish: co-workers named -> team tool
        targs = {"transcript": task["raw"][0], "language": lang}
        for k in ("work_date", "site", "contractor", "hours", "amount_paid", "amount_pending"):
            if draft.get(k) is not None:
                targs[k] = draft[k]
        st["task"] = None
        return _finish_tool(st, "log_team_work", _run(conn, worker, "log_team_work", targs), lang, "task",
                            heard=" ".join(task.get("heard") or task["raw"]))
    # keep the worker's own words (all turns) on the saved entry, not the empty follow-up transcript
    pend = (data.get("pending") or {})
    if isinstance(pend.get("args"), dict):
        pend["args"]["transcript"] = " ".join(task["raw"])
    st["task"] = None
    return _finish_tool(st, LOG_TOOL, res, lang, "task", heard=" ".join(task.get("heard") or task["raw"]))


def _team_in(conn, worker, text: str) -> Optional[dict]:
    """polish: does this work-log utterance say that co-workers worked too ("main aur Sunita", "hum dono")?"""
    if "log_team_work" not in agent_tools.TOOLS:
        return None
    try:
        from . import gang
        members = gang.list_members(conn, worker["id"])
        det = gang.detect(text, members)
    except Exception:
        log.exception("team detection failed")
        return None
    if not (det.get("mentioned") or det.get("new_names") or det.get("relations") or det.get("team_hint")):
        return None
    names = list(det.get("new_names") or []) + [m["name"] for m in members if m["id"] in det.get("mentioned", [])]
    return {"names": names}


def _log_start(conn, worker, st: dict, transcript: str, lang: str) -> Reply:
    st["pending"] = None
    task = {"tool": LOG_TOOL, "raw": [transcript], "draft": None, "asked": [], "field": None,
            "heard": [transcript], "team": _team_in(conn, worker, transcript)}
    if task["team"] is None:
        task.pop("team")
    return _log_step(conn, worker, st, task, lang)


def _log_continue(conn, worker, st: dict, task: dict, text: str, kind: Optional[str], lang: str) -> Optional[Reply]:
    fld = task.get("field")
    n = norm(text)
    draft = task.get("draft") or {}
    task.setdefault("heard", list(task["raw"])).append(text)      # every number the worker said (amount check)
    if fld == "contractor":
        if kind in ("no",) or _kw(n, set(n.split()), SKIP_WORDS):
            pass                                       # skipped: stays unknown
        elif kind == "yes":
            st["task"] = task
            return Reply(tx("ask_contractor", lang), "need_info", tool=LOG_TOOL, source="task")
        else:
            name = _parse_name(text)
            if name:
                task["draft"] = {**draft, "contractor": name}
            if _has_digit(n) and not any(draft.get(k) is not None for k in
                                         ("amount_paid", "amount_pending", "advance")):
                amt = _parse_amount(text)
                if amt:
                    task["draft"] = {**(task["draft"] or draft), **amt}
    elif fld == "amount":
        if kind == "yes":
            st["task"] = task
            return Reply(tx("ask_amount", lang), "need_info", tool=LOG_TOOL, source="task")
        amt = _parse_amount(text)
        if amt:
            task["draft"] = {**draft, **amt}
    else:                                              # "details": the worker adds more words
        task["raw"].append(text)
        task["draft"] = None
    return _log_step(conn, worker, st, task, lang)


# ------------------------------------------------------------------ LLM routing

ROUTER_PROMPT = """You are Hisaab, the voice assistant of a migrant construction worker in India. The worker speaks {lang_name} (often mixed with Hindi/English). Pick the right TOOL for what they said, or answer briefly.

TOOLS:
{tools}

Reply with ONLY one JSON object, no other text:
{{"tool": "<tool name or null>", "args": {{...}}, "missing": ["required args still unknown"], "reply": "<one short sentence in {lang_name}>", "intent": null}}

Rules:
- Never invent amounts, names or dates; only use what the worker said. Numbers as digits.
- For log_work_entry put the worker's exact words in args.transcript.
- If a required arg is missing set tool to the tool, list it in "missing", and put ONE short question in "reply".
- If no tool fits, set tool null and put a short helpful answer or question in "reply".
- If a CONFIRMATION is pending and the worker is answering it, set "intent" to "yes" or "no" (only when clearly said) and tool null.
- "reply" must be in {lang_name}, plain words, under 20 words.
- You cannot save anything yourself: NEVER say that something was saved or recorded. Money, work or payment talk with numbers means tool log_work_entry (the app asks the worker to confirm first).
Today is {today}.{context}"""


def _tools_block() -> str:
    lines = []
    for t in agent_tools.TOOLS.values():
        props = (t.parameters or {}).get("properties") or {}
        req = set((t.parameters or {}).get("required") or [])
        ps = ", ".join(f"{k}{'*' if k in req else ''}:{(v or {}).get('type', 'string')}" for k, v in props.items())
        lines.append(f"- {t.name}({ps}): {t.description[:200]}")
    return "\n".join(lines)


def parse_router_json(content: str) -> dict:
    try:
        obj = extractor._parse_llm_json(content)
    except (ValueError, json.JSONDecodeError):
        raise ValueError("router returned no JSON")
    tool = obj.get("tool")
    if isinstance(tool, str) and tool.strip().lower() in ("", "null", "none"):
        tool = None
    args = obj.get("args")
    missing = obj.get("missing")
    if isinstance(tool, str):
        tool = re.sub(r"[^A-Za-z0-9_]", "", tool)       # "get_balance()" -> "get_balance"
        tool = tool or None
    return {"tool": tool if isinstance(tool, str) else None,
            "args": args if isinstance(args, dict) else {},
            "missing": [m for m in missing if isinstance(m, str)] if isinstance(missing, list) else [],
            "reply": obj.get("reply") if isinstance(obj.get("reply"), str) else "",
            "intent": obj.get("intent") if obj.get("intent") in ("yes", "no") else None}


def llm_route(text: str, lang: str, st: dict) -> dict:
    ctx = ""
    task, pend = st.get("task"), st.get("pending")
    if task and task.get("tool") != LOG_TOOL:
        ctx += (f"\nACTIVE TASK: tool={task['tool']} args so far={json.dumps(task.get('args') or {}, ensure_ascii=False)}; "
                f"you asked: \"{task.get('question', '')}\". The worker's new words answer it: merge into args.")
    if pend:
        ctx += f"\nCONFIRMATION PENDING: \"{pend.get('speak', '')}\""
    system = ROUTER_PROMPT.format(lang_name=LANG_NAMES.get(lang, "Hindi"), tools=_tools_block(),
                                  today=date.today().isoformat(), context=ctx)
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    # fast conversational model first; the strong reasoning model only if that one fails or rambles
    attempts = [(settings.agent_model, settings.agent_reasoning)]
    if settings.agent_model != settings.llm_model:
        attempts.append((settings.llm_model, None))
    last = None
    for model, reasoning in attempts:
        try:
            return parse_router_json(sarvam.chat(msgs, max_tokens=4000, model=model, reasoning=reasoning))
        except (sarvam.SarvamError, ValueError) as exc:
            log.warning("router model %s failed: %s", model, exc)
            last = exc
    raise last


def _missing_required(tool, args: dict) -> list:
    req = (tool.parameters or {}).get("required") or []
    return [r for r in req if args.get(r) in (None, "")]


def _apply_route(conn, worker, st: dict, route: dict, text: str, lang: str) -> Reply:
    name = route["tool"]
    if route.get("intent") and st.get("pending") and not name:
        if route["intent"] == "yes":
            return _commit(conn, worker, st, lang)
        return _start_fix(st, st["pending"], lang)
    if not name:
        if _has_digit(text) and LOG_TOOL in agent_tools.TOOLS and not st.get("pending"):
            return _log_start(conn, worker, st, text, lang)        # numbers: never trust a free-text claim
        return Reply(route["reply"] or tx("unknown", lang), "done", source="llm")
    if name == "record_payment":   # utr: the payment tool can find a UTR in the words if the model left it out
        route.setdefault("args", {})
        if not route["args"].get("utr"):
            from . import utr as _utr
            u = _utr.find(text)
            if u:
                route["args"]["utr"] = u
    tool = agent_tools.TOOLS.get(name)
    if tool is None:
        log.warning("router picked unknown tool %r", name)
        return Reply(tx("tool_unknown", lang), "error", source="llm", error="unknown_tool")
    if name == LOG_TOOL:
        st["pending"] = None
        return _log_start(conn, worker, st, (route["args"].get("transcript") or text), lang)
    args = {k: v for k, v in route["args"].items() if v is not None}
    miss = _missing_required(tool, args)
    if miss:
        st["task"] = {"tool": name, "args": args, "question": route["reply"], "missing": miss}
        return Reply(route["reply"] or tx("need_more", lang), "need_info", tool=name, source="llm")
    st["pending"] = None
    st["last_tool"] = name
    if name == "get_balance":
        args["question"] = text           # what exactly was asked decides how much of the breakdown is spoken
    return _finish_tool(st, name, _run(conn, worker, name, args), lang, "llm", heard=text)


# ------------------------------------------------------------------ polish: keyword tool routes (no LLM)

def _rule_tool(conn, worker, st: dict, text: str, lang: str) -> Optional[Reply]:
    m = vroutes.match(text)
    if not m or m["tool"] not in agent_tools.TOOLS:
        return None
    st["pending"] = None
    r = _finish_tool(st, m["tool"], _run(conn, worker, m["tool"], dict(m["args"])), lang, "rules", heard=text)
    if m.get("go") and r.state == "done" and not r.ui.get("go"):
        r.ui = {**r.ui, "go": m["go"]}
    return r


# ------------------------------------------------------------------ main entry

NAV_KINDS = ("help", "repeat", "balance", "open")


def _reask(pend: dict, lang: str) -> Reply:
    kp = pend.get("keypad")
    text = tx("keypad_ask_doubt" if kp.get("reason") == "doubt" else "keypad_ask", lang) \
        if kp and not kp.get("ok") else tx("ask_yes_no", lang)
    return Reply(text, "confirm", pending=_pub(pend))


# ------------------------------------------------------------------ field-level correction

def _start_fix(st: dict, pend: dict, lang: str) -> Reply:
    """A "no" at the confirm step: nothing is discarded; ask WHAT to change."""
    st["pending"] = None
    st["fix"] = {"pend": pend, "tries": 0}
    return Reply(tx("ask_correct", lang), "need_info", tool=pend["tool"])


def _give_up_fix(st: dict, pend: dict, lang: str) -> Reply:
    st["fix"] = None
    st["task"] = {"tool": pend["tool"], "redo": True}
    return Reply(tx("ask_change", lang), "need_info", tool=pend["tool"])


def _do_correction(conn, worker, st: dict, pend: dict, f: dict, text: str, lang: str, source: str,
                   tries: int = 0) -> Reply:
    ap = vc.apply(pend["tool"], pend.get("args") or {}, f, lang)
    if ap.problem:
        st["pending"], st["fix"] = None, {"pend": pend, "tries": tries + 1}
        return Reply(tx("which_amount" if ap.problem == "which_amount" else "ask_which", lang), "need_info",
                     tool=pend["tool"], source=source)
    res = _run(conn, worker, ap.tool, ap.preview_args)
    pdata = res.get("data") if isinstance(res.get("data"), dict) else {}
    pp = pdata.get("pending")
    if res.get("ok") and isinstance(pp, dict) and isinstance(pp.get("args"), dict) and ap.tool == pend["tool"]:
        if (pend.get("args") or {}).get("transcript"):   # keep the worker's own first words on the saved entry
            pp["args"]["transcript"] = pend["args"]["transcript"]
    if not res.get("ok"):                             # e.g. the draft would record nothing: ask again
        st["pending"], st["fix"] = None, {"pend": pend, "tries": tries + 1}
        return Reply(tx("ask_which", lang), "need_info", tool=pend["tool"], source=source)
    st["pending"] = st["fix"] = None
    r = _finish_tool(st, ap.tool, res, lang, source, heard=text, only=ap.amount_fields)
    if r.state == "confirm":
        r.text = f"{tx('fixed', lang)} {r.text}"
        r.pending["preview"] = r.text
    return r


def _fix_turn(conn, worker, st: dict, fix: dict, text: str, kind: Optional[str], lang: str, key: bool) -> Reply:
    pend = fix["pend"]
    tries = int(fix.get("tries") or 0)
    if kind == "yes":                                 # "haan" instead of the correction: read it back again
        st["fix"], st["pending"] = None, pend
        return Reply(_confirm_text(pend, lang), "confirm", pending=_pub(pend))
    if kind == "no":
        if tries >= 1:
            return _give_up_fix(st, pend, lang)
        fix["tries"] = tries + 1
        return Reply(tx("ask_correct", lang), "need_info", tool=pend["tool"])
    f, source = vc.parse_rules(text), "rules"
    if not vc.has_change(f) and key and norm(text):
        try:
            f, source = vc.parse_llm(text, LANG_NAMES.get(lang, "Hindi"), vc.current_summary(
                pend["tool"], pend.get("args") or {})), "llm"
        except (sarvam.SarvamError, ValueError) as exc:
            log.warning("correction via LLM failed: %s", exc)
            f = {}
    if not vc.has_change(f):
        if tries >= 2:
            return _give_up_fix(st, pend, lang)
        fix["tries"] = tries + 1
        return Reply(tx("ask_which", lang), "need_info", tool=pend["tool"])
    return _do_correction(conn, worker, st, pend, f, text, lang, source, tries)


# ------------------------------------------------------------------ keypad double-check

def _keypad_yes(conn, worker, st: dict, pend: dict, kp: dict, lang: str) -> Reply:
    """A spoken yes never skips the keypad. After a typed mismatch, a yes means 'use what I typed'."""
    alt = kp.get("alt")
    if alt is None:
        return _reask(pend, lang)
    ap = vc.set_amount(pend["tool"], pend.get("args") or {}, kp["field"], alt, lang)
    res = _run(conn, worker, ap.tool, ap.preview_args)
    pdata = res.get("data") if isinstance(res.get("data"), dict) else {}
    pp = pdata.get("pending")
    if res.get("ok") and isinstance(pp, dict) and isinstance(pp.get("args"), dict) and \
            (pend.get("args") or {}).get("transcript"):
        pp["args"]["transcript"] = pend["args"]["transcript"]
    st["pending"] = None
    return _finish_tool(st, ap.tool, res, lang, "rules", heard=str(int(alt)), trusted=(kp["field"], alt))


def process_keypad(conn, worker: dict, st: dict, typed, lang: str) -> Reply:
    """The worker typed an amount on the keypad. Equal to the draft amount -> confirmed and saved."""
    lang = _lang_ok(lang)
    worker = {**worker, "language": lang}
    pend = st.get("pending")
    if not pend:
        return Reply(tx("nothing_pending", lang), "done")
    kp = pend.get("keypad")
    try:
        val = float(str(typed).replace(",", ""))
    except (TypeError, ValueError):
        val = -1.0
    if val <= 0:
        return _reask(pend, lang)
    if not kp or kp.get("ok") or val == float(kp["amount"]):
        if kp:
            kp["ok"] = True
        return _commit(conn, worker, st, lang)         # the typed figure is the explicit confirmation
    kp["alt"], kp["tries"] = val, int(kp.get("tries") or 0) + 1
    return Reply(tx("keypad_mismatch", lang, typed=i18n.num(val), heard=i18n.num(kp["amount"])), "confirm",
                 pending=_pub(pend))


def too_short(transcript: str) -> bool:
    """An empty / one-character transcript that carries no digit: the worker was not heard."""
    n = norm(transcript)
    return len(n.replace(" ", "")) < 2 and not _has_digit(n)


def reprompt(st: dict, lang: str) -> Optional[Reply]:
    """Nothing usable was heard while a question is open: say so and ask the same short question again."""
    lang = _lang_ok(lang)
    didnt = tx("didnt_catch", lang)
    if st.get("fix"):
        return Reply(f"{didnt} {tx('ask_correct', lang)}", "need_info", tool=st["fix"]["pend"]["tool"])
    pend = st.get("pending")
    if pend:
        r = _reask(pend, lang)
        r.text = f"{didnt} {r.text}"
        return r
    task = st.get("task")
    if task and st.get("last_reply"):
        return Reply(f"{didnt} {st['last_reply']}", "need_info", tool=task.get("tool"))
    return None


def process(conn, worker: dict, st: dict, text: str, lang: str, forced: Optional[str] = None,
            key_set: Optional[bool] = None, low_conf: bool = False) -> Reply:
    lang = _lang_ok(lang)
    worker = {**worker, "language": lang}     # tools speak in the language the worker is talking in
    key = settings.sarvam_key_set if key_set is None else key_set
    st["low"] = bool(low_conf)                # speech-to-text was unsure about this turn
    rule = {"intent": forced} if forced else rule_intent(text)
    kind = rule["intent"] if rule else None
    pend, task, fix = st.get("pending"), st.get("task"), st.get("fix")

    if kind == "cancel":
        st["pending"] = st["task"] = st["fix"] = None
        return Reply(tx("cancelled", lang), "done")

    if fix and kind in NAV_KINDS:
        st["fix"] = fix = None                # a clear navigation request abandons the correction
    if fix:                                   # "what should I change?" is open
        return _fix_turn(conn, worker, st, fix, text, kind, lang, key)

    if pend:                                  # an open confirmation: only an explicit yes commits
        if kind == "yes":
            kp = pend.get("keypad")
            if kp and not kp.get("ok"):
                return _keypad_yes(conn, worker, st, pend, kp, lang)
            return _commit(conn, worker, st, lang)
        if kind == "no":
            return _start_fix(st, pend, lang)
        if kind in (None, "log") and not forced:
            f = vc.parse_rules(text)          # "nahi, 500 the" straight away, without the extra question
            if vc.has_change(f):
                return _do_correction(conn, worker, st, pend, f, text, lang, "rules")
    elif kind in ("yes", "no") and not task:
        return Reply(tx("nothing_pending", lang), "done")

    if task and kind in NAV_KINDS:
        st["task"] = task = None              # a clear navigation request abandons the question
    if task:
        redo = task.get("redo")
        if redo:
            st["task"] = None
            if task.get("tool") == LOG_TOOL and kind in (None, "log"):
                return _log_start(conn, worker, st, text, lang)
        elif task.get("tool") == LOG_TOOL:
            if kind == "log" and _has_digit(text) and task.get("field") in ("contractor", "amount"):
                return _log_start(conn, worker, st, text, lang)       # a fresh, complete statement
            return _log_continue(conn, worker, st, task, text, kind, lang)
        elif key and task.get("question") is not None:
            try:
                route = llm_route(text, lang, st)
            except (sarvam.SarvamError, ValueError) as exc:
                log.warning("task merge via LLM failed: %s", exc)
                return Reply(tx("error", lang), "error", error="llm_failed")
            if route["tool"] in (None, task["tool"]):
                route["tool"] = task["tool"]
                route["args"] = {**(task.get("args") or {}), **route["args"]}
            st["task"] = None
            return _apply_route(conn, worker, st, route, text, lang)
        st["task"] = None

    if kind == "help":
        return Reply(tx("help_intro", lang), "done", tool="voice_help", ui={"go": "voice_help"})
    if kind == "repeat":
        return Reply(st.get("last_reply") or tx("repeat_none", lang), "done")
    if not pend and not forced and kind in (None, "log"):    # chain: lump sum / hiring terms / bonded signs
        for _fn in EXTRA_RULES:
            _m = _fn(conn, worker, text)
            if _m and _m["tool"] in agent_tools.TOOLS:
                st["pending"] = None
                return _finish_tool(st, _m["tool"], _run(conn, worker, _m["tool"], dict(_m["args"])), lang, "rules", heard=text)
    # fix: with a key, a sentence that merely contains a balance word ("हिसाब") still goes through the specific
    # keyword routes first (e.g. "घर वालों को महीने का हिसाब भेजो"), exactly as the no-key path does
    if (not key or kind == "balance") and not pend and not forced and kind in (None, "log", "balance"):
        r = _rule_tool(conn, worker, st, text, lang)     # polish: injury / benefits / team without an LLM
        if r:
            return r
    if kind == "balance" and "get_balance" in agent_tools.TOOLS:
        st["pending"] = None
        return _finish_tool(st, "get_balance", _run(conn, worker, "get_balance", {"question": text}), lang, "rules")
    if kind == "open" and "open_screen" in agent_tools.TOOLS:
        st["pending"] = None
        return _finish_tool(st, "open_screen", _slip_hint(_run(conn, worker, "open_screen", {"screen": rule["screen"]}),
                                                          text), lang, "rules")
    if kind == "log" and LOG_TOOL in agent_tools.TOOLS:
        return _log_start(conn, worker, st, text, lang)

    if not pend and not st.get("task") and not forced and kind is None and "open_screen" in agent_tools.TOOLS:
        from . import voicenav       # voicenav: the bare name of a screen ("सुरक्षा", "my case") opens it, before any LLM
        _sid = voicenav.match_screen(text, bare=True)
        if _sid:
            return _finish_tool(st, "open_screen", _slip_hint(_run(conn, worker, "open_screen", {"screen": _sid}), text),
                                lang, "rules")
    if key:
        try:
            route = llm_route(text, lang, st)
        except (sarvam.SarvamError, ValueError) as exc:
            log.warning("LLM routing failed: %s", exc)
            if not pend and not forced:                  # polish: the keyword routes still work
                r = _rule_tool(conn, worker, st, text, lang)
                if r:
                    return r
            return _reask(pend, lang) if pend else Reply(tx("error", lang), "error", error="llm_failed")
        if pend and not route["tool"] and not route.get("intent"):
            return _reask(pend, lang)         # neither yes, no nor a new request: ask again
        return _apply_route(conn, worker, st, route, text, lang)
    # no key: rules only
    if _looks_like_log_nokey(text) and LOG_TOOL in agent_tools.TOOLS:
        return _log_start(conn, worker, st, text, lang)
    if pend:
        return _reask(pend, lang)
    return Reply(tx("no_key_unknown", lang), "done")


# ------------------------------------------------------------------ help screen data

GROUPS = ("money", "diary", "navigation", "evidence", "safety", "legal", "other", "fix")
_GROUP_HINTS = (
    ("navigation", ("open", "screen", "help")),
    ("evidence", ("photo", "evidence", "proof", "audio", "capture", "attach")),
    ("safety", ("consent", "share", "sos", "safety", "emergency", "pin", "trust", "identity", "lock")),
    ("legal", ("complaint", "case", "legal", "claim", "lawyer", "ngo", "caseworker")),
    ("money", ("balance", "advance", "pay", "money", "wage", "kharchi", "settle", "deduct", "owed")),
    ("diary", ("work", "entry", "log", "engage", "job", "attend", "diary", "ledger", "contractor")),
)
GROUP_TITLES = {
    "money": {"hi-IN": "पैसा और हिसाब", "bn-IN": "টাকা ও হিসাব", "od-IN": "ଟଙ୍କା ଓ ହିସାବ", "ta-IN": "பணம் மற்றும் கணக்கு", "te-IN": "డబ్బు మరియు లెక్క", "kn-IN": "ಹಣ ಮತ್ತು ಲೆಕ್ಕ", "ml-IN": "പണവും കണക്കും", "en-IN": "Money and balance"},
    "diary": {"hi-IN": "काम की डायरी", "bn-IN": "কাজের ডায়েরি", "od-IN": "କାମର ଡାଏରୀ", "ta-IN": "வேலை நாட்குறிப்பு", "te-IN": "పని డైరీ", "kn-IN": "ಕೆಲಸದ ಡೈರಿ", "ml-IN": "ജോലിയുടെ ഡയറി", "en-IN": "Work diary"},
    "navigation": {"hi-IN": "स्क्रीन खोलना", "bn-IN": "স্ক্রিন খোলা", "od-IN": "ସ୍କ୍ରିନ ଖୋଲିବା", "ta-IN": "திரைகளைத் திறக்க", "te-IN": "స్క్రీన్లు తెరవడం", "kn-IN": "ಪರದೆ ತೆರೆಯಲು", "ml-IN": "സ്ക്രീൻ തുറക്കാൻ", "en-IN": "Open screens"},
    "evidence": {"hi-IN": "सबूत", "bn-IN": "প্রমাণ", "od-IN": "ପ୍ରମାଣ", "ta-IN": "ஆதாரம்", "te-IN": "ఆధారాలు", "kn-IN": "ಸಾಕ್ಷ್ಯ", "ml-IN": "തെളിവ്", "en-IN": "Evidence"},
    "safety": {"hi-IN": "सुरक्षा", "bn-IN": "নিরাপত্তা", "od-IN": "ସୁରକ୍ଷା", "ta-IN": "பாதுகாப்பு", "te-IN": "భద్రత", "kn-IN": "ಸುರಕ್ಷತೆ", "ml-IN": "സുരക്ഷ", "en-IN": "Safety"},
    "legal": {"hi-IN": "शिकायत और कानूनी मदद", "bn-IN": "অভিযোগ ও আইনি সাহায্য", "od-IN": "ଅଭିଯୋଗ ଓ ଆଇନି ସାହାଯ୍ୟ", "ta-IN": "புகார் மற்றும் சட்ட உதவி", "te-IN": "ఫిర్యాదు మరియు న్యాయ సహాయం", "kn-IN": "ದೂರು ಮತ್ತು ಕಾನೂನು ಸಹಾಯ", "ml-IN": "പരാതിയും നിയമസഹായവും", "en-IN": "Complaint and legal help"},
    "fix": FIX_TITLE,
    "other": {"hi-IN": "और भी", "bn-IN": "আরও", "od-IN": "ଅଧିକ", "ta-IN": "மேலும்", "te-IN": "మరిన్ని", "kn-IN": "ಇನ್ನಷ್ಟು", "ml-IN": "കൂടുതൽ", "en-IN": "More"},
}

_SCRIPT = dict(languages.SCRIPT)   # lang: from the registry


def _in_script(s: str, lang: str) -> bool:
    rng = _SCRIPT.get(lang)
    if rng is None:
        return all(ord(c) < 0x250 for c in s)
    return any(rng[0] <= ord(c) <= rng[1] for c in s)


def group_of(tool) -> str:
    if tool.group in GROUPS:
        return tool.group
    low = tool.name.lower()
    for g, hints in _GROUP_HINTS:
        if any(h in low for h in hints):
            return g
    return "other"


def help_examples(lang: str) -> list:
    """Tools grouped by feature with example phrases in the worker's language (script match)."""
    lang = _lang_ok(lang)
    groups = {}
    for t in agent_tools.TOOLS.values():
        if t.name == "voice_help":
            continue
        ex = [e for e in t.examples if _in_script(e, lang)]
        if not ex:
            ex = [e for e in t.examples if _in_script(e, "en-IN")]
        if not ex:
            ex = list(t.examples)
        if not ex:
            continue
        groups.setdefault(group_of(t), []).append({"tool": t.name, "confirm": t.confirm,
                                                   "examples": ex[:3]})
    groups["fix"] = [{"tool": "correction", "confirm": False, "examples": list(languages.pick(FIX_EXAMPLES, lang, FIX_EXAMPLES["hi-IN"]))}]   # voice-accuracy
    return [{"group": g, "title": languages.pick(GROUP_TITLES[g], lang, GROUP_TITLES[g]["en-IN"]), "tools": groups[g]}
            for g in GROUPS if g in groups]


def _voice_help_tool(conn, worker, args):
    return {"ok": True, "speak": dict(TEXT["help_intro"]), "ui": {"go": "voice_help"}, "data": {}}


agent_tools.register(agent_tools.Tool(
    name="voice_help",
    description="Show the 'What can I say?' help screen with example phrases. Use when the worker "
                "asks for help, what they can say or do.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=_voice_help_tool,
    examples=["Help", "Main kya bol sakta hoon?", "मदद", "What can I say?"],
    group="navigation",
))
