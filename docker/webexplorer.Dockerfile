# WebExplorer, the hardened page/PDF reader the app's web_fetch uses. Own small image, built from this
# repo (context = repo root):
# Docker build -f docker/webexplorer.Dockerfile -t outis-webexplorer:<tag> . No model, no app code:
# only webexplorer and its deps. Plus headless Chromium (Playwright) for JavaScript pages. The
# browser has no network of its own (webexplorer/render.py): every request it makes is fetched by
# WebExplorer through the same checks.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    WEBEXPLORER_CACHE_DIR=/data \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /srv/webexplorer

# Hashed lock (scripts/dev/check_locks.py), not the loose list.
COPY webexplorer/requirements.lock /tmp/webexplorer-requirements.lock
RUN pip install --require-hashes -r /tmp/webexplorer-requirements.lock && rm /tmp/webexplorer-requirements.lock

# The Chromium headless shell matching the pinned playwright wheel (its browsers.json fixes the
# build), plus the system libraries it needs. Shell only: no full Chrome, no ffmpeg, no other
# browsers.
RUN python -m playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache \
    && chmod -R a+rX /ms-playwright

COPY webexplorer/ webexplorer/

# Unprivileged user; /data holds the page cache (named volume in compose).
RUN useradd --system --uid 10001 --home-dir /nonexistent --shell /usr/sbin/nologin webexplorer \
    && mkdir -p /data && chown webexplorer:webexplorer /data && chmod 700 /data
USER webexplorer

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=6s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import json,sys,urllib.request; r=urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5); sys.exit(0 if json.load(r).get('status') == 'ok' else 1)"]

# One worker: fetches run in its thread pool, capped by WEBEXPLORER_MAX_CONCURRENCY.
CMD ["uvicorn", "webexplorer.api:app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--no-access-log"]
