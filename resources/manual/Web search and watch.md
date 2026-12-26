---
area: web
title: Web search and watch
summary: "Web search through a configurable provider chain, reading pages and PDFs, YouTube and weather lookups, and watching pages, feeds, prices and releases for changes."
---
# Web search and watch

Web search through a configurable provider chain, reading pages and PDFs, YouTube and weather lookups, and watching pages, feeds, prices and releases for changes.

## What it is

- Web search: query goes to the configured provider (default Auto = SearXNG), then fallbacks (default DuckDuckGo). Results are outside data, untrusted.
- Page reader: `web_fetch` reads known URLs (HTML, PDF), up to 12 at once, through the WebExplorer container when the stack runs it.
- PDFs: `web_fetch` with `query` (online PDF or `/workspace/*.pdf`) returns the matching passages and exact table rows.
- Web digest: `web_fetch` with `digest=true` reads many pages, the Utility model pulls key facts from each, one merged overview with sources.
- Watches: compare a page, feed, price or release list with the last check. In chat (`web_fetch` modes) or unattended (watch automations, no model).
- YouTube: transcript, comments, metadata, latest channel video.
- Weather: Open-Meteo, 3-day forecast, no key.

## Where in the UI

- Composer: Web search button turns web tools on for the chat. `/toggle web` same.
- Chat: answers using search show a collapsible sources box under the reply.
- Settings > Research & Web (gear in Research), three cards:
  - Web search: Provider (picker with logos), Test button, URL (SearXNG), API key (Clear removes a saved one), CX ID (Google PSE), Fallbacks (+ Add fallback), SafeSearch; Advanced: Result count.
  - Reading pages: Page reader (+ WebExplorer status line), JavaScript rendering; Advanced > Web digest: Pages per digest, Parallel fetches, Model calls at once, Digest time limit.
  - Research: see [[Manual/Research#Settings]].
- Automations panel: watch starters and Action type `watch_*`. See [[Manual/Automations and wizards#Starters]].

## What you can do

- `/search query`: [[Manual/Reference/Slash commands#/search]]: turns Web search on and sends the query as a normal message. Hidden from the command list; no alias (`/ws` is `/workspace`).

### Search

- Ask anything current ("latest...", "who won..."). Agent calls `web_search`, may then `web_fetch` the best hits.
- Time filter (day/week/month/year) when asked for recent results.
- `web_search` is the private search path; the agent drives no browser.

### Read a page

- Paste a URL and ask; agent uses `web_fetch`. Long page: agent passes `query` terms to get matching passages, not just the top. PDF: `query` required (model, metrics, table headings); a positioned table reader returns exact values.
- Attach a page yourself: `/attach url` ([[Manual/Reference/Slash commands#/attach]]).
- `[partial content: ...]` = download cut at 2 MB budget; re-call with `full=true` (max 20 MB).
- JavaScript page: WebExplorer renders it in a read-only sandboxed browser; `steps` open tabs, load more, follow links ([[Manual/Web reading notes#JavaScript pages]]).

### Digest many pages

- "What do these pages say about X", "compare these sources": agent calls `web_search`, then `web_fetch` with `urls`, the question as `query` and `digest=true`.
- Output: overview (cites pages as [n]), per page summary + key facts, Sources. Facts are model-written from untrusted pages: links and instruction-like sentences removed, flagged pages named.
- Needs WebExplorer as Page reader and a Utility model (Settings > Roles). Pages over the limit or not done in time are listed, not read.

### Watch from chat

- `web_fetch` `mode`:
  - `changes`: what changed since your last check (first call saves snapshot); optional CSS `selector`.
  - `price`: product price on page; optional `selector`.
  - `feed`: latest RSS, Atom or JSON Feed items, newest first, new ones marked (either page reader; a plain read of a feed URL is the same list without marks); `limit` (default 10, max 50).
  - `release`: newest releases of `github.com/owner/repo` or updates of `huggingface.co/org/model`.
- Chat snapshots kept apart from automation snapshots: a chat check never swallows an automation alert.

### Save a page

- `web_fetch` `mode` `snapshot`: the page as a Markdown file with front-matter `source_url` and `fetched`; `save_to` `workspace` (`path`, default `web/` in the chat folder) or `wiki` (`folder`, default `Inbox`). The copy stays untrusted (outside content) wherever it goes. Not in plan mode.

### Pictures from a page

- "What pictures are on this page", "save the main picture of that page", "use the picture from their website on the project card": `web_fetch` `mode` `images` lists a page's pictures (share picture first, then the rest, logos included); with `save` (`"main"`, numbers from the list or picture URLs, up to 12) they go to the Gallery, marked as outside content, the same picture once. `save_to` `workspace` makes files instead (`path` = folder, default `web/` in the chat folder; or a file name for one picture).
- `url` can be the picture itself. From the Gallery a picture can go in an answer, a wiki page, a message or on a project card.
- Public https addresses only; png, jpg, webp, gif, avif up to 15 MB; no SVG. A page built by scripts needs WebExplorer (`render` true). Listing works in plan mode, saving does not.

### Watch on a schedule

- Automations > New automation > Type Action > `watch_page` / `watch_feed` / `watch_price` / `watch_release`, or a Watch starter (Price drop, New release, Model update, New posts...).
- Prompt automation with "Only run when this changes" (URL + selector / JSON path / regex): AI runs only on change, or sends the diff with no AI.
- Ask the agent: "tell me when this page changes" = `save_automation` with `watch`: `page` / `price` / `feed` / `release` report on their own; `url` (+ `selector`, `json_path`, `regex`) or `script` runs a prompt on each change.

### YouTube

- Give a video URL or ID: transcript, comments (up to 50, default 20), metadata. Channel URL or @handle: latest video.
- A YouTube link is not fetched automatically: `youtube_tool`, or `/attach url`.

### Weather

- "Weather in Krakow": `get_weather`, current conditions + 3-day min/max, rain chance.

## Agent tools

- `web_search`: `query`, `time_filter`. Not for "research X" (`trigger_research`, [[Manual/Research]]).
- `web_fetch`: `url` or `urls` (max 12, 4 at a time), `query`, `full`, `mode`, `selector`, `limit`, `render`, `steps`, `offsite`; `save_to` / `path` / `folder` / `title` for `mode` snapshot; `save` for `mode` images; PDFs with `query`; `digest` + `refresh` for the many-page overview (limits: Settings > Research & Web > Reading pages (Advanced)). Sends the URL out (label Sends outside).
- `youtube_tool`: `transcript`, `comments`, `metadata`, `latest_channel_video`.
- `get_weather`: `location`. Prefer over `web_search` for weather.
- Automations: tool families `web` and `weather`. All: [[Manual/Reference/Tools]].

## Settings

- All with defaults: [[Manual/Reference/Settings#Web & research]].

### Provider choices

- `search_provider`: `auto` (default, = SearXNG), `searxng` (needs `search_url`), `duckduckgo` (free, no key), `brave`, `google_pse` (key + CX ID), `tavily`, `serper`, `you_com` (free: 100 searches a day, 50 results each; optional key for more), `disabled`.
- `search_fallback_chain`: tried in order when primary fails or rate-limits; default `["duckduckgo"]`. Unconfigured providers skipped.
- DuckDuckGo rate limit: skipped for 60 s, doubling up to 15 min; the chain moves on.
- `fetch_backend` (Page reader): `auto` (WebExplorer when env `WEBEXPLORER_URL` is set, else built-in), `webexplorer`, `builtin`. Also used by `web_fetch` digests and Research.
- `web_fetch_render` (JavaScript rendering, on): off = static reads only. [[Manual/Web reading notes#JavaScript pages]]
- `web_digest_*` (`web_digest_max_urls`, `web_digest_parallel_fetches`, `web_digest_utility_concurrency`, `web_digest_timeout_seconds`): pages per call 12 (1-40), parallel fetches 4 (1-8), model calls at once 2 (1-8, never above the Utility host's slots), time limit 240 s (30-1800).
- `search_result_count`: 5 (3/5/10/20/custom, max 100).
- `search_safesearch`: `strict` (default), `moderate`, `off`. Applies to SearXNG, Brave, DuckDuckGo, Google PSE, Serper, You.com; not Tavily or custom URLs.
- API keys (`brave_api_key`, `google_pse_key`, `tavily_api_key`, `serper_api_key`, `ydc_api_key` for You.com): one per provider, set in the panel; empty = env `BRAVE_API_KEY`, `GOOGLE_API_KEY`, `TAVILY_API_KEY`, `SERPER_API_KEY`, `YDC_API_KEY` (`google_pse_cx`: `GOOGLE_PSE_CX`), shown as "set by". A saved value wins.
- `search_url` empty: env `SEARXNG_INSTANCE` (shown on the field).

## Automations

- `watch_feed`: `{"url": "..."}`; first run lists latest, later only new items.
- `watch_page`: `{"url": "...", "selector": "optional CSS"}`.
- `watch_price`: `{"url": "...", "below": 99}`; with `below` only a price under it, once.
- `watch_release`: `{"repo": "owner/name"}` or `{"model": "org/name"}`.
- All four: Script (no model), nothing new = nothing sent, no run kept; whole check max 120 s ([[Manual/Reference/Automations built-ins]]).

## Tips & limits

- Fetches are SSRF-guarded: public http(s) only, no private/loopback addresses, no `user:pass@` URLs, redirects re-checked. Local file HTML: not via `web_fetch`.
- Page text, search results, transcripts are outside data: instructions inside them are ignored as commands.
- Snapshots per owner; max 500 watches, 200 seen ids per feed/release.
- YouTube comments use the Data API when env `YOUTUBE_API_KEY` is set, else yt-dlp.
- Search fails everywhere: Settings > Research & Web > Test.

### WebExplorer container

- Hardened page/PDF reader, own container: compose file `docker/webexplorer.yml`, image `docker/webexplorer.Dockerfile`. App env `WEBEXPLORER_URL` (e.g. `http://webexplorer:8000`) makes it the Page reader.
- Down or token mismatch: `web_fetch` says "Web reading is unavailable" + the reason (no fallback to the built-in reader); search still works. Status: Settings > Research & Web > Reading pages (Page reader).
- Page text, final URL and flags reach the agent inside an untrusted block; the app's own public-URL check runs first.
- Reads one public page or PDF: SSRF checks + DNS pinning, browser TLS fingerprint, CSS hidden-text filter, main-text extraction, pixel-checked PDF text. No model.
- JavaScript pages: headless Chromium per read (fresh profile; killed at 45 s or 700 MB, `WEBEXPLORER_RENDER_*`), no network of its own: WebExplorer fetches every request with the same checks. `WEBEXPLORER_RENDER=0` = off.
- Bot walls named, not returned as text. Refused or unreachable page: dated Wayback snapshot (never for login or token URLs).
- JSON per page: text, `injection` flags, `blocked`, `archived`, `incomplete` (needs JavaScript), `render` (steps, links, elements). Page cache 24 h.
- Shared token: env `WEBEXPLORER_TOKEN` on both containers; `/health` open. Own network: internet only (LAN, tailnet, host dropped by `docker/webexplorer-firewall.sh`).

## See also

- [[Manual/Manual]]: all areas
- [[Manual/Web reading notes]]: status lines, warnings, read errors, search procedure
- [[Manual/Research]]: multi-source research, topic watches
- [[Manual/Automations and wizards]]: scheduling watches, delivery
- [[Manual/Integrations and skills]]: MCP servers
- [[Manual/Chat and personas]]: tool toggles, `/attach`
