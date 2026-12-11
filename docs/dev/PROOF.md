# Who is my contractor? and the proof-strength meter

Problem: in the diary a contractor is only a name. A self-written diary is weak evidence for a Code on Wages s.45
claim. The worker has to show (1) who the employer is, (2) where, and which principal employer (builder / company)
is liable if the contractor does not pay, (3) that they worked there, (4) the agreed wage. This feature adds an
identity card per engagement (contractor x site) and a deterministic, explainable proof meter.

Everything is derived from real database state. Nothing is invented: a check scores only for evidence that exists
(not withdrawn) and is linked to that engagement (evidence.engagement_id, or evidence.entry_id of an entry of the
engagement).

## Scoring (0-100)

| Check key | Weight | done | partial (50% of weight, rounded) |
|---|---|---|---|
| `diary_days` | 15 | >= 5 distinct work days (work / piece_work) on the engagement | 1-4 days |
| `wage_agreed` | 10 | `wage_rate` > 0 | - |
| `contractor_id` | 8 | full name (2+ words) or firm or licence no. | first name only |
| `contractor_phone` | 7 | valid 10-digit mobile | - |
| `upi_payment` | 15 | a non-withdrawn `upi_receipt` photo linked to the engagement **or** at least one payment on the engagement carrying a valid UTR / UPI reference (`meta.utr`, see `docs/dev/UTR.md`) | payer name recorded (`contractor_upi_name`) only (unchanged) |
| `site_board` | 10 | a non-withdrawn `site_board` photo linked to the engagement | - |
| `principal_employer` | 10 | principal employer named and (RERA no. or its address) | name only |
| `site_location` | 5 | site address or lat/lng | site name only |
| `witnesses` | 8 | >= 1 confirmed co-worker (`witnesses.confirmed_at`) on an entry of the engagement | - |
| `voice_notes` | 6 | >= 3 original voice recordings linked to the engagement | 1-2 |
| `chain_valid` | 6 | the worker's hash chain verifies and has entries | - |

Levels: **strong** >= 75, **fair** 45-74, **weak** < 45. The summary names the single most valuable missing item
(largest missing weight; ties go to the earlier row). Weights and thresholds live in `backend/app/proof.py`
(`CHECKS`, `LEVELS`); `test_weights_sum_to_100_and_levels` pins them. Each check returns
`{key, status, weight, points, label, detail, value, facts, how_to, action}`; `how_to` and `label` are localized in
the 8 worker languages (`backend/app/proof_text.py`).

## API

- `GET /api/proof/engagements/{id}?lang=` card + meter. Owner worker token, or a caseworker with an active consented
  link (read-only; they get a masked phone and a masked UPI ID, never the full values).
- `PATCH /api/proof/engagements/{id}/contractor` owner only (`auth.require_worker_self`). Fields:
  `contractor_name, contractor_phone, contractor_upi_name, contractor_upi_id, contractor_firm, contractor_licence_no,
  principal_employer, principal_employer_address, site_rera_no, site_address, site_name, wage_rate`. Empty string clears.
  Validation: phone = Indian mobile (6-9 start, 10 digits, +91 / leading 0 stripped), UPI ID `name@handle`,
  RERA / licence 3-40 chars, wage 1-100000. 422 on bad input.
- `GET /api/proof/workers/{worker_id}` level per engagement (feeds the ledger pill).

Identity edits are plain engagement bookkeeping, the same as the existing "Edit details" screen
(`PATCH /workers/{id}/engagements/{eid}`): they never touch `entries`, so the hash chain is unchanged (tested).
The ledger has no append-only note pattern for engagement edits, so no parallel path was invented; each edit is
audited through `identity.audit` (`proof_identity_update`, field names only, no phone / UPI values).
Migration `130_proof.sql` adds `contractor_upi_name, contractor_upi_id, contractor_firm, contractor_licence_no,
site_rera_no, principal_employer_address` to `engagements`.

## Voice (no LLM needed, plus LLM tool specs)

Tools: `get_proof_strength`, `set_contractor_phone` (confirm), `set_principal_employer` (confirm). Keyword routes
(`proof_voice.py`, called first by `voice_agent_routes.match`) work with no Sarvam key. Examples:
"Suresh का नंबर 9845000000 है", "Suresh's number is 98450 00000", "सुरेश का फोन नंबर 98450 00000 है",
"कंपनी का नाम Nirmaan Homes है", "The company name is Nirmaan Homes", strength questions:
"मेरा सबूत कितना पक्का है?", "how strong is my proof?", "আমার প্রমাণ কতটা মজবুত?",
"என் ஆதாரம் எவ்வளவு வலுவானது". Phone and employer writes are read back and need a yes; the strength answer speaks
the level plus the one most useful missing item and sends `ui.go = "proof"`. Employer-name extraction in the keyword
route handles all 8 languages' "name" word; free-form phrasings are left to the LLM route.

## Printed

The worker complaint (`complaint_sections` hook) and the caseworker case packet get, per engagement that has
entries, a "Who the employer is" table (contractor, firm, licence, phone, UPI name, principal employer, RERA,
company address, site, map link) and a numbered "Proof attached" list derived from the same checks (only items that
exist; the UPI ID is never printed). The existing s.45 statement and employer table already name the principal employer.

## Demo data

Seeded for the Sarjapur engagement by `seed.seed_diary` (so both the boot seed and `demo_reset` produce it, and
real workers are never touched): Suresh Yadav, 98450 00000, UPI name SURESH YADAV, Yadav Labour Supply (demo),
principal employer Nirmaan Homes Pvt Ltd (demo) (fictional), RERA `PRM/KA/RERA/DEMO/0001`, "Sarjapur Road,
Bengaluru (demo site)", one demo site-board image and one demo receipt image
(`backend/app/demo_assets/*.png`, clearly labelled DEMO, no real app branding; stored through
`evidence.store_evidence` with hashes and custody), one confirmed witness "Sunita (demo)". Result: **strong, 94/100,
exactly one missing item: `voice_notes`** (so the demo can show a prompt). The Whitefield engagement is left
unchanged (weak), as a real worker's would be.

## Frontend

`frontend/js/features/proof.js`, `proof-strings.js`, `frontend/css/features/proof.css` (loaded by the module, no
index.html change). Screen `proof` (reached from More, the ledger pill, or voice `ui.go`). The ledger pill uses the
new slot `ledgerEngExtras` (one line in `screens/ledger.js`) and falls back to DOM injection after render if a
restyled ledger drops the slot. Photo actions call `app.evidence.startPhoto` with the right `kind` and
`engagementId`; the witness action calls the existing witness API and `app.evidence.showWitness`.

## fix5: "Who is Suresh?" and phone numbers said aloud

Code: `backend/app/fix5.py` (`who_match`, `who_is_tool`), texts in `fix5_text.py`, `number_words.parse_phone`.
No LLM needed: the rule runs before the work-log rules and before the LLM (so it also works with a Sarvam key, where
the LLM used to send "सुरेश कौन है?" to the team tool and answer "not found in your record").

- "<name> कौन है?" / "मेरा ठेकेदार कौन है?" / "who is Suresh?" / "who is my contractor?" / "Suresh kaun hai", and the
  same question in bn (সুরেশ কে?), od (ସୁରେଶ କିଏ?), ta (சுரேஷ் யார்?), te (సురేష్ ఎవరు?), kn (ಸುರೇಶ್ ಯಾರು?),
  ml (സുരേഷ് ആരാണ്?), mr (सुरेश कोण आहे?), gu (સુરેશ કોણ છે?), pa (ਸੁਰੇਸ਼ ਕੌਣ ਹੈ?), as (সুৰেশ কোন?, only as a very short
  question, because "কোন" also means "which" in Bengali).
- The name is matched with `engagements.sound_key` against the contractor names of the worker's engagements, so
  Suresh / सुरेश / Suresh Yadav all match (Assamese RA and WA are mapped to the Bengali letters first). Latest
  engagement wins. The answer is short: name, firm, principal employer (if known), proof level; `ui` is
  `{"go": "proof", "engagement_id": <id>}` and the proof screen now honours `ui.engagement_id`
  (`app.proof.focus`, one line in `voice-agent.js` `applyUi`).
- Not a contractor but a team member (`gang_members`): the existing team balance answer. Nothing matches: "<name> is
  not in your record. To add them, log a day, e.g. 'worked 8 hours today at contractor <name>'".
- Not stolen: "सुरेश का कितना बाकी है?" (balance), work-log lines, "मेरा सबूत कितना पक्का है?", team lines, "kaun kaun"
  (who all: chain / team), "who am I", "कौन सी साइट" (tests: `test_fix5.py`).
- Phone numbers said as words, in `number_words.parse_phone(text, lang)` -> 10 digits or None: digits ("98450 00000",
  "+91 98450-00000", "0 98450 00000", Devanagari digits), digit words in the 12 languages and romanised Hindi / English
  ("नौ आठ चार पाँच शून्य ...", "nau aath chaar paanch zero ...", "nine eight four five oh oh ..."), "double five" /
  "डबल पाँच" / "triple", and mixes ("98450 शून्य शून्य शून्य शून्य शून्य"). Numbers above nine ("ninety eight") are
  deliberately not digits. Used by: contractor phone route (`proof_voice`), `set_contractor_phone`, nominee
  (`add_nominee`), chain link (`add_chain_link`) and team member (`add_team_member`) tools. The read-back is digit
  grouped ("9 8 4 5 0, 0 0 0 0 0") and nothing is saved before the yes.
- Needs native review: the digit-word tables for bn od ta te kn ml mr gu pa as, the "who" keywords for all non-Hindi
  languages and the answer texts in `fix5_text.py`.

## Needs native review

Hindi and English strings are reviewed. Bengali, Odia, Tamil, Telugu, Kannada and Malayalam (frontend
`proof-strings.js` and backend `proof_text.py`) are drafts and need a native speaker's review before launch.
Legal wording ("the company that owns the project can be held responsible") should be checked by a caseworker.

## UTR change (`utr`)

`upi_payment` is now done by a UPI receipt photo **or** by a payment with a valid UTR / UPI reference number (a bank can
check it, a screenshot can be faked). The partial rule (payer's UPI name only) and the weight (15) are unchanged, and the
total is still 100. `assess()` returns `utrs` (`[{entry_id, work_date, utr, amount}]`) and `facts.upi_payment.utrs`; the check
value shows `••••8901` when no payer name is recorded. The printed "Proof attached" list (complaint and caseworker packet) lists
the full numbers with date and amount. The demo is unchanged: it is done by the receipt photo, no UTR is seeded, `demo_reset`
removes any UTR added during rehearsal, and the meter stays Strong (94) with `voice_notes` as the single missing item.
