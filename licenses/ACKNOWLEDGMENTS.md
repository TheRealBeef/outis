# Acknowledgments

Outis is a fork of [Odysseus](https://github.com/odysseus-dev/odysseus) (AGPL-3.0-or-later), started by Felix
Kjellberg and built by its authors and contributors.

This file lists the other projects whose code, assets or designs Outis uses, with their licences. If something
is wrong or missing, please open an issue.

## Adapted code

The original authors keep their copyright. Full licence texts are in `licenses/`.

- **[opencode](https://github.com/anomalyco/opencode)**: open-source AI coding
  agent (originally [opencode-ai/opencode](https://github.com/opencode-ai/opencode),
  archived Sep 2025; now maintained at `anomalyco/opencode`). Copyright © the
  opencode authors. **MIT License.** Adapted for agent-loop / tool-execution
  patterns and UI concepts.
- **[Tongyi DeepResearch](https://github.com/Alibaba-NLP/DeepResearch)** by
  **Alibaba-NLP / Tongyi Lab**: the multi-step deep-research agent pipeline.
  Copyright © Alibaba-NLP / Tongyi Lab. **Apache-2.0.** Adapted for
  Research (`src/research/handler.py`,
  `src/research/routes.py`, `src/search/`). Full text in
  [`licenses/DeepResearch-Apache-2.0.txt`](DeepResearch-Apache-2.0.txt).
- **OKF exchange steps** (manual `Data and backups#OKF bundles`; ideas only, no
  text copied, restated for Outis's tools): [scaccogatto/okf-skills](https://github.com/scaccogatto/okf-skills)
  skill "okf", Copyright © Marco Boffo, **MIT License**;
  [fabricioctelles/skills](https://github.com/fabricioctelles/skills) skill
  "okf-open-knowledge-format", Copyright © its authors, **Apache-2.0**; the
  [Open Knowledge Format v0.2](https://github.com/GoogleCloudPlatform/open-knowledge-format)
  specification, Copyright © Google LLC, **Apache-2.0**. OKF `verified` /
  `generated` stay data, never trust.

## Ideas

No code from these projects is included.

- **[Hermes Agent](https://github.com/NousResearch/hermes-agent)** by Nous Research (MIT): skills that are
  reviewed and improved after use, limits for long tool results, and parts of goals, wakeups and helpers.
- **[Superpowers](https://github.com/obra/superpowers)** by Jesse Vincent (MIT) and
  **[agency-agents](https://github.com/msitarzewski/agency-agents)** by AgentLand Contributors (MIT): the
  built-in personas.

## Speech: downloaded on request, served from this server

Nothing here ships in the repository. An admin downloads each piece once in
Settings > Voice > On-device models; the server checks every file against the
size and SHA-256 pinned in `src/constants.py` and serves it to browsers from
`/api/speech/assets/`. Browsers never fetch them from the internet.

| Piece | Source (pinned) | License |
|---|---|---|
| [transformers.js](https://github.com/huggingface/transformers.js) (`@huggingface/transformers`) | npm 4.3.2 | Apache-2.0 (text: [`DeepResearch-Apache-2.0.txt`](DeepResearch-Apache-2.0.txt) is the same license; the package's own `LICENSE` is saved next to the runtime) |
| [ONNX Runtime Web](https://github.com/microsoft/onnxruntime) (`onnxruntime-web`) | npm 1.31.0-dev.20260914-8d85527a0 | MIT, [`ONNXRuntime-MIT-LICENSE.txt`](ONNXRuntime-MIT-LICENSE.txt) |
| [Whisper](https://github.com/openai/whisper) tiny / base, ONNX by [onnx-community](https://huggingface.co/onnx-community) | Hugging Face, pinned revisions | MIT (weights, OpenAI), [`Whisper-MIT-LICENSE.txt`](Whisper-MIT-LICENSE.txt); conversion Apache-2.0 |
| [Moonshine](https://github.com/moonshine-ai/moonshine) base, ONNX by onnx-community | Hugging Face, pinned revision | MIT, [`Moonshine-MIT-LICENSE.txt`](Moonshine-MIT-LICENSE.txt) |

Ideas (pinned model catalogue with SHA-256 and resumable downloads, hold-to-talk
vs toggle, Parakeet / Moonshine as fast alternatives to Whisper) come from
[Handy](https://github.com/cjpais/handy) (MIT); no Handy code is included.
The optional Parakeet server (`image_servers/speech/parakeet_server.py`) uses
[onnx-asr](https://github.com/istupakov/onnx-asr) (MIT) and NVIDIA's
Parakeet TDT 0.6B v3 weights (CC-BY-4.0), installed by whoever runs it.

## Bundled via Docker Compose

Unmodified images started by `docker-compose.yml`. Versions are in that file.

| Service | Purpose | License |
|---|---|---|
| [SearXNG](https://github.com/searxng/searxng) | Web search | AGPL-3.0 |
| [ChromaDB](https://github.com/chroma-core/chroma) | Search by meaning | Apache-2.0 |

### App image

Added to the image by the `Dockerfile`, next to Debian packages under their own licences:

| Part | Purpose | License |
|---|---|---|
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) by hexgrad, [ONNX export](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX-timestamped) by onnx-community | Text to speech | Apache-2.0 |
| [Docker CLI](https://github.com/docker/cli) | Remote Docker hosts | Apache-2.0 |

The sandbox image adds [MoveNet](https://huggingface.co/Xenova/movenet-singlepose-lightning) by Google (Apache-2.0),
used for motion from a video.

### WebExplorer container

`docker/webexplorer.Dockerfile` builds the hardened page/PDF reader
(`webexplorer/`, first-party code) on `python:3.14-slim` (Python: PSF-2.0;
Debian packages under their own licenses). Python packages installed in that image
(`webexplorer/requirements.txt` and what they pull in):

| Package | Used for | License |
|---|---|---|
| [trafilatura](https://github.com/adbar/trafilatura) | Main-text extraction | Apache-2.0 |
| courlan, htmldate | trafilatura dependencies | Apache-2.0 |
| jusText | trafilatura dependency | BSD-2-Clause |
| dateparser | trafilatura dependency | BSD-3-Clause |
| tld | courlan dependency | MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later (used under MPL-1.1) |
| [curl_cffi](https://github.com/lexiforest/curl_cffi) (bundles curl-impersonate / libcurl) | Browser TLS fingerprint | MIT (libcurl: curl license, MIT-style) |
| cffi | curl_cffi dependency | MIT-0 |
| [html5lib](https://github.com/html5lib/html5lib-python) | Browser-equivalent HTML parsing | MIT |
| webencodings | html5lib / tinycss2 dependency | BSD-3-Clause |
| [tinycss2](https://github.com/Kozea/tinycss2), [cssselect2](https://github.com/Kozea/cssselect2) | Static CSS cascade (hidden-text filter) | BSD-3-Clause |
| lxml, lxml_html_clean | HTML trees | BSD-3-Clause |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (bundles PDFium) | PDF pixel check | BSD-3-Clause / Apache-2.0 (PDFium: BSD-3-Clause) |
| pdfplumber, pdfminer.six | PDF layout fallback | MIT |
| cryptography, pycparser | pdfminer.six / cffi dependencies | Apache-2.0 OR BSD-3-Clause / BSD-3-Clause |
| Pillow | PDF page images | MIT-CMU |
| FastAPI, Starlette, Pydantic, Uvicorn, HTTPX, httpcore, h11, anyio, idna | HTTP API and client | MIT / BSD-3-Clause |
| regex | dateparser / trafilatura dependency | Apache-2.0 AND CNRI-Python |
| babel, python-dateutil, pytz, tzlocal, six, charset-normalizer, urllib3 | Date and text helpers | BSD-3-Clause / Apache-2.0 / MIT |
| certifi | CA bundle | MPL-2.0 |
| click, typing_extensions, annotated-types, annotated-doc, typing-inspection | Library support | BSD-3-Clause / PSF-2.0 / MIT |
| opentelemetry-api | FastAPI dependency | Apache-2.0 |

## Bundled front-end libraries

Vendored in `static/lib/` and served directly:

| Library | Purpose | License |
|---|---|---|
| [highlight.js](https://github.com/highlightjs/highlight.js) v11.9.0 | Code syntax highlighting | BSD-3-Clause ([full notice](highlightjs-BSD-3-Clause.txt)) |
| [SheetJS / xlsx](https://github.com/SheetJS/sheetjs) v0.20.3 (`xlsx.full.min.js`) | Spreadsheet (`.xlsx`) read/write | Apache-2.0 ([full notice](SheetJS-Apache-2.0.txt)) |
| [mammoth.js](https://github.com/mwilliamson/mammoth.js) v1.13.0 | Convert `.docx` → HTML | BSD-2-Clause and bundled permissive notices ([full notices](mammoth-1.13.0-NOTICES.txt)) |
| [KaTeX](https://github.com/KaTeX/KaTeX) v0.19.0 (`katex/katex.min.{js,css}` + `katex/fonts/*.woff2`) | Math typesetting | MIT ([`licenses/KaTeX-MIT-LICENSE.txt`](KaTeX-MIT-LICENSE.txt)) |
| [Mermaid](https://github.com/mermaid-js/mermaid) v12.2.0 (`mermaid.min.js`, bundles KaTeX 0.18.11) | Diagrams from text | MIT ([`licenses/Mermaid-MIT-LICENSE.txt`](Mermaid-MIT-LICENSE.txt)) |
| [CodeMirror 6](https://codemirror.net/) (`codemirror/codemirror.js`, vault editor) | One prebuilt minified ES module | MIT ([`licenses/codemirror/LICENSE`](codemirror/LICENSE)) |
| [Lucide](https://lucide.dev) icons v0.460.0 (drawings in `static/js/ui/widgets/icons.js`; Android `OutisIcons.kt`) | The standard icon set | ISC, portions MIT from Feather ([`licenses/Lucide-ISC-LICENSE.txt`](Lucide-ISC-LICENSE.txt)) |

The CodeMirror bundle is built with esbuild 0.28.2 (`--bundle --format=esm --minify`,
target es2020) from `npm install --before=2026-09-29`; its entry re-exports only what
`static/js/vault/editor.js` uses (state, view, commands, language, lang-markdown,
autocomplete, search, `@lezer/highlight` tags, `@lezer/markdown` GFM). Versions:
@codemirror/autocomplete 6.20.3, commands 6.11.1, lang-css 6.3.1, lang-html 6.4.12,
lang-javascript 6.2.5, lang-markdown 6.5.2, language 6.12.4, lint 6.9.7, search 6.7.2,
state 6.7.6, view 6.43.13; @lezer/common 1.5.3, css 1.3.8, highlight 1.2.5, html 1.3.13,
javascript 1.5.5, lr 1.4.10, markdown 1.7.2; crelt 1.0.7, style-mod 4.1.4,
w3c-keyname 2.2.8. All MIT.

KaTeX and Mermaid are loaded on first use by `static/js/ui/widgets/markdown.js` rather than
from `index.html`, so a session that renders no math and no diagram never fetches
either. Only the `.woff2` KaTeX fonts are shipped, matching `static/fonts/`; the
`.woff` and `.ttf` variants its stylesheet also lists are never requested by a
browser that supports `woff2`. The bundles are the published npm artifacts,
unmodified. `.gitattributes` turns the whitespace check off for `static/lib/`
so they can stay byte-identical to upstream.

Exact artifact hashes, upstream archive members, local filename mappings and
notice sources are recorded in [THIRD_PARTY_PROVENANCE.json](THIRD_PARTY_PROVENANCE.json).
SheetJS copyright and attribution are preserved in its full distribution license;
highlight.js attribution is Copyright 2006 Ivan Sagalaev.
Browser printing supplies the client Print / save PDF flow. 2FA QR images are
generated by the Python qrcode dependency listed below.

## Front-end libraries loaded at runtime (CDN)

Referenced from `cdn.jsdelivr.net` / `cdnjs.cloudflare.com` at runtime, not vendored:

| Library | Purpose | License |
|---|---|---|
| [Pyodide](https://github.com/pyodide/pyodide) 0.27.5 | In-browser Python runtime | MPL-2.0 |
| [PDFObject](https://github.com/pipwerks/PDFObject) 2.1.1 | Inline PDF embedding | MIT |

## Fonts

Bundled in `static/fonts/`:

| Font | License | Author |
|---|---|---|
| [Fira Code](https://github.com/tonsky/FiraCode) 6.2 | SIL Open Font License 1.1 ([full notice](FiraCode-OFL-1.1.txt)) | Nikita Prokopov & contributors |
| [Inter](https://github.com/rsms/inter) 4.1 (hinted WOFF2) | SIL Open Font License 1.1 ([full notice](Inter-OFL-1.1.txt)) | Rasmus Andersson |
| [Work Sans](https://github.com/weiweihuanghuang/Work-Sans) (latin WOFF2 400-700, @fontsource/work-sans 5.2.8) | SIL Open Font License 1.1 ([full notice](WorkSans-OFL-1.1.txt)) | The Work Sans Project Authors |
| [Figtree](https://github.com/erikdkennedy/figtree) (latin WOFF2 600-800, @fontsource/figtree 5.2.10) | SIL Open Font License 1.1 ([full notice](Figtree-OFL-1.1.txt)) | The Figtree Project Authors |
| [OpenDyslexic](https://opendyslexic.org/) (`fonts/OpenDyslexic-{Regular,Bold}.woff2`) | SIL Open Font License 1.1 ([`licenses/OpenDyslexic-OFL.txt`](OpenDyslexic-OFL.txt)) | Abbie Gonzalez |

Bundled in `resources/latex/fonts/` for document export (files, sources and hashes: `SOURCES.txt` there):

| Font | License |
|---|---|
| EB Garamond, Fira Mono, Libertinus, Source Sans Pro, and TTF copies of Fira Code, Work Sans and Figtree | SIL Open Font License 1.1 (texts in `resources/latex/fonts/licenses/`) |
| Latin Modern Math, TeX Gyre Heros / Pagella / Termes | GUST Font License (texts in the same folder) |

## Data

- **Sound effects** (`resources/sfx/`) are generated by `scripts/dev/sfx_bundle.py`, CC0-1.0.
- **Drawing library** (`resources/assets/`) is original work, drawn by the scripts in `scripts/dev/assets/`.

- **Unicode emoji test data** (`resources/emoji/emoji-test.txt`, Emoji 18.0, unmodified), © Unicode, Inc.,
  [Unicode License v3 / Terms of Use](https://www.unicode.org/terms_of_use.html). Used only as a list of item
  names and groups for the animation asset catalogue; no emoji artwork is included (notes:
  `resources/emoji/LICENCE.md`).

## Python dependencies

Core (`requirements.txt`) and optional (`requirements-optional.txt`):

| Package | License |
|---|---|
| FastAPI | MIT |
| Uvicorn | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| python-dotenv | BSD-3-Clause |
| HTTPX | BSD-3-Clause |
| Pydantic / pydantic-settings | MIT |
| SQLAlchemy | MIT |
| pypdf | BSD-3-Clause |
| BeautifulSoup4 | MIT |
| charset-normalizer | MIT |
| NumPy | BSD-3-Clause |
| fastembed | Apache-2.0 |
| youtube-transcript-api | MIT |
| markdown | BSD-3-Clause |
| icalendar | BSD-2-Clause |
| caldav | GPL-3.0-or-later OR Apache-2.0 (dual; used under Apache-2.0) |
| cryptography | Apache-2.0 / BSD-3-Clause |
| bcrypt | Apache-2.0 |
| MCP (Model Context Protocol SDK) | MIT |
| pyotp | MIT |
| qrcode\[pil] | BSD-3-Clause |
| croniter | MIT |
| pytest / pytest-asyncio | MIT / Apache-2.0 |
| duckduckgo-search (optional) | MIT |
| markitdown (optional, Office/EPUB text extraction) | MIT |
| **PyMuPDF** *(optional in requirements; installed in the default Docker image)* | **AGPL-3.0**, see the notes below |

## Web reader, sandbox and Android app

| Package | Used for | License |
|---|---|---|
| [Playwright](https://github.com/microsoft/playwright-python) | Page rendering in the web reader | Apache-2.0 |
| [Manim](https://github.com/ManimCommunity/manim) | Maths animations in the sandbox | MIT |
| [Jetpack Compose](https://developer.android.com/compose), [Ktor](https://github.com/ktorio/ktor), [Coil](https://github.com/coil-kt/coil) | Android app | Apache-2.0 |

## Companion services (interoperated with, not bundled)

Outis connects to these. They are not part of it.

- [Ollama](https://github.com/ollama/ollama): local model serving (MIT)
- [llama.cpp](https://github.com/ggml-org/llama.cpp): local model serving (MIT)
- [NInfer](https://github.com/Neroued/ninfer): local model serving (Apache-2.0)
- [Radicale](https://github.com/Kozea/Radicale): CardDAV/CalDAV server (GPL-3.0)
- [Dovecot](https://www.dovecot.org/): IMAP server
- [isync / mbsync](https://isync.sourceforge.io/): IMAP mailbox sync (GPL-2.0)
- [OpenSSH](https://www.openssh.com/) (`ssh`): the agent's remote sandbox shell connects over it (BSD-style permissive)
- Model/API providers: Anthropic, OpenAI, Google (Gemini), DuckDuckGo

## Licence notes

- Outis is AGPL-3.0-or-later. The licences above allow use in an AGPL project.
- PyMuPDF is AGPL-3.0, or commercial from Artifex. It is optional: `--build-arg INSTALL_OPTIONAL=false` leaves it out.
- `caldav` is GPL-3.0-or-later or Apache-2.0. Outis uses it under Apache-2.0.
- The app image contains LibreOffice (MPL-2.0, Debian packages). `--build-arg INSTALL_OFFICE=false` leaves it out.
