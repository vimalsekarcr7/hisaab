# Voice control of the whole app ("voicenav")

The founder's line: *every screen and every button can be controlled by voice.* This is how it works, what is
safe, and what still needs a native speaker. Code: `backend/app/voicenav.py`, `voicenav_text.py`, `voicenav_words.py`;
`frontend/js/features/voicenav.js`, `voicenav-strings.js`. Tests: `backend/tests/test_voicenav.py`,
`scripts/voicenav_frontend_test.mjs` (Node), `scripts/voicenav_smoke.mjs` (headless Chrome, 390x844).

## 1. Open any screen (server, offline, before the LLM)

`rule_intent` (explicit form) and `process` (bare form) call `voicenav.match_screen`; the result is the existing
`open_screen` tool (name unchanged), so it works with and without a Sarvam key and the LLM is never asked.
The tool's enum and description list all 35 ids.

* explicit: an open/show/go verb in any of 12 languages + a screen name ("परिवार की पहुँच खोलो", "open my case", "go to ration card").
  After the verbs and filler words ("मेरा", "my", "पर", "page") are removed, what is left must **cover one screen name
  completely**. "मेरा सबूत कितना पक्का है?" leaves "सबूत कितना पक्का", which is not a name, so the proof-strength route still owns it.
* bare: just the name ("सुरक्षा", "my case"), only when no question/confirmation is open, only for screens whose name is a
  plain noun (`BARE_OFF` lists the action-like ones: call me back, send summary home, ...), and only when no keyword tool route
  (`voice_agent_routes.match`) wants the text ("मेरी टीम", benefits, injury keep their tools).
* names = the real UI title of the screen in every language (dumped from the running app) + synonyms in hi / en / romanised
  Hindi (`SYNONYMS`). Tokens are compared with a suffix-tolerant matcher (Tamil/Telugu/... case endings), nukta-insensitive.
* discreet mode: sensitive screens are named neutrally aloud ("यह पेज"), only home / ledger / more are spoken by name.
* ambiguous or unknown phrases fall through to the normal agent.

### Screen registry (voice-openable ids)

| id | Hindi | English | other spoken names |
|---|---|---|---|
| `home` | होम खोलो | open Home | home, होम, ghar, घर |
| `ledger` | बही-खाता खोलो | open Ledger | ledger, bahi khata, bahi, khata |
| `complaint` | शिकायत खोलो | open Complaint | complaint, complaints, shikayat, शिकायत |
| `more` | और खोलो | open More | more, menu, मेन्यू, और विकल्प |
| `settle` | बकाया माँगने का पत्र खोलो | open Ask for pay owed | demand letter, pay owed, पैसे माँगने का पत्र, पैसे मांगने का पत्र |
| `rules` | मेरी मज़दूरी की जाँच खोलो | open Check my pay | check my pay, wage check, pay check, minimum wage |
| `chain` | चेन और वादे खोलो | open Chain and promises | chain, chain and promises, promises, promise |
| `team` | मेरी टीम खोलो | open My team | my team, team, मेरी टीम, टीम |
| `proof` | मेरा ठेकेदार कौन है? खोलो | open Who is my contractor? | who is my contractor, my contractor, contractor, contractor proof |
| `evidence` | मेरे सबूत खोलो | open My evidence | my evidence, evidence, proof, my proof |
| `checkin` | साइट हाज़िरी खोलो | open Site check-in | site check in, check in, checkin, check-in |
| `export` | मेरा पूरा रिकॉर्ड खोलो | open Download my full record | download my record, download my full record, full record, my record |
| `mycase` | मेरा केस खोलो | open My case | my case, case, मेरा केस, केस |
| `callback` | मुझे फ़ोन करो खोलो | open Call me back | call me back, callback, call back, मुझे फ़ोन करो |
| `help` | हेल्पडेस्क से मदद लें खोलो | open Get help from a helpdesk | helpdesk, help desk, get help, हेल्पडेस्क |
| `injury` | काम पर चोट खोलो | open Injury at work | injury at work, injury, injuries, काम पर चोट |
| `wreg` | सरकारी पंजीकरण खोलो | open Government registrations | government registration, government registrations, registrations, registration |
| `benefits` | आपको मिल सकने वाले लाभ खोलो | open Benefits you may get | benefits, my benefits, schemes, welfare |
| `ration` | बाहर राशन कार्ड खोलो | open Ration card away from home | ration card, ration, राशन कार्ड, राशन |
| `safety` | सुरक्षा खोलो | open Safety | safety, my safety, सुरक्षा, मेरी सुरक्षा |
| `privatehelp` | निजी मदद लें खोलो | open Get private help | private help, get private help, निजी मदद, निजी मदद लें |
| `family` | परिवार की पहुँच खोलो | open Family access | family access, family, परिवार की पहुँच, परिवार की पहुंच |
| `familysum` | घर का हिसाब भेजें खोलो | open Summary for home | summary for home, family summary, home summary, घर का हिसाब |
| `privacy` | गोपनीयता और सहमति खोलो | open Privacy & consent | privacy, consent, privacy and consent, गोपनीयता |
| `voice_help` | मैं क्या बोल सकता हूँ? खोलो | open What can I say? | what can i say, voice help, help screen, मैं क्या बोल सकता हूँ |
| `whatsapp` | WhatsApp जोड़ें खोलो | open Link WhatsApp | whatsapp, link whatsapp, व्हाट्सऐप, व्हाट्सएप |
| `langdetect` | भाषा पहचान खोलो | open Language detection | language detection, detect language, भाषा पहचान, भाषा की पहचान |
| `people` | इस फ़ोन पर कौन खोलो | open People on this phone | people on this phone, people, profiles, इस फ़ोन पर कौन |
| `langreport` | गलत अनुवाद बताएँ खोलो | open Report a wrong translation | report wrong translation, wrong translation, गलत अनुवाद, गलत अनुवाद बताएँ |
| `claimguide` | कहाँ दावा दाखिल करें खोलो | open Where to file | where to file, where to file a claim, file a claim, कहाँ दावा दाखिल करें |
| `anon` | मेरे नाम के बिना शिकायत खोलो | open Report without my name | report without my name, anonymous report, anonymous complaint, बिना नाम के शिकायत |
| `bonded` | जानकारी खोलो | open Information | information screen, bonded labour, bonded labour signs, बंधुआ मज़दूरी |
| `injury_new` | चोट दर्ज करें खोलो | open Report an injury | report an injury, new injury, injury form, चोट दर्ज करें |
| `team_claim` | पूरी टीम का दावा खोलो | open Claim for the whole team | team claim, claim for the whole team, पूरी टीम का दावा, टीम का दावा |
| `install` | Hisaab इंस्टॉल करें खोलो | open Install Hisaab | install hisaab, install, install app, इंस्टॉल |

Not voice-openable (they need an id or are flows): `quick`, `engagement`, `settlement`, `confirm`, `setup`.
Those are reached by their buttons ("पैसे मिले दबाओ" opens `quick`).

## 2. Press any button (frontend, instant)

`voicenav.js` sees every utterance first (typed text, and speech: the audio turn is sent with `stt_only=1`, the server only
transcribes and returns `transcript`; if the matcher does nothing the client sends the same text as a normal turn, with the
STT confidence so low-confidence / auto-language still work). No match = the normal voice agent, unchanged.

* commands: "<label> दबाओ / पर क्लिक करो / चुनो", "press / tap / click / choose <label>", or a bare label (>= 0.85 match).
* candidates = visible clickable elements of the current screen (or of the open dialog): `button, a[href], [data-action],
  [role=button], [role=tab], summary, checkbox/radio (their label), .chip`; assistant UI (`#va-sheet`, orb, toast) excluded.
* matching: text from `aria-label` / `innerText` (also its first line) / `title` / `value`; normalised (case, emoji and
  punctuation stripped, nukta dropped, native digits -> ASCII); score = word coverage x 0.78 + precision x 0.22; a word matches
  exactly, as a suffixed form, within one edit (len >= 5) or by **consonant skeleton** ("paise mile" == "पैसे मिले").
* one best match -> press it (outline flash). 2 to 5 within 0.08 of the best -> spoken and shown list
  "कौन सा? 1. … 2. …" with numbered badges on the buttons; "पहला / दूसरा / तीसरा / first / 2" picks. > 5: the best 5.
* generic: वापस / back (back button, else previous screen), होम, ऊपर / नीचे (scroll), आगे / next (a visible next button),
  बंद करो / close (voice keypad, dialog, details; never a lock screen), छुपाओ / hide (quick exit -> calculator).
* dictation: "<field> में <text> लिखो", "type <text> in <field>" into a labelled input / textarea / select of the screen.
* while the agent is waiting for an answer ("कितने पैसे मिले?") bare words, numbers, yes/no and "close" are left to the agent.

## 3. Safety rules (do not weaken)

| rule | how |
|---|---|
| PIN pad, PIN inputs, password inputs, duress-PIN setup, calculator cover, amount keypad are **never** pressed or filled by voice | `DENY_SEL` in voicenav.js (`#id-pad, #id-cover, .va-kp, #sp-form, input[type=password], [data-action=id-key], [data-voice=no], .id-keys`) + secret-field label check (pin / पिन / password / otp). Spoken answer: "PIN उँगली से दबाइए". A bare digit while a pad is open is refused the same way |
| destructive / irreversible buttons ask first ("पक्का? हाँ बोलिए") and then still run their own flow (PIN step, native confirm) | `classify()`: `.btn-red .id-danger [data-confirm] [data-voice-confirm]`, action names (delete, remove, revoke, stop, withdraw, send, submit, confirm, share, called, ...), labels in hi/en. Any other utterance drops the pending confirmation |
| a bare word never presses a risky button | bare matches must classify as `ok` |
| quick exit may be voiced | `#id-qx` / `[data-voice=yes]` is allow-listed (it only hides the app) |
| discreet mode | no labels are spoken or written in acknowledgements; numbered choices are shown on the buttons only |
| data attributes for new screens | `data-voice="no"` (never), `data-voice="yes"` (allow), `data-voice-confirm` (ask first) |

## 4. Files and shared-file edits (all marked `voicenav:`)

New: `backend/app/voicenav*.py`, `backend/tests/test_voicenav.py`, `frontend/js/features/voicenav*.js`, `scripts/voicenav_*.mjs`,
`scripts/cdp_lib.mjs`, this file. Small edits: `agent_tools.py` (labels + open_screen spec), `voice_agent.py` (two calls),
`routes/voice_agent.py` (`stt_only`, `stt` meta), `frontend/js/features/voice-agent.js` (`localTurn`, audio two-step),
`features/index.js` (register), `sw.js` (PRECACHE, v19).

## 5. Native review needed

hi-IN and en-IN strings and phrases were written carefully. bn, od, ta, te, kn, ml, mr, gu, pa, as: the screen **titles** come
from each screen's existing (already reviewed) strings; the verbs, the 14 messages in `voicenav-strings.js` and the example
lines are drafts. In particular: verbs for open/press in mr/gu/pa/as, the spoken ordinals, "पक्का?" wording, and
whether speakers say the Hindi/English screen names instead (they are accepted too).

## 6. Known gaps

* Ordinals ("दूसरा") only work after a "कौन सा?" list; without a list they go to the agent.
* The numbered list is a chat bubble plus badges; the sheet may cover the badges on small phones.
* Parameterised screens (`quick`, `engagement`, `settlement`) are not nameable; use their buttons.
* Native `window.confirm` dialogs (chain / evidence / team removals) still appear after the spoken "पक्का?".
* Matching of spoken Tamil/Telugu/... button labels relies on the written label; no phonetic matching outside Devanagari/Latin.
