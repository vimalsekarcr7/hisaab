# Home: summary to the family, full record, call me back

Three small features built on the existing consent, audit, nominee, WhatsApp and helpdesk-link code.

Code: `backend/app/home.py` (family summary + callbacks), `home_export.py` (full record), `home_text.py` (12-language texts),
`home_voice.py` (keyword routes), `routes/home.py` (HTTP), `migrations/220_home.sql`, `frontend/js/features/home.js` +
`home-strings.js` + `css/features/home.css`, `frontend/js/casework/callbacks.js` (helpdesk queue), `backend/tests/test_home.py`.

## 1. Monthly summary to the family

- **Consent**: a new itemised purpose `family_summary` in the append-only `consents` table (off by default, revocable, audited as
  `consent_change`). It is not in `identity.PURPOSES` (that list drives the privacy notice and registration), so the five existing
  consents are untouched; `identity.has_consent(conn, wid, "family_summary")` works. The "Privacy" history shows it with the label
  `id_p_family_summary` (added by `home-strings.js`). Revoking deletes queued messages and unlinks the family number.
- **Contact**: one family contact per worker, copied from a nominee (`nominee_id`) or typed (name, relation, phone). Opt-in
  "also say who owes me money" adds the contractor/site label (`include_contractor`); off by default.
- **Message** (`home.build_text`): worker name, month, days worked, money received in that month, money still owed today (the Home
  number: net of advances and deductions), overdue part if any, optional contractor line, "Sent from the Hisaab app". Nothing else.
  Numbers come from `ledger.list_entries` / `ledger.summary` (a test checks that month figures add up to the ledger totals).
  Written in the app language of the worker (any of the 12), month name from `i18n.MONTHS`.
- **Default delivery**: preview screen, then "Send from my WhatsApp" opens `https://wa.me/91<phone>?text=...` (or the contact picker
  when no phone was saved). The tap is recorded in `home_summaries` (`channel=share`) and audited (`family_summary_shared`).
  The app cannot know whether she pressed send in WhatsApp; the log says "opened for sending".
- **1st of the month**: the app shows a Home banner during days 1 to 7 ("last month's summary is ready to send home") until a
  summary for that month was shared. It never sends by itself unless the bot path below is on.
- **Bot path, `FAMILY_SUMMARY_BOT=1` (default off; also needs `WHATSAPP_TOKEN`)**: the worker taps "Let Hisaab send it", gets a
  one-time code (30 minutes, hash only) and asks the family member to send `FAMILY 123456` to the Hisaab number. That links the
  number (`home_family_wa`, only with consent and a saved contact). From then on:
  - sends free text only inside Meta's 24 h window (since the family number last wrote) and never 20:00 to 08:00 IST;
  - otherwise queues (`home_summaries.status=queued`); the queue is released when the family number next writes (a reply, so quiet
    hours do not apply) or by the daily pass if the window is still open and it is not quiet;
  - one bot summary per worker per IST day, one per month (`duplicate`), max 100 per run;
  - the daily pass `home.run_monthly` is called at the end of `whatsapp.run_reminders` (the existing 10:00 IST cron); on the 1st it
    sends the previous month's summary to every consenting worker with a linked family number;
  - the family number can send `STOP` (unlinks, drops the queue); a family-only number is never put through worker onboarding;
  - no template message is used: nothing is sent outside the window. Registering a Meta template for the monthly summary would
    let it reach family numbers that have not written for 24 h (not done).
  With the flag off, the endpoints answer 409 `bot_disabled`, `whatsapp.py` ignores family messages and `run_monthly` is a no-op.
- **Audit**: `family_summary_shared`, `family_summary_bot_sent`, `family_summary_bot_queued`, `family_contact_set`,
  `family_contact_removed`, `family_bot_linked`, `family_bot_unlinked`, `family_bot_stopped`, `consent_change`.

## 2. Download my full record

`GET /api/workers/{id}/home/export` returns one printable HTML page ("Print / save as PDF"): details, engagements, every ledger entry
with its SHA-256 and the chain verification result (valid, or broken at entry N), evidence with hashes and the custody log,
co-worker confirmations, contractor confirmations (read from `contractor_confirmations` if that table ever exists; skipped
otherwise), the BSA s.63 certificate draft (`evidence.certificate_html`, embedded unchanged), claim history (cases and the updates
shown to the worker, never private notes), "who viewed my record" (`identity.access_log`) and a "How to verify" box.
The document carries its own SHA-256: the hash of the page with the 64 characters in `<code id="doc-hash">` replaced by
`HASH_PLACEHOLDER` (`home_export.recompute_hash`). The page itself is English (for the authority that reads it) with the title in the
worker's language.

- **Auth**: the owner, or a caseworker whose helpdesk has the worker's consented link (`auth.require_worker_access`).
- **System browser**: the WebView cannot send a header, so the app calls `POST .../home/export/link` (owner only) and opens
  `/api/home/export/view/<signed token>` with `app.openAfter` (valid 10 minutes, kind `home_export`; a token for another kind is refused).
- **Audit**: `record_export` (actor worker or caseworker) on every render; it shows up in "who viewed my record".

## 3. Call me back

- Worker: Help screen button and More row "Call me back" (label becomes the neutral "Send a request" in discreet mode), or voice.
  Picks now / morning / evening, an optional reason (wages, injury, safety, other) and a phone number (prefilled from her profile).
  One open request per helpdesk; five per rolling 24 h; she can cancel; after "called" or "couldn't reach" she can ask again.
  The Home banner shows an open request; the screen shows the last status.
- Helpdesk: `Call-backs` in the dashboard nav (`frontend/js/casework/callbacks.js`, one script line in `casework.html`): queue (waiting
  first, "now" first) with a prepared summary (balance, overdue and days, proof level, days worked, last five entries), the phone
  number, "Mark called" / "Couldn't reach" with an optional note. Only workers who still have a consented link appear (revoking
  the link hides the request). Listing is logged (`casework_access_log` + audit); marking is logged.
- **Not linked to a helpdesk**: no request is created. The screen explains how to link one (Help, helpdesk code, consent) and lists the
  helplines of the claim directory that are `verified=1` with a phone (today: NALSA 15100, NCW 14490). Nothing else is ever shown.
- **Discreet mode**: the request stores no reason, every text is the neutral "Your request is noted" (nothing about help, wages, a case or
  a helpdesk), the screen hides reasons and helplines, and the helpdesk sees a "discreet: call only in the window, no voicemail,
  do not name Hisaab" warning. A duress/decoy session accepts requests silently and stores nothing.

## Endpoints

| Method + path | Auth |
|---|---|
| `GET /api/workers/{id}/home/family` | worker (self) |
| `POST .../home/family/consent` `{granted}` | worker (self) |
| `POST .../home/family/contact` `{nominee_id}` or `{name, relation, phone, include_contractor}` | worker (self) |
| `POST .../home/family/remove` | worker (self) |
| `GET .../home/family/preview?month=YYYY-MM&language=` (403 `consent_required`, 409 `no_contact`) | worker (self) |
| `POST .../home/family/share` `{month, language}` | worker (self) |
| `POST .../home/family/bot-code`, `bot-send`, `bot-unlink` (409 `bot_disabled` when the flag is off) | worker (self) |
| `GET .../home/export` | owner or linked caseworker |
| `POST .../home/export/link`, `GET /api/home/export/view/{token}` | owner / signed token |
| `GET/POST .../home/callback`, `POST .../home/callback/{cid}/cancel` | worker (self) |
| `GET /api/casework/callbacks?status=open\|all`, `POST /api/casework/callbacks/{id}/mark` `{result: called\|no_answer, note}` | caseworker |

## Voice

Tools `send_summary_home` (opens the preview; asks for consent if missing; never sends by itself) and `request_callback` (read back,
then yes). Rule-layer routes (no LLM) in `home_voice.py`, tried first in `voice_agent_routes.match`:

| Language | Summary | Call back |
|---|---|---|
| hi | घर वालों को महीने का हिसाब भेजो | मुझे फ़ोन करो, मुझे शाम को फ़ोन करो |
| en | send this month's summary home | call me back |
| roman | ghar walon ko mahine ka hisaab bhejo | mujhe phone karo |
| bn | বাড়িতে মাসের হিসাব পাঠাও | আমাকে ফোন করুন |
| od | ଘରକୁ ମାସର ହିସାବ ପଠାନ୍ତୁ | ମୋତେ ଫୋନ୍ କରନ୍ତୁ |
| ta | வீட்டுக்கு மாதக் கணக்கை அனுப்புங்கள் | எனக்கு போன் செய்யுங்கள் |
| te | ఇంటికి నెల లెక్క పంపండి | నాకు ఫోన్ చేయండి |
| kn | ಮನೆಗೆ ತಿಂಗಳ ಲೆಕ್ಕ ಕಳುಹಿಸಿ | ನನಗೆ ಫೋನ್ ಮಾಡಿ |
| ml | വീട്ടിലേക്ക് മാസത്തെ കണക്ക് അയയ്ക്കൂ | എന്നെ വിളിക്കൂ |
| mr | घरी महिन्याचा हिशोब पाठवा | मला फोन करा |
| gu | ઘરે મહિનાનો હિસાબ મોકલો | મને ફોન કરો |
| pa | ਘਰ ਮਹੀਨੇ ਦਾ ਹਿਸਾਬ ਭੇਜੋ | ਮੈਨੂੰ ਫ਼ੋਨ ਕਰੋ |
| as | ঘৰলৈ মাহৰ হিচাপ পঠিয়াওক | মোক ফোন কৰক |

Time words (now / morning / evening) and, in Hindi and English, reasons (wages, injury, safety) are picked out of the call phrase.

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `FAMILY_SUMMARY_BOT` | `0` | `1` enables the bot path (also needs the WhatsApp variables, see WHATSAPP.md) |

## Demo

No seeded data. Demo reset (`demo_reset.py`) clears the new per-worker tables for HS-1001 and switches the family consent off again;
₹650, overdue ₹200, ₹275 flag and the verified demo lines are unchanged. For the stage: More, "Call me back", evening, send; then show the
dashboard's "Call-backs" tab.

## Merge notes (shared-file edits, all marked `home:`)

`routes/__init__.py` (router), `voice_agent_routes.py` (4 lines, first rule route), `whatsapp.py` (family message hook at the top of
`_handle`, daily pass at the end of `run_reminders`), `demo_reset.py` (tables + consent off), `features/index.js` (registered last, after
`claim`, so it can extend the Help screen), `casework.html` (one script line), `sw.js` (PRECACHE, VERSION not bumped).
More rows `familysum`, `export`, `callback` are not in a `more.js` group yet: they currently land under Settings.

## Needs native-speaker review

All strings other than Hindi and English: `home_text.py` (message the family receives, voice lines, neutral notices), `home-strings.js`
(screens), and the keyword lists in `home_voice.py` (they match what Claude wrote, not recordings of real speech). Marathi, Gujarati, Punjabi
and Assamese are drafts as in LANGUAGES.md.

## Known gaps

- "Sent from my WhatsApp" is recorded when she taps; Hisaab cannot see whether she pressed send.
- The bot cannot reach a family number that has not written in the last 24 h (no template registered); the message waits.
- The export is an HTML page to print, not a generated PDF file; the s.63 certificate stays a draft for a lawyer and an expert.
- Callback reasons by voice are only detected in Hindi and English.
- The caseworker page is English only, like the rest of the dashboard; no sound or email when a request arrives (the nav badge refreshes each minute).
