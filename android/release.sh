#!/usr/bin/env bash
# Signed release APK of the Outis Android app, built locally.
#
#   android/release.sh [--bump patch|minor|major | --version X.Y.Z | --same]
#
# First run: creates the release key (~/.config/outis/android/outis-release.jks) with random
# passwords stored next to it in release.conf (both chmod 600). Later runs reuse them.
# BACK UP THAT FOLDER: an update must be signed with the same key or Android won't install it
# over the old app.
#
# Each run bumps outisVersionCode (Android only installs an update with a higher code) and the
# version name (default: patch bump; --same keeps the name), builds with build.sh release,
# verifies the signature and prints the APK path: android/dist/outis-<version>-release.apk.
# The bump is left in gradle/libs.versions.toml: commit it with your next batch.
#
# Env: OUTIS_ANDROID_KEY_DIR overrides the key folder.
set -euo pipefail

ANDROID_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOML="$ANDROID_DIR/gradle/libs.versions.toml"
KEY_DIR="${OUTIS_ANDROID_KEY_DIR:-$HOME/.config/outis/android}"
KEYSTORE="$KEY_DIR/outis-release.jks"
CONF="$KEY_DIR/release.conf"
ALIAS="outis"

BUMP="patch"
VERSION=""
while (($#)); do
  case "$1" in
    --bump) BUMP="${2:?--bump needs patch|minor|major}"; shift 2 ;;
    --version) VERSION="${2:?--version needs X.Y.Z}"; shift 2 ;;
    --same) BUMP="none"; shift ;;
    -h|--help) sed -n '2,17p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "error: unknown option $1 (see --help)" >&2; exit 2 ;;
  esac
done

log() { printf '[release] %s\n' "$*"; }
die() { printf '[release] error: %s\n' "$*" >&2; exit 1; }

# ------------------------------------------------------------------ key ---
# keytool comes with the JDK; env.sh picks the same JDK as build.sh.
# shellcheck source=env.sh
source "$ANDROID_DIR/env.sh"
KEYTOOL="$JAVA_HOME/bin/keytool"
[[ -x "$KEYTOOL" ]] || KEYTOOL="$(command -v keytool || true)"
[[ -n "$KEYTOOL" ]] || die "keytool not found (it comes with the JDK)"

if [[ ! -f "$KEYSTORE" ]]; then
  [[ ! -f "$CONF" ]] || die "$CONF exists but $KEYSTORE is missing; restore the key from your backup"
  log "no release key yet: creating $KEYSTORE"
  mkdir -p "$KEY_DIR"
  chmod 700 "$KEY_DIR"
  pass="$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)"
  ( umask 077
    printf "# Outis Android release key (created %s). Back up this folder with the .jks.\n" "$(date -I)" > "$CONF"
    printf "OUTIS_ANDROID_KEYSTORE=%q\nOUTIS_ANDROID_KEY_ALIAS=%q\nOUTIS_ANDROID_KEYSTORE_PASSWORD=%q\nOUTIS_ANDROID_KEY_PASSWORD=%q\n" \
      "$KEYSTORE" "$ALIAS" "$pass" "$pass" >> "$CONF" )
  "$KEYTOOL" -genkeypair -keystore "$KEYSTORE" -storetype PKCS12 -alias "$ALIAS" \
    -keyalg RSA -keysize 4096 -validity 10000 \
    -storepass "$pass" -keypass "$pass" -dname "CN=Outis, O=Outis" >/dev/null 2>&1 \
    || { rm -f "$CONF" "$KEYSTORE"; die "keytool could not create the key"; }
  chmod 600 "$KEYSTORE" "$CONF"
  log "created. BACK UP $KEY_DIR (key + release.conf): updates need this exact key."
fi
[[ -f "$CONF" ]] || die "$KEYSTORE exists but $CONF is missing; recreate it with OUTIS_ANDROID_KEYSTORE, OUTIS_ANDROID_KEY_ALIAS, OUTIS_ANDROID_KEYSTORE_PASSWORD and OUTIS_ANDROID_KEY_PASSWORD"
# shellcheck disable=SC1090
source "$CONF"
export OUTIS_ANDROID_KEYSTORE OUTIS_ANDROID_KEY_ALIAS OUTIS_ANDROID_KEYSTORE_PASSWORD OUTIS_ANDROID_KEY_PASSWORD

# -------------------------------------------------------------- version ---
cur_name="$(sed -n 's/^outisVersionName = "\(.*\)"/\1/p' "$TOML")"
cur_code="$(sed -n 's/^outisVersionCode = "\(.*\)"/\1/p' "$TOML")"
[[ "$cur_name" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$cur_code" =~ ^[0-9]+$ ]] || die "can't read the version from $TOML"
if [[ -z "$VERSION" ]]; then
  IFS=. read -r ma mi pa <<<"$cur_name"
  case "$BUMP" in
    patch) pa=$((pa + 1)) ;;
    minor) mi=$((mi + 1)); pa=0 ;;
    major) ma=$((ma + 1)); mi=0; pa=0 ;;
    none) ;;
    *) die "--bump must be patch, minor or major" ;;
  esac
  VERSION="$ma.$mi.$pa"
fi
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version must be X.Y.Z, got $VERSION"
CODE=$((cur_code + 1))
log "version $cur_name ($cur_code) -> $VERSION ($CODE)"

backup="$(mktemp)"
cp "$TOML" "$backup"
restore() { cp "$backup" "$TOML"; log "build failed: version left at $cur_name ($cur_code)"; }
trap restore ERR
sed -i "s/^outisVersionName = \".*\"/outisVersionName = \"$VERSION\"/; s/^outisVersionCode = \".*\"/outisVersionCode = \"$CODE\"/" "$TOML"

# ---------------------------------------------------------------- build ---
"$ANDROID_DIR/build.sh" release
trap - ERR
APK="$ANDROID_DIR/dist/outis-$VERSION-release.apk"
[[ -f "$APK" ]] || die "expected $APK after the build"

apksigner="$(ls -d "${ANDROID_HOME:-$HOME/Android/Sdk}"/build-tools/*/apksigner 2>/dev/null | sort -V | tail -n1 || true)"
if [[ -n "$apksigner" ]]; then
  "$apksigner" verify --print-certs "$APK" | grep -m1 'SHA-256' || die "apksigner could not verify $APK"
else
  log "apksigner not found; skipping the signature check"
fi
(cd "$ANDROID_DIR/dist" && sha256sum "$(basename "$APK")" > "$(basename "$APK").sha256")
log "built $APK ($(du -h "$APK" | cut -f1))"
log "install: adb install -r $APK   (or copy it to the phone and open it)"
log "commit the version bump in gradle/libs.versions.toml ($VERSION / $CODE)"
