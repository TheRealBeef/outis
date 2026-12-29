# ---- builder: patch + build wheels for Real-ESRGAN's broken-on-3.14 deps ----
# basicsr/gfpgan/facexlib read their version via exec()+locals()['__version__'],
# which raises KeyError on Python 3.13+ (PEP 667). Build patched wheels here so
# the final image never has to compile the broken sdists. See
# docker/build-realesrgan-wheels.sh for the full rationale.
FROM python:3.14-slim AS realesrgan-wheels
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*
COPY docker/build-realesrgan-wheels.sh /usr/local/bin/build-realesrgan-wheels.sh
RUN bash /usr/local/bin/build-realesrgan-wheels.sh /wheels

# ---- Kokoro-82M TTS model (local server text to speech) ----  Kokoro-82M (hexgrad, Apache-2.0), int8
# ONNX export with a durations output, revision pinned; the files' sha256 list must hash to
# KOKORO_FILES_SHA256 (per-file pins: src/constants.py KOKORO_FILES; tests/speech/test_kokoro_pins.py
# keeps the three in step). Japanese / Chinese voices are left out. Baked here so nothing downloads at
# run time.
FROM python:3.14-slim AS kokoro-model
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ARG KOKORO_REPO=onnx-community/Kokoro-82M-v1.0-ONNX-timestamped
ARG KOKORO_REV=dd4401a9add81ac692d20e240d22ec9dda82cc29
ARG KOKORO_FILES_SHA256=935593b5a1a2756a57638124dbee7698ea48f98bec4a5eefa91b9cfa0130e448
ARG KOKORO_FILES="onnx/model_quantized.onnx voices/af_alloy.bin voices/af_aoede.bin voices/af_bella.bin \
    voices/af_heart.bin voices/af_jessica.bin voices/af_kore.bin voices/af_nicole.bin voices/af_nova.bin \
    voices/af_river.bin voices/af_sarah.bin voices/af_sky.bin voices/am_adam.bin voices/am_echo.bin \
    voices/am_eric.bin voices/am_fenrir.bin voices/am_liam.bin voices/am_michael.bin voices/am_onyx.bin \
    voices/am_puck.bin voices/am_santa.bin voices/bf_alice.bin voices/bf_emma.bin voices/bf_isabella.bin \
    voices/bf_lily.bin voices/bm_daniel.bin voices/bm_fable.bin voices/bm_george.bin voices/bm_lewis.bin \
    voices/ef_dora.bin voices/em_alex.bin voices/em_santa.bin voices/ff_siwis.bin voices/hf_alpha.bin \
    voices/hf_beta.bin voices/hm_omega.bin voices/hm_psi.bin voices/if_sara.bin voices/im_nicola.bin \
    voices/pf_dora.bin voices/pm_alex.bin voices/pm_santa.bin"
RUN mkdir -p /opt/outis-kokoro && cd /opt/outis-kokoro \
    && for f in $KOKORO_FILES; do \
         mkdir -p "$(dirname "$f")" \
         && curl -fsSL --retry 3 -o "$f" "https://huggingface.co/$KOKORO_REPO/resolve/$KOKORO_REV/$f" || exit 1; \
       done \
    && sha256sum $KOKORO_FILES > /tmp/kokoro.sha256 \
    && echo "$KOKORO_FILES_SHA256  /tmp/kokoro.sha256" | sha256sum -c - \
    && printf 'Kokoro-82M, hexgrad, Apache License 2.0 (https://huggingface.co/hexgrad/Kokoro-82M)\nONNX export: https://huggingface.co/%s (revision %s)\nhttps://www.apache.org/licenses/LICENSE-2.0\n' "$KOKORO_REPO" "$KOKORO_REV" > LICENSE.txt \
    && chmod -R a+rX /opt/outis-kokoro

FROM python:3.14-slim

# System deps. build-essential/cmake/git/tmux are general tools for the agent shell; openssh-client
# also carries the remote sandbox shell (src/sandbox/remote_shell.py). nodejs/npm provide npx for
# user-added MCP servers (the Settings presets are npx packages). No chromium; the built-in browser
# MCP is gone. fontconfig + Noto CJK provide real fallback glyphs for multilingual documents
# (LibreOffice conversions otherwise render CJK as empty boxes).
# iproute2/iputils-ping/net-tools/dnsutils/nmap give Docker-hosted agents the basic network inspection
# toolkit expected by local LAN/debugging tasks. gosu lets the entrypoint drop privileges cleanly so
# signals still reach uvicorn directly (no extra shell layer like `su`/`sudo` would add).
# librsvg2-bin (rsvg-convert) for the opt-in PNG export of diagrams (src/documents/diagram_png.py);
# the default export keeps the source. Unzip and file for the agent's shell. Zip ... poppler-utils
# are the small CLI tools the local bubblewrap fallback shell needs when no sandbox container is set
# (~25 MB): archives, jq, ripgrep (also the grep tool's fast path), sqlite3, pdftotext. pandoc /
# ffmpeg / imagemagick and the Python baseline stay in the outis-sandbox image only.
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    cmake \
    curl \
    git \
    nodejs \
    npm \
    fontconfig \
    fonts-noto-cjk \
    tmux \
    openssh-client \
    iproute2 \
    iputils-ping \
    net-tools \
    dnsutils \
    nmap \
    gosu \
    libgl1 \
    libglib2.0-0t64 \
    libxcb1 \
    libmagic1 \
    librsvg2-bin \
    unzip \
    file \
    zip \
    p7zip-full \
    bzip2 \
    xz-utils \
    zstd \
    jq \
    ripgrep \
    sqlite3 \
    poppler-utils \
    && rm -rf /var/lib/apt/lists/*

# LibreOffice (headless, no GUI) for Documents' direct format conversion (`soffice --convert-to`,
# src/documents/routes/documents.py): DOCX/ODT/RTF/DOC <-> PDF and friends. Carlito/Caladea/Liberation
# are metric-compatible stand-ins for Calibri/Cambria/Arial/Times so converted Office files keep their
# layout. Own layer (big, rarely changes); build with --build-arg INSTALL_OFFICE=false to leave it
# out.
ARG INSTALL_OFFICE=true
RUN if [ "$INSTALL_OFFICE" = "true" ]; then \
      apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui \
        libreoffice-calc-nogui \
        libreoffice-impress-nogui \
        libreoffice-draw-nogui \
        fonts-liberation \
        fonts-crosextra-carlito \
        fonts-crosextra-caladea \
        fonts-dejavu-core \
      && rm -rf /var/lib/apt/lists/*; \
    fi

# No agent-browser; the private_browser tool that drove it was removed.

# libgl1/libglib2.0-0t64/libxcb1 are runtime shared libs (libGL.so.1,
# libglib-2.0/libgthread, libxcb.so.1) that opencv-python (cv2) loads. The
# slim base omits them, so gallery upscaling after `pip install realesrgan`
# imports cv2 and dies with `libxcb.so.1: cannot open shared object file` despite a clean
# pip install. Using full opencv-python (not -headless) because basicsr/gfpgan/
# facexlib/realesrgan all depend on the `opencv-python` distribution by name.
#
# libmagic1 is the shared lib (libmagic.so.1) that python-magic dlopens for
# content-based MIME sniffing in src/documents/uploads.py. We install both here
# (libmagic1 + the python-magic wrapper, via requirements-docker.txt) rather than in requirements.txt
# because python-magic resolves libmagic at import time: where the lib is
# absent the import can block or raise, so keeping it image-only avoids
# regressing pip/venv installs on hosts without libmagic. Debian always has the
# lib here, so the import is instant and detection actually works.

# Docker CLI (client only, for remote daemons over SSH; the host socket is never mounted). The Debian
# `docker.io` package ships dockerd but not the client binary on slim, so grab the static client
# tarball from download.docker.com instead. The tarball is checked against these sha256s (no
# published checksum file exists); bump the version and both hashes together.
ARG DOCKER_CLI_VERSION=29.6.2
ARG DOCKER_CLI_SHA256_AMD64=d6204aea92238e2453d5445c885b9d2e5eb8f82915568ec50edf9dbe12a3ac74
ARG DOCKER_CLI_SHA256_ARM64=8d16d8b3b158c132a9fb9963d4b4345746f925e287e154c9ed880ac257baf292
RUN ARCH="$(dpkg --print-architecture)" \
    && case "$ARCH" in \
         amd64) DARCH=x86_64; DSHA="$DOCKER_CLI_SHA256_AMD64" ;; \
         arm64) DARCH=aarch64; DSHA="$DOCKER_CLI_SHA256_ARM64" ;; \
         *) echo "unsupported arch $ARCH"; exit 1 ;; \
       esac \
    && curl -fsSL "https://download.docker.com/linux/static/stable/${DARCH}/docker-${DOCKER_CLI_VERSION}.tgz" \
       -o /tmp/docker.tgz \
    && echo "${DSHA}  /tmp/docker.tgz" | sha256sum -c - \
    && tar -xzf /tmp/docker.tgz -C /tmp \
    && install -m 0755 /tmp/docker/docker /usr/local/bin/docker \
    && rm -rf /tmp/docker /tmp/docker.tgz

WORKDIR /app

# One BLAS/OpenMP thread per process. numpy's bundled OpenBLAS starts one worker per core on import
# (23 extra threads on a 24-thread box) and those workers busy-spin after every BLAS call, which
# showed as idle CPU burn; capping them also halved app startup CPU (2.5 s -> 1.1 s). fastembed's ONNX
# pool is sized separately (FASTEMBED_THREADS). Override per stack in compose/Portainer (e.g. 2) if
# embeddings or upscaling get slow.
ENV OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1
# onnxruntime (fastembed, OCR) telemetry off.
ENV ORT_DISABLE_TELEMETRY=1
# Two glibc malloc arenas, not one per worker thread: ~10% less RSS under load (65 MB on a 14k-page
# wiki). Override per stack if needed.
ENV MALLOC_ARENA_MAX=2

# Install Python deps first (layer cache). The extras in requirements-optional.txt (PyMuPDF for the
# PDF viewer / form filling, markitdown for Word/Office import, OCR, ddgs search fallback, ...) are
# installed by default because Documents and search rely on them; build with --build-arg
# INSTALL_OPTIONAL=false for the slim MIT-core image. Installs come only from the hashed locks
# (scripts/dev/check_locks.py). requirements.lock = requirements.txt + requirements-docker.txt
# (python-magic; needs libmagic1 above); requirements-optional.lock is resolved against it, so shared
# pins agree.
ARG INSTALL_OPTIONAL=true
COPY requirements.lock requirements-optional.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock \
    && if [ "$INSTALL_OPTIONAL" = "true" ]; then pip install --no-cache-dir --require-hashes -r requirements-optional.lock; fi

# Pre-install the patched basicsr/gfpgan/facexlib wheels built in the
# realesrgan-wheels stage (--no-deps keeps the image lean — torch & friends are
# pulled only when realesrgan is actually installed). With these dists already
# satisfied, a plain `pip install realesrgan` (gallery upscaling) resolves them from
# wheels instead of rebuilding the sdists that fail on Python 3.14.
COPY --from=realesrgan-wheels /wheels/ /tmp/outis-wheels/
RUN pip install --no-cache-dir --no-deps /tmp/outis-wheels/*.whl \
    && rm -rf /tmp/outis-wheels

# Kokoro TTS model + voices (kokoro-model stage above), read-only; src/constants.py KOKORO_DIR
COPY --from=kokoro-model /opt/outis-kokoro /opt/outis-kokoro
ENV OUTIS_KOKORO_DIR=/opt/outis-kokoro

# Copy app code. Owned by the default PUID/PGID (1000), so the entrypoint's ownership repair finds
# nothing to chown under /app (a chown of image files copies each one up into the container layer:
# ~1.4k files / 40 MB on every new container).
COPY --chown=1000:1000 . .
# Require the redistribution notices in the image build context.
COPY --chown=1000:1000 licenses/ ./licenses/

# New files go to 1000 here.
RUN mkdir -p data logs \
    && python -m compileall -q app.py core src \
    && find /app -xdev -not -uid 1000 -exec chown -h 1000:1000 {} +

# Entrypoint that drops to PUID/PGID (default 1000:1000) and repairs
# ownership on the bind-mounted /app/data and /app/logs. Without this,
# the container runs as root and writes root-owned files into host
# bind mounts — any later non-root run (or a host user trying to
# update them) silently fails on EPERM, breaking skill extraction,
# prefs persistence, mail attachments, etc.
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
RUN chmod +x /usr/local/bin/entrypoint.sh

ARG OUTIS_SOURCE_COMMIT=""
ENV OUTIS_SOURCE_COMMIT=$OUTIS_SOURCE_COMMIT

EXPOSE 7000

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "7000", "--timeout-graceful-shutdown", "3"]
