# Hisaab accuracy evaluation

**Status: PARTIAL.** The gold set, synthetic audio (partly), runner and scoring are built and tested, but the
speech-to-text and LLM stages have **not been run**: the Sarvam account returned `402 No credits available`
while the audio was still being synthesised, so no STT or LLM call was ever made and the budget was stopped on
instruction. There are therefore **no WER, no noisy-audio, no LLM and no fast-model numbers yet**. Nothing below is
estimated or extrapolated.

## What exists

| Item | State |
|---|---|
| Gold set `eval/goldset/<lang>.jsonl` | Done: 212 hand-written utterances, 8 languages (hi-IN 37 incl. Hinglish and Bhojpuri-style, 25 each for the others). Exact expected fields per row; rows flagged `unsure` are ones where the annotator is less certain of the phrasing (a few "day before yesterday" and "told to leave" paraphrases). |
| TTS audio | Partial: 305 of 636 planned clips (bulbul:v3, speakers `shubh` male and `priya` female, plus 8 kHz telephone-band + pink-noise copies of `shubh`). Stopped at 402. Audio is git-ignored; `eval/audio/manifest.json` lists sha256 for the 305 that exist. |
| Runner `eval/run_eval.py` | Written, **not executed**. Same STT settings as `/api/transcribe`; rule / default LLM / fast model; rate limited; cached by audio sha256; hard call budget. |
| Offline rule-parser results | Measured (below). |
| Regression test `backend/tests/test_goldset_rules.py` | Done, no network, floors set from the measured numbers. |
| `GET /api/eval/summary`, `frontend/eval.html` | Done; the page shows the partial notice and the table below. |

To finish: restore Sarvam credits, then `python eval/make_audio.py` (resumes) and `python eval/run_eval.py`
inside the app image, then `python eval/make_report.py`. Estimated cost: about 330 remaining TTS calls, 636 STT
calls and up to 1,272 LLM calls (well under 2,500 in total).

## Measured: rule parser on the written utterances (no speech recognition, no network)

**Text-only rule-parser results, measured 2026-12-11** (`python eval/rules_only.py`, fixed "today" 2026-12-11). This is
an upper bound for the rule path: it removes speech-recognition errors entirely. The rule parser is what users get
whenever the Sarvam LLM is unavailable.

**Read the "after" column with care:** the 212 utterances were used to find and fix the bugs listed below, so 100% is
in-sample (a regression floor), not a prediction for unseen phrasing. The fixes are general (full number-word grammar
per language, paraphrase lists, stopword lists) and were spot-checked on about 50 extra sentences written afterwards
(same shapes, different words), but a truly held-out set of native-speaker phrasing is still needed.

| Language | n | Amount exact (before -> after) | Invented amount | Entry type | Hours | All core fields |
|---|---|---|---|---|---|---|
| hi-IN | 37 | 95% -> 100% | 0% -> 0% | 97% -> 100% | 97% -> 100% | 92% -> 100% |
| bn-IN | 25 | 88% -> 100% | 4% -> 0% | 92% -> 100% | 100% -> 100% | 84% -> 100% |
| od-IN | 25 | 88% -> 100% | 4% -> 0% | 84% -> 100% | 100% -> 100% | 76% -> 100% |
| ta-IN | 25 | 84% -> 100% | 0% -> 0% | 88% -> 100% | 100% -> 100% | 76% -> 100% |
| te-IN | 25 | 88% -> 100% | 0% -> 0% | 92% -> 100% | 100% -> 100% | 84% -> 100% |
| kn-IN | 25 | 92% -> 100% | 4% -> 0% | 92% -> 100% | 100% -> 100% | 84% -> 100% |
| ml-IN | 25 | 88% -> 100% | 0% -> 0% | 92% -> 100% | 100% -> 100% | 80% -> 100% |
| en-IN | 25 | 88% -> 100% | 0% -> 0% | 88% -> 100% | 100% -> 100% | 80% -> 100% |
| **All** | 212 | 89% -> **100%** | 1.4% -> **0%** | 91% -> **100%** | 99.5% -> **100%** | 83% -> **100%** |

Definitions: *Amount exact* = paid, pending, advance and kharchi/deduction amount all equal what was said (null stays
null). *Invented amount* = an entry holds a rupee value nobody said. *All core* = entry type, amounts and hours all right.
Contractor name 100% (was 88-100%), date 100%, site 100%, null-field violations 0%. Raw numbers: `eval/results/2026-12-11.json`.

## Error patterns found in the rule parser, and what fixed them (2026-12-11)

1. **Native-script number words** (`দুই হাজার` read as 1000, `পাঁচশো`, `ஐநூறு`, `ఐదు వందల`, `ಐನೂರು`, `അഞ്ഞൂറ്`, `আড়াইশো`):
   fixed by the new `backend/app/rule_numbers.py`, which composes multiplicand x multiplier (+ remainder, + fractions
   dedh/dhai/saade/sawa/paune and their Bengali/Odia/Dravidian equivalents) for Hindi/Bhojpuri, Bengali, Odia, Tamil,
   Telugu, Kannada, Malayalam and English, including fused forms (`இரண்டாயிரம்`, `ಐನೂರು`, `രണ്ടായിരം`) and glued ones
   (`পাঁচশো`, `ପାଞ୍ଚଶହ`). Unit words with no multiplier ("do", "ek", "teen baje") are left alone; a unit word right
   before an hours word ("दस घंटा", "eight hours") becomes the digit.
2. **Told-to-leave / deduction paraphrases** in od, ta, te, kn, ml, en ("asked me to leave", "cut 500 from my pay",
   `பிடித்துக்கொண்டார்`, `కట్ చేశారు`) and the invented contractor (`ଆଜି`, `இன்று`, `నన్ను`, `ನನ್ನನ್ನು`, `asked me`,
   `cut`): added the phrasings and a per-language stopword list (pronouns, date words, verbs, particles, number and
   keyword words, clause-final verb endings); the name is never taken from those. The English two-word name now needs a
   really capitalised second word.
3. **No work** in Bhojpuri (`काम ना मिलल`) and English ("did not get any work"), plus Bengali `কাজ ছিল না`, Odia
   `କାମ ନ ଥିଲା`, Kannada `ಕೆಲಸ ಇರಲಿಲ್ಲ`.
4. **Day before yesterday**: added English ("the day before yesterday", "two days ago") and more spellings; also fixed a
   real bug found on the way: the Bengali word `কাল` (yesterday) matched inside `সকাল` (morning), so every Bengali
   "7 am to 5 pm" entry was dated yesterday. Date words now need Indic word boundaries.
5. **Agglutinated advance** (`அட்வான்ஸும்`, `அட்வான்ஸாக`, `അഡ്വാൻസും`, `അഡ്വാൻസായി`): keywords that end in a virama also
   match as a stem. Also added Odia/Bhojpuri "received" verbs (`ମିଳିଲା`, `मिलल`, `दिहलन`) that were missing.
6. **Glued case suffixes on names**: Odia `ବିଜୟଙ୍କଠାରୁ` -> `ବିଜୟ`; Tamil `மோகனிடம்` -> `மோகன்`; Malayalam `മോഹനിൽ` ->
   `മോഹൻ`.

Not fixed: Telugu/Kannada glued case suffixes on names (`...ಗೆ`, `...ని`) are not stripped (those languages usually
put the postposition in a separate word); rare irregular compound numbers (e.g. Tamil/Malayalam 21-99 beyond the tens
as a single fused word) are not covered; romanized Dravidian/Bengali/Odia text is not supported by the rule parser.

## Caveats

- 212 utterances is a smoke test, not a benchmark; differences of a few points are noise.
- The gold text was written by an AI assistant, not by native speakers. It is in native script and checked for
  consistency, but dialect, code-mixing and register are idealised. Native-speaker review is needed.
- Synthetic TTS speech is far easier than real migrant speech; real-world accuracy will be lower. The real next step is
  a consented set of recorded speech from partner organisations (300-500 clips per language) scored with the same code.
- The rule-parser floors in the regression test are based on the text results above (one miss below 100%), not on speech.

## Mini live run (11 Dec 2026)

After Sarvam credits were topped up, a deliberately small live run (2 utterances per language,
2 voices clean + 1 telephone-band noisy = 48 synthetic clips, ~132 Sarvam calls) went through the real
pipeline. Full tables: [RESULTS_tables.md](RESULTS_tables.md); machine-readable: `results/2026-12-11.json`.

Headline (clean audio, 32 clips): speech-to-text WER 4% (CER 2%); amount exact-match 100% for rules,
sarvam-105b and the fast conversational model; invented amounts 0%; hours 97% / 100% / 94%
(the fast model added one spurious hour value in Kannada); STT p50 0.4 s; extraction p50 5.1 s
(105b) vs 0.4 s (fast model). Noisy telephone-band audio (16 clips): WER 5%, amounts still 100%.

Caveats: far too small to be a benchmark; synthetic TTS speech is much easier than real migrant
speech (published out-of-region dialect WERs are 55-65%); the goldset was written by an AI, not native
speakers. Next step: consented real recordings from partner helpdesks, 300-500 clips per language.
