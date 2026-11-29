from datetime import date, timedelta

import pytest

from app import extractor
from app.samples import SAMPLES

TODAY = date(2026, 11, 29)


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["id"] for s in SAMPLES])
def test_rule_parser_handles_every_sample(sample):
    got = extractor.rule_extract(sample["transcript"], TODAY)
    exp = dict(sample["expect"])
    offset = exp.pop("day_offset")
    for field, value in exp.items():
        assert got[field] == value, f"{sample['id']} {field}: {got[field]!r} != {value!r}"
    assert got["work_date"] == (TODAY + timedelta(days=offset)).isoformat()


def test_unknown_fields_are_none_not_invented():
    got = extractor.rule_extract("Aaj kaam kiya.", TODAY)
    for f in ("site", "contractor", "start_time", "end_time", "hours",
              "amount_paid", "amount_pending", "advance"):
        assert got[f] is None
    assert got["work_date"] == "2026-11-29"


def test_number_without_keyword_is_ignored():
    assert extractor.rule_extract("Aaj 500 rupaye kaam", TODAY)["amount_paid"] is None


def test_explicit_hours():
    assert extractor.rule_extract("aaj 10 ghante kaam kiya", TODAY)["hours"] == 10.0


def test_native_digits_converted():
    assert extractor.normalize_digits("৫০০ ୩୦୦ ४००") == "500 300 400"


def test_missing_fields():
    d = extractor.rule_extract("Aaj kaam kiya", TODAY)
    assert "amount_paid" in extractor.missing_fields(d)


def test_llm_json_parsing_strips_think_and_fences():
    raw = '<think>hmm {x}</think>\n```json\n{"hours": 9, "site": "A"}\n```\nthanks'
    assert extractor._parse_llm_json(raw) == {"hours": 9, "site": "A"}


def test_draft_validation_rejects_bad_time():
    with pytest.raises(Exception):
        extractor.Draft(start_time="25:99")


def test_extract_falls_back_to_rules_without_key():
    draft, source = extractor.extract(SAMPLES[0]["transcript"], "hi-IN", TODAY)
    assert source == "rules" and draft["amount_paid"] == 400.0


def test_llm_failure_falls_back_to_rules(monkeypatch):
    from app import sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: "not json at all")
    draft, source = extractor.extract(SAMPLES[0]["transcript"], "hi-IN", TODAY)
    assert source == "rules"


def test_llm_path_used_when_valid(monkeypatch):
    from app import sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"hours": 8, "amount_paid": "700", "site": null}')
    draft, source = extractor.extract("x", "hi-IN", TODAY)
    assert source == "llm" and draft["amount_paid"] == 700.0 and draft["site"] is None


def test_llm_gets_room_to_reason(monkeypatch):
    # sarvam-105b spends 1-2k tokens reasoning; a small cap returns empty content
    from app import sarvam
    seen = {}
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: seen.update(k) or '{"hours": 8}')
    extractor.extract("x", "hi-IN", TODAY)
    assert seen.get("max_tokens", 0) >= 3000


def test_dravidian_name_before_contractor_title():
    d = extractor.rule_extract("இன்று ராஜு மேஸ்திரி 400 ரூபாய் கொடுத்தார். 200 ரூபாய் பாக்கி.", TODAY)
    assert d["contractor"] == "ராஜு" and d["amount_paid"] == 400.0 and d["amount_pending"] == 200.0


def test_dravidian_contractor_not_a_verb():
    d = extractor.rule_extract("மேஸ்திரி கொடுத்தார் 400 ரூபாய்", TODAY)
    assert d["contractor"] is None and d["amount_paid"] == 400.0


def test_tamil_day_before_yesterday_not_yesterday():
    d = extractor.rule_extract("நேற்று முன்தினம் 8 மணி நேரம் வேலை, 600 ரூபாய் கிடைத்தது", TODAY)
    assert d["work_date"] == (TODAY - timedelta(days=2)).isoformat() and d["hours"] == 8.0


@pytest.mark.parametrize("text,hours", [
    ("இன்று 9 மணி நேரம் வேலை செய்தேன்", 9.0),
    ("ఈరోజు 10 గంటలు పని చేశాను", 10.0),
    ("ಇಂದು 8 ಗಂಟೆ ಕೆಲಸ ಮಾಡಿದೆ", 8.0),
    ("ഇന്ന് 7 മണിക്കൂർ ജോലി ചെയ്തു", 7.0),
])
def test_dravidian_hours_only(text, hours):
    d = extractor.rule_extract(text, TODAY)
    assert d["hours"] == hours and d["work_date"] == TODAY.isoformat()


@pytest.mark.parametrize("lang", ["ta-IN", "te-IN", "kn-IN", "ml-IN"])
def test_dravidian_texts_have_no_english_fallback(lang):
    from app import i18n
    draft = {"work_date": "2026-11-29", "hours": 10, "amount_paid": 400, "amount_pending": 200}
    txt = i18n.confirmation_text(lang, draft, 175)
    assert "rupees" not in txt and "November" not in txt and "175" in txt
    summ = {"days_worked": 3, "total_hours": 30, "total_paid": 1200, "total_pending": 600,
            "total_advance": 100, "net_owed": 500, "underpaid_days": 2, "total_shortfall": 350}
    assert "rupees" not in i18n.spoken_summary(lang, summ)
    assert "I request" not in i18n.statement(lang, {"name": "Selvi", "city": "Chennai"}, summ, "a", "b")


def test_llm_contractor_titles_are_stripped(monkeypatch):
    from app import sarvam
    monkeypatch.setenv("SARVAM_API_KEY", "sk_test")
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"hours": 9, "contractor": "ಮೇಸ್ತ್ರಿ ಸುರೇಶ್"}')
    assert extractor.extract("x", "kn-IN", TODAY)[0]["contractor"] == "ಸುರೇಶ್"
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"hours": 9, "contractor": "Suresh thekedar"}')
    assert extractor.extract("x", "hi-IN", TODAY)[0]["contractor"] == "Suresh"
    monkeypatch.setattr(sarvam, "chat", lambda *a, **k: '{"hours": 9, "contractor": "mestri"}')
    assert extractor.extract("x", "hi-IN", TODAY)[0]["contractor"] is None
