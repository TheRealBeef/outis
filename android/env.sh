# Build environment for the Outis Android app (JDK, Android SDK, Gradle home, proxy, temp dir).
# Sourced by build.sh and e2e/run.sh; defines gradle() and ensure_debug_keystore().
#   source android/env.sh   (sets OUTIS_ANDROID_DIR to the android/ directory)
# shellcheck shell=bash

OUTIS_ANDROID_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# JDK 17 or 21: the Android plugin needs 17+, Gradle 8.13 is too old for 24.
# It must be a full JDK (javac), not only a JRE.
if [[ -z "${OUTIS_JAVA_HOME:-}" ]]; then
  for jdk in /usr/lib/jvm/java-21-openjdk-amd64 /usr/lib/jvm/java-17-openjdk-amd64 /usr/lib/jvm/bellsoft-java17-full-amd64; do
    if [[ -x "$jdk/bin/javac" ]]; then OUTIS_JAVA_HOME="$jdk"; break; fi
  done
fi
if [[ -z "${OUTIS_JAVA_HOME:-}" ]]; then
  echo "error: no JDK 21 or 17 with javac found; set OUTIS_JAVA_HOME" >&2
  exit 1
fi
export JAVA_HOME="$OUTIS_JAVA_HOME"
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
export ANDROID_SDK_ROOT="$ANDROID_HOME"

if [[ ! -f "$OUTIS_ANDROID_DIR/local.properties" ]]; then
  echo "sdk.dir=$ANDROID_HOME" > "$OUTIS_ANDROID_DIR/local.properties"
fi

# Use ~/.gradle when it is writable, otherwise a project-local Gradle home
# (sandboxes mount the home directory read-only).
if [[ -z "${GRADLE_USER_HOME:-}" ]]; then
  if [[ -d "$HOME/.gradle" && -w "$HOME/.gradle" ]]; then
    export GRADLE_USER_HOME="$HOME/.gradle"
  else
    export GRADLE_USER_HOME="$OUTIS_ANDROID_DIR/.gradle-home"
    # Reuse the read-only dependency cache when there is one.
    if [[ -d "$HOME/.gradle/caches/modules-2" && -z "${GRADLE_RO_DEP_CACHE:-}" ]]; then
      export GRADLE_RO_DEP_CACHE="$HOME/.gradle/caches"
    fi
  fi
fi

# Forward an http(s) proxy from the environment to the Gradle JVM (Java ignores HTTPS_PROXY).
GRADLE_PROXY_ARGS=()
proxy="${HTTPS_PROXY:-${https_proxy:-}}"
if [[ -n "$proxy" ]]; then
  rest="${proxy#*://}"
  rest="${rest%/}"
  creds=""
  if [[ "$rest" == *@* ]]; then
    creds="${rest%@*}"
    rest="${rest##*@}"
  fi
  phost="${rest%:*}"
  pport="${rest##*:}"
  GRADLE_PROXY_ARGS+=("-Dhttps.proxyHost=$phost" "-Dhttps.proxyPort=$pport"
                      "-Dhttp.proxyHost=$phost" "-Dhttp.proxyPort=$pport"
                      "-Djdk.http.auth.tunneling.disabledSchemes=")
  if [[ -n "$creds" ]]; then
    GRADLE_PROXY_ARGS+=("-Dhttps.proxyUser=${creds%%:*}" "-Dhttps.proxyPassword=${creds#*:}"
                        "-Dhttp.proxyUser=${creds%%:*}" "-Dhttp.proxyPassword=${creds#*:}")
  fi
  noproxy="${NO_PROXY:-${no_proxy:-}}"
  if [[ -n "$noproxy" ]]; then
    GRADLE_PROXY_ARGS+=("-Dhttp.nonProxyHosts=$(echo "$noproxy" | sed 's/,/|/g; s/\/[0-9]*//g')")
  fi
fi

# Debug signing: a project-local key (keystore/debug.keystore, gitignored), so every debug build
# from this checkout has the same signature whatever ~/.android holds (adb install -r keeps working).
ensure_debug_keystore() {
  local ks="$OUTIS_ANDROID_DIR/keystore/debug.keystore"
  [[ -f "$ks" ]] && return
  mkdir -p "$OUTIS_ANDROID_DIR/keystore"
  "$JAVA_HOME/bin/keytool" -genkeypair -keystore "$ks" -storetype PKCS12 \
    -storepass android -keypass android -alias androiddebugkey \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
  echo "created debug keystore $ks"
}
# AGP also writes analytics / caches under ~/.android; fall back to a local dir when it is read-only.
if [[ -z "${ANDROID_USER_HOME:-}" && ! -w "$HOME/.android" ]]; then
  export ANDROID_USER_HOME="$OUTIS_ANDROID_DIR/.android-home"
  mkdir -p "$ANDROID_USER_HOME"
fi

# Sandboxes may mount /tmp read-only; point the Gradle daemon's temp dir at $TMPDIR then.
if [[ -n "${TMPDIR:-}" && "$TMPDIR" != /tmp && ! -w /tmp ]]; then
  GRADLE_PROXY_ARGS+=("-Dorg.gradle.jvmargs=-Xmx4g -Dfile.encoding=UTF-8 -Djava.io.tmpdir=$TMPDIR"
                      "-Pkotlin.compiler.execution.strategy=in-process")
fi

gradle() {
  # Gradle takes the project from the working directory.
  (cd "$OUTIS_ANDROID_DIR" && "${GRADLEW:-./gradlew}" "${GRADLE_PROXY_ARGS[@]}" --console=plain "$@")
}

