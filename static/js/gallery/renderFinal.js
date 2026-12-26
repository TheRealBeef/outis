import { apiJson } from '../ui/boot/http.js';
import { icon } from '../ui/widgets/icons.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';

export const DRAFT_TAG = 'draft';

/** True for a Gallery row that is a visual-tool draft render (tags carry DRAFT_TAG). */
export function isDraftRow(row) {
  if (!row || !String(row.model || '').startsWith('make_visual')) return false;
  return String(row.tags || '').split(',').map(t => t.trim()).includes(DRAFT_TAG);
}

export function draftBadgeHtml() {
  return '<span class="gallery-card-badge vis-draft-badge" title="Draft render: smaller and fewer frames per second">Draft</span>';
}

export function renderFinalButtonHtml(id, cls = '') {
  const safe = String(id || '').replace(/[^A-Za-z0-9_-]/g, '');
  return `<button type="button" class="memory-toolbar-btn vis-render-final ${cls}" data-render-final="${safe}" `
    + `title="Render the full-size, full-frame-rate version in place (the draft goes to the Trash)">`
    + `${icon('clapperboard', { size: 12 })} Render final</button>`;
}

/**
 * Render final for `id`. `onDone(out)` gets the new result (image_url, draft false, undo);
 * returns the result or null when it failed (error shown).
 */
export async function renderFinal(id, btn, onDone) {
  if (btn) { btn.disabled = true; btn.classList.add('is-busy'); btn.textContent = 'Rendering final…'; }
  try {
    const out = await apiJson(`/api/visuals/${encodeURIComponent(id)}/final`, { method: 'POST', body: {}, fallback: 'Could not render the final version' });
    onDone?.(out);
    uiModule.showToast?.('Final version rendered');
    return out;
  } catch (err) {
    (uiModule.showError || uiModule.showToast)?.(err.message || 'Could not render the final version');
    if (btn) { btn.disabled = false; btn.classList.remove('is-busy'); btn.innerHTML = `${icon('clapperboard', { size: 12 })} Render final`; }
    return null;
  }
}

/** Undo of a Render final: the draft back in place. */
export async function undoFinal(undo) {
  await apiJson('/api/visuals/adjust/undo', { body: { undo }, fallback: 'Could not undo' });
}

/** Chat image card: badge in the role line + Render final in the actions; Undo after. */
export function addDraftControls(wrap, imageId) {
  if (!wrap || !imageId || wrap.querySelector('.vis-render-final')) return;
  const actions = wrap.querySelector('.msg-actions') || wrap;
  if (!actions.querySelector('.vis-draft-badge')) actions.insertAdjacentHTML('beforeend', draftBadgeHtml());
  actions.insertAdjacentHTML('beforeend', renderFinalButtonHtml(imageId));
  const btn = actions.querySelector('.vis-render-final');
  btn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const img = wrap.querySelector('img.generated-image');
    const before = img?.getAttribute('src') || '';
    await renderFinal(imageId, btn, (out) => {
      if (img && out.image_url) img.src = out.image_url;
      wrap.dataset.imageUrl = out.image_url || wrap.dataset.imageUrl || '';
      wrap.querySelector('.vis-draft-badge')?.remove();
      btn.remove();
      if (out.undo) _undoButton(wrap, actions, out.undo, before, imageId);
    });
  });
}

function _undoButton(wrap, actions, undo, prevUrl, imageId) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'memory-toolbar-btn vis-final-undo';
  b.innerHTML = `${icon('undo-2', { size: 12 })} Undo final`;
  b.title = 'Put the draft back';
  b.addEventListener('click', async (e) => {
    e.stopPropagation();
    b.disabled = true;
    try {
      await undoFinal(undo);
      const img = wrap.querySelector('img.generated-image');
      if (img && prevUrl) img.src = `${prevUrl.split('&v=')[0]}&v=undo${Date.now()}`;
      b.remove();
      addDraftControls(wrap, imageId);
      uiModule.showToast?.('Draft back');
    } catch (err) {
      b.disabled = false;
      (uiModule.showError || uiModule.showToast)?.(err.message || 'Could not undo');
    }
  });
  actions.appendChild(b);
}
