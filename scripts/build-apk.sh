#!/usr/bin/env bash
# Build the Hisaab Android debug APK (Capacitor shell around the live site) -> dist/Hisaab-debug.apk
# Needs: Node 24+, JDK 17+ (Android Studio's bundled JBR works), Android SDK (platform 37, build-tools).
# Usage: scripts/build-apk.sh        (override JAVA_HOME / ANDROID_HOME in the environment if needed)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/mobile"

if [ -z "${JAVA_HOME:-}" ]; then
  for c in "/Applications/Android Studio.app/Contents/jbr/Contents/Home" \
           "$HOME/Applications/Android Studio.app/Contents/jbr/Contents/Home" \
           "/opt/android-studio/jbr" "/usr/lib/jvm/default-java"; do
    [ -x "$c/bin/java" ] && JAVA_HOME="$c" && break
  done
fi
export JAVA_HOME
export ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
[ -x "${JAVA_HOME:-}/bin/java" ] || { echo "JAVA_HOME not set / no JDK found" >&2; exit 1; }
[ -d "$ANDROID_HOME" ] || { echo "Android SDK not found at $ANDROID_HOME (set ANDROID_HOME)" >&2; exit 1; }

# the Gradle project reads the SDK location from local.properties (git-ignored)
printf 'sdk.dir=%s\n' "$ANDROID_HOME" > android/local.properties

[ -d node_modules ] || npm install
npx cap sync android          # copies www/ + capacitor.config.json into the Android project

cd android
./gradlew assembleDebug --no-daemon

mkdir -p "$ROOT/dist"
cp app/build/outputs/apk/debug/app-debug.apk "$ROOT/dist/Hisaab-debug.apk"
ls -lh "$ROOT/dist/Hisaab-debug.apk"
echo "Install: adb install -r dist/Hisaab-debug.apk   (or send the file to a phone)"
