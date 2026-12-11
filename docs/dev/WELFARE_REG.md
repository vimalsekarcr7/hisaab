# Government registrations helper (e-Shram + state construction welfare board / BOCW)

Feature tag `welfare-reg`, migration `180_welfare_reg.sql`. Helps a migrant construction worker find out whether they
can register, what to carry, where to go, records their registration (number, dates, state board) and reminds them
before it lapses. General guidance only: every rule is flagged "verify" in the UI, in the printable record and here.

## What is in it

| Part | Where |
|---|---|
| Logic (eligibility, status CRUD, alerts, WhatsApp pass, work record, voice tools) | `backend/app/welfare_reg.py` |
| 8-language texts (voice, reminders, printable record) | `backend/app/welfare_reg_text.py` |
| Routes | `backend/app/routes/welfare_reg.py` |
| No-LLM voice phrases | `backend/app/welfare_reg_voice.py` (called from `voice_agent_routes.match`) |
| Screen, home banner, strings, styles | `frontend/js/features/welfare-reg.js`, `welfare-reg-strings.js`, `frontend/css/features/welfare-reg.css` |
| Caseworker column | `frontend/js/casework/welfare-reg.js` (one import line in `casework/main.js`) |
| Tests | `backend/tests/test_welfare_reg.py` (18 tests) |

Day counting reuses `welfare.work_days` (distinct work days in the last 365 days incl. today, `balance.is_work_day`:
advance-only, payment, kharchi, no_work rows never count; engagements the worker marked "other" on the Benefits page do
not count as construction; unmarked engagements are assumed construction and the UI says so).

## Endpoints (all under `/api`)

| Method + path | Who | Notes |
|---|---|---|
| `GET /workers/{id}/welfare-reg` | worker, or linked caseworker | both schemes + `alerts` (+ text in worker language) + board. Full `number` only for the worker's own token; a caseworker token gets `number_masked` only |
| `PUT /workers/{id}/welfare-reg/{scheme}` | worker only (`require_worker_self`) | `scheme` = `eshram` or `bocw`; body `registered, number, state, registered_on, expires_on`. Un-registering clears number and dates |
| `GET /workers/{id}/welfare-reg/check?age=&epfo=&taxpayer=` | worker / linked caseworker | eligibility verdicts, days from the ledger, documents, steps, official links, `next` step |
| `GET /workers/{id}/welfare-reg/work-record[?format=json]` | worker / linked caseworker | printable HTML (worker language + English) listing construction days with ledger entry id + hash prefix |
| `GET /casework/welfare-reg/statuses` | caseworker, read only | statuses of the org's linked (consented, not revoked) workers, masked numbers; audit-logged (`welfare_reg_list`) |

No write route exists for caseworkers. Registration numbers are stored as typed (4 to 40 letters, digits, space, `/`, `-`);
the e-Shram UAN is not the Aadhaar number and the form says so; no Aadhaar number is collected.

## Voice

Tools `registration_status` and `start_registration` (agent_tools registry, group `legal`), plus keyword routes for the
no-LLM path (all 8 languages and romanised Hindi), e.g. "मेरा लेबर कार्ड कब खत्म होगा?" -> `registration_status`,
"ई-श्रम कार्ड बनवाना है" -> `start_registration` (opens screen `wreg`). "e-shram kaise banwaye" (how-to) still goes to
the existing benefits guide.

## Reminders

* In-app: a banner on Home (slot `homeTop`) for renewal due in 30 days, in 7 days, expired, and "you now have 90
  construction days, you can apply" (only while not registered with the board).
* WhatsApp: `whatsapp.run_reminders` (daily cron) now ends with `welfare_reg.run_reminders` (additive, 5 lines in
  `whatsapp.py`). Rules, following the existing reminder pattern: only linked numbers that are `active` (STOP unlinks);
  plain text only and only inside the 24 h customer service window (no template is used for these, so nothing is sent
  outside the window); none between 20:00 and 08:00 IST; at most one WhatsApp reminder per worker per day, shared with
  the overdue-wage reminder through `wa_reminders`; each alert at most once (`wreg_reminders`, key = alert kind + expiry
  date); a failed send is retried on the next run. Text never contains the registration number. whatsapp.py had no
  quiet-hours rule before: the 20:00-08:00 window is new and applies to this pass only.

## Demo

Ramesh (HS-1001) shows "not registered with the board, 12 construction days, 78 more needed" with the next step "get
e-Shram first" with no change to the seed. `demo_reset` clears `welfare_regs` and `wreg_reminders` for the demo worker
(two names added to `_BY_WORKER`). Balance and the 12 demo lines are unchanged (asserted in tests).

## Official sources (fetched and checked 2026-12-11)

Only links that loaded and identified themselves are in the app. Page content checked by fetching; "title" is the HTML
title returned.

| Link | Used for | Check |
|---|---|---|
| https://eshram.gov.in | e-Shram portal | HTTP 200, title "Home \| e-Shram", Ministry of Labour & Employment page |
| https://register.eshram.gov.in | e-Shram self-registration | HTTP 200, title "NDUW_Meg ..." (e-Shram registration app) |
| https://kbocwwb.karnataka.gov.in | Karnataka BOCW welfare board | HTTP 200, title "KBOCWWB" (single page app, no readable content: board identified by the name only) |
| https://mahabocw.in | Maharashtra BOCW welfare board | HTTP 200, title "Maharashtra Building & Other Construction Workers Welfare Board". Page says: workers 18 to 60, 90 days of construction work in the previous 12 months, Form V with age proof, 90-day work certificate, residence proof, identity proof, 3 photos; online renewal; registration/renewal fee free per a notice dated 13 Aug 2025 |
| https://tnuwwb.tn.gov.in | Tamil Nadu unorganised workers welfare boards (construction workers' board is one of them) | HTTP 200, title "Tamil Nadu Unorganised Worker Welfare Boards :: Login" |
| https://labour.telangana.gov.in | Telangana Department of Labour | HTTP 200, title "Department of Labour - Government Of Telangana" (the board's own site was not verified) |
| https://locator.csccloud.in | CSC locator | HTTP 200, title "CSC Locator" |

Not included because they did not load or could not be identified: Kerala board sites (`labourwelfarefund.kerala.gov.in`,
`bocw.kerala.gov.in`: no response), `tsbocwwb.telangana.gov.in` (no response), `kbocwwb.in` (no title), `tnlabour.tn.gov.in`
(no response). `labour.gov.in` returns 200 but a blank title and `eshram.gov.in/frequently-asked-questions` is 404. The
app shows "we do not have a checked site for your state, ask a labour office or helpdesk" for states without a link.
Kerala is in the state table with a board name but no link.

## Things to verify before relying on them ("verify" list)

* e-Shram eligibility used in the check: age 16 to 59, not an EPFO/ESIC member, not an income tax payer; free
  registration; Aadhaar-linked mobile for self-registration; CSC / labour office assistance. These come from general
  knowledge of the scheme, not from a fetched page (eshram.gov.in is a JavaScript app and the FAQ page was not
  fetchable): confirm on the portal. No helpline number is shown because none could be verified.
* BOCW: "about 90 days of construction work in the last 12 months" and age 18 to 60 are confirmed only for Maharashtra
  (above). Other states differ (age, days, documents, renewal period, fee): the UI says "many boards ask for 90" and
  "ask the board how often to renew". The renewal period is not assumed anywhere.
* The Social Security Code 2020 changes (see `welfare.py`) may change BOCW board rules; the UI never states a legal
  entitlement, only what to check.
* Documents lists are indicative; the board decides.

## The work record is not a certificate

`GET .../work-record` prints the worker's own diary days (hash-chained ledger) with an unmissable box: "the worker's own
record, not an official or board certificate; it can be shown to an employer, contractor or union when asking for a
90-day work certificate; what a board accepts differs by state". It has a signature block for whoever confirms it.
The existing "work days certificate request" on the Benefits page is unchanged.

## Translations

Hindi and English are the reference. bn, od, ta, te, kn, ml strings (frontend `welfare-reg-strings.js`, backend
`welfare_reg_text.py`) were drafted by the assistant: NATIVE REVIEW NEEDED before the finale, particularly the
legal-sounding lines (disclaimer, eligibility questions, renewal reminders).

## Shared-file edits (all marked `welfare-reg:`)

`routes/__init__.py` (+2), `whatsapp.py` (+5, additive at the end of `run_reminders`), `demo_reset.py` (+1 line, two table
names), `voice_agent_routes.py` (+4, route before the benefits block), `frontend/index.html` (+1 css link),
`js/features/index.js` (+2), `sw.js` (PRECACHE entries only, VERSION not bumped), `js/casework/main.js` (+1 import),
`js/features/welfare.js` (+2: entry button on the Benefits screen).

## Tests

`docker run --rm -e SARVAM_API_KEY= hisaab-wreg-test python -m pytest -q` (SQLite) and the Postgres variant in
`FEATURE_CONTRACT.md` section 5: full suite 961 passed, 2 skipped on both. Sarvam and the WhatsApp sender are mocked.
Screenshots (390x844): `docs/design/welfare-reg-*.png`.
