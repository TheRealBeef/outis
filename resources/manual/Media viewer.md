---
area: media
title: Media viewer
summary: "Play, pause, replay, step frames, zoom and fullscreen any picture, animation or video, then mark a frame and point it out to the agent."
---
# Media viewer

Play, pause, replay, step frames, zoom and fullscreen any picture, animation or video, then mark a frame and point it out to the agent.

## Where in the UI

- A picture in chat: attachments (photos, videos) and the agent's images and animations.
- Library > Gallery > a photo > View (or double-click the picture).
- A picture, video or audio file Outis shows in its answer ("show me the photos in this folder"), and pictures a tool returned (open the tool card).
- Chat animation cards also carry Replay (from the start) beside play / pause.

## What you can do

- Several pictures or clips shown together open as one set: the arrow buttons, Page Up / Page Down or a swipe flip through it (Left / Right too on a picture).
- Every kind: zoom (+ / - / 0, wheel; drag to pan when zoomed), Fullscreen (F), close (Esc).
- Animations (SVG, GIF, animated WebP) and video: play / pause (Space), Replay, Loop, speed 0.25x to 2x, the position bar with time (and frame number for GIF / WebP), one frame back / forward (Left / Right; Shift = 1 s), Home / End. SVG and video step 1/30 s.
- Point out to the agent: pause on the moment, draw a box and / or an arrow, type a note, then Point out to the agent (or Enter in the note). The marked frame and a close-up of the box (or round the arrow tip) go in the message box as two pictures, with a "Pointed out" chip: a chat picture goes to that chat, a Gallery picture asks once which chat. Several points can go in one message.
- The agent reads one line per point: the item (its Gallery id, which its tools take), the time (and frame), the box / arrow in the file's own pixels, where that is in the frame (for example "upper right third, near the top edge") and your note, plus which picture is which (the close-up's area and zoom).
- On an SVG made here the line also names what is under the box, front-most first and as the visual names it (a character and its parts, scenery pieces, a speech bubble, a chart series or bar, a title line), and for a cutout animation the beats and camera key playing at that moment. Hidden parts (an expression not shown then) are left out.

## Tips & limits

- A browser that cannot decode frames (no ImageDecoder) plays and replays GIF / WebP only, and says so.
- An SVG's scripts never run in the viewer; it loads nothing from outside.
- Up to 8 chips per message (points count) and 8 pictures: near that limit a point sends the marked frame without its close-up, and its line says so.

## See also

- [[Manual/Media and gallery]]: Gallery, photos, image tools
- [[Manual/Storyboard]]: plan shots with the agent
