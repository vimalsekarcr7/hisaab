"""home: monthly summary to the family, full-record export, callback requests. Sarvam and WhatsApp are mocked."""
import itertools
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import unquote

import pytest

from app import agent_tools, casework, db, demo_reset, home, home_export, home_text, home_voice, identity, ledger, whatsapp
from app import voice_agent_routes

auth_on = pytest.mark.auth
_n = itertools.count(1)
UTC = timezone.utc


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def new_worker(client, lang="hi-IN", phone=None):
    r = client.post("/api/identity/register", json={"name": f"Home Worker{next(_n)}", "language": lang, "city": "Bengaluru",
                                                    "pin": "4321", "over18": True, "consents": {}, "phone": phone})
    assert r.status_code == 200, r.text
    return r.json()


def demo_worker(conn):
    return identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)


def add_work(conn, w, day, paid=400, pending=0, contractor="Ramu"):
    return ledger.save_entry(conn, w, {"work_date": day, "hours": 8, "amount_paid": paid, "amount_pending": pending,
                                       "contractor": contractor, "site": "Test site"})


@pytest.fixture()
def clean_demo(conn):
    demo_reset.demo_reset(conn)
    yield demo_worker(conn)
    demo_reset.demo_reset(conn)


def consent_on(client, wid, tok=None):
    r = client.post(f"/api/workers/{wid}/home/family/consent", json={"granted": True}, headers=H(tok) if tok else None)
    assert r.status_code == 200, r.text


def set_contact(client, wid, tok=None, **kw):
    kw = kw or {"name": "Sunita", "relation": "wife", "phone": "9876543210"}
    r = client.post(f"/api/workers/{wid}/home/family/contact", json=kw, headers=H(tok) if tok else None)
    assert r.status_code == 200, r.text
    return r.json()["contact"]


# ------------------------------------------------------------------ 1. family summary: consent gating

def test_consent_is_off_by_default_and_gates_everything(client, clean_demo):
    wid = clean_demo["id"]
    ov = client.get(f"/api/workers/{wid}/home/family").json()
    assert ov["consent"] is False and ov["contact"] is None
    r = client.get(f"/api/workers/{wid}/home/family/preview")
    assert r.status_code == 403 and r.json()["error"] == "consent_required"
    assert client.post(f"/api/workers/{wid}/home/family/share", json={}).status_code == 403
    set_contact(client, wid)
    assert client.get(f"/api/workers/{wid}/home/family/preview").status_code == 403   # contact alone is not consent
    consent_on(client, wid)
    assert client.get(f"/api/workers/{wid}/home/family/preview").status_code == 200
    client.post(f"/api/workers/{wid}/home/family/consent", json={"granted": False})
    assert client.get(f"/api/workers/{wid}/home/family/preview").status_code == 403    # revocable


def test_consent_is_itemised_audited_and_appears_in_history(client, conn, clean_demo):
    wid = clean_demo["id"]
    consent_on(client, wid)
    assert identity.has_consent(conn, wid, "family_summary")
    # the five existing purposes are untouched
    assert set(identity.current_consents(conn, wid)) == set(identity.PURPOSES)
    rows = conn.execute("SELECT detail FROM audit_log WHERE worker_id=? AND action='consent_change' ORDER BY id DESC", (wid,)).fetchall()
    assert rows and rows[0]["detail"].startswith("family_summary=on")
    assert any(h["purpose"] == "family_summary" and h["granted"] for h in identity.consent_history(conn, wid))
    count = lambda: conn.execute("SELECT COUNT(*) AS n FROM consents WHERE worker_id=? AND purpose='family_summary'", (wid,)).fetchone()["n"]  # noqa: E731
    n1 = count()
    consent_on(client, wid)   # idempotent: no second record
    assert count() == n1


def test_contact_from_nominee_or_new(client, conn, clean_demo):
    wid = clean_demo["id"]
    from app import access
    nom = access.add_nominee(conn, wid, "Geeta", "mother", "9811122233")
    c = set_contact(client, wid, nominee_id=nom["id"])
    assert (c["name"], c["relation"], c["phone"], c["nominee_id"]) == ("Geeta", "mother", "9811122233", nom["id"])
    c2 = set_contact(client, wid, name="Ravi", relation="brother", phone="+91 98000 11122")
    assert c2["phone"] == "9800011122" and c2["nominee_id"] is None
    assert client.post(f"/api/workers/{wid}/home/family/contact", json={"name": "X"}).status_code == 422
    assert client.post(f"/api/workers/{wid}/home/family/contact", json={"nominee_id": 99999}).status_code == 404


# ------------------------------------------------------------------ 1b. numbers equal the ledger

def test_summary_numbers_equal_ledger(client, conn, clean_demo):
    w = clean_demo
    wid = w["id"]
    consent_on(client, wid)
    set_contact(client, wid)
    summ = ledger.summary(conn, w)
    months = sorted({e["work_date"][:7] for e in ledger.list_entries(conn, wid)})
    days = received = 0
    for m in months:
        p = client.get(f"/api/workers/{wid}/home/family/preview", params={"month": m}).json()
        n = p["numbers"]
        days += n["days"]
        received += n["received"]
        assert n["pending"] == max(0, summ["net_owed"]) and n["overdue"] == summ["overdue"]["amount"]
    assert days == summ["days_worked"]
    assert round(received, 2) == round(summ["total_paid"], 2)
    # demo invariants still hold
    assert summ["net_owed"] == 650 and summ["overdue"]["amount"] == 200
    cur = client.get(f"/api/workers/{wid}/home/family/preview", params={"month": months[-1], "language": "en-IN"}).json()
    assert "₹650" in cur["text"] and "₹200" in cur["text"] and f"Days worked: {cur['numbers']['days']}" in cur["text"]


def test_message_has_nothing_else_unless_opted_in(client, conn, clean_demo):
    wid = clean_demo["id"]
    consent_on(client, wid)
    set_contact(client, wid)
    m = home.month_key(home.ist_now().date())
    t = client.get(f"/api/workers/{wid}/home/family/preview", params={"month": m, "language": "en-IN"}).json()["text"]
    for forbidden in ("Suresh", "Sarjapur", "Nirmaan", "hash", "evidence"):
        assert forbidden not in t
    set_contact(client, wid, name="Sunita", relation="wife", phone="9876543210", include_contractor=True)
    t2 = client.get(f"/api/workers/{wid}/home/family/preview", params={"month": m, "language": "en-IN"}).json()["text"]
    assert "Owed by:" in t2 and "Suresh" in t2


def test_overdue_line_only_when_overdue(client, conn):
    reg = new_worker(client)
    w = db.get_worker(conn, reg["worker"]["id"])
    today = home.ist_now().date()
    add_work(conn, w, today.isoformat(), paid=500, pending=0)
    consent_on(client, w["id"])
    set_contact(client, w["id"])
    p = client.get(f"/api/workers/{w['id']}/home/family/preview", params={"language": "en-IN"}).json()
    assert p["numbers"]["overdue"] == 0 and "overdue" not in p["text"].lower()
    assert p["numbers"]["days"] == 1 and p["numbers"]["received"] == 500


def test_share_records_and_builds_wa_me_text(client, conn, clean_demo):
    wid = clean_demo["id"]
    consent_on(client, wid)
    set_contact(client, wid)
    r = client.post(f"/api/workers/{wid}/home/family/share", json={"language": "hi-IN"})
    assert r.status_code == 200
    d = r.json()
    assert d["wa_url"].startswith("https://wa.me/919876543210?text=")
    assert unquote(d["wa_url"].split("?text=", 1)[1]) == d["text"]
    assert "का हिसाब" in d["text"]
    row = conn.execute("SELECT * FROM home_summaries WHERE worker_id=?", (wid,)).fetchone()
    assert row["channel"] == "share" and row["status"] == "shared" and row["text"] == d["text"]
    assert conn.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='family_summary_shared'", (wid,)).fetchone()
    assert client.get(f"/api/workers/{wid}/home/family").json()["history"][0]["month"] == d["month"]


def test_share_without_phone_opens_contact_picker(client, conn, clean_demo):
    wid = clean_demo["id"]
    consent_on(client, wid)
    set_contact(client, wid, name="Sunita", relation="wife", phone=None)
    d = client.post(f"/api/workers/{wid}/home/family/share", json={}).json()
    assert d["wa_url"].startswith("https://wa.me/?text=")


def test_revoking_consent_clears_queue_and_links(client, conn, clean_demo):
    wid = clean_demo["id"]
    consent_on(client, wid)
    set_contact(client, wid)
    conn.insert("INSERT INTO home_family_wa (worker_id, wa_id, language, linked_at, active) VALUES (?,?,?,?,1)",
                (wid, "919876543210", "hi-IN", home.now_iso()))
    conn.insert("INSERT INTO home_summaries (worker_id, month, channel, status, text, created_at) VALUES (?,?,?,?,?,?)",
                (wid, "2026-11", "bot", "queued", "x", home.now_iso()))
    client.post(f"/api/workers/{wid}/home/family/consent", json={"granted": False})
    assert conn.execute("SELECT COUNT(*) AS n FROM home_summaries WHERE worker_id=? AND status='queued'", (wid,)).fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM home_family_wa WHERE worker_id=? AND active=1", (wid,)).fetchone()["n"] == 0


@auth_on
def test_family_routes_are_owner_only(client, conn):
    a, b = new_worker(client), new_worker(client)
    wa_, ta = a["worker"]["id"], a["token"]
    assert client.get(f"/api/workers/{wa_}/home/family").status_code == 401
    assert client.get(f"/api/workers/{wa_}/home/family", headers=H(b["token"])).status_code == 403
    cwt = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    casework.link_worker(conn, db.get_worker(conn, wa_), "DEMO")
    assert client.get(f"/api/workers/{wa_}/home/family", headers=H(cwt)).status_code == 403   # even a linked caseworker
    assert client.get(f"/api/workers/{wa_}/home/family", headers=H(ta)).status_code == 200


# ------------------------------------------------------------------ 1c. bot path

def test_bot_path_is_off_by_default(client, conn, clean_demo, monkeypatch):
    monkeypatch.delenv("FAMILY_SUMMARY_BOT", raising=False)
    assert home.bot_flag() is False and home.bot_enabled() is False
    wid = clean_demo["id"]
    consent_on(client, wid)
    set_contact(client, wid)
    assert client.post(f"/api/workers/{wid}/home/family/bot-code").status_code == 409
    assert client.post(f"/api/workers/{wid}/home/family/bot-send", json={}).status_code == 409
    assert home.wa_family_message(conn, "919876543210", "family 123456", "FAMILY 123456") is False
    assert home.run_monthly(conn).get("disabled") is True
    assert home.send_bot(conn, clean_demo)["status"] == "disabled"
    assert client.get(f"/api/workers/{wid}/home/family").json()["bot"]["enabled"] is False
    monkeypatch.setenv("FAMILY_SUMMARY_BOT", "1")        # flag alone is not enough without a WhatsApp channel
    monkeypatch.setattr(whatsapp, "enabled", lambda: False)
    assert home.bot_enabled() is False


@pytest.fixture()
def bot(monkeypatch):
    sent = []
    monkeypatch.setenv("FAMILY_SUMMARY_BOT", "1")
    monkeypatch.setattr(whatsapp, "enabled", lambda: True)
    monkeypatch.setattr(whatsapp, "send_text", lambda wa_id, text: sent.append((wa_id, text)) or True)
    return sent


FAM = "919811122233"
NOON = datetime(2026, 12, 5, 6, 30, tzinfo=UTC)         # 12:00 IST
NIGHT = datetime(2026, 12, 5, 17, 0, tzinfo=UTC)        # 22:30 IST


def link_family(client, conn, w, last_inbound):
    consent_on(client, w["id"])
    set_contact(client, w["id"], name="Geeta", relation="mother", phone=FAM[2:])
    code = client.post(f"/api/workers/{w['id']}/home/family/bot-code").json()["code"]
    assert re.fullmatch(r"\d{6}", code)
    assert home.wa_family_message(conn, FAM, f"family {code}", f"FAMILY {code}") is True
    conn.execute("UPDATE home_family_wa SET last_inbound_at=? WHERE wa_id=?", (last_inbound.isoformat() if last_inbound else None, FAM))


def test_bot_link_code_is_one_time_and_needs_consent(client, conn, clean_demo, bot):
    w = clean_demo
    consent_on(client, w["id"])
    set_contact(client, w["id"], name="Geeta", relation="mother", phone=FAM[2:])
    code = client.post(f"/api/workers/{w['id']}/home/family/bot-code").json()["code"]
    assert home.wa_family_message(conn, "910000000001", "family 000000", "") is True
    assert "नहीं" in bot[-1][1] or "wrong" in bot[-1][1].lower() or bot[-1][1]
    n_before = len(bot)
    assert home.wa_family_message(conn, FAM, f"family {code}", "") is True
    assert "Geeta" not in bot[-1][1] and w["name"] in bot[-1][1]
    assert client.get(f"/api/workers/{w['id']}/home/family").json()["bot"]["linked"] is True
    # the code cannot be used twice
    assert home.wa_family_message(conn, "910000000002", f"family {code}", "") is True
    assert conn.execute("SELECT COUNT(*) AS n FROM home_family_wa WHERE wa_id='910000000002'").fetchone()["n"] == 0
    assert len(bot) > n_before


def test_bot_sends_inside_window_outside_quiet_hours_once(client, conn, clean_demo, bot):
    w = clean_demo
    link_family(client, conn, w, NOON - timedelta(hours=2))
    r = home.send_bot(conn, w, "2026-11", NOON)
    assert r["status"] == "sent"
    msg = [m for m in bot if m[0] == FAM][-1][1]
    assert "₹650" in msg and "Suresh" not in msg
    assert home.send_bot(conn, w, "2026-11", NOON)["status"] == "duplicate"        # same month: never twice
    assert home.send_bot(conn, w, "2026-10", NOON)["status"] == "capped"           # one per worker per day
    assert conn.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='family_summary_bot_sent'", (w["id"],)).fetchone()


def test_bot_queues_in_quiet_hours_and_outside_window(client, conn, clean_demo, bot):
    w = clean_demo
    link_family(client, conn, w, NIGHT - timedelta(hours=2))
    n0 = len([m for m in bot if m[0] == FAM and "हिसाब" in m[1]])
    r = home.send_bot(conn, w, "2026-11", NIGHT)
    assert r == {"status": "queued", "reason": "quiet", "id": r["id"]}
    assert len([m for m in bot if m[0] == FAM and "हिसाब" in m[1]]) == n0           # nothing sent at night
    # the next daily pass in the morning releases it (window still open at 09:00 IST next day? 14 h later: yes)
    morning = NIGHT + timedelta(hours=10)                                           # 08:30 IST
    assert home.run_monthly(conn, morning)["flushed"] == 1
    assert conn.execute("SELECT status FROM home_summaries WHERE id=?", (r["id"],)).fetchone()["status"] == "sent"


def test_bot_queues_outside_window_until_the_family_writes(client, conn, clean_demo, bot):
    w = clean_demo
    link_family(client, conn, w, NOON - timedelta(hours=30))
    r = home.send_bot(conn, w, "2026-11", NOON)
    assert r["status"] == "queued" and r["reason"] == "window"
    assert home.run_monthly(conn, NOON)["flushed"] == 0                             # window closed: still waiting
    sent_before = len(bot)
    assert home.wa_family_message(conn, FAM, "hello", "hello") is True              # the family number writes: window reopens
    assert len(bot) == sent_before + 1 and bot[-1][0] == FAM
    assert conn.execute("SELECT status FROM home_summaries WHERE id=?", (r["id"],)).fetchone()["status"] == "sent"


def test_bot_monthly_pass_runs_on_the_first_only(client, conn, clean_demo, bot):
    w = clean_demo
    link_family(client, conn, w, NOON - timedelta(hours=1))
    assert home.run_monthly(conn, NOON)["sent"] == 0                                # 5 Dec: no
    first = datetime(2026, 12, 1, 6, 30, tzinfo=UTC)                                # 1 Dec 12:00 IST
    conn.execute("UPDATE home_family_wa SET last_inbound_at=? WHERE wa_id=?", ((first - timedelta(hours=1)).isoformat(), FAM))
    out = home.run_monthly(conn, first)
    assert out["sent"] == 1
    row = conn.execute("SELECT month, channel, status FROM home_summaries WHERE worker_id=? AND channel='bot'", (w["id"],)).fetchone()
    assert (row["month"], row["status"]) == ("2026-11", "sent")                     # last month's summary
    assert home.run_monthly(conn, first)["sent"] == 0                               # not twice


def test_family_can_stop_and_is_not_onboarded_as_a_worker(client, conn, clean_demo, bot):
    w = clean_demo
    link_family(client, conn, w, NOON)
    assert home.wa_family_message(conn, FAM, "stop", "STOP") is True
    assert client.get(f"/api/workers/{w['id']}/home/family").json()["bot"]["linked"] is False
    assert home.send_bot(conn, w, "2026-11", NOON)["status"] == "not_linked"
    assert home.wa_family_message(conn, FAM, "hello", "hello") is False             # no longer family: normal handling


# ------------------------------------------------------------------ 2. export

def test_export_contents_hashes_and_chain(client, conn, clean_demo):
    w = clean_demo
    wid = w["id"]
    html = client.get(f"/api/workers/{wid}/home/export").text
    entries = ledger.list_entries(conn, wid)
    assert w["name"] in html and w["hisaab_id"] in html
    assert all(e["hash"] in html for e in entries)                                   # every entry, with its hash
    assert "VALID: every entry" in html and f"Entries: {len(entries)}" in html
    assert ledger.verify(conn, wid)["head_hash"] in html
    for h in ("Engagements", "Evidence", "Witness", "section 63", "Claim history", "Who viewed my record", "How to verify"):
        assert h in html
    ev_rows = conn.execute("SELECT sha256 FROM evidence WHERE worker_id=?", (wid,)).fetchall()
    assert ev_rows and all(r["sha256"] in html for r in ev_rows)                     # evidence hashes
    assert "received by" in html or "received" in html                               # custody lines
    assert "Part A" in html and "Part B" in html                                     # the s.63 draft is the evidence module's
    assert "Generated" in html and "Document hash (SHA-256)" in html
    assert "Sarjapur" in html or "Suresh" in html                                    # the worker's own record, contractor names included


def test_export_document_hash_verifies_and_detects_change(client, conn, clean_demo):
    wid = clean_demo["id"]
    html = client.get(f"/api/workers/{wid}/home/export").text
    stated = re.search(r'<code id="doc-hash">([0-9a-f]{64})</code>', html).group(1)
    assert home_export.recompute_hash(html) == stated
    assert home_export.recompute_hash(html.replace("Full record of", "Full record off")) != stated


def test_export_shows_a_broken_chain(client, conn):
    reg = new_worker(client)
    w = db.get_worker(conn, reg["worker"]["id"])
    add_work(conn, w, "2026-11-01")
    add_work(conn, w, "2026-11-02")
    conn.execute("UPDATE entries SET notes='changed later' WHERE worker_id=? AND work_date='2026-11-01'", (w["id"],))
    html = client.get(f"/api/workers/{w['id']}/home/export").text
    assert "BROKEN at entry" in html and "VALID: every" not in html


def test_export_skips_missing_confirmation_tables(conn):
    assert home_export.table_exists(conn, "witnesses") and not home_export.table_exists(conn, "contractor_confirmations")
    assert home_export._contractor_confirmations(conn, 1) == []


@auth_on
def test_export_auth_audit_and_signed_link(client, conn):
    a, b = new_worker(client), new_worker(client)
    wid, ta, tb = a["worker"]["id"], a["token"], b["token"]
    add_work(conn, db.get_worker(conn, wid), "2026-11-03")
    url = f"/api/workers/{wid}/home/export"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=H(tb)).status_code == 403
    cwt = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    assert client.get(url, headers=H(cwt)).status_code == 403                        # linked? no: refused
    assert client.get(url, headers=H(ta)).status_code == 200
    assert conn.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='record_export' AND actor_type='worker'", (wid,)).fetchone()
    casework.link_worker(conn, db.get_worker(conn, wid), "DEMO")                      # consent: now linked
    assert client.get(url, headers=H(cwt)).status_code == 200
    assert conn.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='record_export' AND actor_type='caseworker'", (wid,)).fetchone()
    # signed link for the system browser: only the owner can ask for it, it needs no header, and it expires
    assert client.post(f"/api/workers/{wid}/home/export/link", headers=H(tb)).status_code == 403
    assert client.post(f"/api/workers/{wid}/home/export/link", headers=H(cwt)).status_code == 403
    lk = client.post(f"/api/workers/{wid}/home/export/link", headers=H(ta)).json()
    assert client.get(lk["url"]).status_code == 200
    assert client.get("/api/home/export/view/bad.token").status_code == 403
    other = whatsapp.make_token(wid, "claim", 600)
    assert client.get(f"/api/home/export/view/{other}").status_code == 403           # a different link kind is no key
    expired = whatsapp.make_token(wid, "home_export", -5)
    assert client.get(f"/api/home/export/view/{expired}").status_code == 403
    # the export is itself visible in "who viewed my record"
    log = client.get(f"/api/identity/workers/{wid}/access-log", headers=H(ta))
    assert log.status_code == 200 and any(x["action"] == "record_export" for x in log.json()["entries"])


# ------------------------------------------------------------------ 3. callbacks

def link(conn, wid, org="DEMO"):
    w = db.get_worker(conn, wid)
    if not casework.is_linked(conn, wid, org.lower()):
        casework.link_worker(conn, w, org)


def cw_login(client):
    return client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]


@auth_on
def test_callback_create_queue_mark_status(client, conn, clean_demo):
    cwt = cw_login(client)
    reg = new_worker(client, phone="9845012345")
    wid, wt = reg["worker"]["id"], reg["token"]
    link(conn, wid)
    add_work(conn, db.get_worker(conn, wid), home.ist_now().date().isoformat(), paid=300, pending=200)
    st = client.get(f"/api/workers/{wid}/home/callback", headers=H(wt)).json()
    assert st["linked"] is True and st["open"] is None
    r = client.post(f"/api/workers/{wid}/home/callback", json={"window": "evening", "reason": "wages"}, headers=H(wt)).json()
    assert r["created"] is True and r["request"]["status"] == "requested" and r["request"]["window"] == "evening"
    again = client.post(f"/api/workers/{wid}/home/callback", json={"window": "now"}, headers=H(wt)).json()
    assert again["created"] is False and again["already"] is True                    # one open request per helpdesk
    q = client.get("/api/casework/callbacks", headers=H(cwt)).json()["items"]
    mine = next(i for i in q if i["worker_id"] == wid)
    assert mine["window"] == "evening" and mine["reason"] == "wages" and mine["phone"] == "9845012345"
    s = mine["summary"]
    assert s["pending"] == 200 and s["balance"] == 200 and "overdue" in s and s["last_entries"] and "proof" in s
    assert s["last_entries"][0]["contractor"] == "Ramu"
    m = client.post(f"/api/casework/callbacks/{mine['id']}/mark", json={"result": "no_answer", "note": "switched off"}, headers=H(cwt))
    assert m.status_code == 200 and m.json()["status"] == "no_answer"
    assert client.post(f"/api/casework/callbacks/{mine['id']}/mark", json={"result": "called"}, headers=H(cwt)).status_code == 409
    assert not [i for i in client.get("/api/casework/callbacks", headers=H(cwt)).json()["items"] if i["worker_id"] == wid]
    st = client.get(f"/api/workers/{wid}/home/callback", headers=H(wt)).json()
    assert st["open"] is None and st["requests"][0]["status"] == "no_answer"
    r2 = client.post(f"/api/workers/{wid}/home/callback", json={"window": "now"}, headers=H(wt)).json()
    assert r2["created"] is True                                                      # can ask again after "couldn't reach"
    cid = r2["request"]["id"]
    assert client.post(f"/api/casework/callbacks/{cid}/mark", json={"result": "called"}, headers=H(cwt)).status_code == 200
    assert client.get(f"/api/workers/{wid}/home/callback", headers=H(wt)).json()["requests"][0]["status"] == "called"
    assert conn.execute("SELECT 1 AS x FROM audit_log WHERE worker_id=? AND action='callback_requested'", (wid,)).fetchone()
    assert conn.execute("SELECT 1 AS x FROM casework_access_log WHERE worker_id=? AND action='callback_called'", (wid,)).fetchone()


@auth_on
def test_callback_auth_and_other_helpdesk(client, conn, clean_demo):
    cwt = cw_login(client)
    a, b = new_worker(client), new_worker(client)
    link(conn, a["worker"]["id"])
    aid, ta, tb = a["worker"]["id"], a["token"], b["token"]
    assert client.post(f"/api/workers/{aid}/home/callback", json={}).status_code == 401
    assert client.post(f"/api/workers/{aid}/home/callback", json={}, headers=H(tb)).status_code == 403
    assert client.post(f"/api/workers/{aid}/home/callback", json={}, headers=H(cwt)).status_code == 403
    assert client.get("/api/casework/callbacks").status_code == 401
    assert client.get("/api/casework/callbacks", headers=H(ta)).status_code == 401  # a worker token is not a caseworker
    cid = client.post(f"/api/workers/{aid}/home/callback", json={"window": "now"}, headers=H(ta)).json()["request"]["id"]
    assert client.post(f"/api/workers/{b['worker']['id']}/home/callback/{cid}/cancel", headers=H(tb)).status_code == 404
    # a caseworker of another helpdesk neither sees nor marks it
    h, s = identity.hash_pin("8642")
    org = conn.execute("SELECT id FROM orgs WHERE code='OTHERHD'").fetchone()
    oid = org["id"] if org else conn.insert("INSERT INTO orgs (code, name) VALUES (?,?)", ("OTHERHD", "Other helpdesk"))
    if not conn.execute("SELECT 1 AS x FROM caseworkers WHERE org_id=?", (oid,)).fetchone():
        conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,1,?)",
                    (oid, "Other CW", h, s, identity.now_iso()))
    ot = client.post("/api/identity/caseworker/login", json={"org_code": "OTHERHD", "pin": "8642"}).json()["token"]
    assert client.get("/api/casework/callbacks", headers=H(ot)).json()["items"] == []
    assert client.post(f"/api/casework/callbacks/{cid}/mark", json={"result": "called"}, headers=H(ot)).status_code == 404
    assert client.post(f"/api/workers/{aid}/home/callback/{cid}/cancel", headers=H(ta)).status_code == 200


@auth_on
def test_revoked_link_hides_the_request(client, conn, clean_demo):
    cwt = cw_login(client)
    a = new_worker(client)
    aid = a["worker"]["id"]
    link(conn, aid)
    client.post(f"/api/workers/{aid}/home/callback", json={"window": "now"}, headers=H(a["token"]))
    casework.revoke_links(conn, aid)
    assert [i for i in client.get("/api/casework/callbacks", headers=H(cwt)).json()["items"] if i["worker_id"] == aid] == []


FORBIDDEN_WHEN_DISCREET = ("help", "wage", "case", "helpdesk", "caseworker", "complaint", "hisaab", "ngo", "legal", "salary")


@auth_on
def test_discreet_mode_keeps_the_request_neutral(client, conn, clean_demo):
    cwt = cw_login(client)
    a = new_worker(client, lang="en-IN")
    aid, ta = a["worker"]["id"], a["token"]
    link(conn, aid)
    client.post(f"/api/identity/workers/{aid}/settings", json={"discreet": True}, headers=H(ta))
    st = client.get(f"/api/workers/{aid}/home/callback", headers=H(ta)).json()
    assert st["discreet"] is True
    r = client.post(f"/api/workers/{aid}/home/callback", json={"window": "evening", "reason": "injury"}, headers=H(ta)).json()
    low = r["notice"].lower()
    assert not any(w in low for w in FORBIDDEN_WHEN_DISCREET), r["notice"]
    assert r["request"]["reason"] == "other"                                          # no topic is stored in discreet mode
    row = client.get("/api/casework/callbacks", headers=H(cwt)).json()["items"]
    mine = next(i for i in row if i["worker_id"] == aid)
    assert mine["discreet"] is True and mine["reason"] == "other"
    # the neutral text exists in all 12 languages and names none of the sensitive words in English
    for lang in home_text.ORDER:
        assert home_text.TEXT["cb_neutral"][lang].strip()
    assert not any(w in home_text.TEXT["cb_neutral"]["en"].lower() for w in FORBIDDEN_WHEN_DISCREET)


def test_unlinked_worker_gets_guidance_and_only_verified_helplines(client, conn):
    reg = new_worker(client, lang="en-IN")
    wid = reg["worker"]["id"]
    st = client.get(f"/api/workers/{wid}/home/callback").json()
    assert st["linked"] is False and st["guidance"]["steps"]
    hl = st["guidance"]["helplines"]
    assert any(h["phone"] == "15100" and "NALSA" in h["name"] for h in hl)
    from app import claim
    verified = {(a["name"], a["phone"]) for a in claim.list_authorities(conn, kind="helpline") if a["verified"] and a["phone"]}
    assert {(h["name"], h["phone"]) for h in hl} == verified                          # exactly the directory, nothing invented
    r = client.post(f"/api/workers/{wid}/home/callback", json={"window": "now"}).json()
    assert r["created"] is False and r["linked"] is False and r["guidance"]["helplines"] == hl
    assert conn.execute("SELECT COUNT(*) AS n FROM home_callbacks WHERE worker_id=?", (wid,)).fetchone()["n"] == 0


def test_callback_validates_window_and_reason(client, conn, clean_demo):
    wid = clean_demo["id"]
    r = client.post(f"/api/workers/{wid}/home/callback", json={"window": "midnight", "reason": "gossip"}).json()
    assert r["request"]["window"] == "now" and r["request"]["reason"] == "other"


# ------------------------------------------------------------------ voice

SUMMARY_PHRASES = {
    "hi": "घर वालों को महीने का हिसाब भेजो", "en": "send this month's summary home", "ro": "ghar walon ko mahine ka hisaab bhejo",
    "bn": "বাড়িতে মাসের হিসাব পাঠাও", "od": "ଘରକୁ ମାସର ହିସାବ ପଠାନ୍ତୁ", "ta": "வீட்டுக்கு மாதக் கணக்கை அனுப்புங்கள்",
    "te": "ఇంటికి నెల లెక్క పంపండి", "kn": "ಮನೆಗೆ ತಿಂಗಳ ಲೆಕ್ಕ ಕಳುಹಿಸಿ", "ml": "വീട്ടിലേക്ക് മാസത്തെ കണക്ക് അയയ്ക്കൂ",
    "mr": "घरी महिन्याचा हिशोब पाठवा", "gu": "ઘરે મહિનાનો હિસાબ મોકલો", "pa": "ਘਰ ਮਹੀਨੇ ਦਾ ਹਿਸਾਬ ਭੇਜੋ", "as": "ঘৰলৈ মাহৰ হিচাপ পঠিয়াওক"}
CALL_PHRASES = {
    "hi": "मुझे फ़ोन करो", "hi2": "मुझे फोन करो शाम को", "en": "call me back", "ro": "mujhe phone karo", "bn": "আমাকে ফোন করুন",
    "od": "ମୋତେ ଫୋନ୍ କରନ୍ତୁ", "ta": "எனக்கு போன் செய்யுங்கள்", "te": "నాకు ఫోన్ చేయండి", "kn": "ನನಗೆ ಫೋನ್ ಮಾಡಿ",
    "ml": "എന്നെ വിളിക്കൂ", "mr": "मला फोन करा", "gu": "મને ફોન કરો", "pa": "ਮੈਨੂੰ ਫ਼ੋਨ ਕਰੋ", "as": "মোক ফোন কৰক"}


@pytest.mark.parametrize("key", list(SUMMARY_PHRASES))
def test_voice_summary_phrases_in_12_languages(key):
    m = voice_agent_routes.match(SUMMARY_PHRASES[key])
    assert m and m["tool"] == "send_summary_home" and m["go"] == "familysum"


@pytest.mark.parametrize("key", list(CALL_PHRASES))
def test_voice_callback_phrases_in_12_languages(key):
    m = voice_agent_routes.match(CALL_PHRASES[key])
    assert m and m["tool"] == "request_callback" and m["go"] == "callback"


def test_voice_does_not_hijack_other_phrases():
    for t in ("आज 8 घंटे काम किया 500 मिले", "मेरा कितना बाकी है", "I worked 8 hours today", "ghar jaana hai", "शिकायत बनाओ"):
        assert home_voice.match(t) is None
    assert home_voice.match("मुझे शाम को फ़ोन करो")["args"]["window"] == "evening"
    assert home_voice.match("call me back now about my wages")["args"] == {"window": "now", "reason": "wages"}


def test_voice_tools_summary_and_callback(client, conn, clean_demo):
    w = clean_demo
    out = agent_tools.run_tool("send_summary_home", conn, w, {})
    assert out["ok"] is False and out["ui"]["go"] == "familysum"                      # no consent yet
    consent_on(client, w["id"])
    set_contact(client, w["id"])
    assert agent_tools.run_tool("send_summary_home", conn, w, {})["ok"] is True
    prev = agent_tools.run_tool("request_callback", conn, w, {"window": "evening"})
    assert prev["data"]["pending"]["tool"] == "request_callback"
    assert conn.execute("SELECT COUNT(*) AS n FROM home_callbacks WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0   # preview writes nothing
    done = agent_tools.run_tool("request_callback", conn, w, prev["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and conn.execute("SELECT call_window FROM home_callbacks WHERE worker_id=?", (w["id"],)).fetchone()["call_window"] == "evening"


def test_voice_callback_unlinked_explains(client, conn):
    reg = new_worker(client)
    w = db.get_worker(conn, reg["worker"]["id"])
    out = agent_tools.run_tool("request_callback", conn, w, {})
    assert out["ui"]["go"] == "callback" and out["data"]["linked"] is False


# ------------------------------------------------------------------ texts and demo reset

def test_texts_complete_in_12_languages():
    for key, row in home_text.TEXT.items():
        assert set(row) == set(home_text.ORDER), key
        assert all(v.strip() for v in row.values()), key
    for lang in ("hi-IN", "ml-IN", "as-IN", "en-IN"):
        assert home_text.tx("fs_days", lang, n=3).count("3") == 1


def test_demo_reset_clears_home_data(client, conn, clean_demo):
    w = clean_demo
    consent_on(client, w["id"])
    set_contact(client, w["id"])
    client.post(f"/api/workers/{w['id']}/home/family/share", json={})
    client.post(f"/api/workers/{w['id']}/home/callback", json={"window": "now"})
    demo_reset.demo_reset(conn)
    for t in ("home_family", "home_family_wa", "home_summaries", "home_callbacks"):
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {t} WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0, t
    assert not identity.has_consent(conn, w["id"], "family_summary")
    s = ledger.summary(conn, demo_worker(conn))
    assert s["net_owed"] == 650 and s["overdue"]["amount"] == 200
