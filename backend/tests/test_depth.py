"""depth: the "simulate AI outage" switch (admin only, reuses the circuit breaker), GET /api/platform/depth and
the public /how.html page. No network: Sarvam's HTTP layer is replaced (see test_hardening_usage)."""
import pytest

from app import depth, identity, usage
from test_hardening_usage import net, clock, new_worker, wav_bytes  # noqa: F401  (fixtures + helpers)


def _login(client, conn, pin, admin, name):
    org = conn.execute("SELECT id FROM orgs WHERE code='DEMO'").fetchone()["id"]
    if not conn.execute("SELECT id FROM caseworkers WHERE name=?", (name,)).fetchone():
        h, s = identity.hash_pin(pin)
        conn.insert("INSERT INTO caseworkers (org_id, name, pin_hash, salt, is_admin, created_at) VALUES (?,?,?,?,?,?)",
                    (org, name, h, s, 1 if admin else 0, identity.now_iso()))
    t = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": pin}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture()
def adm(client, conn):
    t = client.post("/api/identity/caseworker/login", json={"org_code": "DEMO", "pin": "2468"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


URL = "/api/platform/simulate-outage"


@pytest.mark.auth
def test_switch_auth(client, conn, adm):
    assert client.post(URL).status_code == 401
    assert client.get(URL).status_code == 401
    assert client.delete(URL).status_code == 401
    wt = client.post("/api/identity/login", json={"hisaab_id": "HS-1001", "pin": "1234"}).json()["token"]
    assert client.post(URL, headers={"Authorization": f"Bearer {wt}"}).status_code == 401   # a worker can never
    vol = _login(client, conn, "8642", False, "Depth Volunteer")
    for call in (client.post, client.get, client.delete):
        assert call(URL, headers=vol).status_code == 403
    assert usage.voice_state()["voice"] == "ok"
    r = client.post(URL, headers=adm)
    assert r.status_code == 200 and r.json()["active"] and 298 <= r.json()["seconds_left"] <= 300
    client.delete(URL, headers=adm)


@pytest.mark.auth
def test_minutes_are_limited(client, adm):
    for bad in (0, 16, -3):
        assert client.post(URL, json={"minutes": bad}, headers=adm).status_code == 422
    assert usage.voice_state()["voice"] == "ok"
    r = client.post(URL, json={"minutes": 15}, headers=adm).json()
    assert 898 <= r["seconds_left"] <= 900
    r = client.post(URL, json={"minutes": 2}, headers=adm).json()      # restart replaces the old expiry
    assert 118 <= r["seconds_left"] <= 120
    client.delete(URL, headers=adm)


@pytest.mark.auth
def test_on_uses_fallbacks_without_calling_sarvam_then_off(client, conn, net, adm):   # noqa: F811
    w = new_worker(client)
    wh = {"Authorization": "Bearer " + identity.create_session(conn, "worker", w["id"])["token"]}
    r = client.post(URL, headers=adm).json()
    assert r["active"] and r["by"]
    assert client.get("/api/health").json()["voice"] == "degraded"
    info = client.get("/api/platform/info").json()
    assert info["voice"] == "degraded"
    assert usage.voice_state()["reason"] == "simulated"
    # a text voice turn and /api/extract use the offline parser; Sarvam is never called
    t = client.post("/api/agent/turn", json={"worker_id": w["id"], "text": "kitna baaki hai", "speak": False}, headers=wh)
    assert t.status_code == 200
    x = client.post("/api/extract", json={"worker_id": w["id"], "transcript": "aaj 8 ghante kaam kiya 400 mile",
                                          "language": "hi-IN"}, headers=wh)
    assert x.status_code == 200 and x.json()["source"] == "rules"
    tts = client.post("/api/tts", json={"text": "namaste", "language": "hi-IN"}, headers=wh).json()
    assert tts["fallback"] == "browser"
    assert net.calls == []
    # banner states for the dashboard: simulated is NOT "credits exhausted"
    u = client.get("/api/platform/usage", headers=adm).json()
    assert u["voice"] == "degraded" and u["degraded_reason"] == "simulated" and u["credits_exhausted"] is False
    # off: normal again
    off = client.delete(URL, headers=adm).json()
    assert off["active"] is False
    assert client.get("/api/health").json()["voice"] == "ok"
    assert client.post("/api/tts", json={"text": "namaste", "language": "hi-IN"}, headers=wh).json()["audio_base64"]
    assert net.calls == ["/text-to-speech"]


@pytest.mark.auth
def test_auto_expiry(client, adm, clock):   # noqa: F811
    client.post(URL, json={"minutes": 1}, headers=adm)
    assert usage.voice_flag() == "degraded"
    clock["now"] += 59
    assert client.get(URL, headers=adm).json()["seconds_left"] == 1
    clock["now"] += 2
    assert usage.voice_flag() == "ok"
    s = client.get(URL, headers=adm).json()
    assert s["active"] is False and s["seconds_left"] == 0


@pytest.mark.auth
def test_audit_rows(client, conn, adm):
    client.post(URL, headers=adm)
    client.delete(URL, headers=adm)
    client.delete(URL, headers=adm)                         # nothing to end: not audited again
    rows = conn.execute("SELECT action, caseworker_id FROM casework_access_log WHERE action IN "
                        "('outage_on','outage_off') ORDER BY id DESC LIMIT 2").fetchall()
    assert [r["action"] for r in rows] == ["outage_off", "outage_on"]
    assert rows[0]["caseworker_id"] == rows[1]["caseworker_id"]
    assert conn.execute("SELECT COUNT(*) AS n FROM audit_log WHERE action='outage_on'").fetchone()["n"] >= 1


@pytest.mark.auth
def test_real_flag_is_never_overridden_or_cleared(client, adm):
    usage.set_degraded("no_credits", 900)
    assert client.post(URL, headers=adm).status_code == 409
    assert client.delete(URL, headers=adm).json()["active"] is False
    assert usage.voice_state()["reason"] == "no_credits"    # still there
    u = client.get("/api/platform/usage", headers=adm).json()
    assert u["credits_exhausted"] is True                   # the red banner stays for the real thing


def test_depth_endpoint_numbers_are_sane(client):
    j = client.get("/api/platform/depth").json()
    p = j["parser"]
    assert p["languages"] == 12 and p["keyword_entries"] > 500 and p["number_word_entries"] > 500
    assert p["sample_result"]["amount_paid"] == 400 and p["sample_result"]["amount_pending"] == 200
    w = j["wage_law"]
    assert w["min_wage_rows"] >= 4 and "Karnataka" in w["min_wage_states"]
    assert {c["key"] for c in w["config"]} >= {"overtime_daily_hours", "overtime_multiplier"}
    assert [d["period"] for d in w["due_rules"]] == ["daily", "weekly", "fortnightly", "monthly"]
    assert w["due_rules"][1]["example_due"] == "2026-12-06"
    e = j["evidence"]
    assert e["algorithm"] == "SHA-256" and e["sample"]["valid"] is True and e["sample"]["entries"] >= 1
    assert e["tamper_detected"] is True
    pr = j["proof"]
    assert pr["checks"] == 11 and pr["total_weight"] == 100
    assert j["agent"]["tools"] >= 4 and 1 <= j["agent"]["offline_tools"] <= j["agent"]["tools"]
    f = j["fallbacks"]
    assert f["voice"] == "ok" and f["budget_per_day"] == 3000 and f["breaker"]["failures_to_trip"] == 3
    assert j["languages"]["count"] == 12 and j["languages"]["tts"] == 11
    assert j["tests"]["count"] is None or j["tests"]["count"] > 100
    assert j["accuracy"]["link"] == "/eval.html"
    assert j["simulate"]["active"] is False and j["simulate"]["max_minutes"] == 15


def test_depth_is_read_only(client, conn):
    before = conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"]
    client.get("/api/platform/depth")
    assert conn.execute("SELECT COUNT(*) AS n FROM entries").fetchone()["n"] == before


def test_how_page_is_served(client):
    r = client.get("/how.html")
    assert r.status_code == 200
    for needle in ("How Hisaab is built", "Offline rule parser", "Wage-law engine", "Evidence engine",
                   "Proof meter", "Voice agent", "Fallbacks", "Twelve languages", "Tests", "Accuracy",
                   "Try the fallback", "/api/platform/depth"):
        assert needle in r.text, needle
    assert "/js/how.js" in r.text and client.get("/js/how.js").status_code == 200
    assert depth.SIM_REASON == "simulated"
