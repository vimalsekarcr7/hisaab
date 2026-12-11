"""Printable, trilingual complaint page (official language / worker language / English).

All labels come from the static dictionary in i18n.py so the page works offline.
When a Sarvam key is set, the worker's statement is also translated into the
official language; otherwise the statement is shown in worker language + English.
"""
from datetime import date
from html import escape
from typing import Optional

from . import i18n, sarvam, wages
from .config import settings

HELPLINE = "1800-833-9020"

CSS = """
@page { size: A4; margin: 14mm; }
* { box-sizing: border-box; }
body { font-family: 'Noto Sans','Noto Sans Devanagari','Noto Sans Bengali','Noto Sans Oriya','Noto Sans Kannada','Noto Sans Telugu','Noto Sans Tamil','Noto Sans Malayalam',system-ui,sans-serif; color:#1c1917; margin:0; background:#f5f5f4; font-size:13px; line-height:1.45; }
.page { max-width: 820px; margin: 0 auto; padding: 22px 26px; background:#fff; }
h1 { font-size: 22px; margin: 0 0 4px; color:#9a3412; }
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
.hash { font-family: monospace; font-size: 11px; word-break: break-all; }
.statement { border-left: 4px solid #c2410c; padding: 4px 10px; margin: 6px 0; background:#fffbeb; }
.sign { height: 90px; border: 1px dashed #78716c; margin-top: 8px; display:flex; align-items:flex-end; padding:6px; }
.note { font-size: 10.5px; color:#78716c; margin-top: 14px; }
.btn { background:#166534; color:#fff; border:0; padding:12px 18px; font-size:16px; border-radius:8px; cursor:pointer; margin-bottom:12px; }
tr { page-break-inside: avoid; }
@media print { body { background:#fff; } .page { padding:0; max-width:none; } .noprint { display:none !important; } }
"""


def _money(v) -> str:
    return i18n.num(v)


def build_statements(worker: dict, summary: dict, start: str, end: str, official: str) -> dict:
    """Worker-language statement, English statement, optional official-language translation."""
    out = {"worker": i18n.statement(worker["language"], worker, summary, start, end),
           "english": i18n.statement("en-IN", worker, summary, start, end), "official": None}
    # a Tamil worker in Chennai already writes in the office language: no translation
    if (settings.sarvam_key_set and summary["days_worked"]
            and i18n.short(worker["language"]) != i18n.short(official)):
        try:
            src = worker["language"] if worker["language"] != "en-IN" else "en-IN"
            out["official"] = sarvam.translate(out["worker"], src, official)
        except (sarvam.SarvamError, sarvam.KeyNotSet):
            out["official"] = None
    return out


def render(worker: dict, entries_old_first: list, summary: dict, verify: dict,
           official_lang: str, statements: dict, today: Optional[date] = None,
           extra_html: str = "") -> str:
    today = today or date.today()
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

    info = wages.city_info(worker["city"])
    dates = [e["work_date"] for e in entries_old_first]
    start, end = (dates[0], dates[-1]) if dates else ("-", "-")
    contractors = sorted({e["contractor"] for e in entries_old_first if e["contractor"]})
    sites = sorted({e["site"] for e in entries_old_first if e["site"]})

    def kv(key, value):
        return f"<tr><td>{tri(key)}</td><td>{value}</td></tr>"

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
    if i18n.short(wl) != "en":
        stmt_html += f"<div class='statement' lang='{wl}'>{escape(statements['worker'])}</div>"
    stmt_html += f"<div class='statement' lang='en'>{escape(statements['english'])}</div>"

    th = lambda key, cls="": f"<th class='{cls}'>{tri(key)}</th>"
    return f"""<!DOCTYPE html>
<html lang="{official_lang[:2]}" translate="no"><head><meta charset="utf-8"><meta name="google" content="notranslate">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hisaab - {escape(worker['name'])} - {escape(i18n.label('title', 'en-IN'))}</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;700&family=Noto+Sans+Devanagari&family=Noto+Sans+Bengali&family=Noto+Sans+Oriya&family=Noto+Sans+Kannada&family=Noto+Sans+Telugu&family=Noto+Sans+Tamil&family=Noto+Sans+Malayalam&display=swap">
<style>{CSS}</style></head><body><div class="page">
<button class="btn noprint" onclick="window.print()">{escape(i18n.label('print_btn', 'en-IN'))} / {escape(i18n.label('print_btn', wl))}</button>
<h1>{tri('title')}</h1>
<table class="kv">
{kv('to', tri('to_value'))}
{kv('helpline', f'<b>{HELPLINE}</b>')}
{kv('date_of_complaint', today.isoformat())}
</table>
<h2>{tri('subject')}</h2>
<h2>{tri('worker_details')}</h2>
<table class="kv">
{kv('name', escape(worker['name']))}
{kv('city', f"{escape(worker['city'])}, {escape(info['state'])}")}
{kv('phone', escape(worker['phone'] or '-'))}
</table>
<h2>{tri('contractors')}</h2>
<table class="kv">
{kv('contractor', escape(', '.join(contractors) or '-'))}
{kv('sites', escape(', '.join(sites) or '-'))}
{kv('period', f'{start} &rarr; {end}')}
</table>
<h2>{tri('totals')}</h2>
<table class="kv">
{kv('days_worked', _money(summary['days_worked']))}
{kv('total_hours', _money(summary['total_hours']))}
{kv('total_paid', _money(summary['total_paid']))}
{kv('total_pending', _money(summary['total_pending']))}
{kv('total_advance', _money(summary['total_advance']))}
{kv('net_owed', f"<b>{_money(summary['net_owed'])}</b>")}
{kv('min_wage', f"{_money(info['min_daily_wage'])} <small>({wages.MIN_WAGE_NOTE})</small>")}
{kv('underpaid_days', _money(summary['underpaid_days']))}
{kv('shortfall', f"<span class='warn'>{_money(summary['total_shortfall'])}</span>")}
</table>
<h2>{tri('statement')}</h2>
{stmt_html}
<h2>{tri('ledger')}</h2>
<table><thead><tr>{th('date')}{th('site')}{th('hours','n')}{th('paid','n')}{th('pending','n')}{th('advance','n')}{th('short','n')}{th('hash')}</tr></thead>
<tbody>{''.join(rows) or '<tr><td colspan="8">-</td></tr>'}</tbody></table>
<h2>{tri('integrity')}</h2>
<table class="kv">
{kv('chain_valid', integrity)}
{kv('head_hash', f"<span class='hash'>{escape(verify['head_hash'])}</span>")}
</table>
{extra_html}
<h2>{tri('declaration')}</h2>
{''.join(f"<p lang='{c}'>{escape(i18n.label('declaration_text', c))}</p>" for c in langs)}
<h2>{tri('signature')}</h2>
<div class="sign">{escape(worker['name'])} &nbsp; ({today.isoformat()})</div>
<p class="note">Generated by Hisaab. Each ledger row is chained with SHA-256 so later edits are detectable.
Minimum wage values are illustrative placeholders.</p>
</div></body></html>"""
