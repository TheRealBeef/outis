#!/usr/bin/env bash
# Build the Outis Android app.
#
#   ./build.sh            debug APK  -> dist/outis-<versionName>-debug.apk
#   ./build.sh release    signed release APK (needs the OUTIS_ANDROID_* env vars below)
#   ./build.sh test       JVM unit tests (testDebugUnitTest)
#   ./build.sh gradle ... any gradle task, with the same environment
#
# Release signing env vars:
#   OUTIS_ANDROID_KEYSTORE           path to the .jks keystore
#   OUTIS_ANDROID_KEYSTORE_PASSWORD  keystore password
#   OUTIS_ANDROID_KEY_ALIAS          key alias inside the keystore
#   OUTIS_ANDROID_KEY_PASSWORD       key password
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"

# JDK, SDK, Gradle home, proxy and temp dir: shared with e2e/run.sh.
# shellcheck source=env.sh
source "$HERE/env.sh"

version_name() {
  sed -n 's/^outisVersionName *= *"\(.*\)"/\1/p' gradle/libs.versions.toml
}

copy_apk() {
  local variant="$1" src
  src="$(ls -1 app/build/outputs/apk/"$variant"/*.apk 2>/dev/null | head -1)"
  if [[ -z "$src" ]]; then
    echo "error: no APK found under app/build/outputs/apk/$variant" >&2
    exit 1
  fi
  mkdir -p dist
  local dest="dist/outis-$(version_name)-$variant.apk"
  cp "$src" "$dest"
  echo "APK: $HERE/$dest ($(du -h "$dest" | cut -f1))"
}

mode="${1:-debug}"
case "$mode" in
  debug)
    ensure_debug_keystore
    gradle assembleDebug
    copy_apk debug
    ;;
  release)
    missing=()
    for v in OUTIS_ANDROID_KEYSTORE OUTIS_ANDROID_KEYSTORE_PASSWORD OUTIS_ANDROID_KEY_ALIAS OUTIS_ANDROID_KEY_PASSWORD; do
      [[ -n "${!v:-}" ]] || missing+=("$v")
    done
    if (( ${#missing[@]} )); then
      echo "error: release signing needs these env vars: ${missing[*]}" >&2
      echo "       create a keystore with:" >&2
      echo "       keytool -genkeypair -v -keystore outis-release.jks -keyalg RSA -keysize 4096 -validity 10000 -alias outis" >&2
      exit 1
    fi
    if [[ ! -f "$OUTIS_ANDROID_KEYSTORE" ]]; then
      echo "error: OUTIS_ANDROID_KEYSTORE=$OUTIS_ANDROID_KEYSTORE does not exist" >&2
      exit 1
    fi
    gradle assembleRelease
    copy_apk release
    ;;
  test)
    shift || true
    ensure_debug_keystore
    gradle testDebugUnitTest "$@"
    ;;
  gradle)
    shift
    ensure_debug_keystore
    gradle "$@"
    ;;
  *)
    echo "usage: $0 [debug|release|test|gradle <args>]" >&2
    exit 2
    ;;
esac
