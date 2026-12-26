---
area: media
title: Media and gallery
summary: "Image generation and editing, the Gallery (photos, albums, tags) in the Library, Studio (Create, image editor, Animation library, AI tagging), vision for photos in chat, read-aloud and voice input, media inspection and transcription."
---
# Media and gallery

Image generation and editing, the Gallery (photos, albums, tags) in the Library, Studio (Create, image editor, Animation library, AI tagging), vision for photos in chat, read-aloud and voice input, media inspection and transcription.

## What it is

- Gallery: every image and video the app keeps (uploads, Create results, generated / edited / chat images, charts and animations from the visual tools). Albums, favourites, tags, AI tags. Each is a file in the wiki media folder (`vault_media_folder`, default `Attachments/`), in its album's folder (`Attachments/<album>`; built-ins too: `Attachments/Generated`, `Animations`, `Uploads`, `Chat images`, ...); a wiki page using one gets its own copy, shown once in the Gallery. Deleting a chat keeps its images.
- Image generation: `generate_image` through an OpenAI-compatible images API (`gpt-image-*`, `dall-e-3`). Off by default; result saved to Gallery with its prompt.
- Vision: photos you attach in chat go to a vision-capable model. Same model does AI tagging.
- Text to speech (TTS): read answers aloud ([[#Read aloud]]).
- Speech to text (STT): composer mic; transcript lands in the message box.
- Media tools: agent inspects images, SVG, video, PDF pages; transcribes audio/video with local Whisper.

## Where in the UI

- Gallery (photos and albums): the Library window's Gallery tab; `/open gallery` opens the Library on it. Opens on Albums. Tabs: Albums, All images; the Studio button beside them opens Studio. Arrow keys move between tabs. Escape closes an open photo or leaves Select first, then the window.
- Studio (making things): its stripe icon (the gallery icon), `/open studio`, shortcut `open_studio` (unbound by default). Tabs: Create ([[Manual/Studio create]]), Edit (image editor), Animation library, AI tagging; header gear opens Settings > Roles (Image row, Visuals). Chat visual cards have Open in Studio (their form); photos Open in gallery.
- Settings > Roles: Vision row ([[#Photos in chat (vision)]]), Image row (host + model, On, Quality, Find objects, Masks). Settings > Voice: Text to Speech, Speech to Text.
- Settings > Agent Tools > Tools card, Media group: media tool switches (gear opens the tool's settings: Roles or Voice).
- Chat: "Read aloud" on each answer (Pause / Resume, Stop beside it; the sentence being read is highlighted). Mic ([[#Voice input]]): a state line above the box (listening + level + partial text, model loading %, transcribing, errors, where the audio goes). + > TTS Mode reads each new answer as it arrives.

## What you can do

- Shortcuts ([[Manual/Reference/Shortcuts]]): `tts`, `open_studio`.

### Browse photos

- All images tab: the one-offs: images no wiki page links or embeds (those are in the Wiki album). Wiki images chip (with the hidden count) shows them here too; kept per browser.
- Animated images (animated WebP / GIF / APNG): the tile shows the first frame and an Animated badge; hover plays it, the play button plays / stops it (phone: tap the button; tap elsewhere opens it).
- Search box (photos, tags), album chips, All / Favourites (heart) / Wiki images chips, source filter (All sources), order (Random order, Newest first, Oldest first), Clear all (filters), Load more.
- Upload: button or drag and drop images and videos (mp4, mov, webm, mkv, m4v). Dropped folder = new album (some file managers can't drop folders: use the Albums tab upload).
- Tile right-click (phone long-press = select): Open, Open chat / Discuss in chat, Favourite, Download, Edit / Edit with agent / Edit pixels (charts, cards), Insert into wiki page... ([[Manual/Wiki#Gallery images]]), Move to album…, Remove from album (in your album), Move earlier / Move later (hand order), Set as album cover (in an album), Select, Delete.
- Select mode: All, Actions (Favourite, Add tag..., Move to album…, Remove from album, Download (zip over 5), Delete), Delete, Cancel (Esc).
- Chat image right-click: Move to album… (a Gallery image).
- Changes from elsewhere (the agent, another tab or device: new, trashed, restored images) show without a reload.
- Delete: file to the wiki's Trash, Wiki images (toast Undo): [[Manual/Safety and approvals#Trash and Undo]]. Identical copies go too (one Trash entry each); the confirm lists them: Move all N copies to Trash, or Only this one. Copies a wiki page uses are kept (listed with their pages). An image a page uses is deleted only from the Wiki album, which names the pages first. Delete forever there also clears its chat bubbles.

### Photo detail

- Click tile. Buttons: View ([[Manual/Media viewer]]), Edit (image editor; chart or card: its form), Download, Favourite, Actions (the tile menu without Open / Download / Select, plus AI Tag / Clear AI tags), Rotate left / right, Previous / Next (arrow keys). Rotate and editor saves rewrite the wiki file in place.
- Inspector: Name (Enter saves), OCR Caption, Prompt (Copy, Reuse in chat), Date, Size, Source, Session (opens source chat), Camera, Location, AI Tags, Tags (type + Enter to add, x removes), Album select.
- Discuss in chat: new chat, photo attached, text pre-filled (photo from a chat: Open chat).

### Albums

- Albums tab (the first view): All images card (one-offs), then built-in albums, then yours, each with cover and count; search albums, Select (bulk delete, your albums), New album, Upload.
- Built-in albums (marked Built-in; follow the files, can't be changed; empty ones hidden): Wiki (images a wiki page links or embeds; follows moves and unlinks), Generated (visual-tool stills), Animations (animated images), Image model, Uploads, Chat images, Edited (`edit_image` results, photo editor Save copy).
- Your albums: an image is in one of your albums at a time; Move to album… moves it and its file to the album's folder, Remove from album takes it out (kept in the Gallery; file back to its built-in folder or `Attachments/`). Rename / Delete move files too. Images a wiki page uses show only under Wiki and never move. Sort into folders (tile) files older images once; safe to repeat. Album menu (right-click / long-press): Upload here, Rename, Delete. Cover: Set as album cover, else the first image. Order (kept per album): Newest, Oldest, By name, Hand order (drag tiles or Move earlier / later).

### Image editor

- Studio > Edit tab ("Image Editor", alpha): New canvas..., Browse gallery (opens Library > Gallery), Pick template, Saved projects (search, grid/list, multi-select, delete). A photo's Edit opens it here.
- Layers, brush, selection, crop, text and shape layers, filters and adjustments, history, export.
- Move: a grabbed selected layer turns active; all unlocked selected layers drag. Position-locked layer stays put, even when grabbed (others still move).
- Phone: Transform panel's minimise button (Enter / Space too) folds it to a small top-right handle off the canvas; kept until the tab closes.
- AI tools (server side): inpaint, mask/subject selection, remove background, harmonize, sharpen, denoise, local upscale, face enhance, style transfer. Saves a new gallery item.
- Tour of Studio: `/tour-studio` ([[Manual/Windows and navigation#Guided tours]]).

### AI tagging

- Studio > AI tagging tab: Tag All (untagged photos, the album open in Library > Gallery if any; Cancel while running), Clear AI tags (all photos). Your own tags kept. Needs a vision model.

### Animation library

- Studio > Animation library: every reusable animation item (rigs, motion clips, expressions, faces, looks, templates, card methods, effect stacks, storyboards, edit lists, sounds) with previews, folders, tags and collections; a click opens the item window (live preview, motions, settings, how it is drawn, Use, Send to chat): [[Manual/Animation library]].

### Generate and edit images in chat

- Settings > Roles > Image: turn On, pick host + model (empty = find by name: `gpt-image-1.5`, `gpt-image-1`, `dall-e-3`, then an image server) and Quality (Low / Medium / High).
- Ask "draw ...": agent calls `generate_image`; image shown in chat, stored as WebP in the wiki media folder and the Gallery (chat still shows it after a wiki move or rename).
- Follow-ups ("make the sky red", "upscale", "remove background"): `edit_image` on the last image.

### Photos in chat (vision)

- Attach photo (+ > Attach files, paste, drop): sent as uploaded by default (Photo size Original); shrunk only when the model host's Vision tokens per image needs it (Model settings, the model's Server block; one token per 32x32 px + 2). With a fixed Photo size, a bigger photo's chip has a "1600" / "Full" toggle; Full sends the original once.
- Settings > Roles > Vision: On (default), host + model, Photo size (Original, default; or 2048 / 1600 / 1280 / 1024 / 768 px), Shrink on reject (retry at 1024, 768, 512 px), Images per look (1) and Video frames (3) per `inspect_media` call.

### Where speech runs

- Settings > Voice > Where speech runs (every user): Speech to text and Text to speech each Auto / On this device / On the server; Microphone button Tap to start / Hold to talk; "Only on this device" keeps the choice in this browser. "Now:" shows the engine in use and any fallback.
- Audio never goes to a third party: on this device it stays there (in-browser Whisper / Moonshine; the OS's offline voices, network voices skipped); on the server it goes only to your Outis server or the host you picked. The browser's Web Speech recognizer is not used (Chrome sends it to Google).
- Auto: on-device STT when the browser has WebGPU or the model is already cached, else the server, else on-device on WebAssembly. TTS: the device's offline voice, else the server.

### On-device models

- Settings > Voice > On-device models (admin): Download the runtime once, then Whisper tiny / Whisper base / Moonshine base (English). The server fetches each file once (npm / Hugging Face, pinned version, size and SHA-256 checked) and serves it at `/api/speech/assets/`; browsers load it from there on first mic use and cache it.

### Read aloud

- Text to Speech card: switch (off by default; the only on/off), Server engine (None: devices speak / Kokoro-82M on this server / a host you added), Model (host: `tts-1`, `tts-1-hd`, `gpt-4o-mini-tts`), Voice (empty = engine default af_heart / alloy; Kokoro's list: first letter = language, `a` US, `b` UK, e.g. `bm_george`), Speed, Preview.
- Kokoro runs on the server's CPU (model in the image; a checkout: `scripts/ops/fetch_kokoro.py`). No Japanese or Chinese voices; a saved voice it lacks speaks af_heart and the card says why.
- Click Read aloud on an answer (old answers too), or Alt+Shift+T: plays the latest answer; click again = pause / resume; Stop ends it. A new answer in TTS Mode stops the one still reading.
- Reads the answer's text only (no code, maths markup, pictures, link addresses), sentence by sentence (400-character pieces). A sentence the engine cannot speak stops it with the reason; blocked autoplay says so.

### Voice input

- With STT on, empty composer send button = mic. Tap to record and tap to stop, or hold to talk. On-device engines show partial text while you speak; the model downloads on first use with a %.
- Speech to Text card: Server engine (None / faster-whisper on this server / a host you added, e.g. the optional Parakeet speech server (image_servers/speech)), Model, Language.
- Language: a Whisper code (`en`, `de` ...) or empty to detect; "English" is refused.
- No engine anywhere, or a failed transcription: the recording is attached as an audio file and the reason is shown (unreadable audio, engine not installed, host error ...). Silence gives "No speech heard".

## Agent tools

- `generate_image`: `prompt`, `model`, `size` (gpt-image: 1024x1024, 1024x1536, 1536x1024, auto; dall-e-3: 1024x1024, 1024x1792, 1792x1024), `quality` (low / medium / high / auto). Offered when Image Generation is on.
- `edit_image`: `prompt` (image + instructions to image model), `upscale` (`scale` 2 or 4), `rembg` (needs optional rembg package). Source kept; new copy saved.
- `manage_gallery`: `albums` (built-ins + yours, counts), `list` (an album's images, paged), `create`, `add` (moves the images into that album, out of any other) / `remove` (out of its album) (your albums only, `image_ids`; files follow), `trash` (`image_ids`, `copies` all / this; never an image a wiki page still links: edit the page first). Album changes need no approval.
- `find_visual` `action: "list"` (`query`, `kind`, `folder`, `tag`, `collection`) lists the Animation library by ref (`rig:Grey fox`, `rig:builtin/rounded/fox`, `storyboard:chat/<id>/<board>`); `action: "organise"` (`ref` | `refs`, `folder`, `tags` | `add_tags` / `remove_tags`, `collection` / `remove_collection`) files them. Listing needs no approval.
- `inspect_media`: Image, SVG (animated: frames of the file at `at` seconds or `at_beats` = a `draw_custom` / `animate_puppets` animation's beat moments, with its render report; `exports` / `crop` / a .png `output_path` save stills), video (4 timestamped frames by default, up to 8, `at` for exact times; clips and captioned stills where the app has ffmpeg, frames from the sandbox's otherwise), PDF pages (query-relevant or `page` / `pages`; a Library PDF as `doc:<id>`: [[Manual/Reference shelf]]).
- `transcribe_media`: Workspace audio/video, local Whisper (faster-whisper). `[START --> END] TEXT` segments; `start` / `end`, `language`, `model`, `output_path`.
- `text_to_speech`: `text` (plain, max 4000 chars), `deliver` chat / file, `voice`, `path`.
- `extract_text` (OCR): [[Manual/Files and shell]]. Visual tools (`make_graphic`, `draw_custom`, `animate_puppets`, `find_visual`): [[Manual/Visuals]]. All: [[Manual/Reference/Tools]].

## Settings

- `image_gen_enabled`, `image_endpoint_id`, `image_model`, `image_quality`, `vision_endpoint_id`, `vision_model`, `vision_enabled`, `vision_max_image_side`, `vision_resize_retry`, `vision_model_fallbacks` (fallback chain), `vision_evidence_images`, `vision_evidence_frames`, `image_grounding_model`, `image_mask_model`: [[Manual/Reference/Settings#Media]]
- `tts_enabled`, `tts_provider`, `tts_model`, `tts_voice`, `tts_speed`, `stt_enabled`, `stt_provider`, `stt_model`, `stt_language`, `stt_media_model` (transcribe_media's Whisper size; Voice > Speech to text (Advanced)), `tts_cache_max_mb` (500, 0 = no limit): [[Manual/Reference/Settings#Voice]]
- `tts_provider` / `stt_provider`: none (default), local (Kokoro-82M / faster-whisper), `endpoint:<id>`; removing its endpoint switches it off. The per-user engine choice is the `speech` preference, not a setting.
- `vault_media_folder` (default `Attachments`; Settings > Library & Wiki > Wiki upkeep (Advanced)): changing it moves saved media: [[Manual/Wiki structure#Media folder move]].
- Env: [[Manual/Reference/Env vars#Upload and media limits]].

## Automations

- No built-ins. Automation tool families: Images (`generate_image`, `edit_image`), Speech (`text_to_speech`, e.g. a voice briefing file), Charts and diagrams: [[Manual/Automations and wizards]].

## Tips & limits

- Image generation may cost money (paid API). Edit with `prompt` sends the image out.
- Generation timeout 300 s. No image model: tool says so; agent never substitutes SVG or code.
- `inspect_media` samples pixels; no search or event counting in video.
- `transcribe_media` is for speech; burned-in subtitles need `inspect_media`.
- TTS audio files kept 30 days, max 200 files / 200 MB per user.
- Videos up to 100 MB are kept in the wiki; images above 20 MB are left out of the Gallery index.
- Images decode in a worker (max 120 Mpx, 1.5 GB, 60 s). Bigger or broken: refused (Retry / Cancel; tools: an error).
- Delete whole gallery: Reset data (Settings > Data): [[Manual/Data and backups]].

## See also

- [[Manual/Visuals]]: charts and diagrams into the Gallery
- [[Manual/Wiki]]: images on wiki pages
- [[Manual/Files and shell]]: OCR, workspace files
- [[Manual/Manual]]: all areas
