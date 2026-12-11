# Hisaab on WhatsApp (Meta WhatsApp Cloud API)

A worker sends voice notes, text, photos or a location to one WhatsApp number and talks to the same Hisaab
voice agent the app uses. Code: `backend/app/whatsapp.py` (logic), `whatsapp_text.py` (8-language texts),
`routes/whatsapp.py` (HTTP), `migrations/100_whatsapp.sql`, `frontend/js/features/whatsapp.js`
(More menu, "Link WhatsApp"), `backend/tests/test_whatsapp.py`.

When `WHATSAPP_TOKEN` is unset the feature is off: the webhook still answers the verification handshake,
`/api/health` and `/api/platform/info` show `"whatsapp": false`, nothing is processed, and the app's
no-key demo mode is unaffected.

## Environment variables (never commit values)

| Variable | Needed | Meaning |
|---|---|---|
| `WHATSAPP_TOKEN` | yes | Access token (permanent system-user token for production). Unset = feature off. |
| `WHATSAPP_PHONE_NUMBER_ID` | yes | Phone number ID from WhatsApp > API Setup (not the phone number itself). |
| `WHATSAPP_VERIFY_TOKEN` | yes | Any random string you choose; the same string goes into the webhook dashboard. |
| `WHATSAPP_APP_SECRET` | strongly | App secret (App settings > Basic). When set, every POST must carry a valid `X-Hub-Signature-256`, else 401. |
| `WHATSAPP_GRAPH_VERSION` | no | Default `v27.0` (version used in the current docs examples). |
| `WHATSAPP_BOT_NUMBER` | no | Digits of the business number (e.g. `15550783881`); the app uses it for the `wa.me` button. |
| `WHATSAPP_PUBLIC_BASE` | no | Public base URL for secure links; default `https://hisaab-indol-six.vercel.app`. |
| `WHATSAPP_LINK_SECRET` | no | HMAC key for secure links and link codes. Default: derived from `WHATSAPP_APP_SECRET`, else from `EVIDENCE_SIGNING_KEY`. Set one of the three in production (the built-in dev key is public). |
| `WHATSAPP_DEMO_LINK` | no | `true` (and `DEMO_SEED` on) lets a sender type `DEMO` to link to demo worker HS-1001. Stage only. |
| `WHATSAPP_REMINDER_TEMPLATE` | no | Approved template name for reminders outside the 24 h window. Optional `WHATSAPP_REMINDER_TEMPLATE_PARAMS=1` passes the amount as `{{1}}`. |
| `WHATSAPP_REMINDER_SECRET` | no | Lets a cron call `POST /api/whatsapp/reminders/run` with header `X-Reminder-Secret`. |
| `CRON_SECRET` | for the daily schedule | Vercel sends it as `Authorization: Bearer $CRON_SECRET` on the scheduled call (see Reminders schedule). Unset = the scheduled call is refused. |

## Meta setup, step by step

1. developers.facebook.com > My Apps > **Create App**; choose the use case "Connect with customers through
   WhatsApp" (Business type). Create or pick a Business portfolio.
2. In the app: **Add product > WhatsApp**. Open **WhatsApp > API Setup**. Meta provides a free **test
   number**; copy its **Phone number ID** (`WHATSAPP_PHONE_NUMBER_ID`) and note the number (`WHATSAPP_BOT_NUMBER`).
3. Under "To", **add recipient phone numbers** (up to 5 for the test number) and verify each with the code
   WhatsApp sends. Only these numbers can talk to a test number. Each recipient must message the bot first
   (opens the 24 h window); the bot's answers are free-form replies inside that window.
4. **App settings > Basic**: copy the **App secret** (`WHATSAPP_APP_SECRET`).
5. **WhatsApp > Configuration > Webhook > Edit**:
   - Callback URL: `https://hisaab-indol-six.vercel.app/api/whatsapp/webhook`
   - Verify token: the value of `WHATSAPP_VERIFY_TOKEN`
   - Set the env vars on Vercel and redeploy BEFORE clicking **Verify and save** (Meta calls the URL with
     `hub.mode=subscribe&hub.verify_token=...&hub.challenge=...`; we echo the challenge on a match, 403 otherwise).
   - Then **subscribe to the `messages` field** (it carries incoming messages and delivery statuses).
6. **Permanent token** (the API Setup token lasts 24 h): Business Settings > Users > **System users** > Add (role
   Admin) > **Assign assets**: the app (full control) and the WhatsApp account > **Generate token** for that
   app with permissions `whatsapp_business_messaging` and `whatsapp_business_management`, expiry "Never".
   Put it in `WHATSAPP_TOKEN`.
7. Vercel: Project > Settings > Environment Variables, add the variables above (Production), redeploy. Check
   `GET /api/health` shows `"whatsapp": true`, then `GET /api/whatsapp/status` (caseworker login) shows
   `configured: true`, a recent `last_webhook_at` after the first message, and `last_error: null`.
8. From a recipient phone, send "Hi" to the test number: the language list appears.

A real (non-test) number needs Meta business verification and an approved display name; that is outside this repo.

## What the bot does

- **New number:** language list (8 languages) > privacy notice as text + voice note > [I agree]/[No] > 18+ buttons >
  name > city list. Nothing about the worker is stored before "I agree" (only the onboarding step in `wa_sessions`
  and message ids in `wa_messages`). The worker is created with `identity.create_worker`, a random PIN that is
  never shown, default consents recorded with method `whatsapp`. The bot says the Hisaab ID and that the record
  stays on the server even if the chat is deleted.
- **Existing app user:** More > "Link WhatsApp" shows `LINK 123456` (10 minutes, one use; only a hash is stored).
  The worker sends it to the bot. Wrong codes are rate limited (5 misses, 5 min lock).
- **Shared phone:** one number may link several workers; a "Who is speaking?" list appears at the start of a
  session (6 h) or on "who" / "kaun".
- **Turns:** every text / voice note runs through `routes.voice_agent._turn` (the function behind
  `/api/agent/turn`), so tools registered in `agent_tools` by any feature are available. Reply = voice note (Sarvam
  TTS WAV > ffmpeg > OGG/Opus mono, uploaded, sent as `audio` with `voice: true`) + text. `confirm` state adds
  reply buttons [Yes]/[No]/[Cancel] (ids `yn:yes|no|cancel` map to the agent intents), so only a tap or an
  explicit yes writes a money record, exactly once.
- **Evidence:** the downloaded voice note is stored via the same `after_transcribe` hook as `/api/transcribe` with
  `client_sha256` = SHA-256 of the downloaded bytes (so `hash_match` is true), and linked to the entry the worker
  confirms. Photos are stored with `evidence.store_evidence`, the worker picks the kind from a list, and the photo
  links to the latest entry if it is under 10 minutes old, else to the current engagement. Photos over 3 MB are
  shrunk with ffmpeg (no Pillow dependency). Voice/photo storage respects the worker's consents.
- **Location:** sets the current job's site pin only if the worker has `location` consent; otherwise the bot asks
  [Yes]/[No] and records consent only on yes.
- **Keypad hint:** if the agent's reply carries `ui.keypad` (or `ui.input` = keypad/number, `keypad` key or
  state), the bot asks the worker to type the number and passes the next numeric text unchanged. Absent: no effect.
- **ui.go hints:** `complaint` sends a signed claim link; `evidence_action=certificate` a certificate link;
  `injury` an injury-record link; `share_witness` the public witness link; `voice_help` example phrases.
- **Secure links:** `/api/whatsapp/view/{token}`: HMAC-signed, 24 h, read-only, no bearer header, `no-store`;
  every view is written to the audit log (`wa_view`). The injury feature can plug in with
  `whatsapp.view_renderers["injury"] = fn(conn, worker) -> html` (or expose `app.injury.record_html`).
- **STOP / "band karo":** unlinks the number, keeps the ledger, deletes the WhatsApp session, confirms.
- **Reminders:** `POST /api/whatsapp/reminders/run` (admin caseworker, or `X-Reminder-Secret`) for linked workers
  with overdue wages: free-form text only if the worker wrote in the last 24 h, else the template if configured,
  else skipped. One per worker per day, max 100 per run. Wording is neutral (no blame).
- **Reminders schedule:** `vercel.json` has `crons: [{"path": "/api/whatsapp/reminders/run", "schedule": "30 4 * * *"}]`,
  daily at 04:30 UTC = 10:00 IST. Vercel issues a `GET` with `Authorization: Bearer $CRON_SECRET`; set `CRON_SECRET` (any
  random string) in the Vercel project env, otherwise the call gets 401. `GET` and `POST` both accept `CRON_SECRET`,
  `X-Reminder-Secret` (= `WHATSAPP_REMINDER_SECRET`) or, for `POST` only, an admin caseworker session. When WhatsApp is not
  configured the run is a no-op (`{"disabled": true}`). `crons` is the legacy key; it still works. Not deployed by the repo
  tooling: it takes effect on the next production deploy. Check Vercel > Project > Settings > Cron Jobs afterwards.
- **Set your PIN (app login):** a worker who onboarded on WhatsApp gets a one-time link right after the welcome, and again
  whenever they send `PIN` (also पिন/পিন/ପିନ୍/பின்/పిన్/ಪಿನ್/പിൻ, `set pin`, `pin bhool gaya`). The link is
  `<WHATSAPP_PUBLIC_BASE>/setpin.html#t=<signed token>`: HMAC-signed, valid 10 minutes, single use (nonce hash in
  `wa_setpin_links`, migration `110_setpin.sql`; a newer link voids older ones). The token sits in the URL fragment so it is
  not sent to servers or in Referer headers. The page (`frontend/setpin.html`, `js/setpin.js`, 8 languages) asks for a 4-digit
  PIN twice and posts to `POST /api/whatsapp/setpin` (`/setpin/check` only validates). Setting it uses `identity.set_pin`
  (scrypt), clears the PIN lockout, ends old sessions and audit-logs `pin_link_sent` / `pin_set`. In the app, setup has
  "I set my PIN on WhatsApp": Hisaab ID, then the normal PIN pad and lockout.
- PINs are never requested, sent or accepted over WhatsApp.

## Cloud API facts used (checked against the docs, Dec 2026)

- Send / version: `POST https://graph.facebook.com/v27.0/<PHONE_NUMBER_ID>/messages`
  (developers.facebook.com/docs/whatsapp/cloud-api/guides/send-messages).
- Voice note: `type: audio`, `audio: {id, voice: true}`; OGG only with the OPUS codec, mono; max 16 MB; play icon
  only for files up to 512 KB
  (developers.facebook.com/documentation/business-messaging/whatsapp/messages/audio-messages).
- Reply buttons: max 3, title <= 20 chars, id <= 256, body <= 1024
  (.../messages/interactive-reply-buttons-messages). List: button text <= 20, rows <= 10, row title <= 24,
  description <= 72, body <= 4096 (.../messages/interactive-list-messages). The send helpers clip to these limits
  and a test checks every translated title.
- Media: upload `POST /<PHONE_NUMBER_ID>/media` (multipart `messaging_product=whatsapp`, `file`); download = `GET
  /<MEDIA_ID>` returns a URL that expires after 5 minutes, then GET that URL with the bearer token; images 5 MB,
  audio 16 MB (.../business-phone-numbers/media).
- Mark read + typing indicator: `{"messaging_product":"whatsapp","status":"read","message_id":...,
  "typing_indicator":{"type":"text"}}`, shown until we reply or 25 s (.../messages/mark-message-as-read,
  .../typing-indicators).
- Webhook verification: `hub.mode`, `hub.verify_token`, `hub.challenge`; answer 200 with the challenge
  (.../webhooks/create-webhook-endpoint). Failed deliveries are retried for up to 7 days, so duplicates are
  expected; batches of up to 1000 updates are possible; payload up to 3 MB (.../webhooks/overview).
- Payload shapes: envelope `entry[].changes[].value.{contacts,messages,statuses}`; message types `text`,
  `audio` (`id`, `mime_type`, `voice`), `image`, `location`, `interactive` (`button_reply` / `list_reply`);
  statuses `sent|delivered|read|failed` with `errors[]` (.../webhooks/reference/messages/*).
  Users who adopted a username may have no `from` number: the bot then addresses them by `from_user_id`
  (`recipient` instead of `to`).
- 24-hour customer service window: each inbound message restarts it; outside it only approved template messages
  can be sent (.../guides/send-messages).
- Signature: `X-Hub-Signature-256: sha256=<HMAC-SHA256(app secret, raw request body)>`. The fetched doc pages did not
  restate this, so it follows Meta's standard webhook signing; confirm with a real delivery after setup (a mismatch
  shows as 401s in the Vercel logs and `last_error` stays empty).

## Endpoints

| Method + path | Auth | Purpose |
|---|---|---|
| `GET /api/whatsapp/webhook` | public | verification handshake |
| `POST /api/whatsapp/webhook` | signature | inbound events; 200 immediately, work in BackgroundTasks |
| `GET /api/whatsapp/status` | caseworker | configured, graph version, linked numbers, last webhook, last error |
| `POST /api/whatsapp/workers/{id}/link-code` | worker (self) | one-time code |
| `GET /api/whatsapp/workers/{id}/links`, `POST .../unlink` | worker (self) | masked linked numbers, unlink all |
| `GET /api/whatsapp/view/{token}` | signed token | read-only claim / certificate / injury HTML |
| `POST` / `GET /api/whatsapp/reminders/run` | `CRON_SECRET` bearer, `X-Reminder-Secret`, or (POST) admin caseworker | overdue-wage reminders |
| `POST /api/whatsapp/setpin/check`, `POST /api/whatsapp/setpin` | signed one-time token in the body | validate / use the set-PIN link |

## Stage demo script (about 2 minutes)

Prep: env vars set, `WHATSAPP_DEMO_LINK=true`, your phone added as a recipient, Sarvam credits available.
1. Phone: send "Hi" to the bot. Pick Hindi, tap [I agree], 18+ yes, say your name, pick a city. Show the welcome
   message with the Hisaab ID. (For a fast path: send `DEMO` instead to land on Ramesh HS-1001 with a full diary.)
2. Send a voice note: "Aaj 8 ghante kaam kiya, 500 mile". The bot answers with a voice note and asks the contractor.
   Say "Suresh". The bot reads the entry back with [Yes]/[No]/[Cancel]. Tap [No] first: show nothing is saved. Repeat and
   tap [Yes]: one entry. Open the app (same worker): the entry is there with the preserved voice note and hash.
3. Send a photo of a pay slip: pick "Wage slip" from the list.
4. Ask "mera kitna baaki hai": spoken balance. Then "shikayat": the bot sends the claim link; open it on the phone.
5. Share the location: first time the bot asks permission (privacy point), then pins the site.
6. Type `STOP`: number unlinked, "your record is safe on the server".

## Known gaps

- Not exercised against Meta live (no credentials here): all Graph and Sarvam calls are mocked in tests. The
  OGG/Opus conversion and the full webhook > reply cycle were verified with a locally generated WAV and a fake Graph
  client. Sarvam credits were exhausted, so no live Sarvam call was made; a Sarvam error (for example 402) gives a
  short text reply and no voice note.
- A worker who onboards on WhatsApp starts with a random PIN nobody knows; they set their own with the one-time link
  (send `PIN`), or a caseworker can reset it (`/identity/workers/{id}/reset-pin`).
- Interactive replies and voice are single-turn per message; very long agent replies are cut at 4000 characters.
- The injury secure link works once the injury feature exposes `app.injury.record_html(conn, worker)` or registers
  in `whatsapp.view_renderers`.
- Reminders run from the Vercel cron above; `CRON_SECRET` must be set on Vercel for it to authenticate.
