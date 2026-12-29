# DEV

## Building from source

Tested on Ubuntu 24.04, x86_64. Needs Python 3.11 or newer.

```bash
git clone https://github.com/TheRealBeef/outis.git && cd outis
python3 -m venv venv && ./venv/bin/pip install -r requirements-dev.txt
./venv/bin/python core/first_run.py
./venv/bin/python -m uvicorn app:app --host 127.0.0.1 --port 7000
```

`first_run.py` creates the admin account.

- On Windows, use `py -3.11 -m venv venv` and `venv\Scripts\python`.
- On macOS, AirPlay often uses port 7000. Pick another one.
- `requirements-optional.txt` adds PDF viewing, Office files, OCR and local speech. `scripts/ops/fetch_kokoro.py` downloads the voice.
- The agent's shell needs Linux and `bubblewrap`.
- For web search, pick a provider under Settings > Search or set `SEARXNG_INSTANCE`.
- Run one process per data folder.

## Tests

```bash
CHROMADB_PORT=1 ./venv/bin/python -m pytest -q -n 8 -p no:cacheprovider
```

- The whole suite takes under 30 seconds and must stay that way.
- `CHROMADB_PORT=1` keeps tests away from a running ChromaDB.
- About 20 tests, and it stays that way. Check a change with a throwaway script and delete it once it passes. A new test is kept only for lost data, access rights or a race that no kept test covers, and replaces a weaker one.
- Tests must pass alone and in any order, without network.

CI also checks syntax:

```bash
python -m compileall -q app.py core src webexplorer scripts image_servers tests
node --check static/js/<file>.js
```

## Docker images

`docker compose build` builds everything. `--build-arg INSTALL_OPTIONAL=false` and `INSTALL_OFFICE=false` make a smaller app image.

| Image | Source |
|---|---|
| App | `Dockerfile` |
| Web reader | `docker/webexplorer.Dockerfile` |
| Sandbox | `docker/sandbox/` |
| Egress proxy | `docker/egress-proxy/` |

GitHub builds the app image on every push to `main` and publishes it as `ghcr.io/therealbeef/outis`.

## Server with Portainer

`docker/portainer-stack.yml` is one stack with all the add-ons. `scripts/homebox/update.sh` builds its images on the server. Both use `/srv/outis`.

1. Get the code and build the images:
   ```bash
   sudo mkdir -p /srv/outis && sudo chown $USER /srv/outis
   git clone https://github.com/TheRealBeef/outis.git /srv/outis/src
   install -m 0755 /srv/outis/src/scripts/homebox/update.sh /srv/outis/update.sh
   /srv/outis/update.sh
   ```
2. Create the sandbox keys and folders:
   ```bash
   cd /srv/outis
   docker run --rm --network none --entrypoint outis-sandbox-setup \
     -v $PWD/data/ssh:/keys -v $PWD/sandbox/authorized_keys:/auth \
     -v $PWD/sandbox/sshd:/sshd -v $PWD/sandbox/workspace:/workspace \
     -v $PWD/sandbox/home:/home/agent outis-sandbox:current
   ```
3. In Portainer, add a stack, paste `docker/portainer-stack.yml` and fill in the variables listed at its top. Delete the `wake-proxy` service if you have no machine to wake.
4. Set up the [firewall](README.md#add-the-firewall).

To update, run `/srv/outis/update.sh`, then **Update the stack** in Portainer. The script backs up the database first. `update.sh <tag>` goes back to an older version.

## Android APK

Needs a JDK 17 or 21 and the Android SDK with platform 36. Set `OUTIS_JAVA_HOME` and `ANDROID_HOME` if they aren't found.

```bash
cd android
./build.sh            # debug APK in dist/
./build.sh test       # unit tests
./release.sh          # signed release APK in dist/
adb install -r dist/<file>.apk
```

`release.sh` creates a signing key in `~/.config/outis/android/` on its first run and raises the version each time. Back up that folder. Android refuses an update signed with another key.

UI tests: [android/e2e/README.md](android/e2e/README.md).

### Android builds on GitHub

Pull requests and pushes to `main` that change `android/` build a debug APK, found under the run's artifacts. A [release](#release) also gets a signed APK. That needs four repository secrets:

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE_B64` | `base64 -w0 ~/.config/outis/android/outis-release.jks` |
| `ANDROID_KEYSTORE_PASSWORD` | From `release.conf` in the same folder |
| `ANDROID_KEY_ALIAS` | From `release.conf` |
| `ANDROID_KEY_PASSWORD` | From `release.conf` |

[Obtainium](https://github.com/ImranR98/Obtainium) can install updates from the releases. Filter the files with `outis-.*-release\.apk`.

## Release

1. Set `APP_VERSION` in `src/constants.py`.
2. If the Android app changed, raise its version in `android/gradle/libs.versions.toml`. `release.sh` does this too.
3. Add `### Version vX.Y.Z` on top of `CHANGELOG.md`.
4. Commit as `vX.Y.Z - <summary>` and push. Wait until the checks pass.
5. Tag it and push the tag:
   ```bash
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

GitHub then makes the release with the text from `CHANGELOG.md` and adds the signed Android app.

## Where things are

Each feature has one name, used in `src/<name>/`, `static/js/<name>/` and `tests/<name>/`.

| Path | |
|---|---|
| `app.py` | Starts the app and connects the routes |
| `core/` | Accounts, database, middleware |
| `src/constants.py` | Constants and stored paths |
| `src/agent/loop.py` | An agent turn. Tools are in `src/tools/`, checks in `src/trust/` |
| `static/` | The web app. Plain JavaScript, no build step |
| `webexplorer/`, `image_servers/` | Separate services |
| `android/` | The Android app |
| `resources/` | Manual, skills, wizards, drawings |

Some files are generated:

| After changing | Run |
|---|---|
| Environment variables | `python scripts/dev/generate_env_reference.py` |
| Tools, settings, commands | `python scripts/dev/generate_manual.py --check` ([manual rules](scripts/dev/MANUAL.md)) |
| Requirements | `python scripts/dev/check_locks.py --update` |
| Private chats: a new place that writes to disk, a new table with text | `python scripts/dev/check_private_writers.py` |

## Code rules

- Ports, limits, model lists and stored paths go in `src/constants.py`.
- Use `internal_api_base()` for Outis's own address.
- No hosts, names or addresses in code or examples. Use settings or environment variables.
- Store times in UTC. Show them through `core/timefmt.py`, `fmtTime.js` or `DateText`.
- Reuse the CSS variables and classes. No new colours or sizes, no emoji, icons as inline SVG.
- Check visible changes in light, dark and at phone width.
- Comment only what the code can't say.
- Don't read meaning from keywords in what people type. Use commands, pickers or the model.
- `core/` doesn't import `src/`. Features don't import each other in circles.
- One change per commit.
