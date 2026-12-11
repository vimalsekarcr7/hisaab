"""Finale polish: WhatsApp set-PIN link, rule-layer routes for injury / benefits / team, kharchi kept through
a correction, team work logs via the voice agent, and the daily reminder cron. No network."""
import json
import re
import time
from pathlib import Path

import pytest

from app import db, gang, identity, ledger, sarvam, whatsapp
from app.whatsapp_text import LANGS, wt
from test_voice_accuracy import entries, llm, turn, valid_chain, worker  # noqa: F401  (fixtures)
from test_whatsapp import fake, link, m_text, new_wa, post, sarvam_mock  # noqa: F401  (fixtures + helpers)


# ------------------------------------------------------------------ 1. set PIN via one-time WhatsApp link

def _pin_worker(lang="en-IN"):
    with db.get_conn() as c:
        w = identity.create_worker(c, "Pin Test", lang, "Bengaluru", None, "0000")
        for p in identity.PURPOSES:
            identity.record_consent(c, w["id"], p, identity.DEFAULT_CONSENT[p], lang, "whatsapp")
    return w


def _token(text):
    m = re.search(r"/setpin\.html#t=(\S+)", text)
    assert m, text
    return m.group(1)


def _login(client, hid, pin):
    return client.post("/api/identity/login", json={"hisaab_id": hid, "pin": pin})


def test_pin_keyword_sends_one_time_link_in_every_language(client, fake):
    for lang, word in (("hi-IN", "पिन"), ("bn-IN", "পিন"), ("od-IN", "ପିନ୍"), ("ta-IN", "பின்"),
                       ("te-IN", "పిన్"), ("kn-IN", "ಪಿನ್"), ("ml-IN", "പിൻ"), ("en-IN", "PIN")):
        w = _pin_worker(lang)
        wa = link(w, lang=lang)
        fake.sent.clear()
        post(client, m_text(wa, word))
        body = [t for t in fake.texts() if "/setpin.html#t=" in t]
        assert len(body) == 1, (lang, fake.texts())


def test_setpin_link_flow_single_use_and_login(client, fake):
    w = _pin_worker()
    wa = link(w, lang="en-IN")
    post(client, m_text(wa, "pin"))
    tok = _token(fake.texts()[-1])
    assert client.post("/api/whatsapp/setpin/check", json={"token": tok}).json()["hisaab_id"] == w["hisaab_id"]
    assert _login(client, w["hisaab_id"], "4821").status_code == 401           # not set yet
    bad = client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "12"})
    assert bad.status_code == 422                                              # link NOT consumed by a bad PIN
    ok = client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "4821"})
    assert ok.status_code == 200 and ok.json()["hisaab_id"] == w["hisaab_id"]
    assert _login(client, w["hisaab_id"], "4821").status_code == 200
    assert _login(client, w["hisaab_id"], "0000").status_code == 401           # old PIN is gone
    again = client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "9999"})
    assert again.status_code == 403                                            # single use
    assert client.post("/api/whatsapp/setpin/check", json={"token": tok}).status_code == 403
    assert _login(client, w["hisaab_id"], "4821").status_code == 200
    with db.get_conn() as c:
        acts = [r["action"] for r in c.execute("SELECT action FROM audit_log WHERE worker_id=?", (w["id"],)).fetchall()]
    assert "pin_set" in acts and "pin_link_sent" in acts
    assert not any(re.fullmatch(r"\d{4}", t.strip()) for t in fake.texts())    # the PIN never travels on WhatsApp


def test_setpin_link_expires_and_new_link_replaces_old(client, fake, monkeypatch):
    w = _pin_worker()
    wa = link(w, lang="en-IN")
    post(client, m_text(wa, "PIN")); first = _token(fake.texts()[-1])
    post(client, m_text(wa, "PIN")); second = _token(fake.texts()[-1])
    assert client.post("/api/whatsapp/setpin/check", json={"token": first}).status_code == 403
    assert client.post("/api/whatsapp/setpin/check", json={"token": second}).status_code == 200
    tampered = second[:-3] + ("AAA" if not second.endswith("AAA") else "BBB")
    assert client.post("/api/whatsapp/setpin/check", json={"token": tampered}).status_code == 403
    assert client.post("/api/whatsapp/setpin/check", json={"token": "garbage"}).status_code == 403
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 11 * 60)
    assert client.post("/api/whatsapp/setpin", json={"token": second, "pin": "1357"}).status_code == 403


def test_setpin_ends_old_sessions_and_clears_lockout(client, fake):
    w = _pin_worker()
    wa = link(w, lang="en-IN")
    for _ in range(5):
        _login(client, w["hisaab_id"], "9999")
    assert _login(client, w["hisaab_id"], "0000").status_code == 429            # locked after 5 misses
    post(client, m_text(wa, "pin"))
    tok = _token(fake.texts()[-1])
    assert client.post("/api/whatsapp/setpin", json={"token": tok, "pin": "2468"}).status_code == 200
    assert _login(client, w["hisaab_id"], "2468").status_code == 200


def test_onboarding_sends_setpin_link_and_welcome_mentions_pin(client, fake, sarvam_mock):
    from test_whatsapp import m_button, m_list
    wa = new_wa()
    post(client, m_text(wa, "hi")); post(client, m_list(wa, "lang:en-IN"))
    post(client, m_button(wa, "ob:agree")); post(client, m_button(wa, "ob:age_yes"))
    post(client, m_text(wa, "Lata Devi")); post(client, m_list(wa, "city:Kochi"))
    texts = fake.texts()
    assert any("send 'PIN' here" in t for t in texts)                          # welcome explains the way in
    assert "/setpin.html#t=" in texts[-1]
    for lang in LANGS:                                                          # no language still says "ask a helpdesk"
        assert "helpdesk" not in wt("welcome", lang, name="x", hid="HS-1").lower()
        assert "PIN" in wt("setpin_link", lang, url="U")


def test_setpin_page_and_app_strings_exist():
    root = Path(__file__).resolve().parents[2] / "frontend"
    assert "setpin.js" in (root / "setpin.html").read_text(encoding="utf-8")
    js = (root / "js" / "setpin.js").read_text(encoding="utf-8")
    for lang in ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN"):
        assert f"'{lang}'" in js
    strings = (root / "js" / "features" / "identity-strings.js").read_text(encoding="utf-8")
    assert "id_wapin_btn" in strings and "id_wapin_hint" in strings


# ------------------------------------------------------------------ 2. rule-layer routes (no LLM)

INJURY = ["Mujhe kaam par chot lag gayi", "मेरे हाथ में चोट लगी है", "আমার হাতে আঘাত লেগেছে", "ମୋ ହାତରେ ଆଘାତ ଲାଗିଲା",
          "எனக்கு வேலையில் காயம் ஏற்பட்டது", "నాకు పనిలో గాయం అయింది", "ನನಗೆ ಕೆಲಸದಲ್ಲಿ ಗಾಯವಾಯಿತು",
          "എനിക്ക് ജോലിയിൽ പരിക്ക് പറ്റി", "I had an accident at the site"]
BENEFITS = ["e-shram card ke fayde batao", "mujhe labour card ki yojana batao", "मुझे सरकारी योजना के फ़ायदे बताओ",
            "ই-শ্রম কার্ডের সুবিধা কী", "ମୋତେ ଶ୍ରମିକ କାର୍ଡ ସୁବିଧା କୁହ", "தொழிலாளர் அட்டை நன்மை என்ன",
            "లేబర్ కార్డ్ ప్రయోజనాలు చెప్పు", "ಲೇಬರ್ ಕಾರ್ಡ್ ಯೋಜನೆ ಹೇಳಿ", "ലേബർ കാർഡ് ആനുകൂല്യം പറയൂ",
            "what benefits am I eligible for"]
TEAM = ["meri team ka hisaab", "team ka hisaab batao", "मेरी टीम का हिसाब", "আমার দল কত পাবে", "ମୋ ଦଳ କେତେ ପାଇବ",
        "என் குழு எவ்வளவு பெறும்", "నా టీమ్ బాకీ ఎంత", "ನನ್ನ ತಂಡದ ಲೆಕ್ಕ", "എന്റെ ടീം കണക്ക്", "how much is my team owed"]


@pytest.mark.parametrize("text", INJURY)
def test_nokey_injury_opens_form(client, worker, text):
    r = turn(client, worker, text)
    assert r["tool"] == "open_injury_form" and r["ui"].get("go") == "injury_new", r


def test_nokey_injury_list(client, worker):
    assert turn(client, worker, "meri chot ka record dikhao")["tool"] == "list_injuries"


@pytest.mark.parametrize("text", BENEFITS)
def test_nokey_benefits(client, worker, text):
    r = turn(client, worker, text)
    assert r["tool"] == "check_benefits" and r["ui"].get("go") == "benefits", r
    assert r["reply_text"]


def test_nokey_benefit_guide(client, worker):
    assert turn(client, worker, "e-shram kaise banwaye")["tool"] == "open_benefit_guide"


@pytest.mark.parametrize("text", TEAM)
def test_nokey_team_balance(client, worker, text):
    r = turn(client, worker, text)
    assert r["tool"] == "get_team_balance" and r["ui"].get("go") == "team", r


def test_nokey_injury_with_a_number_is_not_a_work_log(client, worker):
    r = turn(client, worker, "kal 2 baje mujhe chot lag gayi")
    assert r["tool"] == "open_injury_form"
    assert entries(client, worker) == []


def test_llm_failure_still_routes_by_keyword(client, worker, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")

    def boom(*a, **k):
        raise sarvam.SarvamError("down")
    monkeypatch.setattr(sarvam, "chat", boom)
    assert turn(client, worker, "मेरे हाथ में चोट लगी है")["tool"] == "open_injury_form"
    assert turn(client, worker, "ई-श्रम कार्ड के फायदे")["tool"] == "check_benefits"
    assert turn(client, worker, "meri team")["tool"] == "get_team_balance"


def test_with_a_key_the_llm_path_is_unchanged(client, worker, llm):
    llm["router"].append({"tool": None, "args": {}, "missing": [], "reply": "LLM SAID THIS", "intent": None})
    r = turn(client, worker, "मेरे हाथ में चोट लगी है")
    assert r["reply_text"] == "LLM SAID THIS" and r["tool"] != "open_injury_form"


# ------------------------------------------------------------------ 3. (CSS only; smoke tested in Chrome)

def test_keypad_css_keeps_readback_visible():
    css = (Path(__file__).resolve().parents[2] / "frontend" / "css" / "features" / "voice-agent.css").read_text(encoding="utf-8")
    assert "polish: keypad" in css


# ------------------------------------------------------------------ 4. correction keeps kharchi

MIXED = "thekedar Suresh ne aaj 8 ghante kaam kiya, 600 mile, 200 kharchi liya"


def _kharchi(draft_pending):
    return draft_pending["args"]["draft"].get("kharchi")


@pytest.mark.parametrize("fix,field,value", [("nahi, 10 ghante", "hours", 10), ("nahi, 700 diye the", "amount_paid", 700),
                                             ("nahi, thekedar Ramesh the", "contractor", "Ramesh")])
def test_correction_keeps_kharchi_and_saves_it(client, worker, fix, field, value):
    r1 = turn(client, worker, MIXED)
    sid = r1["session_id"]
    assert r1["state"] == "confirm" and _kharchi(r1["pending"]) == 200
    r2 = turn(client, worker, fix, sid=sid)
    assert r2["state"] == "confirm", r2
    d = r2["pending"]["args"]["draft"]
    assert d[field] == value and _kharchi(r2["pending"]) == 200
    r3 = turn(client, worker, "haan", sid=sid)
    assert r3["state"] == "done"
    rows = entries(client, worker)
    kh = [e for e in rows if e["entry_type"] == "kharchi"]
    wk = [e for e in rows if e["entry_type"] == "work"]
    assert len(rows) == 2 and len(kh) == 1 and len(wk) == 1 and kh[0]["amount"] == 200
    assert valid_chain(client, worker)


def test_kharchi_without_correction_saved_once(client, worker):
    sid = turn(client, worker, MIXED)["session_id"]
    turn(client, worker, "haan", sid=sid)
    assert sorted(e["entry_type"] for e in entries(client, worker)) == ["kharchi", "work"]
    turn(client, worker, "haan", sid=sid)                                      # a second yes saves nothing more
    assert len(entries(client, worker)) == 2


# ------------------------------------------------------------------ 5. reminders cron

def test_cron_get_with_bearer_secret(client, monkeypatch):
    monkeypatch.setenv("CRON_SECRET", "cron-xyz")
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    assert client.get("/api/whatsapp/reminders/run").status_code == 401
    assert client.get("/api/whatsapp/reminders/run", headers={"authorization": "Bearer nope"}).status_code == 401
    r = client.get("/api/whatsapp/reminders/run", headers={"authorization": "Bearer cron-xyz"})
    assert r.status_code == 200 and r.json().get("disabled") is True           # no-op without WhatsApp


def test_cron_without_secret_configured_is_closed(client, monkeypatch):
    monkeypatch.delenv("CRON_SECRET", raising=False)
    monkeypatch.delenv("WHATSAPP_REMINDER_SECRET", raising=False)
    assert client.get("/api/whatsapp/reminders/run", headers={"authorization": "Bearer "}).status_code == 401
    assert client.get("/api/whatsapp/reminders/run", headers={"authorization": "Bearer x"}).status_code == 401


def test_post_run_accepts_cron_bearer(client, monkeypatch):
    from app import auth
    monkeypatch.setenv("CRON_SECRET", "cron-xyz")
    auth.ENFORCE = True
    try:
        assert client.post("/api/whatsapp/reminders/run").status_code == 401
        assert client.post("/api/whatsapp/reminders/run", headers={"authorization": "Bearer cron-xyz"}).status_code == 200
    finally:
        auth.ENFORCE = False


def test_vercel_json_schedules_reminders_at_10_ist():
    vj = Path(__file__).resolve().parents[2] / "vercel.json"
    if not vj.exists():                                   # the test image only copies backend/, frontend/, eval/
        pytest.skip("vercel.json not in the image")
    cfg = json.loads(vj.read_text())
    assert {"path": "/api/whatsapp/reminders/run", "schedule": "30 4 * * *"} in cfg["crons"]   # 04:30 UTC = 10:00 IST


# ------------------------------------------------------------------ 6. team work logs through the voice agent

def _drive_team(client, worker, text, contractor_answer="ठेकेदार सुरेश"):
    r = turn(client, worker, text)
    sid = r["session_id"]
    for _ in range(3):
        if r["state"] == "need_info":
            r = turn(client, worker, contractor_answer, sid=sid)
        else:
            break
    return r, sid


def test_team_utterance_unknown_name_routes_to_team_tool(client, worker):
    r, sid = _drive_team(client, worker, "मैं और सुनीता ने 8 घंटे काम किया, 900 मिले")
    assert r["state"] == "confirm" and r["tool"] == "log_team_work", r
    assert "सुनीता" in r["reply_text"] and "450" in r["reply_text"]            # each person's share is read back
    assert entries(client, worker) == []                                       # nothing saved before yes
    done = turn(client, worker, "हाँ", sid=sid)
    assert done["state"] == "done"
    rows = entries(client, worker)
    assert len(rows) == 1
    meta = rows[0]["meta"]
    assert [m["name"] for m in meta["members"]] == ["सुनीता"] and meta["team"]["n"] == 2
    assert valid_chain(client, worker)
    with db.get_conn() as c:
        assert [m["name"] for m in gang.list_members(c, worker["id"])] == ["सुनीता"]   # added on commit
    turn(client, worker, "हाँ", sid=sid)
    assert len(entries(client, worker)) == 1                                   # exactly once


def test_team_utterance_known_member(client, worker):
    with db.get_conn() as c:
        gang.add_member(c, db.get_worker(c, worker["id"]), "Sunita", "wife")
    r, sid = _drive_team(client, worker, "Aaj main aur Sunita ne 8 ghante kaam kiya, 900 mile", "thekedar Suresh")
    assert r["state"] == "confirm" and r["tool"] == "log_team_work", r
    turn(client, worker, "haan", sid=sid)
    rows = entries(client, worker)
    assert len(rows) == 1 and rows[0]["meta"]["members"][0]["name"] == "Sunita"
    with db.get_conn() as c:
        assert len(gang.list_members(c, worker["id"])) == 1                    # not duplicated
    assert valid_chain(client, worker)


def test_team_utterance_hum_dono_and_cancel(client, worker):
    with db.get_conn() as c:
        gang.add_member(c, db.get_worker(c, worker["id"]), "Sunita", "wife")
    r, sid = _drive_team(client, worker, "hum dono ne aaj 8 ghante kaam kiya, 900 mile", "thekedar Suresh")
    assert r["state"] == "confirm" and r["tool"] == "log_team_work", r
    c = turn(client, worker, "cancel", sid=sid)
    assert c["state"] == "done"
    assert entries(client, worker) == []
    assert valid_chain(client, worker)


def test_solo_work_log_still_uses_log_work_entry(client, worker):
    r = turn(client, worker, "thekedar Suresh ne aaj 8 ghante kaam kiya 300 diye")
    assert r["state"] == "confirm" and r["tool"] == "log_work_entry"


def test_llm_path_team_descriptions_prefer_team_tool():
    from app import agent_tools
    import app.routes.gang  # noqa: F401
    assert "log_team_work" in agent_tools.TOOLS["log_work_entry"].description
    assert "PREFER" in agent_tools.TOOLS["log_team_work"].description
