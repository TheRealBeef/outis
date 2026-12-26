// Wizard dialog: steps, preview, review, finish; chat hand-off. Branching `when` steps; per-tab draft (secrets
// never stored).

import { buildAskForm, answerText } from '../../agent/askUserForm.js';
import { registerEscapeLayer } from '../../ui/window/escMenuStack.js';
import { trapTab } from '../../ui/widgets/focusTrap.js';
import { errorText as _plain, loadingHtml } from '../../ui/widgets/panelStates.js';
import { renderStepStrip } from './stepStrip.js';
import { mountStarterGallery, resolveStarter, starterFormDraft, starterKickoff } from './starterGallery.js';
import { FINISHERS, STEP_PREPARERS } from './finishers.js';
import { startChatWizard } from './chatWizard.js';
import { icon } from '../../ui/widgets/icons.js';
import { esc as _esc } from '../../ui/widgets/escape.js';
import { el } from '../../ui/widgets/dom.js';
import { ApiError, apiJson } from '../../ui/boot/http.js';
import { session } from '../../ui/boot/storage.js';

const CUSTOM_STEPS = {};
const CUSTOM_REVIEWS = {};
const CUSTOM_PREVIEWS = {};

const _defs = new Map();
const CLOSE_SVG = icon('x', { size: 14 });
let _open = null;
const DRAFT_PREFIX = 'outis-wizard-draft:';
const DRAFT_MAX_AGE_MS = 12 * 3600 * 1000;

window.addEventListener('outis:wizards-changed', () => _defs.clear());


const _empty = (v) => v == null || v === '' || (Array.isArray(v) && !v.length);

export async function loadWizard(id) {
  if (_defs.has(id)) return _defs.get(id);
  let def;
  try {
    def = await apiJson('/api/wizards/' + encodeURIComponent(id), { fallback: 'Wizard not loaded' });
  } catch (e) {
    if (e.status === 404) throw new ApiError(`No wizard called "${id}".`, 404, e.data);
    throw e;
  }
  _defs.set(id, def);
  return def;
}

export async function listWizards() {
  return (await apiJson('/api/wizards', { fallback: 'Wizards not loaded' })).wizards || [];
}

/** Launch button label for `def`. */
export function launcherLabel(def) {
  if (def?.kind === 'setup') return 'Set up…';
  return def?.has_model ? 'New with assistant' : 'New (guided)';
}

/** Step applies to answers? (mirrors src/settings/wizards.step_shown) */
export function stepShown(step, answers = {}) {
  const when = step && step.when;
  if (!when) return true;
  const wanted = Array.isArray(when.is) ? when.is : [when.is];
  const v = answers[when.question];
  return (Array.isArray(v) ? v : [v]).some((x) => wanted.includes(x));
}

/** Answers with untouched defaults filled in. */
function _withDefaults(def, answers) {
  const out = {};
  (def.steps || []).forEach((s) => (s.questions || []).forEach((q) => {
    if (!_empty(q.default)) out[q.id] = q.default;
  }));
  Object.entries(answers || {}).forEach(([k, v]) => { if (!_empty(v)) out[k] = v; });
  return out;
}

/** Steps this dialog runs; chat wizard stops before model steps. */
export function dialogSteps(def, answers = {}) {
  const given = _withDefaults(def, answers);
  const steps = (def.steps || []).filter((s) => stepShown(s, given));
  if (def.runs_in !== 'chat') return steps.filter((s) => s.mode !== 'review');
  const out = [];
  for (const s of steps) {
    if (s.mode === 'model' || s.mode === 'review') break;
    out.push(s);
  }
  return out;
}

// ── per-tab draft ───────────────────────────────────────────────

function _secretIds(def) {
  const out = new Set();
  (def.steps || []).forEach((s) => (s.questions || []).forEach((q) => { if (q.secret) out.add(q.id); }));
  return out;
}

function _saveDraft(def, answers, stepId) {
  const secret = _secretIds(def);
  const kept = {};
  Object.entries(answers).forEach(([k, v]) => { if (!secret.has(k) && !_empty(v)) kept[k] = v; });
  if (!Object.keys(kept).length) session.remove(DRAFT_PREFIX + def.id);
  else session.setJSON(DRAFT_PREFIX + def.id, { answers: kept, step: stepId || '', at: Date.now() });
}

function _loadDraft(def) {
  const raw = session.getJSON(DRAFT_PREFIX + def.id, null);
  if (!raw || !raw.answers || typeof raw.answers !== 'object' || Date.now() - Number(raw.at || 0) > DRAFT_MAX_AGE_MS) return null;
  const secret = _secretIds(def);
  const answers = {};
  Object.entries(raw.answers).forEach(([k, v]) => { if (!secret.has(k)) answers[k] = v; });
  return Object.keys(answers).length ? { answers, step: String(raw.step || '') } : null;
}

export function clearDraft(id) {
  session.remove(DRAFT_PREFIX + id);
}

// ── dialog shell ────────────────────────────────────────────────

function _dialog(title, onClosed = null) {
  _open?.close();
  const overlay = el('div', 'modal rp-dialog-overlay wizard-overlay');
  overlay.setAttribute('role', 'dialog');
  overlay.setAttribute('aria-modal', 'true');
  overlay.setAttribute('aria-label', title);
  const box = el('div', 'modal-content rp-dialog rp-dialog-wide wizard-dialog');
  box.innerHTML = `<div class="modal-header"><h4>${_esc(title)}</h4><button type="button" class="close-btn" data-wizard-close aria-label="Close" title="Close">${CLOSE_SVG}</button></div>`;
  const strip = el('div', 'wizard-dialog-strip');
  const main = el('div', 'wizard-dialog-main');
  const body = el('div', 'wizard-dialog-body');
  const aside = el('aside', 'wizard-preview');
  aside.setAttribute('aria-label', 'Preview');
  main.append(body, aside);
  const foot = el('div', 'wizard-dialog-foot');
  const error = el('span', 'rp-dialog-error wizard-error');
  error.setAttribute('role', 'alert');
  error.hidden = true;
  foot.appendChild(error);
  box.append(strip, main, foot);
  overlay.appendChild(box);
  const prevFocus = document.activeElement;
  const untrap = trapTab(overlay, box);
  // One escape-stack layer; upper layers close first. Escape, close, backdrop confirm before dropping answers.
  let unregEsc = null;
  let asking = false;
  const handle = { overlay, close, requestClose, dirty: () => false, onDiscard: null };
  const armEsc = () => {
    unregEsc?.();
    unregEsc = registerEscapeLayer(() => { unregEsc = null; requestClose(); },
      () => overlay.isConnected && _open?.overlay === overlay);
  };
  function close() {
    if (_open?.overlay !== overlay) return;
    _open = null;
    unregEsc?.();
    unregEsc = null;
    untrap();
    overlay.remove();
    try { prevFocus?.focus?.(); } catch (_) {}
    try { onClosed?.(); } catch (_) {}
  }
  async function requestClose() {
    if (_open?.overlay !== overlay || asking) return;
    let dirty = false;
    try { dirty = !!handle.dirty(); } catch (_) {}
    if (!dirty) { close(); return; }
    asking = true;
    let ok;
    try {
      ok = await window.styledConfirm('Close it? The answers given so far are lost.',
        { title: 'Discard answers', confirmText: 'Discard', cancelText: 'Keep going', danger: true });
    } finally { asking = false; }
    if (ok) { try { handle.onDiscard?.(); } catch (_) {} close(); }
    else if (_open?.overlay === overlay) armEsc();
  }
  box.querySelector('[data-wizard-close]').addEventListener('click', () => requestClose());
  overlay.addEventListener('click', (e) => { if (e.target === overlay) requestClose(); });
  document.body.appendChild(overlay);
  armEsc();
  _open = handle;
  return Object.assign(handle, { box, strip, body, aside, foot, error });
}

function _previewValue(field, answers) {
  const v = answers[field.from];
  if (_empty(v)) return '';
  if (field.secret) return '(hidden)';
  return answerText({ kind: Array.isArray(v) ? 'multi' : 'text' }, v);
}

function _renderPreview(aside, def, answers) {
  const p = def.preview || {};
  aside.innerHTML = '';
  if (p.kind === 'custom' && CUSTOM_PREVIEWS[p.renderer]) {
    aside.hidden = false;
    CUSTOM_PREVIEWS[p.renderer](aside, aside._wizardCtx || { def, answers, shared: {} });
    return;
  }
  if (p.kind !== 'fields') { aside.hidden = true; return; }
  aside.hidden = false;
  const live = new Set();
  const preset = {};
  dialogSteps(def, answers).forEach((s) => (s.questions || []).forEach((q) => {
    live.add(q.id);
    if (!_empty(q.default) && !q.secret) preset[q.id] = q.default;
  }));
  answers = { ...preset, ...Object.fromEntries(Object.entries(answers).filter(([, v]) => !_empty(v))) };
  aside.appendChild(el('div', 'wizard-preview-title', p.title || def.title));
  const dl = el('dl', 'draft-card-fields wizard-preview-fields');
  let any = false;
  (p.fields || []).filter((f) => live.has(f.from)).forEach((f) => {
    const value = _previewValue(f, answers);
    dl.appendChild(el('dt', 'draft-card-label', f.label));
    const dd = el('dd', 'draft-card-value' + (value ? '' : ' wizard-preview-empty'), value || 'Not set');
    dd.dataset.field = f.from;
    dl.appendChild(dd);
    any = any || !!value;
  });
  aside.appendChild(dl);
  aside.appendChild(el('div', 'wizard-note', any ? 'Nothing is saved until you finish.' : 'Fills in as you answer.'));
}

/**
 * Open wizard `id`; resolves once shown (or null).
 * Options: `answers`, `startAt`, `onStarterForm(draft)`, `beforeChat()`, `allowHidden`, `onClose()`.
 */
export async function openWizard(id, opts = {}) {
  let def;
  try {
    def = await loadWizard(id);
  } catch (e) {
    window.uiModule?.showToast?.(_plain(e, 'This could not be opened.'));
    return null;
  }
  if (def.available === false) {
    window.uiModule?.showToast?.(def.unavailable_note || 'Coming soon.');
    return null;
  }
  const formOnly = !!def.hidden && !!opts.onStarterForm;
  if (def.hidden && !opts.allowHidden && !formOnly) {
    window.uiModule?.showToast?.(`"${def.title}" is hidden. Show it again in Settings > Set up > Wizards.`);
    return null;
  }
  const onClose = () => {
    if (def.kind === 'setup') {
      try { window.dispatchEvent(new CustomEvent('outis-integrations-changed', { detail: { wizard: def.id } })); } catch (_) {}
    }
    if (typeof opts.onClose === 'function') opts.onClose();
  };
  const d = _dialog(formOnly ? 'Automation starters' : (opts.title || def.title), onClose);
  d.box.dataset.wizard = def.id;
  d.box.dataset.kind = def.kind || '';
  const answers = { ...(opts.answers && typeof opts.answers === 'object' ? opts.answers : {}) };
  let current = '';
  let restored = null;
  if (!opts.answers && !formOnly) {
    restored = _loadDraft(def);
    if (restored) Object.assign(answers, restored.answers);
  }
  const _sig = (a) => JSON.stringify(Object.keys(a).sort().filter((k) => !_empty(a[k])).map((k) => [k, a[k]]));
  const seed = _sig(opts.answers && typeof opts.answers === 'object' ? opts.answers : {});
  d.dirty = () => _sig(answers) !== seed;
  d.onDiscard = () => clearDraft(def.id);
  const ctx = {
    def, answers, shared: {},
    refreshPreview: () => { _renderPreview(d.aside, def, answers); _saveDraft(def, answers, current); },
    setError: (msg) => showError(msg),
  };
  d.aside._wizardCtx = ctx;

  const steps = () => dialogSteps(def, answers);
  const indexOf = (sid) => steps().findIndex((s) => s.id === sid);

  function showError(msg, actions = []) {
    d.error.textContent = msg || '';
    d.error.hidden = !msg;
    d.foot.querySelectorAll('.wizard-error-action').forEach((n) => n.remove());
    (actions || []).forEach((a) => {
      const b = el('button', 'memory-toolbar-btn wizard-error-action', a.label);
      b.type = 'button';
      b.addEventListener('click', async () => {
        b.disabled = true;
        try {
          const out = await a.run();
          clearDraft(def.id);
          doneStep(out || { message: '' });
        } catch (e) {
          b.disabled = false;
          showError(_plain(e), e.actions || []);
        }
      });
      d.error.after(b);
    });
  }

  function strip(stepId) {
    const all = (def.steps || []).filter((s) => stepShown(s, _withDefaults(def, answers)));
    const at = Math.max(0, all.findIndex((s) => s.id === stepId));
    renderStepStrip(d.strip, all.map((s) => ({ id: s.id, label: s.label })), at, {});
  }

  function backButton(onClick) {
    const b = el('button', 'memory-toolbar-btn wizard-back');
    b.type = 'button';
    b.textContent = 'Back';
    b.addEventListener('click', onClick);
    return b;
  }

  function cancelButton() {
    const b = el('button', 'memory-toolbar-btn wizard-cancel');
    b.type = 'button';
    b.textContent = 'Cancel';
    b.addEventListener('click', () => d.requestClose());
    return b;
  }

  function footActions(...buttons) {
    d.foot.querySelectorAll('.wizard-foot-btn').forEach((n) => n.remove());
    buttons.filter(Boolean).forEach((b) => { b.classList.add('wizard-foot-btn'); d.foot.appendChild(b); });
  }

  async function handOff(text, extra = {}) {
    showError('');
    clearDraft(def.id);
    d.close();
    try { opts.beforeChat?.(); } catch (_) {}
    await startChatWizard(def.id, { text, ...extra });
  }

  function restoredNote() {
    if (!restored) return null;
    const row = el('div', 'wizard-restored');
    row.appendChild(el('span', 'wizard-note', 'Your earlier answers are back' +
      (_secretIds(def).size ? ' (passwords and tokens are asked again).' : '.')));
    const again = el('button', 'memory-toolbar-btn wizard-start-over', 'Start over');
    again.type = 'button';
    again.addEventListener('click', () => {
      Object.keys(answers).forEach((k) => delete answers[k]);
      Object.assign(answers, opts.answers || {});
      restored = null;
      clearDraft(def.id);
      show(steps()[0]?.id);
    });
    row.appendChild(again);
    return row;
  }

  function show(stepId) {
    const list = steps();
    const step = list.find((s) => s.id === stepId) || list[0];
    showError('');
    footActions();
    if (!step) { finishStep(); return; }
    current = step.id;
    const i = list.indexOf(step);
    strip(step.id);
    d.body.innerHTML = '';
    d.body.dataset.step = step.id;
    _renderPreview(d.aside, def, answers);
    if (step.mode === 'starters') {
      d.aside.hidden = true;
      if (formOnly) d.strip.hidden = true;
      const common = {
        start: opts.galleryStart || '',
        onStage: (stage, starter) => {
          const asks = stage === 'details' && (starter?.questions || []).some((q) => q.kind === 'schedule' || q.kind === 'datetime');
          const at = asks ? (def.steps || []).find((s) => s.id === 'trigger') : null;
          strip(at ? at.id : step.id);
        },
        onSetup: opts.onSetup ? (tab) => { d.close(); opts.onSetup(tab); } : null,
      };
      mountStarterGallery(d.body, formOnly ? {
        ...common,
        primaryLabel: 'Open in the form',
        onPick: (starter, values) => {
          d.close();
          opts.onStarterForm(starterFormDraft(resolveStarter(starter, values)), starter);
        },
      } : {
        ...common,
        primaryLabel: 'Continue with assistant',
        secondaryLabel: opts.onStarterForm ? 'Open in the form' : '',
        onPick: (starter, values, how) => {
          if (how === 'secondary' && opts.onStarterForm) {
            d.close();
            opts.onStarterForm(starterFormDraft(resolveStarter(starter, values)), starter);
            return;
          }
          handOff(starterKickoff(starter, values), { starter: starter.id, answers: values });
        },
        onDescribe: (text) => handOff(text),
      });
      return;
    }
    const prep = step.prepare && STEP_PREPARERS[step.prepare];
    let prepared = null;
    if (prep) {
      const cache = ctx.shared.prepared || (ctx.shared.prepared = {});
      const key = `${step.id}:${prep.key(answers)}`;
      if (!(key in cache)) {
        d.body.innerHTML = loadingHtml(prep.loading || 'Asking the host for its models…');
        footActions(i > 0 ? backButton(() => show(list[i - 1].id)) : cancelButton());
        Promise.resolve().then(() => prep.load(step, answers)).catch(() => null).then((qs) => {
          cache[key] = Array.isArray(qs) ? qs : null;
          if (current === step.id && d.body.dataset.step === step.id && d.body.isConnected) show(step.id);
        });
        return;
      }
      prepared = cache[key];
    }
    const note = restoredNote();
    if (note) d.body.appendChild(note);
    if (step.mode === 'custom') {
      const card = el('div', 'wizard-step-card wizard-custom-step');
      card.dataset.step = step.id;
      d.body.appendChild(card);
      const r = CUSTOM_STEPS[step.renderer];
      const next = el('button', 'confirm-btn confirm-btn-primary wizard-next', i === list.length - 1 ? 'Review' : 'Next');
      next.type = 'button';
      next.addEventListener('click', async () => {
        showError('');
        try { if (r?.leave && (await r.leave(ctx)) === false) return; } catch (e) { showError(_plain(e)); return; }
        restored = null;
        const after = steps();
        const nxt = after[after.findIndex((s) => s.id === step.id) + 1];
        _saveDraft(def, answers, nxt ? nxt.id : 'review');
        if (nxt) show(nxt.id); else finishStep();
      });
      footActions(i > 0 ? backButton(() => show(list[i - 1].id)) : cancelButton(), next);
      Promise.resolve(r ? r.mount(card, ctx) : null)
        .then(() => { try { (card.querySelector('input, select') || next).focus({ preventScroll: true }); } catch (_) {} })
        .catch((e) => showError(_plain(e)));
      return;
    }
    const card = el('div', 'wizard-step-card');
    card.dataset.step = step.id;
    const lastDialogStep = i === list.length - 1;
    const nextLabel = lastDialogStep
      ? (def.runs_in === 'chat' ? (def.finish?.label || 'Continue in chat') : 'Review')
      : 'Next';
    const questions = (prepared || step.questions || []).map((q) => (_empty(answers[q.id]) ? q : { ...q, default: answers[q.id] }));
    buildAskForm(card, { questions, layout: 'stack' }, {
      html: _esc, review: false, submitLabel: nextLabel,
      onChange: (vals) => {
        if (!card.isConnected) return;
        Object.assign(answers, vals);
        _renderPreview(d.aside, def, answers);
        strip(step.id);
        _saveDraft(def, answers, step.id);
      },
      send: () => {
        Object.assign(answers, card._askFormValues?.() || {});
        restored = null;
        const after = steps();
        const next = after[after.findIndex((s) => s.id === step.id) + 1];
        _saveDraft(def, answers, next ? next.id : 'review');
        if (next) show(next.id); else finishStep();
      },
    });
    d.body.appendChild(card);
    const nav = card.querySelector('.ask-form-nav');
    const primary = nav?.querySelector('.ask-form-primary');
    footActions(i > 0 ? backButton(() => show(list[i - 1].id)) : cancelButton(), primary);
    if (nav && primary && ![...nav.children].some((n) => !n.hidden)) nav.hidden = true;
    requestAnimationFrame(() => {
      try { card.querySelector('input, textarea, select, button')?.focus({ preventScroll: true }); } catch (_) {}
    });
  }

  /** Answers of applicable steps only. */
  function liveAnswers() {
    const all = new Set();
    const live = new Set();
    (def.steps || []).forEach((s) => (s.questions || []).forEach((q) => all.add(q.id)));
    steps().forEach((s) => (s.questions || []).forEach((q) => live.add(q.id)));
    const out = {};
    Object.entries(answers).forEach(([k, v]) => { if (live.has(k) || !all.has(k)) out[k] = v; });
    return out;
  }

  function finishStep() {
    if (def.runs_in === 'chat') {
      runFinish();
      return;
    }
    const review = (def.steps || []).find((s) => s.mode === 'review');
    current = review?.id || 'review';
    strip(current);
    d.body.innerHTML = '';
    d.body.dataset.step = current;
    _renderPreview(d.aside, def, answers);
    d.aside.hidden = true;
    if (restored) { const note = restoredNote(); if (note) d.body.appendChild(note); }
    if (review?.renderer && CUSTOM_REVIEWS[review.renderer]) {
      d.aside.hidden = false;
      const card = el('div', 'wizard-review wizard-custom-review');
      d.body.appendChild(card);
      const goBtn = el('button', 'confirm-btn confirm-btn-primary wizard-finish', def.finish?.label || 'Finish');
      goBtn.type = 'button';
      goBtn.disabled = true;
      goBtn.addEventListener('click', () => runFinish(goBtn));
      const all = steps();
      footActions(backButton(() => show(all[all.length - 1]?.id)), goBtn);
      CUSTOM_REVIEWS[review.renderer].mount(card, ctx)
        .then((out) => { goBtn.disabled = !(out && out.canFinish); if (!goBtn.disabled) goBtn.focus({ preventScroll: true }); })
        .catch((e) => showError(_plain(e)));
      return;
    }
    const list = el('div', 'ask-form-review wizard-review');
    list.appendChild(el('div', 'ask-form-review-head', 'Check before it is made'));
    let missing = null;
    steps().forEach((s) => {
      (s.questions || []).forEach((q) => {
        const row = el('div', 'ask-form-review-row');
        row.appendChild(el('div', 'ask-form-review-q', q.question));
        const v = answers[q.id];
        if (q.required !== false && _empty(v) && !missing) missing = s.id;
        row.appendChild(el('div', 'ask-form-review-a', q.secret && !_empty(v) ? '(hidden)' : answerText(q, v)));
        const edit = el('button', 'ask-form-edit', 'Edit');
        edit.type = 'button';
        edit.setAttribute('aria-label', `Edit: ${q.question}`);
        edit.addEventListener('click', () => show(s.id));
        row.appendChild(edit);
        list.appendChild(row);
      });
    });
    d.body.appendChild(list);
    const go = el('button', 'confirm-btn confirm-btn-primary wizard-finish', def.finish?.label || 'Finish');
    go.type = 'button';
    go.addEventListener('click', () => {
      // Required answer lost on reload (password): ask again.
      if (missing) { show(missing); return; }
      runFinish(go);
    });
    const list2 = steps();
    footActions(backButton(() => show(list2[list2.length - 1]?.id)), go);
    try { go.focus({ preventScroll: true }); } catch (_) {}
  }

  /** End screen: what was made, where. */
  function doneStep(out) {
    if (!out?.message) {
      d.close();
      if (typeof out?.after === 'function') out.after();
      return;
    }
    d.dirty = () => false;
    d.onDiscard = null;
    showError('');
    d.aside.hidden = true;
    const all = (def.steps || []).filter((s) => stepShown(s, _withDefaults(def, answers)));
    renderStepStrip(d.strip, all.map((s) => ({ id: s.id, label: s.label })), all.length, {});
    d.strip.querySelectorAll('.wizard-strip-step').forEach((n) => { n.classList.remove('is-current'); n.classList.add('is-done'); });
    const where = d.strip.querySelector('.wizard-strip-where');
    if (where) where.textContent = 'Done';
    d.body.innerHTML = '';
    d.body.dataset.step = 'done';
    const box = el('div', 'wizard-done');
    box.setAttribute('role', 'status');
    box.appendChild(el('div', 'wizard-done-title', out.title || 'Done'));
    box.appendChild(el('div', 'wizard-done-text', out.message));
    d.body.appendChild(box);
    const closeBtn = el('button', 'memory-toolbar-btn wizard-done-close', 'Close');
    closeBtn.type = 'button';
    closeBtn.addEventListener('click', () => d.close());
    let openBtn = null;
    if (typeof out.after === 'function') {
      openBtn = el('button', 'confirm-btn confirm-btn-primary wizard-done-open', out.afterLabel || 'Open');
      openBtn.type = 'button';
      openBtn.addEventListener('click', () => { d.close(); out.after(); });
    }
    footActions(closeBtn, openBtn);
    try { (openBtn || closeBtn).focus({ preventScroll: true }); } catch (_) {}
  }

  async function runFinish(btn) {
    const handler = FINISHERS[def.finish?.handler || 'none'];
    if (!handler) { showError('This cannot finish here.'); return; }
    if (btn) btn.disabled = true;
    showError('');
    try {
      const out = await handler(def, liveAnswers(), ctx);
      clearDraft(def.id);
      doneStep(out);
    } catch (e) {
      // Partly saved: refinish would duplicate.
      if (btn) btn.disabled = !!e.partial;
      showError(_plain(e), e.actions || []);
    }
  }

  let first = opts.startAt && indexOf(opts.startAt) >= 0 ? opts.startAt : steps()[0]?.id;
  if (restored && restored.step) {
    const list = steps();
    const secret = _secretIds(def);
    const needs = list.find((s) => (s.questions || []).some((q) => secret.has(q.id) && q.required !== false));
    const at = restored.step === 'review' ? list.length : indexOf(restored.step);
    const stop = needs ? list.indexOf(needs) : -1;
    if (stop >= 0 && (at < 0 || at > stop)) first = needs.id;
    else if (restored.step === 'review') first = '__review__';
    else if (at >= 0) first = restored.step;
  }
  if (first === '__review__') finishStep(); else show(first);
  return d;
}

/** Small chooser between wizards. */
export async function openWizardPicker(ids, { title = 'Wizards', kind = '' } = {}) {
  let all;
  try { all = await listWizards(); } catch (e) { window.uiModule?.showToast?.(_plain(e, 'The list could not be loaded.')); return null; }
  const wanted = (Array.isArray(ids) && ids.length ? all.filter((w) => ids.includes(w.id)) : all)
    .filter((w) => !w.hidden && (!kind || (w.kind || 'create') === kind));
  const d = _dialog(title);
  d.aside.hidden = true;
  d.strip.hidden = true;
  if (!wanted.length) {
    d.body.appendChild(el('div', 'wizard-note', kind === 'setup' ? 'Nothing to set up here.'
      : 'No wizards here. Hidden ones come back in Settings > Set up > Wizards.'));
    return d;
  }
  const groups = [['setup', 'Set up'], ['create', 'Create']]
    .map(([kind, label]) => [label, wanted.filter((w) => (w.kind || 'create') === kind)])
    .filter(([, items]) => items.length);
  groups.forEach(([label, items]) => {
    if (groups.length > 1) d.body.appendChild(el('div', 'wizard-gallery-heading wizard-picker-group', label));
    const grid = el('div', 'ask-form-cards wizard-gallery-grid');
    items.forEach((w) => {
      const b = el('button', 'ask-form-card wizard-gallery-card' + (w.available === false ? ' is-disabled' : ''));
      b.type = 'button';
      b.dataset.wizard = w.id;
      b.dataset.kind = w.kind || '';
      const text = el('span', 'wizard-gallery-text');
      text.appendChild(el('span', 'ask-user-option-label wizard-gallery-title', w.title));
      text.appendChild(el('span', 'ask-user-option-desc', w.available === false ? (w.unavailable_note || 'Coming soon.') : w.description));
      b.appendChild(text);
      if (w.available === false) b.setAttribute('aria-disabled', 'true');
      b.addEventListener('click', () => {
        if (w.available === false) { window.uiModule?.showToast?.(w.unavailable_note || 'Coming soon.'); return; }
        d.close();
        openWizard(w.id);
      });
      grid.appendChild(b);
    });
    d.body.appendChild(grid);
  });
  return d;
}

const wizardRunner = { openWizard, openWizardPicker, loadWizard, listWizards, dialogSteps, stepShown, launcherLabel, clearDraft };
window.wizardRunner = wizardRunner;
export default wizardRunner;
