export const DEFAULT_SECONDS = 5;

/** Seconds a clip lasts on the timeline (mirrors src/video/spec.py clip_seconds; unknown = DEFAULT_SECONDS). */
export function clipSeconds(kind, c) {
  if (c.duration != null) return Number(c.duration);
  if (kind === 'video' || kind === 'audio') {
    if (kind === 'audio' && c.narration) return Math.max(1, c.narration.length / 15);
    if (c.out == null) return DEFAULT_SECONDS;
    return Math.max(0.04, (Number(c.out) - Number(c.in || 0)) / Number(c.speed || 1));
  }
  if (kind === 'animation') return Number(c.visual?.scene?.duration) || DEFAULT_SECONDS;
  return DEFAULT_SECONDS;
}

/** start / dur / end per clip (start defaults to the end of the clip before; crossfade overlaps it). */
export function place(spec) {
  let total = 0;
  const tracks = (spec?.tracks || []).map((tr) => {
    let cursor = 0;
    const clips = (tr.clips || []).map((c) => {
      const dur = clipSeconds(tr.kind, c);
      let start = c.start;
      if (start == null) {
        const t = c.transition || {};
        start = cursor - (t.type === 'crossfade' && cursor > 0 ? Number(t.duration || 0.5) : 0);
      }
      start = Math.max(0, Number(start));
      cursor = start + dur;
      total = Math.max(total, cursor);
      return { c, start, dur, end: start + dur };
    });
    return { tr, clips };
  });
  return { tracks, duration: Number(spec?.duration) || total };
}
