import { buildToolWindow, toolWindowFor } from '../ui/window/shell.js';
import { isWindowShown } from '../ui/window/toolWindowZOrder.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';
import { esc } from '../ui/widgets/escape.js';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { subscribe, touches } from '../ui/live.js';
import { debounce } from '../ui/widgets/timing.js';
import { clamp } from '../ui/widgets/placement.js';
import { markersOf, markerTicks, snap, detectBeats, SoundsPane } from './sound.js';
import { clipSeconds, place, DEFAULT_SECONDS } from './place.js';

export { clipSeconds, place };

const MODAL_ID = 'video-window';
const API = '/api/video';
const SAVE_MS = 700;
const PX_PER_SEC = 24;
const ZOOMS = [6, 12, 24, 48, 96];
const SNAP = 0.1;
const KIND_LABEL = { video: 'Video', image: 'Images', animation: 'Animation', text: 'Text', audio: 'Audio' };
const KIND_ICON = { video: 'video', image: 'image', animation: 'sparkles', text: 'type', audio: 'music' };
const BIN_TRACK = { video: 'video', image: 'image', animation: 'animation', audio: 'audio' };
const TRANSITIONS = ['cut', 'fade', 'crossfade', 'wipe'];
const STYLES = [['title', 'Title'], ['lower_third', 'Lower third'], ['caption', 'Caption']];
const ANCHORS = ['top_left', 'top', 'top_right', 'left', 'centre', 'right', 'bottom_left', 'bottom', 'bottom_right',
  'baseline_left', 'baseline', 'baseline_right'];
const TEXT_PLACE = { title: ['centre', '28%', 'centre'], lower_third: ['6%', '76%', 'top_left'], caption: ['centre', '86%', 'centre'] };
const PLACE_FIELDS = new Set(['x', 'y', 'w', 'h', 'scale']);

/** Authoring frame of a preset: its aspect with the short side 1080 (mirrors src/video/placement.py frame_of). */
export function authoringFrame(preset) {
  return /shorts|vertical|1080x1920/.test(String(preset || '')) ? [1080, 1920] : [1920, 1080];
}

const _svg = (name, size = 13) => icon(name, { size });
const _r = (n) => Math.round(n / SNAP) * SNAP;
const _fmt = (t) => {
  const s = Math.max(0, Number(t) || 0);
  const m = Math.floor(s / 60);
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, '0')}`;
};

function _clipName(kind, c) {
  if (kind === 'text') return c.text || 'Text';
  if (c.narration) return `Narration: ${c.narration}`;
  if (c.visual) return 'Animation';
  const s = String(c.src || '');
  if (s.startsWith('sfx:')) return `Sound: ${s.slice(4).replace(/_/g, ' ')}`;
  return s.startsWith('gallery:') ? `Gallery ${s.slice(8, 16)}` : (s.split('/').pop() || 'Clip');
}

class Timeline {
  constructor(host, { chat = '', project = '', video = '' } = {}) {
    this.host = host;
    this.chat = chat;
    this.project = project;
    this.video = video;
    this.data = null;
    this.spec = null;
    this.version = null;
    this.sel = null;
    this.dirty = false;
    this.saving = false;
    this.conflict = null;
    this.pps = PX_PER_SEC;
    this.playhead = 0;
    this.bin = null;
    this._saveSoon = debounce(() => this.save(), SAVE_MS);
    this._reloadSoon = debounce(() => this.load({ quiet: true }), 400);
    this._off = subscribe('video', (ping) => {
      if (!this.host.isConnected) { this.destroy(); return; }
      const key = this.data?.scope ? `${this.data.scope.kind}:${this.data.scope.id}` : '';
      if (key && !touches(ping, key, this.data.scope.id)) return;
      if (this.saving || this.dirty) return;
      this._reloadSoon();
    });
    host.classList.add('vt-host');
    host.addEventListener('click', (e) => this._onClick(e));
    host.addEventListener('change', (e) => this._onChange(e));
    host.addEventListener('input', (e) => this._onInput(e));
    host.addEventListener('keydown', (e) => this._onKey(e));
    host.addEventListener('pointerdown', (e) => this._onPointerDown(e));
    host.addEventListener('dragstart', (e) => this._onDragStart(e));
    host.addEventListener('dragover', (e) => this._onDragOver(e));
    host.addEventListener('drop', (e) => this._onDrop(e));
  }

  destroy() { try { this._off?.(); } catch (_) { /* gone */ } this._off = null; }

  get query() {
    return { chat: this.project ? '' : this.chat, project: this.project, video: this.video };
  }

  async load({ quiet = false } = {}) {
    if (!quiet) this.host.innerHTML = loadingHtml('Loading the video timeline…');
    try {
      this.data = await apiJson(`${API}/state`, { query: this.query });
    } catch (error) {
      if (!quiet) this.host.innerHTML = errorHtml({ text: `Couldn't load the timeline: ${errorText(error)}`, action: { label: 'Retry', data: { vtAct: 'retry' } } });
      return;
    }
    const v = this.data.video || {};
    this.video = v.id || this.video;
    if (!this.dirty) {
      this.spec = v.spec ? JSON.parse(JSON.stringify(v.spec)) : null;
      this.version = v.hash || null;
      this.conflict = null;
    }
    this.render();
    if (!this.bin) this.loadBin();
  }

  async loadBin() {
    try {
      const out = await apiJson(`${API}/media`, { query: { chat: this.query.chat, project: this.project } });
      this.bin = out.items || [];
    } catch (_) { this.bin = []; }
    this._renderBin();
  }


  render() {
    const d = this.data;
    if (!d) return;
    if (!this.spec) {
      this.host.innerHTML = emptyHtml({ icon: 'documents', text: `${d.scope?.kind === 'project' ? 'This project' : 'This chat'} has no video yet. Ask the agent for one, or start one now.`, action: { label: 'New video', data: { vtAct: 'new' } } });
      return;
    }
    const vids = d.videos || [];
    const opts = vids.map(v => `<option value="${esc(v.id)}"${v.id === this.video ? ' selected' : ''}>${esc(v.title || v.id)}</option>`).join('');
    const job = d.job;
    const running = job && job.state === 'running';
    this.host.innerHTML = `
      <div class="vt">
        <div class="vt-bar">
          <select class="vt-pick" aria-label="Video">${opts}</select>
          <button type="button" class="memory-toolbar-btn" data-vt-act="new" title="Start another video here">${_svg('plus', 12)}<span>New video</span></button>
          <button type="button" class="memory-toolbar-btn" data-vt-act="beats" title="Mark the beats of the music clip: clips and animations snap to them">${_svg('activity', 12)}<span>Detect beats</span></button>
          <span class="vt-save" role="status" aria-live="polite"></span>
          <span class="vt-spacer"></span>
          <span class="vt-zoom" role="group" aria-label="Zoom">
            <button type="button" class="todo-icon-btn" data-vt-act="zoom-out" title="Zoom out" aria-label="Zoom out">${_svg('zoom-out')}</button>
            <button type="button" class="todo-icon-btn" data-vt-act="zoom-in" title="Zoom in" aria-label="Zoom in">${_svg('zoom-in')}</button>
          </span>
          <button type="button" class="memory-toolbar-btn" data-vt-act="render-preview"${running ? ' disabled' : ''} title="Small, fast render to check the cut">${_svg('play', 12)}<span>Render preview</span></button>
          <button type="button" class="memory-toolbar-btn" data-vt-act="render-final"${running ? ' disabled' : ''} title="Full size into the Gallery (Videos)">${_svg('clapperboard', 12)}<span>Render final</span></button>
        </div>
        <div class="vt-notices"></div>
        <div class="vt-top">
          <div class="vt-player"></div>
          <div class="vt-inspector" role="region" aria-label="Clip"></div>
        </div>
        <div class="vt-bottom">
          <div class="vt-bin" role="region" aria-label="Media and sounds"><div class="vt-head vt-bin-tabs" role="tablist">
              <button type="button" role="tab" class="vt-bin-tab" data-vt-act="bin-tab" data-tab="media" aria-selected="${this.binTab !== 'sounds'}">Media</button>
              <button type="button" role="tab" class="vt-bin-tab" data-vt-act="bin-tab" data-tab="sounds" aria-selected="${this.binTab === 'sounds'}">Sounds</button></div>
            <ul class="vt-bin-list"${this.binTab === 'sounds' ? ' hidden' : ''}></ul><div class="vt-sfx"${this.binTab === 'sounds' ? '' : ' hidden'}></div></div>
          <div class="vt-tl" role="region" aria-label="Timeline"><div class="vt-tl-inner"></div></div>
        </div>
      </div>`;
    this._renderNotices();
    this._renderPlayer();
    this._renderTracks();
    this._renderInspector();
    this._renderBin();
    this._renderSave();
    this.sounds = new SoundsPane(this, this.host.querySelector('.vt-sfx'));
    if (this.binTab === 'sounds') this.sounds.load();
  }

  _renderSave() {
    const el = this.host.querySelector('.vt-save');
    if (!el) return;
    el.textContent = this.conflict ? 'Not saved' : this.saving ? 'Saving…' : this.dirty ? 'Unsaved' : 'Saved';
  }

  _renderNotices() {
    const host = this.host.querySelector('.vt-notices');
    if (!host) return;
    const d = this.data;
    const out = [];
    if (this.conflict) {
      out.push(`<div class="vt-notice vt-notice-warn" role="alert">${_svg('triangle-alert')}<span>This video changed elsewhere (another chat, the agent or another window) since you opened it.</span>
        <button type="button" class="memory-toolbar-btn" data-vt-act="theirs">Load theirs</button>
        <button type="button" class="memory-toolbar-btn" data-vt-act="mine">Keep mine</button></div>`);
    }
    if (d && d.sandbox === false) {
      out.push(`<div class="vt-notice">${_svg('info')}<span>Rendering needs the sandbox container, and none is set up. The edit list is still saved.</span></div>`);
    }
    if (this.data?.video?.error) {
      out.push(`<div class="vt-notice vt-notice-warn">${_svg('triangle-alert')}<span>${esc(String(this.data.video.error).split('\n').slice(0, 3).join(' '))}</span></div>`);
    }
    const j = d?.job;
    if (j && j.state === 'running') {
      out.push(`<div class="vt-notice vt-job" role="status">${_svg('loader-circle')}<span>${j.phase === 'stage' ? 'Preparing the render…' : `${j.phase === 'final' ? 'Rendering' : 'Rendering preview'} ${j.progress || 0}%`}${j.step ? ` · ${esc(j.step)}` : ''}${j.eta != null ? ` · about ${Math.max(1, Math.round(j.eta / 60))} min left` : ''}${j.cancelled ? ' · stopping' : ''}</span>
        <progress max="100" value="${Number(j.progress) || 0}" aria-label="Render progress"></progress>
        <button type="button" class="memory-toolbar-btn" data-vt-act="cancel" data-job="${esc(j.id)}">Cancel</button></div>`);
    } else if (j && (j.state === 'failed' || j.state === 'interrupted')) {
      out.push(`<div class="vt-notice vt-notice-warn" role="alert">${_svg('circle-x')}<span>${j.state === 'interrupted' ? 'Render interrupted' : 'Render failed'}: ${esc(String(j.error || j.detail || '').slice(0, 300))}</span></div>`);
    } else if (j && j.state === 'done' && j.gallery_url) {
      out.push(`<div class="vt-notice">${_svg('circle-check')}<span>Final render is in the Gallery (Videos).</span><a class="memory-toolbar-btn" href="${esc(j.gallery_url)}" target="_blank" rel="noopener">Open</a></div>`);
    }
    host.innerHTML = out.join('');
  }

  _renderPlayer() {
    const host = this.host.querySelector('.vt-player');
    if (!host) return;
    const p = this.data?.preview;
    if (!p) {
      host.innerHTML = emptyHtml({ icon: 'documents', text: 'No preview yet. Render preview to watch the cut here.', compact: true });
      return;
    }
    host.innerHTML = `<video class="vt-video" controls playsinline preload="metadata" src="${esc(p.url)}"></video>
      ${p.stale ? '<div class="vt-stale">Older than the edit list or its sources: render the preview again to see the latest changes.</div>'
        : p.final ? '<div class="vt-stale">Final render (in the Gallery, Videos).</div>' : ''}`;
    const v = host.querySelector('video');
    v.addEventListener('timeupdate', () => { this.playhead = v.currentTime; this._placePlayhead(); });
  }

  _placed() { return place(this.spec); }

  _renderTracks() {
    const inner = this.host.querySelector('.vt-tl-inner');
    if (!inner) return;
    const pl = this._placed();
    const total = Math.max(pl.duration + 10, 30);
    const width = Math.ceil(total * this.pps);
    const step = this.pps >= 48 ? 1 : this.pps >= 24 ? 2 : this.pps >= 12 ? 5 : 10;
    const ticks = [];
    for (let t = 0; t <= total; t += step) ticks.push(`<span class="vt-tick" style="left:${t * this.pps}px">${_fmt(t).replace(/\.0$/, '')}</span>`);
    const rows = pl.tracks.map(({ tr, clips }, ti) => {
      const blocks = clips.map(({ c, start, dur }) => {
        const sel = c.id === this.sel;
        const tr2 = c.transition && c.transition.type !== 'cut' ? `<span class="vt-tr" title="${esc(c.transition.type)} in">${_svg('blend', 10)}</span>` : '';
        return `<div class="vt-clip${sel ? ' is-selected' : ''}" data-clip="${esc(c.id)}" data-track="${ti}" tabindex="0" role="button" aria-pressed="${sel}"
          aria-label="${esc(_clipName(tr.kind, c))}, ${_fmt(start)} to ${_fmt(start + dur)}" style="left:${start * this.pps}px;width:${Math.max(6, dur * this.pps)}px">
          <span class="vt-grip vt-grip-l" data-grip="l" aria-hidden="true"></span>${tr2}<span class="vt-clip-name">${esc(_clipName(tr.kind, c))}</span><span class="vt-grip vt-grip-r" data-grip="r" aria-hidden="true"></span></div>`;
      }).join('');
      const add = tr.kind === 'text' ? `<button type="button" class="todo-icon-btn" data-vt-act="add-text" data-track="${ti}" title="Add a title" aria-label="Add a title">${_svg('plus', 12)}</button>`
        : tr.kind === 'audio' ? `<button type="button" class="todo-icon-btn" data-vt-act="add-narration" data-track="${ti}" title="Add narration" aria-label="Add narration">${_svg('plus', 12)}</button>` : '';
      const flags = `${tr.hidden ? `<span class="vt-track-flag" title="Hidden: its picture is not drawn">${_svg('eye-off', 11)}</span>` : ''}${tr.locked ? `<span class="vt-track-flag" title="Locked">${_svg('lock', 11)}</span>` : ''}`;
      const menu = tr.auto ? '' : `<button type="button" class="todo-icon-btn" data-vt-act="track-menu" data-track="${ti}" title="Track: order, hide, lock" aria-label="Track ${ti + 1} options" aria-haspopup="menu">${_svg('layers', 12)}</button>`;
      return `<div class="vt-track${tr.hidden ? ' is-hidden' : ''}${tr.locked ? ' is-locked' : ''}" data-track="${ti}" data-kind="${esc(tr.kind)}">
        <div class="vt-track-head" title="${esc(KIND_LABEL[tr.kind] || tr.kind)} track ${ti + 1}${tr.kind === 'audio' ? '' : ' (later tracks draw over earlier ones)'}">${_svg(KIND_ICON[tr.kind] || 'dot', 12)}<span>${esc(tr.name || KIND_LABEL[tr.kind] || tr.kind)}</span>${flags}${tr.locked ? '' : add}${menu}</div>
        <div class="vt-lane" style="width:${width}px">${blocks}</div></div>`;
    }).join('');
    inner.innerHTML = `<div class="vt-ruler" style="width:${width}px" data-vt-act="seek" title="Click to move the playhead">${ticks.join('')}${markerTicks(markersOf(this.spec, pl), this.pps)}</div>
      <div class="vt-tracks">${rows || emptyHtml({ text: 'No tracks yet: drag media here, or ask the agent.', compact: true })}</div>
      <div class="vt-playhead" aria-hidden="true"></div>
      <div class="vt-length">Length ${_fmt(pl.duration)}</div>`;
    this._placePlayhead();
  }

  _placePlayhead() {
    const ph = this.host.querySelector('.vt-playhead');
    if (ph) ph.style.transform = `translateX(${this.playhead * this.pps}px)`;
  }

  _find(id) {
    for (const tr of this.spec?.tracks || []) {
      const i = (tr.clips || []).findIndex(c => c.id === id);
      if (i >= 0) return { tr, c: tr.clips[i], i };
    }
    return null;
  }

  _renderInspector() {
    const host = this.host.querySelector('.vt-inspector');
    if (!host) return;
    const hit = this.sel ? this._find(this.sel) : null;
    if (!hit) {
      host.innerHTML = `<div class="vt-head">Clip</div>${emptyHtml({ text: 'Select a clip to change it. Drag a clip to move it, its edges to trim.', compact: true })}`;
      return;
    }
    const { tr, c } = hit;
    const pl = this._placed();
    const at = pl.tracks.flatMap(t => t.clips).find(x => x.c.id === c.id);
    const num = (key, label, val, step = 0.1, extra = '') => `<label class="vt-field"><span>${label}</span><input type="number" step="${step}" data-field="${key}" value="${val ?? ''}" ${extra}></label>`;
    const f = [];
    f.push(num('start', 'Start (s)', at ? _r(at.start).toFixed(1) : '', 0.1, 'min="0"'));
    if (tr.kind === 'video' || (tr.kind === 'audio' && !c.narration)) {
      f.push(num('in', 'Trim in (s)', c.in ?? 0, 0.1, 'min="0"'));
      f.push(num('out', 'Trim out (s)', c.out ?? '', 0.1, 'min="0"'));
      f.push(num('speed', 'Speed', c.speed ?? 1, 0.05, 'min="0.25" max="4"'));
      f.push(num('volume', 'Volume', c.volume ?? 1, 0.05, 'min="0" max="4"'));
    } else {
      f.push(num('duration', 'Length (s)', at ? _r(at.dur).toFixed(1) : '', 0.1, 'min="0.1"'));
    }
    if (tr.kind === 'audio') {
      if (c.narration != null) f.push(`<label class="vt-field vt-wide"><span>Narration</span><textarea rows="3" data-field="narration">${esc(c.narration)}</textarea></label>`);
      f.push(`<label class="vt-check"><input type="checkbox" data-field="duck"${c.duck ? ' checked' : ''}><span>Lower under narration</span></label>`);
    }
    if (tr.kind === 'text') {
      f.push(`<label class="vt-field vt-wide"><span>Text</span><input type="text" data-field="text" value="${esc(c.text || '')}"></label>`);
      f.push(`<label class="vt-field vt-wide"><span>Second line</span><input type="text" data-field="subtitle" value="${esc(c.subtitle || '')}"></label>`);
      f.push(`<label class="vt-field"><span>Style</span><select data-field="style">${STYLES.map(([k, l]) => `<option value="${k}"${c.style === k ? ' selected' : ''}>${l}</option>`).join('')}</select></label>`);
    }
    const [fw, fh] = authoringFrame(this.spec?.preset);
    const pos = (key, label, val, hint) => `<label class="vt-field"><span>${label}</span><input type="text" data-field="${key}" value="${esc(val ?? '')}" placeholder="${esc(hint)}" title="px of the ${fw} x ${fh} frame, NN% or a word (left, centre, right, top, middle, bottom ...)"></label>`;
    const scaleIn = (val) => `<label class="vt-field"><span>Scale</span><input type="text" data-field="scale" value="${esc(val ?? '')}" placeholder="1" title="a multiplier (negative mirrors) or tiny, small, medium, large, huge"></label>`;
    const anchorSel = (val, dflt) => `<label class="vt-field"><span>Anchor</span><select data-field="anchor">${ANCHORS.map(k => `<option value="${k}"${(val || dflt) === k ? ' selected' : ''}>${k.replace('_', ' ')}</option>`).join('')}</select></label>`;
    if (['video', 'image', 'animation'].includes(tr.kind)) {
      f.push(pos('x', `X (px of ${fw})`, c.x, 'centred'));
      f.push(pos('y', `Y (px of ${fh})`, c.y, 'centred'));
      f.push(pos('w', 'Width', c.w, 'fit'));
      f.push(pos('h', 'Height', c.h, 'from width'));
      f.push(anchorSel(c.anchor, 'top_left'));
      f.push(scaleIn(c.scale));
      f.push(num('rotate', 'Rotate (° clockwise)', c.rotate ?? '', 1));
      f.push(num('z', 'Z in track', c.z ?? '', 1));
      f.push(num('opacity', 'Opacity', c.opacity ?? 1, 0.05, 'min="0" max="1"'));
    }
    if (tr.kind === 'text') {
      const [dx, dy, da] = TEXT_PLACE[c.style || 'title'] || TEXT_PLACE.title;
      f.push(pos('x', `X (px of ${fw})`, c.x, dx));
      f.push(pos('y', `Y (px of ${fh})`, c.y, dy));
      f.push(anchorSel(c.anchor, da));
      f.push(scaleIn(c.scale));
      f.push(num('rotate', 'Rotate (° clockwise)', c.rotate ?? '', 1));
      f.push(num('z', 'Z in track', c.z ?? '', 1));
    }
    if (tr.kind !== 'audio') {
      const t = c.transition?.type || 'cut';
      f.push(`<label class="vt-field"><span>Transition in</span><select data-field="transition">${TRANSITIONS.map(k => `<option value="${k}"${t === k ? ' selected' : ''}>${k[0].toUpperCase() + k.slice(1)}</option>`).join('')}</select></label>`);
    }
    host.innerHTML = `<div class="vt-head">${_svg(KIND_ICON[tr.kind] || 'dot', 12)}<span>${esc(_clipName(tr.kind, c))}</span></div>
      <div class="vt-fields">${f.join('')}</div>
      <div class="vt-insp-actions"><button type="button" class="memory-toolbar-btn danger" data-vt-act="delete">${_svg('trash-2', 12)}<span>Delete clip</span></button></div>`;
  }

  _renderBin() {
    const list = this.host.querySelector('.vt-bin-list');
    if (!list) return;
    if (this.bin === null) { list.innerHTML = `<li>${loadingHtml('Loading media…')}</li>`; return; }
    if (!this.bin.length) {
      list.innerHTML = emptyHtml({ li: true, text: 'Nothing made here yet: animations, visuals, videos and images from this chat or project show up here.', compact: true });
      return;
    }
    list.innerHTML = this.bin.map((m, i) => `<li class="vt-bin-item" draggable="true" data-bin="${i}" title="Drag onto a track, or Add">
      ${_svg(KIND_ICON[m.kind] || 'file', 12)}<span class="vt-bin-name">${esc(m.name)}</span>
      ${m.chat ? `<span class="vt-bin-from">${esc(m.chat)}</span>` : ''}
      <button type="button" class="todo-icon-btn" data-vt-act="bin-add" data-bin="${i}" aria-label="Add ${esc(m.name)} to the timeline" title="Add to the end of its track">${_svg('plus', 12)}</button></li>`).join('');
  }


  _touch({ tracks = true } = {}) {
    this.dirty = true;
    if (tracks) this._renderTracks();
    this._renderSave();
    this._saveSoon();
  }

  _newId() {
    const used = new Set((this.spec.tracks || []).flatMap(t => (t.clips || []).map(c => c.id)));
    let n = used.size + 1;
    while (used.has(`c${n}`)) n++;
    return `c${n}`;
  }

  _trackFor(kind) {
    let tr = this.spec.tracks.find(t => t.kind === kind);
    if (!tr) { tr = { kind, clips: [] }; this.spec.tracks.push(tr); }
    return tr;
  }

  _addFromBin(m, track = null, start = null) {
    const want = BIN_TRACK[m.kind] || 'video';
    const tr = track && (track.kind === want || (want === 'animation' && track.kind === 'video')) ? track : this._trackFor(want);
    const pl = place({ tracks: [tr] });
    const end = pl.tracks[0].clips.reduce((a, x) => Math.max(a, x.end), 0);
    const clip = { id: this._newId(), src: m.src, start: _r(start ?? end) };
    if (tr.kind === 'image' || tr.kind === 'animation') clip.duration = DEFAULT_SECONDS;
    tr.clips.push(clip);
    this.sel = clip.id;
    this._touch();
    this._renderInspector();
  }

  async save() {
    if (!this.dirty || this.saving || this.conflict) return;
    this.saving = true;
    this._renderSave();
    const sent = JSON.stringify(this.spec);
    try {
      const out = await apiJson(`${API}/edit`, { method: 'PUT', query: this.query, body: { spec: this.spec, version: this.version } });
      this.version = out.video.hash;
      if (JSON.stringify(this.spec) === sent) {
        this.spec = out.video.spec;
        this.dirty = false;
      }
      if (this.data?.video) { this.data.video.hash = this.version; this.data.video.error = null; }
    } catch (e) {
      if (e?.status === 409) {
        this.conflict = { current: e.data?.detail?.current || null };
      } else {
        window.uiModule?.showError?.(`Not saved: ${errorText(e)}`);
        this.dirty = true;
      }
    } finally {
      this.saving = false;
      this._renderNotices();
      this._renderSave();
      if (this.dirty && !this.conflict) this._saveSoon();
    }
  }

  _set(c, field, raw, kind) {
    const v = raw === '' ? null : raw;
    if (field === 'transition') {
      if (v === 'cut' || v == null) delete c.transition; else c.transition = { type: v, duration: c.transition?.duration || 0.5 };
      return;
    }
    if (PLACE_FIELDS.has(field)) {
      const t = String(raw ?? '').trim();
      if (!t) delete c[field];
      else c[field] = /^-?\d+(\.\d+)?$/.test(t) ? Number(t) : t;
      return;
    }
    if (field === 'anchor') {
      if (v == null) delete c.anchor; else c.anchor = v;
      return;
    }
    if (['text', 'subtitle', 'style', 'narration'].includes(field)) {
      if (v == null && field !== 'text') delete c[field]; else c[field] = v ?? '';
      return;
    }
    if (field === 'duck') { c.duck = !!raw; return; }
    const n = v == null ? null : Number(v);
    if (n != null && !Number.isFinite(n)) return;
    if (field === 'duration' && (kind === 'video' || kind === 'audio') && !c.narration) {
      c.out = Number(c.in || 0) + n * Number(c.speed || 1);
      return;
    }
    if (n == null) delete c[field]; else c[field] = n;
  }


  async _onClick(e) {
    const btn = e.target.closest('[data-vt-act]');
    const a = btn?.dataset?.vtAct;
    if (a === 'retry') { this.load(); return; }
    if (a === 'new') { await this.newVideo(); return; }
    if (a === 'render-preview' || a === 'render-final') { await this.renderJob(a === 'render-final' ? 'final' : 'preview'); return; }
    if (a === 'cancel') {
      try { await apiJson(`${API}/cancel/${encodeURIComponent(btn.dataset.job)}`, { method: 'POST', body: {} }); } catch (err) { window.uiModule?.showError?.(errorText(err)); }
      this.load({ quiet: true });
      return;
    }
    if (a === 'theirs') { this.dirty = false; this.conflict = null; await this.load({ quiet: true }); return; }
    if (a === 'mine') {
      if (this.conflict?.current) this.version = this.conflict.current;
      this.conflict = null; this.dirty = true; this._renderNotices(); await this.save(); return;
    }
    if (a === 'zoom-in' || a === 'zoom-out') {
      const i = ZOOMS.indexOf(this.pps);
      this.pps = ZOOMS[clamp((i < 0 ? 2 : i) + (a === 'zoom-in' ? 1 : -1), 0, ZOOMS.length - 1)];
      this._renderTracks();
      return;
    }
    if (a === 'seek') {
      const r = e.target.closest('.vt-ruler').getBoundingClientRect();
      this.playhead = Math.max(0, (e.clientX - r.left) / this.pps);
      const v = this.host.querySelector('.vt-video');
      if (v) { try { v.currentTime = this.playhead; } catch (_) { /* not loaded */ } }
      this._placePlayhead();
      return;
    }
    if (a === 'delete') { this._delete(); return; }
    if (a === 'beats') { await detectBeats(this); return; }
    if (a === 'bin-tab') {
      this.binTab = btn.dataset.tab;
      this.host.querySelectorAll('.vt-bin-tab').forEach(b => b.setAttribute('aria-selected', String(b.dataset.tab === this.binTab)));
      this.host.querySelector('.vt-bin-list').hidden = this.binTab === 'sounds';
      this.host.querySelector('.vt-sfx').hidden = this.binTab !== 'sounds';
      if (this.binTab === 'sounds' && !this.sounds.rows) this.sounds.load();
      return;
    }
    if (a === 'bin-add') { const m = this.bin?.[Number(btn.dataset.bin)]; if (m) this._addFromBin(m); return; }
    if (a === 'track-menu') { this._trackMenu(Number(btn.dataset.track), btn); return; }
    if (a === 'add-text' || a === 'add-narration') {
      const tr = this.spec.tracks[Number(btn.dataset.track)];
      const pl = place({ tracks: [tr] });
      const end = pl.tracks[0].clips.reduce((x, y) => Math.max(x, y.end), 0);
      const clip = a === 'add-text' ? { id: this._newId(), text: 'Title', style: 'title', start: _r(end), duration: 3 }
        : { id: this._newId(), narration: 'Write what the voice says.', start: _r(end) };
      tr.clips.push(clip);
      this.sel = clip.id;
      this._touch();
      this._renderInspector();
      this.host.querySelector('.vt-inspector [data-field="text"], .vt-inspector [data-field="narration"]')?.focus();
      return;
    }
    const clip = e.target.closest('.vt-clip');
    if (clip && !this._dragged) { this._select(clip.dataset.clip); }
  }

  /** track = layer. Move it in the stack, hide its picture, lock its clips. */
  _trackMenu(ti, anchor) {
    const tracks = this.spec?.tracks || [];
    const tr = tracks[ti];
    if (!tr) return;
    const move = (to) => { tracks.splice(ti, 1); tracks.splice(to, 0, tr); this._touch(); };
    const flip = (k) => { if (tr[k]) delete tr[k]; else tr[k] = true; this._touch(); };
    const items = [
      { label: 'Move up (drawn under more tracks)', icon: _svg('chevron-up', 13), disabled: ti === 0, action: () => move(ti - 1) },
      { label: 'Move down (drawn over more tracks)', icon: _svg('chevron-down', 13), disabled: ti >= tracks.length - 1, action: () => move(ti + 1) },
      ...(tr.kind === 'audio' ? [] : [{ label: tr.hidden ? 'Show picture' : 'Hide picture', icon: _svg(tr.hidden ? 'eye' : 'eye-off', 13), action: () => flip('hidden') }]),
      { label: tr.locked ? 'Unlock clips' : 'Lock clips', icon: _svg(tr.locked ? 'lock-open' : 'lock', 13), action: () => flip('locked') },
    ];
    const r = anchor.getBoundingClientRect();
    import('../ui/widgets/contextMenu.js').then(m => m.openContextMenu(items, { x: r.left, y: r.bottom + 4, returnFocus: anchor }));
  }

  _select(id) {
    this.sel = id;
    this.host.querySelectorAll('.vt-clip').forEach(el => {
      const on = el.dataset.clip === id;
      el.classList.toggle('is-selected', on);
      el.setAttribute('aria-pressed', String(on));
    });
    this._renderInspector();
  }

  _delete() {
    const hit = this.sel ? this._find(this.sel) : null;
    if (!hit || hit.tr.locked) return;
    hit.tr.clips.splice(hit.i, 1);
    this.sel = null;
    this._touch();
    this._renderInspector();
  }

  _onChange(e) {
    if (e.target.matches('.vt-pick')) { this.video = e.target.value; this.dirty = false; this.sel = null; this.load(); return; }
    const field = e.target.dataset?.field;
    if (!field) return;
    const hit = this._find(this.sel);
    if (!hit) return;
    if (['text', 'subtitle', 'narration'].includes(field)) {
      const name = [...this.host.querySelectorAll('.vt-clip')].find(el => el.dataset.clip === hit.c.id)?.querySelector('.vt-clip-name');
      if (name) name.textContent = _clipName(hit.tr.kind, hit.c);
      return;
    }
    this._set(hit.c, field, e.target.type === 'checkbox' ? e.target.checked : e.target.value, hit.tr.kind);
    this._touch({ tracks: ['start', 'duration', 'in', 'out', 'speed', 'transition'].includes(field) });
    if (field === 'style' || field === 'transition') this._renderInspector();
  }

  _onInput(e) {
    const field = e.target.dataset?.field;
    if (!field || !['text', 'subtitle', 'narration'].includes(field)) return;
    const hit = this._find(this.sel);
    if (!hit) return;
    this._set(hit.c, field, e.target.value, hit.tr.kind);
    this._touch({ tracks: false });
  }

  _onKey(e) {
    const clip = e.target.closest?.('.vt-clip');
    if (!clip) return;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); this._select(clip.dataset.clip); return; }
    if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); this._select(clip.dataset.clip); this._delete(); return; }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      e.preventDefault();
      const hit = this._find(clip.dataset.clip);
      const at = this._placed().tracks.flatMap(t => t.clips).find(x => x.c.id === clip.dataset.clip);
      if (!hit || !at || hit.tr.locked) return;
      hit.c.start = _r(Math.max(0, at.start + (e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 1 : SNAP)));
      this.sel = hit.c.id;
      this._touch();
      this._renderInspector();
      this.host.querySelector(`.vt-clip[data-clip="${CSS.escape(hit.c.id)}"]`)?.focus();
    }
  }

  _onPointerDown(e) {
    const el = e.target.closest('.vt-clip');
    if (!el || e.button > 0) return;
    const hit = this._find(el.dataset.clip);
    const at = this._placed().tracks.flatMap(t => t.clips).find(x => x.c.id === el.dataset.clip);
    if (!hit || !at || hit.tr.auto || hit.tr.locked) return;
    const mode = e.target.dataset.grip === 'l' ? 'l' : e.target.dataset.grip === 'r' ? 'r' : 'move';
    const x0 = e.clientX;
    const kind = hit.tr.kind;
    const c = hit.c;
    const orig = { start: at.start, dur: at.dur, in: Number(c.in || 0), speed: Number(c.speed || 1) };
    const marks = markersOf(this.spec, this._placed()).filter(m => !(m.kind === 'sfx' && `sfx:${m.label}` === c.src && Math.abs(m.t - orig.start) < 1e-6));
    const fit = (t) => snap(t, marks, this.pps, _r);
    this._dragged = false;
    const move = (ev) => {
      const dt = (ev.clientX - x0) / this.pps;
      if (!this._dragged && Math.abs(ev.clientX - x0) < 4) return;
      this._dragged = true;
      ev.preventDefault();
      let start = orig.start; let dur = orig.dur;
      if (mode === 'move') start = Math.max(0, fit(Math.max(0, orig.start + dt)));
      else if (mode === 'r') dur = Math.max(SNAP, fit(orig.start + orig.dur + dt) - orig.start);
      else {
        const d = clamp(fit(orig.start + dt) - orig.start, -orig.start, orig.dur - SNAP);
        start = orig.start + d; dur = Math.max(SNAP, orig.dur - d);
      }
      el.style.left = `${start * this.pps}px`;
      el.style.width = `${Math.max(6, dur * this.pps)}px`;
      el._next = { start, dur };
    };
    const up = () => {
      document.removeEventListener('pointermove', move);
      document.removeEventListener('pointerup', up);
      document.removeEventListener('pointercancel', up);
      const next = el._next;
      if (!this._dragged || !next) { setTimeout(() => { this._dragged = false; }, 0); return; }
      const media = (kind === 'video' || kind === 'audio') && !c.narration;
      if (mode === 'move') c.start = next.start;
      else if (mode === 'r') {
        if (media) c.out = Math.round((orig.in + next.dur * orig.speed) * 100) / 100; else c.duration = next.dur;
      } else {
        const d = next.start - orig.start;
        c.start = next.start;
        if (media) c.in = Math.max(0, Math.round((orig.in + d * orig.speed) * 100) / 100);
        else c.duration = next.dur;
      }
      this.sel = c.id;
      this._touch();
      this._renderInspector();
      setTimeout(() => { this._dragged = false; }, 0);
    };
    document.addEventListener('pointermove', move);
    document.addEventListener('pointerup', up);
    document.addEventListener('pointercancel', up);
  }

  _onDragStart(e) {
    const item = e.target.closest?.('.vt-bin-item');
    if (!item) return;
    e.dataTransfer.setData('application/x-outis-video-bin', item.dataset.bin);
    e.dataTransfer.effectAllowed = 'copy';
  }

  _onDragOver(e) {
    if (!e.target.closest?.('.vt-track, .vt-tl')) return;
    const types = [...(e.dataTransfer?.types || [])];
    if (!types.includes('application/x-outis-video-bin') && !types.includes('application/x-outis-video-sfx')) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = 'copy';
  }

  _onDrop(e) {
    const sfxName = e.dataTransfer?.getData('application/x-outis-video-sfx');
    if (sfxName) {
      e.preventDefault();
      const lane = e.target.closest('.vt-track')?.querySelector('.vt-lane') || this.host.querySelector('.vt-lane');
      const t = lane ? Math.max(0, (e.clientX - lane.getBoundingClientRect().left) / this.pps) : null;
      this.sounds?.add(sfxName, t == null ? null : snap(t, markersOf(this.spec, this._placed()), this.pps, _r));
      return;
    }
    const raw = e.dataTransfer?.getData('application/x-outis-video-bin');
    if (raw == null || raw === '') return;
    e.preventDefault();
    const m = this.bin?.[Number(raw)];
    if (!m) return;
    const row = e.target.closest('.vt-track');
    const lane = row?.querySelector('.vt-lane') || this.host.querySelector('.vt-lane');
    const start = lane ? Math.max(0, (e.clientX - lane.getBoundingClientRect().left) / this.pps) : null;
    const track = row ? this.spec.tracks[Number(row.dataset.track)] : null;
    this._addFromBin(m, track, start);
  }


  async newVideo() {
    try {
      const out = await apiJson(`${API}/new`, { method: 'POST', query: { chat: this.query.chat, project: this.project }, body: {} });
      this.video = out.video.id;
      this.dirty = false;
      this.sel = null;
      await this.load();
    } catch (e) { window.uiModule?.showError?.(`No new video: ${errorText(e)}`); }
  }

  async renderJob(mode) {
    if (this.dirty) await this.save();
    if (this.conflict) return;
    try {
      const out = await apiJson(`${API}/render`, { method: 'POST', query: this.query, body: { mode } });
      if (this.data) this.data.job = out.job;
      this._renderNotices();
      this.host.querySelectorAll('[data-vt-act^="render-"]').forEach(b => { b.disabled = true; });
      window.uiModule?.showToast?.(mode === 'final' ? 'Rendering: it lands in the Gallery (Videos)' : 'Rendering a preview');
    } catch (e) {
      window.uiModule?.showError?.(errorText(e));
    }
  }
}

/** Mount a timeline into `host` (project Video tab). Returns the Timeline. */
export function mountTimeline(host, opts = {}) {
  host._vt?.destroy?.();
  const t = new Timeline(host, opts);
  host._vt = t;
  t.load();
  return t;
}

let _win = null;

export function isVideoWindowOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

/** The timeline window for a chat (its project's timeline when it has one) or a project. */
export function openVideoWindow({ chat = '', project = '', video = '' } = {}) {
  const sid = chat || (!project ? (window.sessionModule?.getCurrentSessionId?.() || '') : '');
  const existing = document.getElementById(MODAL_ID);
  if (_win && _win.isOpen() && existing) {
    existing.classList.remove('hidden');
    const body = existing.querySelector('.vt-window-body');
    if (body && (body._vt?.chat !== sid || body._vt?.project !== project || (video && body._vt?.video !== video))) {
      mountTimeline(body, { chat: sid, project, video });
    } else body?._vt?.load({ quiet: true });
    return;
  }
  existing?.remove();
  const win = buildToolWindow({
    id: MODAL_ID, title: 'Video timeline', icon: _svg('clapperboard', 14), closeId: 'video-window-close',
    contentClass: 'video-window-content',
    body: '<div class="vt-window-body"></div>',
    onClose: () => closeVideoWindow(),
    onClosed: () => { if (_win === win) _win = null; },
  });
  _win = win;
  const body = win.modal.querySelector('.vt-window-body');
  mountTimeline(body, { chat: sid, project, video });
}

export function closeVideoWindow() {
  const body = document.querySelector(`#${MODAL_ID} .vt-window-body`);
  body?._vt?.save?.();
  body?._vt?.destroy?.();
  const h = toolWindowFor(MODAL_ID);
  if (h) h.close(); else document.getElementById(MODAL_ID)?.remove();
}

export default { openVideoWindow, closeVideoWindow, isVideoWindowOpen, mountTimeline, place, clipSeconds };
