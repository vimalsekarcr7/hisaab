"""The worker's first-person APPLICATION under Section 45 of the Code on Wages, 2019, as a
printable page in three languages (office language / worker language / English).

The old complaint to "the Labour Officer / India Labourline" is gone: Section 45(4) lists only the
employee, a registered trade union or the Inspector-cum-Facilitator as people who may file, so the
page is written as the worker's own application to "the Authority appointed under Section 45 /
the Inspector-cum-Facilitator" (the notified authority differs by state: verify before filing).
Facts only: no adjectives about the contractor. If the worker reported confinement, withheld
documents or a debt that keeps them working, the page switches to the bonded-labour pathway
(District Magistrate / police) instead of a wage claim.

All labels are static (i18n.py + casework_text.py) so the page works offline. When a Sarvam key is
set the worker's statement is also translated into the office language.
"""
from datetime import date
from html import escape
from typing import Optional

from . import casework, casework_text, i18n, sarvam, wages
from . import languages  # lang: registry
from .config import settings

HELPLINE = "1800-833-9020"   # India Labourline: operational status in 2026 not confirmed (shown with "verify")

CSS = """
@page { size: A4; margin: 14mm; }
* { box-sizing: border-box; }
body { font-family: 'Noto Sans','Noto Sans Devanagari','Noto Sans Bengali','Noto Sans Oriya','Noto Sans Kannada','Noto Sans Telugu','Noto Sans Tamil','Noto Sans Malayalam',system-ui,sans-serif; color:#1c1917; margin:0; background:#f5f5f4; font-size:13px; line-height:1.45; }
.page { max-width: 820px; margin: 0 auto; padding: 22px 26px; background:#fff; }
h1 { font-size: 21px; margin: 0 0 4px; color:#9a3412; }
h2 { font-size: 15px; margin: 18px 0 6px; padding-bottom: 3px; border-bottom: 2px solid #c2410c; color:#9a3412; }
.l-off { font-weight:700; display:block; }
.l-wk { display:block; color:#44403c; }
.l-en { display:block; color:#78716c; font-size: 0.9em; }
table { border-collapse: collapse; width:100%; margin-top:6px; }
th, td { border:1px solid #d6d3d1; padding:4px 6px; text-align:left; vertical-align: top; }
th { background:#fef3c7; font-size:11px; }
td.n, th.n { text-align:right; white-space:nowrap; }
.kv td:first-child { width: 42%; background:#fafaf9; }
.warn { color:#b91c1c; font-weight:700; }
.ok { color:#166534; font-weight:700; }
.verify { color:#b45309; font-weight:700; font-size: 11px; }
.hash { font-family: monospace; font-size: 11px; word-break: break-all; }
.statement { border-left: 4px solid #c2410c; padding: 4px 10px; margin: 6px 0; background:#fffbeb; }
.pathway { border: 2px solid #b91c1c; background:#fef2f2; padding: 8px 12px; margin: 8px 0; }
ol.law, ul.law { margin: 6px 0 0; padding-left: 22px; }
ol.law li, ul.law li { margin-bottom: 6px; }
.sign { height: 90px; border: 1px dashed #78716c; margin-top: 8px; display:flex; align-items:flex-end; padding:6px; }
.note { font-size: 10.5px; color:#78716c; margin-top: 14px; }
.btn { background:#166534; color:#fff; border:0; padding:12px 18px; font-size:16px; border-radius:8px; cursor:pointer; margin-bottom:12px; }
tr { page-break-inside: avoid; }
@media print { body { background:#fff; } .page { padding:0; max-width:none; } .noprint { display:none !important; } }
"""

FONTS = ('<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;700'
         '&family=Noto+Sans+Devanagari&family=Noto+Sans+Bengali&family=Noto+Sans+Oriya&family=Noto+Sans+Kannada'
         '&family=Noto+Sans+Telugu&family=Noto+Sans+Tamil&family=Noto+Sans+Malayalam&display=swap">')


def _money(v) -> str:
    return i18n.num(v)


def _employer_for_statement(ctx: Optional[dict]) -> dict:
    return (ctx or {}).get("employer") or {}


def build_statements(worker: dict, summary: dict, start: str, end: str, official: str,
                     employer: Optional[dict] = None) -> dict:
    """Worker-language statement, English statement, optional official-language translation."""
    employer = employer or {}
    english = casework_text.s45_statement("en-IN", worker, summary, start, end, employer)
    source = casework_text.worker_statement_source(worker["language"])   # lang: static | translate | none
    out = {"worker": None, "english": english, "official": None, "note": None}
    if source == "static":
        out["worker"] = casework_text.s45_statement(worker["language"], worker, summary, start, end, employer)
    elif source == "translate" and settings.sarvam_key_set:
        try:
            out["worker"] = sarvam.translate(english, "en-IN", worker["language"])
        except (sarvam.SarvamError, sarvam.KeyNotSet):
            pass
    if source != "none" and not out["worker"] and i18n.short(worker["language"]) != "en":
        out["note"] = casework_text.STATEMENT_NOTE
    elif source == "none" and i18n.short(worker["language"]) != "en":
        out["note"] = casework_text.STATEMENT_NOTE
    # a Tamil worker in Chennai already writes in the office language: no translation
    if (settings.sarvam_key_set and summary["days_worked"]
            and i18n.short(worker["language"]) != i18n.short(official)):
        try:
            # lang: translate from the worker-language text when Sarvam Translate knows that language, else from English
            if out["worker"] and worker["language"] in languages.TRANSLATE_CODES:
                out["official"] = sarvam.translate(out["worker"], worker["language"], official)
            else:
                out["official"] = sarvam.translate(english, "en-IN", official)
        except (sarvam.SarvamError, sarvam.KeyNotSet):
            out["official"] = None
    return out


def whatsapp_text(worker: dict, s: dict, start: str, end: str, lang: str,
                  employer: Optional[dict] = None) -> str:
    """Compact share text: the Section 45 statement in the worker language + English + helpline."""
    employer = employer or {}
    local = (casework_text.s45_statement(lang, worker, s, start, end, employer)
             if i18n.short(lang) != "en" else "")
    en = casework_text.s45_statement("en-IN", worker, s, start, end, employer)
    tail = f"India Labourline {HELPLINE} (verify)"
    return "\n\n".join(x for x in (local, en, tail) if x)


def _default_ctx(rows: list, summary: dict) -> dict:
    """Context when the caller has no DB access (e.g. unit tests of render)."""
    contractors = sorted({e["contractor"] for e in rows if e.get("contractor")})
    sites = sorted({e["site"] for e in rows if e.get("site")})
    return {"employer": {"contractor": ", ".join(contractors) or None, "site": ", ".join(sites) or None,
                         "contractor_phone": None, "principal_employer": None, "chain": None, "rate": None},
            "overdue": casework.overdue_info(rows), "rate": None, "shortfall_notified": None,
            "ledger_min_wage": None, "flags": {"bonded": False}, "bonded": False,
            "counts": {"evidence": 0, "witnesses": 0}, "claimed": casework.claim_amount(summary)}


def render(worker: dict, entries_old_first: list, summary: dict, verify: dict,
           official_lang: str, statements: dict, today: Optional[date] = None,
           extra_html: str = "", ctx: Optional[dict] = None) -> str:
    today = today or date.today()
    ctx = ctx or _default_ctx(entries_old_first, summary)
    wl = worker["language"]
    langs = []  # official, worker, english - without duplicates
    for code in (official_lang, wl, "en-IN"):
        if i18n.short(code) not in [i18n.short(c) for c in langs]:
            langs.append(code)
    klass = ["l-off", "l-wk", "l-en"]

    def tri(key: str) -> str:
        spans = []
        for i, code in enumerate(langs):
            cls = "l-en" if i18n.short(code) == "en" else klass[min(i, 1)]
            spans.append(f'<span class="{cls}" lang="{code}">{escape(i18n.label(key, code))}</span>')
        return "".join(spans)

    def slash(key: str) -> str:
        return " / ".join(escape(i18n.label(key, c)) for c in langs)

    info = wages.city_info(worker["city"])
    emp = ctx["employer"]
    dates = [e["work_date"] for e in entries_old_first]
    start, end = (dates[0], dates[-1]) if dates else ("-", "-")

    def kv(key, value):
        return f"<tr><td>{tri(key)}</td><td>{value}</td></tr>"

    def li(key):
        return f"<li>{tri(key)}</li>"

    rows = []
    for e in entries_old_first:
        short = (e["shortfall"] or 0) > 0
        rows.append(
            f"<tr><td>{escape(e['work_date'])}</td><td>{escape(e['site'] or '-')}</td>"
            f"<td class='n'>{'-' if e['hours'] is None else _money(e['hours'])}</td>"
            f"<td class='n'>{_money(e['amount_paid'])}</td><td class='n'>{_money(e['amount_pending'])}</td>"
            f"<td class='n'>{_money(e['advance'])}</td>"
            f"<td class='n {'warn' if short else ''}'>{_money(e['shortfall'])}</td>"
            f"<td class='hash'>{escape(e['hash'][:10])}</td></tr>")

    valid = verify["valid"]
    integrity = (f"<span class='ok'>{escape(i18n.label('chain_valid', wl))} / "
                 f"{escape(i18n.label('chain_valid', 'en-IN'))}</span>" if valid else
                 f"<span class='warn'>{escape(i18n.label('chain_broken', wl))} / "
                 f"{escape(i18n.label('chain_broken', 'en-IN'))}</span>")

    stmt_html = ""
    if statements.get("official"):
        stmt_html += f"<div class='statement' lang='{official_lang}'>{escape(statements['official'])}</div>"
    if i18n.short(wl) != "en" and statements.get("worker"):   # lang: may be missing for a language without a template
        stmt_html += f"<div class='statement' lang='{wl}'>{escape(statements['worker'])}</div>"
    if statements.get("note"):
        stmt_html += f"<div class='statement note'><small>{escape(statements['note'])}</small></div>"
    stmt_html += f"<div class='statement' lang='en'>{escape(statements['english'])}</div>"

    th = lambda key, cls="": f"<th class='{cls}'>{tri(key)}</th>"
    empty_row = '<tr><td colspan="8">-</td></tr>'
    city_val = f"{escape(worker['city'])}, {escape(info['state'])}"
    head_hash_html = f'<span class="hash">{escape(verify["head_hash"])}</span>'
    decl = "".join(f'<p lang="{c}">{escape(i18n.label("declaration_text", c))}</p>' for c in langs)
    to_claim = tri('claim_to_value') + '<small class="verify">' + slash('claim_verify_authority') + '</small>'
    ledger_table = (
        f"<table><thead><tr>{th('date')}{th('site')}{th('hours','n')}{th('paid','n')}{th('pending','n')}"
        f"{th('advance','n')}{th('short','n')}{th('hash')}</tr></thead>"
        f"<tbody>{''.join(rows) or empty_row}</tbody></table>")
    helpline_row = (f"<b>{HELPLINE}</b> <span class='verify'>({slash('verify_flag')})</span>")
    head = (f"<!DOCTYPE html>\n<html lang=\"{official_lang[:2]}\" translate=\"no\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"google\" content=\"notranslate\">"
            f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            f"<title>Hisaab - {escape(worker['name'])} - {escape(i18n.label('claim_title', 'en-IN'))}</title>"
            f"{FONTS}<style>{CSS}</style></head><body><div class=\"page\">"
            f"<button class=\"btn noprint\" onclick=\"window.print()\">"
            f"{escape(' / '.join(dict.fromkeys([i18n.label('print_btn', wl), i18n.label('print_btn', 'en-IN')])))}</button>")
    worker_block = (f"<h2>{tri('worker_details')}</h2><table class=\"kv\">"
                    f"{kv('name', escape(worker['name']))}"
                    f"{kv('city', city_val)}"
                    f"{kv('phone', escape(worker['phone'] or '-'))}</table>")
    tail = (f"<h2>{tri('declaration')}</h2>"
            f"{decl}"
            f"<h2>{tri('signature')}</h2>"
            f"<div class=\"sign\">{escape(worker['name'])} &nbsp; ({today.isoformat()})</div>"
            f"<p class=\"note\">{slash('claim_note')}</p>"
            f"<p class=\"note\">Generated by Hisaab. Each ledger row is chained with SHA-256 so later edits are "
            f"detectable. Minimum wage values marked VERIFY come from secondary sources.</p>"
            f"</div></body></html>")

    # ---------------------------------------------------------- bonded-labour pathway
    if ctx.get("bonded"):
        flags = ctx["flags"]
        reported = "".join(li(k) for k, f in (("ind_confinement", "confinement"), ("ind_documents", "documents_withheld"),
                                              ("ind_debt", "debt_bondage")) if flags.get(f))
        return (head + f"<h1>{tri('bonded_title')}</h1><table class=\"kv\">"
                f"{kv('to', tri('bonded_to'))}{kv('helpline', helpline_row)}"
                f"{kv('date_of_application', today.isoformat())}</table>"
                f"{worker_block}<h2>{tri('bonded_reported')}</h2><ul class=\"law\">{reported}</ul>"
                f"<div class=\"pathway\">{tri('bonded_route')}</div>"
                f"<h2>{tri('annex_title')}</h2><ul class=\"law\">{li('annex_ledger')}{li('annex_evidence')}</ul>"
                f"<h2>{tri('ledger')}</h2>{ledger_table}"
                f"<h2>{tri('integrity')}</h2><table class=\"kv\">{kv('chain_valid', integrity)}"
                f"{kv('head_hash', head_hash_html)}</table>"
                f"{extra_html}{tail}")

    # ---------------------------------------------------------- s.45 application
    od = ctx["overdue"]
    rate = ctx.get("rate")
    rate_html = "-"
    if rate:
        flag = f" <span class='verify'>({slash('verify_flag')})</span>" if rate.get("verify") else ""
        rate_html = (f"<b>{_money(rate['total'])}</b>{flag}<br><small>{escape(rate['state'])}, {escape(rate['zone'])}, "
                     f"{escape(rate['skill'])} - {escape(rate.get('source') or '-')} - {escape(rate['effective_from'])}"
                     f"{' - ' + escape(rate['notes']) if rate.get('notes') else ''}</small>")
    ledger_rate = ctx.get("ledger_min_wage") or info["min_daily_wage"]
    dues = "".join([
        kv('days_worked', _money(summary['days_worked'])),
        kv('total_hours', _money(summary['total_hours'])),
        kv('total_paid', _money(summary['total_paid'])),
        kv('total_pending', _money(summary['total_pending'])),
        kv('total_advance', _money(summary['total_advance'])),
        kv('net_owed', f"<b>{_money(summary['net_owed'])}</b>"),
        kv('overdue_s17', f"<span class='warn'>{_money(od['amount'])}</span>"),
        kv('oldest_due', escape(od['oldest_due'] or '-')),
        kv('limit_until', escape(od['limitation_until'] or '-')),
        kv('ledger_min_wage', f"{_money(ledger_rate)} <span class='verify'>({slash('verify_flag')})</span>"),
        kv('notified_rate', rate_html),
        kv('underpaid_days', _money(summary['underpaid_days'])),
        kv('shortfall', f"<span class='warn'>{_money(summary['total_shortfall'])}</span>"),
    ])
    if ctx.get("shortfall_notified") is not None:
        dues += kv('shortfall_notified', f"{_money(ctx['shortfall_notified'])}"
                   + (f" <span class='verify'>({slash('verify_flag')})</span>" if (rate or {}).get("verify") else ""))
    employer_rows = "".join([
        kv('contractor', escape(emp.get('contractor') or '-')),
        kv('contractor_phone', escape(str(emp.get('contractor_phone') or '-'))),
        kv('contractor_chain', escape(str(emp.get('chain') or '-'))),
        kv('principal_employer', escape(emp.get('principal_employer') or '-')),
        kv('sites', escape(emp.get('site') or '-')),
        kv('period', f'{start} &rarr; {end}'),
        kv('daily_rate', escape(str(emp.get('rate') or '-'))),
    ])
    counts = ctx.get("counts") or {"evidence": 0, "witnesses": 0}
    return (head + f"<h1>{tri('claim_title')}</h1><table class=\"kv\">"
            f"{kv('to', to_claim)}"
            f"{kv('helpline', helpline_row)}{kv('date_of_application', today.isoformat())}</table>"
            f"<h2>{tri('claim_subject')}</h2>"
            f"{worker_block}"
            f"<h2>{tri('employer_details')}</h2><table class=\"kv\">{employer_rows}</table>"
            f"<h2>{tri('dues_title')}</h2><table class=\"kv\">{dues}</table>"
            f"<h2>{tri('statement')}</h2>{stmt_html}"
            f"<h2>{tri('relief_title')}</h2><ol class=\"law\">{li('relief_1')}{li('relief_2')}{li('relief_3')}{li('relief_4')}</ol>"
            f"<h2>{tri('legal_title')}</h2><ul class=\"law\">{li('legal_17')}{li('legal_43')}{li('legal_45')}{li('legal_59')}{li('legal_osh')}</ul>"
            f"<h2>{tri('annex_title')}</h2><ul class=\"law\">{li('annex_ledger')}"
            f"<li>{tri('annex_evidence')}<small> ({counts['evidence']})</small></li>{li('annex_documents')}</ul>"
            f"<h2>{tri('ledger')}</h2>{ledger_table}"
            f"<h2>{tri('integrity')}</h2><table class=\"kv\">{kv('chain_valid', integrity)}"
            f"{kv('head_hash', head_hash_html)}</table>"
            f"{extra_html}{tail}")
