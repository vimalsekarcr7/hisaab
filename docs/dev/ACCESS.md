# Access: assisted onboarding, family access, account recovery

Real life: workers are usually registered by an NGO or union helpdesk, several people share one phone, phones get lost, and after an accident or a death the family cannot reach the records. This feature covers those three cases without weakening the existing safety model (PIN, duress PIN, discreet mode, 30-day deletion escrow, consented helpdesk links, audit log).

Code: `backend/app/access.py` (logic, voice tools), `access_text.py` (WhatsApp, card and tool texts in 8 languages), `routes/access.py` (HTTP), `migrations/140_access.sql`, `frontend/js/features/access.js` + `access-strings.js` + `css/features/access.css` (worker app), `frontend/js/casework/onboard.js` (helpdesk "Helpdesk tools" panel), `frontend/family.html` + `js/family.js` (nominee page), `backend/tests/test_access.py`, `scripts/access_frontend_test.mjs`.

## 1. Assisted onboarding

Caseworker dashboard > Helpdesk tools > Register a worker.

- The caseworker records name, language, home state and district, phone (optional), and ticks three attestations: the worker was present, the privacy notice was read aloud in their language and they agreed to the choices, the worker is 18 or older. The notice for the chosen language is shown on screen to read from. The five consents are itemised as the worker chose them; `share_helpdesk` must be on (the helpdesk link is the point of the flow). Who and when is stored in `access_onboardings` and `audit_log` (`assisted_onboarding`).
- The worker gets a Hisaab ID and a random 4-digit temporary PIN (no repeats or runs). The PIN is hashed like any PIN (`identity.set_pin`), shown once to the caseworker, never printed or put in the QR. It expires in 7 days.
- The temp PIN must be changed on first login. The login response carries `must_change_pin: true`; until the worker calls `POST /api/access/change-pin`, every worker route answers `403 {"error":"pin_change_required"}` (gate in `auth.require_worker_access` / `require_worker_self`). After 7 days the temp PIN no longer logs in (`temp_pin_expired`); the helpdesk issues a reset code. Any other PIN change (WhatsApp link, caseworker reset) also ends the obligation: the marker stores a hash of the PIN hash, not the PIN.
- The worker is linked to the caseworker's org with consent recorded (`worker_org_links`).
- Printable ID card: `GET /api/access/card/{worker_id}?size=a6|card&lang=` (caseworker, linked worker only, audited). HTML with print CSS (A6 or 85.6 x 54 mm); use the browser's Print > Save as PDF. Name, Hisaab ID, QR (server-side SVG from `segno`, `currentColor`), helpdesk name and phone (`orgs.phone`, set from the form), "Keep this card safe". The QR opens `{base}/?hid=HS-1234` and nothing else; the app then asks for the PIN. `{base}` is `ACCESS_PUBLIC_BASE`, else `WHATSAPP_PUBLIC_BASE`, else the Vercel default.
- Shared phone ("Who is using this phone?"): with two or more profiles on a phone the setup screen shows a masked list (first letter and the last two digits of the ID) instead of the named list; names appear only after the PIN is entered. More > People on this phone: switch person, add person, remove a profile from this phone. Switching clears `state.worker`, summary, entries, draft and complaint state and closes any PIN pad; each profile keeps its own token. The offline queue stores `worker_id` per item; the people screen shows the count per profile and blocks removing a profile that still has entries waiting. The demo button and the existing profile list are untouched when only one profile exists.

## 2. Nominee / family access

- Worker: More > Family access (add up to 5 nominees: name, relation, phone) or by voice. A living worker can stop everything with one button ("Stop all family access") or by voice.
- It is never automatic. Step 1: a caseworker whose org is linked to the worker records the nominee, the reason (`death`, `serious_injury`, `missing`), what proof they saw (at least a sentence) and that they checked the nominee's photo ID. Step 2: a second check confirms (re-check the proof, write what was confirmed). A different caseworker of the same org must do step 2; if the org has only one caseworker the same person may, and the audit line says so. Only then a code is issued.
- A `death` request is refused if the worker logged in within the last 14 days (`worker_recently_active`): confirm with them first. If the worker has a linked WhatsApp number, the bot messages them when a request is opened.
- **Cooling-off (fix5).** After step 2 the code is not usable for `FAMILY_ACCESS_COOLING_HOURS` hours (default 48,
  `0` switches it off; tests set 0). `access_codes.active_from` (migration `200_fix5.sql`) holds the start; the 30 days of
  use count from then. A correct code before the start gets `403 {"error": "access_not_started", "active_from": ...}`
  (not a failed try: no lockout, no use counted) and `family.html` says "access with this code starts at <time> IST".
  The worker is told on WhatsApp when a number is linked (text in `fix5_text.py` `cool_notify`) and sees a Home banner
  with a "Stop it" button (`access.js`); they can cancel with the existing revoke path (their PIN login) or by sending
  `STOP-FAMILY` / `रोको` on WhatsApp (revokes every open family code and request of the worker(s) linked to that number;
  plain `STOP` still only unlinks WhatsApp). The caseworker dashboard shows "active from <time> IST" and the code panel
  says so. Reason `death` keeps the 14-day login rule and has the cooling-off too. Audit (`identity.audit`):
  `family_cooling_started`, `family_view_before_start` (actor nominee, deduped 60 s), `family_access_revoked`,
  `family_access_stopped_whatsapp`. Time-travel in tests: `access._now` is the injectable clock.
- The code is `XXXX-XXXX-XXXX` (12 characters from an unambiguous alphabet), shown once to the caseworker, stored hashed, valid 30 days, revocable by the worker or the helpdesk, one active code per request.
- The nominee opens `/family.html`, enters the code and gets a read-only view: totals, ledger (GPS positions removed), evidence list with file viewer, the claim document (print or save as PDF) and a guidance screen on compensation in 8 languages. The code goes in the `X-Family-Code` header (never the URL), is held in memory only, and the only endpoints that accept it are the four `GET /api/access/family/*` routes: it is not a session and cannot call any other API. Wrong codes lock the caller's IP bucket after 5 tries (5 min, via `identity` lockouts); the endpoints are also rate limited.
- Audit (`identity.audit`): `nominee_added`, `nominee_removed`, `family_request_opened`, `family_request_confirmed`, `family_request_rejected`, `family_view` (actor `nominee`), `family_access_revoked`. The worker's own access log (`/identity/workers/{id}/access-log`) lists nominee views.
- Duress and discreet mode: a duress (decoy) session sees no nominees and adds nothing (writes are swallowed); the real worker's PIN, discreet mode and duress setup are not touched by any of this. A family code reads the real worker's record regardless of discreet mode (it is not the worker opening the app).
- A worker in the 30-day deletion escrow cannot be accessed through a code.

Guidance wording (in `access-strings.js`, `acc_f_g1` to `acc_f_g5` and `acc_f_lawyer`) is deliberately general: employee's compensation (the Employee's Compensation Act, now also in the Code on Social Security), the state building and construction workers' welfare board death and accident benefits, unpaid wages, the OSH Code's duties on safety and reporting, documents to keep. It always ends with "this is general information, not legal advice; verify with a lawyer". **A lawyer must verify this text, the time limits and the benefit names for each pilot state before launch.**

## 3. Account recovery

- WhatsApp: the linked number sends `RECOVER` (also `recovery`, and the word in each script). The bot replies with a one-time set-PIN link, the existing `/setpin.html` flow from migration 110 (10 minutes, single use, token in the URL fragment, PIN typed on the page only). Limits: 3 per hour per number and per worker (`usage._bump` buckets `recover:wa:` / `recover:w:`, off in tests unless `@pytest.mark.ratelimit`); then a polite "try in an hour" and an audit line. Accounts in the deletion escrow get an explanation, not a link. A number shared by several people is asked to send `WHO` first. Unknown numbers get "no account linked". The link page already refuses the duress PIN as a new PIN.
- Caseworker: Helpdesk tools > Reset a PIN. The caseworker ticks the in-person checklist (photo ID seen, face matches, details match), the server issues an 8-digit one-time code (2 hours, hashed, previous unused codes cancelled; max 3 per worker per hour). The worker taps "Forgot your PIN or have a reset code?" on the login screen, types Hisaab ID, the code and a new PIN (`POST /api/access/recovery/redeem`, public). 5 wrong codes lock that worker's redeem for 5 minutes. On success: new PIN set, login failures cleared, old sessions ended, audit `reset_code_issued` / `pin_reset_redeemed`, and a WhatsApp note to any linked number.
- Escrow, duress, lockouts: a worker in the 30-day wait cannot be issued or redeem a code (409 `deletion_pending`); the existing "restore account" flow comes first. A new PIN equal to the duress PIN is refused (`pin_in_use`); the duress PIN itself is never changed or cleared by recovery. Recovery clears the normal login lockout on purpose (that is its job) but has its own lockout and rate limits.

## Endpoints (all under `/api`)

| Method and path | Who | Purpose |
|---|---|---|
| `POST /access/onboard` | caseworker | assisted onboarding, returns Hisaab ID + temporary PIN once |
| `GET /access/onboarded` | caseworker | recent registrations of this org |
| `GET /access/card/{worker_id}?size=&lang=` | caseworker (linked) | printable ID card HTML |
| `GET /access/status`, `POST /access/change-pin` | worker | temp PIN state, change PIN |
| `GET /access/workers/{id}/family` | worker (self) | nominees + requests |
| `POST /access/workers/{id}/nominees`, `.../nominees/{nid}/remove` | worker (self) | add / remove nominee |
| `POST /access/workers/{id}/family/revoke` | worker (self) | stop all (or one request's) family access |
| `GET /access/workers/{id}/nominees` | caseworker (linked) | list nominees to open a request |
| `GET/POST /access/family/requests`, `POST .../{id}/confirm`, `.../{id}/reject`, `.../{id}/revoke` | caseworker | the two-step process |
| `GET /access/family/view`, `/claim`, `/evidence/{id}/file` | nominee (`X-Family-Code`) | read-only access |
| `POST /access/recovery/issue` | caseworker (linked) | reset code after in-person check |
| `POST /access/recovery/redeem` | public, rate limited | set a new PIN with the reset code |
| WhatsApp text `RECOVER` | linked number | one-time set-PIN link |

Voice tools (`confirm=True`, read back then yes): `add_nominee` ("मेरी पत्नी सुनीता को नॉमिनी बनाओ", "Meri patni Sunita ko nominee banao", "Add my brother Ravi as nominee") and `stop_family_access` ("परिवार की पहुँच बंद करो", "Stop family access"). Spoken replies are in all 8 languages.

## Shared files touched (each marked `access:`)

`backend/app/auth.py` (+7: lazy `_access_gate`, two calls), `routes/identity.py` (login wraps its payload in `access.login_payload`, 2 lines), `routes/__init__.py` (+2), `whatsapp.py` (import + one `RECOVER` command, +4), `requirements.txt` (`segno`), `frontend/js/features/index.js` (+2), `frontend/sw.js` (PRECACHE entries only, VERSION not bumped), `frontend/casework.html` (+1 script line). `access.js` adds its stylesheet from JS so `index.html` is untouched.

## Languages

All strings are in the 8 languages. Hindi and English are the reference; Bengali, Odia, Tamil, Telugu, Kannada and Malayalam were written without a native speaker and **need native review** before a field pilot, especially the legal guidance and the WhatsApp messages.

## Tests

`backend/tests/test_access.py` (28 tests, Sarvam and the Graph API mocked): onboarding auth and org scoping, attestation, consents, link, audit; temp PIN forced change and 7-day expiry; QR/card contents (no PIN) and org scoping; profile token isolation; nominees by screen and by voice tool; two-step requests, read-only scope, expiry, revoke, lockout, audit rows, decoy session, discreet mode; WhatsApp RECOVER (link, single use, rate limit, escrow, unknown and shared number); caseworker recovery (checklist, one use, expiry, lockout, escrow, duress, WhatsApp notice). `node scripts/access_frontend_test.mjs` checks the pure frontend helpers and that every string exists in 8 languages. Headless Chrome smoke test screenshots: `docs/design/access-*.png`.

## Known gaps

- The cooling-off is the same for every reason (default 48 h). A shorter hold for `serious_injury` could be argued; the worker without WhatsApp only sees the banner when they open the app. fix5 texts for languages other than hi and en need native review.
- Caseworker panel is English only (like the rest of the dashboard); the notice to read aloud is shown in the worker's language.
- Native-language review pending (see above); guidance needs a lawyer's check per state.
- Nominee evidence viewer opens files in a new tab; no bulk download. The claim document uses the existing complaint renderer.
- The nominee code is entered on a public page; an IP-based lockout protects it, but a stolen code works until revoked or expired.
