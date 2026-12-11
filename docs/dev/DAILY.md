# daily: site check-in, ration card portability, translation reports

Tag `daily`, migration `230_daily.sql`, backend `app/daily.py` (+ `daily_text.py`, `daily_voice.py`, `routes/daily.py`),
frontend `js/features/daily.js` (+ `daily-strings.js`, `css/features/daily.css`), caseworker `js/casework/translations.js`.
Tests: `backend/tests/test_daily.py`.

## 1. Site check-in (proof of presence)

* One tap "I'm at the site" (home, via the `homeTop` slot) or voice. Once per day per engagement (`UNIQUE(worker_id, engagement_id, day)`, IST day).
* Stored twice: a hash-chained ledger **note** (`entry_type='note'`, `meta.kind='checkin'`; `meta` is covered by hash v2, so time,
  location class and rounded coordinates are tamper-evident) and an index row in `checkins` (the 30-day strip, once-a-day rule).
  Notes never touch balances, days worked or overdue (`balance.py` ignores them); the chain stays valid.
* **Location**: only if the worker's `location` consent is ON (default OFF) and the browser grants it. The server enforces it:
  without consent any coordinates in the request are dropped and only the time is stored (the reply says so in the worker's language).
  Coordinates are rounded to 3 decimals (~110 m) plus accuracy in metres.
* **Site comparison** (never blocks): `at_site` if distance to the engagement's `site_lat/lng` <= 300 m + min(accuracy, 200 m);
  `away` if farther; `unknown` if the site location is not set, accuracy > 1000 m, or no GPS fix.
* First use shows a privacy explanation (`daily_prefs.intro_seen`); the check-in screen has a turn-off switch (`daily_prefs.checkin_on`).
  Discreet mode hides the home button and the ledger strip (`button_visible=false`).
* **Proof meter**: optional bonus check `checkins`, shown only once the engagement has at least one check-in. 2 points for 1-2 days,
  4 points for 3+ days, score capped at 100, never offered as "next step". It is NOT in `proof.CHECKS` (those stay at 100), so the
  demo (no check-ins) stays 94 / Strong with one missing item.
* Voice: tool `site_checkin`. With location consent ON it opens the check-in screen (the browser holds the GPS); otherwise it records the time at once.
* Demo: nothing is seeded (the demo shows the button live). `demo_reset` clears `checkins`, `daily_prefs`, `ration_checklist` of the demo worker (the
  check-in notes go with the entries).

## 2. Ration card away from home (ONORC)

Screen `ration`: what it is, who can use it, what to carry, how to find a shop in the work state, official sources, a 4-item tick-list
(localStorage + `ration_checklist`). All rules are general guidance and carry a "verify" flag; the Aadhaar linking is mentioned only because the scheme requires it.

### Sources read (WebFetch, 2026-12-11)

| URL | What was verified |
|---|---|
| https://impds.nic.in/ | Official IMPDS portal homepage; under "Download Mobile App" it lists **"Mera Ration (Android)"** and "Anna Mitra". No helpline, no shop locator text on the page. |
| https://dfpd.gov.in/ | Department of Food and Public Distribution; the page shows **"Toll Free Number: 1967"** with no stated purpose, and no ONORC page link. |

Linked in the app: only those two hosts (a test fails on any other URL). The toll-free number 1967 is shown **with a "verify" flag** because the
page does not say it answers ration portability questions. **Not verified, therefore omitted**: the 14445 ONORC helpline, any app deep link,
the Mera Ration app's shop-locator feature (the UI tells the worker to check in the app themselves), per-state portal links, state shop-locator URLs.
`GET /api/ration/onorc` returns `sources`, `helpline` (`verified: false`), `checked_on`.

Voice: tool `ration_here` (keyword route, 12 languages, e.g. "राशन कार्ड यहाँ चलेगा?", "can I get ration here?").

## 3. Report a wrong translation

* Worker: More > "Report a wrong translation" (`langreport`), a small link under the language chooser on the setup screen, and a long-press (or context menu)
  on the read-back text (`.said-row .txt`) or a voice-assistant bubble (`#va-log .va-b`). The report carries screen, string key (optional), the shown text,
  language, an optional typed or spoken correction (speech goes through the normal transcribe path) and the source (`settings|readback|caseworker`).
* Stored in `translation_reports` with the worker id only (no name, phone or other PII). Rate limit: 10 reports per reporter per hour (429).
* Caseworkers: floating "Translation reports" button on `casework.html` (`js/casework/translations.js`) shows counts per language and key, all reports,
  a status switch (`new|reviewed|fixed|wontfix`) and **Export CSV** (cells that start with `= + - @` are prefixed with `'`). A caseworker may also POST a report.
* **Native-review workflow**: (1) reviewers get the CSV (`GET /api/casework/translation-reports.csv`, or the button) filtered to their language;
  (2) they fix the string in `frontend/js/features/*-strings.js`, `frontend/js/lang/*.js` or the backend text module named by the key/screen, and note whether the
  language's `reviewed` flag in `languages.py` can flip; (3) the caseworker sets the rows to `fixed` (or `wontfix`); (4) the top rows by count are the next review batch.
  Unreviewed new-language text is listed in `docs/dev/LANGUAGES.md` section 5; this backlog now feeds it.

## Endpoints

`GET|POST /api/workers/{id}/checkin`, `PUT .../checkin/settings`, `GET .../checkins`, `GET /api/ration/onorc`,
`GET|PUT /api/workers/{id}/ration-checklist`, `POST /api/translation-reports`, `GET /api/casework/translation-reports(.csv)`,
`PATCH /api/casework/translation-reports/{id}`. Worker routes use `require_worker_access` / `require_worker_self`; casework routes `require_caseworker`.

## Needs native review

All ten non-hi/en languages in `daily_text.py` and `daily-strings.js`, and the voice keywords in `daily_voice.py` (Assamese and Marathi weakest).

## Shared-file edits (all marked `daily:`)

`routes/__init__.py` (router), `voice_agent_routes.py` (route call, 4 lines), `proof.py` (bonus check, 5 lines), `demo_reset.py` (3 table names),
`features/index.js` (register), `sw.js` PRECACHE (4 paths; VERSION not bumped), `casework.html` (one script line).
More rows `ration`, `langreport` (and `checkin`) are pushed to `app.slots.moreItems` by `daily.js`; `more.js` is untouched, so they land in "Settings" until placed in `GROUPS` at merge.
