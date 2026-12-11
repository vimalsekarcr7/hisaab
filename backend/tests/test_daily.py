"""daily: site check-in, ration card (ONORC) helper, translation reports."""
import re
from datetime import datetime, timedelta

import pytest

from app import daily, db, demo_reset, engagements, identity, ledger, proof
from app.daily import IST


@pytest.fixture()
def wk(conn):
    w = identity.create_worker(conn, "Daily Test", "hi-IN", "Pune", None, "4821")
    eng = engagements.create(conn, w["id"], {"contractor_name": "Test Thekedar", "site_name": "Daily Site",
                                             "site_lat": 18.5204, "site_lng": 73.8567})
    return w, eng


def _now(day=14, hh=8, mm=5):
    return datetime(2026, 12, day, hh, mm, tzinfo=IST)


def _consent(conn, wid, on=True):
    identity.record_consent(conn, wid, "location", on, "hi-IN", "tap")


# ---------------------------------------------------------------- check-in

def test_checkin_without_consent_records_time_only(client, conn, wk, monkeypatch):
    w, eng = wk
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    r = client.post(f"/api/workers/{w['id']}/checkin", json={"lat": 18.5204, "lng": 73.8567, "accuracy": 20})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["ok"] and b["location"] == "off" and b["lat"] is None and b["time"] == "08:05"
    assert "लोकेशन बंद" in b["speak"]
    row = conn.execute("SELECT * FROM checkins WHERE worker_id=?", (w["id"],)).fetchone()
    assert row["lat"] is None and row["location"] == "off"
    e = ledger.list_entries(conn, w["id"])[0]
    assert e["entry_type"] == "note" and e["meta"]["kind"] == "checkin" and "lat" not in e["meta"]
    assert e["engagement_id"] == eng["id"]


def test_checkin_with_consent_rounds_and_compares(client, conn, wk, monkeypatch):
    w, eng = wk
    _consent(conn, w["id"])
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    r = client.post(f"/api/workers/{w['id']}/checkin", json={"lat": 18.520449, "lng": 73.856789, "accuracy": 12.4})
    b = r.json()
    assert b["location"] == "at_site" and b["lat"] == 18.52 and b["lng"] == 73.857 and b["accuracy_m"] == 12
    e = ledger.list_entries(conn, w["id"])[0]
    assert e["meta"]["lat"] == 18.52 and e["meta"]["lng"] == 73.857       # rounded value is what is hash-chained
    monkeypatch.setattr(daily, "now_ist", lambda: _now(15))
    far = client.post(f"/api/workers/{w['id']}/checkin", json={"lat": 18.60, "lng": 73.90, "accuracy": 10}).json()
    assert far["ok"] and far["location"] == "away"                         # never blocked
    monkeypatch.setattr(daily, "now_ist", lambda: _now(16))
    nogps = client.post(f"/api/workers/{w['id']}/checkin", json={}).json()
    assert nogps["ok"] and nogps["location"] == "unknown"                  # consent on, browser gave nothing


def test_unknown_when_site_not_set(client, conn, monkeypatch):
    w = identity.create_worker(conn, "No Site", "en-IN", "Pune", None, "4821")
    eng = engagements.create(conn, w["id"], {"contractor_name": "X Y", "site_name": "S"})
    _consent(conn, w["id"])
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    b = client.post(f"/api/workers/{w['id']}/checkin", json={"lat": 18.5, "lng": 73.8, "accuracy": 30}).json()
    assert b["location"] == "unknown" and "cannot compare" in b["speak"]


def test_once_per_day_and_next_day(client, conn, wk, monkeypatch):
    w, _ = wk
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    assert client.post(f"/api/workers/{w['id']}/checkin", json={}).json()["ok"]
    again = client.post(f"/api/workers/{w['id']}/checkin", json={}).json()
    assert not again["ok"] and again["reason"] == "already" and "08:05" in again["speak"]
    assert conn.execute("SELECT COUNT(*) AS n FROM checkins WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 1
    monkeypatch.setattr(daily, "now_ist", lambda: _now(15))
    assert client.post(f"/api/workers/{w['id']}/checkin", json={}).json()["ok"]


def test_chain_stays_valid_and_balance_untouched(client, conn, wk, monkeypatch):
    w, _ = wk
    before = ledger.summary(conn, db.get_worker(conn, w["id"]))
    for d in (14, 15, 16):
        monkeypatch.setattr(daily, "now_ist", lambda d=d: _now(d))
        client.post(f"/api/workers/{w['id']}/checkin", json={})
    assert ledger.verify(conn, w["id"])["valid"]
    after = ledger.summary(conn, db.get_worker(conn, w["id"]))
    assert after["net_owed"] == before["net_owed"] and after["days_worked"] == before["days_worked"]


def test_no_engagement_and_off(client, conn, wk, monkeypatch):
    w0 = identity.create_worker(conn, "Fresh", "hi-IN", "Pune", None, "4821")
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    r = client.post(f"/api/workers/{w0['id']}/checkin", json={}).json()
    assert not r["ok"] and r["reason"] == "no_engagement"
    w, _ = wk
    client.put(f"/api/workers/{w['id']}/checkin/settings", json={"enabled": False})
    r = client.post(f"/api/workers/{w['id']}/checkin", json={}).json()
    assert not r["ok"] and r["reason"] == "off"
    st = client.get(f"/api/workers/{w['id']}/checkin").json()
    assert st["enabled"] is False and st["button_visible"] is False
    client.put(f"/api/workers/{w['id']}/checkin/settings", json={"enabled": True, "intro_seen": True})
    st = client.get(f"/api/workers/{w['id']}/checkin").json()
    assert st["enabled"] and st["intro_seen"] and st["button_visible"]


def test_discreet_hides_button(client, conn, wk):
    w, _ = wk
    assert client.get(f"/api/workers/{w['id']}/checkin").json()["button_visible"] is True
    conn.execute("INSERT INTO worker_credentials (worker_id, pin_hash, discreet, created_at, updated_at) VALUES (?,?,?,?,?)",
                 (w["id"], "x", 1, identity.now_iso(), identity.now_iso())) if not identity.credentials(conn, w["id"]) else \
        conn.execute("UPDATE worker_credentials SET discreet=1 WHERE worker_id=?", (w["id"],))
    st = client.get(f"/api/workers/{w['id']}/checkin").json()
    assert st["discreet"] is True and st["button_visible"] is False


def test_strip_and_proof_check(client, conn, wk, monkeypatch):
    w, eng = wk
    wd = db.get_worker(conn, w["id"])
    base = proof.assess(conn, wd, engagements.get(conn, w["id"], eng["id"]), "en-IN")
    assert "checkins" not in [c["key"] for c in base["checks"]]          # optional: absent until used
    today = datetime.now(IST).date()
    for i in range(3):
        d = today - timedelta(days=i)
        monkeypatch.setattr(daily, "now_ist", lambda d=d: datetime(d.year, d.month, d.day, 9, 0, tzinfo=IST))
        assert client.post(f"/api/workers/{w['id']}/checkin", json={}).json()["ok"]
    monkeypatch.undo()
    st = client.get(f"/api/workers/{w['id']}/checkin").json()
    s = st["strip"]["engagements"][str(eng["id"])]
    assert len(s) == 30 and s[-3:] == [True, True, True] and sum(s) == 3
    a = proof.assess(conn, wd, engagements.get(conn, w["id"], eng["id"]), "en-IN")
    c = next(x for x in a["checks"] if x["key"] == "checkins")
    assert c["status"] == "done" and c["points"] == 4 and a["score"] <= 100
    assert a["top"] != "checkins"


def test_checkin_voice_route_and_tool(client, conn, wk):
    from app import daily_voice
    for t in ("मैं साइट पर पहुँच गया", "I reached the site", "Main site par pahunch gaya", "আমি সাইটে পৌঁছে গেছি",
              "நான் சைட் வந்து சேர்ந்தேன்", "నేను సైట్ చేరుకున్నాను", "ನಾನು ಸೈಟ್ ತಲುಪಿದೆ", "ഞാൻ സൈറ്റിൽ എത്തി",
              "मी साइटवर पोहोचलो", "હું સાઇટ પર પહોંચી ગયો", "ਮੈਂ ਸਾਈਟ ਤੇ ਪਹੁੰਚ ਗਿਆ", "মই চাইটত পালোঁহি", "ଆମେ ସାଇଟରେ ପହଞ୍ଚିଲି"):
        m = daily_voice.match(t)
        assert m and m["tool"] == "site_checkin", t
    from app import agent_tools
    w, _ = wk
    r = agent_tools.run_tool("site_checkin", conn, db.get_worker(conn, w["id"]), {})
    assert r["ok"] and r["ui"]["go"] == "checkin"


# ---------------------------------------------------------------- ration (ONORC)

def test_ration_voice_routes():
    from app import daily_voice
    for t in ("राशन कार्ड यहाँ चलेगा?", "can I get ration here?", "Ration card yahan chalega", "এখানে রেশন পাব",
              "இங்கே ரேஷன் கிடைக்குமா", "ఇక్కడ రేషన్ వస్తుందా", "ಇಲ್ಲಿ ಪಡಿತರ ಸಿಗುತ್ತದೆಯೇ", "ഇവിടെ റേഷൻ കിട്ടുമോ",
              "इथे रेशन मिळेल का", "અહીં રેશન મળશે", "ਇੱਥੇ ਰਾਸ਼ਨ ਮਿਲੇਗਾ", "ইয়াত ৰেচন পাম নে", "ଏଠାରେ ରାସନ ମିଳିବ"):
        m = daily_voice.match(t)
        assert m and m["tool"] == "ration_here", t
    assert daily_voice.match("आज 500 मिले") is None


def test_onorc_only_verified_links(client):
    b = client.get("/api/ration/onorc?lang=hi-IN").json()
    hosts = {re.sub(r"^https?://([^/]+)/?.*$", r"\1", s["url"]) for s in b["sources"]}
    assert hosts <= {"impds.nic.in", "dfpd.gov.in"} and all(s["verified"] for s in b["sources"])
    assert b["helpline"]["verified"] is False and b["checked_on"] == "2026-12-11"
    assert "राशन" in b["speak"]
    for lang in daily.LANGS:
        assert client.get(f"/api/ration/onorc?lang={lang}").json()["speak"]


def test_ration_checklist(client, conn, wk):
    w, _ = wk
    assert client.get(f"/api/workers/{w['id']}/ration-checklist").json()["items"] == {i: False for i in daily.RATION_ITEMS}
    r = client.put(f"/api/workers/{w['id']}/ration-checklist", json={"item": "card", "done": True}).json()
    assert r["items"]["card"] is True
    assert client.get(f"/api/workers/{w['id']}/ration-checklist").json()["items"]["card"] is True
    assert client.put(f"/api/workers/{w['id']}/ration-checklist", json={"item": "bogus", "done": True}).status_code == 422


def test_frontend_has_no_unverified_links():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2] / "frontend"
    if not (root / "js/features/daily.js").exists():
        pytest.skip("frontend not in this image")
    for f in ("js/features/daily.js", "js/features/daily-strings.js"):
        txt = (root / f).read_text(encoding="utf-8")
        for u in re.findall(r"https?://[^\s'\"`)]+", txt):
            assert re.match(r"https://(impds\.nic\.in|dfpd\.gov\.in)/?", u), (f, u)


# ---------------------------------------------------------------- translation reports

def test_reports_create_list_csv(client, conn, wk):
    w, _ = wk
    r = client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "ta-IN", "screen": "home",
                                                      "key": "owed", "shown_text": "x", "correction": "=SUM(1)"})
    assert r.status_code == 200 and r.json()["ok"]
    client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "ta-IN", "key": "owed"})
    client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "hi-IN", "key": "paid", "source": "readback",
                                                  "shown_text": "आपको 500"})
    lst = client.get("/api/casework/translation-reports").json()
    top = next(x for x in lst["by_key"] if x["lang"] == "ta-IN" and x["key"] == "owed")
    assert top["count"] >= 2 and lst["by_lang"]["ta-IN"] >= 2
    csv_ = client.get("/api/casework/translation-reports.csv")
    assert csv_.headers["content-type"].startswith("text/csv")
    assert "'=SUM(1)" in csv_.text and csv_.text.splitlines()[0].startswith("id,created_at,lang")
    rid = lst["reports"][0]["id"]
    assert client.patch(f"/api/casework/translation-reports/{rid}", json={"status": "fixed"}).status_code == 200
    assert client.patch(f"/api/casework/translation-reports/{rid}", json={"status": "nope"}).status_code == 422


def test_reports_validation_and_rate_limit(client, conn):
    w = identity.create_worker(conn, "Rate", "hi-IN", "Pune", None, "4821")
    assert client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "xx-XX", "key": "a"}).status_code == 422
    assert client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "hi-IN"}).status_code == 422
    for i in range(daily.REPORT_LIMIT_PER_HOUR):
        assert client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "hi-IN", "key": f"k{i}"}).status_code == 200
    assert client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "hi-IN", "key": "k"}).status_code == 429
    w2 = identity.create_worker(conn, "Rate2", "hi-IN", "Pune", None, "4821")      # another worker is not limited
    assert client.post("/api/translation-reports", json={"worker_id": w2["id"], "lang": "hi-IN", "key": "k"}).status_code == 200


@pytest.mark.auth
def test_reports_auth(client, conn):
    w = identity.create_worker(conn, "Auth", "hi-IN", "Pune", None, "4821")
    assert client.post("/api/translation-reports", json={"worker_id": w["id"], "lang": "hi-IN", "key": "a"}).status_code == 401
    assert client.get("/api/casework/translation-reports").status_code == 401
    assert client.get("/api/casework/translation-reports.csv").status_code == 401
    assert client.get(f"/api/workers/{w['id']}/checkin").status_code == 401
    assert client.post(f"/api/workers/{w['id']}/checkin", json={}).status_code == 401
    sess = identity.create_session(conn, "worker", w["id"]) if hasattr(identity, "create_session") else None
    if sess:
        tok = sess["token"] if isinstance(sess, dict) else sess
        h = {"Authorization": f"Bearer {tok}"}
        assert client.post("/api/translation-reports", json={"lang": "hi-IN", "key": "a"}, headers=h).status_code == 200
        assert client.get("/api/casework/translation-reports", headers=h).status_code == 401   # a worker is not a caseworker


def test_demo_reset_clears_daily(client, conn, monkeypatch):
    w = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    monkeypatch.setattr(daily, "now_ist", lambda: _now())
    client.post(f"/api/workers/{w['id']}/checkin", json={})
    out = demo_reset.demo_reset(conn)
    assert conn.execute("SELECT COUNT(*) AS n FROM checkins WHERE worker_id=?", (w["id"],)).fetchone()["n"] == 0
    assert out["balance"] == 650 and out["chain_valid"]
