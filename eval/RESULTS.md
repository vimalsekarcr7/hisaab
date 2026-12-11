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

This is an upper bound for the rule path: it removes speech-recognition errors entirely.

| Language | n | Amount exact | Invented amount | Entry type | Hours | All core fields |
|---|---|---|---|---|---|---|
| hi-IN | 37 | 95% | 0% | 97% | 97% | 92% |
| bn-IN | 25 | 88% | 4% | 92% | 100% | 84% |
| od-IN | 25 | 88% | 4% | 84% | 100% | 76% |
| ta-IN | 25 | 84% | 0% | 88% | 100% | 76% |
| te-IN | 25 | 88% | 0% | 92% | 100% | 84% |
| kn-IN | 25 | 92% | 4% | 92% | 100% | 84% |
| ml-IN | 25 | 88% | 0% | 92% | 100% | 80% |
| en-IN | 25 | 88% | 0% | 88% | 100% | 80% |
| **All** | 212 | **89%** | **1.4%** | **91%** | **99.5%** | **83%** |

Definitions: *Amount exact* = paid, pending, advance and kharchi/deduction amount all equal what was said (null stays
null). *Invented amount* = an entry holds a rupee value nobody said. *All core* = entry type, amounts and hours all right.

## Error patterns found in the rule parser (for the extractor owner; not fixed here)

1. **Native-script number words are not parsed outside Hindi.** "two thousand" becomes 1000 in Bengali (`দুই হাজার`),
   Odia (`ଦୁଇ ହଜାର`) and Kannada (`ಎರಡು ಸಾವಿರ`): the multiplier is read without its multiplicand. This is the only
   source of an *invented amount* (a wrong rupee value). Tamil/Telugu/Malayalam/English "two thousand" gives no amount.
   "500" as a word (`পাঁচশো`, `ஐநூறு`, `ఐదు వందల`, `ಐನೂರು`, `അഞ്ഞൂറ്`, `five hundred` after other numbers) and
   "two and a half hundred" (`আড়াইশো`) are missed in most languages, so the amount stays null.
2. **"Told to leave" paraphrases are not recognised** (Odia, Tamil, Telugu, Kannada, Malayalam, English), and a wrong
   contractor is invented from the nearest word: `ଆଜି`, `ମୋତେ`, `இன்று`, `என்னை`, `నన్ను`, `ನನ್ನನ್ನು`, `ഇന്ന്`, `asked me`.
   Same for deduction phrasing ("cut 500 from my pay", `பிடித்துக்கொண்டார்`, `కట్ చేశారు`): contractor becomes `cut`,
   `வந்ததால்`, `వచ్చానని`, and English "cut 500" is classed as a payment.
3. **"No work" in Bhojpuri/English** (`काम ना मिलल`, "did not get any work today") is read as a work entry.
4. **"Day before yesterday"** is missed in Bengali, Odia, Kannada, English (date stays today).
5. **Combined advance in Tamil/Malayalam** (`அட்வான்ஸும்`, `അഡ്വാൻസും`): the suffixed word is not matched, advance null.
6. **Odia name suffix** `ବିଜୟଙ୍କଠାରୁ` is kept whole as the contractor name.

## Caveats

- 212 utterances is a smoke test, not a benchmark; differences of a few points are noise.
- The gold text was written by an AI assistant, not by native speakers. It is in native script and checked for
  consistency, but dialect, code-mixing and register are idealised. Native-speaker review is needed.
- Synthetic TTS speech is far easier than real migrant speech; real-world accuracy will be lower. The real next step is
  a consented set of recorded speech from partner organisations (300-500 clips per language) scored with the same code.
- The rule-parser floors in the regression test are based on the text results above, not on speech.
