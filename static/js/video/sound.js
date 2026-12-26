import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';

const SNAP_PX = 8;
const KIND_LABEL = { beat: 'Beat', downbeat: 'Bar', onset: 'Hit', sfx: 'Sound', cue: 'Cue', viseme: 'Mouth' };
const _svg = (n, s = 12) => icon(n, { size: s });

/** Every marker on the timeline: saved ones + one per sound-effect clip (src sfx:<name>). */
export function markersOf(spec, placed) {
  const out = [...(spec?.markers || [])];
  for (const { tr, clips } of placed?.tracks || []) {
    if (tr.kind !== 'audio') continue;
    for (const { c, start } of clips) {
      if (String(c.src || '').startsWith('sfx:')) out.push({ t: start, kind: 'sfx', label: c.src.slice(4) });
    }
  }
  return out.sort((a, b) => a.t - b.t);
}

/** Ruler ticks for the markers (downbeats taller; sounds and cues labelled). */
export function markerTicks(markers, pps) {
  return markers.map(m => `<span class="vt-marker vt-marker-${esc(m.kind)}" style="left:${m.t * pps}px"
      title="${esc(KIND_LABEL[m.kind] || m.kind)}${m.label ? `: ${esc(m.label)}` : ''} at ${m.t.toFixed(2)} s"
      aria-hidden="true">${m.label && m.kind !== 'beat' ? `<span class="vt-marker-label">${esc(m.label)}</span>` : ''}</span>`).join('');
}

/** t -> the nearest marker within SNAP_PX on screen, else ``fallback(t)``. */
export function snap(t, markers, pps, fallback) {
  let best = null;
  let gap = SNAP_PX / pps;
  for (const m of markers) {
    const g = Math.abs(m.t - t);
    if (g <= gap) { best = m.t; gap = g; }
  }
  return best == null ? fallback(t) : Math.round(best * 1000) / 1000;
}

/** Beat markers of the selected music clip (or the first one) merged into the edit list. */
export async function detectBeats(tl) {
  const clips = (tl.spec?.tracks || []).filter(t => t.kind === 'audio' && !t.auto).flatMap(t => t.clips || []);
  const sel = clips.find(c => c.id === tl.sel && c.src && !String(c.src).startsWith('sfx:'));
  const music = sel || clips.find(c => c.src && !String(c.src).startsWith('sfx:'));
  if (!music) { window.uiModule?.showToast?.('Add a music clip to an audio track first'); return; }
  window.uiModule?.showToast?.('Finding the beats…');
  try {
    const out = await apiJson('/api/sound/beats', { method: 'POST', body: { ...tl.query, src: music.src, clip: music.id } });
    const pl = tl._placed();
    const at = pl.tracks.flatMap(t => t.clips).find(x => x.c.id === music.id);
    const shift = (at ? at.start : 0) - Number(music.in || 0);
    const fresh = out.markers.map(m => ({ ...m, t: Math.round((m.t + shift) * 1000) / 1000 })).filter(m => m.t >= 0);
    tl.spec.markers = [...(tl.spec.markers || []).filter(m => m.source !== music.id), ...fresh].sort((a, b) => a.t - b.t);
    tl._touch();
    window.uiModule?.showToast?.(`${Math.round(out.tempo)} beats a minute: ${fresh.length} beats marked. Clips snap to them.`);
  } catch (e) { window.uiModule?.showError?.(`No beats: ${errorText(e)}`); }
}

/** The Sounds list (media column tab). */
export class SoundsPane {
  constructor(tl, host) {
    this.tl = tl;
    this.host = host;
    this.rows = null;
    this.q = '';
    this.audio = null;
    host.addEventListener('click', (e) => this._click(e));
    host.addEventListener('input', (e) => { if (e.target.matches('.vt-sfx-q')) { this.q = e.target.value; this._list(); } });
    host.addEventListener('change', (e) => { if (e.target.matches('.vt-sfx-file')) this._upload(e.target); });
    host.addEventListener('dragstart', (e) => {
      const li = e.target.closest?.('.vt-sfx-item');
      if (!li) return;
      e.dataTransfer.setData('application/x-outis-video-sfx', li.dataset.sfx);
      e.dataTransfer.effectAllowed = 'copy';
    });
  }

  async load() {
    this.host.innerHTML = `<div class="vt-sfx-bar"><input type="search" class="settings-input vt-sfx-q" placeholder="Find a sound" aria-label="Find a sound" value="${esc(this.q)}">
        <label class="memory-toolbar-btn vt-sfx-up" title="Add your own sound (wav, mp3, ogg, flac, m4a)">${_svg('upload')}<span>Upload</span>
          <input type="file" class="vt-sfx-file" accept="audio/*" hidden></label></div>
      <ul class="vt-sfx-list">${'<li>' + loadingHtml('Loading sounds…') + '</li>'}</ul>`;
    try {
      this.rows = (await apiJson('/api/sfx')).sounds || [];
      this._list();
    } catch (e) {
      this.host.querySelector('.vt-sfx-list').innerHTML = `<li>${errorHtml(`No sounds: ${errorText(e)}`)}</li>`;
    }
  }

  _list() {
    const ul = this.host.querySelector('.vt-sfx-list');
    if (!ul || !this.rows) return;
    const q = this.q.trim().toLowerCase();
    const rows = this.rows.filter(r => !q || r.name.includes(q) || r.label.toLowerCase().includes(q) || (r.tags || []).some(t => t.includes(q)));
    ul.innerHTML = rows.length ? rows.map(r => `<li class="vt-sfx-item" draggable="true" data-sfx="${esc(r.name)}" title="Drag onto an audio track, or Add at the playhead">
        <button type="button" class="todo-icon-btn" data-sfx-act="play" aria-label="Play ${esc(r.label)}" title="Play">${_svg('play')}</button>
        <span class="vt-bin-name">${esc(r.label)}</span>${r.source === 'mine' ? '<span class="vt-bin-from">Yours</span>' : ''}
        ${r.source === 'mine' ? `<button type="button" class="todo-icon-btn" data-sfx-act="trash" aria-label="Move ${esc(r.label)} to Trash" title="Move to Trash">${_svg('trash')}</button>` : ''}
        <button type="button" class="todo-icon-btn" data-sfx-act="add" aria-label="Add ${esc(r.label)} at the playhead" title="Add at the playhead">${_svg('plus')}</button></li>`).join('')
      : emptyHtml({ li: true, text: 'No sound matches.', compact: true });
  }

  /** A sound-effect clip at ``t`` (default the playhead) on the first audio track (made when missing). */
  add(name, t = null) {
    const tl = this.tl;
    let tr = tl.spec.tracks.find(x => x.kind === 'audio' && !x.auto && x.name === 'Sounds');
    if (!tr) { tr = { kind: 'audio', name: 'Sounds', clips: [] }; tl.spec.tracks.push(tr); }
    const start = Math.max(0, Math.round((t ?? tl.playhead) * 100) / 100);
    const clip = { id: tl._newId(), src: `sfx:${name}`, start };
    const row = (this.rows || []).find(r => r.name === name);
    if (row?.seconds) clip.out = row.seconds;
    tr.clips.push(clip);
    tl.sel = clip.id;
    tl._touch();
    tl._renderInspector();
  }

  async _click(e) {
    const btn = e.target.closest('[data-sfx-act]');
    const li = e.target.closest('.vt-sfx-item');
    if (!btn || !li) return;
    const name = li.dataset.sfx;
    const act = btn.dataset.sfxAct;
    if (act === 'play') {
      try { this.audio?.pause(); } catch (_) { /* none */ }
      this.audio = new Audio(`/api/sfx/${encodeURIComponent(name)}/file`);
      this.audio.play().catch(() => {});
      return;
    }
    if (act === 'add') { this.add(name); return; }
    if (act === 'trash') {
      try {
        await apiJson(`/api/sfx/${encodeURIComponent(name)}`, { method: 'DELETE' });
        window.uiModule?.undoToastFor?.('Sound moved to Trash', async () => {
          await apiJson(`/api/sfx/${encodeURIComponent(name)}/restore`, { method: 'POST', body: {} });
          this.load();
        });
        this.load();
      } catch (err) { window.uiModule?.showError?.(errorText(err)); }
    }
  }

  async _upload(input) {
    const file = input.files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    form.append('name', file.name.replace(/\.[a-z0-9]+$/i, ''));
    try {
      const res = await fetch('/api/sfx', { method: 'POST', body: form, credentials: 'same-origin' });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) throw Object.assign(new Error(out.detail || res.statusText), { status: res.status });
      window.uiModule?.showToast?.(`Sound added: ${out.name}`);
      this.load();
    } catch (err) { window.uiModule?.showError?.(`Not added: ${errorText(err)}`); }
    input.value = '';
  }
}

export default { markersOf, markerTicks, snap, detectBeats, SoundsPane };
