import { esc } from './util.js';

const _chip = (h) => `<span class="automation-chip" data-oq-heading="${esc(h)}">${esc(h)}<button type="button" class="role-chip-remove" data-oq-unhead aria-label="Remove ${esc(h)}">×</button></span>`;

function _row(check, types) {
  const t = types.find(x => x.type === check.type) || types[0];
  const param = t?.param;
  let field = '';
  if (param === 'n') {
    field = `<label class="automation-builder-field"><span>N</span>
      <input type="number" class="automation-form-input" data-oq="n" min="1" value="${Number(check.n) || (t.type === 'has_links' ? 1 : '')}"></label>`;
  } else if (param === 'headings') {
    field = `<label class="automation-builder-field is-wide"><span>Headings</span><span class="automation-chips" data-oq-heads>${(check.headings || []).map(_chip).join('')}
      <input type="text" class="automation-form-input automation-builder-time" data-oq="new-heading" maxlength="80" placeholder="Heading" aria-label="Add a heading">
      <button type="button" class="automation-btn" data-oq-addhead>Add</button></span></label>`;
  }
  return `<div class="automation-schedule-builder" data-oq-check>
    <label class="automation-builder-field"><span>Check</span><select class="automation-form-input" data-oq="type">${types.map(x =>
      `<option value="${esc(x.type)}"${x.type === t?.type ? ' selected' : ''}>${esc(x.label)}</option>`).join('')}</select></label>
    ${field}
    <button type="button" class="automation-btn" data-oq-remove>Remove</button></div>`;
}

/** Mount in `box` from the stored automation `src`; `catalogue` = form-info `output_checks`; `onForget` clears the
 * remembered items of a saved automation. */
export function mountQuality(box, src, catalogue, onForget) {
  if (!box) return;
  const types = catalogue?.types || [];
  const max = Number(catalogue?.max) || 8;
  const count = Number(src?.reported_count) || 0;
  box.innerHTML = `
    <label class="automation-check">
      <input type="checkbox" data-oq="self"${src?.self_check ? ' checked' : ''}>
      <span><span>Check the answer before it is sent</span><span class="automation-form-help">The utility model compares each answer with the prompt; a clear miss gets one revision turn. One more model call per run (a revision costs a second turn).</span></span>
    </label>
    <div>
      <div class="automation-form-label">Output checks</div>
      <div data-oq-list>${(src?.output_checks || []).map(c => _row(c, types)).join('')}</div>
      <button type="button" class="automation-btn" data-oq-add${types.length ? '' : ' disabled'}>Add a check</button>
      <div class="automation-form-help">Checked without a model on what the run sends. A failed check gets the revision turn when the answer check is on; otherwise the result is not sent, the run ends partial and counts toward failure alerts.</div>
    </div>
    <label class="automation-check">
      <input type="checkbox" data-oq="norepeat"${src?.no_repeats ? ' checked' : ''}>
      <span><span>No repeats</span><span class="automation-form-help">Remembers the items each run reported (email, link, task) and tells the next run to report only new or changed ones.${count ? ` ${count} remembered. <button type="button" class="automation-btn" data-oq-forget>Forget reported items</button>` : ''}</span></span>
    </label>`;
  const list = box.querySelector('[data-oq-list]');
  const addBtn = box.querySelector('[data-oq-add]');
  const sync = () => { addBtn.disabled = !types.length || list.children.length >= max; };
  addBtn.addEventListener('click', () => {
    list.insertAdjacentHTML('beforeend', _row({ type: types[0].type }, types));
    sync();
  });
  box.addEventListener('change', (e) => {
    const sel = e.target.closest('[data-oq="type"]');
    if (!sel) return;
    const row = sel.closest('[data-oq-check]');
    row.outerHTML = _row({ type: sel.value }, types);
  });
  box.addEventListener('click', (e) => {
    if (e.target.closest('[data-oq-remove]')) { e.target.closest('[data-oq-check]').remove(); sync(); }
    else if (e.target.closest('[data-oq-unhead]')) e.target.closest('[data-oq-heading]')?.remove();
    else if (e.target.closest('[data-oq-addhead]')) {
      const input = e.target.closest('[data-oq-heads]').querySelector('[data-oq="new-heading"]');
      const text = input.value.replace(/\s+/g, ' ').trim();
      if (!text) { input.focus(); return; }
      const heads = [...input.closest('[data-oq-heads]').querySelectorAll('[data-oq-heading]')].map(el => el.dataset.oqHeading.toLowerCase());
      if (!heads.includes(text.toLowerCase())) input.insertAdjacentHTML('beforebegin', _chip(text));
      input.value = '';
    } else if (e.target.closest('[data-oq-forget]') && onForget) {
      const btn = e.target.closest('[data-oq-forget]');
      btn.disabled = true;
      Promise.resolve(onForget()).then(ok => { if (ok !== false) btn.remove(); else btn.disabled = false; });
    }
  });
  sync();
}

/** {self_check, output_checks, no_repeats}; throws (err.field) on a missing number or heading. */
export function readQuality(box) {
  if (!box || !box.querySelector('[data-oq="self"]')) return {};
  const checks = [...box.querySelectorAll('[data-oq-check]')].map(row => {
    const type = row.querySelector('[data-oq="type"]').value;
    const n = row.querySelector('[data-oq="n"]');
    const heads = row.querySelector('[data-oq-heads]');
    if (n) {
      const value = Number(n.value);
      if (!Number.isInteger(value) || value < 1) {
        const err = new Error('An output check needs a whole number of 1 or more.');
        err.field = n;
        throw err;
      }
      return { type, n: value };
    }
    if (heads) {
      const list = [...heads.querySelectorAll('[data-oq-heading]')].map(el => el.dataset.oqHeading);
      if (!list.length) {
        const err = new Error('Add at least one heading to the headings check.');
        err.field = heads.querySelector('[data-oq="new-heading"]');
        throw err;
      }
      return { type, headings: list };
    }
    return { type };
  });
  return {
    self_check: box.querySelector('[data-oq="self"]').checked,
    output_checks: checks,
    no_repeats: box.querySelector('[data-oq="norepeat"]').checked,
  };
}

/** Detail rows ("Answer check", "Output checks", "No repeats") as [label, html]. */
export function qualityRows(automation, describe) {
  const rows = [];
  if (automation.self_check) rows.push(['Answer check', 'Checked against the prompt before it is sent; a miss gets one revision']);
  if ((automation.output_checks || []).length) rows.push(['Output checks', esc(automation.output_checks.map(describe).join('; '))]);
  if (automation.no_repeats) {
    rows.push(['No repeats', `${esc(automation.reported_count || 0)} reported items remembered`
      + (automation.reported_count ? ' <button type="button" class="automation-btn" data-act="forget-reported">Forget reported items</button>' : '')]);
  }
  return rows;
}

/** One check in words (same wording as the server's describe). */
export function describeCheck(c) {
  const n = Number(c.n);
  switch (c.type) {
    case 'not_empty': return 'not empty';
    case 'max_words': return `at most ${n} words`;
    case 'max_chars': return `at most ${n} characters`;
    case 'min_items': return `at least ${n} list items`;
    case 'has_links': return `at least ${n} link${n === 1 ? '' : 's'}`;
    case 'valid_json': return 'valid JSON';
    case 'headings': return `headings ${(c.headings || []).join(', ')}`;
    default: return String(c.type || '');
  }
}
