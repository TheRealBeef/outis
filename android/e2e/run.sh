#!/usr/bin/env bash
# End-to-end UI tests of the Outis Android app against a throwaway local server.
#
#   android/e2e/run.sh [options]        (from anywhere; non-interactive, no TTY needed)
#
# Options:
#   --only <Class>[,<Class>...]  run only these test classes (short names, e.g. ChatTest); TourTest
#                                (the screenshot tour, tour__*.png) runs only when named here
#   --keep-server                leave the test server, fake model and control server running at the end
#   --no-build                   install the APKs already built (skip Gradle)
#   --port <n>                   test server port (default 7077; the next free one is used)
#   --server-only                start + seed the server only (no adb, no build); stays up until Ctrl-C
#                                unless --no-wait is given too
#   --no-wait                    with --server-only: seed, print, stop
#   --avd <name>                 emulator to boot when no device is attached (default: first AVD)
#   --keep-emulator              leave an emulator this script booted running at the end
#
# With no device attached, the script boots an AVD headless, runs the suite and shuts the
# emulator down again (an emulator or phone that was already attached is left alone).
#
# Env: ANDROID_SERIAL picks a device when several are attached; OUTIS_E2E_PYTHON the Python
# for the server (default: the main checkout's venv); OUTIS_E2E_AVD the AVD;
# OUTIS_E2E_EMU_GPU the emulator -gpu mode (default swiftshader_indirect).
#
# Output: android/e2e/out/<timestamp>/ (and the symlink out/latest), see e2e/README.md.
set -uo pipefail

E2E_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ANDROID_DIR="$(cd "$E2E_DIR/.." && pwd)"
REPO_ROOT="$(cd "$ANDROID_DIR/.." && pwd)"

APP_PKG="dev.outis.app.debug"
TEST_PKG="dev.outis.app.debug.test"
RUNNER="$TEST_PKG/androidx.test.runner.AndroidJUnitRunner"
TEST_JAVA_PKG="dev.outis.app.e2e"
ONBOARDING_CLASS="OnboardingTest"
# Opt-in classes: left out of a full run, picked with --only (the screenshot tour only captures).
OPT_IN_CLASSES=("TourTest")
DEVICE_SHOTS="/sdcard/Android/data/$APP_PKG/files/e2e-shots"

ONLY=""
KEEP_SERVER=0
NO_BUILD=0
SERVER_ONLY=0
NO_WAIT=0
PORT=7077
AVD="${OUTIS_E2E_AVD:-}"
KEEP_EMULATOR=0
STARTED_EMU=""
while (($#)); do
  case "$1" in
    --only) ONLY="${2:?--only needs a class name}"; shift 2 ;;
    --only=*) ONLY="${1#*=}"; shift ;;
    --keep-server) KEEP_SERVER=1; shift ;;
    --no-build) NO_BUILD=1; shift ;;
    --port) PORT="${2:?--port needs a number}"; shift 2 ;;
    --server-only) SERVER_ONLY=1; shift ;;
    --no-wait) NO_WAIT=1; shift ;;
    --avd) AVD="${2:?--avd needs a name}"; shift 2 ;;
    --keep-emulator) KEEP_EMULATOR=1; shift ;;
    -h|--help) sed -n '2,21p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "error: unknown option $1 (see --help)" >&2; exit 2 ;;
  esac
done

log() { printf '[e2e %s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die() { printf '[e2e] error: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- python ---
PY="${OUTIS_E2E_PYTHON:-}"
if [[ -z "$PY" ]]; then
  for cand in "$REPO_ROOT/.venv/bin/python" "$REPO_ROOT/venv/bin/python"; do
    if [[ -x "$cand" ]]; then PY="$cand"; break; fi
  done
fi
[[ -n "$PY" && -x "$PY" ]] || die "no Python venv with the server deps found; set OUTIS_E2E_PYTHON"

free_port() {  # first free TCP port on 127.0.0.1 at or after $1
  "$PY" - "$1" <<'EOF'
import socket, sys
p = int(sys.argv[1])
while True:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", p)); print(p); break
        except OSError:
            p += 1
EOF
}

# --------------------------------------------------------------- out dir ---
STAMP="$(date +%Y%m%d-%H%M%S)"
OUT="$E2E_DIR/out/$STAMP"
mkdir -p "$OUT/screenshots"
ln -sfn "$STAMP" "$E2E_DIR/out/latest"
log "output: $OUT"

# --------------------------------------------------------------- emulator ---
# Boots an AVD headless when nothing is attached; emu_teardown shuts down only an emulator
# this script started (cleanup() calls it; the early trap covers a failure before that).
emu_teardown() {
  [[ -n "$STARTED_EMU" ]] || return 0
  if (( KEEP_EMULATOR )); then
    log "--keep-emulator: $STARTED_EMU left running"
    return 0
  fi
  log "shutting down emulator $STARTED_EMU"
  "$ADB" -s "$STARTED_EMU" emu kill >/dev/null 2>&1 || true
  for _ in $(seq 1 30); do
    "$ADB" devices | grep -q "^$STARTED_EMU" || break
    sleep 1
  done
  [[ -n "${EMU_PID:-}" ]] && kill "$EMU_PID" 2>/dev/null
  STARTED_EMU=""
}

boot_emulator() {
  local sdk="${ANDROID_HOME:-$HOME/Android/Sdk}" emu
  emu="$sdk/emulator/emulator"
  [[ -x "$emu" ]] || die "no device attached and no emulator at $emu"
  [[ -n "$AVD" ]] || AVD="$("$emu" -list-avds 2>/dev/null | head -n1)"
  [[ -n "$AVD" ]] || die "no device attached and no AVD found (create one in Android Studio)"
  [[ -r /dev/kvm && -w /dev/kvm ]] || die "no device attached and /dev/kvm is not usable, so the emulator can't boot"
  local port=5554
  while "$ADB" devices | grep -q "^emulator-$port"; do port=$((port + 2)); done
  log "no device attached: booting AVD $AVD headless (emulator-$port, log $OUT/emulator.log)"
  "$emu" -avd "$AVD" -port "$port" -no-window -no-audio -no-boot-anim -no-snapshot-save \
    -gpu "${OUTIS_E2E_EMU_GPU:-swiftshader_indirect}" >"$OUT/emulator.log" 2>&1 &
  EMU_PID=$!
  STARTED_EMU="emulator-$port"
  trap emu_teardown EXIT
  local t=0 booted=""
  while (( t < 300 )); do
    kill -0 "$EMU_PID" 2>/dev/null || die "emulator exited during boot (see $OUT/emulator.log)"
    booted="$("$ADB" -s "$STARTED_EMU" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')"
    [[ "$booted" == "1" ]] && break
    sleep 3; t=$((t + 3))
  done
  [[ "$booted" == "1" ]] || die "emulator did not finish booting in 300 s (see $OUT/emulator.log)"
  # Animations off: steadier UI tests.
  for k in window_animation_scale transition_animation_scale animator_duration_scale; do
    "$ADB" -s "$STARTED_EMU" shell settings put global "$k" 0 >/dev/null 2>&1
  done
  log "emulator $STARTED_EMU booted in ${t}s"
}

# -------------------------------------------------------------- preflight ---
ADB=""
SERIAL_ARGS=()
if (( ! SERVER_ONLY )); then
  for cand in "${ANDROID_HOME:-}/platform-tools/adb" "$HOME/Android/Sdk/platform-tools/adb" "$(command -v adb 2>/dev/null)"; do
    if [[ -n "$cand" && -x "$cand" ]]; then ADB="$cand"; break; fi
  done
  [[ -n "$ADB" ]] || die "adb not found (set ANDROID_HOME or install platform-tools in ~/Android/Sdk)"
  "$ADB" start-server >/dev/null 2>&1 || true
  mapfile -t DEVICES < <("$ADB" devices | awk 'NR>1 && $2=="device" {print $1}')
  if (( ${#DEVICES[@]} == 0 )) && [[ -z "${ANDROID_SERIAL:-}" ]]; then
    boot_emulator
    mapfile -t DEVICES < <("$ADB" devices | awk 'NR>1 && $2=="device" {print $1}')
  fi
  if [[ -n "${ANDROID_SERIAL:-}" ]]; then
    printf '%s\n' "${DEVICES[@]}" | grep -qx "$ANDROID_SERIAL" || die "ANDROID_SERIAL=$ANDROID_SERIAL is not attached (have: ${DEVICES[*]:-none})"
    SERIAL="$ANDROID_SERIAL"
  else
    (( ${#DEVICES[@]} == 1 )) || die "need exactly one device or emulator, found ${#DEVICES[@]}: ${DEVICES[*]:-none} (set ANDROID_SERIAL)"
    SERIAL="${DEVICES[0]}"
  fi
  SERIAL_ARGS=(-s "$SERIAL")
  booted="$("$ADB" "${SERIAL_ARGS[@]}" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')"
  [[ "$booted" == "1" ]] || die "device $SERIAL is not booted yet (sys.boot_completed='$booted')"
  log "device: $SERIAL ($("$ADB" "${SERIAL_ARGS[@]}" shell getprop ro.product.model | tr -d '\r'), API $("$ADB" "${SERIAL_ARGS[@]}" shell getprop ro.build.version.sdk | tr -d '\r'))"
  # Java / Gradle / SDK: the same environment as build.sh. env.sh exits on a missing JDK.
  # shellcheck source=../env.sh
  source "$ANDROID_DIR/env.sh"
  log "java: $JAVA_HOME, gradle home: $GRADLE_USER_HOME"
fi
adbd() { "$ADB" "${SERIAL_ARGS[@]}" "$@"; }

# ----------------------------------------------------------- test server ---
PORT="$(free_port "$PORT")"
LLM_PORT="$(free_port $((PORT + 1)))"
CONTROL_PORT="$(free_port $((LLM_PORT + 1)))"
DATA_DIR="$(mktemp -d "${TMPDIR:-/tmp}/outis-e2e-data.XXXXXX")"
SERVER_URL="http://127.0.0.1:$PORT"
PIDS=()

cleanup() {
  local rc=$?
  if (( KEEP_SERVER )); then
    log "--keep-server: server $SERVER_URL (data $DATA_DIR), fake model :$LLM_PORT, control :$CONTROL_PORT still running (pids ${PIDS[*]:-})"
  else
    # The control server may have frozen the test server (SIGSTOP): resume it so it can exit.
    for p in "${PIDS[@]:-}"; do [[ -n "$p" ]] && kill -CONT "$p" 2>/dev/null; done
    for p in "${PIDS[@]:-}"; do [[ -n "$p" ]] && kill "$p" 2>/dev/null; done
    for p in "${PIDS[@]:-}"; do [[ -n "$p" ]] && wait "$p" 2>/dev/null; done
    if [[ -n "$ADB" ]]; then
      adbd reverse --remove "tcp:$PORT" >/dev/null 2>&1
      adbd reverse --remove "tcp:$CONTROL_PORT" >/dev/null 2>&1
    fi
    rm -rf "$DATA_DIR"
  fi
  emu_teardown
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Settings a fresh test server needs: no web search, no wiki embeddings (as tests/helpers/app_server_pool.py).
cat > "$DATA_DIR/settings.json" <<'EOF'
{"search_url": "http://127.0.0.1:1", "search_fallback_chain": ["disabled"], "wiki_vectors": false}
EOF

log "fake model on :$LLM_PORT"
"$PY" "$E2E_DIR/fake_llm.py" --port "$LLM_PORT" > "$OUT/fake-llm.log" 2>&1 &
PIDS+=($!)

log "test server on $SERVER_URL (data $DATA_DIR)"
(
  cd "$REPO_ROOT" || exit 1
  unset APP_PORT DATABASE_URL
  exec env OUTIS_DATA_DIR="$DATA_DIR" CHROMADB_PORT=1 AUTH_ENABLED=true LOCALHOST_BYPASS=false \
    APP_PORT="$PORT" OUTIS_DISABLE_MCP=1 OUTIS_VECTOR_WARMUP=0 OUTIS_TOOL_INDEX_PREWARM=0 \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    NO_PROXY="127.0.0.1,localhost" no_proxy="127.0.0.1,localhost" \
    "$PY" -m uvicorn app:app --host 127.0.0.1 --port "$PORT"
) > "$OUT/server.log" 2>&1 &
PIDS+=($!)

for _ in $(seq 180); do
  if curl -sf --noproxy '*' "$SERVER_URL/api/health" >/dev/null 2>&1; then break; fi
  kill -0 "${PIDS[1]}" 2>/dev/null || { tail -40 "$OUT/server.log" >&2; die "test server exited during start-up (log: $OUT/server.log)"; }
  sleep 0.5
done
curl -sf --noproxy '*' "$SERVER_URL/api/health" >/dev/null || die "test server did not answer /api/health in 90 s (log: $OUT/server.log)"
log "server healthy: $(curl -s --noproxy '*' "$SERVER_URL/api/version" | head -c 120)"

log "seeding"
PYTHONPATH="$E2E_DIR" "$PY" "$E2E_DIR/seed.py" --server "$SERVER_URL" --llm "http://127.0.0.1:$LLM_PORT/v1" \
  --out "$OUT/seed.json" 2>&1 | tee "$OUT/seed.log"
(( ${PIPESTATUS[0]} == 0 )) || die "seeding failed (log: $OUT/seed.log)"
USERNAME="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["username"])' "$OUT/seed.json")"
PASSWORD="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1]))["password"])' "$OUT/seed.json")"
log "credentials: $USERNAME / $PASSWORD  server: $SERVER_URL"

if (( SERVER_ONLY )); then
  if (( NO_WAIT )); then log "--server-only --no-wait: done"; exit 0; fi
  log "--server-only: running until Ctrl-C"
  wait
  exit 0
fi

"$PY" "$E2E_DIR/control.py" --port "$CONTROL_PORT" --server-port "$PORT" --adb "$ADB" --serial "$SERIAL" \
  --server-pid "${PIDS[1]}" \
  > "$OUT/control.log" 2>&1 &
PIDS+=($!)

adbd reverse "tcp:$PORT" "tcp:$PORT" >/dev/null || die "adb reverse tcp:$PORT failed"
adbd reverse "tcp:$CONTROL_PORT" "tcp:$CONTROL_PORT" >/dev/null || die "adb reverse tcp:$CONTROL_PORT failed"
log "adb reverse: device 127.0.0.1:$PORT -> server, :$CONTROL_PORT -> control"

# ------------------------------------------------------ build and install ---
APP_APK="$ANDROID_DIR/app/build/outputs/apk/debug/app-debug.apk"
TEST_APK="$ANDROID_DIR/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk"
if (( ! NO_BUILD )); then
  log "building (gradle :app:assembleDebug :app:assembleDebugAndroidTest)"
  ensure_debug_keystore
  gradle :app:assembleDebug :app:assembleDebugAndroidTest > "$OUT/gradle.log" 2>&1 \
    || { tail -40 "$OUT/gradle.log" >&2; die "build failed (log: $OUT/gradle.log)"; }
fi
[[ -f "$APP_APK" && -f "$TEST_APK" ]] || die "APKs missing ($APP_APK, $TEST_APK); run without --no-build"
log "installing"
adbd install -r -t "$APP_APK" > "$OUT/install.log" 2>&1 || { cat "$OUT/install.log" >&2; die "app install failed"; }
adbd install -r -t "$TEST_APK" >> "$OUT/install.log" 2>&1 || { cat "$OUT/install.log" >&2; die "test APK install failed"; }

# ------------------------------------------------------------------- run ---
grant() {
  adbd shell pm grant "$APP_PKG" android.permission.POST_NOTIFICATIONS >/dev/null 2>&1 || true
}
pull_shots() {
  # The app's external files dir; adb (shell user) can read it on emulators and debug builds.
  adbd pull "$DEVICE_SHOTS/." "$OUT/screenshots/" >/dev/null 2>&1 \
    || adbd exec-out run-as "$APP_PKG" sh -c "cd files/e2e-shots 2>/dev/null && tar cf - ." 2>/dev/null \
       | tar xf - -C "$OUT/screenshots" 2>/dev/null || true
  adbd shell rm -rf "$DEVICE_SHOTS" >/dev/null 2>&1 || true
}
instrument() {  # instrument <label> <extra am args...>
  local label="$1"; shift
  log "instrument: $label"
  "$PY" "$E2E_DIR/report.py" capture "$OUT/instrument-$label.raw" -- \
    "$ADB" "${SERIAL_ARGS[@]}" shell am instrument -w -r \
      -e serverUrl "$SERVER_URL" -e username "$USERNAME" -e password "$PASSWORD" \
      -e controlUrl "http://127.0.0.1:$CONTROL_PORT" -e serverPort "$PORT" \
      "$@" "$RUNNER"
  pull_shots
}

adbd logcat -c >/dev/null 2>&1 || true
adbd shell rm -rf "$DEVICE_SHOTS" >/dev/null 2>&1 || true
adbd shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
adbd shell wm dismiss-keyguard >/dev/null 2>&1 || true

classes_arg() {  # comma list of short names -> fully qualified
  local out="" c
  IFS=',' read -ra parts <<< "$1"
  for c in "${parts[@]}"; do
    c="${c// /}"; [[ -z "$c" ]] && continue
    [[ "$c" == *.* ]] || c="$TEST_JAVA_PKG.$c"
    out+="${out:+,}$c"
  done
  printf '%s' "$out"
}

RUN_ONBOARDING=1
NOT_CLASSES="$TEST_JAVA_PKG.$ONBOARDING_CLASS"
for c in "${OPT_IN_CLASSES[@]}"; do NOT_CLASSES+=",$TEST_JAVA_PKG.$c"; done
REST_ARGS=(-e package "$TEST_JAVA_PKG" -e notClass "$NOT_CLASSES")
if [[ -n "$ONLY" ]]; then
  if [[ ",$ONLY," == *",$ONBOARDING_CLASS,"* || ",$ONLY," == *",$TEST_JAVA_PKG.$ONBOARDING_CLASS,"* ]]; then
    RUN_ONBOARDING=1
  else
    RUN_ONBOARDING=0
  fi
  rest="$(classes_arg "$(printf '%s' "$ONLY" | tr ',' '\n' | grep -v -x -e "$ONBOARDING_CLASS" -e "$TEST_JAVA_PKG.$ONBOARDING_CLASS" | paste -sd, -)")"
  if [[ -n "$rest" ]]; then REST_ARGS=(-e class "$rest"); else REST_ARGS=(); fi
fi

if (( RUN_ONBOARDING )); then
  # The onboarding test starts from a clean app; later classes keep its sign-in.
  adbd shell pm clear "$APP_PKG" >/dev/null 2>&1 || true
  grant
  instrument onboarding -e class "$TEST_JAVA_PKG.$ONBOARDING_CLASS"
fi
if (( ${#REST_ARGS[@]} )); then
  grant
  instrument main "${REST_ARGS[@]}"
fi

# --------------------------------------------------------------- collect ---
log "collecting logs"
adbd logcat -d -v threadtime > "$OUT/logcat-all.txt" 2>/dev/null || true
APP_UID="$(adbd shell pm list packages -U "$APP_PKG" 2>/dev/null | tr -d '\r' | sed -n "s/^package:$APP_PKG uid:\([0-9]*\).*/\1/p" | head -1)"
if [[ -n "$APP_UID" ]] && adbd logcat -d -v threadtime --uid="$APP_UID" > "$OUT/logcat.txt" 2>/dev/null && [[ -s "$OUT/logcat.txt" ]]; then
  :
else
  # Older logcat without --uid: keep the lines of the app's pids seen in the full log.
  pids="$(grep -E "Start proc [0-9]+:$APP_PKG/" "$OUT/logcat-all.txt" | sed -E 's/.*Start proc ([0-9]+):.*/\1/' | sort -u | paste -sd'|' -)"
  if [[ -n "$pids" ]]; then
    awk -v re="^($pids)\$" '$3 ~ re' "$OUT/logcat-all.txt" > "$OUT/logcat.txt"
  else
    cp "$OUT/logcat-all.txt" "$OUT/logcat.txt"
  fi
fi
{
  awk '$5 == "E"' "$OUT/logcat.txt"
  grep -E "AndroidRuntime|FATAL EXCEPTION|ANR in $APP_PKG" "$OUT/logcat-all.txt" | grep -v -F -x -f <(awk '$5 == "E"' "$OUT/logcat.txt") 2>/dev/null
} > "$OUT/crashes.txt" 2>/dev/null || true

"$PY" "$E2E_DIR/report.py" summarize "$OUT"
rc=$?
log "results: $OUT/summary.md"
echo "$OUT"
exit "$rc"
