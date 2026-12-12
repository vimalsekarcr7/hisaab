"""slip: the worker's weekly / monthly wage slip ("हिसाब पर्ची").

One page a worker can read at a glance, download (print / save as PDF) and share:
    three big boxes   work money (earned) | money received | balance (still to get)
    one row per day   date | what happened | work money | received | balance after that day
    a total row, the balance carried in from before the period, days worked, any minimum-wage shortfall,
    the record check (hash chain) and a line for the contractor's signature or thumb (optional).

The numbers use the same money model as the ledger (balance.py): earned = work + piece work + withheld,
received = paid + advance + kharchi, cuts = deductions, balance = earned - received - cuts. The closing
balance of the current period therefore equals the Home "you are owed" figure.

It is the worker's own record, not a receipt from the employer: the page says so.
Routes: routes/slip.py. Texts: slip_text.py (12 languages). Screen: frontend/js/features/slip.js.
"""
import hashlib
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from html import escape
from typing import Optional

from . import balance, engagements, i18n, languages, ledger
from . import slip_text as st

PERIODS = ("week", "month")


# ------------------------------------------------------------------ periods

def ist_today() -> date:
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).date()


def period_range(kind: str, ref: Optional[date] = None) -> tuple:
    """(start, end) of the Mon-Sun week or the calendar month that contains ref."""
    ref = ref or ist_today()
    if kind == "month":
        return date(ref.year, ref.month, 1), date(ref.year, ref.month, monthrange(ref.year, ref.month)[1])
    start = ref - timedelta(days=ref.weekday())
    return start, start + timedelta(days=6)


def shift(kind: str, ref: date, n: int) -> date:
    """The reference date n periods before (-) or after (+)."""
    if kind == "month":
        m = ref.year * 12 + (ref.month - 1) + n
        return date(m // 12, m % 12 + 1, 1)
    return ref + timedelta(days=7 * n)


def parse_ref(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        if len(str(s)) == 7:           # "2026-12"
            try:
                return date.fromisoformat(str(s) + "-01")
            except ValueError:
                return None
        return None


# words that pick the period when the slip is opened by voice (prefixes, any of the 12 languages)
_MONTH = ("month", "mahin", "mahee", "महीन", "महिन", "माह", "মাস", "ମାସ", "மாத", "నెల", "ತಿಂಗಳ", "മാസ", "મહિન",
          "ਮਹੀਨ", "মাহ")
_LAST = ("last", "previous", "pichh", "pichl", "पिछल", "गत", "मागील", "गेल्या", "গত", "ଗତ", "கடந்த", "போன",
         "గత", "ಹಿಂದಿನ", "ಕಳೆದ", "കഴിഞ്ഞ", "ગયા", "ગયે", "ਪਿਛਲ", "যোৱা")


def voice_period(text: str) -> Optional[str]:
    """'month' / 'last_month' / 'last_week' from the spoken words, or None for this week."""
    toks = (text or "").lower().replace("़", "").split()
    month = any(t.startswith(_MONTH) for t in toks)
    last = any(t.startswith(_LAST) for t in toks)
    if month:
        return "last_month" if last else "month"
    return "last_week" if last else None


# ------------------------------------------------------------------ maths

def _parts(e: dict, eng: Optional[dict]) -> dict:
    """earned / received / cut for one entry, plus the kinds of thing that happened (for the 'what' column)."""
    f = balance.f
    t = balance.etype(e)
    earned, est = balance.earned_of(e, eng)
    paid, adv = f(e.get("amount_paid")), f(e.get("advance"))
    kharchi = f(e.get("amount")) if t == "kharchi" else 0.0
    cut = f(e.get("amount")) if t == "deduction" else 0.0
    kinds = []
    if t == "work" and (earned > 0 or f(e.get("hours")) > 0):
        kinds.append(("work", f(e.get("hours"))))
    elif t == "piece_work":
        kinds.append(("piece", 0))
    elif t == "withheld":
        kinds.append(("withheld", 0))
    elif t == "no_work":
        kinds.append(("no_work", 0))
    if paid:
        kinds.append(("paid", paid))
    if adv:
        kinds.append(("advance", adv))
    if kharchi:
        kinds.append(("kharchi", kharchi))
    if cut:
        kinds.append(("cut", cut))
    return {"earned": earned, "estimated": est, "received": paid + adv + kharchi, "paid": paid, "advance": adv,
            "kharchi": kharchi, "cut": cut, "kinds": kinds, "shortfall": f(e.get("shortfall"))}


def build(conn, worker: dict, kind: str = "week", ref: Optional[date] = None, today: Optional[date] = None) -> dict:
    kind = kind if kind in PERIODS else "week"
    today = today or ist_today()
    start, end = period_range(kind, ref or today)
    entries = ledger.list_entries(conn, worker["id"], newest_first=False)
    engs = {e["id"]: e for e in engagements.list_for(conn, worker["id"])}

    opening = 0.0
    days: dict = {}
    contractors, sites = [], []
    for e in sorted(entries, key=lambda x: (x.get("work_date") or "", x.get("id") or 0)):
        d = balance.parse_date(e.get("work_date"))
        if not d or d > end:
            continue
        p = _parts(e, engs.get(e.get("engagement_id")))
        net = p["earned"] - p["received"] - p["cut"]
        if d < start:
            opening += net
            continue
        day = days.setdefault(d, {"date": d.isoformat(), "earned": 0.0, "received": 0.0, "paid": 0.0, "advance": 0.0,
                                  "kharchi": 0.0, "cut": 0.0, "kinds": [], "estimated": False, "worked": False,
                                  "shortfall": 0.0})
        for k in ("earned", "received", "paid", "advance", "kharchi", "cut", "shortfall"):
            day[k] += p[k]
        day["kinds"] += p["kinds"]
        day["estimated"] = day["estimated"] or p["estimated"]
        day["worked"] = day["worked"] or balance.is_work_day(e) or (balance.etype(e) == "work" and p["earned"] > 0)
        eng = engs.get(e.get("engagement_id")) or {}
        c = eng.get("contractor_name") or e.get("contractor")
        s = eng.get("site_name") or e.get("site")
        if c:
            same = next((i for i, x in enumerate(contractors) if engagements._same(x, c)), None)
            if same is None:
                contractors.append(c)
            elif len(c) > len(contractors[same]):
                contractors[same] = c
        if s and s not in sites:
            sites.append(s)

    r2 = lambda x: round(x + 0.0, 2)  # noqa: E731
    run = opening
    rows = []
    for d in sorted(days):
        day = days[d]
        run += day["earned"] - day["received"] - day["cut"]
        for k in ("earned", "received", "paid", "advance", "kharchi", "cut", "shortfall"):
            day[k] = r2(day[k])
        day["balance"] = r2(run)
        rows.append(day)
    tot = {k: r2(sum(r[k] for r in rows)) for k in ("earned", "received", "paid", "advance", "kharchi", "cut",
                                                     "shortfall")}
    chain = ledger.verify(conn, worker["id"])
    data = {
        "kind": kind, "start": start.isoformat(), "end": end.isoformat(),
        "is_current": start <= today <= end, "has_next": end < today,
        "prev": shift(kind, start, -1).isoformat(), "next": shift(kind, start, 1).isoformat(),
        "opening": r2(opening), "closing": r2(run), "rows": rows, "totals": tot,
        "days_worked": sum(1 for r in rows if r["worked"]),
        "estimated": any(r["estimated"] for r in rows),
        "contractors": contractors, "sites": sites,
        "chain": {"valid": chain["valid"], "entries": chain["entries"], "head": chain["head_hash"]},
        "worker": {"name": worker.get("name"), "language": worker.get("language")},
        "made_on": today.isoformat(),
    }
    lang = worker.get("language") or "hi-IN"
    data["label"] = period_label(lang, data)
    data["label_en"] = period_label("en-IN", data)
    data["spoken"] = spoken(lang, data)
    data["share_text"] = share_text(lang, data)
    return data


# ------------------------------------------------------------------ words

def money(x) -> str:
    """₹ with Indian digit grouping: 4050 -> ₹4,050; 115000 -> ₹1,15,000; negatives keep the sign."""
    v = round(float(x or 0))
    neg, s = v < 0, str(abs(int(v)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts + [tail])
    return ("-" if neg else "") + "₹" + s


def day_name(lang: str, iso: str) -> str:
    """'7 December' in the worker's language (the month names already exist for 12 languages)."""
    return i18n.spoken_date(lang, iso)


def period_label(lang: str, data: dict) -> str:
    s, e = date.fromisoformat(data["start"]), date.fromisoformat(data["end"])
    if data["kind"] == "month":
        months = languages.pick(i18n.MONTHS, lang, i18n.MONTHS["en"])
        return f"{months[s.month - 1]} {s.year}"
    return st.tt(lang, "week_of", a=day_name(lang, s.isoformat()), b=f"{day_name(lang, e.isoformat())} {e.year}")


def said(lang: str, x) -> str:
    """Money for the voice: '7050 रुपये', never '₹7,050' (the TTS reads symbols and commas badly)."""
    return st.tt(lang, "rupees", n=int(round(abs(float(x or 0)))))


def balance_words(lang: str, amount: float, spoken: bool = False) -> str:
    m = (lambda v: said(lang, v)) if spoken else money
    if amount < -0.5:
        s = st.tt(lang, "took_more", amt=m(-amount))
    elif abs(amount) <= 0.5:
        s = st.tt(lang, "all_clear")
    else:
        s = st.tt(lang, "to_get", amt=m(amount))
    return s[:1].upper() + s[1:]          # it starts a sentence ("You took ...", "Nothing left to get")


def spoken(lang: str, data: dict) -> str:
    t = data["totals"]
    if not data["rows"]:
        return st.tt(lang, "spoken_empty", period=data["label"] if "label" in data else period_label(lang, data),
                     bal=balance_words(lang, data["closing"], spoken=True))
    return st.tt(lang, "spoken", period=data.get("label") or period_label(lang, data), days=data["days_worked"],
                 earned=said(lang, t["earned"]), got=said(lang, t["received"]),
                 bal=balance_words(lang, data["closing"], spoken=True))


def share_text(lang: str, data: dict) -> str:
    """A short WhatsApp message: the worker's language, then English (for the contractor or the office)."""
    t = data["totals"]

    def block(lg):
        lines = [f"📄 {st.tt(lg, 'title')}: {data.get('label') if lg == lang else period_label(lg, data)}",
                 f"🧱 {st.tt(lg, 'days_worked')}: {data['days_worked']}",
                 f"💼 {st.tt(lg, 'earned')}: {money(t['earned'])}",
                 f"💵 {st.tt(lg, 'received')}: {money(t['received'])}"]
        if t["cut"]:
            lines.append(f"✂️ {st.tt(lg, 'cut')}: {money(t['cut'])}")
        if abs(data["opening"]) > 0.5:
            lines.append(f"↩️ {st.tt(lg, 'opening')}: {money(data['opening'])}")
        lines.append(f"⏳ {balance_words(lg, data['closing'])}")
        return "\n".join(lines)

    out = block(lang)
    if not lang.startswith("en"):
        out += "\n\n" + block("en-IN")
    return out + "\n\n" + st.tt("en-IN", "own_record") + " (Hisaab)"


# ------------------------------------------------------------------ the printable page

def _both(lang: str, key: str, **kw) -> str:
    """'<worker language><br><small>English</small>' (just English when the worker reads English)."""
    a = escape(st.tt(lang, key, **kw))
    if lang.startswith("en"):
        return a
    return f"{a}<small lang='en'>{escape(st.tt('en-IN', key, **kw))}</small>"


ICON = {"work": "🧱", "piece": "📦", "withheld": "✋", "no_work": "⏸️", "paid": "💵", "advance": "🤝",
        "kharchi": "🍚", "cut": "✂️"}


def _what(lang: str, kinds: list) -> str:
    out = []
    for k, v in kinds:
        if k == "work" and v:
            txt = st.tt(lang, "k_work_h", h=i18n.num(v))
        else:
            txt = st.tt(lang, "k_" + k)
        out.append(f"<span class='k k-{k}'>{ICON.get(k, '')} {escape(txt)}</span>")
    return " ".join(out) or "—"


def _cell(v: float, cls: str = "") -> str:
    return f"<td class='n {cls}'>{escape(money(v)) if v else '—'}</td>"


CSS = """
:root{--tarp:#1F3A93;--mari:#FFB000;--ink:#14213D;--con:#EEF0F2;--ok:#0F7B4B;--warn:#B3261E}
*{box-sizing:border-box}body{margin:0;font:16px/1.45 'Anek Devanagari','Noto Sans',system-ui,sans-serif;color:var(--ink);background:#fff}
.page{max-width:820px;margin:0 auto;padding:20px 16px 40px}
header{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;border-bottom:3px solid var(--tarp);padding-bottom:10px}
h1{margin:0;font-size:26px;color:var(--tarp)}h1 small,th small,.box span small,.lbl small{display:block;font-size:12px;font-weight:500;color:#5b6475}
.who{font-size:14px;text-align:right}.who b{font-size:17px}
.period{margin:12px 0 4px;font-size:20px;font-weight:700}
.boxes{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:14px 0}
.box{border-radius:14px;padding:12px;border:2px solid var(--con);background:#fafbfc}
.box b{display:block;font-size:28px;line-height:1.1;margin-top:4px}.box span{font-size:14px;font-weight:600}
.box .ic{font-size:24px}
.box.earn{border-color:#c9d3f2}.box.got{border-color:#bfe3cf}.box.got b{color:var(--ok)}
.box.bal{background:var(--tarp);border-color:var(--tarp);color:#fff}.box.bal span small{color:#c9d3f2}
.box.bal.neg{background:#7a1c16;border-color:#7a1c16}
.facts{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:14px;margin:4px 0 12px}
small[lang=en]{display:block;font-size:.82em;font-weight:500;color:#5b6475}
.box.bal small[lang=en]{color:#c9d3f2}.warnline small[lang=en]{color:var(--warn)}
.facts .lbl{display:inline}.facts .lbl small[lang=en]{display:inline;margin-left:4px}.facts .lbl small[lang=en]::before{content:"/ "}
td:first-child{white-space:nowrap}
table{width:100%;border-collapse:collapse;font-size:15px}
th{background:var(--con);text-align:left;padding:8px 6px;font-size:14px}th.n{text-align:right}
td{padding:8px 6px;border-bottom:1px solid #e3e6ea;vertical-align:top}td.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.bal{font-weight:700}td.got{color:var(--ok)}td.cutc{color:var(--warn)}
tr.open td{background:#fff8e6;font-style:italic}tr.tot td{border-top:2px solid var(--ink);font-weight:800;background:#f6f7f9}
.k{display:inline-block;white-space:nowrap;margin-right:6px}
.note{font-size:13px;color:#5b6475;margin-top:10px}.warnline{color:var(--warn);font-weight:700;margin:10px 0}
.check{margin-top:14px;padding:10px 12px;border-radius:10px;background:#eef8f2;font-size:13px}.check.bad{background:#fdecea}
.check code{font-size:11px;word-break:break-all}
.sign{display:flex;gap:24px;margin-top:28px}.sign div{flex:1;border-top:1.5px dashed #8a92a3;padding-top:6px;font-size:13px}
.noprint{margin:16px 0;display:flex;gap:10px;flex-wrap:wrap}
.noprint button{font:inherit;font-weight:700;padding:12px 18px;border-radius:12px;border:0;background:var(--mari);color:var(--ink);cursor:pointer;min-height:48px}
.empty{padding:24px;text-align:center;background:var(--con);border-radius:12px}
@media (max-width:560px){.boxes{grid-template-columns:1fr}.box{display:flex;align-items:center;gap:10px}.box b{font-size:24px;margin:0 0 0 auto}
 table{font-size:13px}th,td{padding:6px 4px}.who{text-align:left}header{flex-direction:column}}
@media print{.noprint{display:none}.page{padding:0}body{font-size:13px}.box b{font-size:22px}tr{break-inside:avoid}
 .box.bal{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
"""


def render_html(data: dict, lang: Optional[str] = None) -> str:
    lang = lang or data["worker"]["language"] or "hi-IN"
    t = data["totals"]
    neg = data["closing"] < -0.5
    who = escape(data["worker"]["name"] or "")
    extra = []
    if data["contractors"]:
        extra.append(f"{escape(st.tt(lang, 'contractor'))}: {escape(', '.join(data['contractors']))}")
    if data["sites"]:
        extra.append(f"{escape(st.tt(lang, 'site'))}: {escape(', '.join(data['sites']))}")
    label = period_label(lang, data)
    label_en = period_label("en-IN", data)
    got_key = "received_cut" if t["cut"] else "received"

    boxes = (f"<div class='boxes'>"
             f"<div class='box earn'><span class='ic'>💼</span><span>{_both(lang, 'earned')}</span><b>{money(t['earned'])}</b></div>"
             f"<div class='box got'><span class='ic'>💵</span><span>{_both(lang, got_key)}</span><b>{money(t['received'] + t['cut'])}</b></div>"
             f"<div class='box bal{' neg' if neg else ''}'><span class='ic'>⏳</span><span>{_both(lang, 'took_more_h' if neg else 'balance')}</span>"
             f"<b>{money(abs(data['closing']))}</b></div></div>")
    facts = [f"<span>🧱 <span class='lbl'>{_both(lang, 'days_worked')}</span>: <b>{data['days_worked']}</b></span>"]
    if t["advance"]:
        facts.append(f"<span>🤝 <span class='lbl'>{_both(lang, 'k_advance')}</span>: <b>{money(t['advance'])}</b></span>")
    if t["kharchi"]:
        facts.append(f"<span>🍚 <span class='lbl'>{_both(lang, 'k_kharchi')}</span>: <b>{money(t['kharchi'])}</b></span>")
    if t["cut"]:
        facts.append(f"<span>✂️ <span class='lbl'>{_both(lang, 'cut')}</span>: <b>{money(t['cut'])}</b></span>")

    if data["rows"] or abs(data["opening"]) > 0.5:
        body = ""
        if abs(data["opening"]) > 0.5:
            body += (f"<tr class='open'><td>{escape(day_name(lang, data['start']))}</td><td>↩️ {_both(lang, 'opening')}</td>"
                     f"<td class='n'>—</td><td class='n'>—</td><td class='n bal'>{escape(money(data['opening']))}</td></tr>")
        for r in data["rows"]:
            body += (f"<tr><td>{escape(day_name(lang, r['date']))}</td><td>{_what(lang, r['kinds'])}</td>"
                     f"{_cell(r['earned'])}{_cell(r['received'] + r['cut'], 'got')}"
                     f"<td class='n bal'>{escape(money(r['balance']))}</td></tr>")
        body += (f"<tr class='tot'><td colspan='2'>{_both(lang, 'total')}</td>{_cell(t['earned'])}"
                 f"{_cell(t['received'] + t['cut'], 'got')}<td class='n bal'>{escape(money(data['closing']))}</td></tr>")
        table = (f"<table><thead><tr><th>{_both(lang, 'col_date')}</th><th>{_both(lang, 'col_what')}</th>"
                 f"<th class='n'>💼 {_both(lang, 'col_earned')}</th><th class='n'>💵 {_both(lang, got_key if t['cut'] else 'col_got')}</th>"
                 f"<th class='n'>⏳ {_both(lang, 'col_bal')}</th></tr></thead><tbody>{body}</tbody></table>")
    else:
        table = f"<div class='empty'>{_both(lang, 'none')}</div>"

    warn = ""
    if t["shortfall"] > 0.5:
        warn = f"<p class='warnline'>⚠️ {_both(lang, 'shortfall', amt=money(t['shortfall']))}</p>"
    est = f"<p class='note'>* {_both(lang, 'estimated')}</p>" if data["estimated"] else ""
    ch = data["chain"]
    check = (f"<div class='check{'' if ch['valid'] else ' bad'}'>{'✅' if ch['valid'] else '⚠️'} "
             f"{_both(lang, 'chain_ok' if ch['valid'] else 'chain_bad', n=ch['entries'])}<br>"
             f"<code>{escape(st.tt('en-IN', 'fingerprint'))}: {escape((ch['head'] or '')[:16])}…</code></div>")
    made = escape(st.tt(lang, "made_on", d=f"{day_name(lang, data['made_on'])} {data['made_on'][:4]}"))
    doc = f"{data['worker']['name']}|{data['start']}|{data['end']}|{data['closing']}|{ch['head']}"
    ref = hashlib.sha256(doc.encode()).hexdigest()[:10].upper()

    return f"""<!doctype html><html lang="{escape(lang.split('-')[0])}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{escape(st.tt(lang, 'title'))} · {escape(label)}</title><style>{CSS}</style></head><body><div class="page">
<div class="noprint"><button onclick="window.print()">📥 {escape(st.tt(lang, 'print'))}</button></div>
<header><h1>📄 {escape(st.tt(lang, 'title'))}{'' if lang.startswith('en') else '<small>Wage slip</small>'}</h1>
<div class="who"><b>👷 {who}</b><br>{'<br>'.join(extra)}</div></header>
<div class="period">🗓️ {escape(label)}{'' if lang.startswith('en') else f' <small style="font-weight:500;color:#5b6475">({escape(label_en)})</small>'}</div>
{boxes}<div class="facts">{''.join(facts)}</div>{warn}{table}{est}
<p class="note">ℹ️ {_both(lang, 'own_record')}</p>{check}
<div class="sign"><div>{_both(lang, 'sign_worker')}</div><div>{_both(lang, 'sign_contractor')}</div></div>
<p class="note">{made} · Hisaab · Ref {ref}</p>
</div></body></html>"""
