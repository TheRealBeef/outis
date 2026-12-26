# The agent-shell sandbox image, outis-sandbox.
FROM debian:trixie-slim

ARG EGRESS_PROXY=http://egress-proxy:8888
# Extra apt packages without editing this file: --build-arg
# EXTRA_APT="name name"; update.sh reads them from sandbox/extra-apt.txt.
ARG EXTRA_APT=""
ENV DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8

RUN apt-get update && apt-get install -y --no-install-recommends \
      openssh-server bash ca-certificates curl wget git less tree file jq ripgrep fd-find sqlite3 tmux procps tzdata \
      unzip zip p7zip-full xz-utils bzip2 zstd \
      python3 python3-pip python3-venv build-essential nodejs npm \
      poppler-utils qpdf pandoc imagemagick ffmpeg libimage-exiftool-perl librsvg2-bin \
      fontconfig fonts-dejavu-core fonts-liberation fonts-noto-core \
      $EXTRA_APT \
    && ln -sf /usr/bin/fdfind /usr/local/bin/fd \
    && rm -rf /var/lib/apt/lists/*

# Python baseline venv. Built
# without the proxy: the build host has normal internet.
ENV OUTIS_PY=/opt/outis-py
# Numpy / scipy / Pillow pinned with Manim's own pins below (Manim draws with them; a rebuild must not
# drift). Versions as rendered and checked on the dev box.
ARG NUMPY_VERSION=2.5.3
ARG SCIPY_VERSION=1.18.1
ARG PILLOW_VERSION=12.3.0
RUN python3 -m venv "$OUTIS_PY" \
    && "$OUTIS_PY/bin/pip" install --no-cache-dir --upgrade pip \
    && "$OUTIS_PY/bin/pip" install --no-cache-dir \
         "numpy==$NUMPY_VERSION" pandas "scipy==$SCIPY_VERSION" matplotlib seaborn \
         openpyxl xlsxwriter python-docx python-pptx pypdf pdfplumber "pillow==$PILLOW_VERSION" \
         requests httpx beautifulsoup4 lxml html5lib \
         pyyaml toml python-dateutil tzdata tabulate rich chardet markdown jinja2 \
         sympy networkx regex tqdm pydantic \
    && printf 'export PATH=/opt/outis-py/bin:$PATH\nexport ORT_DISABLE_TELEMETRY=1\n' > /etc/profile.d/outis-py.sh \
    && mkdir -p /etc/matplotlib && printf 'backend: Agg\n' > /etc/matplotlib/matplotlibrc
# Onnxruntime telemetry off (it calls Microsoft during inference otherwise)
ENV PATH=/opt/outis-py/bin:$PATH MPLCONFIGDIR=/tmp/mpl ORT_DISABLE_TELEMETRY=1

# TeX for Manim MathTex / Tex and the LaTeX export job. Debian splits: fancyhdr / geometry / hyperref / amsmath in -latex-base, microtype in
# -latex-recommended, tcolorbox / tabularray / titlesec / standalone in -latex-extra (pulls -pictures
# for pgf / TikZ, preview-latex-style for Manim), siunitx in -science, biblatex in -bibtex-extra (must
# match biber). Fonts: TeX Gyre (OpenType, XeTeX themes), Latin Modern. No -doc packages.
RUN apt-get update && apt-get install -y --no-install-recommends \
      texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-fonts-recommended \
      texlive-xetex texlive-science texlive-bibtex-extra biber latexmk dvisvgm \
      fonts-texgyre lmodern \
    && rm -rf /var/lib/apt/lists/* \
    && kpsewhich tcolorbox.sty tabularray.sty titlesec.sty fancyhdr.sty microtype.sty geometry.sty \
         hyperref.sty amsmath.sty siunitx.sty biblatex.sty standalone.cls preview.sty >/dev/null

# ManimCE (MIT, ManimCommunity/manim) in the baseline venv for outis_anim.manim_render. pycairo builds
# from source (cairo / pango headers + pkg-config); the headers go again after the build and the
# runtime libraries stay. ffmpeg is in the apt line above. Bump MANIM_VERSION deliberately, with its
# main dependencies below (Cairo / Pango bindings, the video writer, path ops) and numpy / scipy /
# Pillow above, all at once: outis_anim._manim_child wraps manim's frame writer
# (SceneFileWriter.write_frame / output_image) and its LaTeX compile (tex_file_writing.compile_tex),
# so a new manim needs tests/tools/test_manim_render_timing.py.
ARG MANIM_VERSION=0.22.1
ARG PYCAIRO_VERSION=1.29.2
ARG MANIMPANGO_VERSION=0.7.1
ARG PYAV_VERSION=18.1.1
ARG SKIA_PATHOPS_VERSION=0.9.2
ARG MAPBOX_EARCUT_VERSION=2.1.0
RUN apt-get update && apt-get install -y --no-install-recommends \
      pkg-config python3-dev libcairo2-dev libpango1.0-dev \
    && "$OUTIS_PY/bin/pip" install --no-cache-dir "manim==$MANIM_VERSION" "pycairo==$PYCAIRO_VERSION" \
         "manimpango==$MANIMPANGO_VERSION" "av==$PYAV_VERSION" "skia-pathops==$SKIA_PATHOPS_VERSION" \
         "mapbox-earcut==$MAPBOX_EARCUT_VERSION" "numpy==$NUMPY_VERSION" "scipy==$SCIPY_VERSION" \
         "pillow==$PILLOW_VERSION" \
    && apt-mark manual libcairo2 libpango-1.0-0 libpangocairo-1.0-0 libpangoft2-1.0-0 \
    && apt-get purge -y libcairo2-dev libpango1.0-dev python3-dev \
    && apt-get autoremove -y --purge && rm -rf /var/lib/apt/lists/* \
    && "$OUTIS_PY/bin/python3" -c 'import manim, cairo, manimpango' \
    && "$OUTIS_PY/bin/python3" -m manim --version

# zxing-cpp (Apache-2.0) in the baseline venv: barcode / QR / Data Matrix create + read for scripts
# (same pin as the app's requirements.lock; abi3 wheel, no build). Bump with requirements.txt.
ARG ZXING_CPP_VERSION=3.1.1
RUN "$OUTIS_PY/bin/pip" install --no-cache-dir --only-binary=:all: "zxing-cpp==$ZXING_CPP_VERSION" \
    && "$OUTIS_PY/bin/python3" -c 'import zxingcpp; zxingcpp.create_barcode("ok", zxingcpp.BarcodeFormat.DataMatrix)'

# SVG rasterisers for scripts: rsvg-convert (librsvg2-bin, apt line above) and CairoSVG (LGPL-3.0,
# Kozea/CairoSVG; cairocffi on the libcairo2 runtime kept by the Manim layer). Bump deliberately.
ARG CAIROSVG_VERSION=2.7.1
RUN "$OUTIS_PY/bin/pip" install --no-cache-dir "cairosvg==$CAIROSVG_VERSION" \
    && "$OUTIS_PY/bin/python3" -c 'import cairosvg; cairosvg.svg2png(bytestring=b"<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"4\" height=\"4\"/>")' \
    && rsvg-convert --version

# Pose model for animate_puppets motion_from_video (outis_anim.pose_track). onnxruntime (MIT, same pin
# as the app's requirements-optional.lock) in the baseline venv; MoveNet SinglePose Lightning (Google,
# Apache-2.0; ONNX export Xenova/movenet-singlepose-lightning, revision pinned, sha256 checked, 9.4
# MB) baked into /opt/outis-pose so nothing downloads at run time. Bump the three pins together.
ARG ONNXRUNTIME_VERSION=1.30.0
ARG MOVENET_REV=ed0f314bb7356fd1dbf1e4f52c2d40791bf6534f
ARG MOVENET_SHA256=1ad4f8d6c2f776a9967db3993c9ca740bc350104f9d37c151dc183fc29a464ad
RUN "$OUTIS_PY/bin/pip" install --no-cache-dir --only-binary=:all: "onnxruntime==$ONNXRUNTIME_VERSION" \
    && mkdir -p /opt/outis-pose \
    && curl -fsSL -o /opt/outis-pose/movenet-singlepose-lightning.onnx \
         "https://huggingface.co/Xenova/movenet-singlepose-lightning/resolve/$MOVENET_REV/onnx/model.onnx" \
    && echo "$MOVENET_SHA256  /opt/outis-pose/movenet-singlepose-lightning.onnx" | sha256sum -c - \
    && printf 'MoveNet SinglePose Lightning, Google, Apache License 2.0\nONNX export: https://huggingface.co/Xenova/movenet-singlepose-lightning (revision %s)\nhttps://www.apache.org/licenses/LICENSE-2.0\n' "$MOVENET_REV" > /opt/outis-pose/LICENSE.txt \
    && chmod -R a+rX /opt/outis-pose \
    && "$OUTIS_PY/bin/python3" -c 'import numpy, onnxruntime as ort; s = ort.InferenceSession("/opt/outis-pose/movenet-singlepose-lightning.onnx", providers=["CPUExecutionProvider"]); print(s.run(None, {s.get_inputs()[0].name: numpy.zeros((1, 192, 192, 3), dtype="int32")})[0].shape)'

# outis_anim (sprite sheets, Frames writer + frames.json, easing, colour scales) for draw_custom's
# python route. One copy in /opt/outis-anim; a .pth makes it importable from the baseline venv and
# from system python (package venvs use --system-site-packages). -I keeps .pth files.
COPY outis_anim.py /opt/outis-anim/outis_anim.py
RUN chmod 0644 /opt/outis-anim/outis_anim.py \
    && "$OUTIS_PY/bin/python3" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])' \
         | xargs -I{} sh -c 'echo /opt/outis-anim > "{}/outis-anim.pth"' \
    && /usr/bin/python3 -I -c 'import site; print(site.getsitepackages()[0])' \
         | xargs -I{} sh -c 'mkdir -p "{}" && echo /opt/outis-anim > "{}/outis-anim.pth"' \
    && "$OUTIS_PY/bin/python3" -I -c 'import outis_anim'

# Agent user: uid 1001, primary group
# outis-ws (1500), which the app container also joins (group_add). A base
# image user at uid 1001 is dropped first. Git writes packs 0444 whatever the umask:
# system-wide core.sharedRepository=group keeps every repo group-writable.
RUN (getent group 1500 >/dev/null || groupadd -g 1500 outis-ws) \
    && (getent passwd 1001 | cut -d: -f1 | xargs -r userdel -r 2>/dev/null || true) \
    && useradd -u 1001 -g 1500 --create-home --shell /bin/bash agent \
    && usermod -p '*' agent \
    && printf 'umask 0002\n' > /etc/profile.d/outis-umask.sh \
    && git config --system core.sharedRepository group

# Package user: owns the Python package venvs
# under /srv/outis-pyenv (its own volume); the agent only reads and runs them. Own group, not
# outis-ws. Useradd leaves the password "!" (locked); with UsePAM no, sshd refuses a locked account
# even with a valid key ("User agent not allowed because account is locked"). "*" = no password can
# match, key login allowed.
RUN groupadd -g 1002 pyadmin && useradd -u 1002 -g 1002 --create-home --shell /bin/bash pyadmin \
    && usermod -p '*' pyadmin \
    && mkdir -p /srv/outis-pyenv && chown pyadmin:pyadmin /srv/outis-pyenv && chmod 755 /srv/outis-pyenv

# Proxy for interactive logins and tools that read the profile; pip, npm, git
# and curl honour it. npm globals go to the persistent home. (The old image's
# PIP_USER=1 / PIP_BREAK_SYSTEM_PACKAGES=1 are gone: python3 is now the
# /opt/outis-py venv, where --user installs fail; packages go through the
# Python packages venvs.)
RUN printf '%s\n' \
      'export PATH="$HOME/.local/bin:$PATH"' \
      'export NPM_CONFIG_PREFIX="$HOME/.local"' \
      "export http_proxy=$EGRESS_PROXY https_proxy=$EGRESS_PROXY" \
      'export HTTP_PROXY=$http_proxy HTTPS_PROXY=$https_proxy no_proxy=localhost,127.0.0.1 NO_PROXY=localhost,127.0.0.1' \
      'export GIT_TERMINAL_PROMPT=0' \
      '[ -r /run/outis-sandbox.env ] && . /run/outis-sandbox.env' \
      > /etc/profile.d/agent.sh
ENV http_proxy=$EGRESS_PROXY https_proxy=$EGRESS_PROXY HTTP_PROXY=$EGRESS_PROXY HTTPS_PROXY=$EGRESS_PROXY \
    no_proxy=localhost,127.0.0.1 NO_PROXY=localhost,127.0.0.1 GIT_TERMINAL_PROMPT=0

# Git with the user's Forgejo through the egress proxy (stack env FORGEJO_URL: the proxy allows its
# host and port; the entrypoint writes it as OUTIS_FORGE_URL to /run/outis-sandbox.env, which the
# profile above reads). outis-forgejo-setup writes a URL-scoped credential helper to ~/.gitconfig;
# outis-git-token answers it from $FORGEJO_TOKEN, a Vault value bound to one command. No token is stored anywhere in the sandbox. A git without the bound token
# fails at once (GIT_TERMINAL_PROMPT=0) instead of waiting. An http:// FORGEJO_URL (a forge on this
# host over docker0) goes through the same proxy: git (libcurl) reads the lower-case http_proxy set
# above for http URLs.
COPY outis-git-token outis-forgejo-setup /usr/local/bin/

# Pip shim (docker/sandbox/outis-pip-shim): for the agent user `pip install` / download / wheel print
# a pointer to install_packages. After every pip use above; venv pips are linked by the app.
COPY outis-pip-shim /usr/local/bin/outis-pip-shim
RUN chmod 0755 /usr/local/bin/outis-pip-shim \
    && for f in "$OUTIS_PY"/bin/pip "$OUTIS_PY"/bin/pip3 "$OUTIS_PY"/bin/pip3.* /usr/bin/pip /usr/bin/pip3; do \
         if [ -e "$f" ]; then ln -sf /usr/local/bin/outis-pip-shim "$f"; fi; done \
    && "$OUTIS_PY/bin/pip" --version >/dev/null

COPY sshd_config /etc/ssh/sshd_config
COPY outis-ws-fix /usr/local/bin/outis-ws-fix
COPY entrypoint.sh /usr/local/bin/outis-sandbox-entrypoint
COPY setup.sh /usr/local/bin/outis-sandbox-setup
RUN chmod 0755 /usr/local/bin/outis-ws-fix /usr/local/bin/outis-sandbox-entrypoint \
      /usr/local/bin/outis-sandbox-setup \
      /usr/local/bin/outis-git-token /usr/local/bin/outis-forgejo-setup \
    && rm -f /etc/ssh/ssh_host_*_key /etc/ssh/ssh_host_*_key.pub \
    && mkdir -p /etc/ssh/keys

WORKDIR /workspace
EXPOSE 2222
ENTRYPOINT ["/usr/local/bin/outis-sandbox-entrypoint"]
