"""Caseworker case packet: a one-page summary (who is who, days, earned / paid / pending, overdue
under s.17, shortfall, evidence and witness counts) plus annexures (ledger table, timeline).
Printable HTML in the caseworker's language (English by default); the worker's statement is shown
in the worker's own language and in English."""
from datetime import date
from html import escape
from typing import Optional

from . import casework, casework_text, complaint, i18n, wages, welfare  # welfare:


def render(worker: dict, case: Optional[dict], entries: list, summary: dict, verify: dict, ctx: dict,
           notes: list, events: list, lang: str = "en-IN", org_name: str = "",
           today: Optional[date] = None, team_html: str = "") -> str:  # gang: team_html
    today = today or date.today()
    L = lambda key: escape(i18n.label(key, lang))
    emp = ctx["employer"]
    od = ctx["overdue"]
    rate = ctx.get("rate")
    counts = ctx["counts"]
    dates = [e["work_date"] for e in entries]
    start, end = (dates[0], dates[-1]) if dates else ("-", "-")
    info = wages.city_info(worker["city"])
    verify_tag = f" <span class='verify'>({L('verify_flag')})</span>"

    def kv(key, value):
        return f"<tr><td>{L(key)}</td><td>{value}</td></tr>"

    money = i18n.num
    earned = (summary["total_paid"] or 0) + (summary["total_pending"] or 0)
    rate_html = "-"
    if rate:
        rate_html = (f"<b>{money(rate['total'])}</b>{verify_tag if rate.get('verify') else ''}<br><small>"
                     f"{escape(rate['state'])}, {escape(rate['zone'])}, {escape(rate['skill'])} - "
                     f"{escape(rate.get('source') or '-')} - {escape(rate['effective_from'])}"
                     f"{' - ' + escape(rate['notes']) if rate.get('notes') else ''}</small>")
    case_rows = ""
    if case:
        case_rows = (kv('case_label', f"#{case['id']} - {escape(case['title'] or '')}")
                     + kv('status_label', escape(casework_text.status_text(case['status'], lang)))
                     + kv('claimed_label', money(case['claimed_amount']))
                     + (f"<tr><td>Next action</td><td>{escape(case['next_action'])}"
                        f"{' (' + escape(case['next_action_date']) + ')' if case.get('next_action_date') else ''}"
                        f"</td></tr>" if case.get("next_action") else ""))
    who = "".join([
        kv('name', f"{escape(worker['name'])} ({escape(worker['language'])})"),
        kv('city', f"{escape(worker['city'])}, {escape(info['state'])}"),
        kv('phone', escape(casework.mask_phone(worker.get('phone')))),
        kv('contractor', escape(emp.get('contractor') or '-')),
        kv('contractor_phone', escape(str(emp.get('contractor_phone') or '-'))),
        kv('contractor_chain', escape(str(emp.get('chain') or '-'))),
        kv('principal_employer', escape(emp.get('principal_employer') or '-')),
        kv('sites', escape(emp.get('site') or '-')),
        kv('period', f"{start} &rarr; {end}"),
    ])
    nums = "".join([
        kv('days_worked', money(summary['days_worked'])),
        kv('earned', money(earned)),
        kv('total_paid', money(summary['total_paid'])),
        kv('total_pending', money(summary['total_pending'])),
        kv('total_advance', money(summary['total_advance'])),
        kv('overdue_s17', f"<span class='warn'>{money(od['amount'])}</span>"
                          f"{' (' + escape(od['oldest_due']) + ')' if od['oldest_due'] else ''}"),
        kv('limit_until', escape(od['limitation_until'] or '-')),
        kv('shortfall', f"<span class='warn'>{money(summary['total_shortfall'])}</span>"),
        kv('notified_rate', rate_html),
        kv('shortfall_notified', money(ctx['shortfall_notified']) if ctx.get('shortfall_notified') is not None else '-'),
        kv('evidence_count', str(counts['evidence'])),
        kv('witness_count', str(counts['witnesses'])),
        kv('chain_valid', ("<span class='ok'>" + L('chain_valid') + "</span>") if verify['valid']
           else ("<span class='warn'>" + L('chain_broken') + "</span>")),
    ])

    stmts = complaint.build_statements(worker, summary, start, end, worker["language"], emp)
    stmt_html = ""
    if i18n.short(worker["language"]) != "en":
        stmt_html += f"<div class='statement' lang='{worker['language']}'>{escape(stmts['worker'])}</div>"
    stmt_html += f"<div class='statement' lang='en'>{escape(stmts['english'])}</div>"

    flagged = [e for e in entries if casework.flag_reasons(e)]
    flagged_html = ""
    if flagged:
        flagged_html = (f"<h2>{L('flagged_title')}</h2><table><thead><tr><th>{L('date')}</th><th>{L('site')}</th>"
                        f"<th class='n'>{L('paid')}</th><th></th></tr></thead><tbody>"
                        + "".join(f"<tr><td>{escape(e['work_date'])}</td><td>{escape(e['site'] or '-')}</td>"
                                  f"<td class='n'>{money(e['amount_paid'])}</td>"
                                  f"<td>{escape(', '.join(casework.flag_reasons(e)))}</td></tr>" for e in flagged)
                        + "</tbody></table>")
    bonded_html = ""
    if ctx.get("bonded"):
        fl = ctx["flags"]
        bonded_html = (f"<div class='pathway'><b>{L('bonded_title')}</b><ul class='law'>"
                       + "".join(f"<li>{L(k)}</li>" for k, f in (("ind_confinement", "confinement"),
                                                                   ("ind_documents", "documents_withheld"),
                                                                   ("ind_debt", "debt_bondage")) if fl.get(f))
                       + f"</ul>{L('bonded_route')}</div>")

    refs = "".join(
        f"<li><b>{escape(r['name'])}</b>{' - ' + escape(r['phone']) if r.get('phone') else ''}"
        f"{' - ' + escape(r['url']) if r.get('url') else ''} <span class='verify'>({L('verify_flag')})</span><br>"
        f"<small>{escape(r['note'])}</small></li>" for r in ctx.get("referrals", []))

    ledger_rows = "".join(
        f"<tr><td>{escape(e['work_date'])}</td><td>{escape(e['site'] or '-')}</td>"
        f"<td class='n'>{'-' if e['hours'] is None else money(e['hours'])}</td>"
        f"<td class='n'>{money(e['amount_paid'])}</td><td class='n'>{money(e['amount_pending'])}</td>"
        f"<td class='n'>{money(e['advance'])}</td><td class='n'>{money(e['shortfall'])}</td>"
        f"<td class='hash'>{escape(e['hash'][:10])}</td></tr>" for e in entries) or '<tr><td colspan="8">-</td></tr>'

    timeline = "".join(f"<tr><td>{escape(ev['at'][:16].replace('T', ' '))}</td><td>{escape(ev.get('status') or ev['kind'])}</td>"
                       f"<td>{escape(ev.get('by_name') or '')}</td><td>{escape(ev.get('note') or '')}</td></tr>"
                       for ev in events)
    notes_html = "".join(f"<tr><td>{escape(n['at'][:16].replace('T', ' '))}</td><td>{escape(n['author'])}</td>"
                         f"<td>{escape(n['text'])}</td></tr>" for n in notes)

    return f"""<!DOCTYPE html>
<html lang="{lang[:2]}" translate="no"><head><meta charset="utf-8"><meta name="google" content="notranslate">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hisaab - {L('packet_title')} - {escape(worker['name'])}</title>{complaint.FONTS}<style>{complaint.CSS}
h2{{margin-top:14px}} .two{{display:grid;grid-template-columns:1fr 1fr;gap:14px}} @media(max-width:700px){{.two{{display:block}}}}
@media print{{.annex{{page-break-before:always}}}}</style></head><body><div class="page">
<button class="btn noprint" onclick="window.print()">{escape(i18n.label('print_btn', lang))}</button>
<h1>{L('packet_title')}{' - ' + escape(org_name) if org_name else ''}</h1>
<table class="kv">{case_rows}{kv('date_of_application', today.isoformat())}</table>
{bonded_html}
<div class="two"><div><h2>{L('whos_who')}</h2><table class="kv">{who}</table></div>
<div><h2>{L('dues_title')}</h2><table class="kv">{nums}</table></div></div>
<h2>{L('statement')}</h2>{stmt_html}{team_html}{flagged_html}
{welfare.packet_html(ctx.get("injuries") or [])}
<h2>{L('help_options')}</h2><ul class="law">{refs}</ul>
<p class="note">{L('packet_prepared')}</p>
<div class="annex"><h2>{L('annex_title')}: {L('ledger')}</h2>
<table><thead><tr><th>{L('date')}</th><th>{L('site')}</th><th class="n">{L('hours')}</th><th class="n">{L('paid')}</th>
<th class="n">{L('pending')}</th><th class="n">{L('advance')}</th><th class="n">{L('short')}</th><th>{L('hash')}</th></tr></thead>
<tbody>{ledger_rows}</tbody></table>
<p class="note">{L('head_hash')}: <span class="hash">{escape(verify['head_hash'])}</span></p>
{('<h2>Timeline</h2><table><tbody>' + timeline + '</tbody></table>') if timeline else ''}
{('<h2>Notes</h2><table><tbody>' + notes_html + '</tbody></table>') if notes_html else ''}</div>
</div></body></html>"""
