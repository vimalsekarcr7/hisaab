# Voice onboarding (voiceonb)

Setup was the one part of Hisaab that needed typing. The worker can now say
"मेरा नाम रमेश कुमार है, मैं बिहार से हूँ, बेंगलुरु में काम करता हूँ" / "My name is Ramesh Kumar, I'm from Bihar,
I work in Bengaluru" instead.

## Flow

```
language -> [ Set up by speaking ] -> say it -> read-back (spoken, हाँ / नहीं) -> age check -> spoken consent -> PIN pad -> Hisaab ID
         \-> [ Next ] (typed form, unchanged): age -> consent -> city + name -> PIN pad
```

* The mic is the shared recorder (`app.recorder`); audio goes to `/api/transcribe` **without** a worker id, so nothing is
  stored. The transcript goes to `POST /api/onboard/parse`. Nothing is stored there either: registration is the normal
  `POST /api/identity/register` after consent, with the confirmed name and city.
* Read-back is spoken with `app.speak` (Bulbul, browser speech fallback): "आपका नाम रमेश कुमार। बिहार से। बेंगलुरु में काम।
  सही है?" with हाँ / नहीं buttons and a mic for a spoken yes / no. "नहीं" lets the worker say it again or fix one field
  ("नाम राकेश है", "शहर चेन्नई है"). Every line can also be tapped and edited.
* The city must be one Hisaab supports (Bengaluru, Hyderabad, Chennai, Kochi). A city said but not supported (Surat,
  Delhi ...) is kept as free text in the read-back and the worker picks a supported one before saying yes.
* **PIN is never spoken.** The parse endpoint drops any clause that mentions a PIN / OTP / password or holds digits
  (before the rules and before the LLM), and answers `pin_warning: true` so the screen repeats "PIN को बोलें नहीं,
  दबाएँ". The note is also on the PIN pad itself. The PIN pad is the only way to set a PIN.
* **home_state** is shown and confirmed but not stored: the `workers` table has no column for it (the only place is
  `access_onboardings`, which belongs to caseworker-assisted onboarding). No migration was added.
* **Offline / voice resting**: the voice button is shown only when the mic exists, the Sarvam key is set, `health.voice` is
  `ok` and the phone is online. Otherwise the setup screen says "अभी बोलकर सेटअप नहीं हो सकता" and only the typed form
  is offered. If STT fails mid-way (503 / 429 / degraded) the voice screen switches to the same message with a
  "type instead" button.
* Privacy order: the spoken sentence is sent for transcription before the consent screen (the spec asks for voice
  first). It is not stored, not attached to any worker, and the parse endpoint logs no text.

## API

| Endpoint | Meaning |
|---|---|
| `GET /api/onboard/status` | `{voice: ok\|degraded\|over_budget, stt: bool, llm: bool}` |
| `POST /api/onboard/parse` `{text, language, field?, expect?}` | `{name, home_state, home_state_said, work_city, work_city_known, confidence, source: rules\|rules+llm\|llm\|none, answer: yes\|no\|null, pin_warning}` |

`field` (`name`, `home_state`, `work_city`) says the screen asked for just that one, so a bare answer ("Rakesh") counts.
`expect: "confirm"` also reads a yes / no into `answer`. Rate limited like `/extract`.

## Parser

`backend/app/voiceonb.py`.

* **Rules (offline, always run).** Name markers in all 12 languages plus romanised Hindi and English ("my name is",
  "I am", "mera naam ... hai", "मैं X हूँ", "আমার নাম", "ମୋ ନାମ", "என் பெயர்", "నా పేరు", "ನನ್ನ ಹೆಸರು", "എന്റെ പേര്",
  "माझे नाव", "મારું નામ", "ਮੇਰਾ ਨਾਮ", "মোৰ নাম"). A bare "नाम X है" works at the start of a clause (corrections). A name stops
  at copulas, pronouns, postpositions, a state or city, or an occupation word. State and city names are matched in every
  script (30 states, the 4 supported cities, 12 other big cities) with the case ending stripped for Dravidian
  languages (ಬೆಂಗಳೂರಿನಲ್ಲಿ finds ಬೆಂಗಳೂರು). "Patna se hoon" is read as where they come from, not where they work. An unknown work city
  is free text when it is said as "X में काम" / "X mein kaam" / "work in X" (Hindi, romanised, English).
* **LLM (sarvam-105b).** Only when a key is set and voice is not degraded, and only to fill fields the rules left empty.
  Every value is checked: the name must be valid and appear in what was said, the state must be a known state said in the
  text, the city likewise. Null means "not said". Anything wrong, any error or timeout: rules only.
* **Validation.** Name: letters, marks, spaces and `. ' -` only, 2-60 characters, at most 5 words; all-lower or
  all-upper Latin names are title-cased.

## Files

New: `backend/app/voiceonb.py`, `backend/app/routes/voiceonb.py`, `backend/tests/test_voiceonb.py`,
`frontend/js/features/voiceonb.js`, `voiceonb-strings.js`, `frontend/css/features/voiceonb.css`, this file.
Shared files, one marked line each: `backend/app/routes/__init__.py` (router), `frontend/js/features/index.js` (import + register,
on their own lines after `registerLang`), `frontend/index.html` (css link), `frontend/sw.js` (PRECACHE + VERSION v18 -> v19).
**`frontend/js/screens/setup.js` is not edited**: `voiceonb.js` wraps `app.screens.setup` (adds the button on the language
stage and renders the `voice` stage) and the `notice-ok`, `setup-next`, `setup-new`, `switch` and `id-key` actions. No migration.

## Native review needed

Hindi and English strings are reviewed. The other ten (bn, od, ta, te, kn, ml, mr, gu, pa, as) in
`voiceonb-strings.js` are drafts written by Claude and need a native speaker, in particular the spoken read-back
(`vo_rb_*`), the correction example (`vo_fix`) and the PIN note (`vo_pin_note`). The parser's name markers and yes / no
words for those languages are also unreviewed, and unverified against real Sarvam transcripts (the rules are tested on
written sentences, not live STT output).
