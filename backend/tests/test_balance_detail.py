from app import voice_agent as va, agent_tools as at
import pytest

QS = ["How much money have I earned?", "How much did I earn?", "How much is pending?", "How much was I paid?",
      "How many days did I work?", "How many hours did I work?", "मैंने कितना कमाया?", "कितने दिन काम किया?",
      "kitna kamaya maine", "কত টাকা আয় করেছি?", "நான் எவ்வளவு சம்பாதித்தேன்?", "ನಾನು ಎಷ್ಟು ಸಂಪಾದಿಸಿದೆ?",
      "How much advance did I take?", "What is my total?"]

@pytest.mark.parametrize("q", QS)
def test_routes_to_balance(q):
    assert (va.rule_intent(q) or {}).get("intent") == "balance", q

@pytest.mark.parametrize("q", ["What is my balance?", "How much am I owed?", "मेरा कितना बाकी है?", "open ledger",
                               "Today I worked 8 hours, got 600"])
def test_unchanged(q):
    r = va.rule_intent(q) or {}
    if "balance" in q or "owed" in q or "बाकी" in q:
        assert r.get("intent") == "balance"
    else:
        assert r.get("intent") != "balance"

def test_detail_answer():
    s = {"days_worked": 10, "total_hours": 90, "total_earned": 7000, "total_paid": 5000, "total_pending": 2000,
         "total_advance": 500, "net_owed": 1500, "underpaid_days": 0, "total_shortfall": 0}
    en = at._balance_detail("en-IN", s, "How much did I earn?")
    print(en)
    assert "7,000" in en or "7000" in en
    assert "pending" in en and "owes you" in en
    hi = at._balance_detail("hi-IN", s, "मैंने कितना कमाया?")
    print(hi); assert "कमाई" in hi and "बाकी" in hi
    p = at._balance_detail("en-IN", s, "How much is pending?")
    assert "earned" not in p and "pending" in p
    assert at._wants_detail("How much is pending?") and not at._wants_detail("How much am I owed?")
