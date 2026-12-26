import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { errorText } from '../ui/widgets/panelStates.js';
import { openWindow } from '../ui/window/registry.js';
import { mountChatCard, cardHead, changedText, svg } from '../storyboard/card.js';
import { place } from './place.js';

const API = '/api/video';

function _key(c) { return `video:${c.scope?.kind}:${c.scope?.id}:${c.video}`; }

function _query(c) {
  return c.scope?.kind === 'project' ? { project: c.scope.id, video: c.video } : { chat: c.scope?.id || c.session_id, video: c.video };
}

const _len = (t) => {
  const s = Math.max(0, Math.round(Number(t) || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

/** Tracks of an edit list in the card's sketch form. */
export function sketchTracks(spec) {
  const pl = place(spec);
  return { duration: pl.duration, tracks: pl.tracks.map(({ tr, clips }) => [tr.kind, clips.map(x => [x.start, x.dur])]) };
}

function _sketch(tracks, duration) {
  const total = Math.max(Number(duration) || 0, ...tracks.flatMap(([, cl]) => cl.map(([s, d]) => s + d)), 1);
  const rows = tracks.map(([kind, clips]) => `<span class="vt-mini-track" data-kind="${esc(kind)}">${clips.map(([s, d]) =>
    `<span class="vt-mini-clip" style="left:${(s / total) * 100}%;width:${Math.max(1.5, (d / total) * 100)}%"></span>`).join('')}</span>`).join('');
  return `<span class="vt-mini" aria-hidden="true">${rows}</span>`;
}

function _paint(card, c, latest) {
  const st = latest || null;
  const spec = st?.video?.spec;
  const sk = spec ? sketchTracks(spec) : { duration: c.duration, tracks: c.tracks || [] };
  const clips = spec ? (spec.tracks || []).reduce((n, t) => n + (t.clips || []).length, 0) : (c.clip_count || 0);
  const title = spec?.title || c.title || c.video;
  const version = st?.video?.hash || c.version || '';
  const newer = st && version && c.version && version !== c.version;
  const job = st?.job;
  const running = job && job.state === 'running';
  const prev = st?.preview;
  const w = c.width || 1920; const h = c.height || 1080;
  card.dataset.version = version;
  const poster = prev?.url
    ? `<button type="button" class="sb-card-thumb" data-vt-card-act="open" title="Open the timeline"><span class="sb-mini vt-card-poster" style="aspect-ratio:${w} / ${h}"><video src="${esc(prev.url)}#t=0.1" muted playsinline preload="metadata" aria-label="First frame of the latest render"></video></span><span class="sb-card-cap">${prev.final ? 'Final' : prev.stale ? 'Preview (older)' : 'Preview'}</span></button>`
    : '';
  let status = '';
  if (running) {
    status = `<div class="sb-card-note" role="status">${svg('loader-circle', 12)}<span>${job.phase === 'stage' ? 'Preparing the render…' : `${job.mode === 'final' ? 'Rendering' : 'Rendering preview'} ${Number(job.progress) || 0}%`}</span></div>`;
  } else if (job?.state === 'failed') {
    status = `<div class="sb-card-note" role="status">${svg('circle-x', 12)}<span>Render failed: ${esc(String(job.error || '').slice(0, 160))}</span></div>`;
  } else if (newer) {
    status = `<div class="sb-card-note" role="status">${svg('info', 12)}<span>Changed since the agent showed it (version ${esc(c.version)}); this is the latest.</span></div>`;
  }
  card.innerHTML = `
    ${cardHead('clapperboard', `Timeline: ${title}`, [`${clips} clip${clips === 1 ? '' : 's'}`, _len(sk.duration), changedText(st?.video?.updated_at || c.updated_at)], `Video ${c.video}`)}
    ${status}
    <div class="sb-card-strip vt-card-strip">${poster}<button type="button" class="sb-card-thumb vt-card-tracks" data-vt-card-act="open" title="Open the timeline">${_sketch(sk.tracks, sk.duration)}<span class="sb-card-cap">${(sk.tracks || []).length} track${(sk.tracks || []).length === 1 ? '' : 's'}</span></button></div>
    <div class="sb-card-actions">
      <button type="button" class="memory-toolbar-btn" data-vt-card-act="open" title="Open in the Video timeline window">${svg('maximize-2', 12)}<span>Open timeline</span></button>
      <button type="button" class="memory-toolbar-btn" data-vt-card-act="render"${running ? ' disabled' : ''} title="Small, fast render to check the cut">${svg('play', 12)}<span>Render preview</span></button>
      ${prev?.stale && !running ? '<span class="sb-card-hint">The preview is older than the edit list or its sources.</span>' : ''}
    </div>`;
}

/** Add (or replace) the card for `c` at the end of `root`. Returns the card element. */
export function renderVideoCard(root, c, { slot = null } = {}) {
  if (!root || !c || !c.video) { slot?.remove(); return null; }
  return mountChatCard(root, {
    key: _key(c), kind: 'video', area: 'video', scope: c.scope, fresh: c.fresh !== false, slot,
    paint: (card, latest) => _paint(card, c, latest),
    fetchLatest: async () => {
      const st = await apiJson(`${API}/state`, { query: _query(c) });
      return st?.video?.spec ? st : null;
    },
    onClick: async (e, card) => {
      const t = e.target.closest?.('[data-vt-card-act]');
      if (!t || t.disabled) return;
      const q = _query(c);
      if (t.dataset.vtCardAct === 'open') {
        openWindow('video', { chat: q.chat || '', project: q.project || '', video: c.video });
        return;
      }
      t.disabled = true;
      try {
        await apiJson(`${API}/render`, { method: 'POST', query: q, body: { mode: 'preview' } });
        window.uiModule?.showToast?.('Rendering a preview');
      } catch (err) {
        t.disabled = false;
        window.uiModule?.showError?.(errorText(err));
      }
      card._refresh?.();
    },
  });
}

export default { renderVideoCard, sketchTracks };
