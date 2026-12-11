# Hisaab feature contract

Six agents build in parallel git worktrees on top of this foundation. Everyone codes against the
APIs below and stays inside their own files. Shared files get **minimal, additive edits only**.

## 1. File ownership

| Agent | Owns (free to edit) | Migration |
|---|---|---|
| 1 platform / PWA / APK / Postgres | `backend/app/routes/platform.py`, `frontend/js/features/offline.js`, `frontend/css/features/offline.css`, new `frontend/sw.js`, `frontend/manifest.webmanifest`, deploy files (Dockerfile*, docker-compose.yml) | `060_platform.sql` |
| 2 smarter ledger | `backend/app/routes/ledger_ext.py`, `frontend/js/features/ledger.js`, `frontend/css/features/ledger.css`, `ledger.py` (entry types, validation, hashing: see 6) | `010_ledger.sql` |
| 3 evidence capture | `backend/app/routes/evidence.py`, `frontend/js/features/evidence.js`, `frontend/css/features/evidence.css` | `020_evidence.sql` |
| 4 identity / safety / consent | `backend/app/auth.py`, `backend/app/routes/identity.py`, `frontend/js/features/identity.js`, `frontend/css/features/identity.css` | `030_identity.sql` |
| 5 caseworker + legal claim | `backend/app/routes/casework.py`, `frontend/casework.html`, `frontend/js/casework/**`, `frontend/css/casework.css`, `frontend/js/features/casework.js`, `frontend/css/features/casework.css` | `040_casework.sql` |
| 6 voice agent | `backend/app/routes/voice_agent.py`, `frontend/js/features/voice-agent.js`, `frontend/css/features/voice-agent.css` | `050_voice_agent.sql` |

**Shared files** (everyone may touch, additive only, keep diffs tiny so merges are trivial):
`backend/app/main.py`, `db.py`, `hooks.py`, `agent_tools.py` (adding `register(Tool(...))` calls is fine
from your own module instead), `models.py`, `config.py`, `i18n.py`, `complaint.py`,
`frontend/js/core.js`, `app.js`, `i18n.js`, `api.js`, `hooks.js`, `screens/*.js`, `mic.js`,
`frontend/index.html`, `frontend/css/styles.css`, `backend/requirements.txt`,
`frontend/js/features/index.js` (already wired; do not reorder).

Rules: never reformat or move code you do not own. Prefer adding a hook/slot call from your module
over editing a core file. If you must edit a shared file, add lines, do not restructure.
Tests: put yours in `backend/tests/test_<feature>.py` (one file per agent).

## 2. Backend contract

### Database (`backend/app/db.py`)
- SQLite by default (`DATABASE_PATH`); Postgres when `DATABASE_URL=postgres(ql)://...` (psycopg 3).
- `with db.get_conn() as conn:` yields a `Conn`. Connections are autocommit.
  - `conn.execute(sql, params=())` -> result with `.fetchone()` (dict or None), `.fetchall()` (list of dicts), `.rowcount`, and iterable.
  - **Write SQL with `?` placeholders** in SQLite-compatible syntax. Do not put a literal `?` in SQL strings. Do not use `lastrowid` / `row[0]` / `sqlite3.Row`.
  - `conn.insert(sql, params) -> int` returns the new id. The table must have an `id` primary key.
  - `with conn.transaction():` atomic group (SQLite `BEGIN IMMEDIATE`, Postgres `BEGIN`); nested use joins the outer one.
  - `conn.lock_worker(worker_id)` inside a transaction serialises writers of one worker's hash chain.
  - `conn.dialect` is `"sqlite"` or `"postgres"`; avoid dialect-specific SQL (no `INSERT OR IGNORE`, no `AUTOINCREMENT` outside migrations, no `PRAGMA`, no `now()`; store timestamps as ISO text like the rest of the schema).
  - `db.get_worker(conn, id)`, `db.worker_count(conn)`.

### Migrations (`backend/app/migrations/NNN_name.sql`)
- Applied once each in filename order at startup, recorded in `schema_migrations(name, applied_at)`.
- Write **SQLite dialect**. For Postgres the runner translates `INTEGER PRIMARY KEY AUTOINCREMENT` -> `BIGSERIAL PRIMARY KEY`, `BLOB` -> `BYTEA`, `REAL` -> `DOUBLE PRECISION`. Use `TEXT` for dates and JSON, `INTEGER` for ints and booleans (0/1).
- Statements are split on `;` (comments and quotes are respected). No triggers, no `$$` bodies, no `PRAGMA`.
- Use your reserved file only (`010` ledger, `020` evidence, `030` identity, `040` casework, `050` voice agent, `060` platform). Need a second one? Use the next number in your hundred-range, e.g. `011_ledger_more.sql`. **Never edit a migration that is already committed to `finale`; add a new file.**
- Prefer `CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ... ADD COLUMN` (works on both DBs). Always create an `id INTEGER PRIMARY KEY AUTOINCREMENT` on new tables if you will `conn.insert` into them.
- `002_foundation.sql` added to `entries`: `entry_type TEXT NOT NULL DEFAULT 'work'`, `engagement_id INTEGER`, `audio_id INTEGER`, `meta TEXT` (JSON text; the API reads/writes it as a dict).

### Routers (`backend/app/routes/`)
One module per feature: `ledger_ext.py`, `evidence.py`, `identity.py`, `casework.py`, `voice_agent.py`, `platform.py`. Each exposes `router = APIRouter()`, included in `main.py` under `/api` (so `@router.get("/evidence/x")` is `GET /api/evidence/x`). Each has a trivial `GET /api/<name>/ping` (`ledger`, `evidence`, `identity`, `casework`, `voice-agent`, `platform`); delete it if you like. Register hooks and agent tools at import time in your module.

### Hooks (`backend/app/hooks.py`)
Module-level lists; append at import time.

| List | Signature | Notes |
|---|---|---|
| `before_entry_save` | `(conn, worker, data)` | may mutate `data` or raise `HTTPException`; `data` contains unknown request keys too |
| `after_entry_save` | `(conn, worker, saved_entry)` | same transaction as the insert; raising rolls the save back |
| `after_transcribe` | `(raw_audio: bytes, mime, worker_id, result)` | may add keys (e.g. `audio_id`) to `result`; errors are logged and swallowed |
| `complaint_sections` | `(conn, worker, official_lang) -> str` | HTML fragment inserted before the declaration; errors are logged and skipped |
| `summary_extras` | `(conn, worker, summary)` | may add keys to the summary dict; errors are logged and skipped |

Wired into: `ledger.save_entry` (before/after save), `POST /api/transcribe` (after_transcribe), `GET /api/workers/{id}/complaint` (complaint_sections), `ledger.summary` (summary_extras; so it also feeds `/summary`, `/complaint/summary` and the complaint page).

### Saving entries
Always save through `ledger.save_entry(conn, worker, data)` (validate -> before hooks -> append in one transaction -> after hooks). `POST /api/entries` and voice-agent tools use it. `EntryIn` accepts extra keys (`extra="allow"`), plus `entry_type` (default `work`), `engagement_id`, `audio_id`, `meta` (dict).
Validation lives in `ledger.validate_entry`. The "needs hours, times or an amount" rule applies to the types in `ledger.ENTRY_TYPES_REQUIRING_CONTENT` (`{"work"}`); other types (`advance`, `kharchi`, `deduction`, `settlement`, `no_work`, `note`, ...) skip it. The ledger agent extends `validate_entry` / `entry_has_content` / that set.

### Auth (`backend/app/auth.py`, identity agent)
- `require_worker_access(request, worker_id) -> None` raises `HTTPException(401/403)` to deny. Already called in every worker-scoped route (`GET /workers/{id}`, `/entries`, `/summary`, `/verify`, `/complaint`, `/complaint/summary`, `POST /extract`, `POST /entries`, `POST /transcribe` when `worker_id` is sent). **Call it in every new route that takes a worker id**, via the module (`auth.require_worker_access(...)`, not `from .auth import ...`) so it can be monkeypatched.
- `require_caseworker(request) -> dict` returns `{"id", "org", "name"}` (placeholder: demo caseworker). Use it as the guard on caseworker routes.
- `POST /api/transcribe` accepts optional form field `worker_id`.

### Voice agent tools (`backend/app/agent_tools.py`)
```python
from .. import agent_tools
agent_tools.register(agent_tools.Tool(
    name="log_advance",                      # snake_case, unique
    description="Record money the worker took in advance.",   # English, for the LLM
    parameters={"type": "object", "properties": {"amount": {"type": "number"}}, "required": ["amount"]},
    handler=preview_fn,                      # (conn, worker, args) -> dict
    confirm=True,                            # writes money records -> read back + wait for yes
    commit=commit_fn,                        # required when confirm=True
    examples=["Maine 500 advance liya", "मैंने 500 एडवांस लिया"],
))
```
Handler result: `{"ok": bool, "speak": str | {lang_code: str}, "ui": {"go": "<screen>", ...} (optional), "data": {...}}`. A plain `str` is already in the worker's language; use `agent_tools.speak_text(result, lang)` to resolve either form.
- `confirm=False` tools just run `handler`.
- `confirm=True`: `handler` is the PREVIEW and must not write; it returns the read-back text in `speak` and `data["pending"] = {"tool": name, "args": {...}}`. After the worker says yes, call `run_tool(name, conn, worker, pending["args"], confirmed=True)` which runs `commit`. Save with `ledger.save_entry`.
- Execute tools only through `agent_tools.run_tool(name, conn, worker, args, confirmed=False)`. `tool_specs()` gives the OpenAI-style function list for the LLM. `TOOLS` is the registry.
- Starter tools: `get_balance`, `log_work_entry` (preview + commit), `open_screen` (`home|ledger|complaint|more`).
- Any `ui.go` value must be a name in `app.screens` (frontend).

## 3. Frontend contract

ES modules, no build step. `frontend/js/app.js` creates the single `app` object (`core.js`), registers the built-in screens, then calls each `features/*.js` `register(app)` **before the first render**. `window.hisaab` is the same object (debugging, e2e tests).

```js
export function register(app) {
  app.addStrings({ my_key: { 'hi-IN': '...', 'bn-IN': '...', 'od-IN': '...', 'ta-IN': '...', 'te-IN': '...', 'kn-IN': '...', 'ml-IN': '...', 'en-IN': '...' } });
  app.screens.evidence = () => `<h1>${app.esc(app.T('my_key'))}</h1>`;
  app.actions['my-action'] = (el, ev) => { ... };          // <button data-action="my-action">
  app.slots.moreItems.push({ id: 'evidence', icon: '📎', labelKey: 'my_key', screen: 'evidence' });
  app.hooks.onScreen.push((name) => { ... });
}
```

| `app.` | Meaning |
|---|---|
| `state` | shared mutable state (`lang`, `screen`, `worker`, `summary`, `entries`, `draft`, `draftMeta`, `cfg`, `health`, `busy`, ...). Add your own keys under a namespace, e.g. `state.evidence`. |
| `render()` | re-render the current screen (header, banner, nav, screen) |
| `go(screen)` | navigate; runs `app.loaders[screen]` and `hooks.onScreen` |
| `T(key, vars)` / `lang()` / `addStrings(map)` | i18n using the current language |
| `speak(text, lang, btn?, {quiet?})` / `stopSpeech()` | server TTS with browser fallback |
| `toast(msg, kind='', ms)` | `kind` is `''`, `'ok'` or `'err'` |
| `esc`, `inr`, `num`, `fmtDate(iso, lang, opts)`, `$`, `store` | helpers (`store` = safe localStorage) |
| `api` | named helpers (`summary`, `entries`, `saveEntry`, `transcribe`, ...) plus low-level `request(path, opts, timeoutMs)`, `get(path)`, `post(path, body)`, `postForm(path, formData)`; paths are relative to `/api`; all go through `hooks.beforeRequest` |
| `recorder` | shared single mic: `supported()`, `isBusy()`, `state()`, `start({onTick,onAuto,onLevel})`, `stop() -> {blob,mime,ext,ms}\|null`, `cancel()`, `transcribe(rec, language?, workerId?)` (uploads, runs `afterTranscribe` hooks). `start` returns `false` if the mic is already in use, so a global push-to-talk will not break the Home mic. |
| `screens` | name -> `() => HTML string` (built-ins: `setup home confirm ledger complaint more`) |
| `actions` | `data-action` name -> `(el, ev)`; one delegated click handler |
| `nav` | bottom-nav tabs `{id, icon, labelKey}` (home, ledger, complaint, more). The nav is shown on a screen if it is a nav tab, a `moreItems` screen, or in `app.navScreens` (a Set). |
| `loaders` | screen name -> function run by `go()` (load your data here) |
| `slots` | arrays of render functions returning HTML: `homeTop`, `homeBottom`, `confirmExtras`, `ledgerTop`, `ledgerEntryExtras(entry)`, `complaintExtras`, `setupExtras`; plus `moreItems` = `{id, icon, labelKey, screen}` |
| `hooks` | `onBoot(app)` async; `beforeRequest(opts, path) => opts` (identity adds the auth header); `beforeSave(entry) => entry\|false` async (cancel with false; add `audio_id`, `meta`, `entry_type`); `afterSave(saved)` async; `afterTranscribe(res)`; `onScreen(name)`. Extras: `beforeNav()`, `afterRender(root)` (bind events here), `afterData(screen)` |
| others | `loadData(force)`, `setWorker(w)`, `guard(btn, fn)`, `errMsg(e)`, `geo()`, `overlay(html, busy)`, `busyOverlay(key)`, `runExtract(transcript, lang, transcribeRes)`, `slot(name, ...args)`, `runHooks(name, ...args)`, `boot()` |

`state.draftMeta.transcribe` holds the `/api/transcribe` response of the recording that produced the draft (so an evidence feature can read `audio_id` in `beforeSave`). Hook errors are caught and logged; they never break the app.

CSS: your own file in `frontend/css/features/` (already linked in `index.html`). Prefix classes with your feature name. Reuse the CSS variables in `styles.css`.

Separate caseworker page: `frontend/casework.html` -> `frontend/js/casework/main.js` + `frontend/css/casework.css`, served at `/casework.html`.

## 4. i18n rule
Every user-visible string exists in **all 8 languages in native script**: `hi-IN bn-IN od-IN ta-IN te-IN kn-IN ml-IN en-IN`. Frontend: `app.addStrings` in your own module. Backend spoken or printed text: add to your own module (a dict keyed by language code), or to `i18n.py` only by appending. Numbers in speech are written for TTS (digits are fine). Never hardcode English in UI.

## 5. Testing
- Add `backend/tests/test_<feature>.py`; use the `client` and `conn` fixtures from `conftest.py` (temp SQLite DB, no Sarvam key, demo worker id 1 seeded). Do not depend on network or keys; monkeypatch `sarvam.*`.
- Hooks you register in tests must be removed afterwards.
- Run (local Python lacks deps, use Docker; backend tests live in the image):
  ```
  docker build -t hisaab-<you>-test .
  docker run --rm -e SARVAM_API_KEY= hisaab-<you>-test python -m pytest -q
  ```
  Postgres run (own container name and network):
  ```
  docker network create hisaab-pg-<you>
  docker run -d --name hisaab-pg-<you> --network hisaab-pg-<you> -e POSTGRES_PASSWORD=pg postgres:16-alpine
  docker run --rm --network hisaab-pg-<you> -e SARVAM_API_KEY= \
    -e TEST_DATABASE_URL=postgresql://postgres:pg@hisaab-pg-<you>:5432/postgres \
    hisaab-<you>-test python -m pytest -q
  docker rm -f hisaab-pg-<you>; docker network rm hisaab-pg-<you>
  ```
  `TEST_DATABASE_URL` wipes the `public` schema first. Your SQL must pass on both DBs.
- Frontend: `node --check` each JS file (copy to `.mjs`), and load the page in headless Chrome; check no console errors.

## 6. Ledger hash rule
`ledger.HASHED_FIELDS` is unchanged: the new columns (`entry_type`, `engagement_id`, `audio_id`, `meta`) are **not** covered by the hash, and existing entries must keep verifying. If the ledger agent wants them tamper-evident they must version the payload (e.g. hash v2 only for rows whose `entry_type != 'work'` or that carry a marker), keeping v1 rows verifiable. Never rewrite existing rows.

## 7. Ports and containers (parallel agents)
- The user's container `hisaab-app-1` on port **8000** is off limits: never stop, restart, rebuild or modify it.
- Each agent uses its own image tag, container name and host port: platform `8101`, ledger `8102`, evidence `8103`, identity `8104`, casework `8105`, voice agent `8106` (container `hisaab-<you>-app`, `docker run -d --name hisaab-<you>-app -p 810x:8000 ...`). Postgres test ports: `5543x` (use a Docker network instead where possible). Foundation used 8111 and 55432.
- Commit only on your own branch/worktree. Do not push. Never commit `.env` or secrets (there is no Sarvam key in the repo; tests run without one).
