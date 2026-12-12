# "Try it yourself" sandbox

Why: at the finale many mentors use the live app at once. If they all tapped "Demo: Ramesh" they would change ONE shared account and spoil it for each other and for the stage demo. Now the first screen offers a private, 24-hour copy of the demo diary. The shared presenter demo (HS-1001) is unchanged.

## What a visitor gets

`POST /api/sandbox/start {"language": "<code>"}` (public) creates a new worker that looks exactly like Ramesh: 12 hash-chained work days, 2 engagements, balance owed 650, 200 overdue, contractor identity + site board + receipt + witness (proof Strong, 94), the fictional chain and hiring terms. Name "Ramesh (your copy)" (localised), Hisaab ID in the `HS-S####` series (falls back to 5 and 6 digits), random 4-digit PIN (shown once on the "ready" card, stored hashed like any PIN), language = the setup choice, consents like the demo's (voice and photos on, the rest off). The response is the `/identity/login` payload (token, worker, consents, ...) plus `pin` and `sandbox: {created_at, ttl_hours}`, so the app logs in and lands on Home. The visitor can log in again with ID + PIN on another phone; the shared-phone profile switcher lists the profile like any other.

## How seeding is reused (nothing duplicated)

`sandbox.create` inserts the worker (`is_sandbox=1`), credentials and consents, then calls `seed.seed_diary(conn, worker, today)`, the same function the boot seed and `demo_reset` use. That function writes the entries and engagements and calls `proof.seed_demo` and `chain.seed_demo` itself, so any change to the demo diary reaches sandboxes automatically. Creation runs in one transaction (Postgres advisory lock 727277).

Not copied, on purpose: the two helpdesk **cases** and the **link to the DEMO helpdesk**. Cases belong to an org, so copying them would fill the founder's caseworker dashboard with hundreds of rows. Test: `/api/casework/workers` and `/cases` are identical before and after `start`. A sandbox visitor who types helpdesk code `DEMO` in More > Helpdesk (the normal flow) does link their copy and appears on the dashboard; no toggle was added because that existing flow already is the opt-in, and it is deleted with the copy after 24 h.

## Clean-up design

`sandbox.cleanup(conn, now=None, make_room=0)`:
1. deletes every sandbox worker with `created_at <= now - 24 h` (`SANDBOX_TTL_HOURS`);
2. if more than `SANDBOX_MAX - make_room` remain, deletes the oldest.

Deleting one worker (`sandbox.purge`) = `demo_reset._clear` (children first: custody, entry_members, case notes, agent turns, then the whole `_BY_WORKER` table list) + `identity.erase_worker` (purge hooks, then **every table that has a `worker_id` column**, discovered from the catalog, so tables added later are covered, plus sessions and the worker row) + audit rows and rate-limit buckets of that worker. `purge` refuses anything that is not `is_sandbox=1` with an `HS-S` ID, and never HS-1001.

Triggers: lazily at the start of every `/api/sandbox/start` (with `make_room=1`, so the cap is enforced before the new copy is added), and in the daily reminders cron (`routes/whatsapp.py::_reminders`, errors swallowed). `demo_reset` is scoped to HS-1001 and never touches sandbox workers (tested, including a modified copy).

## Limits

| Env | Default | Meaning |
|---|---|---|
| `SANDBOX_RATE_IP` | 60 | starts per hour per IP (0 = unlimited). Hourly bucket in `rate_limits` via `usage._bump`; same salt, `RATE_LIMITS_ENABLED` switch and 429 shape as `usage.rate_limit`. Generous because a venue shares one IP. |
| `SANDBOX_MAX` | 500 | live sandboxes; when full the oldest are removed |
| `SANDBOX_TTL_HOURS` | 24 | lifetime |
| `SANDBOX_VOICE_TURNS_PER_DAY` | 40 | STT calls per sandbox worker per IST day (the normal quota is 80; the lower value wins) |
| `SANDBOX_CHAT_CALLS_PER_DAY` | 60 | LLM calls per sandbox worker per day (normal 120) |

Sandbox workers also get the normal per-worker TTS quota, the per-minute worker/IP rate limits and the global daily Sarvam budget. The hook is one marked line in `usage.preflight` calling `sandbox.quota_cap`.

`/api/sandbox/start` returns 404 when `DEMO_SEED` is off (production without demo data is unchanged; the setup screen only shows the button when `/api/identity/demo` says the demo is available).

## Frontend

- `js/features/sandbox.js` (+ `sandbox-strings.js`, `css/features/sandbox.css`, stylesheet injected by the module): primary "Try it yourself" button with the one-line explanation (sticky at the bottom of the language screen so it is visible without scrolling), the ready card (ID + PIN once), and the dismissible Home chip "Your demo copy · resets in N h" (top of the Home slot; dismissal is remembered per copy in localStorage).
- `screens/setup.js` (marked `// sandbox:`): the demo button keeps `[data-action=demo-worker]` and its behaviour but is smaller (`sbx-presenter`) and labelled "Presenter demo (shared): Ramesh, PIN 1234"; "Next" becomes the quieter "Start my own diary" when the sandbox is available; the profile screen gets a compact "Try it yourself" button for another copy.
- `features/index.js` (1 import), `sw.js` (new files in PRECACHE, VERSION v18 -> v19).

## Strings and review

Keys: `sbx_try sbx_try_hint sbx_own sbx_presenter sbx_busy sbx_fail sbx_ready sbx_pin_label sbx_ready_note sbx_go sbx_chip sbx_close` in all 12 languages (hi en mr gu pa as bn od ta te kn ml). Hindi and English are reviewed by us. **bn, od, ta, te, kn, ml, mr, gu, pa, as are Claude drafts and need native-speaker review**, as does the localised worker name in `sandbox.NAMES`.

## Tests

`backend/tests/test_sandbox.py` (SQLite and Postgres): exact copy (balance, overdue, proof level, chain valid, counts, equal to Ramesh), unique IDs/PINs, PIN hashed, login + token (with enforcement on), isolation from the dashboard, demo_reset unaffected both ways, 24 h clean-up with injectable clock and no orphans, lazy clean-up on start, cron hook, cap, per-IP hourly rate limit, quotas, Ramesh and real workers never deleted.

## Known gaps

- Cap enforcement runs just before the insert, not atomically with it, so a burst of simultaneous starts can overshoot `SANDBOX_MAX` by a few; the next start or the cron trims it.
- Sandbox workers appear in `GET /api/workers` like any worker (that endpoint already lists everyone).
- The copy has no helpdesk cases (see above), so the caseworker-facing screens inside the copy are empty until it is linked.
- A visitor on a phone that already has profiles uses "Add new person > Try it yourself" or the compact button on the profile screen.
