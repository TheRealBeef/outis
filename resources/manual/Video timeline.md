---
area: video
title: Video timeline
summary: "Edit YouTube-style videos with the agent and on a simple timeline: clips, images, animations, titles, narration, music; rendered with ffmpeg in the sandbox, final into the Gallery."
---
# Video timeline

Edit YouTube-style videos with the agent and on a simple timeline: clips, images, animations, titles, narration, music; rendered with ffmpeg in the sandbox, final into the Gallery.

## What it is

- A video is an edit list: a JSON timeline of tracks (video, image, animation, text, audio) holding clips. The agent writes it with `edit_video` and renders it with `render_video`; you see and change the same list in the timeline window. Outis builds the ffmpeg command itself and runs it in the sandbox container; nobody writes shell for it.
- Each chat has its own videos. A chat in a project uses the project's videos instead: every chat of the project opens and edits the same timeline, so animations made in separate chats can be strung together.
- Output presets: YouTube 1080p at 30 or 60 fps, 4K 30 fps, Shorts (1080x1920). MP4 (H.264 / AAC) by default, WebM on request.
- Edit lists are files in the chat's or project's folder (`videos/<id>.json`), next to the latest preview render.
- No uploading: Outis renders the file; you post it yourself.

## Where in the UI

- Chat: when the agent makes, reads or changes an edit list, a timeline card shows in the chat at that turn: the latest preview's first frame (or a sketch of the tracks), clip count, length and last change. It follows later edits in place (one card per video, moving to the latest turn that changed it). Open timeline opens the Video timeline window; Render preview starts a preview render. The window is also in the Windows menu while the chat or its project has a video (`/open video`).
- Project page: a Video tab when the project has a video; More actions > New video starts one.
- Timeline window: video picker and New video, Render preview / Render final, zoom; the preview player; the Clip inspector; the Media list; the tracks with clips as blocks and a playhead.
- Running window: each render is a Video render row with its progress and Cancel.
- Library > Gallery > Videos album: every final render.

## What you can do

### Edit on the timeline

- Click a clip to select it; the inspector shows its start, length or trim in / out, speed, volume, position and size (X, Y, Width, Height in px of the 1920 x 1080 frame (1080 x 1920 for shorts), "NN%" or a word such as centre or right; Anchor = which point of the clip X, Y name), scale, rotation (degrees, clockwise), Z (order among overlapping clips of the same track), opacity, text and style, narration text and the transition into it. Changes save by themselves.
- Drag a clip to move it; drag its left or right edge to trim it. Arrow keys move a selected clip by 0.1 s (Shift: 1 s); Delete removes it.
- The plus on a Text track adds a title; on an Audio track, a narration line.
- Tracks are layers: a lower track in the list draws over the ones above it. Each track's layers button moves it up or down, hides its picture (sound still plays; the render leaves it out) or locks its clips against dragging, nudging and deleting.
- Click the time ruler to move the playhead (the preview player follows).

### Add media

- The Media list holds everything made in this chat or in any chat of the project (animations, visuals, videos, images from the Gallery) plus media files in the chat's or project's folder. Drag one onto a track, or tap its plus to add it to the end of its track.

### Render

- Render preview makes a small, fast version (480p) and shows it in the player. Render final makes the full-size file (it renders a preview first when the edit list changed since the last one) and puts it in the Gallery's Videos album with the edit list kept beside it.
- Rendering runs in the sandbox container. With no sandbox set up the window says so and keeps the edit list.

### When several chats edit one video

- Every save carries the version it started from. If another chat, the agent or another window saved in between, the window shows "This video changed elsewhere" with Load theirs or Keep mine; the agent gets the same refusal and reads the list again.

### Beats and sound effects

- Detect beats marks the music's beats on the ruler and clips snap to them; the Sounds tab holds the bundled effects and your own uploads. Details: [[Manual/Camera, sound and style]].

## Agent tools

- Video tools (ask the agent to make or edit a video; it requests them). `edit_video`: media (what this chat or project made), list, get / save / validate (the edit list and its version), open, help (with the video guides). `render_video`: render preview or final, status, cancel, thumbnail (a frame plus an optional title, into the Gallery), chapters (from title clips or the chapter list), draft (title and description text). `find_cuts`: probe (length, size, audio), scenes (cut points), silences (dead air), loudness, beats, sfx. Subtitles (SRT): `transcribe_media`. Nothing is uploaded.
- Clips: video (trim in / out, speed, crop, position and size, opacity, volume and volume over time), image (Ken Burns pan and zoom), animation (a visual tool call with its `tool` named, e.g. a `draw_custom` scene, or an animated visual from the Gallery, drawn on top), text (title, lower third, caption; theme fonts), audio (music or sound, narration spoken by the server voice with captions timed to it, music lowered under the voice). Transitions: cut, fade, crossfade, wipe.

## Settings

- Settings > Agent Tools > Long runs > Advanced: Video render time limit (minutes): a render still running after this is stopped.
- Narration uses Settings > Voice > Text to speech (a server engine); transcribe uses the Whisper model of transcribe_media.

## Automations

- An automation with the `edit_video` tool can save and render edit lists like a chat; renders still need the sandbox container.

## Tips & limits

- Limits: 60 minutes of timeline, 4K, 4 GB per file.
- A clip without out or length gets its length from the file at render time; the timeline shows 5 s until then.
- The video ends with its last picture clip (video, image, animation or text); music or sound that runs longer fades out there (over its own fade-out when you gave one). Set the video length to keep it running over a blank picture.
- A title card drawn over the picture (a see-through `title_card` on an upper track) holds about 2.5 s and then fades, unless you give it a duration. Narration captions move out of its way (to the top of the frame when it fills the bottom), and the render note says so.
- A crossfade needs the two clips to overlap by its length; leave the start out and the clip overlaps the one before by itself.
- Chapters: YouTube shows them from three entries, the first at 0:00.

## See also

- [[Manual/Visuals]] (animations and diagrams to put on the timeline)
- [[Manual/Media and gallery]]
- [[Manual/Projects]]
- [[Manual/Files and shell]] (the sandbox container)
