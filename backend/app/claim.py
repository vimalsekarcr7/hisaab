"""claim: after the claim PDF. Where to file (authority directory), case updates for the worker
(timeline + WhatsApp), org-to-org handover with the worker's consent, anonymous report for an
inspector, and the worker's private safety notes. Domain logic over a db.Conn; HTTP is routes/claim.py.

Privacy rules kept here:
  * case_updates holds only what a caseworker chose to show the worker.
  * safety_notes is read only by the worker (routes use require_worker_self) and, per note, by
    the single org she shares it with. No packet, ledger, export or caseworker view reads it."""
import html as _html
import logging
import re
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import HTTPException

from . import casework, casework_text, claim_text, db, i18n, ledger, wages

log = logging.getLogger("hisaab.claim")

KINDS = ("labour_office", "inter_state_migrant_cell", "bocw_board", "legal_aid", "helpline", "ngo")
VIOLATIONS = {
    "wages_unpaid": "Wages not paid or paid late",
    "below_min_wage": "Paid below the minimum wage",
    "overtime_unpaid": "Overtime not paid at the double rate",
    "no_safety": "Unsafe work, no safety gear or no first aid",
    "documents_withheld": "Identity papers or phone held back",
    "confinement": "Not free to leave the site or camp",
    "no_registration": "Contractor or employer not registered or no licence shown",
    "no_records": "No wage slip, register or written terms given",
}
now_iso = casework.now_iso


# ------------------------------------------------------------------ audit

def audit(conn, actor_kind: str, actor, action: str, worker_id=None, case_id=None, detail=None) -> None:
    try:
        conn.insert("INSERT INTO claim_audit (at, actor_kind, actor, worker_id, case_id, action, detail) "
                    "VALUES (?,?,?,?,?,?,?)",
                    (now_iso(), actor_kind, None if actor is None else str(actor), worker_id, case_id, action, detail))
    except Exception:
        log.exception("claim audit failed")


# ------------------------------------------------------------------ authority directory

def _clean_authority(data: dict, partial: bool = False) -> dict:
    out = {}
    for k in ("kind", "state", "district", "name", "address", "phone", "hours", "source_url", "note"):
        if k in data:
            v = data[k]
            out[k] = (str(v).strip() or None) if v is not None else None
    if "kind" in out and out["kind"] not in KINDS:
        raise HTTPException(422, "kind must be one of " + ", ".join(KINDS))
    if not partial:
        if not out.get("kind"):
            raise HTTPException(422, "kind is required")
        if not out.get("name"):
            raise HTTPException(422, "name is required")
    elif "name" in out and not out["name"]:
        raise HTTPException(422, "name is required")
    if "verified" in data:
        out["verified"] = 1 if data["verified"] else 0
    if "active" in data:
        out["active"] = 1 if data["active"] else 0
    return out


def authority_view(a: dict) -> dict:
    out = dict(a)
    out["verified"] = bool(a.get("verified"))
    out["check_before_going"] = not out["verified"]
    return out


def list_authorities(conn, state=None, district=None, kind=None, include_inactive=False) -> list:
    sql, params = "SELECT * FROM authorities WHERE 1=1", []
    if not include_inactive:
        sql += " AND active=1"
    if kind:
        sql += " AND kind=?"
        params.append(kind)
    rows = conn.execute(sql + " ORDER BY id", params).fetchall()
    out = []
    for a in rows:
        if state and a["state"] and a["state"].lower() != state.lower():
            continue
        if district and a["district"] and a["district"].lower() != district.lower():
            continue
        out.append(authority_view(a))
    return out


def nearest(conn, state: Optional[str], district: Optional[str]) -> list:
    """Entries for the site's district first, then the state, then national. Verified ones first
    within a level."""
    def rank(a):
        lvl = 0 if (a["district"] and district and a["district"].lower() == district.lower()) else \
            1 if a["state"] else 2
        return (lvl, KINDS.index(a["kind"]) if a["kind"] in KINDS else 9, not a["verified"], a["id"])
    return sorted(list_authorities(conn, state, district), key=rank)


def save_authority(conn, cw: dict, data: dict, authority_id: Optional[int] = None) -> dict:
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    fields = _clean_authority(data, partial=authority_id is not None)
    if authority_id is not None:
        cur = conn.execute("SELECT * FROM authorities WHERE id=?", (authority_id,)).fetchone()
        if not cur:
            raise HTTPException(404, "entry not found")
    else:
        cur = {"verified": 0, "source_url": None}
    verified = fields.get("verified", cur.get("verified") or 0)
    src = fields.get("source_url", cur.get("source_url"))
    if verified and not src:
        raise HTTPException(422, "a verified entry needs a source_url")
    now = now_iso()
    if verified and (not cur.get("verified") or "verified" in fields):
        fields["last_checked"] = date.today().isoformat()
    fields["updated_by"] = casework.cw_name(cw)
    fields["updated_at"] = now
    if authority_id is None:
        fields.setdefault("verified", 0)
        cols = list(fields)
        new_id = conn.insert(f"INSERT INTO authorities ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",
                             [fields[c] for c in cols])
        audit(conn, "caseworker", cw.get("id"), "directory_add", detail=f"authority {new_id}")
        return authority_view(conn.execute("SELECT * FROM authorities WHERE id=?", (new_id,)).fetchone())
    sets = ",".join(f"{c}=?" for c in fields)
    conn.execute(f"UPDATE authorities SET {sets} WHERE id=?", [fields[c] for c in fields] + [authority_id])
    audit(conn, "caseworker", cw.get("id"), "directory_edit", detail=f"authority {authority_id}")
    return authority_view(conn.execute("SELECT * FROM authorities WHERE id=?", (authority_id,)).fetchone())


def delete_authority(conn, cw: dict, authority_id: int) -> None:
    if not cw.get("is_admin"):
        raise HTTPException(403, "admin_only")
    conn.execute("UPDATE authorities SET active=0, updated_by=?, updated_at=? WHERE id=?",
                 (casework.cw_name(cw), now_iso(), authority_id))
    audit(conn, "caseworker", cw.get("id"), "directory_delete", detail=f"authority {authority_id}")


# ------------------------------------------------------------------ where to file (worker)

def site_location(conn, worker: dict) -> dict:
    info = wages.city_info(worker.get("city"))
    return {"city": info["name"], "state": info["state"],
            "district": casework._DISTRICT.get(info["name"], info["name"])}


def claim_guide(conn, worker: dict) -> dict:
    loc = site_location(conn, worker)
    rows = ledger.list_entries(conn, worker["id"], newest_first=False)
    summ = ledger.summary(conn, worker)
    ctx = casework.claim_context(conn, worker, rows, summ)
    od = ctx["overdue"]
    return {"location": loc, "entries": nearest(conn, loc["state"], loc["district"]),
            "limitation": {"until": od["limitation_until"], "oldest_due": od["oldest_due"],
                           "days_overdue": od["days_overdue"], "rule": "s.45(6) Code on Wages, 3 years"},
            "checklist": {"evidence": ctx["counts"]["evidence"], "witnesses": ctx["counts"]["witnesses"],
                          "principal_employer": bool(ctx["employer"].get("principal_employer")),
                          "claimed": ctx["claimed"]},
            "group": group_info(conn, worker)}


# ------------------------------------------------------------------ updates for the worker

def _case(conn, case_id: int) -> dict:
    c = conn.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
    if not c:
        raise HTTPException(404, "case not found")
    return c


def _parse_day(v: str) -> str:
    try:
        return date.fromisoformat(v).isoformat()
    except (ValueError, TypeError):
        raise HTTPException(422, "hearing_date must be YYYY-MM-DD")


def _wa_live() -> bool:
    from . import whatsapp
    return bool(whatsapp.enabled())


def notify_worker(conn, worker_id: int, update_id: int, text_for) -> str:
    """Send the update on WhatsApp inside the 24 h window, else queue it for the next inbound
    message. text_for(lang) -> str. Returns none | sent | queued | failed."""
    from . import whatsapp
    links = conn.execute("SELECT * FROM wa_links WHERE worker_id=? AND active=1 ORDER BY id", (worker_id,)).fetchall()
    if not links:
        return "none"
    state = "none"
    for l in links:
        text = text_for(l["language"])
        try:
            in_window = bool(l["last_inbound_at"]) and \
                whatsapp.now_dt() - datetime.fromisoformat(l["last_inbound_at"]) < whatsapp.WINDOW
        except ValueError:
            in_window = False
        if in_window and _wa_live():
            ok = whatsapp.send_text(l["wa_id"], text)
            state = "sent" if ok else "failed"
            if ok:
                continue
        if in_window and not _wa_live():
            state = "none"
            continue
        conn.insert("INSERT INTO claim_wa_queue (worker_id, wa_id, update_id, text, created_at) VALUES (?,?,?,?,?)",
                    (worker_id, l["wa_id"], update_id, text, now_iso()))
        state = "queued"
    return state


def flush_queue(conn, wa_id: str) -> int:
    """Called on every inbound WhatsApp message: the window is open again, send what was waiting."""
    from . import whatsapp
    rows = conn.execute("SELECT * FROM claim_wa_queue WHERE wa_id=? AND sent_at IS NULL ORDER BY id LIMIT 5",
                        (wa_id,)).fetchall()
    n = 0
    for r in rows:
        if whatsapp.send_text(wa_id, r["text"]):
            conn.execute("UPDATE claim_wa_queue SET sent_at=? WHERE id=?", (now_iso(), r["id"]))
            if r["update_id"]:
                conn.execute("UPDATE case_updates SET notify_state='sent' WHERE id=?", (r["update_id"],))
            n += 1
    return n


def record_update(conn, case: dict, kind: str, by: str, status=None, text=None, hearing_date=None) -> dict:
    uid = conn.insert("INSERT INTO case_updates (case_id, worker_id, kind, status, text, hearing_date, by_name, "
                      "created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (case["id"], case["worker_id"], kind, status, text, hearing_date, by, now_iso()))
    org = casework.org_name(conn, case["org_id"])

    def msg(lang):
        if kind == "status":
            return claim_text.t("wa_status", lang, org=org, status=casework_text.status_text(status, lang))
        if kind == "hearing":
            return claim_text.t("wa_hearing", lang, org=org, date=hearing_date)
        if kind == "handover":
            return claim_text.t("wa_handover", lang, org=org)
        return claim_text.t("wa_note", lang, org=org, text=text)
    try:
        ns = notify_worker(conn, case["worker_id"], uid, msg)
    except Exception:
        log.exception("claim notify failed")
        ns = "failed"
    conn.execute("UPDATE case_updates SET notify_state=? WHERE id=?", (ns, uid))
    return conn.execute("SELECT * FROM case_updates WHERE id=?", (uid,)).fetchone()


def on_status_change(conn, case_id: int, status: str, by: str, next_action_date: Optional[str] = None) -> None:
    """Hook called by casework.set_status. Never raises into the caller."""
    try:
        case = _case(conn, case_id)
        record_update(conn, case, "status", by, status=status)
        if next_action_date:
            record_update(conn, case, "hearing", by, hearing_date=next_action_date)
    except Exception:
        log.exception("claim on_status_change failed")


def worker_update(conn, cw: dict, case_id: int, hearing_date=None, note=None) -> list:
    case = casework.get_case(conn, case_id, casework.cw_org(cw))
    by = casework.cw_name(cw)
    out = []
    note = (note or "").strip()
    if not hearing_date and not note:
        raise HTTPException(422, "add a hearing date or a note to share")
    if hearing_date:
        hd = _parse_day(hearing_date)
        conn.execute("UPDATE cases SET next_action_date=? WHERE id=?", (hd, case_id))
        out.append(record_update(conn, case, "hearing", by, hearing_date=hd))
    if note:
        out.append(record_update(conn, case, "note", by, text=note[:1000]))
    audit(conn, "caseworker", cw.get("id"), "worker_update", case["worker_id"], case_id)
    return out


def next_date(conn, case: dict) -> Optional[str]:
    today = date.today().isoformat()
    row = conn.execute("SELECT hearing_date FROM case_updates WHERE case_id=? AND kind='hearing' AND "
                       "hearing_date>=? ORDER BY hearing_date LIMIT 1", (case["id"], today)).fetchone()
    if row:
        return row["hearing_date"]
    d = case.get("next_action_date")
    return d if d and d >= today else None


def timeline(conn, worker: dict) -> dict:
    lang = worker["language"]
    cases = []
    for c in conn.execute("SELECT * FROM cases WHERE worker_id=? ORDER BY id DESC", (worker["id"],)).fetchall():
        ups = conn.execute("SELECT id, kind, status, text, hearing_date, by_name, created_at FROM case_updates "
                           "WHERE case_id=? ORDER BY id DESC", (c["id"],)).fetchall()
        for u in ups:
            if u["kind"] == "status":
                u["status_text"] = casework_text.status_text(u["status"], lang)
        cases.append({"id": c["id"], "title": c["title"], "org_name": casework.org_name(conn, c["org_id"]),
                      "status": c["status"], "status_text": casework_text.status_text(c["status"], lang),
                      "claimed_amount": c["claimed_amount"], "recovered_amount": c["recovered_amount"],
                      "opened_at": c["opened_at"], "next_date": next_date(conn, c), "updates": ups})
    # fix5: open cases first (soonest next date first), closed ones after, newest first within each group;
    # otherwise a settled older case seeded later would be read out instead of the live one.
    cases.sort(key=lambda x: (x["status"] in casework.CLOSED_STATUSES, x["next_date"] or "9999-12-31", -x["id"]))
    hand = conn.execute("SELECT id, case_id, to_org_name, mode, state, requested_at FROM case_handovers "
                        "WHERE worker_id=? AND state='requested' ORDER BY id DESC", (worker["id"],)).fetchall()
    for h in hand:
        c = next((x for x in cases if x["id"] == h["case_id"]), None)
        h["from_org_name"] = c["org_name"] if c else None
    return {"cases": cases, "handover_requests": hand}


def voice_answer(conn, worker: dict, lang: Optional[str] = None) -> dict:
    lang = lang or worker["language"]
    tl = timeline(conn, worker)
    if not tl["cases"]:
        return {"ok": True, "speak": claim_text.t("case_none", lang), "ui": {"go": "help"}, "data": {"cases": []}}
    c = tl["cases"][0]
    # fix5: say "20 दिसंबर", not "2026-12-20"
    when = (claim_text.t("next_date", lang, date=i18n.spoken_date(lang, c["next_date"])) if c["next_date"]
            else claim_text.t("no_date", lang))
    return {"ok": True,
            "speak": claim_text.t("case_answer", lang, org=c["org_name"], status=c["status_text"], when=when),
            "ui": {"go": "mycase"},
            "data": {"case_id": c["id"], "status": c["status"], "next_date": c["next_date"],
                     "claimed_amount": c["claimed_amount"], "recovered_amount": c["recovered_amount"]}}


# ------------------------------------------------------------------ handover between orgs

def _org_for_code(conn, code: str) -> dict:
    hd = casework.find_helpdesk(conn, code)
    if not hd:
        raise HTTPException(404, "organisation code not found")
    return {"key": casework._org_key_for(conn, hd), "name": hd["name"]}


def request_handover(conn, cw: dict, case_id: int, to_code: str, mode: str = "share") -> dict:
    if mode not in ("share", "transfer"):
        raise HTTPException(422, "mode must be share or transfer")
    org = casework.cw_org(cw)
    case = casework.get_case(conn, case_id, org)
    target = _org_for_code(conn, to_code)
    if target["key"] == org:
        raise HTTPException(422, "choose a different organisation")
    open_req = conn.execute("SELECT id FROM case_handovers WHERE case_id=? AND to_org=? AND state IN "
                            "('requested','consented')", (case_id, target["key"])).fetchone()
    if open_req:
        return handover_view(conn, open_req["id"])
    hid = conn.insert("INSERT INTO case_handovers (case_id, worker_id, from_org, to_org, to_org_name, mode, state, "
                      "requested_by, requested_at) VALUES (?,?,?,?,?,?,?,?,?)",
                      (case_id, case["worker_id"], org, target["key"], target["name"], mode, "requested",
                       casework.cw_name(cw), now_iso()))
    audit(conn, "caseworker", cw.get("id"), "handover_requested", case["worker_id"], case_id,
          f"{org} -> {target['key']} ({mode})")
    record_update(conn, case, "handover", casework.cw_name(cw))
    return handover_view(conn, hid)


def handover_view(conn, hid: int) -> dict:
    h = conn.execute("SELECT * FROM case_handovers WHERE id=?", (hid,)).fetchone()
    if not h:
        raise HTTPException(404, "handover not found")
    return h


def worker_consent(conn, worker: dict, hid: int, agree: bool) -> dict:
    h = handover_view(conn, hid)
    if h["worker_id"] != worker["id"]:
        raise HTTPException(404, "handover not found")
    if h["state"] != "requested":
        raise HTTPException(409, "this request is no longer open")
    if agree:
        conn.execute("UPDATE case_handovers SET state='consented', consented_at=? WHERE id=?", (now_iso(), hid))
    else:
        conn.execute("UPDATE case_handovers SET state='declined', declined_at=? WHERE id=?", (now_iso(), hid))
    audit(conn, "worker", worker["id"], "handover_consent" if agree else "handover_declined",
          worker["id"], h["case_id"], f"{h['from_org']} -> {h['to_org']}")
    return handover_view(conn, hid)


def complete_handover(conn, cw: dict, hid: int) -> dict:
    h = handover_view(conn, hid)
    org = casework.cw_org(cw)
    if h["from_org"] != org:
        raise HTTPException(404, "handover not found")
    if h["state"] != "consented" or not h["consented_at"]:
        raise HTTPException(409, "worker_consent_required")
    case = casework.get_case(conn, h["case_id"], org)
    wid, to_org = h["worker_id"], h["to_org"]
    with conn.transaction():
        if not casework.is_linked(conn, wid, to_org):   # the consent covers the receiving org's access
            conn.insert("INSERT INTO worker_org_links (worker_id, org_id, consented_at, org_name, scope) "
                        "VALUES (?,?,?,?,?)", (wid, to_org, h["consented_at"], h["to_org_name"], casework.SHARE_SCOPE))
        new_id = None
        by = casework.cw_name(cw)
        if h["mode"] == "transfer":
            conn.execute("UPDATE cases SET org_id=? WHERE id=?", (to_org, case["id"]))
            casework._event(conn, case["id"], "handover", case["status"], by,
                            f"Transferred from {casework.org_name(conn, org)} to {h['to_org_name']}")
        else:
            new_id = conn.insert(
                "INSERT INTO cases (worker_id, org_id, engagement_id, title, claimed_amount, status, recovered_amount, "
                "opened_at, source, created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (wid, to_org, case.get("engagement_id"), case["title"], case["claimed_amount"], "new", 0,
                 now_iso(), "handover", by))
            casework._event(conn, new_id, "created", "new", by, f"Shared by {casework.org_name(conn, org)} "
                            f"(case #{case['id']}, status {case['status']}) with the worker's consent")
            casework._event(conn, case["id"], "handover", case["status"], by, f"Shared with {h['to_org_name']}")
        conn.execute("UPDATE case_handovers SET state='done', done_at=?, new_case_id=? WHERE id=?",
                     (now_iso(), new_id, hid))
        audit(conn, "caseworker", cw.get("id"), "handover_done", wid, case["id"],
              f"{org} -> {to_org} ({h['mode']})")
    return handover_view(conn, hid)


def case_handovers(conn, cw: dict, case_id: int) -> list:
    casework.get_case(conn, case_id, casework.cw_org(cw))
    return conn.execute("SELECT * FROM case_handovers WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()


def handover_log(conn, cw: dict, limit: int = 100) -> list:
    org = casework.cw_org(cw)
    return conn.execute("SELECT * FROM claim_audit WHERE action LIKE 'handover%' AND (detail LIKE ? OR detail LIKE ?) "
                        "ORDER BY id DESC LIMIT ?", (org + " ->%", "% -> " + org + "%", limit)).fetchall()


# ------------------------------------------------------------------ anonymous report

def group_info(conn, worker: dict) -> dict:
    n = conn.execute("SELECT COUNT(*) AS n FROM gang_members WHERE worker_id=? AND active=1",
                     (worker["id"],)).fetchone()["n"]
    return {"coworkers": int(n), "group_claim_possible": n > 0}


def _scrub(text, worker: dict, members: list) -> str:
    """Remove the worker's and co-workers' names and any long digit string from free text."""
    s = str(text or "")
    names = [worker.get("name") or ""] + [m.get("name") or "" for m in members]
    for nm in names:
        for part in re.split(r"\s+", nm.strip()):
            if len(part) >= 3:
                s = re.sub(re.escape(part), "[name removed]", s, flags=re.I)
    s = re.sub(r"\+?\d[\d\s-]{6,}\d", "[number removed]", s)
    s = re.sub(r"\bHS-\d+\b", "[id removed]", s, flags=re.I)
    return s


def _month(d: str) -> str:
    return date.fromisoformat(d[:10]).strftime("%B %Y")


def anonymous_report(conn, worker: dict, violations: list, workers_affected: Optional[int] = None,
                     note: Optional[str] = None) -> dict:
    bad = [v for v in violations if v not in VIOLATIONS]
    if bad:
        raise HTTPException(422, "unknown violation: " + ", ".join(bad))
    if not violations:
        raise HTTPException(422, "choose at least one violation")
    rows = ledger.list_entries(conn, worker["id"], newest_first=False)
    emp = casework.engagement_info(conn, worker["id"], rows)
    members = conn.execute("SELECT name FROM gang_members WHERE worker_id=? AND active=1", (worker["id"],)).fetchall()
    grp = group_info(conn, worker)
    count = max(int(workers_affected or 0), 1 + grp["coworkers"])
    days = sorted(e["work_date"] for e in rows if e.get("work_date"))
    if days:
        a, b = _month(days[0]), _month(days[-1])
        period = a if a == b else f"{a} to {b}"
    else:
        period = "not given"
    loc = site_location(conn, worker)
    site = _scrub(emp.get("site") or "not given", worker, members)
    contractor = _scrub(emp.get("contractor") or "not known", worker, members)
    principal = _scrub(emp.get("principal_employer") or "not known", worker, members)
    warnings = []
    if count == 1:
        warnings.append("lone_worker")
    nudge = grp["group_claim_possible"]
    lines = ["Report to the labour inspector (no worker identity)",
             f"Place: {site}, {loc['city']} ({loc['district']} district, {loc['state']})",
             f"Contractor: {contractor}", f"Principal employer: {principal}",
             f"Number of workers affected: {count}" + (" (one worker)" if count == 1 else ""),
             f"Period: {period}", "Problems reported:"]
    lines += [f"- {VIOLATIONS[v]}" for v in violations]
    if note:
        lines.append("Details: " + _scrub(note, worker, members)[:600])
    lines.append("This report does not name any worker. Please inspect the site and the wage records.")
    text = "\n".join(lines)
    body = "".join(f"<li>{_html.escape(VIOLATIONS[v])}</li>" for v in violations)
    page = (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Report to the labour inspector</title>"
            f"<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:680px;margin:24px auto;padding:0 16px}}"
            f"dt{{font-weight:700;margin-top:10px}}dd{{margin:0}}</style></head><body>"
            f"<h1>Report to the labour inspector</h1><p>No worker is named in this report.</p><dl>"
            f"<dt>Place</dt><dd>{_html.escape(site)}, {_html.escape(loc['city'])} ({_html.escape(loc['district'])} district, {_html.escape(loc['state'])})</dd>"
            f"<dt>Contractor</dt><dd>{_html.escape(contractor)}</dd><dt>Principal employer</dt><dd>{_html.escape(principal)}</dd>"
            f"<dt>Workers affected</dt><dd>{count}</dd><dt>Period</dt><dd>{_html.escape(period)}</dd></dl>"
            f"<h2>Problems reported</h2><ul>{body}</ul>"
            + (f"<p>{_html.escape(_scrub(note, worker, members)[:600])}</p>" if note else "")
            + "<p>Please inspect the site and the wage records.</p></body></html>")
    return {"text": text, "html": page, "workers_affected": count, "period": period, "warnings": warnings,
            "group_claim_first": nudge, "coworkers": grp["coworkers"]}


# ------------------------------------------------------------------ private safety notes

def add_safety_note(conn, worker: dict, text: str, kind: str = "text") -> dict:
    text = (text or "").strip()
    if not text:
        raise HTTPException(422, "note is empty")
    nid = conn.insert("INSERT INTO safety_notes (worker_id, kind, text, created_at) VALUES (?,?,?,?)",
                      (worker["id"], "voice" if kind == "voice" else "text", text[:4000], now_iso()))
    return conn.execute("SELECT * FROM safety_notes WHERE id=?", (nid,)).fetchone()


def list_safety_notes(conn, worker_id: int) -> list:
    return conn.execute("SELECT * FROM safety_notes WHERE worker_id=? ORDER BY id DESC", (worker_id,)).fetchall()


def delete_safety_note(conn, worker_id: int, nid: int) -> None:
    conn.execute("DELETE FROM safety_notes WHERE id=? AND worker_id=?", (nid, worker_id))


def share_safety_note(conn, worker: dict, nid: int, org_id: str) -> dict:
    org = casework.key(org_id)
    n = conn.execute("SELECT * FROM safety_notes WHERE id=? AND worker_id=?", (nid, worker["id"])).fetchone()
    if not n:
        raise HTTPException(404, "note not found")
    if not casework.is_linked(conn, worker["id"], org):
        raise HTTPException(409, "choose a helpdesk you already share your diary with")
    conn.execute("UPDATE safety_notes SET shared_org=?, shared_at=? WHERE id=?", (org, now_iso(), nid))
    audit(conn, "worker", worker["id"], "safety_note_shared", worker["id"], None, f"note {nid} -> {org}")
    return conn.execute("SELECT * FROM safety_notes WHERE id=?", (nid,)).fetchone()


def unshare_safety_note(conn, worker_id: int, nid: int) -> None:
    conn.execute("UPDATE safety_notes SET shared_org=NULL, shared_at=NULL WHERE id=? AND worker_id=?", (nid, worker_id))


def shared_safety_notes(conn, cw: dict, worker_id: int) -> list:
    """The only caseworker path to a safety note: shared with this org, link still active."""
    org = casework.cw_org(cw)
    casework.require_link(conn, worker_id, cw)
    rows = conn.execute("SELECT id, kind, text, shared_at FROM safety_notes WHERE worker_id=? AND shared_org=? "
                        "ORDER BY id DESC", (worker_id, org)).fetchall()
    audit(conn, "caseworker", cw.get("id"), "safety_notes_viewed", worker_id)
    return rows


# ------------------------------------------------------------------ demo seed

def seed_demo(conn, case_id: int, worker_id: int, by: str = "Demo caseworker") -> None:
    """One fictional demo hearing, so the worker's My case screen has a next date. Demo data only."""
    conn.execute("DELETE FROM case_updates WHERE case_id=?", (case_id,))
    d = (date.today() + timedelta(days=9)).isoformat()
    conn.insert("INSERT INTO case_updates (case_id, worker_id, kind, status, text, hearing_date, by_name, created_at, "
                "notify_state) VALUES (?,?,?,?,?,?,?,?,?)",
                (case_id, worker_id, "status", "mediation", None, None, by, now_iso(), "none"))
    conn.insert("INSERT INTO case_updates (case_id, worker_id, kind, status, text, hearing_date, by_name, created_at, "
                "notify_state) VALUES (?,?,?,?,?,?,?,?,?)",
                (case_id, worker_id, "hearing", None, "Demo hearing (fictional)", d, by, now_iso(), "none"))
    conn.execute("UPDATE cases SET next_action_date=? WHERE id=?", (d, case_id))
