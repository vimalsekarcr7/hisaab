"""Who is my contractor? identity card + evidence-strength meter, voice tools, printed section, demo state."""
import itertools

import pytest

from app import agent_tools, db, demo_reset, engagements, evidence, identity, ledger, proof, voice_agent
from app import voice_agent_routes as vroutes
from app import proof_text
from app.proof_voice import digits_in

auth_on = pytest.mark.auth
_n = itertools.count(1)
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def H(tok):
    return {"Authorization": f"Bearer {tok}"}


def new_worker(client, lang="en-IN"):
    return client.post("/api/workers", json={"name": f"Proof Tester {next(_n)}", "language": lang,
                                             "city": "Bengaluru"}).json()


def day_entry(client, wid, day, **kw):
    body = {"worker_id": wid, "work_date": day, "hours": 8, "amount_paid": 600, "contractor": "Ravi",
            "site": "Hebbal", **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def days(n):
    from datetime import date, timedelta
    return [(date.today() - timedelta(days=i + 1)).isoformat() for i in range(n)]


def first_eng(conn, wid):
    return engagements.list_for(conn, wid)[0]


def checks(card):
    return {c["key"]: c for c in card["proof"]["checks"]}


def get_card(client, eid, **kw):
    r = client.get(f"/api/proof/engagements/{eid}", **kw)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ scoring

def test_weights_sum_to_100_and_levels():
    assert sum(proof.WEIGHTS.values()) == 100
    assert [proof._level(s) for s in (0, 44, 45, 74, 75, 100)] == ["weak", "weak", "fair", "fair", "strong", "strong"]


def test_empty_engagement_scores_zero(client, conn):
    w = new_worker(client)
    eng = engagements.create(conn, w["id"], {"contractor_name": None, "site_name": None})
    c = get_card(client, eng["id"])
    assert c["proof"]["score"] == 0 and c["proof"]["level"] == "weak"
    assert all(x["status"] == "missing" for x in c["proof"]["checks"])
    assert c["proof"]["top"] == "diary_days"            # largest missing weight (15); ties go to the earlier check
    assert c["proof"]["checks"][0]["how_to"] and c["proof"]["checks"][0]["weight"] == 15


def test_partial_engagement(client, conn):
    w = new_worker(client)
    for d in days(3):
        day_entry(client, w["id"], d)
    eng = first_eng(conn, w["id"])
    c = get_card(client, eng["id"])
    ch = checks(c)
    assert ch["diary_days"]["status"] == "partial" and ch["diary_days"]["facts"]["days"] == 3
    assert ch["contractor_id"]["status"] == "partial"        # first name only
    assert ch["site_location"]["status"] == "partial"        # site name but no address
    assert ch["chain_valid"]["status"] == "done"
    for k in ("wage_agreed", "contractor_phone", "upi_payment", "site_board", "principal_employer",
              "witnesses", "voice_notes"):
        assert ch[k]["status"] == "missing", k
    assert c["proof"]["score"] == 8 + 4 + 2 + 6 and c["proof"]["level"] == "weak"
    # nothing is invented: points only for what exists
    assert sum(x["points"] for x in c["proof"]["checks"]) == c["proof"]["score"]


def test_full_engagement_is_strong_and_each_signal_counts(client, conn):
    w = new_worker(client)
    es = [day_entry(client, w["id"], d) for d in days(6)]
    eng = first_eng(conn, w["id"])
    base = get_card(client, eng["id"])["proof"]["score"]
    # UPI payer name only -> partial; a receipt photo linked to the engagement -> done
    conn.execute("UPDATE engagements SET contractor_upi_name='RAVI KUMAR' WHERE id=?", (eng["id"],))
    assert checks(get_card(client, eng["id"]))["upi_payment"]["status"] == "partial"
    for kind in ("upi_receipt", "site_board"):
        r = client.post(f"/api/workers/{w['id']}/evidence/photo", files={"file": ("a.png", PNG, "image/png")},
                        data={"kind": kind, "engagement_id": str(eng["id"])})
        assert r.status_code == 200, r.text
    # an unlinked photo (no engagement, no entry) must not count
    client.post(f"/api/workers/{w['id']}/evidence/photo", files={"file": ("b.png", PNG, "image/png")},
                data={"kind": "wage_slip"})
    r = client.patch(f"/api/proof/engagements/{eng['id']}/contractor", json={
        "contractor_name": "Ravi Kumar", "contractor_phone": "+91 98450 00001", "wage_rate": 700,
        "principal_employer": "Test Builders (demo)", "site_rera_no": "PRM/KA/RERA/TEST/1",
        "site_address": "Hebbal, Bengaluru"})
    assert r.status_code == 200, r.text
    conn.insert("INSERT INTO witnesses (entry_id, worker_id, code, lang, created_at, name, confirmed_at) "
                "VALUES (?,?,?,?,?,?,?)", (es[0]["id"], w["id"], f"T{w['id']}XYZ", "en-IN", identity.now_iso(),
                                           "Co-worker", identity.now_iso()))
    for i in range(3):
        evidence.store_evidence(conn, w["id"], "voice", b"voice%d" % i, "audio/webm", entry_id=es[i]["id"],
                                engagement_id=eng["id"])
    c = get_card(client, eng["id"])
    assert c["proof"]["score"] == 100 and c["proof"]["level"] == "strong" and c["proof"]["top"] is None
    assert c["proof"]["counts"] == {"done": 11, "partial": 0, "missing": 0}
    assert base < 100
    assert "done" in checks(c)["witnesses"]["status"] and checks(c)["witnesses"]["detail"] == "1 co-workers confirmed"
    # withdrawn evidence stops counting
    rid = c["proof"]["evidence_ids"]["site_board"][0]
    conn.execute("UPDATE evidence SET withdrawn=1 WHERE id=?", (rid,))
    assert checks(get_card(client, eng["id"]))["site_board"]["status"] == "missing"


def test_levels_summary_in_eight_languages(client, conn):
    w = new_worker(client)
    eng = engagements.create(conn, w["id"], {"contractor_name": "Ravi"})
    seen = set()
    for lang in proof_text.LANGS:
        c = get_card(client, eng["id"], params={"lang": lang})
        assert c["proof"]["summary"] and c["proof"]["level_label"]
        assert all(x["label"] and x["how_to"] for x in c["proof"]["checks"])
        seen.add(c["proof"]["summary"])
    assert len(seen) == 8
    for key, row in proof_text.TEXT.items():
        assert set(row) == set(proof_text.LANGS), key
        assert all(v.strip() for v in row.values()), key


def test_worker_levels_endpoint(client, conn):
    w = new_worker(client)
    day_entry(client, w["id"], days(1)[0])
    out = client.get(f"/api/proof/workers/{w['id']}").json()["engagements"]
    assert len(out) == 1 and out[0]["level"] == "weak" and out[0]["engagement_id"] == first_eng(conn, w["id"])["id"]


# ------------------------------------------------------------------ identity PATCH

def test_patch_validation_audit_and_chain_unchanged(client, conn):
    w = new_worker(client)
    for d in days(2):
        day_entry(client, w["id"], d)
    eng = first_eng(conn, w["id"])
    url = f"/api/proof/engagements/{eng['id']}/contractor"
    head = ledger.verify(conn, w["id"])["head_hash"]
    n_entries = ledger.verify(conn, w["id"])["entries"]
    for bad in ({"contractor_phone": "12345"}, {"contractor_phone": "5123456789"}, {"contractor_upi_id": "no-at-sign"},
                {"site_rera_no": "x"}, {"wage_rate": -5}, {"contractor_firm": "a"}, {}):
        assert client.patch(url, json=bad).status_code == 422, bad
    r = client.patch(url, json={"contractor_phone": "098450-00002", "contractor_upi_id": "Ravi.K@OkBank",
                                "contractor_upi_name": "RAVI KUMAR", "contractor_firm": "Kumar Labour Supply",
                                "contractor_licence_no": "LIC/2024/55", "principal_employer_address": "MG Road, Bengaluru"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["contractor"]["phone"] == "98450 00002" and c["contractor"]["phone_masked"] == "98••• ••002"
    assert c["contractor"]["upi_id"] == "ravi.k@okbank" and c["principal"]["address"] == "MG Road, Bengaluru"
    row = engagements.get(conn, w["id"], eng["id"])
    assert row["contractor_phone"] == "9845000002"
    # the hash chain and the diary are untouched
    v = ledger.verify(conn, w["id"])
    assert v["valid"] and v["head_hash"] == head and v["entries"] == n_entries
    # audited by field name only (no phone / UPI values in the log)
    a = conn.execute("SELECT * FROM audit_log WHERE worker_id=? AND action='proof_identity_update'",
                     (w["id"],)).fetchall()
    assert len(a) == 1 and "contractor_phone" in a[0]["detail"]
    assert "9845000002" not in a[0]["detail"] and "okbank" not in a[0]["detail"]
    # clearing a field
    r = client.patch(url, json={"contractor_phone": ""})
    assert r.json()["contractor"]["phone_set"] is False


def test_norm_phone():
    assert proof.norm_phone("98450 00000") == "9845000000"
    assert proof.norm_phone("+91-98450-00000") == "9845000000"
    assert proof.norm_phone("") is None
    for bad in ("1234567890", "98450", "98450000001"):
        with pytest.raises(ValueError):
            proof.norm_phone(bad)


# ------------------------------------------------------------------ access control

@auth_on
def test_owner_caseworker_and_others(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    eng = [e for e in engagements.list_for(conn, dw["id"]) if e["site_name"] == "Sarjapur site"][0]
    owner = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"}).json()["token"]
    cw = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    other = client.post("/api/identity/register", json={"name": "Someone Else", "language": "hi-IN", "city": "Bengaluru",
                                                         "pin": "4321", "over18": True, "consents": {}}).json()["token"]
    url = f"/api/proof/engagements/{eng['id']}"
    assert client.get(url).status_code == 401
    o = client.get(url, headers=H(owner))
    assert o.status_code == 200 and o.json()["viewer"] == "owner" and o.json()["contractor"]["phone"] == "98450 00000"
    assert o.json()["contractor"]["upi_id"] == "suresh.demo@demo"
    c = client.get(url, headers=H(cw))
    assert c.status_code == 200 and c.json()["viewer"] == "caseworker"
    assert c.json()["contractor"]["phone"] is None and c.json()["contractor"]["phone_masked"]
    assert c.json()["contractor"]["upi_id"] != "suresh.demo@demo" and c.json()["proof"]["level"] == "strong"
    assert client.get(url, headers=H(other)).status_code == 403
    # writes: owner only
    body = {"contractor_firm": "Yadav Labour Supply (demo)"}
    assert client.patch(url + "/contractor", json=body).status_code == 401
    assert client.patch(url + "/contractor", json=body, headers=H(cw)).status_code == 403
    assert client.patch(url + "/contractor", json=body, headers=H(other)).status_code == 403
    assert client.patch(url + "/contractor", json=body, headers=H(owner)).status_code == 200
    assert client.get(f"/api/proof/workers/{dw['id']}", headers=H(other)).status_code == 403
    assert client.get("/api/proof/engagements/99999999", headers=H(owner)).status_code == 404


# ------------------------------------------------------------------ voice tools

def test_voice_phone_preview_and_commit(client, conn):
    w = new_worker(client, "hi-IN")
    day_entry(client, w["id"], days(1)[0])
    worker = db.get_worker(conn, w["id"])
    eng = first_eng(conn, w["id"])
    prev = agent_tools.run_tool("set_contractor_phone", conn, worker,
                                {"phone": "98450 00003", "transcript": "Ravi ka number 98450 00003 hai"})
    assert prev["ok"] and prev["data"]["pending"]["tool"] == "set_contractor_phone"
    assert "9 8 4 5 0" in prev["speak"] and "Ravi" in prev["speak"]
    assert engagements.get(conn, w["id"], eng["id"])["contractor_phone"] is None      # preview writes nothing
    done = agent_tools.run_tool("set_contractor_phone", conn, worker, prev["data"]["pending"]["args"], confirmed=True)
    assert done["ok"] and done["ui"]["go"] == "proof"
    assert engagements.get(conn, w["id"], eng["id"])["contractor_phone"] == "9845000003"
    bad = agent_tools.run_tool("set_contractor_phone", conn, worker, {"phone": "12345"})
    assert not bad["ok"]


def test_voice_employer_and_strength(client, conn):
    w = new_worker(client, "en-IN")
    day_entry(client, w["id"], days(1)[0])
    worker = db.get_worker(conn, w["id"])
    eng = first_eng(conn, w["id"])
    assert not agent_tools.run_tool("set_principal_employer", conn, worker, {"principal_employer": ""})["ok"]
    prev = agent_tools.run_tool("set_principal_employer", conn, worker, {"principal_employer": "Nirmaan Homes (demo)"})
    assert "Nirmaan Homes (demo)" in prev["speak"]
    assert engagements.get(conn, w["id"], eng["id"])["principal_employer"] is None
    agent_tools.run_tool("set_principal_employer", conn, worker, prev["data"]["pending"]["args"], confirmed=True)
    assert engagements.get(conn, w["id"], eng["id"])["principal_employer"] == "Nirmaan Homes (demo)"
    s = agent_tools.run_tool("get_proof_strength", conn, worker, {})
    assert s["ok"] and s["ui"]["go"] == "proof" and s["data"]["level"] == "weak"
    assert "weak" in s["speak"].lower() and s["data"]["top"] in {c["key"] for c in
                                                                 proof.assess(conn, worker, first_eng(conn, w["id"]))["checks"]}
    assert "UPI" in s["speak"] or "photo" in s["speak"].lower() or "phone" in s["speak"].lower() or "entry" in s["speak"].lower()


@pytest.mark.parametrize("text,tool", [
    # hi-IN
    ("Suresh का नंबर 9845000000 है", "set_contractor_phone"),
    ("सुरेश का फोन नंबर 98450 00000 है", "set_contractor_phone"),
    ("कंपनी का नाम Nirmaan Homes है", "set_principal_employer"),
    ("बिल्डर का नाम निर्माण होम्स है", "set_principal_employer"),
    ("मेरा सबूत कितना पक्का है?", "get_proof_strength"),
    ("मेरा सबूत कितना मज़बूत है", "get_proof_strength"),
    # romanised Hindi
    ("Suresh ka number 9845000000 hai", "set_contractor_phone"),
    ("mera saboot kitna pakka hai", "get_proof_strength"),
    # en-IN
    ("Suresh's number is 98450 00000", "set_contractor_phone"),
    ("The company name is Nirmaan Homes", "set_principal_employer"),
    ("how strong is my proof?", "get_proof_strength"),
    # bn-IN
    ("সুরেশের নম্বর 9845000000", "set_contractor_phone"),
    ("আমার প্রমাণ কতটা মজবুত?", "get_proof_strength"),
    ("কোম্পানির নাম নির্মাণ হোমস", "set_principal_employer"),
    # ta-IN
    ("சுரேஷின் எண் 9845000000", "set_contractor_phone"),
    ("என் ஆதாரம் எவ்வளவு வலுவானது", "get_proof_strength"),
    ("நிறுவனத்தின் பெயர் நிர்மாண் ஹோம்ஸ்", "set_principal_employer"),
    # te / kn / ml
    ("నా సాక్ష్యం ఎంత బలంగా ఉంది", "get_proof_strength"),
    ("ನನ್ನ ಸಾಕ್ಷ್ಯ ಎಷ್ಟು ಬಲ", "get_proof_strength"),
    ("എന്റെ തെളിവ് എത്ര ശക്തം", "get_proof_strength"),
])
def test_rule_router_goldset(text, tool):
    m = vroutes.match(text)
    assert m and m["tool"] == tool, (text, m)
    if tool == "set_contractor_phone":
        assert m["args"]["phone"] == "9845000000"
    if tool == "set_principal_employer":
        assert len(m["args"]["principal_employer"]) >= 2 and "नाम" not in m["args"]["principal_employer"]


def test_rule_router_does_not_steal_other_intents():
    for text in ("aaj 8 ghante kaam kiya 600 mile", "आज 9 घंटे काम किया", "मेरा हिसाब बताओ", "ledger kholo",
                 "mujhe chot lagi", "Maine 500 advance liya", "मेरा नंबर 9845000000 से 500 रुपये मिले"):
        m = vroutes.match(text)
        assert not m or not m["tool"].startswith(("set_contractor", "set_principal", "get_proof")), (text, m)


def test_digits_in():
    assert digits_in("98450 00000") == "9845000000"
    assert digits_in("9 8 4 5 0 0 0 0 0 0 hai") == "9845000000"
    assert digits_in("no number") == ""


def test_voice_turn_confirm_flow_without_llm(client, conn):
    """No Sarvam key: the keyword route previews, the worker says yes, the phone is saved."""
    w = new_worker(client, "hi-IN")
    day_entry(client, w["id"], days(1)[0])
    worker = db.get_worker(conn, w["id"])
    st = voice_agent.new_state()
    r = voice_agent.process(conn, worker, st, "Ravi का नंबर 9845000004 है", "hi-IN", key_set=False)
    assert r.state == "confirm" and r.pending["tool"] == "set_contractor_phone", r
    assert engagements.get(conn, w["id"], first_eng(conn, w["id"])["id"])["contractor_phone"] is None
    r2 = voice_agent.process(conn, worker, st, "हाँ", "hi-IN", key_set=False)
    assert r2.state == "done"
    assert first_eng(conn, w["id"])["contractor_phone"] == "9845000004"
    r3 = voice_agent.process(conn, worker, voice_agent.new_state(), "मेरा सबूत कितना पक्का है", "hi-IN", key_set=False)
    assert r3.tool == "get_proof_strength" and r3.ui.get("go") == "proof" and r3.text


# ------------------------------------------------------------------ complaint + packet

def test_complaint_has_employer_section_and_names_principal(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    html = client.get(f"/api/workers/{dw['id']}/complaint").text
    assert "Who the employer is" in html and "Proof attached" in html
    for s in ("Suresh Yadav", "Yadav Labour Supply (demo)", "Nirmaan Homes Pvt Ltd (demo)", "PRM/KA/RERA/DEMO/0001",
              "Sarjapur Road, Bengaluru (demo site)", "98450 00000"):
        assert s in html, s
    # the s.45 statement itself names the principal employer
    assert html.count("Nirmaan Homes Pvt Ltd (demo)") >= 2
    # numbered proof list derived from the same checks (missing items are not listed)
    sec = html[html.index("Proof attached"):]
    assert "<ol" in sec and "Photo of the site board" in sec and "Proof of payment (UPI)" in sec


def test_packet_has_employer_section(client, conn):
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    case = conn.execute("SELECT id FROM cases WHERE worker_id=? ORDER BY id LIMIT 1", (dw["id"],)).fetchone()
    html = client.get(f"/api/casework/cases/{case['id']}/packet").text
    assert "Who the employer is" in html and "PRM/KA/RERA/DEMO/0001" in html and "Nirmaan Homes Pvt Ltd (demo)" in html


def test_section_skips_engagements_without_entries(client, conn):
    w = new_worker(client)
    engagements.create(conn, w["id"], {"contractor_name": "Empty One"})
    assert proof.section_html(conn, db.get_worker(conn, w["id"])) == ""


# ------------------------------------------------------------------ demo data

def _sarjapur(conn, wid):
    return [e for e in engagements.list_for(conn, wid) if e["site_name"] == "Sarjapur site"][0]


def test_demo_state_is_strong_with_one_missing_and_reset_restores_it(client, conn):
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    real = new_worker(client)
    day_entry(client, real["id"], days(1)[0])
    real_before = engagements.get(conn, real["id"], first_eng(conn, real["id"])["id"])

    def verify_state():
        worker = db.get_worker(conn, dw["id"])
        eng = _sarjapur(conn, dw["id"])
        a = proof.assess(conn, worker, eng, "en-IN")
        assert a["level"] == "strong" and a["score"] == 94
        assert [c["key"] for c in a["checks"] if c["status"] != "done"] == ["voice_notes"]
        assert a["counts"] == {"done": 10, "partial": 0, "missing": 1} and a["top"] == "voice_notes"
        assert eng["contractor_name"] == "Suresh Yadav" and eng["contractor_upi_name"] == "SURESH YADAV"
        assert eng["principal_employer"] == "Nirmaan Homes Pvt Ltd (demo)" and eng["site_rera_no"] == "PRM/KA/RERA/DEMO/0001"
        ev = conn.execute("SELECT subkind, sha256, hash_match, data FROM evidence WHERE worker_id=? ORDER BY id",
                          (dw["id"],)).fetchall()
        assert sorted(e["subkind"] for e in ev) == ["site_board", "upi_receipt"]
        for e in ev:
            assert evidence.sha256_hex(bytes(e["data"])) == e["sha256"] and bytes(e["data"])[:8] == b"\x89PNG\r\n\x1a\n"
        assert conn.execute("SELECT COUNT(*) AS n FROM evidence_custody WHERE evidence_id IN "
                            "(SELECT id FROM evidence WHERE worker_id=?)", (dw["id"],)).fetchone()["n"] == 2
        w = conn.execute("SELECT name, confirmed_at FROM witnesses WHERE worker_id=?", (dw["id"],)).fetchall()
        assert len(w) == 1 and w[0]["name"].startswith("Sunita") and w[0]["confirmed_at"]
        assert ledger.verify(conn, dw["id"])["valid"]

    demo_reset.demo_reset(conn)
    verify_state()
    # mess it up, then reset restores exactly the strong state
    eng = _sarjapur(conn, dw["id"])
    conn.execute("UPDATE engagements SET contractor_phone=NULL, principal_employer=NULL WHERE id=?", (eng["id"],))
    conn.execute("UPDATE evidence SET withdrawn=1 WHERE worker_id=?", (dw["id"],))
    assert proof.assess(conn, db.get_worker(conn, dw["id"]), _sarjapur(conn, dw["id"]))["level"] != "strong"
    demo_reset.demo_reset(conn)
    verify_state()
    demo_reset.demo_reset(conn)       # idempotent
    verify_state()
    # a real worker is never touched
    assert engagements.get(conn, real["id"], real_before["id"]) == real_before
    assert proof.assess(conn, db.get_worker(conn, real["id"]), real_before)["level"] == "weak"
