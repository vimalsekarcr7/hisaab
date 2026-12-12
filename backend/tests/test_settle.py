"""settle: demand letter + contractor confirmation link. Sarvam is never called (no key; nothing here uses it)."""
import itertools
import json
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import pytest

from app import agent_tools, db, demo_reset, engagements, identity, ledger, proof, settle, settle_text, settle_voice, voice_agent
from app.settle_text import LC

auth_on = pytest.mark.auth
_n = itertools.count(1)
UA = "Mozilla/5.0 (test phone)"


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def new_worker(client, lang="en-IN", name=None):
    return client.post("/api/workers", json={"name": name or f"Settle Tester {next(_n)}", "language": lang,
                                             "city": "Bengaluru"}).json()


def days(n):
    return [(date.today() - timedelta(days=i)).isoformat() for i in range(10, 10 + n)]


def worker_with_dues(client, conn, lang="en-IN", n=5, paid=600, pending=200, rate=None, phone=None, name=None):
    """A worker with n work days at contractor 'Ravi Kumar' (earned paid+pending a day) -> (worker, engagement)."""
    w = new_worker(client, lang, name)
    for d in days(n):
        r = client.post("/api/entries", json={"worker_id": w["id"], "work_date": d, "hours": 8, "amount_paid": paid,
                                              "amount_pending": pending, "contractor": "Ravi Kumar", "site": "Hebbal"})
        assert r.status_code == 200, r.text
    eng = engagements.list_for(conn, w["id"])[0]
    upd = {}
    if rate:
        upd["wage_rate"] = rate
    if phone:
        upd["contractor_phone"] = phone
    if upd:
        proof.update_identity(conn, db.get_worker(conn, w["id"]), eng["id"], upd)
    return db.get_worker(conn, w["id"]), engagements.get(conn, w["id"], eng["id"])


def make_letter(client, eid, **body):
    r = client.post(f"/api/settle/engagements/{eid}/letter", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def token_of(letter):
    return letter["link"]["url"].split("t=")[1]


def respond(client, token, verdict="correct", **kw):
    return client.post(f"/api/contractor/{token}/respond", json={"verdict": verdict, **kw}, headers={"user-agent": UA})


def summary_item(client, wid, eid):
    s = client.get(f"/api/workers/{wid}/summary").json()
    return next(i for i in s["engagements"] if i["id"] == eid)


# ------------------------------------------------------------------ texts

def test_text_tables_have_all_12_languages_and_same_placeholders():
    ph = lambda s: sorted(re.findall(r"\{(\w+)\}", s))  # noqa: E731
    for key, table in settle_text.TEXT.items():
        assert set(table) == set(LC), key
        base = ph(table["en-IN"])
        for lang in LC:
            assert table[lang].strip(), (key, lang)
            assert ph(table[lang]) == base, (key, lang)


# ------------------------------------------------------------------ the letter

def test_letter_numbers_equal_the_ledger_including_overdue(client, conn):
    w, eng = worker_with_dues(client, conn, rate=700)
    letter = make_letter(client, eng["id"])
    item = summary_item(client, w["id"], eng["id"])
    n = letter["numbers"]
    assert n["days"] == item["balance"]["days"] == 5
    assert n["earned"] == item["balance"]["earned"] == 4000
    assert n["paid"] == item["balance"]["paid"] == 3000
    assert n["pending"] == item["balance"]["owed"] == 1000
    assert n["overdue"] == item["overdue"]["amount"] and n["overdue"] > 0
    assert n["overdue_since"] == item["overdue"]["claim_arises"]
    txt = letter["text"]
    for s in ("Ravi Kumar", "Hebbal", "5 days", "₹4,000", "₹3,000", "₹1,000", "₹700 per day", f"₹{settle._inr_group(int(n['overdue']))} should have been paid"):
        assert s in txt, s
    assert letter["amount"] == 1000 and letter["overdue"] == n["overdue"]
    # polite and firm, no threat; the legal line is general; the record is said to be hash-locked
    assert "Code on Wages, 2019" in txt and "hash-locked" in txt and "labour authority" in txt
    assert "police" not in txt.lower() and "jail" not in txt.lower() and "court" not in txt.lower()
    # nothing invented: when no rate is agreed the rate line is absent
    w2, eng2 = worker_with_dues(client, conn)
    assert "per day" not in make_letter(client, eng2["id"])["text"]


def test_overdue_is_never_more_than_pending_and_matches_demo(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    worker = db.get_worker(conn, dw["id"])
    s = ledger.summary(conn, worker)
    assert s["net_owed"] == 650 and s["overdue"]["amount"] == 200
    total_pending = total_overdue = 0
    for e in engagements.list_for(conn, dw["id"]):
        n = settle.numbers(conn, worker, e)
        item = engagements.item_for(engagements.snapshot(conn, worker), e["id"])
        assert n["pending"] == max(0, item["balance"]["owed"]) and n["overdue"] <= n["pending"]
        total_pending += n["pending"]
        total_overdue += n["overdue"]
    assert total_pending == 650 and total_overdue == 200


@pytest.mark.parametrize("lang", LC)
def test_letter_in_every_language(client, conn, lang):
    w, eng = worker_with_dues(client, conn, lang=lang, rate=700)
    letter = make_letter(client, eng["id"], lang=lang)
    assert letter["lang"] == lang
    txt = letter["text"]
    for s in ("Ravi Kumar", "Hebbal", "₹1,000", "₹3,000", w["name"]):
        assert s in txt, (lang, s)
    assert letter["link"]["url"] in txt and "{" not in txt


def test_language_selection_default_and_choices(client, conn):
    w, eng = worker_with_dues(client, conn, lang="ta-IN")
    st = client.get(f"/api/settle/engagements/{eng['id']}").json()
    assert st["letter_langs"][0] == "ta-IN" and "hi-IN" in st["letter_langs"] and "en-IN" in st["letter_langs"]
    assert len(set(st["letter_langs"])) == len(st["letter_langs"])
    assert make_letter(client, eng["id"])["lang"] == "ta-IN"                      # default: the worker's language
    assert make_letter(client, eng["id"], lang="hi-IN")["lang"] == "hi-IN"        # worker picks Hindi
    assert make_letter(client, eng["id"], lang="xx-YY")["lang"] == "ta-IN"        # unknown -> worker's language
    hi = make_letter(client, eng["id"], lang="hi-IN")["text"]
    assert "आदरणीय" in hi and "₹1,000" in hi


def test_pay_by_defaults_to_seven_days_and_is_clamped(client, conn):
    w, eng = worker_with_dues(client, conn)
    a = make_letter(client, eng["id"])
    assert a["pay_days"] == 7
    assert a["pay_by"] == (settle.today_ist() + timedelta(days=7)).isoformat()
    assert make_letter(client, eng["id"], pay_days=3)["pay_days"] == 3
    assert make_letter(client, eng["id"], pay_days=900)["pay_days"] == settle.MAX_PAY_DAYS
    assert make_letter(client, eng["id"], pay_days=0)["pay_days"] == 1


def test_cc_principal_employer_and_nothing_pending(client, conn):
    w, eng = worker_with_dues(client, conn)
    proof.update_identity(conn, w, eng["id"], {"principal_employer": "Nirmaan Homes Pvt Ltd"})
    assert "Copy to (principal employer): Nirmaan Homes Pvt Ltd" in make_letter(client, eng["id"])["text"]
    w2, eng2 = worker_with_dues(client, conn, paid=800, pending=0)
    r = client.post(f"/api/settle/engagements/{eng2['id']}/letter", json={})
    assert r.status_code == 422
    assert client.post("/api/settle/engagements/99999999/letter", json={}).status_code == 404


def test_share_goes_through_the_workers_own_whatsapp(client, conn):
    w, eng = worker_with_dues(client, conn, phone="9845012345")
    letter = make_letter(client, eng["id"])
    assert letter["wa_url"] == "https://wa.me/919845012345?text=" + quote(letter["text"])
    w2, eng2 = worker_with_dues(client, conn)
    assert make_letter(client, eng2["id"])["wa_url"].startswith("https://wa.me/?text=")   # worker picks the chat
    # no code path posts to WhatsApp from the server
    import app.settle as s
    src = open(s.__file__).read() + open(s.__file__.replace("settle.py", "routes/settle.py")).read()
    assert not re.search(r"^\s*(import|from)\s+(httpx|requests|urllib\.request|\.*whatsapp)", src, re.M)
    r = client.get(f"/api/settle/letters/{letter['id']}/print")
    assert r.status_code == 200 and "Ravi Kumar" in r.text and "window.print()" in r.text


# ------------------------------------------------------------------ "I sent it" -> chain note

def test_sent_writes_a_hash_chained_note_once(client, conn):
    w, eng = worker_with_dues(client, conn)
    letter = make_letter(client, eng["id"])
    before = ledger.verify(conn, w["id"])["entries"]
    r = client.post(f"/api/settle/letters/{letter['id']}/sent")
    assert r.status_code == 200 and r.json()["entry_id"]
    e = conn.execute("SELECT * FROM entries WHERE id=?", (r.json()["entry_id"],)).fetchone()
    today = settle.today_ist().isoformat()
    assert e["entry_type"] == "note" and e["notes"] == f"Demand letter sent on {today}" and e["engagement_id"] == eng["id"]
    meta = json.loads(e["meta"])["settle"]
    assert meta["kind"] == "demand_sent" and meta["letter_hash"] == letter["text_hash"] and meta["amount"] == 1000
    v = ledger.verify(conn, w["id"])
    assert v["valid"] and v["entries"] == before + 1
    again = client.post(f"/api/settle/letters/{letter['id']}/sent").json()
    assert again["entry_id"] == r.json()["entry_id"] and ledger.verify(conn, w["id"])["entries"] == before + 1
    # the money numbers do not move because of a note
    assert summary_item(client, w["id"], eng["id"])["balance"]["owed"] == 1000


# ------------------------------------------------------------------ link: signature, expiry, revoke, rate limit

def test_link_signature_expiry_and_revoke(client, conn):
    w, eng = worker_with_dues(client, conn)
    letter = make_letter(client, eng["id"])
    token = token_of(letter)
    tid, exp, sig = token.split(".")
    ok = client.get(f"/api/contractor/{token}")
    assert ok.status_code == 200 and ok.json()["state"] == "ask"
    # expiry is 14 days from creation
    created = datetime.fromisoformat(letter["link"]["created_at"])
    assert datetime.fromisoformat(letter["link"]["expires_at"]) - created == timedelta(days=14)
    assert abs(int(exp) - datetime.fromisoformat(letter["link"]["expires_at"]).timestamp()) < 2
    # tampering: wrong signature, moved expiry, other id, junk -> 404
    bad_sig = sig[:-1] + ("0" if sig[-1] != "0" else "1")
    for bad in (f"{tid}.{exp}.{bad_sig}", f"{tid}.{int(exp) + 86400}.{sig}", f"{tid[::-1]}.{exp}.{sig}", "x.y.z", "abc"):
        assert client.get(f"/api/contractor/{bad}").status_code == 404, bad
        assert respond(client, bad).status_code == 404
    # expired in the database -> no data, answers are refused
    conn.execute("UPDATE settle_links SET expires_at=? WHERE id=?",
                 ((datetime.now(timezone.utc) - timedelta(seconds=5)).replace(microsecond=0).isoformat(), letter["link"]["id"]))
    gone = client.get(f"/api/contractor/{token}").json()
    assert gone == {"state": "expired", "lang": "en-IN"}
    assert respond(client, token).status_code == 410
    # a fresh letter makes a new link; the worker can revoke it
    l2 = make_letter(client, eng["id"])
    t2 = token_of(l2)
    assert t2 != token and client.get(f"/api/contractor/{t2}").json()["state"] == "ask"
    rv = client.post(f"/api/settle/links/{l2['link']['id']}/revoke")
    assert rv.status_code == 200 and rv.json()["state"] == "revoked"
    assert client.get(f"/api/contractor/{t2}").json() == {"state": "revoked", "lang": "en-IN"}
    assert respond(client, t2).status_code == 410


def test_same_snapshot_reuses_the_live_link_and_a_change_replaces_it(client, conn):
    w, eng = worker_with_dues(client, conn)
    a = make_letter(client, eng["id"])
    b = make_letter(client, eng["id"], pay_days=3)
    assert a["link"]["id"] == b["link"]["id"]
    client.post("/api/entries", json={"worker_id": w["id"], "work_date": date.today().isoformat(), "hours": 8,
                                      "amount_paid": 0, "amount_pending": 800, "contractor": "Ravi Kumar", "site": "Hebbal"})
    c = make_letter(client, eng["id"])
    assert c["link"]["id"] != a["link"]["id"]
    assert client.get(f"/api/contractor/{token_of(a)}").json()["state"] == "revoked"   # old numbers can no longer be answered


@pytest.mark.ratelimit
def test_public_link_is_rate_limited(client, conn, monkeypatch):
    w, eng = worker_with_dues(client, conn)
    token = token_of(make_letter(client, eng["id"]))
    monkeypatch.setenv("RATE_LIMIT_SETTLE_IP", "3")
    codes = [client.get(f"/api/contractor/{token}").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429 and codes[4] == 429
    assert client.get(f"/api/contractor/{token}").json()["error"] == "rate_limited"


# ------------------------------------------------------------------ the public page: neutral summary, no PII

def test_public_page_shows_only_the_neutral_summary(client, conn):
    w, eng = worker_with_dues(client, conn, name="Anand Zorbanov")
    proof.update_identity(conn, w, eng["id"], {"contractor_phone": "9845012345", "contractor_upi_id": "ravi@okbank",
                                               "principal_employer": "Nirmaan Homes Pvt Ltd"})
    letter = make_letter(client, eng["id"])
    info = client.get(f"/api/contractor/{token_of(letter)}").json()
    assert set(info) == {"state", "lang", "expires_at", "summary"}
    s = info["summary"]
    assert set(s) == {"first_name", "site", "from", "to", "days", "paid", "pending"}
    assert s["first_name"] == w["name"].split()[0] and s["site"] == "Hebbal" and s["days"] == 5
    assert s["paid"] == 3000 and s["pending"] == 1000
    blob = json.dumps(info)
    for secret in ("Zorbanov", "Ravi", "9845012345", "ravi@okbank", "Nirmaan", str(w["id"]) + '"'):
        assert secret not in blob, secret
    # the public endpoints never reveal a worker or engagement id
    assert "worker_id" not in blob and "engagement_id" not in blob


# ------------------------------------------------------------------ confirm and dispute

def test_contractor_confirms_everything_is_recorded(client, conn):
    w, eng = worker_with_dues(client, conn)
    letter = make_letter(client, eng["id"])
    token = token_of(letter)
    before = ledger.verify(conn, w["id"])["entries"]
    r = respond(client, token, "correct", name="Ravi Kumar", phone="98450 12345")
    assert r.status_code == 200 and r.json() == {"ok": True, "verdict": "correct"}
    ack = conn.execute("SELECT * FROM settle_acks WHERE worker_id=?", (w["id"],)).fetchone()
    assert ack["verdict"] == "correct" and ack["confirmer_name"] == "Ravi Kumar"
    assert ack["confirmer_phone_masked"] == "XXXXXXXX45" and "9845012345" not in json.dumps(ack, default=str)
    assert re.fullmatch(r"[0-9a-f]{64}", ack["ack_hash"]) and ack["user_agent"] == UA
    assert ack["ip_hash"] and not re.search(r"\d+\.\d+\.\d+\.\d+", ack["ip_hash"]) and ack["created_at"]
    # the note entry is chained and carries the hash
    e = conn.execute("SELECT * FROM entries WHERE id=?", (ack["entry_id"],)).fetchone()
    assert e["entry_type"] == "note" and e["notes"].startswith("Contractor confirmed the entries on ")
    assert json.loads(e["meta"])["settle"]["ack_hash"] == ack["ack_hash"]
    v = ledger.verify(conn, w["id"])
    assert v["valid"] and v["entries"] == before + 1
    # the link is used up
    assert client.get(f"/api/contractor/{token}").json() == {"state": "done", "lang": "en-IN", "verdict": "correct"}
    assert respond(client, token, "disputed").status_code == 409
    # ledger card status + proof meter (strong weight)
    st = client.get(f"/api/settle/engagements/{eng['id']}").json()
    assert st["state"] == "confirmed" and st["ack"]["verdict"] == "correct" and st["ack"]["name"] == "Ravi Kumar"
    card = client.get(f"/api/proof/engagements/{eng['id']}").json()["proof"]
    b = {c["key"]: c for c in card["bonus"]}
    assert b["contractor_ack"]["status"] == "done" and b["contractor_ack"]["points"] == 15 and b["contractor_ack"]["weight"] == 15
    assert b["demand_sent"]["status"] == "missing"
    # the money did not change
    assert summary_item(client, w["id"], eng["id"])["balance"]["owed"] == 1000


def test_contractor_disputes_with_a_reason(client, conn):
    w, eng = worker_with_dues(client, conn)
    token = token_of(make_letter(client, eng["id"]))
    r = respond(client, token, "disputed", reason="Only 4 days, not 5")
    assert r.status_code == 200
    st = client.get(f"/api/settle/engagements/{eng['id']}").json()
    assert st["state"] == "disputed" and st["ack"]["reason"] == "Only 4 days, not 5"
    e = conn.execute("SELECT * FROM entries WHERE id=?", (st["ack"]["entry_id"],)).fetchone()
    assert e["notes"].startswith("Contractor disputed the entries on ") and "Only 4 days" in e["meta"]
    assert ledger.verify(conn, w["id"])["valid"]
    c = {x["key"]: x for x in client.get(f"/api/proof/engagements/{eng['id']}").json()["proof"]["bonus"]}
    assert c["contractor_ack"]["status"] == "partial" and c["contractor_ack"]["points"] == 8   # still evidence of the relationship


def test_confirm_input_is_validated_and_clipped(client, conn):
    w, eng = worker_with_dues(client, conn)
    token = token_of(make_letter(client, eng["id"]))
    assert respond(client, token, "maybe").status_code == 422
    assert client.post(f"/api/contractor/{token}/respond", json={}).status_code == 422
    assert respond(client, token, "disputed", reason="x" * 1000, name="N" * 300).status_code == 200
    a = conn.execute("SELECT reason, confirmer_name FROM settle_acks WHERE worker_id=?", (w["id"],)).fetchone()
    assert len(a["reason"]) == 300 and len(a["confirmer_name"]) == 80


def test_confirm_link_without_a_demand(client, conn):
    w, eng = worker_with_dues(client, conn, phone="9845012345")
    r = client.post(f"/api/settle/engagements/{eng['id']}/confirm-link", json={"lang": "hi-IN"})
    assert r.status_code == 200
    m = r.json()
    assert m["text"].count("http") == 1 and m["link"]["url"] in m["text"] and "₹" not in m["text"]   # no money demand
    assert m["wa_url"].startswith("https://wa.me/919845012345?text=")
    assert respond(client, token_of(m), "correct").status_code == 200


# ------------------------------------------------------------------ proof meter

def test_proof_bonus_checks_and_cap(client, conn):
    w, eng = worker_with_dues(client, conn)
    base = proof.assess(conn, w, eng, "en-IN")
    assert [b["key"] for b in base["bonus"]] == ["contractor_ack", "demand_sent"]
    assert all(b["status"] == "missing" and b["how_to"] and b["label"] for b in base["bonus"])
    assert sum(proof.WEIGHTS.values()) == 100 and settle.BONUS == {"contractor_ack": 15, "demand_sent": 3}
    # the base checks list is unchanged (11 checks); the optional ones sit beside it
    assert len(base["checks"]) == 11 and base["counts"]["missing"] + base["counts"]["done"] + base["counts"]["partial"] == 11
    letter = make_letter(client, eng["id"])
    client.post(f"/api/settle/letters/{letter['id']}/sent")
    after = proof.assess(conn, w, eng, "en-IN")
    assert after["score"] == base["score"] + 3
    respond(client, token_of(letter), "correct")
    final = proof.assess(conn, w, eng, "en-IN")
    assert final["score"] == base["score"] + 18 and final["score"] <= 100
    for lang in LC:                     # labels in every language
        assert all(b["label"] and (b["how_to"] or b["status"] == "done") for b in proof.assess(conn, w, eng, lang)["bonus"])


def test_demo_stays_strong_and_the_bonus_never_exceeds_100(client, conn):
    demo_reset.demo_reset(conn)
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    eng = next(e for e in engagements.list_for(conn, dw["id"]) if e["site_name"] == "Sarjapur site")
    a = proof.assess(conn, dw, eng, "en-IN")
    assert a["score"] == 94 and a["level"] == "strong" and a["counts"] == {"done": 10, "partial": 0, "missing": 1}
    assert [c["key"] for c in a["checks"] if c["status"] != "done"] == ["voice_notes"] and a["top"] == "voice_notes"
    assert all(b["status"] == "missing" for b in a["bonus"])
    # live demo: a confirmed answer would push past 100: the meter caps
    n = settle.numbers(conn, dw, eng)
    if n["pending"] > 0:
        letter = settle.create_letter(conn, dw, eng["id"], "hi-IN", 7, "http://t")
        settle.mark_sent(conn, dw, letter["id"])
        settle.respond(conn, letter["link"]["url"].split("t=")[1], "correct", None, "Suresh", None, "ip", UA)
        b = proof.assess(conn, dw, eng, "en-IN")
        assert b["score"] == 100 and b["level"] == "strong"
    demo_reset.demo_reset(conn)


# ------------------------------------------------------------------ complaint, packet, caseworker

def test_packet_and_complaint_sections(client, conn):
    demo_reset.demo_reset(conn)
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    case = conn.execute("SELECT id FROM cases WHERE worker_id=? ORDER BY id LIMIT 1", (dw["id"],)).fetchone()
    packet_url = f"/api/casework/cases/{case['id']}/packet"
    assert "Contractor's response" not in client.get(packet_url).text           # nothing yet: no section
    eng = next(e for e in engagements.list_for(conn, dw["id"]) if settle.numbers(conn, dw, e)["pending"] > 0)
    letter = make_letter(client, eng["id"])
    client.post(f"/api/settle/letters/{letter['id']}/sent")
    html = client.get(packet_url).text
    assert "Contractor's response" in html and "Demand letter sent" in html and "No reply yet" in html
    respond(client, token_of(letter), "disputed", reason="Two days were not worked", name="Suresh")
    html = client.get(packet_url).text
    assert "Disputed by contractor" in html and "Two days were not worked" in html and "Record hash" in html
    complaint = client.get(f"/api/workers/{dw['id']}/complaint").text
    assert "Disputed by contractor" in complaint
    demo_reset.demo_reset(conn)
    assert "Contractor's response" not in client.get(packet_url).text


@auth_on
def test_caseworker_reads_but_cannot_write(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    owner = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"}).json()["token"]
    cw = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    other = client.post("/api/identity/register", json={"name": "Someone Else", "language": "hi-IN", "city": "Bengaluru",
                                                         "pin": "4321", "over18": True, "consents": {}}).json()["token"]
    eng = next(e for e in engagements.list_for(conn, dw["id"]) if settle.numbers(conn, db.get_worker(conn, dw["id"]), e)["pending"] > 0)
    url = f"/api/settle/engagements/{eng['id']}"
    assert client.get(url).status_code == 401
    r = client.post(url + "/letter", json={}, headers=H(owner))
    assert r.status_code == 200
    letter = r.json()
    token = token_of(letter)
    respond(client, token, "correct", name="Suresh")
    o = client.get(url, headers=H(owner)).json()
    assert o["viewer"] == "owner" and o["state"] == "confirmed"
    c = client.get(url, headers=H(cw))
    assert c.status_code == 200 and c.json()["viewer"] == "caseworker" and c.json()["state"] == "confirmed"
    assert c.json()["ack"]["verdict"] == "correct" and (c.json()["link"] or {}).get("url") is None
    assert client.get(f"/api/settle/workers/{dw['id']}", headers=H(cw)).status_code == 200
    # read-only: a caseworker (or anyone else) cannot make, send or revoke
    assert client.post(url + "/letter", json={}, headers=H(cw)).status_code == 403
    assert client.post(url + "/confirm-link", json={}, headers=H(cw)).status_code == 403
    assert client.post(f"/api/settle/letters/{letter['id']}/sent", headers=H(cw)).status_code == 403
    assert client.post(f"/api/settle/links/{letter['link']['id']}/revoke", headers=H(cw)).status_code == 403
    assert client.get(url, headers=H(other)).status_code == 403
    assert client.post(url + "/letter", json={}, headers=H(other)).status_code == 403
    # a worker's own page needs login; the contractor page does not
    assert client.get(f"/api/contractor/{token}").status_code == 200


# ------------------------------------------------------------------ voice

VOICE_YES = [
    ("सुरेश को पैसे माँगने का पत्र बनाओ", "hi-IN"), ("demand letter for Suresh", "en-IN"), ("make a demand letter for Suresh", "en-IN"),
    ("Suresh ko paise mangne ka patra banao", "hi-IN"), ("সুরেশকে টাকা চাওয়ার চিঠি বানাও", "bn-IN"),
    ("ସୁରେଶଙ୍କୁ ଟଙ୍କା ମାଗିବା ଚିଠି କର", "od-IN"), ("சுரேஷுக்கு பணம் கேட்கும் கடிதம் எழுது", "ta-IN"),
    ("సురేష్‌కు డబ్బు అడిగే లేఖ రాయి", "te-IN"), ("ಸುರೇಶ್‌ಗೆ ಹಣ ಕೇಳುವ ಪತ್ರ ಬರೆ", "kn-IN"),
    ("സുരേഷിന് പണം ആവശ്യപ്പെട്ട് കത്ത് എഴുതൂ", "ml-IN"), ("सुरेशला पैसे मागण्याचे पत्र बनवा", "mr-IN"),
    ("સુરેશને પૈસા માંગવાનો પત્ર બનાવો", "gu-IN"), ("ਸੁਰੇਸ਼ ਨੂੰ ਪੈਸੇ ਮੰਗਣ ਦੀ ਚਿੱਠੀ ਬਣਾਓ", "pa-IN"),
    ("সুৰেশক টকা বিচৰা পত্ৰ বনোৱা", "as-IN"),
]
VOICE_NO = ["शिकायत का पत्र बनाओ", "complaint letter for my pay", "सुरेश का कितना बाकी है?", "मेरा सबूत कितना पक्का है?",
            "आज 8 घंटे काम किया, 400 मिले", "मेरी टीम का हिसाब बताओ", "who is Suresh?", "पत्र", "letter"]


@pytest.mark.parametrize("text,lang", VOICE_YES)
def test_voice_keyword_route(text, lang):
    assert settle_voice.match(text), text


@pytest.mark.parametrize("text", VOICE_NO)
def test_voice_route_does_not_steal(text):
    assert not settle_voice.match(text), text


def test_voice_turn_makes_the_letter_screen_for_suresh(client, conn):
    demo_reset.demo_reset(conn)
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    suresh = [e for e in engagements.list_for(conn, dw["id"]) if e["contractor_name"] == "Suresh Yadav"]
    owed = [e for e in suresh if settle.numbers(conn, dw, e)["pending"] > 0]
    assert owed
    for text, lang in (("सुरेश को पैसे माँगने का पत्र बनाओ", "hi-IN"), ("demand letter for Suresh", "en-IN")):
        r = voice_agent.process(conn, dw, voice_agent.new_state(), text, lang, key_set=False)
        assert r.tool == "make_demand_letter" and r.state == "done", (text, r)
        assert r.ui["go"] == "settle" and r.ui["engagement_id"] in {e["id"] for e in owed} and r.ui["settle_action"] == "letter"
        assert "Suresh Yadav" in r.text
    # with nothing pending the voice says so and opens nothing
    w, eng = worker_with_dues(client, conn, paid=800, pending=0)
    r = voice_agent.process(conn, w, voice_agent.new_state(), "demand letter for Ravi", "en-IN", key_set=False)
    assert r.tool == "make_demand_letter" and not r.ui.get("go")
    # the tool is registered for the LLM route too
    assert "make_demand_letter" in {s["function"]["name"] for s in agent_tools.tool_specs()}


# ------------------------------------------------------------------ demo reset and invariants

def test_demo_reset_clears_settle_rows_for_the_demo_worker_only(client, conn):
    demo_reset.demo_reset(conn)
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    for t_ in ("demand_letters", "settle_links", "settle_acks"):   # the demo seed creates none: the demo shows it live
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {t_} WHERE worker_id=?", (dw["id"],)).fetchone()["n"] == 0
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=? AND entry_type='note'", (dw["id"],)).fetchone()["n"] == 0
    real, reng = worker_with_dues(client, conn)
    rl = make_letter(client, reng["id"])
    respond(client, token_of(rl), "correct")
    eng = next(e for e in engagements.list_for(conn, dw["id"]) if settle.numbers(conn, dw, e)["pending"] > 0)
    dl = make_letter(client, eng["id"])
    client.post(f"/api/settle/letters/{dl['id']}/sent")
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (dw["id"],)).fetchone()["n"] == 13
    demo_reset.demo_reset(conn)
    for t_ in ("demand_letters", "settle_links", "settle_acks"):
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {t_} WHERE worker_id=?", (dw["id"],)).fetchone()["n"] == 0
        assert conn.execute(f"SELECT COUNT(*) AS n FROM {t_} WHERE worker_id=?", (real["id"],)).fetchone()["n"] >= 1
    s = ledger.summary(conn, dw)
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (dw["id"],)).fetchone()["n"] == 12
    assert s["net_owed"] == 650 and s["overdue"]["amount"] == 200 and s["chain_valid"]
    assert ledger.verify(conn, real["id"])["valid"]
    # the old demo link no longer exists
    assert client.get(f"/api/contractor/{token_of(dl)}").status_code == 404


def test_demo_flag_and_verified_lines_unchanged(client, conn):
    """The demo's Rs 275 under-minimum flag and its verified demo line are untouched by the settle tables."""
    demo_reset.demo_reset(conn)
    ex = client.post("/api/extract", json={"worker_id": 1, "transcript": "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी",
                                           "language": "hi-IN"}).json()
    assert ex["draft"]["hours"] == 10 and ex["draft"]["amount_paid"] == 400 and ex["draft"]["amount_pending"] == 300
    assert ex["wage_check"]["shortfall"] == 275 and ex["wage_check"]["min_daily_wage"] == 650
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    s = ledger.summary(conn, dw)
    assert s["days_worked"] == 12 and s["chain_valid"] and s["net_owed"] == 650
