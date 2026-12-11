# Settle: demand letter and "contractor confirms the entries"

Most unpaid wages are recovered by talking, long before any complaint. A contractor's own "yes, those days and amounts are right" is the strongest evidence a worker can hold. This feature adds both steps before the complaint: a polite demand letter, and a public link on which the contractor can confirm or dispute the entries.

Nothing here invents a number. Days, paid, pending and overdue come from `engagements.snapshot` (the code behind the ledger cards). Nothing is ever sent from Hisaab: the worker sends the text from their own phone (`wa.me` link).

## Files
Backend: `settle.py` (logic), `settle_text.py` (12-language texts), `settle_voice.py` (keyword route), `routes/settle.py` (API, voice tool, hooks), `migrations/210_settle.sql`. Tests: `backend/tests/test_settle.py`.
Frontend: `js/features/settle.js`, `settle-strings.js`, `css/features/settle.css`, public page `contractor.html` + `js/contractor.js`.

Shared-file edits (all marked `settle:`): `routes/__init__.py` (+2), `proof.py` (+9, bonus checks), `routes/casework.py` (+2, packet section), `demo_reset.py` (+2, clears tables), `features/index.js` (+2), `sw.js` (PRECACHE only, VERSION not bumped), `features/proof.js` (+1, shows the optional rows in the meter).

## Letter
`POST /api/settle/engagements/{eid}/letter {lang, pay_days}`. Contents: to the contractor (name, firm), cc the principal employer when known, date, subject, days worked with first and last date, the agreed daily rate (only if recorded as a day rate), earned, paid, advance / kharchi / deductions (only if non-zero), balance pending, the overdue part and the date it was due (ledger s.17 logic), a request to pay by a date (default 7 days, 1-30), that the worker keeps a hash-locked record, the confirmation link, and a calm closing: the worker would like to settle directly, otherwise they may approach the labour authority under the Code on Wages, 2019. No threats, no section numbers, no promises about what the authority will do. Pending = the ledger `owed` (the figure on the card); overdue = the ledger overdue amount (never more than pending).

Language: the worker's own by default; offered: worker language, Hindi, English, the state's official language (`letter_langs`). Unknown codes fall back to the worker's language. Output: text on screen, printable HTML (`GET /api/settle/letters/{id}/print`, also returned as `html`), and `wa_url` (`https://wa.me/91<contractor phone>?text=...`, or `wa.me/?text=` when no phone is known so the worker picks the chat). The server has no code path that posts to WhatsApp for this feature (a test checks the imports).

"I sent it" (`POST /api/settle/letters/{id}/sent`) appends a hash-chained `note` entry "Demand letter sent on <date>" (meta `settle.kind = demand_sent`, letter hash, amount, pay-by) through `ledger.save_entry`, once per letter. Notes carry no money, so balances do not move.

**Legal wording must be verified by a lawyer before launch.** The Code on Wages sentence is general on purpose.

## Contractor confirmation link
`GET /api/contractor/{token}` and `POST /api/contractor/{token}/respond {verdict: correct|disputed, reason?, name?, phone?}`; page `/contractor.html?t=<token>`.

- Token = `id.exp.hmac`: random id, expiry (epoch seconds) and an HMAC-SHA256 (first 24 hex) with a server secret (`SETTLE_LINK_SECRET`, else generated once into `settle_meta`). The signature is checked before any database lookup; a wrong or edited token is a plain 404.
- Valid 14 days. Revocable by the worker (`POST /api/settle/links/{id}/revoke`, owner only). Expired, revoked or answered links return only `{state, lang}`: no data.
- One answer per link. Creating a new letter or link for changed numbers revokes the older live link (the contractor can only confirm the numbers that were shown); an identical snapshot reuses the live link.
- Rate limited per IP with the shared limiter (`usage.rate_limit`, name `settle`, default 60 a minute, env `RATE_LIMIT_SETTLE_IP`; DB-backed, multi-instance safe).
- The public page shows only: worker's first name, site, date range, days, total paid, total pending. Not the worker's full name, phone, Hisaab ID, contractor's phone/UPI, principal employer or any id (a test asserts the exact key set).
- Answer recorded in `settle_acks`: verdict, reason (300 chars), confirmer name (80), phone stored masked (`XXXXXXXX45`), snapshot hash, `ack_hash` (sha256 of the canonical record incl. time), timestamp, salted IP hash (raw IP never stored), user agent (200). A chained `note` entry "Contractor confirmed / disputed the entries on <date>" carries the ack hash and reason in its hashed meta. The record is a table plus a chained note rather than an `evidence` photo/audio row, because evidence rows hold binary files and feed other counters.
- Shown: ledger card ("Confirmed by contractor on ...", "Disputed by contractor: <reason>", "No reply yet"), proof meter, complaint and case packet (section "Contractor's response", with the record hash), caseworker view.

## Proof meter
The 11 base checks and their weights (sum 100) are unchanged. Two **optional** checks sit beside them (`assess()["bonus"]`, rendered under the base rows) and add to the score, which is capped at 100:

| Check | Weight | done | partial |
|---|---|---|---|
| `contractor_ack` | 15 | contractor confirmed ("correct") | contractor disputed: 8 (half). A dispute still shows they know the worker and the site, which is evidence of the relationship; it is not evidence that the numbers are right. |
| `demand_sent` | 3 | worker tapped "I sent it" | - |

They are not in `checks`, `counts`, `top` or the summary text, so the demo stays **strong, 94/100, one missing item (`voice_notes`)**. The latest answer per engagement counts (a later "correct" replaces an earlier dispute).

## Caseworker
`GET /api/settle/engagements/{eid}` and `/settle/workers/{id}` use `require_worker_access`: a caseworker with an active consented link gets the status read-only (viewer `caseworker`, no link URL); every write needs the worker themself (403 otherwise). The case packet has the section.

## Voice
Tool `make_demand_letter`; keyword route (works with no Sarvam key, runs before the LLM through `voice_agent.EXTRA_RULES`) needs a LETTER word and a MONEY/DEMAND word and no COMPLAINT word, in all 12 languages. Examples: "सुरेश को पैसे माँगने का पत्र बनाओ", "demand letter for Suresh", "Suresh ko paise mangne ka patra banao", "সুরেশকে টাকা চাওয়ার চিঠি বানাও", "சுரேஷுக்கு பணம் கேட்கும் கடிதம் எழுது", "సురేష్‌కు డబ్బు అడిగే లేఖ రాయి", "ಸುರೇಶ್‌ಗೆ ಹಣ ಕೇಳುವ ಪತ್ರ ಬರೆ", "സുരേഷിന് പണം ആവശ്യപ്പെട്ട് കത്ത് എഴുതൂ", "सुरेशला पैसे मागण्याचे पत्र बनवा", "સુરેશને પૈસા માંગવાનો પત્ર બનાવો", "ਸੁਰੇਸ਼ ਨੂੰ ਪੈਸੇ ਮੰਗਣ ਦੀ ਚਿੱਠੀ ਬਣਾਓ", "সুৰেশক টকা বিচৰা পত্ৰ বনোৱা". It speaks the pending amount and opens the letter screen (`ui.go = "settle"`, `engagement_id`, `settle_action = "letter"`), where the draft is made. "Complaint letter" phrases are left to the complaint flow.

## Demo
No letter, link or answer is seeded; the demo shows the feature live. `demo_reset` clears `demand_letters`, `settle_links`, `settle_acks` for the demo worker only. Demo invariants (Rs 650, overdue Rs 200, Rs 275 flag, 12 entries, proof strong 94) are asserted in `test_settle.py`.

## Needs native review
Hindi and English are reviewed. The other ten languages (backend `settle_text.py`, frontend `settle-strings.js`, `contractor.js`) are drafts by Claude: letter body, the legal sentence, the public page, voice replies. Priority: the letter's legal sentence and the public page buttons.

## Known gaps
- Voice has no phrase for "ask Suresh to confirm" (only the demand letter); the button does it.
- The caseworker dashboard page itself has no new widget; the status is in the API and the case packet.
- The public page is not offline-capable (the contractor is online by definition); `contractor.html` is precached only for the worker's app.
- `PUBLIC_BASE_URL` should be set in production so links do not depend on proxy headers.
- Printing uses the browser's print dialog on a generated HTML page (no PDF file).
- Screenshots: `docs/design/settle-*.png` (390x844; ledger card, screen, letter, share, sent, public page hi and en, answered, ledger after confirm, proof meter).
