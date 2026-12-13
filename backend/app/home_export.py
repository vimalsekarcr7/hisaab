"""home: "Download my full record": one printable HTML page (print to PDF from the browser) with the worker's
details, engagements, every ledger entry with its hash and the chain check, evidence with hashes and custody,
witness and contractor confirmations, the BSA s.63 certificate draft, claim history and "who viewed my record".

The page ends with a SHA-256 of the document itself. The hash is computed over the page with the hash value
replaced by the word HASH_PLACEHOLDER, so anyone can verify it (see the "How to verify" box). Tables that do not
exist (yet) are skipped. Auth and audit are in routes/home.py (owner, or a linked caseworker with consent).
"""
import hashlib
import json
import re
from datetime import datetime, timezone
from html import escape
from typing import Optional

from . import casework, claim, engagements, evidence as ev, home_text as ht, identity, ledger
from . import utr as utr_mod  # utr:
from . import docnav as _docnav  # docnav: Back button inside the hashed page

PLACEHOLDER = "HASH_PLACEHOLDER"
_HASH_RE = re.compile(r'(<code id="doc-hash">)([0-9a-f]{64})(</code>)')


def table_exists(conn, name: str) -> bool:
    if conn.dialect == "sqlite":
        q, p = "SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name=?", (name,)
    else:
        q, p = "SELECT 1 AS x FROM information_schema.tables WHERE table_schema='public' AND table_name=?", (name,)
    return bool(conn.execute(q, p).fetchone())


def _e(v) -> str:
    return escape("" if v is None else str(v))


def _money(v) -> str:
    try:
        f = float(v or 0)
    except (TypeError, ValueError):
        return "-"
    return "" if not f else (str(int(f)) if f == int(f) else f"{f:.2f}")


def _tbl(headers: list, rows: list, cls: str = "") -> str:
    if not rows:
        return "<p class='none'>None.</p>"
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table class='{cls}'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _hash_cell(h: Optional[str]) -> str:
    return f"<span class=\"h\">{_e(h)}</span>" if h else "-"


def _section_certificate(conn, worker: dict) -> str:
    """The BSA s.63 draft from the evidence module, embedded (its Part A / Part B text is not changed)."""
    full = ev.certificate_html(conn, worker, mark_exported=False)
    m = re.search(r"<body[^>]*>(.*)</body>", full, re.S)
    body = m.group(1) if m else full
    body = re.sub(r"<button class=\"noprint\".*?</button>", "", body, flags=re.S)
    return body


def _witnesses(conn, worker_id: int) -> list:
    rows = conn.execute(
        "SELECT w.entry_id, w.name, w.phone_masked, w.confirmed_at, w.voice_evidence_id, e.work_date "
        "FROM witnesses w LEFT JOIN entries e ON e.id=w.entry_id WHERE w.worker_id=? AND w.confirmed_at IS NOT NULL "
        "ORDER BY w.id", (worker_id,)).fetchall()
    return rows


def _contractor_confirmations(conn, worker_id: int) -> list:
    """Contractor confirmations, if that feature's table exists in this deployment (it may not yet)."""
    for name in ("contractor_confirmations", "contractor_confirms"):
        if table_exists(conn, name):
            try:
                return conn.execute(f"SELECT * FROM {name} WHERE worker_id=? ORDER BY id", (worker_id,)).fetchall()
            except Exception:
                return []
    return []


def build_data(conn, worker: dict) -> dict:
    """Everything the page prints, as plain data (also what the tests check)."""
    wid = worker["id"]
    entries = ledger.list_entries(conn, wid, newest_first=False)
    ver = ledger.verify(conn, wid)
    evs = list(reversed(ev.list_evidence(conn, wid, include_withdrawn=True)))
    custody = {}
    for r in conn.execute("SELECT c.evidence_id, c.action, c.actor, c.at, c.note FROM evidence_custody c "
                          "JOIN evidence e ON e.id=c.evidence_id WHERE e.worker_id=? ORDER BY c.id", (wid,)).fetchall():
        custody.setdefault(r["evidence_id"], []).append(r)
    tl = claim.timeline(conn, worker)
    access_rows = identity.access_log(conn, wid, limit=200)
    return {"entries": entries, "verify": ver, "evidence": evs, "custody": custody,
            "engagements": engagements.list_for(conn, wid), "witnesses": _witnesses(conn, wid),
            "contractor_confirmations": _contractor_confirmations(conn, wid), "claims": tl,
            "access": access_rows, "summary": ledger.summary(conn, worker)}


def render(conn, worker: dict, requested_by: str = "worker", now: Optional[datetime] = None) -> str:
    """The document, with its own SHA-256 filled in."""
    now = now or datetime.now(timezone.utc)
    d = build_data(conn, worker)
    ver, s = d["verify"], d["summary"]
    lang = worker["language"]
    gen = now.replace(microsecond=0).isoformat()

    eng_rows = [[e["id"], _e(e.get("contractor_name")), _e(e.get("principal_employer")), _e(e.get("site_name")),
                 _e(_money(e.get("wage_rate")) + (" /" + (e.get("rate_unit") or "day") if e.get("wage_rate") else "")),
                 _e(e.get("wage_period")), _e((e.get("start_date") or "") + " - " + (e.get("end_date") or "")), _e(e.get("status"))]
                for e in d["engagements"]]
    ent_rows = []
    for e in d["entries"]:
        money = " ".join(x for x in (("paid " + _money(e["amount_paid"])) if e["amount_paid"] else "",
                                     ("pending " + _money(e["amount_pending"])) if e["amount_pending"] else "",
                                     ("advance " + _money(e["advance"])) if e["advance"] else "",
                                     ("amount " + _money(e["amount"])) if e.get("amount") else "",
                                     ("UTR " + utr_mod.meta_utr(e.get("meta"))) if utr_mod.meta_utr(e.get("meta")) else "") if x)  # utr: full number, the worker's own record
        ent_rows.append([e["id"], _e(e["work_date"]), _e(e.get("entry_type") or "work"),
                         _e(" / ".join(x for x in (e["site"], e["contractor"]) if x)), _e(e["hours"] if e["hours"] is not None else ""),
                         _e(money), _e(e["notes"] or ""), _hash_cell(e["hash"])])
    ev_rows = []
    for x in d["evidence"]:
        cust = "<br>".join(f"{_e(c['action'])} by {_e(c['actor'])}, {_e(str(c['at'])[:19].replace('T', ' '))}"
                           for c in d["custody"].get(x["id"], [])) or "-"
        ev_rows.append([x["id"], _e(ev._kind_text(x) + (" (withdrawn)" if x["withdrawn"] else "")),
                        _e(str(x["received_at_ist"])[:19].replace("T", " ") + " IST"), _e(x["entry_id"] or "-"),
                        _hash_cell(x["sha256"]), _e({True: "yes", False: "NO", None: "-"}[x["hash_match"]]), cust])
    wit_rows = [[_e(w["entry_id"]), _e(w["work_date"] or ""), _e(w["name"] or ""), _e(w["phone_masked"] or ""),
                 _e(str(w["confirmed_at"])[:19].replace("T", " ") + " UTC"),
                 _e(("voice evidence #" + str(w["voice_evidence_id"])) if w["voice_evidence_id"] else "-")] for w in d["witnesses"]]
    cc = d["contractor_confirmations"]
    cc_rows = [[_e(json.dumps({k: v for k, v in r.items() if k not in ("id", "worker_id")}, ensure_ascii=False, default=str))] for r in cc]
    case_rows = [[_e(c["id"]), _e(c["org_name"]), _e(c["title"]), _e(c["status_text"] if "status_text" in c else c["status"]),
                  _e(_money(c["claimed_amount"])), _e(_money(c["recovered_amount"])), _e(str(c["opened_at"])[:10]),
                  _e("; ".join((u.get("text") or u.get("status_text") or u.get("status") or u["kind"]) for u in c["updates"][:5]))]
                 for c in d["claims"]["cases"]]
    acc = d["access"]
    by_actor: dict = {}
    for a in acc:
        k = (a.get("org_name") or "") + " " + (a.get("actor_name") or a["actor_type"])
        by_actor.setdefault(k.strip(), {"n": 0, "last": a["at"]})["n"] += 1
    acc_sum = [[_e(k), _e(v["n"]), _e(str(v["last"])[:19].replace("T", " "))] for k, v in by_actor.items()]
    acc_rows = [[_e(str(a["at"])[:19].replace("T", " ")), _e(a["actor_type"]),
                 _e((a.get("actor_name") or "") + (" (" + a["org_name"] + ")" if a.get("org_name") else "")),
                 _e(a["action"]), _e(a.get("detail") or "")] for a in acc[:60]]

    chain_line = ("VALID: every entry's hash matches and links to the one before it."
                  if ver["valid"] else f"BROKEN at entry #{ver['broken_at']}: that entry or an earlier one was changed.")
    css = """body{font-family:'Noto Sans',system-ui,sans-serif;max-width:900px;margin:18px auto;padding:0 14px;color:#111;line-height:1.45}
h1{font-size:22px;margin:4px 0}h2{font-size:16px;margin:26px 0 6px;border-bottom:2px solid #1F3A93;padding-bottom:3px}
table{border-collapse:collapse;width:100%;font-size:11px;margin:6px 0}td,th{border:1px solid #888;padding:3px 5px;text-align:left;vertical-align:top}
.h,.hash,code{font-family:monospace;font-size:9px;word-break:break-all}.none{color:#555}.ok{color:#137A38;font-weight:700}.bad{color:#A61B1E;font-weight:700}
.warn{border:2px solid #b00;background:#fff3f3;padding:10px;font-weight:700}.box{border:2px dashed #666;padding:12px;margin:10px 0}
.kv td:first-child{width:28%;font-weight:700}.verify{background:#EEF0F2;padding:12px;border-radius:8px;margin-top:22px}
@media print{.noprint{display:none}h2{break-after:avoid}table{break-inside:auto}tr{break-inside:avoid}}"""
    details = (f"<table class='kv'><tr><td>Name</td><td>{_e(worker['name'])}</td></tr>"
               f"<tr><td>Hisaab ID</td><td>{_e(worker.get('hisaab_id'))}</td></tr>"
               f"<tr><td>City</td><td>{_e(worker['city'])}</td></tr>"
               f"<tr><td>Phone</td><td>{_e(casework.mask_phone(worker.get('phone')))}</td></tr>"
               f"<tr><td>App language</td><td>{_e(lang)}</td></tr>"
               f"<tr><td>Diary started</td><td>{_e(str(worker['created_at'])[:10])}</td></tr>"
               f"<tr><td>Days worked / paid / pending</td><td>{s['days_worked']} / {_money(s['total_paid']) or 0} / {_money(s['total_pending']) or 0}</td></tr></table>")
    doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hisaab - full record - {_e(worker['name'])}</title><style>{css}</style>{_docnav.bar(lang)}</head><body>
<button class="noprint" onclick="window.print()" style="padding:12px 20px;font-size:17px;min-height:48px">Print / save as PDF</button>
<h1 lang="{_e(lang)}">{_e(ht.tx('ex_title', lang))}</h1><h1>Full record of {_e(worker['name'])}</h1>
<p>Generated <b>{_e(gen)}</b> (UTC) by the Hisaab app for the worker. Requested by: {_e(requested_by)}.
Document hash (SHA-256): <code id="doc-hash">{PLACEHOLDER_SLOT}</code></p>
<h2>1. Worker details</h2>{details}
<h2>2. Engagements (who the worker worked for)</h2>{_tbl(['#', 'Contractor', 'Principal employer', 'Site', 'Rate', 'Pay period', 'Dates', 'Status'], eng_rows)}
<h2>3. Ledger: every entry, with its hash</h2>
<p>Chain check: <span class="{'ok' if ver['valid'] else 'bad'}">{_e(chain_line)}</span> Entries: {ver['entries']}. Head hash: <span class="h">{_e(ver['head_hash'])}</span></p>
{_tbl(['#', 'Date', 'Type', 'Site / contractor', 'Hours', 'Money (INR)', 'Notes', 'SHA-256 hash'], ent_rows)}
<h2>4. Evidence (photos, voice notes) with hashes and custody</h2>
{_tbl(['#', 'Record', 'Received', 'Entry', 'SHA-256 (server)', 'Phone hash matched', 'Custody log'], ev_rows)}
<h2>5. Witness and contractor confirmations</h2>
<h3>Co-worker (witness) confirmations</h3>{_tbl(['Entry', 'Work date', 'Name', 'Phone', 'Confirmed', 'Voice'], wit_rows)}
<h3>Contractor confirmations</h3>{_tbl(['Record'], cc_rows)}
<h2>6. Certificate under section 63 of the Bharatiya Sakshya Adhiniyam (draft)</h2>
<div class="cert">{_section_certificate(conn, worker)}</div>
<h2>7. Claim history</h2>{_tbl(['Case', 'Helpdesk', 'Title', 'Status', 'Claimed', 'Recovered', 'Opened', 'Updates shown to the worker'], case_rows)}
<h2>8. Who viewed my record</h2>
<p>Everything below was written to the audit log when a helpdesk, family member or the system opened this worker's record. Opening this page is logged too.</p>
{_tbl(['Who', 'Times', 'Last'], acc_sum)}{_tbl(['When (UTC)', 'Kind', 'Who', 'What', 'Detail'], acc_rows)}
<div class="verify"><h2 style="margin-top:0">How to verify this document</h2>
<ol><li>Ledger: each entry's hash is SHA-256 of the previous entry's hash plus the entry's fields (algorithm in the Hisaab source, <code>app/ledger.py</code>). Changing or deleting any entry changes every later hash. The chain check above was done by the server when this page was made.</li>
<li>Evidence: the SHA-256 shown is of the exact bytes the server received. Compute it again on the original file; it must match.</li>
<li>This document: save the page as HTML, replace the 64 characters inside <code>&lt;code id="doc-hash"&gt;</code> with the text <code>{PLACEHOLDER}</code>, and compute SHA-256 of the file (UTF-8). It must equal the hash printed at the top.</li>
<li>This page is a record of what the worker told Hisaab. It is not a court order or a legal opinion; have a lawyer review it before filing.</li></ol></div>
</body></html>"""
    placeheld = doc.replace(PLACEHOLDER_SLOT, PLACEHOLDER)
    digest = hashlib.sha256(placeheld.encode("utf-8")).hexdigest()
    return doc.replace(PLACEHOLDER_SLOT, digest)


PLACEHOLDER_SLOT = "@@DOCHASH@@"


def recompute_hash(html: str) -> str:
    """For verification and tests: SHA-256 of the page with its own hash replaced by HASH_PLACEHOLDER."""
    return hashlib.sha256(_HASH_RE.sub(lambda m: m.group(1) + PLACEHOLDER + m.group(3), html, count=1).encode("utf-8")).hexdigest()
