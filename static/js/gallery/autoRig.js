import { openPopup } from '../storyboard/popup.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { loadingHtml, errorHtml, errorText } from '../ui/widgets/panelStates.js';

const API = '/api/visuals/autorig';
const KINDS = [['', 'Find out'], ['biped', 'Two legs'], ['quadruped', 'Four legs'], ['bird', 'Bird'], ['plant', 'Plant'], ['object', 'Object']];
const FACING = [['', 'Find out'], ['right', 'Right'], ['left', 'Left']];
const _svg = (n, s = 13) => icon(n, { size: s });

function _label(name) {
  const side = name.endsWith('_r') ? ' (near)' : name.endsWith('_l') ? ' (far)' : '';
  return name.replace(/_[lr]$/, '').replace(/_/g, ' ') + side;
}

function _side(name) {
  return name.endsWith('_r') ? 'is-near' : name.endsWith('_l') ? 'is-far' : 'is-body';
}

/** Open the editor for Gallery item `img` ({id, url | thumb_url, name}); `anchor` = element it opens beside. */
export async function openAutoRig(img, anchor = null) {
  const src = img.url || img.file_url || img.thumb_url || `/api/gallery/image/${encodeURIComponent(img.id)}`;
  const st = { joints: [], kind: '', facing: '', size: [1, 1], names: [], all: [], drag: null, sel: null,
               name: String(img.name || img.prompt || 'Character').replace(/\.[a-z0-9]+$/i, '').slice(0, 40), busy: false };
  const h = openPopup({ anchor: anchor || document.getElementById('gallery-detail-img') || document.body, picture: null,
                        title: 'Auto-rig', label: 'Auto-rig a picture', onCancel: () => h.close() });
  h.pop.classList.add('arig-pop');
  h.body.innerHTML = `<div class="arig">
      <div class="arig-stage"><img class="arig-img" alt="${esc(img.name || 'Picture')}" src="${esc(src)}">
        <svg class="arig-svg" role="group" aria-label="Joints"></svg></div>
      <img class="arig-preview" alt="Test motion on the rig" hidden>
      <div class="arig-status" role="status" aria-live="polite">${loadingHtml('Finding the joints…')}</div>
      <div class="arig-form">
        <label class="gcreate-field"><span>Rig name</span><input type="text" class="settings-input arig-name" maxlength="40" value="${esc(st.name)}"></label>
        <label class="gcreate-field"><span>Kind</span><select class="settings-input arig-kind">${KINDS.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
        <label class="gcreate-field"><span>Faces</span><select class="settings-input arig-facing">${FACING.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
      </div>
      <div class="arig-joints-head"><strong>Joints</strong><span class="arig-hint">Drag a dot to move it. Near-side limbs are red.</span></div>
      <ul class="arig-list"></ul>
      <div class="arig-add"><select class="settings-input arig-add-name" aria-label="Joint to add"></select>
        <button type="button" class="memory-toolbar-btn arig-add-btn">${_svg('plus', 12)}<span>Add joint</span></button></div>
    </div>`;
  h.foot.innerHTML = `<button type="button" class="memory-toolbar-btn" data-arig="suggest" title="Ask again from the picture">${_svg('refresh-cw', 12)}<span>Suggest again</span></button>
    <button type="button" class="memory-toolbar-btn" data-arig="try" title="Play a test walk on these joints">${_svg('play', 12)}<span>Try a motion</span></button>
    <span class="vadj-status"></span>
    <button type="button" class="memory-toolbar-btn" data-arig="cancel">Cancel</button>
    <button type="button" class="memory-toolbar-btn primary" data-arig="save">${_svg('bone', 12)}<span>Save rig</span></button>`;
  const $ = (s) => h.pop.querySelector(s);
  const status = (html) => { $('.arig-status').innerHTML = html; };

  const draw = () => {
    const svg = $('.arig-svg');
    const [W, H] = st.size;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    const by = Object.fromEntries(st.joints.map(j => [j.name, j]));
    const r = Math.max(W, H) / 90;
    const bones = st.joints.filter(j => j.parent && by[j.parent]).map(j => {
      const p = by[j.parent];
      return `<line x1="${p.x}" y1="${p.y}" x2="${j.x}" y2="${j.y}" class="arig-bone" stroke-width="${r / 2.5}"></line>`;
    }).join('');
    const dots = st.joints.map((j, i) => `<circle cx="${j.x}" cy="${j.y}" r="${r}" data-j="${i}" class="arig-dot ${_side(j.name)}${st.sel === i ? ' is-selected' : ''}"
        stroke-width="${r / 3}" tabindex="0" role="button" aria-label="${esc(_label(j.name))}"><title>${esc(_label(j.name))}</title></circle>`).join('');
    svg.innerHTML = bones + dots;
    $('.arig-list').innerHTML = st.joints.map((j, i) => `<li class="arig-row${st.sel === i ? ' is-selected' : ''}" data-j="${i}">
        <span class="arig-swatch ${_side(j.name)}"></span>
        <select class="settings-input arig-rename" data-j="${i}" aria-label="Joint name">${(st.all.length ? st.all : [j.name]).map(n => `<option value="${esc(n)}"${n === j.name ? ' selected' : ''}>${esc(_label(n))}</option>`).join('')}</select>
        <button type="button" class="todo-icon-btn" data-arig="remove" data-j="${i}" title="Remove this joint" aria-label="Remove ${esc(_label(j.name))}">${_svg('x', 12)}</button></li>`).join('');
    const have = new Set(st.joints.map(j => j.name));
    $('.arig-add-name').innerHTML = (st.names.length ? st.names : st.all).filter(n => !have.has(n))
      .map(n => `<option value="${esc(n)}">${esc(_label(n))}</option>`).join('');
  };

  const body = (extra = {}) => ({ image_id: img.id, name: $('.arig-name').value.trim(), kind: $('.arig-kind').value || null,
                                   facing: $('.arig-facing').value || null, joints: st.joints.map(({ name, x, y }) => ({ name, x, y })), ...extra });

  const suggest = async () => {
    status(loadingHtml('Finding the joints…'));
    try {
      const out = await apiJson(`${API}/suggest`, { method: 'POST', body: { image_id: img.id, kind: $('.arig-kind').value || null } });
      Object.assign(st, { joints: out.joints, size: out.size, names: out.names, all: out.all_names, kind: out.kind, sel: null });
      $('.arig-kind').value = out.kind;
      $('.arig-facing').value = out.facing;
      status(`<span>${esc((out.notes || []).join('. '))}</span>`);
      draw();
    } catch (e) { status(errorHtml(`No joints: ${errorText(e)}`)); }
  };

  const busy = (on, text = '') => {
    st.busy = on;
    h.foot.querySelectorAll('button').forEach(b => { if (b.dataset.arig !== 'cancel') b.disabled = on; });
    h.foot.querySelector('.vadj-status').textContent = text;
  };

  const tryMotion = async () => {
    busy(true, 'Rigging…');
    try {
      const out = await apiJson(`${API}/preview`, { method: 'POST', body: body() });
      const pv = $('.arig-preview');
      pv.src = out.image;
      pv.hidden = false;
      $('.arig-stage').hidden = true;
      h.body.scrollTop = 0;
      status(`<span>${esc((out.notes || []).slice(0, 2).join('. '))}</span> <button type="button" class="memory-toolbar-btn" data-arig="back">${_svg('arrow-left', 12)}<span>Back to the joints</span></button>`);
    } catch (e) { status(errorHtml(`No test motion: ${errorText(e)}`)); }
    busy(false);
  };

  const save = async () => {
    const b = body();
    if (!b.name) { $('.arig-name').focus(); status(errorHtml('Give the rig a name.')); return; }
    busy(true, 'Saving…');
    try {
      const out = await apiJson(`${API}/save`, { method: 'POST', body: b });
      window.uiModule?.showToast?.(`Rig saved: ${out.name} (${out.parts} parts). Ask the agent to animate it, or pose it on a storyboard.`);
      h.close();
    } catch (e) { status(errorHtml(`Not saved: ${errorText(e)}`)); busy(false); }
  };

  h.pop.addEventListener('click', (e) => {
    const a = e.target.closest('[data-arig]')?.dataset?.arig;
    if (a === 'cancel') { h.close(); return; }
    if (a === 'suggest') { st.joints = []; suggest(); return; }
    if (a === 'try') { tryMotion(); return; }
    if (a === 'save') { save(); return; }
    if (a === 'back') { $('.arig-preview').hidden = true; $('.arig-stage').hidden = false; status(''); return; }
    if (a === 'remove') { st.joints.splice(Number(e.target.closest('[data-j]').dataset.j), 1); st.sel = null; draw(); return; }
    const row = e.target.closest('.arig-row');
    if (row && !e.target.closest('select, button')) { st.sel = Number(row.dataset.j); draw(); }
  });
  h.pop.addEventListener('change', (e) => {
    if (e.target.matches('.arig-rename')) { st.joints[Number(e.target.dataset.j)].name = e.target.value; draw(); }
    if (e.target.matches('.arig-kind') && !st.busy) { st.joints = []; suggest(); }
  });
  $('.arig-add-btn').addEventListener('click', () => {
    const name = $('.arig-add-name').value;
    if (!name) return;
    const [W, H] = st.size;
    st.joints.push({ name, x: W / 2, y: H / 2, parent: null });
    st.sel = st.joints.length - 1;
    draw();
    status('<span>Drag the new joint into place.</span>');
  });
  const svg = $('.arig-svg');
  const toPic = (ev) => {
    const r = svg.getBoundingClientRect();
    const [W, H] = st.size;
    return [Math.max(0, Math.min(W, (ev.clientX - r.left) / r.width * W)), Math.max(0, Math.min(H, (ev.clientY - r.top) / r.height * H))];
  };
  svg.addEventListener('pointerdown', (e) => {
    const dot = e.target.closest('.arig-dot');
    if (!dot) return;
    e.preventDefault();
    st.drag = Number(dot.dataset.j);
    st.sel = st.drag;
    svg.setPointerCapture?.(e.pointerId);
  });
  svg.addEventListener('pointermove', (e) => {
    if (st.drag == null) return;
    const [x, y] = toPic(e);
    Object.assign(st.joints[st.drag], { x: Math.round(x), y: Math.round(y) });
    draw();
  });
  const end = () => { st.drag = null; };
  svg.addEventListener('pointerup', end);
  svg.addEventListener('pointercancel', end);
  svg.addEventListener('keydown', (e) => {
    const dot = e.target.closest?.('.arig-dot');
    if (!dot || !e.key.startsWith('Arrow')) return;
    e.preventDefault();
    const j = st.joints[Number(dot.dataset.j)];
    const step = e.shiftKey ? 10 : 2;
    if (e.key === 'ArrowLeft') j.x -= step; if (e.key === 'ArrowRight') j.x += step;
    if (e.key === 'ArrowUp') j.y -= step; if (e.key === 'ArrowDown') j.y += step;
    draw();
    svg.querySelector(`.arig-dot[data-j="${dot.dataset.j}"]`)?.focus();
  });
  await suggest();
  return h;
}

export default { openAutoRig };
