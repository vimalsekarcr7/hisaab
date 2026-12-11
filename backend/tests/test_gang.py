"""Jodi / gang (team) mode: members, per-person split maths, minimum-wage shortfall per member, hash
chain integrity with member allocations, detection phrases, group s.45(5) application, packet
section and the voice tools."""
from datetime import date, timedelta

import pytest

from app import agent_tools, auth, casework, db, gang, gang_text, i18n, ledger, wages

LANGS = ["hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"]
TODAY = date.today().isoformat()


def new_worker(client, lang="hi-IN", city="Bengaluru", name="Ramesh Test"):
    r = client.post("/api/workers", json={"name": name, "language": lang, "city": city, "phone": "9876543210"})
    assert r.status_code == 200
    return r.json()


def add(client, w, name, relation=None, **kw):
    r = client.post(f"/api/workers/{w['id']}/team/members", json={"name": name, "relation": relation, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def team_entry(client, w, ids, status=200, **kw):
    body = {"worker_id": w["id"], "work_date": kw.pop("work_date", TODAY), "hours": 8, "amount_paid": 900,
            "amount_pending": 0, "contractor": "Suresh", "site": "Hebbal", "team": {"member_ids": ids}, **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == status, r.text
    return r.json()


def run(name, conn, worker, args, confirmed=False):
    return agent_tools.run_tool(name, conn, worker, args, confirmed=confirmed)


# ------------------------------------------------------------------ split maths

def test_split_amount_exact_and_odd_rupees_go_first():
    assert gang.split_amount(900, 2) == [450, 450]
    assert gang.split_amount(1000, 3) == [334, 333, 333]
    assert gang.split_amount(0, 3) == [0, 0, 0]
    assert gang.split_amount(500, 1) == [500]
    for total, n in ((1000, 3), (777, 4), (100.5, 3), (1, 5), (12345.67, 7)):
        parts = gang.split_amount(total, n)
        assert len(parts) == n and round(sum(parts), 2) == round(total, 2)
        assert max(parts) - min(parts) <= (1 if total == int(total) else 0.01) + 1e-9


def test_labels_cover_all_languages():
    for key in gang_text.LABELS:
        assert set(gang_text.LABELS[key]) == set(gang_text.ORDER), key
        assert all(v.strip() for v in gang_text.LABELS[key].values()), key
    for code in LANGS:
        assert gang_text.tt(code, "member_added", name="X")
        assert any(x in gang_text.tt(code, "gclaim_title") for x in ("45(5)", "४५(५)", "৪৫(৫)"))
        assert any(x in i18n.label("legal_45_5", code) for x in ("45(5)", "৪৫(৫)"))
        assert gang_text.statement(code, lead="A", n_others=1, names="B", city="C", employer="", start="1", end="2",
                                   days=2, earned=3, paid=1, pending=2, short=0)
    # Hindi uses Devanagari, Tamil Tamil script
    assert "टीम" in gang_text.tt("hi-IN", "team_empty")
    assert any("஀" <= ch <= "௿" for ch in gang_text.tt("ta-IN", "bal_none"))


# ------------------------------------------------------------------ members API

def test_member_crud_masks_phone_and_infers_gender(client):
    w = new_worker(client)
    m = add(client, w, "  Sunita  ", "Wife", phone="9123456789", wage_rate=500)
    assert m["name"] == "Sunita" and m["relation"] == "wife" and m["gender"] == "F" and m["created"] is True
    assert m["phone"] == "xxxxxx6789" and "9123456789" not in str(m)
    again = add(client, w, "sunita", "wife")           # case-insensitive duplicate
    assert again["id"] == m["id"] and again["created"] is False
    b = add(client, w, "Ravi", "भाई")
    assert b["relation"] == "brother" and b["gender"] == "M"
    free = add(client, w, "Kala", "neighbour")
    assert free["relation"] == "neighbour" and free["gender"] is None
    r = client.patch(f"/api/workers/{w['id']}/team/members/{m['id']}", json={"wage_rate": 600, "gender": "F"})
    assert r.status_code == 200 and r.json()["wage_rate"] == 600
    assert client.post(f"/api/workers/{w['id']}/team/members", json={"name": ""}).status_code == 422
    team = client.get(f"/api/workers/{w['id']}/team").json()
    assert [x["name"] for x in team["members"]] == ["Sunita", "Ravi", "Kala"]
    d = client.delete(f"/api/workers/{w['id']}/team/members/{b['id']}")
    assert d.status_code == 200 and d.json()["active"] is False
    listed = client.get(f"/api/workers/{w['id']}/team").json()["members"]
    assert [x["name"] for x in listed if x["active"]] == ["Sunita", "Kala"] and len(listed) == 3
    # inactive members stay in history but cannot be given new work
    team_entry(client, w, [b["id"]], status=422)


@pytest.mark.auth
def test_team_routes_require_worker_access(client):
    w = new_worker(client)
    r = client.get(f"/api/workers/{w['id']}/team")
    assert r.status_code in (401, 403)
    assert client.post(f"/api/workers/{w['id']}/team/members", json={"name": "X"}).status_code in (401, 403)
    assert client.get(f"/api/workers/{w['id']}/team/claim").status_code in (401, 403)


def test_cannot_use_another_workers_member(client):
    a, b = new_worker(client), new_worker(client, name="Other")
    m = add(client, b, "Stranger", "friend")
    team_entry(client, a, [m["id"]], status=422)
    assert client.patch(f"/api/workers/{a['id']}/team/members/{m['id']}", json={"name": "Hack"}).status_code == 404
    assert client.get(f"/api/workers/{a['id']}/team/members/{m['id']}/entries").status_code == 404


# ------------------------------------------------------------------ team entries and balances

def test_couple_lump_sum_is_split_and_each_has_own_balance(client, conn):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    e = team_entry(client, w, [s["id"]])                       # 900 lump, 8 h each
    assert e["amount_paid"] == 450 and e["hours"] == 8         # recorder's own share
    assert e["meta"]["team"]["total_paid"] == 900 and e["meta"]["team"]["split"] == "equal"
    mm = e["meta"]["members"]
    assert mm == [{"member_id": s["id"], "name": "Sunita", "hours": 8.0, "paid": 450.0, "pending": 0.0,
                   "expected": 650, "shortfall": 200.0, "share": 0.5}]
    team = client.get(f"/api/workers/{w['id']}/team").json()
    sun = team["members"][0]
    assert (sun["days"], sun["hours"], sun["earned"], sun["paid"], sun["pending"]) == (1, 8.0, 450.0, 450.0, 0.0)
    assert sun["shortfall"] == 200.0 and sun["underpaid_days"] == 1
    assert team["me"]["paid"] == 450.0 and team["me"]["shortfall"] == 200.0
    # entry_members row + chain
    rows = conn.execute("SELECT * FROM entry_members WHERE entry_id=?", (e["id"],)).fetchall()
    assert len(rows) == 1 and rows[0]["member_id"] == s["id"] and rows[0]["amount_paid"] == 450
    assert rows[0]["share_of_amount"] == 0.5
    assert client.get(f"/api/workers/{w['id']}/verify").json()["valid"] is True
    assert client.get(f"/api/workers/{w['id']}/team/verify").json()["valid"] is True


def test_three_way_split_with_pending_sums_exactly(client):
    w = new_worker(client)
    a, b = add(client, w, "Asha", "sister"), add(client, w, "Babu", "coworker")
    e = team_entry(client, w, [a["id"], b["id"]], amount_paid=1000, amount_pending=500)
    assert [e["amount_paid"], e["amount_pending"]] == [334, 167]
    m = e["meta"]["members"]
    assert sum(x["paid"] for x in m) + e["amount_paid"] == 1000
    assert sum(x["pending"] for x in m) + e["amount_pending"] == 500
    assert [x["paid"] for x in m] == [333, 333] and [x["pending"] for x in m] == [167, 166]


def test_custom_shares_and_validation(client):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    e = team_entry(client, w, [s["id"]], team={"member_ids": [s["id"]], "shares": {"me": {"paid": 600}}})
    assert e["amount_paid"] == 600 and e["meta"]["members"][0]["paid"] == 300
    assert e["meta"]["team"]["split"] == "custom"
    # custom hours per person
    e2 = team_entry(client, w, [s["id"]], team={"member_ids": [s["id"]], "shares": {str(s["id"]): {"hours": 4}}})
    assert e2["hours"] == 8 and e2["meta"]["members"][0]["hours"] == 4
    # shares that exceed the lump sum, unknown person
    team_entry(client, w, [s["id"]], status=422,
               team={"member_ids": [s["id"]], "shares": {"me": {"paid": 1000}}})
    team_entry(client, w, [s["id"]], status=422,
               team={"member_ids": [s["id"]], "shares": {"me": {"paid": 400}, str(s["id"]): {"paid": 400}}})
    team_entry(client, w, [s["id"]], status=422, team={"member_ids": [s["id"]], "shares": {"999": {"paid": 1}}})
    team_entry(client, w, [], status=422, team={"member_ids": []})


def test_overtime_shortfall_per_member_uses_wage_check(client):
    w = new_worker(client)                                      # Bengaluru min 650
    s = add(client, w, "Sunita", "wife")
    e = team_entry(client, w, [s["id"]], hours=10, amount_paid=2000)   # 1000 each
    expected = wages.wage_check(650, 10, 1000)
    assert expected["expected"] == 975 and expected["shortfall"] == 0
    assert e["meta"]["members"][0]["shortfall"] == 0 and e["shortfall"] == 0
    e = team_entry(client, w, [s["id"]], hours=10, amount_paid=1500)   # 750 each < 975
    assert e["meta"]["members"][0]["shortfall"] == 225 and e["shortfall"] == 225
    bal = client.get(f"/api/workers/{w['id']}/team").json()["members"][0]
    assert bal["shortfall"] == 225 and bal["days"] == 1                      # both entries are today


def test_days_hours_dues_accumulate_per_member_and_women_are_visible(client):
    w = new_worker(client)
    s, b = add(client, w, "Sunita", "wife"), add(client, w, "Ravi", "brother")
    d1, d2 = (date.today() - timedelta(days=2)).isoformat(), (date.today() - timedelta(days=1)).isoformat()
    team_entry(client, w, [s["id"], b["id"]], work_date=d1, hours=8, amount_paid=0, amount_pending=1800)
    team_entry(client, w, [s["id"]], work_date=d2, hours=6, amount_paid=1000, amount_pending=200)
    t = client.get(f"/api/workers/{w['id']}/team").json()
    sun, rav = t["members"]
    assert (sun["days"], sun["hours"], sun["pending"], sun["paid"]) == (2, 14.0, 700.0, 500.0)
    assert (rav["days"], rav["hours"], rav["pending"]) == (1, 8.0, 600.0)
    assert t["totals"]["women"] == 1 and t["totals"]["women_days"] == 2 and t["totals"]["women_hours"] == 14.0
    assert t["totals"]["women_pending"] == 700.0
    ents = client.get(f"/api/workers/{w['id']}/team/members/{sun['id']}/entries").json()
    assert [e["work_date"] for e in ents] == [d1, d2]
    assert client.get(f"/api/workers/{w['id']}/summary").json()["team"]["women"] == 1


def test_split_preview_writes_nothing(client, conn):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    before = conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (w["id"],)).fetchone()["n"]
    r = client.post(f"/api/workers/{w['id']}/team/split",
                    json={"hours": 8, "amount_paid": 900, "member_ids": [s["id"]]})
    assert r.status_code == 200
    j = r.json()
    assert j["me"]["paid"] == 450 and j["members"][0]["paid"] == 450 and j["team"]["n"] == 2
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (w["id"],)).fetchone()["n"] == before


# ------------------------------------------------------------------ hash chain

def test_chain_valid_with_members_and_detects_tampering(client, conn):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    client.post("/api/entries", json={"worker_id": w["id"], "hours": 8, "amount_paid": 600})   # plain entry
    e = team_entry(client, w, [s["id"]])
    client.post("/api/entries", json={"worker_id": w["id"], "hours": 8, "amount_paid": 650})
    assert ledger.verify(conn, w["id"])["valid"] is True
    # the allocation is part of the hashed meta: editing it breaks the chain
    row = conn.execute("SELECT meta FROM entries WHERE id=?", (e["id"],)).fetchone()
    conn.execute("UPDATE entries SET meta=? WHERE id=?", (row["meta"].replace("450.0", "100.0"), e["id"]))
    v = ledger.verify(conn, w["id"])
    assert v["valid"] is False and v["broken_at"] == e["id"]
    conn.execute("UPDATE entries SET meta=? WHERE id=?", (row["meta"], e["id"]))
    assert ledger.verify(conn, w["id"])["valid"] is True
    # entry_members edited behind the chain's back: caught by verify_members
    conn.execute("UPDATE entry_members SET amount_paid=? WHERE entry_id=?", (999, e["id"]))
    vm = gang.verify_members(conn, w["id"])
    assert vm["valid"] is False and vm["mismatched_entries"] == [e["id"]]
    conn.execute("UPDATE entry_members SET amount_paid=? WHERE entry_id=?", (450, e["id"]))
    assert gang.verify_members(conn, w["id"])["valid"] is True


def test_hand_written_member_meta_is_rejected(client, conn):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    r = client.post("/api/entries", json={"worker_id": w["id"], "hours": 8, "amount_paid": 600,
                                          "meta": {"members": [{"member_id": s["id"], "paid": 99999}], "x": 1}})
    assert r.status_code == 200
    assert r.json()["meta"] == {"x": 1}
    assert conn.execute("SELECT COUNT(*) AS n FROM entry_members WHERE entry_id=?", (r.json()["id"],)).fetchone()["n"] == 0
    assert gang.member_balances(conn, w)["members"][0]["earned"] == 0


def test_team_only_for_work_entries(client):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    r = client.post("/api/entries", json={"worker_id": w["id"], "entry_type": "payment", "amount_paid": 500,
                                          "team": {"member_ids": [s["id"]]}})
    assert r.status_code == 422


# ------------------------------------------------------------------ detection

@pytest.mark.parametrize("text", [
    "meri biwi aur maine aaj 8 ghante kaam kiya", "hum dono ne aaj kaam kiya", "hamari jodi ko 900 mile",
    "main aur Sunita ne aaj kaam kiya", "मैंने और मेरी बीवी ने आज काम किया", "हम दोनों ने 8 घंटे काम किया",
    "हमारी जोड़ी को 900 मिले", "আমি আর আমার বউ আজ কাজ করেছি", "আমরা দুজন কাজ করেছি",
    "ମୁଁ ଓ ମୋ ସ୍ତ୍ରୀ କାମ କଲୁ", "ଆମେ ଦୁହେଁ କାମ କଲୁ", "நானும் என் மனைவியும் வேலை செய்தோம்",
    "நாங்கள் இருவரும் வேலை செய்தோம்", "నా భార్య, నేను పని చేశాము", "మేమిద్దరం పని చేశాం",
    "ನನ್ನ ಹೆಂಡತಿ ಮತ್ತು ನಾನು ಕೆಲಸ ಮಾಡಿದೆವು", "ನಾವಿಬ್ಬರು ಕೆಲಸ ಮಾಡಿದೆವು", "ഞാനും എന്റെ ഭാര്യയും ജോലി ചെയ്തു",
    "ഞങ്ങൾ രണ്ടുപേരും ജോലി ചെയ്തു", "me and my wife worked 8 hours", "both of us worked today",
])
def test_detect_recognises_team_phrases(text):
    d = gang.detect(text, [])
    assert d["team_hint"] is True, text


@pytest.mark.parametrize("text", ["aaj maine 8 ghante kaam kiya", "आज मैंने अकेले काम किया 600 मिले",
                                  "I worked 8 hours and got 600", "நான் இன்று வேலை செய்தேன்", ""])
def test_detect_ignores_solo_work(text):
    assert gang.detect(text, [])["team_hint"] is False


def test_detect_matches_members_and_suggests_new_names(client, conn):
    w = new_worker(client)
    s = add(client, w, "Sunita", "wife")
    members = gang.list_members(conn, w["id"])
    d = gang.detect("meri biwi aur maine aaj kaam kiya", members)
    assert d["mentioned"] == [s["id"]] and d["relations"] == []
    d = gang.detect("मैं और सुनीता ने काम किया", members)
    assert d["new_names"] == ["सुनीता"] and d["mentioned"] == []
    d = gang.detect("Sunita ne aur maine aaj 8 ghante kaam kiya", members)
    assert d["mentioned"] == [s["id"]] and d["new_names"] == []
    d = gang.detect("main aur Geeta ne kaam kiya", members)
    assert d["new_names"] == ["Geeta"]
    d = gang.detect("mera bhai aur main kaam par gaye", members)       # no brother in the team yet
    assert d["relations"] == ["brother"] and d["team_hint"]
    assert gang.detect("hum teeno ne kaam kiya", [])["count"] == 3
    assert gang.detect("hum dono ne kaam kiya", [])["count"] == 2
    r = client.post(f"/api/workers/{w['id']}/team/detect", json={"transcript": "meri biwi aur maine kaam kiya"})
    assert r.status_code == 200 and r.json()["mentioned"] == [s["id"]]


# ------------------------------------------------------------------ group claim s.45(5)

def _seed_team(client, lang="hi-IN"):
    w = new_worker(client, lang=lang)
    s, b = add(client, w, "Sunita", "wife"), add(client, w, "Ravi", "brother")
    team_entry(client, w, [s["id"], b["id"]], work_date=(date.today() - timedelta(days=3)).isoformat(),
               hours=8, amount_paid=900, amount_pending=900)
    return w, s, b


def test_group_claim_lists_every_member_and_cites_s45_5(client):
    w, s, b = _seed_team(client)
    r = client.get(f"/api/workers/{w['id']}/team/claim")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    h = r.text
    for needle in ("Sunita", "Ravi", "Ramesh Test", "45(5)", "Section 45", "Code on Wages", "Section 17",
                   "Section 59", "thumb"):
        assert needle in h, needle
    # trilingual: Kannada office language (Bengaluru), Hindi worker language, English
    assert 'lang="kn-IN"' in h and 'lang="hi-IN"' in h and 'lang="en-IN"' in h
    assert "सामूहिक" in h and "ಗುಂಪು" in h
    assert h.count("class='thumb'") == 3                      # one consent / thumb box per person
    assert h.count(gang_text.tt("en-IN", "g_consent_line")) >= 1
    # figures: each of the 3 people earned 600 (1800/3), paid 300 each, pending 300 each, shortfall 50 each
    data = None
    with db.get_conn() as conn:
        data = gang.claim_data(conn, db.get_worker(conn, w["id"]))
    assert [p["name"] for p in data["people"]] == ["Ramesh Test", "Sunita", "Ravi"]
    assert all(p["earned"] == 600 and p["pending"] == 300 and p["paid"] == 300 and p["shortfall"] == 50 for p in data["people"])
    assert data["total_claimed"] == 3 * (300 + 50) and data["total_pending"] == 900
    assert str(int(data["total_claimed"])) in h
    assert "Sunita" in client.get(f"/api/workers/{w['id']}/team/claim?official_language=ta-IN").text


@pytest.mark.parametrize("lang", LANGS)
def test_group_claim_renders_in_every_worker_language(client, lang):
    w, s, b = _seed_team(client, lang=lang)
    h = client.get(f"/api/workers/{w['id']}/team/claim").text
    assert "45(5)" in h and "Sunita" in h and i18n.label("g_consent", lang) in h


def test_group_claim_requires_team_work_and_can_pick_members(client):
    w = new_worker(client)
    add(client, w, "Sunita", "wife")
    assert client.get(f"/api/workers/{w['id']}/team/claim").status_code == 409
    w, s, b = _seed_team(client)
    j = client.get(f"/api/workers/{w['id']}/team/claim/summary?member_ids={s['id']}").json()
    assert [p["name"] for p in j["people"]] == ["Ramesh Test", "Sunita"] and j["member_count"] == 1
    assert j["total_claimed"] == 700 and "Sunita" in j["whatsapp_text"]and "Ramesh" not in j["spoken_summary"]
    assert j["women"] == 1 and "Ravi" not in j["whatsapp_text"]
    full = client.get(f"/api/workers/{w['id']}/team/claim/summary").json()
    assert full["member_count"] == 2 and full["total_claimed"] == 1050
    assert client.get(f"/api/workers/{w['id']}/team/claim?member_ids=x").status_code == 422


def test_case_packet_lists_team_members(client, conn, monkeypatch):
    monkeypatch.setattr(auth, "require_caseworker", lambda request: {
        "id": 7, "org_id": "gangorg", "name": "Asha", "org_name": "gangorg helpdesk"})
    if not conn.execute("SELECT 1 AS x FROM helpdesks WHERE code=?", ("GANGORG",)).fetchone():
        conn.insert("INSERT INTO helpdesks (org_key, code, name, city, active) VALUES (?,?,?,?,1)",
                    ("testorg", "GANGORG", "Gang Helpdesk", "Bengaluru"))
    w, s, b = _seed_team(client)
    assert client.post(f"/api/workers/{w['id']}/help/link", json={"code": "GANGORG", "consent": True}).status_code == 200
    c = client.post("/api/casework/cases", json={"worker_id": w["id"], "title": "Team dues"}).json()
    h =client.get(f"/api/casework/cases/{c['id']}/packet").text
    assert "Sunita" in h and "Ravi" in h and "45(5)" in h
    # a worker without a team gets no team section
    w2 = new_worker(client, name="Solo Worker")
    client.post("/api/entries", json={"worker_id": w2["id"], "hours": 8, "amount_paid": 600})
    assert gang.packet_section(conn, db.get_worker(conn, w2["id"])) == ""


# ------------------------------------------------------------------ voice tools

def test_tools_registered_with_confirm_flags():
    for n, confirm in (("add_team_member", True), ("log_team_work", True), ("get_team_balance", False),
                       ("prepare_group_claim", False)):
        assert n in agent_tools.TOOLS and agent_tools.TOOLS[n].confirm is confirm
    assert {"add_team_member", "log_team_work", "get_team_balance", "prepare_group_claim"} <= {
        s["function"]["name"] for s in agent_tools.tool_specs()}


def test_add_team_member_preview_then_commit(client, conn):
    w = new_worker(client)
    p = run("add_team_member", conn, w, {"name": "Sunita", "relation": "biwi"})
    assert p["ok"] and "Sunita" in p["speak"] and "पत्नी" in p["speak"]
    assert p["data"]["pending"]["tool"] == "add_team_member"
    assert gang.list_members(conn, w["id"]) == []                       # preview wrote nothing
    c = run("add_team_member", conn, w, p["data"]["pending"]["args"], confirmed=True)
    assert c["ok"] and c["ui"]["go"] == "team" and "Sunita" in c["speak"]
    m = gang.list_members(conn, w["id"])
    assert len(m) == 1 and m[0]["gender"] == "F" and m[0]["relation"] == "wife"
    again = run("add_team_member", conn, w, {"name": "SUNITA"})
    assert again["ok"] and "pending" not in again["data"] and again["data"]["exists"]
    assert run("add_team_member", conn, w, {})["ok"] is False


def test_log_team_work_split_read_back_and_commit(client, conn):
    w = new_worker(client, lang="en-IN")
    s = add(client, w, "Sunita", "wife")
    args = {"transcript": "aaj main aur Sunita ne 8 ghante kaam kiya, 900 mile dono ko"}
    p = run("log_team_work", conn, w, args)
    assert p["ok"], p
    assert "Sunita 450 rupees" in p["speak"] and "You 450 rupees" in p["speak"] and "8 hours" in p["speak"]
    al = p["data"]["allocation"]
    assert al["me"]["paid"] == 450 and al["members"][0]["paid"] == 450
    assert conn.execute("SELECT COUNT(*) AS n FROM entries WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0
    c = run("log_team_work", conn, w, p["data"]["pending"]["args"], confirmed=True)
    assert c["ok"] and c["ui"]["go"] == "team" and "Sunita 450" in c["speak"]
    bal = gang.member_balances(conn, w)
    assert bal["members"][0]["paid"] == 450 and bal["members"][0]["hours"] == 8 and bal["me"]["paid"] == 450
    assert ledger.verify(conn, w["id"])["valid"]
    assert gang.verify_members(conn, w["id"])["valid"]
    assert s["id"] == bal["members"][0]["id"]


def test_log_team_work_adds_new_member_on_commit_and_hindi_readback(client, conn):
    w = new_worker(client, lang="hi-IN")
    p = run("log_team_work", conn, w, {"transcript": "main aur Geeta ne 8 ghante kaam kiya", "amount_paid": 1000})
    assert p["ok"] and "Geeta" in p["speak"] and "रुपये" in p["speak"] and "आप" in p["speak"]
    assert gang.list_members(conn, w["id"]) == []
    c = run("log_team_work", conn, w, p["data"]["pending"]["args"], confirmed=True)
    assert c["ok"] and [m["name"] for m in gang.list_members(conn, w["id"])] == ["Geeta"]
    assert gang.member_balances(conn, w)["members"][0]["paid"] == 500


def test_log_team_work_resolves_relation_and_asks_when_unclear(client, conn):
    w = new_worker(client, lang="en-IN")
    add(client, w, "Sunita", "wife")
    p = run("log_team_work", conn, w, {"transcript": "meri biwi aur maine 8 ghante kaam kiya", "amount_paid": 900})
    assert p["ok"] and "Sunita" in p["speak"] and not p["data"]["pending"]["args"]["new_members"]
    p = run("log_team_work", conn, w, {"transcript": "aaj 8 ghante kaam kiya", "amount_paid": 900})
    assert p["ok"] is False and p["data"]["error"] == "need_members"
    p = run("log_team_work", conn, w, {"transcript": "hum dono ne kaam kiya"})
    assert p["ok"] is False and p["data"]["error"] == "need_money"
    p = run("log_team_work", conn, w, {"transcript": "x", "members": ["Sunita"], "hours": 6, "amount_pending": 700})
    assert p["ok"] and "pending" in p["speak"] and p["data"]["allocation"]["me"]["pending"] == 350


def test_get_team_balance_and_group_claim_tools(client, conn):
    w = new_worker(client, lang="en-IN")
    r = run("get_team_balance", conn, w, {})
    assert r["ok"] and "empty" in r["speak"]
    w, s, b = _seed_team(client, lang="en-IN")
    r = run("get_team_balance", conn, w, {})
    assert r["ui"]["go"] == "team" and "Sunita: earned 600, paid 300, pending 300" in r["speak"]
    assert "Underpaid by 50" in r["speak"] and "Ravi: earned 600" in r["speak"]
    one = run("get_team_balance", conn, w, {"name": "ravi"})
    assert "Ravi" in one["speak"] and "Sunita" not in one["speak"]
    c = run("prepare_group_claim", conn, w, {})
    assert c["ok"] and c["ui"]["go"] == "team_claim" and "1050" in c["speak"] and "3 workers" in c["speak"]
    assert c["data"]["url"] == f"/api/workers/{w['id']}/team/claim"
    empty = new_worker(client, lang="en-IN")
    assert run("prepare_group_claim", conn, empty, {})["ui"]["go"] == "team"


@pytest.mark.parametrize("lang", LANGS)
def test_voice_speak_in_every_language(client, conn, lang):
    w = new_worker(client, lang=lang)
    add(client, w, "Sunita", "wife")
    p = run("log_team_work", conn, w, {"transcript": "x", "members": ["Sunita"], "hours": 8, "amount_paid": 900})
    assert p["ok"] and "Sunita" in p["speak"] and "450" in p["speak"]
    if lang != "en-IN":
        assert not p["speak"].isascii()
    c = run("log_team_work", conn, w, p["data"]["pending"]["args"], confirmed=True)
    assert c["ok"] and "450" in c["speak"]
    assert run("get_team_balance", conn, w, {})["speak"]
    assert run("prepare_group_claim", conn, w, {})["speak"]


def test_every_tool_screen_exists_in_the_frontend():
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parents[2] / "frontend"
    js = (root / "js" / "features" / "gang.js")
    if not js.exists():
        pytest.skip("frontend not bundled in this image")
    src = js.read_text()
    for screen in ("team", "team_claim"):
        assert re.search(r"app\.screens\.%s\s*=" % screen, src), screen
