"""utr: UPI reference number (UTR) on payments. Sarvam is mocked; no network.
Covers validation, offline rule parsing in several languages (digits and spoken digits), amounts and hours
unaffected, the LLM path, read-back (last four), the hash chain, duplicates, the proof meter, the complaint /
packet section, the full-record export and WhatsApp text entries."""
import itertools
import json

import pytest

from app import db, demo_reset, engagements, extractor, home_export, i18n, ledger, proof, sarvam, utr, utr_text
from test_whatsapp import fake, link, m_button, m_text, post  # noqa: F401  (fixtures + helpers of the WhatsApp tests)

_n = itertools.count(1)
RRN = "412345678901"
RRN2 = "512345678902"
BANK = "SBIN522233344455566"        # 19 letters+digits


@pytest.fixture()
def worker(client):
    r = client.post("/api/workers", json={"name": f"Utr Tester {next(_n)}", "language": "hi-IN", "city": "Bengaluru"})
    return r.json()


def pay(client, worker, amount=400, day="2026-12-04", **kw):
    body = {"worker_id": worker["id"], "entry_type": "payment", "amount_paid": amount, "work_date": day,
            "contractor": "Ravi", "site": "Hebbal", **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def work(client, worker, day="2026-12-01", **kw):
    body = {"worker_id": worker["id"], "work_date": day, "hours": 8, "amount_paid": 600, "contractor": "Ravi",
            "site": "Hebbal", **kw}
    r = client.post("/api/entries", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ validation

@pytest.mark.parametrize("raw,want", [
    (RRN, RRN), ("4123 4567 8901", RRN), ("4123-4567-8901", RRN), ("  412345678901 ", RRN),
    (BANK, BANK), (BANK.lower(), BANK), ("sbin 5222 3334 4455 566", BANK),
    ("A" * 16, "A" * 16), ("1" * 22, "1" * 22), ("Z9" * 11, "Z9" * 11),
])
def test_valid(raw, want):
    assert utr.normalize(raw) == want


@pytest.mark.parametrize("raw", [
    None, "", "12345", "41234567890", "4123456789012", "ABCDEFGHIJKL",    # 5, 11, 13 digits; 12 letters
    "A" * 15, "A" * 23, "1" * 23, "4123 4567 890!", "4123/4567/8901", "ref412345678901x" * 2,
])
def test_invalid(raw):
    assert utr.normalize(raw) is None


def test_mask_and_last4():
    assert utr.mask(RRN) == "••••8901" and utr.last4(RRN) == "8901" and utr.mask(None) == ""


def test_post_invalid_utr_is_a_clear_422(client, worker):
    r = client.post("/api/entries", json={"worker_id": worker["id"], "entry_type": "payment", "amount_paid": 100,
                                          "utr": "12345"})
    assert r.status_code == 422
    assert "12" in r.json()["message"] and "UTR" in r.json()["message"]
    # nothing was saved
    assert client.get(f"/api/workers/{worker['id']}/entries").json() == []


def test_valid_utr_is_normalised_into_meta(client, worker):
    e = pay(client, worker, utr="4123 4567 8901")
    assert e["meta"]["utr"] == RRN
    assert client.get(f"/api/workers/{worker['id']}/entries").json()[0]["meta"]["utr"] == RRN


def test_utr_optional_entries_unchanged(client, worker):
    e = pay(client, worker)
    assert not e["meta"]
    w = work(client, worker)
    assert not w["meta"]


def test_utr_dropped_when_no_money_received(client, worker):
    e = client.post("/api/entries", json={"worker_id": worker["id"], "entry_type": "advance", "advance": 100,
                                          "utr": RRN}).json()
    assert not (e["meta"] or {}).get("utr")
    w = client.post("/api/entries", json={"worker_id": worker["id"], "hours": 8, "amount_paid": 0,
                                          "amount_pending": 400, "utr": RRN}).json()
    assert not (w["meta"] or {}).get("utr")
    ok = work(client, worker, day="2026-12-02", utr=RRN)      # work day with money paid keeps it
    assert ok["meta"]["utr"] == RRN


def test_meta_utr_validated_too(client, worker):
    r = client.post("/api/entries", json={"worker_id": worker["id"], "entry_type": "payment", "amount_paid": 100,
                                          "meta": {"utr": "nope"}})
    assert r.status_code == 422
    e = client.post("/api/entries", json={"worker_id": worker["id"], "entry_type": "payment", "amount_paid": 100,
                                          "meta": {"utr": "4123 4567 8901", "x": 1}}).json()
    assert e["meta"] == {"utr": RRN, "x": 1}


# ------------------------------------------------------------------ rule parsing (offline)

def rx(text):
    return extractor.rule_extract(text)


BASE = {  # language: (day text with 8 hours and 400 paid)
    "hi": "आज 8 घंटे काम किया, 400 मिले",
    "en": "worked 8 hours today, got 400",
    "ro": "aaj 8 ghante kaam kiya 400 mile",
    "ta": "இன்று 8 மணி நேரம் வேலை செய்தேன், 400 கிடைத்தது",
    "bn": "আজ ৮ ঘণ্টা কাজ করেছি, ৪০০ পেয়েছি",
    "te": "ఈ రోజు 8 గంటలు పని చేశాను, 400 వచ్చింది",
    "mr": "आज ८ तास काम केले, ४०० मिळाले",
}
KEYWORD = {"hi": "UTR", "en": "reference", "ro": "utr", "ta": "யூடிஆர்", "bn": "ইউটিআর", "te": "యుటిఆర్", "mr": "यूटीआर"}
NATIVE_DIGITS = {"bn": "৪১২৩ ৪৫৬৭ ৮৯০১", "mr": "४१२३ ४५६७ ८९०१"}


@pytest.mark.parametrize("lang", list(BASE))
def test_amount_and_hours_unaffected_by_utr_digits(lang):
    plain = rx(BASE[lang])
    digits = NATIVE_DIGITS.get(lang, "4123 4567 8901")
    for text in (f"{BASE[lang]}, {KEYWORD[lang]} {digits}", f"{KEYWORD[lang]} {digits} {BASE[lang]}"):
        r = rx(text)
        assert r["utr"] == RRN, text
        for k in ("amount_paid", "amount_pending", "advance", "hours", "start_time", "end_time"):
            assert r[k] == plain[k], (text, k)
        assert r["amount_paid"] == 400 and r["hours"] == 8


@pytest.mark.parametrize("text,want_paid", [
    ("आज 400 मिले, UTR 4123 4567 8901", 400),
    ("got 400 by UPI, reference 412345678901", 400),
    ("aaj 400 mile UTR 412345678901", 400),
    ("400 मिले रेफरेंस नंबर 412345678901", 400),
    ("got 400, transaction id 412345678901", 400),
    ("Suresh ne 400 diye ref no 4123-4567-8901", 400),
    ("400 mile, UTR is 412345678901 300 baaki", 400),
    ("UTR 412345678901, 400 mile aur 300 baaki", 400),
    ("UTR: 412345678901 400 mile", 400),               # an amount right after the number keeps its meaning
])
def test_phrases_hi_en_romanised(text, want_paid):
    r = rx(text)
    assert r["utr"] == RRN
    assert r["amount_paid"] == want_paid


def test_trailing_amount_after_the_reference_is_kept():
    r = rx("UTR 412345678901 400 मिले 300 बाकी")
    assert r["utr"] == RRN and r["amount_paid"] == 400 and r["amount_pending"] == 300


def test_spoken_digits_hindi():
    r = rx("400 मिले यूटीआर चार एक दो तीन चार पाँच छह सात आठ नौ शून्य एक")
    assert r["utr"] == RRN and r["amount_paid"] == 400


def test_spoken_digits_english_romanised_and_double():
    assert rx("got 400 UTR four one two three four five six seven eight nine zero one")["utr"] == RRN
    assert rx("aaj 400 mile utr char ek do teen char paanch chhe saat aath nau shunya ek")["utr"] == RRN
    r = rx("got 400 reference double four one two three four five six seven eight nine zero")   # 44 + 10 digits
    assert r["utr"] == "441234567890" and r["amount_paid"] == 400


def test_spoken_digits_tamil_and_gujarati_native_words():
    ta = "யூடிஆர் நான்கு ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பூஜ்ஜியம் ஒன்று"
    assert rx(f"இன்று 8 மணி நேரம் வேலை செய்தேன், 400 கிடைத்தது, {ta}")["utr"] == RRN
    gu = "યુટીઆર ચાર એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ શૂન્ય એક"
    assert rx(f"આજે 400 મળ્યા {gu}")["utr"] == RRN


def test_alphanumeric_bank_utr():
    assert rx(f"got 400 by NEFT, UTR {BANK}")["utr"] == BANK
    assert rx(f"got 400 transaction id {BANK.lower()}")["utr"] == BANK


def test_no_keyword_no_utr_and_short_numbers_ignored():
    assert rx("got 400, 412345678901")["utr"] is None          # digits without a keyword are never guessed
    r = rx("got 400, ref 12345 for 8 hours")
    assert r["utr"] is None and r["amount_paid"] == 400        # too short to be an attempt: left alone
    r = rx("400 mile utr 12345678")                            # an attempt, but not valid: dropped
    assert r["utr"] is None and r["amount_paid"] == 400


def test_transcript_without_utr_unchanged_demo_lines():
    r = rx("आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी")
    assert r["utr"] is None and r["hours"] == 10 and r["amount_paid"] == 400 and r["amount_pending"] == 300


# ------------------------------------------------------------------ LLM path

@pytest.fixture()
def llm(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-123")
    box = {"json": {}, "prompts": []}

    def chat(messages, **kw):
        box["prompts"].append(messages)
        return json.dumps(box["json"])
    monkeypatch.setattr(sarvam, "chat", chat)
    return box


def test_llm_keeps_valid_utr_and_drops_invalid(llm):
    llm["json"] = {"entry_type": "payment", "amount_paid": 400, "utr": "4123 4567 8901"}
    d, src = extractor.extract("got 400 reference number was something", "en-IN")
    assert src == "llm" and d["utr"] == RRN and d["amount_paid"] == 400
    llm["json"] = {"entry_type": "payment", "amount_paid": 400, "utr": "12345"}
    d, _ = extractor.extract("got 400", "en-IN")
    assert d["utr"] is None and d["amount_paid"] == 400
    llm["json"] = {"entry_type": "payment", "amount_paid": 400}
    assert extractor.extract("got 400", "en-IN")[0]["utr"] is None


def test_llm_prompt_mentions_utr_and_never_sees_the_digits(llm):
    assert '"utr"' in extractor.SYSTEM_PROMPT and "NOT an amount" in extractor.SYSTEM_PROMPT
    llm["json"] = {"entry_type": "payment", "amount_paid": 400, "utr": "999999999999"}   # a model copy that disagrees
    d, _ = extractor.extract("got 400 UTR 412345678901", "en-IN")
    sent = llm["prompts"][-1][1]["content"]
    assert RRN not in sent and "412345678901" not in sent
    assert d["utr"] == RRN                       # the deterministic parse wins over the model's copy


# ------------------------------------------------------------------ read-back and confirm flow

def test_extract_endpoint_reads_back_last_four(client, worker):
    r = client.post("/api/extract", json={"worker_id": worker["id"], "language": "en-IN",
                                          "transcript": "got 400 by UPI, reference 412345678901"}).json()
    assert r["draft"]["utr"] == RRN and r["draft"]["amount_paid"] == 400
    assert "UTR ending 8 9 0 1" in r["confirmation_text"] or "UTR ending 8 9 0 1" in utr_text.ending("en-IN", RRN)
    hi = client.post("/api/extract", json={"worker_id": worker["id"], "language": "hi-IN",
                                           "transcript": "आज 400 मिले, UTR 4123 4567 8901"}).json()
    assert "8 9 0 1" in hi["confirmation_text"] and "आखिरी अंक" in hi["confirmation_text"]
    assert RRN not in hi["confirmation_text"]    # only the last four are spoken
    plain = client.post("/api/extract", json={"worker_id": worker["id"], "language": "hi-IN",
                                              "transcript": "आज 400 मिले"}).json()
    assert "UTR" not in plain["confirmation_text"]


def test_readback_text_in_all_12_languages():
    for code in utr_text.TEXT["ending"]:
        assert "8 9 0 1" in utr_text.ending(code, RRN)
    assert set(utr_text.TEXT["ending"]) == set(utr_text.TEXT["invalid"]) and len(utr_text.TEXT["ending"]) == 12
    assert i18n.confirmation_text("en-IN", {"amount_paid": 400, "utr": RRN}, 0).count("UTR ending") == 1


def test_confirm_then_save_roundtrip(client, worker):
    d = client.post("/api/extract", json={"worker_id": worker["id"], "language": "en-IN",
                                          "transcript": "got 400 by UPI, reference 412345678901"}).json()["draft"]
    body = {"worker_id": worker["id"], **d, "amount_paid": d["amount_paid"] or 0, "amount_pending": 0, "advance": 0}
    body = {k: v for k, v in body.items() if v is not None}
    saved = client.post("/api/entries", json=body).json()
    assert saved["entry_type"] == "payment" and saved["meta"]["utr"] == RRN and saved["amount_paid"] == 400


# ------------------------------------------------------------------ tamper evidence

def test_hash_chain_covers_utr(client, worker, conn):
    e = pay(client, worker, utr=RRN)
    pay(client, worker, amount=200, day="2026-12-05")
    assert ledger.verify(conn, worker["id"])["valid"]
    meta = json.dumps({"utr": RRN2}, sort_keys=True)
    conn.execute("UPDATE entries SET meta=? WHERE id=?", (meta, e["id"]))
    v = ledger.verify(conn, worker["id"])
    assert v["valid"] is False and v["broken_at"] == e["id"]
    conn.execute("UPDATE entries SET meta=? WHERE id=?", (json.dumps({"utr": RRN}, sort_keys=True), e["id"]))
    assert ledger.verify(conn, worker["id"])["valid"]
    conn.execute("UPDATE entries SET meta=NULL WHERE id=?", (e["id"],))     # removing it is detected too
    assert ledger.verify(conn, worker["id"])["valid"] is False


# ------------------------------------------------------------------ duplicates

def test_duplicate_utr_warning(client, worker, conn):
    first = pay(client, worker, day="2026-12-04", utr=RRN)
    second = pay(client, worker, day="2026-12-06", utr=RRN)      # saved (a warning, not a block)
    assert second["meta"]["utr"] == RRN
    d = utr.duplicate_of(conn, worker["id"], RRN, exclude_entry_id=second["id"])
    assert d["entry_id"] == first["id"] and d["work_date"] == "2026-12-04"
    assert utr.duplicate_of(conn, worker["id"], RRN, exclude_entry_id=first["id"]) is None   # the first has none before it
    r = client.get(f"/api/workers/{worker['id']}/utr/check", params={"utr": "4123 4567 8901"}).json()
    assert r["valid"] and r["utr"] == RRN and r["duplicate"]["work_date"] == "2026-12-04"
    r = client.get(f"/api/workers/{worker['id']}/utr/check", params={"utr": RRN2}).json()
    assert r["valid"] and r["duplicate"] is None
    bad = client.get(f"/api/workers/{worker['id']}/utr/check", params={"utr": "12"}).json()
    assert bad["valid"] is False and "12" in bad["message"]


# ------------------------------------------------------------------ proof meter

def card(client, conn, worker):
    eng = engagements.list_for(conn, worker["id"])[0]
    r = client.get(f"/api/proof/engagements/{eng['id']}")
    assert r.status_code == 200, r.text
    return eng, {c["key"]: c for c in r.json()["proof"]["checks"]}, r.json()["proof"]


def test_proof_upi_payment_transitions(client, conn, worker):
    work(client, worker, day="2026-12-01")
    eng, ch, _ = card(client, conn, worker)
    assert ch["upi_payment"]["status"] == "missing"
    # a payment WITHOUT a UTR changes nothing
    pay(client, worker, day="2026-12-02")
    assert card(client, conn, worker)[1]["upi_payment"]["status"] == "missing"
    # only the payer's UPI name known -> partial (existing rule)
    conn.execute("UPDATE engagements SET contractor_upi_name='RAVI KUMAR' WHERE id=?", (eng["id"],))
    assert card(client, conn, worker)[1]["upi_payment"]["status"] == "partial"
    # a payment with a valid UTR -> done
    pay(client, worker, day="2026-12-03", utr=RRN)
    _, ch, p = card(client, conn, worker)
    assert ch["upi_payment"]["status"] == "done" and ch["upi_payment"]["facts"]["utrs"] == 1
    assert p["utrs"][0]["utr"] == RRN


def test_proof_done_by_utr_alone_without_name_or_photo(client, conn, worker):
    work(client, worker, day="2026-12-01", utr=RRN)              # a work day paid by UPI, UTR on the day itself
    _, ch, _ = card(client, conn, worker)
    assert ch["upi_payment"]["status"] == "done"
    assert ch["upi_payment"]["value"] == "••••8901"


def test_demo_proof_unchanged_and_no_utr_seeded(client, conn):
    from app import identity
    demo_reset.demo_reset(conn)
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    assert utr.worker_utrs(conn, dw["id"]) == []                       # demo_reset restores a UTR-free record
    eng = [e for e in engagements.list_for(conn, dw["id"]) if e["site_name"] == "Sarjapur site"][0]
    a = proof.assess(conn, db.get_worker(conn, dw["id"]), eng, "en-IN")
    assert a["level"] == "strong" and a["score"] == 94 and a["utrs"] == []
    assert [c["key"] for c in a["checks"] if c["status"] != "done"] == ["voice_notes"]   # same single missing item
    assert {c["key"]: c["status"] for c in a["checks"]}["upi_payment"] == "done"         # by the receipt photo, as before


# ------------------------------------------------------------------ paperwork

def test_complaint_packet_section_and_export_list_utr(client, conn, worker):
    work(client, worker, day="2026-12-01")
    e = pay(client, worker, day="2026-12-03", utr=RRN)
    w = db.get_worker(conn, worker["id"])
    html = proof.section_html(conn, w, ["en-IN"])                  # what the complaint and the caseworker packet print
    assert RRN in html and "2026-12-03" in html
    page = client.get(f"/api/workers/{worker['id']}/complaint").text
    assert RRN in page
    export = home_export.render(conn, w)
    assert f"UTR {RRN}" in export and str(e["id"]) in export
    other = client.post("/api/workers", json={"name": "No Utr", "language": "hi-IN", "city": "Bengaluru"}).json()
    work(client, other)
    assert "UTR" not in home_export.render(conn, db.get_worker(conn, other["id"])).split("Ledger: every entry")[1].split("Evidence")[0]


# ------------------------------------------------------------------ voice agent / WhatsApp text

def test_voice_agent_text_turn_saves_utr(client, worker):
    def turn(text, sid=None):
        body = {"worker_id": worker["id"], "language": "en-IN", "text": text}
        if sid:
            body["session_id"] = sid
        r = client.post("/api/agent/turn", json=body)
        assert r.status_code == 200, r.text
        return r.json()
    r1 = turn("worked 8 hours today at Hebbal, got 400, reference 412345678901")
    sid = r1["session_id"]
    if r1["state"] == "need_info":
        r1 = turn("Suresh", sid)
    assert r1["state"] == "confirm", r1
    assert "UTR ending 8 9 0 1" in r1["reply_text"] and "400" in r1["reply_text"]
    assert RRN not in r1["reply_text"]
    assert turn("yes", sid)["state"] == "done"
    e = client.get(f"/api/workers/{worker['id']}/entries").json()[0]
    assert e["amount_paid"] == 400 and e["hours"] == 8 and e["meta"]["utr"] == RRN


def test_whatsapp_text_entry_gets_utr_for_free(client, worker, fake):   # noqa: F811
    wa = link(worker)
    post(client, m_text(wa, "thekedar Suresh ne aaj 8 ghante kaam kiya 400 diye, UTR 4123 4567 8901"))
    assert "8 9 0 1" in " ".join(fake.texts() + [str(i) for i in fake.interactive()])     # read-back: last four only
    assert client.get(f"/api/workers/{worker['id']}/entries").json() == []                # nothing saved before the yes
    post(client, m_button(wa, "yn:yes"))
    es = client.get(f"/api/workers/{worker['id']}/entries").json()
    assert len(es) == 1 and es[0]["amount_paid"] == 400 and es[0]["hours"] == 8 and es[0]["meta"]["utr"] == RRN
    assert client.get(f"/api/workers/{worker['id']}/verify").json()["valid"] is True


def test_demo_reset_removes_utrs_from_the_demo_worker(client, conn):
    from app import identity
    dw = identity.worker_by_hisaab_id(conn, identity.DEMO_HISAAB_ID)
    r = client.post("/api/entries", json={"worker_id": dw["id"], "entry_type": "payment", "amount_paid": 100, "utr": RRN})
    assert r.status_code == 200 and utr.worker_utrs(conn, dw["id"])
    demo_reset.demo_reset(conn)
    assert utr.worker_utrs(conn, dw["id"]) == []
