# Android end-to-end UI tests

Runs the UI tests of the Android app against a temporary Outis server with a fake model. Needs an emulator or one connected phone.

```bash
android/e2e/run.sh                   # from the repo root
android/e2e/run.sh --only ChatTest   # one class (short name); a comma list works too
```

## Options

| Option | What it does |
|---|---|
| `--only <Class>[,<Class>]` | Run only these classes (`ChatTest`, `TasksTest`, ...). Without `OnboardingTest` in the list, the app is not cleared and signs in by itself if needed. |
| `--keep-server` | Leave the test server, the fake model and the control server running (their ports and the data dir are printed). |
| `--no-build` | Install the APKs already under `app/build/outputs/apk/` and skip Gradle. |
| `--port <n>` | Test server port (default 7077; the next free port is taken). The fake model and the control server use the ports after it. |
| `--server-only [--no-wait]` | Start and seed the server only (no adb, no build): to poke at it, or to check seeding. |
| `--avd <name>` | The emulator to boot when no device is attached (default: the first of `emulator -list-avds`). |
| `--keep-emulator` | Leave an emulator the script booted running at the end (re-runs then skip the boot). |

Env: `ANDROID_SERIAL` picks a device when several are attached; `OUTIS_E2E_PYTHON` is the Python with
the server's dependencies (default: the `venv` or `.venv` in the repository); `OUTIS_E2E_AVD`
the AVD; `OUTIS_E2E_EMU_GPU` the emulator `-gpu` mode (default `swiftshader_indirect`).

With nothing attached, `run.sh` boots the AVD headless (needs `/dev/kvm`), waits for boot (up to 300 s,
log in `out/<stamp>/emulator.log`), turns animations off, runs the suite and shuts that emulator down on
exit, also after a failure or Ctrl-C. A phone or emulator that was already attached is never touched.

## What run.sh does

1. **Preflight.** It finds `adb` (`$ANDROID_HOME/platform-tools` or `~/Android/Sdk/platform-tools`), boots an emulator if no
   device is attached, checks for exactly one booted device (`sys.boot_completed`), and sets up Java and Gradle with `android/env.sh`, the same env as `build.sh`.
2. **Server.** It starts `uvicorn app:app` on `127.0.0.1:<port>`.
   - The data dir is fresh (`mktemp -d`, `OUTIS_DATA_DIR`), with `CHROMADB_PORT=1`, no MCP, no vector warm-up, and web search off.
   - It waits for `/api/health`. The server is killed on exit.
3. **Fake model.** `fake_llm.py` is an OpenAI-compatible server. It answers by the last user message:

   | Message | Reply |
   |---|---|
   | `hello` | markdown with a code block and a table |
   | `think` | `reasoning_content`, then an answer |
   | `tool` | `request_tools` -> `find_tasks today`, then an answer |
   | `approve` | `change_task add`, held for approval, then an answer |
   | `slow` | 40 words over 8 s |

   Side calls (chat titles and the like) get short replies.
4. **Seed.** `seed.py` uses the HTTP API only.
   - It creates the admin account (`/api/auth/setup`, user `e2e`, password `e2e-test-pass-123`) and registers the fake endpoint, which becomes the default chat model.
   - Settings: `agent_approval_mode=manual` and `plan_cards_mode=big`.
   - Data:
     - two chats;
     - tasks: due today, overdue, a checklist, a timed meeting, plus "swipe me" and "edit me";
     - list "E2E Done list" with 55 completed tasks (`done_page`: one Completed page plus "Show more");
     - wiki pages `E2E Home` -> `[[E2E Target]]`;
     - a memory, an entity, a document, a project, `Shared/e2e-readme.md`, a paused automation, and a Vault entry.
   - Email is skipped: there is no offline mail server.
5. **adb reverse.** The device's `127.0.0.1:<port>` goes to the server. A control port goes to `control.py`, which tests call to remove and restore the reverse, for the "Can't reach" banner.
6. **Build and install.** `gradle :app:assembleDebug :app:assembleDebugAndroidTest`, then
   `adb install -r -t` of `dev.outis.app.debug` and `dev.outis.app.debug.test`.
7. **Run.** `am instrument -w -r -e serverUrl ... -e username ... -e password ... -e controlUrl ...`
   with `dev.outis.app.debug.test/androidx.test.runner.AndroidJUnitRunner`, in two passes:
   1. `pm clear`, then `OnboardingTest`, which signs in through the UI;
   2. every other class, keeping that sign-in (no orchestrator, no clearing between classes).
8. **Collect.** It pulls the screenshots and gathers logcat, then writes `results.json` and `summary.md` (`report.py`). The exit code is non-zero on any failure, error or crashed run. The last line printed is the out dir.

## Output: `android/e2e/out/<timestamp>/` (also `out/latest`)

| File | Content |
|---|---|
| `results.json` | `summary` {total, passed, failed, errors, skipped, crashed_run}; `tests[]` {class, name, status, duration_s, message, stack, screenshots[]}; `runs[]` |
| `summary.md` | pass/fail table, failures with stack and screenshot links, AndroidRuntime/FATAL lines, screenshots per test |
| `screenshots/<Class>.<test>__<nn>_<step>.png` | a shot at each step; `..._FAILED.png` when a test fails |
| `logcat.txt` | `adb logcat -d` of the app's uid; `logcat-all.txt` is the whole device log |
| `crashes.txt` | the app's `E` lines plus every `AndroidRuntime` / `FATAL EXCEPTION` / ANR line |
| `instrument-<pass>.raw` (+ `.times`) | raw `am instrument -r` output, with a timestamp per line |
| `server.log`, `fake-llm.log`, `control.log` | test server log; one JSON line per model request; control calls |
| `seed.json`, `seed.log` | credentials and created ids; seeding output |
| `gradle.log`, `install.log` | build and install output |

Status values: `passed`, `failed`, `error`, `skipped`, `assumption_failed`, or `incomplete` (the test started and its process died).

## Tests (`app/src/androidTest/java/dev/outis/app/e2e/`)

- `E2e.kt` holds the helpers:
  - `E2eTest` is the base class. It grants the notification permission, launches `MainActivity` per test, signs in when needed, and takes a screenshot on failure.
  - `Shots.capture`: full-screen PNGs into the app's external `files/e2e-shots`.
  - Waits and finders: `waitFor` / `waitText` / `waitGone`, `click*`, `tab()` / `openTab`, `scrollTo`, `typeInto`, `back`.
  - Process helpers: `relaunchApp`, `control(...)`, `serverGet(...)`.
- Classes: `OnboardingTest`, `ShellTest`, `ChatTest`, `TasksTest`, `NotesTest`, `TodayTest`, `SettingsTest`, `FeaturesTest` (Research ... Email), `VaultTest`, `IntegrationTest` (share target, deep link, rotation), and `EventsTest` (the app's own connection: a server notification in the shade, inline Reply starting a turn, Allow once resuming an approval; skipped as an assumption when the server lacks `events_stream` / `chat_reply` / `approval_decide`; Allow needs a device without a lock screen, since approval actions require unlock).
- Vault reveal is skipped (`assumption_failed`). It needs BiometricPrompt: enrol a fingerprint on the emulator, then `adb -e emu finger touch 1`.

### Adding a test

1. Put it in the class for its area, or add `<Area>Test : E2eTest()` in the same package.
2. Select nodes by visible text and content description, copied from the app sources (there are no test tags):
   - Bottom tabs: `tab("Tasks")`. Their icons carry the same descriptions, so add `notTab` when matching an icon such as "More".
   - Wait with `rule.waitFor(...)` and generous timeouts (`LONG` = 30 s). Do not use `Thread.sleep`, except to prove that something does not happen.
3. Call `shot("step")` after each step that matters.
4. Seed what the test needs in `seed.py`, through the API. Keep the test independent of other tests, and put back anything it renames.
5. Check that it compiles: `cd android && flock .build.lock ./build.sh gradle :app:assembleDebugAndroidTest`.
