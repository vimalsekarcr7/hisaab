# Hisaab on a phone: PWA, Android APK, offline sync, Postgres

## 1. Android APK (Capacitor)

`mobile/` is a Capacitor 9 Android project. The app is a thin native shell: its WebView opens the
live site (`server.url` in `mobile/capacitor.config.json`, currently
`https://hisaab-indol-six.vercel.app`), so the APK always runs the latest deployed version and
never needs rebuilding for a UI change. If the server cannot be reached, the bundled
`mobile/www/offline.html` ("No internet, please connect", Hindi/English/Bengali/Tamil) is shown.

### Build

Needs Node 24+, a JDK 17+ (Android Studio's bundled JBR works) and the Android SDK
(platform 37 + build-tools; Android Studio installs these).

```
scripts/build-apk.sh          # -> dist/Hisaab-debug.apk (about 4.5 MB)
```

The script finds `JAVA_HOME` (Android Studio JBR) and `ANDROID_HOME` (`~/Library/Android/sdk`)
itself; override them in the environment if yours differ. It runs `npm install`, `npx cap sync
android` and `./gradlew assembleDebug`. `dist/`, `mobile/node_modules` and Gradle output are
git-ignored. It is a debug build signed with the default debug keystore; that is fine for
sideloading. Do not commit keystores.

To point the app at another server (for example a laptop on the same Wi-Fi), edit
`server.url` in `mobile/capacitor.config.json` and rebuild. A plain `http://` URL also needs
`"cleartext": true`.

### Install on a phone

1. Copy `dist/Hisaab-debug.apk` to the phone (WhatsApp, Drive, USB, or `adb install -r dist/Hisaab-debug.apk`).
2. Open the file. Android asks to allow "Install unknown apps" for the app you opened it from
   (Settings > Apps > Special access > Install unknown apps). Allow it once, go back, tap Install.
3. Open Hisaab. On first launch it asks for microphone and camera; choose "While using the app".

### Microphone, camera, location

- Manifest permissions: `INTERNET`, `ACCESS_NETWORK_STATE`, `RECORD_AUDIO`, `MODIFY_AUDIO_SETTINGS`,
  `CAMERA`, `ACCESS_FINE_LOCATION`, `ACCESS_COARSE_LOCATION` (camera/mic/GPS are `required=false`).
- `MainActivity` asks for `RECORD_AUDIO` and `CAMERA` once at first launch.
- `getUserMedia` inside the WebView: Capacitor's `BridgeWebChromeClient.onPermissionRequest` maps the
  web `AUDIO_CAPTURE` / `VIDEO_CAPTURE` request to the Android runtime permissions and grants the
  WebView request only if the user allowed them. No extra code is needed; verified on an Android 16
  emulator (the hold-to-speak mic shows the recording overlay and Android shows the mic-in-use dot).
- `<input type="file" capture>` (camera photos): `onShowFileChooser` launches the camera intent
  (FileProvider is declared in the manifest) and falls back to the file picker.
- Geolocation: Capacitor handles the WebView geolocation prompt.
- Back button: goes back in WebView history (the web app pushes each screen on the history
  stack, see `features/offline.js`), then closes the app.
- Icon and splash: terracotta (#C2410C) with the white rupee mark; adaptive icon in
  `res/drawable-v24/ic_launcher_foreground.xml`, splash bitmaps in `res/drawable*/splash.png`.

## 2. Installable web app (PWA)

- `frontend/manifest.webmanifest` (name Hisaab, standalone, theme #C2410C, background #FEF3C7,
  icons 192/512 plus a maskable 512 in `frontend/icons/`), linked from `index.html`, plus an
  `apple-touch-icon`.
- `frontend/sw.js` is served at `/sw.js` (no-cache, `Service-Worker-Allowed: /`) and the manifest at
  `/manifest.webmanifest` by `backend/app/routes/platform.py` (`root_router`).
- Service worker: app shell (HTML/JS/CSS/icons) is precached and served network-first with the
  cache as fallback, so a new deploy appears on the next load but the app still opens with no
  network. Fonts are cache-first. `GET /api/*` is network-first and the last good answer is served
  offline (not `/api/health`, identity, casework or platform). Bump `VERSION` in `sw.js` to drop all caches.
- Install: More tab > "Install Hisaab". Where the browser fires `beforeinstallprompt` (Chrome on
  Android/desktop) it shows an Install button; otherwise it shows the steps (Chrome menu >
  Install app; Safari Share > Add to Home Screen). Inside the APK it says it is already installed.
- The PWA needs HTTPS (or localhost), which Vercel provides.

## 3. Offline entries and sync

Recording and extraction need the server (speech-to-text), but saving does not.

1. `app.api.saveEntry` is wrapped by `features/offline.js`. Every entry gets a `client_id`
   (`crypto.randomUUID()`), also for online saves.
2. If the save fails with a network error (or the phone reports offline), the entry is stored in
   IndexedDB (`hisaab-offline` / `queue`), the app says and speaks "Saved on this phone. It will sync
   when you are online." in the worker's language, and Home shows "N waiting to sync" with a
   "Sync now" button.
3. Sync runs on the browser `online` event, on app boot, when the app comes back to the foreground, every
   60 s while something is pending, and from the button. The queue is sent oldest first and stops at
   the first network failure.
4. The server (`before_entry_save` hook in `platform.py`, column `entries.client_id`, unique index,
   migration `060_platform.sql`) rejects a repeated `client_id` with HTTP 409
   `{"error":"duplicate","entry_id":N}`. The client treats 409 as "already synced", so a retry after
   a timeout never double-books a day. `client_id` is not part of the hash chain.
5. While offline the mic is blocked with a message; the demo samples and a "Write by hand" button open
   the normal edit form (without extraction) so an entry can still be queued.

## 4. Postgres (production on Vercel + Neon)

`backend/app/db.py` uses Postgres when `DATABASE_URL` is a `postgres://` or `postgresql://` URL
(Neon URLs with `?sslmode=require` are passed to libpq as given). It connects with
`prepare_threshold=None`, so it also works through Neon's pgbouncer pooler. Without
`DATABASE_URL` it uses SQLite (`DATABASE_PATH`). `GET /api/platform/info` returns
`{"db": "postgres"|"sqlite", "version", "build"}` (no secrets): check it after a deploy to see which
database is live.

Local check against Postgres:

```
docker network create hisaab-pg-x && docker run -d --name hisaab-pg-x --network hisaab-pg-x -e POSTGRES_PASSWORD=pg postgres:16-alpine
docker run --rm --network hisaab-pg-x -e SARVAM_API_KEY= -e TEST_DATABASE_URL=postgresql://postgres:pg@hisaab-pg-x:5432/postgres \
  hisaab-test sh -c "cd /app/backend && python -m pytest -q"
```
