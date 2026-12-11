# Wage-rule checks (feature "rules")

General information only, never legal advice. **Every legal statement below must be verified with a lawyer before the finale (13 Dec).** The app words them generally ("should", "usually", "ask") and shows a "verify" flag wherever a threshold has not been checked.

Code: `backend/app/rules.py` (logic), `rules_text.py` (8-language wording), `routes/rules.py` (API), migration `160_rules.sql`. Frontend: `features/rules.js`, `rules-strings.js`, `css/features/rules.css`, `casework/rates.js`. Everything is computed at read time from entries; nothing here writes to `entries`, changes a balance or touches a hash.

## Invariants (tested in `tests/test_rules.py`)
- The demo line "आज सरजापुर साइट पर सुरेश ठेकेदार के यहाँ 10 घंटे काम किया, 400 मिले, 300 बाकी" still gives a shortfall of Rs 275 (min 650, expected 975). `wages.wage_check` is unchanged.
- Demo balance stays Rs 650; the hash chain verifies; the 4 city figures (650/600/650/800) come back identical from the new table.
- Overtime is always a separate line/figure ("overtime owed (estimate)"). It is added to the summary only as `summary["rules"]`, never into `net_owed`, totals or shortfall.
- Note on overlap: `wage_check` already pays hours beyond 8 at 2x when it computes the minimum-wage shortfall. The overtime estimate is therefore NOT additive to that shortfall; the UI says so ("do not add the two").

## 1. Overtime
Rule stated generally: work beyond the normal day or week should be paid at not less than twice the ordinary rate (Code on Wages, 2019). Thresholds are data in `rules_config` (all `verify=1`): `overtime_daily_hours=9`, `overtime_weekly_hours=48`, `overtime_multiplier=2`, `overtime_hours_per_day_basis=8`.
- Day overtime = hours on a date (all sites) above the daily cap. Week overtime = week (Mon-Sun) hours above the weekly cap that the day rule has not already counted.
- Owed (estimate) = overtime hours x (day wage / 8) x 2, where the day wage is the higher of the legal minimum (by date and skill) and the engagement's agreed day rate. Halves round up. It is placed on the last entry of that day/week.
- Shown: confirm screen (one calm line, `POST /api/rules/check`), ledger (per row + total), "Check my pay" screen.

## 2. Piece-rate measurement
Table `piece_measurements`: units counted by worker vs contractor, unit rate, optional photo. The photo is an ordinary evidence photo with subkind `measurement` (added to `evidence.PHOTO_KINDS`; capture UI is `app.evidence.startPhoto`). On saving, `attach_latest_photo` links the newest unlinked measurement photo. Flag when the worker counted more than the contractor by more than `measurement_tolerance_pct` (2 %); money at stake = difference x rate.

## 3. Deduction checks
Catalogue (`rules.CATALOGUE`, keyword match on the deduction reason, 8 languages + romanised):
| Category | Result |
|---|---|
| advance recovery, PF/ESI/tax | treated as usually authorised, no warning |
| tools / equipment | warn: usually the employer's to provide; needs written agreement |
| damage / loss | warn: should follow a notice and a chance to explain |
| fine | warn: only for specific faults told beforehand, and limited |
| food / room | warn if no agreed amount is recorded; warn if beyond agreed per-day amount x work days (per-engagement `agreed_food_room_per_day`) |
| no reason written | warn |
| total deductions in a week above `deduction_cap_pct` (50) of that week's earnings | warn (`over_cap`) |
Keyword matching is a heuristic; unknown reasons with text are not flagged. Verify with a lawyer: the 50 % cap, fine rules, notice requirement, whether a deduction needs written consent.

## 4. Equal pay
Gender is optional and worker-entered: the diary owner via `PUT /api/workers/{id}/rules/gender` (F/M/O or null), team members via the existing gang member `gender`. For team entries on the same engagement and date, people with a known gender and hours are compared by pay per hour; a gap above `equal_pay_tolerance_pct` (5 %) between genders raises "same work, different pay" with the rupee gap (to the higher rate). Nobody is guessed. General wording only (equal remuneration principle).

## 5. Rate table `min_wage_rates`
Columns: state, category, skill (unskilled, semi_skilled, skilled, highly_skilled), zone (optional), amount_per_day, effective_from, source_url, verified, note, created_at, created_by. Seeded with the four figures the ledger already used (Karnataka 650, Telangana 600, Tamil Nadu 650, Kerala 800; effective 2000-01-01, verified=0). The older `min_wages` table (casework, hyphenated skills, zones) is untouched and still feeds the claim and case packet; reconciling the two is a known gap.
- `wages.rate_for(conn, state, skill, on_date)`: newest `effective_from <= date`; a skill with no row falls back to unskilled. `wages.min_daily_wage(conn, city, on_date, skill)` is used by `ledger.add_entry`, `/extract` and the voice-agent preview (same numbers until a newer rate is added). Entries keep the shortfall computed when saved (hashed), so adding a rate never rewrites history.
- Skill per engagement: `PUT /api/workers/{id}/engagements/{eid}/rules {skill, zone, agreed_food_room_per_day}`. Default unskilled = old behaviour.
- "Rates last updated <date>, revised twice a year, check with your helpdesk" appears with the underpayment flag (confirm and ledger).

## Endpoints
| | |
|---|---|
| GET `/api/workers/{id}/rules?lang=` | full analysis (overtime, deductions, measurements, equal pay, rate note) |
| POST `/api/rules/check` | confirm-screen check of an unsaved draft |
| GET/PUT `/api/workers/{id}/engagements/{eid}/rules` | skill, zone, agreed food/room |
| PUT `/api/workers/{id}/rules/gender` | optional gender |
| POST/GET `/api/workers/{id}/measurements` | piece-rate counting |
| GET `/api/rules/rates`, `/api/rules/rates/lookup` | public rate table |
| POST `/api/rules/rates` | caseworker only: add a rate (never edit) |
Caseworker UI: floating "Wage rates" button on `/casework.html` (`js/casework/rates.js`).

## Native review needed
All of `rules_text.py` and `rules-strings.js` except hi-IN and en-IN (bn, od, ta, te, kn, ml), plus the native-script keywords in `rules.CATALOGUE`.

## Known gaps
- `/extract` and the voice preview use the unskilled rate (engagement not known yet); saved entries use the engagement's skill.
- `gang.py` and `casework.py` still use the CITIES figures / `min_wages`; they do not read `min_wage_rates`.
- Overtime ignores rest days/holidays and rest intervals; no per-state thresholds (single config).
- Equal pay only compares team entries, not separate engagements of different people.
- Voice-agent tools for these checks are not added.
