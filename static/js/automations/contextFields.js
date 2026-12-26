import { esc } from './util.js';

function _page(target) {
  const t = String(target || '');
  return t.toLowerCase().startsWith('note:') ? t.slice(5) : t;
}

/** Mount in `box` from the stored automation `src`. */
export function mountContext(box, src) {
  if (!box) return;
  const page = _page(src?.reply_note);
  box.innerHTML = `
    <label class="automation-check">
      <input type="checkbox" data-ctx="gather"${src?.gather_context ? ' checked' : ''}>
      <span><span>Gather related knowledge</span><span class="automation-form-help">Before each run, wiki pages, entities and memories that match this automation's topic are added to its context (kept short). Replaces "Use relevant memories" while on.</span></span>
    </label>
    <label class="automation-check">
      <input type="checkbox" data-ctx="since-viewed"${src?.since_viewed ? ' checked' : ''}>
      <span><span>Changes since I last looked</span><span class="automation-form-help">Before each run, what changed on wiki pages, notes, entities, automation results and research reports you opened before, since you last opened each, is added to its context with that date.</span></span>
    </label>
    <label class="automation-check">
      <input type="checkbox" data-ctx="note-on"${page ? ' checked' : ''}>
      <span><span>Save my replies to a wiki page</span><span class="automation-form-help">Each reply you write on one of its runs is added to the page with the date and the question it answered. A missing page is created; "daily" = today's daily note.</span></span>
    </label>
    <div data-ctx-note${page ? '' : ' hidden'}>
      <label class="automation-form-label" for="automation-form-reply-note">Page</label>
      <input type="text" id="automation-form-reply-note" class="automation-form-input" data-ctx="note" maxlength="200" spellcheck="false" value="${esc(page)}" placeholder="e.g. Work log">
    </div>`;
  box.addEventListener('change', (e) => {
    if (e.target.closest('[data-ctx="note-on"]')) {
      const wrap = box.querySelector('[data-ctx-note]');
      wrap.hidden = !e.target.checked;
      if (e.target.checked) wrap.querySelector('input')?.focus();
    }
  });
}

/** {gather_context, since_viewed, reply_note} ("" clears); throws (err.field) when the page is missing. */
export function readContext(box) {
  if (!box || !box.querySelector('[data-ctx="gather"]')) return {};
  const on = box.querySelector('[data-ctx="note-on"]').checked;
  const input = box.querySelector('[data-ctx="note"]');
  const page = input.value.replace(/\s+/g, ' ').trim();
  if (on && !page) {
    const err = new Error('Enter the wiki page for your replies, e.g. Work log, or untick the box.');
    err.field = input;
    throw err;
  }
  return { gather_context: box.querySelector('[data-ctx="gather"]').checked,
    since_viewed: !!box.querySelector('[data-ctx="since-viewed"]')?.checked, reply_note: on ? `note:${page}` : '' };
}
