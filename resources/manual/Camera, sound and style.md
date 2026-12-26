---
area: cutout_studio
title: Camera, sound and style
summary: "Camera moves and parallax, beats and sound effects, hand-drawn and film finishes for animations, rigs cut from a picture and motion taken from a video."
---
# Camera, sound and style

Camera moves and parallax, beats and sound effects, hand-drawn and film finishes for animations, rigs cut from a picture and motion taken from a video.

## What it is

- **Camera and staging**: any animation the agent draws (a scene or a cutout with characters) can have a camera. It can follow a character with a little lag and look ahead of it, frame one character wide, medium or close, frame two at once, look over one character's shoulder at another, and move or cut between those at set times. Layers further back move less than the front (parallax), titles can stay fixed on the screen, and cinema bars (letterbox) can slide in. The camera never shows past the edge of the drawing unless asked.
- **Sound sync**: a music file's beats are found (tempo, beats, the first beat of each bar) and become markers. Keyframes, character actions and video clips can start on a beat ("the fox pounces on beat 9") or on a named cue, and animation keys can snap to the nearest beat. The same markers are shared by the video timeline and the animations placed on it.
- **Sound effects**: a set of short effects that ships with Outis (whoosh, pop, thud, footsteps, paw patter, boing, chime, riser, drum hits and more; all public domain, CC0 1.0) plus the sounds you upload. An animation can list sounds at times; when it is placed on a video they become audio clips.
- **Effects**: one set of post-processing effects for the whole frame, a group or layer, or a single element (one character, one title): blurs (soft focus, motion blur from the real movement, zoom blur, tilt-shift, depth of field with focus pulls across depth layers), light (bloom, glow, chromatic aberration, lens flare, halation, light leaks, god rays, vignette), colour (grades such as golden, noir, teal and orange, sepia; curves, levels, hue / saturation, .cube LUTs, posterise), texture (film grain, paper, film, dust, scratches, flicker, sharpen, pixelate), drawing styles (line boil: a hand-drawn wobble redrawn a few times a second, cel shading, rim light, ink outline, drop shadow, warp) and screens (CRT, scan lines, glitch, letterbox). Every setting can change over time. Lettering stays crisp under line boil, ink, cel, rim and warp unless asked. They work on any animation, title card or cutout, as finish parts in a saved look, and on video clips; the agent can save a set of effects under a name (`Templates/Effects`) and reuse it.
- **Auto-rig**: a picture of one character (generated or uploaded, on a plain or transparent background) becomes a rig: joints with standard names (hips, chest, head, legs, tail, ...), the picture cut into parts along the bones, saved to your rig library, so every motion in the library plays on it.
- **Motion from video**: a short clip of a person walking, waving or jumping becomes a motion clip in your library (a small pose model in the sandbox reads the joints; nothing is downloaded at run time). It plays on any rig. Four-legged animals are best effort: the clip takes the animal's pace and bounce and uses the library walk, trot or gallop for the legs.

## Where in the UI

- Gallery: a picture's More actions (or its tile menu) > **Auto-rig…** opens the Auto-rig editor beside it.
- Video timeline window: **Detect beats** in the bar; the media column has **Media** and **Sounds** tabs; markers show on the time ruler.
- Animations themselves are made by the agent in the chat (`draw_custom`, `animate_puppets`); camera, sound and finish settings live in what it asks for.

## What you can do

### Rig a character from a picture

- In the Auto-rig editor the joints appear over the picture: light dots for the body, red for the near-side limbs, grey for the far side. Drag a dot to move a joint (arrow keys nudge it), change a joint's name in the list, remove one, or add a missing one (it appears in the middle; drag it into place).
- Kind (two legs, four legs, bird, plant, object) and which way the character faces are found from the picture; change them if they are wrong. Suggest again asks afresh.
- **Try a motion** plays a test walk (or gallop) on the rig these joints make, without saving. **Save rig** cuts the parts into one picture (saved to the Gallery with a check picture of the joints) and saves the rig under its name.
- Ask the agent to animate it by name, or pose it on a storyboard.

### Beats and sounds on the video timeline

- Put a music file on an audio track and press **Detect beats**: beats and bars appear as marks on the ruler. Dragging a clip or its edges now snaps onto a beat, a sound effect or a cue when it comes close.
- **Sounds** tab: find a sound by name or tag, play it, add it at the playhead or drag it onto the timeline. **Upload** adds your own (wav, mp3, ogg, flac, m4a); yours are marked and can be moved to Trash (Undo brings one back; the Trash window lists them too, under Wiki images, as "Sound in Templates/Sounds"). Your sounds are kept in your wiki's internal templates, so they move with backups.
- Sounds that an animation clip asks for land on a generated "Animation sounds" track and follow the animation when you move it.

### Ask the agent

- "Follow the fox with a slight lag, letterbox it" / "start wide on the rabbit, then a two-shot, then close on the fox".
- "Put the hills far back and the grass in front" (parallax).
- "Make it look hand-drawn on paper" / "give it a golden film look" / "ink outlines".
- "Blur the background and pull focus to the title" / "motion blur on the fox only" / "a soft glow on the logo" / "save that as Dreamy and use it on the next one".
- "Time the pounce to beat 9 of song.wav and add a whoosh".
- "Rig this picture" (a Gallery picture) / "make a walk from walk.mp4 and use it on my character".

![[Manual/Attachments/Camera, sound and style/effects-sheet.webp]]

*One effect each on the same short fox walk: no effect, ink, cel, line boil, paper, a warm grade, bloom, vignette, halation, posterise, CRT, film.*

## Agent tools

- `draw_custom` / `animate_puppets`: scene and cutout keys `camera`, `depth` / `layers`, `effects` (also on any element, group, layer or cutout character; `finish` is the same frame list), `audio`, `markers`, `snap`, `sounds`; `animate_puppets` actions `auto_rig`, `motion_from_video`; `save_effects` on any make tool, `find_visual` kind `effects` lists / shows / deletes / restores them. The agent starts with names (a framing, an effect name, a beat number) and adds numbers, keys or saved effect sets only when needed; `about=camera`, `about=sound`, `about=effects` (or one effect, e.g. `about=lens_flare`), `about=autorig`, `about=mocap` give it the details.
- `find_cuts`: actions `beats` (markers from a music clip) and `sfx` (the sound list); clip times may name a beat or a cue; video, image and animation clips take `effects` (the ones with a video filter: blur, motion blur, chromatic aberration, vignette, grain, sharpen, grade, curves, levels, hue / saturation, pixelate, posterise, ink, scan lines, letterbox, flicker, film; the others are named in a note).

## Settings

- None of their own. Animations follow the Visuals settings (font, theme, draft or final quality).

## Automations

- Works in automations like any visual tool or `edit_video` call; motion from video and decoding music other than WAV need the sandbox container.

## Tips & limits

- Motion from video works best side-on, with the whole body in frame and a steady camera; facing left is mirrored to face right. One person per clip.
- Auto-rig works best on one character against a plain or transparent background, seen from the side. A front view makes a puppet that walks side-on.
- Ink, cel shading and rim light find shapes against a flat background or a transparent render; over a gradient sky they follow strong colour edges only.
- Beat finding reads WAV in the app; other formats are decoded by ffmpeg in the sandbox.

## See also

- [[Manual/Visuals]]
- [[Manual/Video timeline]]
- [[Manual/Storyboard]]
- [[Manual/Media and gallery]]
