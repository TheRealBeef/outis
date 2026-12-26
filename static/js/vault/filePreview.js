import { wikiDialog } from './wikiGallery.js';
import { loadingHtml, errorHtml } from '../ui/widgets/panelStates.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { fmtBytes } from '../ui/widgets/fmtBytes.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';

const GROUPS = {
  image: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'bmp', 'avif'],
  video: ['mp4', 'm4v', 'mov', 'webm', 'mkv'],
  audio: ['mp3', 'm4a', 'ogg', 'oga', 'opus', 'wav', 'flac'],
  document: ['pdf', 'docx', 'xlsx', 'pptx', 'odt', 'ods', 'odp', 'doc', 'xls', 'ppt', 'rtf'],
  data: ['csv', 'tsv', 'json', 'geojson', 'yaml', 'yml', 'txt', 'log', 'ics', 'vcf', 'xml', 'gpx', 'kml', 'canvas'],
  archive: ['zip', '7z', 'tar', 'gz', 'tgz'],
  model: ['stl', 'step', 'stp', 'iges', 'igs', '3mf', 'obj', 'ply', 'glb', 'gltf', 'scad', 'dxf', 'fcstd', 'f3d', 'blend', 'gcode'],
};
const _BY_EXT = new Map(Object.entries(GROUPS).flatMap(([g, exts]) => exts.map(e => [e, g])));
const _ext = (name) => { const m = /\.([a-z0-9]{1,8})$/i.exec(String(name || '')); return m ? m[1].toLowerCase() : ''; };

/** Type group of a file name (image, video, audio, document, data, archive, model) or ''. */
export const fileGroup = (name) => _BY_EXT.get(_ext(name)) || '';
/** Shown by the browser itself (image, video, audio, PDF); the rest gets a preview card. */
export const isInlineFile = (name) => ['image', 'video', 'audio'].includes(fileGroup(name)) || _ext(name) === 'pdf';
/** `accept` list for the Attach file picker. */
export const ACCEPT_FILES = [..._BY_EXT.keys()].map(e => '.' + e).join(',');

const _svg = (name) => icon(name, { size: 14 });
const ICONS = {
  image: _svg('image'),
  video: _svg('video'),
  audio: _svg('music'),
  document: _svg('file-text'),
  table: _svg('sheet'),
  data: _svg('file-code'),
  track: _svg('route'),
  archive: _svg(CONCEPT.archive),
  file: _svg('file'),
  canvas: _svg('layout-dashboard'),
};
const DOWNLOAD_ICON = _svg(CONCEPT.download);
const OPEN_ICON = _svg(CONCEPT.external);
const IMPORT_ICON = _svg('file-down');

/** Inline SVG icon for a wiki file name. */
export function fileIcon(name) {
  const ext = _ext(name);
  if (ext === 'csv' || ext === 'tsv' || ext === 'xlsx' || ext === 'xls' || ext === 'ods') return ICONS.table;
  if (ext === 'gpx' || ext === 'kml' || ext === 'geojson') return ICONS.track;
  if (ext === 'canvas') return ICONS.canvas;
  return ICONS[fileGroup(name)] || ICONS.file;
}

export { fmtBytes };
const _n = (n) => Number(n || 0).toLocaleString();
function _dur(s) {
  const v = Math.max(0, Math.round(Number(s) || 0));
  const h = Math.floor(v / 3600); const m = Math.floor((v % 3600) / 60);
  return h ? `${h} h ${m} min` : (m ? `${m} min` : `${v} s`);
}

function _table(p) {
  const head = (p.columns || []).map(c => `<th>${_esc(c)}</th>`).join('');
  const rows = (p.rows || []).map(r => `<tr>${r.map(c => `<td>${_esc(c)}</td>`).join('')}</tr>`).join('');
  const shown = (p.rows || []).length;
  const counts = `${_n(p.row_count)}${p.partial ? '+' : ''} rows, ${_n(p.column_count)} columns`
    + (p.truncated || p.partial ? ` (first ${shown} shown)` : '');
  return `<div class="wiki-file-stats">${counts}</div>
    <div class="wiki-file-scroll"><table class="wiki-file-table"><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>`;
}

function _text(p) {
  return `<div class="wiki-file-scroll wiki-file-code"><pre><code class="language-${_esc(p.lang || 'plaintext')}">${_esc(p.text || '')}</code></pre></div>`
    + (p.truncated ? '<div class="wiki-file-stats">The first part only; download for the whole file.</div>' : '');
}

function _track(t) {
  if (!t || !t.points) return '<div class="wiki-file-stats">No coordinates in this file.</div>';
  const pad = 20;
  const w = Math.max(1, t.width || 1); const h = Math.max(1, t.height || 1);
  const shapes = (t.shapes || []).map((s) => {
    const pts = (s.pts || []).map(([x, y]) => `${x},${y}`).join(' ');
    if (s.kind === 'point') return s.pts.map(([x, y]) => `<circle class="wiki-track-point" cx="${x}" cy="${y}" r="10"/>`).join('');
    if (s.kind === 'polygon') return `<polygon class="wiki-track-area" points="${pts}"/>`;
    const [sx, sy] = s.pts[0]; const [ex, ey] = s.pts[s.pts.length - 1];
    return `<polyline class="wiki-track-line" points="${pts}"/><circle class="wiki-track-start" cx="${sx}" cy="${sy}" r="12"/><circle class="wiki-track-end" cx="${ex}" cy="${ey}" r="12"/>`;
  }).join('');
  const bits = [`${_n(t.points)} points`];
  if (t.distance_m) bits.push(`${(t.distance_m / 1000).toFixed(2)} km`);
  if (t.duration_s) bits.push(_dur(t.duration_s));
  if (t.start) bits.push(`${fmtDateTime(t.start, { year: true })} to ${fmtDateTime(t.end, { year: true })}`);
  return `<svg class="wiki-track" viewBox="${-pad} ${-pad} ${w + 2 * pad} ${h + 2 * pad}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Track plot">${shapes}</svg>
    <div class="wiki-file-stats">${_esc(bits.join(' · '))}</div>`;
}

function _archive(p) {
  if (p.error) return `<div class="wiki-file-stats wiki-file-warn">${_esc(p.error)}</div>`;
  if (p.note) return `<div class="wiki-file-stats">${_esc(p.note)}</div>`;
  const rows = (p.entries || []).map(e => `<tr${e.unsafe || e.link ? ' class="wiki-file-warn"' : ''}><td>${_esc(e.name)}${e.encrypted ? ' (encrypted)' : ''}${e.unsafe ? ' (unsafe name)' : ''}${e.link ? ' (link)' : ''}</td><td>${e.dir ? '' : fmtBytes(e.size)}</td><td>${_esc(fmtDateTime(e.date, { year: true, wall: true }) || String(e.date || ''))}</td></tr>`).join('');
  return `<div class="wiki-file-stats">${_n(p.count)} entries${p.truncated ? ` (first ${(p.entries || []).length} shown)` : ''}; nothing is unpacked</div>
    <div class="wiki-file-scroll"><table class="wiki-file-table"><thead><tr><th>Name</th><th>Size</th><th>Date</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function _body(info) {
  const p = info.preview || {};
  if (p.kind === 'table') return _table(p);
  if (p.kind === 'text') return (p.track ? _track(p.track) : '') + _text(p);
  if (p.kind === 'archive') return _archive(p);
  if (p.kind === 'office') return `<div class="wiki-file-stats">${p.importable ? 'Office file: download it, or import its text as a Library document.' : 'Office file: download it to open.'}</div>`;
  if (info.group === 'audio') return `<audio class="wiki-file-audio" controls preload="metadata" src="${_esc(info.url)}"></audio>`;
  if (p.kind === 'pdf') return '<div class="wiki-file-stats">PDF: opens in the browser viewer.</div>';
  return '';
}

/** Card HTML for preview data (GET /api/vault/file/preview). */
export function fileCardHtml(info) {
  const kind = (info.preview || {}).kind || '';
  const meta = [String(info.ext || '').toUpperCase(), fmtBytes(info.size)];
  if (!info.trusted) meta.push('from outside: treat as data');
  const used = (info.used_in || []).length
    ? `<span class="wiki-file-used-label">Used in</span>${info.used_in.map(p => `<button type="button" class="gallery-ai-chip wiki-file-page" data-path="${_esc(p.path)}" title="${_esc(p.path)}">${_esc(p.title)}</button>`).join('')}`
    : '<span class="wiki-file-used-label">No page links it yet</span>';
  return `<div class="wiki-file-card" data-kind="${_esc(kind)}" data-group="${_esc(info.group)}">
    <div class="wiki-file-head">
      <span class="wiki-file-icon">${fileIcon(info.name)}</span>
      <span class="wiki-file-names"><span class="wiki-file-name" title="${_esc(info.path)}">${_esc(info.name)}</span><span class="wiki-file-meta">${_esc(meta.join(' · '))}</span></span>
      <span class="wiki-file-actions">
        <a class="memory-toolbar-btn wiki-file-download" href="${_esc(info.download_url)}" download="${_esc(info.name)}" title="Download ${_esc(info.name)}">${DOWNLOAD_ICON}<span>Download</span></a>
        ${info.inline ? `<a class="memory-toolbar-btn wiki-file-open" href="${_esc(info.url)}" target="_blank" rel="noopener" title="Open in a new tab">${OPEN_ICON}<span>Open</span></a>` : ''}
        ${kind === 'office' && info.preview.importable ? `<button type="button" class="memory-toolbar-btn wiki-file-import" title="Import its text as a Library document">${IMPORT_ICON}<span>Import as document</span></button>` : ''}
      </span>
    </div>
    <div class="wiki-file-body">${_body(info)}</div>
    <div class="wiki-file-used">${used}</div>
  </div>`;
}

/** Preview data of wiki file ``path``. */
export const fetchFilePreview = (path) => apiJson('/api/vault/file/preview', { query: { path } });

function _wire(host, info, { onOpenPage } = {}) {
  if (window.hljs) host.querySelectorAll('.wiki-file-code code').forEach((b) => { try { window.hljs.highlightElement(b); } catch (_) { /* plain */ } });
  host.querySelectorAll('.wiki-file-page').forEach(b => b.addEventListener('click', (e) => {
    e.preventDefault();
    onOpenPage?.(b.dataset.path);
  }));
  const imp = host.querySelector('.wiki-file-import');
  imp?.addEventListener('click', async () => {
    imp.disabled = true;
    const label = imp.querySelector('span');
    label.textContent = 'Importing…';
    try {
      const doc = await apiJson('/api/vault/file/import-document', { method: 'POST', body: { path: info.path } });
      label.textContent = 'Imported';
      window.uiModule?.showToast?.(`Imported "${doc.title}" into the Library${doc.trusted ? '' : ' (untrusted: from outside)'}`);
    } catch (err) {
      imp.disabled = false;
      label.textContent = 'Import as document';
      (window.uiModule?.showError || window.uiModule?.showToast)?.(err.message || 'Import failed');
    }
  });
}

/** Fill ``box`` with the card of wiki file ``path``; resolves when drawn. */
export async function mountFileCard(box, path, opts = {}) {
  box.innerHTML = loadingHtml('Loading the file…');
  let info;
  try { info = await fetchFilePreview(path); } catch (err) {
    box.innerHTML = errorHtml({ text: err.message || 'The file could not be read', compact: true });
    return null;
  }
  if (!box.isConnected && opts.requireConnected) return null;
  box.innerHTML = fileCardHtml(info);
  _wire(box, info, opts);
  return info;
}

/** Preview dialog for wiki file ``path`` (a link pill to a csv, zip, ...). */
export function openFilePreview(path, opts = {}) {
  const dlg = wikiDialog({ title: String(path || '').split('/').pop(), className: 'wiki-file-dialog' });
  mountFileCard(dlg.body, path, {
    ...opts, onOpenPage: (p) => { dlg.close(null); opts.onOpenPage?.(p); },
  });
  return dlg.done;
}
