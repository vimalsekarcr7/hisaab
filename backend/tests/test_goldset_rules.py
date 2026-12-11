"""Regression floor: the rule parser must keep its measured accuracy on the text gold set
(eval/goldset/*.jsonl, ~212 hand-written utterances in 8 languages). No network.

Floors sit slightly below the numbers measured after the 2026-12-11 parser fixes (see eval/RESULTS.md), so a
change that silently breaks extraction in a language fails here. Raise them when the parser improves.
Skipped when the eval/ directory is not available (e.g. a Docker image built without it).
"""
import pathlib
import sys

import pytest

EVAL_DIR = pathlib.Path(__file__).resolve().parents[2] / "eval"
pytestmark = pytest.mark.skipif(not (EVAL_DIR / "goldset").is_dir(), reason="eval/goldset not present")

if EVAL_DIR.is_dir():
    sys.path.insert(0, str(EVAL_DIR))

from app import extractor  # noqa: E402

# (entry_type accuracy, amount exact-match): measured 100% on 2026-12-11 after the rule-parser fixes, floor = one miss
# below that (hi-IN has 37 rows, the others 25). NB the set was used while fixing, so this is a regression floor, not
# an out-of-sample estimate; see eval/RESULTS.md.
FLOORS = {
    "hi-IN": (0.97, 0.97), "bn-IN": (0.95, 0.95), "od-IN": (0.95, 0.95), "ta-IN": (0.95, 0.95),
    "te-IN": (0.95, 0.95), "kn-IN": (0.95, 0.95), "ml-IN": (0.95, 0.95), "en-IN": (0.95, 0.95),
}
MAX_HALLUCINATED = 0.02   # share of utterances where the parser outputs an amount nobody said


def _scores(lang):
    import scoring
    rows = scoring.load_goldset([lang])
    return rows, [scoring.score(r["expect"], extractor.Draft(**extractor.rule_extract(r["text"], scoring.EVAL_TODAY)).model_dump())
                  for r in rows]


def test_goldset_has_enough_utterances():
    import scoring
    rows = scoring.load_goldset()
    assert len(rows) >= 200
    assert {r["lang"] for r in rows} == set(scoring.LANGS)
    for r in rows:   # every row spells out all fields (null = must stay null)
        assert {"entry_type", "hours", "amount_paid", "amount_pending", "advance", "amount", "contractor"} <= set(r["expect"])


@pytest.mark.parametrize("lang", sorted(FLOORS))
def test_rule_parser_floor(lang):
    import scoring
    rows, sc = _scores(lang)
    agg = scoring.aggregate(sc)
    et_floor, amt_floor = FLOORS[lang]
    assert agg["entry_type"] >= et_floor, f"{lang} entry_type {agg['entry_type']} < {et_floor}"
    assert agg["amount"] >= amt_floor, f"{lang} amount exact-match {agg['amount']} < {amt_floor}"
    assert agg["hallucinated_amount"] <= MAX_HALLUCINATED, f"{lang} hallucinated amounts {agg['hallucinated_amount']}"
    assert agg["hours"] >= 0.95, f"{lang} hours {agg['hours']}"


def test_rule_parser_overall_floor():
    import scoring
    allsc = []
    for lang in FLOORS:
        allsc += _scores(lang)[1]
    agg = scoring.aggregate(allsc)
    assert agg["all_core"] >= 0.95, agg


# lang: new languages (Marathi, Gujarati, Punjabi, Assamese: 5 utterances each) and the Bhojpuri/Maithili/Magahi rows
# that go through the Hindi parser. Text only. Written while building the parser support, so this is a regression
# floor (all 100%), not an out-of-sample accuracy estimate; see docs/dev/LANGUAGES.md.
@pytest.mark.parametrize("lang", ["mr-IN", "gu-IN", "pa-IN", "as-IN", "hi-IN-dialect"])
def test_new_language_goldset(lang):
    import scoring
    rows, sc = _scores(lang)
    assert len(rows) >= 5
    agg = scoring.aggregate(sc)
    assert agg["entry_type"] == 1.0 and agg["amount"] == 1.0 and agg["hours"] == 1.0, agg
    assert agg["hallucinated_amount"] == 0.0 and agg["contractor"] >= 0.8, agg


def test_new_languages_are_not_in_the_published_eval_set():
    import scoring
    assert not set(scoring.NEW_LANGS) & set(scoring.LANGS)      # the 212-utterance eval numbers stay as measured
