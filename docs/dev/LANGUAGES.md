# Languages

Hisaab speaks 12 worker languages: the original eight (Hindi, Bengali, Odia, Tamil, Telugu, Kannada, Malayalam,
English) and, added by the `lang` feature, **Marathi (mr-IN), Gujarati (gu-IN), Punjabi (pa-IN) and Assamese
(as-IN)**. Bhojpuri, Maithili and Magahi speakers use the Hindi option (see "Dialects" below).

## 1. What Sarvam supports today (verified, not assumed)

Read from the official docs on **2026-12-11** (no API calls were made, no key used):

| Capability | Page read | Languages |
|---|---|---|
| Speech to text, Saaras (`saaras:v4`) | https://docs.sarvam.ai/api-reference-docs/getting-started/models/saaras | 23 codes: hi-IN bn-IN kn-IN ml-IN mr-IN od-IN pa-IN ta-IN te-IN en-IN gu-IN **as-IN** ur-IN ne-IN **kok-IN** ks-IN sd-IN sa-IN **sat-IN** mni-IN **brx-IN** **mai-IN** doi-IN. `language_code` is optional; `unknown` or omitted means auto-detect |
| Text to speech, Bulbul (`bulbul:v3`, v4 Flash) | https://docs.sarvam.ai/api-reference-docs/getting-started/models/bulbul | **11 codes only**: hi-IN en-IN bn-IN gu-IN kn-IN mr-IN pa-IN ta-IN te-IN ml-IN od-IN. 37 named speakers on v3 (default `shubh`); v4 Flash uses 200+ persona ids that are not valid on v3 |
| Translate, `sarvam-translate:v1` | https://docs.sarvam.ai/api-reference-docs/getting-started/models/sarvam-translate | all 22 scheduled languages + English (as-IN, brx-IN, doi-IN, gu-IN, kok-IN, mai-IN, mni-IN, mr-IN, ne-IN, pa-IN, sa-IN, sat-IN, sd-IN, ur-IN, ks-IN and the rest), bidirectional |
| Chat, `sarvam-105b` | https://docs.sarvam.ai/api-reference-docs/getting-started/models/sarvam-105b | page says "10 most-spoken Indian languages + English; native script, romanized and code-mixed input" and does not list them. Not used as a gate |

Consequences (the rule was: add a language end to end only where STT supports it; if TTS does not, use on-screen text
plus browser speech; if Translate does not, note it for the complaint):

| Language | STT | TTS | Translate | What we did |
|---|---|---|---|---|
| Marathi mr-IN | yes | yes | yes | full: UI, read-back voice, complaint |
| Gujarati gu-IN | yes | yes | yes | full |
| Punjabi pa-IN | yes | yes | yes | full |
| Assamese as-IN | yes | **no** | yes | full UI and parser. **No Sarvam voice**: `sarvam.tts()` raises for it, `/api/tts` answers `fallback: "browser"`, the app shows the text and uses browser speech (`speechSynthesis`, lang `as-IN`; many phones have no Assamese voice, then the text on screen is the answer) |
| Maithili mai-IN | yes | no | yes | **not a separate language.** Hindi option; dialect words parse (below). A separate Maithili UI/voice is possible later (STT + Translate work, no TTS) |
| Bhojpuri, Magahi | not in Saaras list | no | not listed | Hindi option, STT auto-detects as Hindi |
| Santali sat-IN, Bodo brx-IN, Konkani kok-IN, Dogri, Manipuri, Kashmiri, Sindhi, Nepali, Urdu, Sanskrit | yes | no | yes | **not added**: no worker base we can serve well by Sarvam voice, no native-reviewable UI strings, no font work done. The registry makes it a data-only change per language (below); Santali also needs Noto Sans Ol Chiki |
| Ho, Mundari, Sadri | no | no | no | not supported by Sarvam; nothing to add |

Complaint (Section 45 application): the worker-language section uses the new language. The statement template exists
in all four new languages (static, no API call). For a language with a registry entry but no static template the app
asks Sarvam Translate (English -> that language) when a key is set; if Translate is unavailable or fails the page shows
English plus the state's official language and a note ("the worker's own language is not available for this text").
The official-language translation (e.g. Malayalam in Kochi) is made from the worker-language text when Translate knows
that language, else from English. See `casework_text.worker_statement_source()` and `complaint.build_statements()`.

## 2. How languages are defined now (one registry)

* **Backend**: `backend/app/languages.py` is the single list (code, short code, native label, English name, script
  block, `stt`/`tts`/`translate` flags, fallback chain, `reviewed` flag). `i18n.WORKER_LANGUAGES`, `langdetect`,
  `sarvam.TTS_LANGS`, `voice_agent_text.LANG_NAMES`, the voice-agent script check and `/api/config` read it.
* **Frontend**: `frontend/js/i18n.js` `LANGS` (code, label, short, `fallback`, optional `tts:false`). `core.js`
  `HTML_LANG`, `langdetect.js` `NAMES`, `witness.js` `LANGS` are the other small tables.
* **Fallback chain** (the new languages): language -> Hindi -> English, silently, in `languages.pick()` (backend) and
  `i18n.pick()` / `t()` (frontend). The original eight fall back to English exactly as before. A text key that has no
  entry for a new language therefore shows Hindi, never a raw key or an error.
* **Per-turn language policy** (`langdetect.py`): unchanged rules, plus: Hindi<->Marathi and Bengali<->Assamese share a
  script and STT confuses them, so switching between such siblings needs probability >= 0.9 (otherwise the UI language
  stays; a Bhojpuri speaker in a Hindi UI is not flipped to Marathi). Script check works for Gujarati/Gurmukhi too.
* **TTS speaker**: Bulbul v3 voices are multilingual; every language uses the default (`SARVAM_TTS_SPEAKER`, `shubh`).
  `languages.SPEAKER` can override one language once a native speaker picks a better voice. Not verified by ear.
* **Numbers for TTS** (`number_words.speakable`): only Hindi and English are turned into words before TTS. The other
  languages (including the new ones) are sent with digits; Bulbul v3 normalises them (checked earlier for Tamil etc.,
  **not re-checked for mr/gu/pa**: listen once with a native speaker).

## 3. Where the new texts live (and why)

Other agents edit the existing text tables and their strings files at the same time, and those tables have
"all 8 languages present" tests. So nothing existing was edited for translations; new-language text sits beside it:

| Layer | New-language text | Hooked in by |
|---|---|---|
| Backend read-back / summary / complaint labels / statement | `backend/app/lang_text.py` | `i18n.py` (`languages.register`) |
| Backend other text modules | `backend/app/langpack/<module>.py` (uppercase dicts, same names and shape as the target) | `langpack.apply()` from `main.py`; lookups use `languages.pick()` |
| Consent notice, quota messages, WhatsApp, voice agent, ledger, gang, evidence, welfare, casework | `langpack/identity_notice.py`, `usage_text.py`, `whatsapp_text.py`, `voice_agent_text.py`, ... | same |
| Rule-parser words (numbers, keywords, dialects) | `backend/app/lang_keywords.py`, `rule_numbers.py` | `extractor.py`, `voice_agent_text.py` (`# lang:` lines) |
| Frontend strings | `frontend/js/lang/<name>.js` (`export const STRINGS = {key: {'mr-IN': ..., ...}}`), one per source strings file | `frontend/js/lang/index.js` -> `app.addStrings` (called at the end of `features/index.js`) |
| Legal pages | new `data-l="mr|gu|pa|as"` summary blocks in `privacy.html`, `terms.html`, `data-deletion.html`; `legal.js` CODES/LABEL | static |

### Add a language to a NEW strings file (e.g. `features/proof-strings.js`)

1. Frontend: create `frontend/js/lang/proof.js` with `export const STRINGS = { key: { 'mr-IN': '...', 'gu-IN': '...', 'pa-IN': '...', 'as-IN': '...' } };`
   (same keys as the new file, keep `{placeholders}`), import it in `frontend/js/lang/index.js` and add it to `PACKS`, add the path to `sw.js` PRECACHE.
   If you skip a key or the whole file, the new languages show Hindi (`t()` falls back along the chain).
2. Backend table (e.g. `proof_text.py`): in the lookup use `languages.pick(table, lang, table["en-IN"])` instead of `table.get(lang) or table["en-IN"]`,
   create `backend/app/langpack/proof_text.py` with the same table name and only the new-language leaves, add `"proof_text"` to `langpack.MODULES`.
   `tests/test_lang_coverage.py` then checks placeholders and, if the file sets `COMPLETE = True`, completeness.
3. A whole new language (e.g. Konkani): one row in `backend/app/languages.py`, one in `i18n.js` `LANGS`, then packs as above, number words in `rule_numbers.py`,
   keywords in `lang_keywords.py`, a font in `css/tokens.css` and the Google Fonts links, the legal summary block, goldset rows.

### Fonts

Anek (Google Fonts) is the app font: added **Anek Gujarati** and **Anek Gurmukhi** (`index.html` and the legal pages' font links, `tokens.css`
stack). Marathi uses Devanagari (already loaded); Assamese uses the Bengali block (Anek Bangla, with Noto Sans Bengali as
fallback; the Assamese letters ৰ and ৱ rendered correctly in headless Chrome). Noto Sans Gujarati/Gurmukhi are in the stack as fallbacks.

## 4. Dialects: Bhojpuri, Maithili, Magahi (Hindi pipeline)

STT returns Hindi for them; the app stays in Hindi; the rule parser knows common dialect words
(`lang_keywords.py`): paid `दिहलस दिहनी देलक देलकै भेटल भेंटल मिलल पइनी`, pending `बाकी बा बाँकी छै बांकी बचल शेष`,
today/yesterday `आइ आजू काल्हि कल्ह`, no work `काम नहि भेटल / नइखे मिलल / नै छल`, told to leave `निकाल देलक/दिहलस`,
deduction `काट लेलक/लिहलस`, withheld `रोक लेलक/लिहलस`, advance `दादन अगाऊ`. Tests: `tests/test_lang.py`
(`test_bhojpuri_maithili_magahi_words`), `eval/goldset/hi-IN-dialect.jsonl`. The Hindi tile stays "हिन्दी / भोजपुरी":
adding "/ मैथिली" wrapped to two lines in the 390 px grid and was cut off in the header selector, so it was not added.

## 5. Needs native-speaker review (everything below was written by Claude)

All **new-language** text is a draft: UI strings, spoken read-back, consent notice, quota messages, complaint labels and
Section 45 statement, legal-page summaries, WhatsApp texts, voice-agent replies, rule-parser keywords and number words
(especially Assamese ৰ/ৱ spelling, Assamese numbers 11-19, Gujarati tens, Punjabi "ਹਜ਼ਾਰ" spellings, Marathi "शे"),
demo samples (s17-s20) and goldset rows. Priority for review: the consent notice, the complaint statement and labels,
the read-back sentences (what the worker confirms before saving), then the rest. The registry flag `reviewed: False`
marks the four languages; flip it when a reviewer signs off.

## 6. Tests

* `backend/tests/test_lang.py`: registry, fallback chain, numbers/amounts per language, dialect words, read-back via the API,
  language detection (scripts, sibling guard), TTS capability handling, complaint language selection, consent notice, quota texts.
* `backend/tests/test_lang_coverage.py`: every overlay table covers the four languages with the same placeholders as Hindi.
* `backend/tests/test_goldset_rules.py` (added block): 5 utterances per new language + 6 dialect rows (`eval/goldset/{mr,gu,pa,as}-IN.jsonl`,
  `hi-IN-dialect.jsonl`, built by `eval/build_goldset.py`). They are **not** in `scoring.LANGS`, so the published 212-utterance
  eval numbers are untouched. They were written while building the parser: a regression floor, not an accuracy estimate.
* Changed existing tests (intended): `test_api.test_config` and `test_identity` (+4 languages), `test_langdetect` (Marathi
  is no longer "unsupported"; uses ne-IN), `test_whatsapp` language menu (8 languages + "more" row, WhatsApp lists hold 10 rows).

## 7. Known gaps

* No native review yet (above). Assamese is the weakest: parser keywords for time words/words ending in case suffixes are minimal.
* No audio test of Bulbul for mr/gu/pa (digits vs number words, speaker choice) and no live STT test: everything here is text-level.
* `witness.html` (co-worker confirmation page) strings are not translated: new languages show Hindi there. `casework.html` (helpdesk dashboard) is English-first and unchanged.
* Server-sent strings (`/api/welfare/strings`, casework `_app_strings`) carry only the original eight; the frontend packs cover the same keys, anything else falls back to Hindi.
* Number words 1-99 are complete only for the common forms; rare compounds (e.g. Marathi 21-24, 26-29) are not parsed as words (digits always work).
* WhatsApp approved reminder templates exist only for the original languages (`whatsapp.SHORT`); a new-language worker outside the 24 h window gets the English template (Meta must approve a template per language).
* Only 4 cities (Kerala/Karnataka/Tamil Nadu/Telangana) exist: a Marathi/Gujarati/Punjabi worker still files against those states' official languages.
