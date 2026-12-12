"""slip: weekly / monthly wage slip. Period maths, running balance, opening balance carried in, equality with the
Home "you are owed" figure, the printable page in 12 languages, the signed link, and opening it by voice."""
import itertools
import re
import string
from html import escape
from datetime import date, timedelta

import pytest

from app import db, demo_reset, identity, ledger, slip, slip_text, voice_agent, voicenav, whatsapp

_n = itertools.count(1)
LANGS = ("hi-IN", "bn-IN", "od-IN", "ta-IN", "te-IN", "kn-IN", "ml-IN", "en-IN", "mr-IN", "gu-IN", "pa-IN", "as-IN")


def new_worker(client, conn, lang="hi-IN"):
    w = client.post("/api/workers", json={"name": f"Slip Tester {next(_n)}", "language": lang, "city": "Pune",
                                          "phone": "9876543210"}).json()
    return db.get_worker(conn, w["id"])


def add(conn, w, d, **kw):
    return ledger.save_entry(conn, w, {"work_date": d, **kw})


# ------------------------------------------------------------------ periods

def test_week_is_monday_to_sunday():
    assert slip.period_range("week", date(2026, 12, 10)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert slip.period_range("week", date(2026, 12, 7)) == (date(2026, 12, 7), date(2026, 12, 13))
    assert slip.period_range("week", date(2026, 12, 13)) == (date(2026, 12, 7), date(2026, 12, 13))


def test_month_and_shift_across_years():
    assert slip.period_range("month", date(2026, 2, 14)) == (date(2026, 2, 1), date(2026, 2, 28))
    assert slip.period_range("month", date(2028, 2, 14)) == (date(2028, 2, 1), date(2028, 2, 29))
    assert slip.shift("month", date(2026, 1, 1), -1) == date(2025, 12, 1)
    assert slip.shift("month", date(2026, 12, 1), 1) == date(2027, 1, 1)
    assert slip.shift("week", date(2026, 12, 7), -1) == date(2026, 11, 30)


def test_parse_ref():
    assert slip.parse_ref("2026-12-09") == date(2026, 12, 9)
    assert slip.parse_ref("2026-12") == date(2026, 12, 1)
    assert slip.parse_ref("nonsense") is None and slip.parse_ref(None) is None


def test_money_uses_indian_grouping():
    assert slip.money(4050) == "₹4,050"
    assert slip.money(115000) == "₹1,15,000"
    assert slip.money(-350) == "-₹350"
    assert slip.money(0) == "₹0"


# ------------------------------------------------------------------ maths

def test_rows_running_balance_and_opening(client, conn):
    w = new_worker(client, conn)
    add(conn, w, "2026-11-25", hours=8, amount_paid=0, amount_pending=700)        # before the week: +700
    add(conn, w, "2026-11-28", entry_type="payment", amount_paid=200)             # before the week: -200
    add(conn, w, "2026-11-30", hours=8, amount_paid=500, amount_pending=200)      # Mon: earned 700, got 500
    add(conn, w, "2026-12-01", hours=8, amount_paid=0, amount_pending=700, advance=300)   # Tue: earned 700, adv 300
    add(conn, w, "2026-12-02", entry_type="kharchi", amount=100)                  # Wed: kharchi 100
    add(conn, w, "2026-12-03", entry_type="deduction", amount=50, meta={"reason": "tools"})  # Thu: cut 50
    add(conn, w, "2026-12-04", entry_type="no_work")                              # Fri: nothing
    add(conn, w, "2026-12-09", hours=8, amount_paid=700)                          # next week: not in the slip
    d = slip.build(conn, w, "week", date(2026, 12, 2), today=date(2026, 12, 12))
    assert (d["start"], d["end"]) == ("2026-11-30", "2026-12-06")
    assert d["opening"] == 500
    assert [r["date"] for r in d["rows"]] == ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
    assert [r["balance"] for r in d["rows"]] == [700, 1100, 1000, 950, 950]
    t = d["totals"]
    assert (t["earned"], t["received"], t["cut"], t["advance"], t["kharchi"], t["paid"]) == (1400, 900, 50, 300, 100, 500)
    assert d["closing"] == d["opening"] + t["earned"] - t["received"] - t["cut"] == 950
    assert d["days_worked"] == 2
    assert not d["is_current"] and d["has_next"]
    kinds = {k for r in d["rows"] for k, _ in r["kinds"]}
    assert {"work", "paid", "advance", "kharchi", "cut", "no_work"} <= kinds


def test_month_slip_and_empty_period(client, conn):
    w = new_worker(client, conn, "en-IN")
    add(conn, w, "2026-10-30", hours=8, amount_paid=0, amount_pending=600)
    add(conn, w, "2026-11-03", hours=8, amount_paid=600)
    d = slip.build(conn, w, "month", date(2026, 11, 20), today=date(2026, 12, 12))
    assert (d["start"], d["end"]) == ("2026-11-01", "2026-11-30")
    assert d["opening"] == 600 and d["closing"] == 600 and d["days_worked"] == 1
    e = slip.build(conn, w, "month", date(2026, 9, 1), today=date(2026, 12, 12))
    assert e["rows"] == [] and e["closing"] == 0
    assert "no entries" in e["spoken"].lower()


def test_current_period_closing_equals_home_owed(client, conn):
    """The balance on the slip is the same number as 'you are owed' on Home (same money model)."""
    w = new_worker(client, conn)
    today = date.today()
    for i, kw in enumerate([dict(hours=8, amount_paid=400, amount_pending=300), dict(hours=6, amount_paid=0),
                            dict(entry_type="payment", amount_paid=250), dict(hours=8, amount_paid=0, advance=150),
                            dict(entry_type="withheld", amount=120)]):
        add(conn, w, (today - timedelta(days=40 - i * 9)).isoformat(), **kw)
    for kind in ("week", "month"):
        d = slip.build(conn, w, kind, today, today=today)
        assert d["is_current"]
        assert d["closing"] == pytest.approx(ledger.summary(conn, w)["net_owed"])


def test_demo_diary_slip_matches_home(client, conn):
    demo_reset.demo_reset(conn)
    dw = db.get_worker(conn, identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)["id"])
    owed = ledger.summary(conn, dw)["net_owed"]
    for kind in ("week", "month"):
        d = slip.build(conn, dw, kind)
        assert d["closing"] == pytest.approx(owed)
        assert d["chain"]["valid"]


# ------------------------------------------------------------------ texts

def _fields(s):
    return {f for _, f, _, _ in string.Formatter().parse(s) if f}


def test_every_language_has_every_key_with_the_same_placeholders():
    en = slip_text._BY_LANG["en-IN"]
    for lang in LANGS:
        table = slip_text._BY_LANG[lang]
        missing = set(en) - set(table) - {"fingerprint"}
        assert not missing, (lang, missing)
        for k, v in table.items():
            assert _fields(v) == _fields(en[k]), (lang, k)


@pytest.mark.parametrize("lang", LANGS)
def test_page_in_every_language(client, conn, lang):
    w = new_worker(client, conn, lang)
    add(conn, w, (date.today() - timedelta(days=1)).isoformat(), hours=8, amount_paid=300, amount_pending=400)
    data = slip.build(conn, w, "month", date.today())
    html = slip.render_html(data, lang)
    assert slip_text.tt(lang, "title") in html
    assert "Wage slip" in html                       # English alongside, for the office / contractor
    assert slip.money(data["closing"]) in html
    assert escape(slip_text.tt(lang, "own_record")) in html
    assert "<script" not in html.lower()
    assert data["spoken"] and data["share_text"] and "₹" not in data["spoken"]
    if lang != "en-IN":
        assert "Work money" in data["share_text"]


def test_page_escapes_names(client, conn):
    w = new_worker(client, conn)
    add(conn, w, date.today().isoformat(), hours=8, amount_paid=100, contractor="<b>Evil</b>")
    html = slip.render_html(slip.build(conn, w, "week"), "hi-IN")
    assert "<b>Evil</b>" not in html and "&lt;b&gt;Evil&lt;/b&gt;" in html


def test_negative_balance_says_took_more(client, conn):
    w = new_worker(client, conn, "en-IN")
    add(conn, w, date.today().isoformat(), entry_type="advance", advance=900)
    d = slip.build(conn, w, "week")
    assert d["closing"] == -900
    assert "You took 900 rupees more" in d["spoken"] and "₹" not in d["spoken"]
    assert "You took more by" in slip.render_html(d, "en-IN")


# ------------------------------------------------------------------ HTTP

def test_api_json_labels_and_signed_link(client, conn):
    w = new_worker(client, conn)
    add(conn, w, date.today().isoformat(), hours=8, amount_paid=200, amount_pending=500)
    r = client.get(f"/api/workers/{w['id']}/slip", params={"period": "month", "language": "ta-IN"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["language"] == "ta-IN" and j["labels"]["title"] == slip_text.tt("ta-IN", "title")
    assert j["kind"] == "month" and j["is_current"] and j["closing"] == 500
    r = client.post(f"/api/workers/{w['id']}/slip/link", json={"period": "week", "language": "en-IN"})
    assert r.status_code == 200
    url = r.json()["url"]
    assert url.startswith("/api/slip/view/")
    page = client.get(url)
    assert page.status_code == 200 and "Wage slip" in page.text and "₹500" in page.text
    assert page.headers["cache-control"] == "no-store"


def test_link_rejects_bad_and_foreign_tokens(client, conn):
    w = new_worker(client, conn)
    assert client.get("/api/slip/view/not-a-token").status_code == 403
    other = whatsapp.make_token(w["id"], "home_export", 600)
    assert client.get(f"/api/slip/view/{other}").status_code == 403
    expired = whatsapp.make_token(w["id"], "slip:week::hi-IN", -5)
    assert client.get(f"/api/slip/view/{expired}").status_code == 403


def test_unknown_period_falls_back_to_week(client, conn):
    w = new_worker(client, conn)
    j = client.get(f"/api/workers/{w['id']}/slip", params={"period": "year"}).json()
    assert j["kind"] == "week"


# ------------------------------------------------------------------ voice

@pytest.mark.parametrize("text,period", [
    ("इस महीने की पर्ची दिखाओ", "month"), ("पर्ची खोलो", None), ("पिछले हफ़्ते की पर्ची दिखाओ", "last_week"),
    ("पिछले महीने की पर्ची दिखाओ", "last_month"), ("open wage slip", None), ("show last month slip", "last_month"),
    ("is mahine ki parchi dikhao", "month"), ("show this month's slip", "month"),
    ("open last month's wage slip", "last_month"),
])
def test_voice_opens_slip_with_period(client, conn, text, period):
    assert voicenav.match_screen(text) == "slip"
    assert slip.voice_period(text) == period
    w = new_worker(client, conn)
    r = voice_agent.process(conn, w, voice_agent.new_state(), text, "hi-IN", key_set=False)
    ui = r.ui if hasattr(r, "ui") else r["ui"]
    assert ui.get("go") == "slip"
    assert ui.get("slip_period") == period


def test_bare_name_opens_slip_and_balance_words_still_route_to_balance(client, conn):
    assert voicenav.match_screen("हिसाब पर्ची", bare=True) == "slip"
    assert voicenav.match_screen("मेरा हिसाब बताओ") is None


def test_slip_is_a_voice_screen_with_12_titles():
    from app import agent_tools
    assert "slip" in agent_tools.SCREEN_LABELS
    assert set(agent_tools.SCREEN_LABELS["slip"]) >= set(LANGS)


def test_frontend_strings_match_backend():
    import json
    import pathlib
    src = pathlib.Path(__file__).resolve().parents[2] / "frontend/js/features/slip-strings.js"
    body = re.search(r"STRINGS = (\{.*\});", src.read_text(encoding="utf-8"), re.S).group(1)
    js = json.loads(body)
    for lang in LANGS:
        assert js["slip_more"][lang] == slip_text.tt(lang, "title")
        assert js["slip_home"][lang] == slip_text.tt(lang, "this_week")


def test_same_contractor_listed_once_with_the_fuller_name(client, conn):
    w = new_worker(client, conn)
    add(conn, w, date.today().isoformat(), hours=8, amount_paid=100, contractor="Suresh")
    add(conn, w, date.today().isoformat(), hours=8, amount_paid=100, contractor="Suresh Yadav")
    names = slip.build(conn, w, "week")["contractors"]
    assert len(names) == 1 and names[0].startswith("Suresh")       # one person, listed once


def test_week_label_carries_the_year():
    d = {"kind": "week", "start": "2026-12-07", "end": "2026-12-13"}
    assert slip.period_label("en-IN", d) == "Week 7 December – 13 December 2026"
