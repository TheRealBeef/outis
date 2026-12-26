import { fmtDate, fmtDateTime } from '../ui/widgets/fmtTime.js';
import { el, compactTable, settingRow } from './kit.js';
import { btn } from '../ui/widgets/dom.js';
import { errorText, friendlyError, renderLoading, renderError } from '../ui/widgets/panelStates.js';
import { emitSettingsChanged } from './bus.js';
import { formatSettingsBuildInfo } from './sidebar.js';
import { BRAND_NAME, UPSTREAM_NAME, UPSTREAM_URL, LICENSE_NAME, LICENSE_URL } from '../ui/theme/branding.js';
import { icon } from '../ui/widgets/icons.js';
import { VISUAL_ROWS } from './visualDefs.js';
import { detailText, apiJson, throwIfNotOk } from '../ui/boot/http.js';
import { safeUrl, WEB } from '../ui/widgets/safeUrl.js';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { machinesCard } from '../machines/settingsCard.js';
import { forgeWatchCard } from './forgeWatchCard.js';

const SVG = 'width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"';
const ICON = {
  eye: icon('eye', { size: 14 }),
  clock: icon('hourglass', { size: 14 }),
  text: icon('file-text', { size: 14 }),
  sliders: icon('sliders-vertical', { size: 14 }),
  wrench: icon('wrench', { size: 14 }),
  shield: icon('shield-check', { size: 14 }),
  link: icon('link', { size: 14 }),
  check: icon('circle-check', { size: 14 }),
  folder: icon('folder', { size: 14 }),
  search: icon('search', { size: 14 }),
  page: icon('align-left', { size: 14 }),
  research: icon('microscope', { size: 14 }),
  pen: icon('square-pen', { size: 14 }),
  mail: icon('mail', { size: 14 }),
  people: icon('id-card', { size: 14 }),
  spark: icon('sparkles', { size: 13 }),
  speaker: icon('volume-2', { size: 14 }),
  mic: icon('mic', { size: 14 }),
  film: icon('square-play', { size: 14 }),
  user: icon('user', { size: 14 }),
  image: icon('images', { size: 14 }),
  tidy: icon('align-left', { size: 14 }),
  case: icon('briefcase', { size: 14 }),
  list: icon('funnel', { size: 14 }),
};

function _shown(node, on) {
  if (!node) return;
  node.hidden = !on;
  node.style.display = on ? '' : 'none';
}

function _note(text = '', attrs = {}) {
  return el('div', { class: 'admin-toggle-sub', ...attrs }, text);
}

async function _openSettingsPage(tab, keys = []) {
  const { openSetting } = await import('./toolPages.js?v=20261027b9');
  return openSetting({ keys, tab });
}


let _lookoutMeta = null;
async function _meta(fresh = false) {
  if (!_lookoutMeta || fresh) _lookoutMeta = apiJson('/api/lookout/settings/meta').catch(e => { _lookoutMeta = null; throw e; });
  return _lookoutMeta;
}

const _tellOn = v => v.lookout_tell_agent !== 'off';

function _paneAuto(ctx) {
  const box = el('div', { class: 'lookout-set-checks set-chips', id: ctx.isPage ? 'set-lookoutPaneAuto' : null,
    'data-setting-key': 'lookout_pane_auto' });
  const wrap = el('div', { class: 'set-row-wrap' },
    el('div', { class: 'set-chips-title' }, 'Window review on open'),
    _note('Lookout gives its view by itself when it opens on (or follows you to) one of these windows. The rest wait for Review.'),
    box);
  _meta().then(meta => {
    box.replaceChildren(...meta.pane_areas.map(a => el('label', {},
      el('input', { type: 'checkbox', 'data-pane-auto': a.id, disabled: ctx.readonly || null }), ` ${a.label}`)));
    sync(ctx.values);
  }).catch(e => box.replaceChildren(_note(friendlyError(e, 'The window list could not be loaded.'))));
  const sync = (v) => {
    const on = new Set(Array.isArray(v.lookout_pane_auto) ? v.lookout_pane_auto : []);
    box.querySelectorAll('[data-pane-auto]').forEach(c => { c.checked = on.has(c.dataset.paneAuto); });
  };
  ctx.onValues(sync);
  box.addEventListener('change', () => {
    const list = [...box.querySelectorAll('[data-pane-auto]')].filter(c => c.checked).map(c => c.dataset.paneAuto);
    ctx.save({ lookout_pane_auto: list }).catch(() => {});
  });
  return wrap;
}

function _lookoutInstructions(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  let mode = 'chat';
  let meta = null;
  const sel = el('select', { class: 'settings-select', id: id('set-lookout-instr-mode'), 'aria-label': 'Instructions for' });
  const area = el('textarea', { class: 'settings-select lookout-set-instr', id: id('set-lookoutInstructions'), rows: '7',
    'aria-label': 'Lookout instructions', 'data-setting-key': 'lookout_instructions' });
  const state = el('span', { class: 'admin-toggle-sub', id: id('set-lookout-instr-state') });
  const reset = btn('Reset to built-in', 'admin-btn-sm', null, { attrs: { id: id('set-lookout-instr-reset') } });
  const save = btn('Save', 'admin-btn-sm', null, { attrs: { id: id('set-lookout-instr-save') } });
  const hist = el('div', { id: id('set-lookout-instr-history') });
  const frame = el('pre', { class: 'lookout-set-frame', id: id('set-lookout-frame') });
  const wrap = el('div', { class: 'settings-col' },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: sel.id || null }, 'Instructions for'), sel),
    area,
    el('div', { class: 'settings-row lookout-set-instr-bar' }, state, reset, save),
    el('details', { class: 'lookout-set-details' }, el('summary', { class: 'admin-toggle-sub' }, 'Earlier versions'), hist),
    el('details', { class: 'lookout-set-details' }, el('summary', { class: 'admin-toggle-sub' }, 'The fixed frame'), frame));
  [sel, area, reset, save].forEach(n => { n.disabled = true; });
  const current = () => ((meta && meta.modes) || []).find(m => m.id === mode) || null;
  function syncState() {
    const m = current();
    if (!m) return;
    const text = area.value.trim();
    const saved = (m.current || '').trim() || m.default.trim();
    const custom = !!(m.current || '').trim();
    state.textContent = text !== saved ? 'Not saved yet.' : (custom ? 'Your own instructions.' : 'Built-in instructions.');
    reset.disabled = ctx.readonly || (!custom && text === m.default.trim());
  }
  function render(keepTyped = false) {
    if (!meta) return;
    if (!sel.options.length) sel.replaceChildren(...meta.modes.map(m => el('option', { value: m.id }, m.label)));
    sel.value = mode;
    const m = current();
    if (!m) return;
    area.maxLength = meta.instructions_max || 2000;
    if (!keepTyped) area.value = m.current || m.default;
    frame.textContent = (meta.frames || {})[mode] || '';
    hist.replaceChildren(...((m.history || []).length
      ? m.history.map((h, i) => el('div', { class: 'lookout-set-hist' },
        el('div', { class: 'lookout-set-hist-text' }, h.text),
        el('span', { class: 'admin-toggle-sub' }, fmtDateTime((h.saved || 0) * 1000)),
        btn('Use this', 'admin-btn-sm', null, { attrs: { 'data-hist-restore': String(i), disabled: ctx.readonly || null } })))
      : [_note('No earlier versions.')]));
    syncState();
  }
  let loadSeq = 0;
  let shownSeq = 0;
  async function load(fresh) {
    const seq = ++loadSeq;
    try {
      const got = await _meta(fresh);
      if (seq < shownSeq) return;
      shownSeq = seq;
      meta = got;
      [sel, area, save].forEach(n => { n.disabled = ctx.readonly; });
      render(false);
    } catch (e) {
      if (seq < shownSeq) return;
      state.textContent = friendlyError(e, 'The instructions could not be loaded.');
    }
  }
  async function store(text) {
    const m = current();
    if (!m) return;
    const value = String(text || '').trim();
    const send = value === m.default.trim() ? '' : value;
    ctx.status.saving();
    try {
      const data = await apiJson('/api/lookout/settings/instructions', {
        method: 'POST', body: { mode, text: send }
      });
      shownSeq = ++loadSeq;
      meta = { ...meta, ...data };
      _lookoutMeta = Promise.resolve(meta);
      ctx.status.saved(send ? 'Instructions saved' : 'Back to the built-in instructions');
      emitSettingsChanged(['lookout_instructions'], { source: ctx.token });
    } catch (e) {
      ctx.status.failed(errorText(e, 'Not saved.'));
    }
    const typed = area.value.trim() !== value && send ? area.value : null;
    render(false);
    if (typed !== null) { area.value = typed; syncState(); }
  }
  sel.addEventListener('change', () => { mode = sel.value; render(false); });
  area.addEventListener('input', syncState);
  save.addEventListener('click', () => store(area.value));
  reset.addEventListener('click', () => store(''));
  hist.addEventListener('click', (e) => {
    const b = e.target.closest('[data-hist-restore]');
    const m = current();
    if (!b || !m) return;
    const item = (m.history || [])[Number(b.dataset.histRestore)];
    if (item) { area.value = item.text; syncState(); }
  });
  ctx.onValues((_v, keys) => {
    if (keys && keys.includes('lookout_instructions') && state.textContent !== 'Not saved yet.') load(true);
  });
  load(false);
  return wrap;
}

const _SOURCE_NAME = { lookout: 'the Lookout role', utility: 'the Utility model', main: 'the Main model', chat: 'the chat’s own model' };

/** Lookout model line from role chain. */
export function lookoutRoleText(chain) {
  const eff = (chain && chain.effective) || {};
  const name = eff.model ? `${eff.model}${eff.endpoint_name ? ' on ' + eff.endpoint_name : ''}` : '';
  const src = _SOURCE_NAME[eff.source] || 'the chat’s own model';
  const line = chain && chain.configured && eff.source === 'lookout' ? `Lookout role: ${name}`
    : `${chain && chain.configured ? 'Role host down: uses ' : 'Not set: uses '}${src}${name && eff.source !== 'chat' ? ' (' + name + ')' : ''}`;
  const order = ['the Lookout role (Settings > Roles)', _SOURCE_NAME.utility, _SOURCE_NAME.main, _SOURCE_NAME.chat];
  return { line, hint: `Uses ${order.join(', then ')}: the first one set and up.` };
}

const _ROLE_LABELS = {
  lookout: 'Lookout', teacher: 'Teacher', image: 'Image', vision: 'Vision', task: 'Automations & jobs', research: 'Research',
  utility: 'Utility', main: 'Main',
};

function _roleLine(role) {
  return async (ctx) => {
    if (ctx.host.closest && ctx.host.closest('[data-role-drawer]')) return null;
    const line = el('span', { class: 'admin-toggle-sub', id: ctx.isPage && role === 'lookout' ? 'set-lookout-role' : null, style: 'flex:1' });
    const hint = el('div', { class: 'admin-toggle-sub', id: ctx.isPage && role === 'lookout' ? 'set-lookout-role-hint' : null });
    const open = btn('Change in Roles', 'admin-btn-sm', null, { attrs: { id: ctx.isPage && role === 'lookout' ? 'set-lookout-role-open' : null } });
    open.addEventListener('click', () => _openSettingsPage('roles', [`${role === 'main' ? 'default' : role}_model`]));
    const load = async () => {
      try {
        const data = await apiJson('/api/model-hosts/roles');
        const chain = (data.roles || {})[role] || {};
        if (role === 'lookout') {
          const out = lookoutRoleText(chain);
          line.textContent = out.line;
          hint.textContent = out.hint;
        } else {
          const eff = chain.effective || {};
          line.textContent = eff.model ? `${eff.model}${eff.endpoint_name ? ' on ' + eff.endpoint_name : ''}`
            : 'Not set: the fallback model is used.';
          hint.textContent = '';
        }
      } catch (_) {
        line.textContent = 'Set on Settings > Roles.';
      }
    };
    ctx.onValues((_v, keys) => { if (!keys || keys.some(k => k.startsWith(role === 'main' ? 'default' : role))) load(); });
    return el('div', { class: 'set-row-wrap' },
      el('div', { class: 'settings-row set-row' }, el('span', { class: 'settings-label' }, 'Model'), line, open), hint);
  };
}

const _ROLE_OPTION_ROWS = {
  vision: [
    { key: 'vision_max_image_side', label: 'Photo size', hint: 'Longest side of the photo copy sent to the model. Original: shrunk only when the host\'s largest image needs it (Models window, the host\'s Server tab). The upload itself is not changed.',
      enabledWhen: v => v.vision_enabled !== false },
    { key: 'vision_resize_retry', label: 'Shrink on reject', hint: 'When the server rejects a photo as too large, shrink it and try again.',
      enabledWhen: v => v.vision_enabled !== false, advanced: true },
    { key: 'vision_evidence_images', label: 'Images per look', hint: 'Images one inspect_media call shows the model (more costs context).', advanced: true },
    { key: 'vision_evidence_frames', label: 'Video frames', hint: 'Video frames one inspect_media call shows the model, spread over the clip.', advanced: true },
    { key: 'image_model_fallback', label: 'Image fallback', hint: 'Where messages with images go when the chat\'s model cannot see them, set by the image card\'s Always button (model:<endpoint>|<model> or preset:<host>|<preset>). Empty: ask on the card.',
      enabledWhen: v => v.vision_enabled !== false && v.image_guard_enabled !== false, advanced: true },
    { key: 'image_guard_enabled', label: 'Ask about images', hint: 'When a message or tool result has images and the chat\'s model cannot see them, pause on a card to switch to an image-capable model (or use the image fallback). Off: the images go to the chat\'s model as they are.',
      enabledWhen: v => v.vision_enabled !== false, advanced: true },
  ],
  image: [
    { key: 'image_quality', label: 'Quality', enabledWhen: v => v.image_gen_enabled === true },
    { key: 'image_grounding_model', label: 'Find objects', hint: 'Hugging Face model the gallery uses to find objects in a photo (downloaded on first use).', advanced: true },
    { key: 'image_mask_model', label: 'Masks', hint: 'Hugging Face model the gallery uses to cut out masks (downloaded on first use).', advanced: true },
    ...VISUAL_ROWS,
  ],
  teacher: [
    { key: 'teacher_enabled', label: 'Ask the teacher automatically', hint: 'When an agent turn fails, ask the teacher and save what it says as a skill.' },
    { key: 'teacher_tier2_enabled', label: 'Self-check', hint: 'Also let the model judge its own turns (an extra call per turn). Needs Ask the teacher automatically and a teacher model.', advanced: true,
      enabledWhen: v => v.teacher_enabled === true && !!String(v.teacher_model || '').trim(), offTitle: 'Turn on Ask the teacher automatically and pick a teacher model first' },
  ],
};


function _scriptReview(ctx) {
  const input = el('input', { type: 'number', class: 'settings-select settings-num', min: '0', max: '1000', step: '1',
    id: ctx.isPage ? 'set-scriptReviewLines' : null, placeholder: '6', 'aria-label': 'Review scripts from (lines)',
    'data-setting-key': 'approval_script_min_lines', disabled: true });
  const err = el('div', { class: 'sp-error', role: 'alert' });
  const row = el('div', { class: 'set-row-wrap', 'data-setting-row': 'approval_script_min_lines' },
    el('div', { class: 'settings-row set-row' },
      el('label', { class: 'settings-label', for: input.id || null }, 'Review scripts from (lines)'),
      el('div', { class: 'set-row-control' }, input)),
    _note('A python or bash script with at least this many code lines is reviewed before it runs (the reviewer, or a card with the script in Manual only). Empty or 0 = off.', { class: 'admin-toggle-sub set-hint' }),
    err);
  ctx.onValues(v => {
    if (document.activeElement !== input) input.value = v.approval_script_review === false ? '' : String(v.approval_script_min_lines || 6);
    input.disabled = ctx.readonly;
  });
  input.addEventListener('change', () => {
    const typed = input.value.trim();
    const n = typed === '' ? 0 : Number(typed);
    if (!Number.isInteger(n) || n < 0 || n > 1000) {
      err.textContent = 'Review scripts from must be a whole number from 0 to 1000. Not saved.';
      return;
    }
    err.textContent = '';
    const patch = n > 0 ? { approval_script_review: true, approval_script_min_lines: n } : { approval_script_review: false };
    ctx.save(patch, { describe: () => (n > 0 ? `Scripts of ${n}+ lines are reviewed` : 'Scripts are not reviewed') })
      .catch(e => { err.textContent = errorText(e, 'Not saved.'); });
  });
  return row;
}

function _reviewerNotes(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const area = el('textarea', { class: 'settings-select set-card-text', id: id('set-reviewerNotes'), rows: '3', maxlength: '2000',
    'aria-label': 'Reviewer notes', 'data-setting-key': 'approval_reviewer_notes', disabled: true,
    placeholder: 'Empty = no notes. Facts about this deployment for the reviewer, e.g. the sandbox has no LAN access and reaches the internet only through an allowlisting proxy.' });
  const reset = btn('Reset to default', 'admin-btn-sm', null, { attrs: { id: id('set-reviewerNotesReset'), title: 'Put the built-in notes back in the box and save', disabled: true } });
  const state = el('span', { class: 'admin-toggle-sub', id: id('set-reviewerNotesState') });
  let dflt = '';
  const payload = () => {
    const text = area.value.slice(0, 2000);
    if (!text.trim()) return { approval_reviewer_notes: '', approval_reviewer_notes_off: true };
    if (dflt && text.trim() === dflt.trim()) return { approval_reviewer_notes: null, approval_reviewer_notes_off: false };
    return { approval_reviewer_notes: text, approval_reviewer_notes_off: false };
  };
  const show = () => {
    const p = payload();
    state.textContent = p.approval_reviewer_notes_off ? 'No notes: the reviewer gets none.'
      : (p.approval_reviewer_notes === null ? 'Built-in default.' : 'Custom notes.');
    reset.disabled = ctx.readonly || !dflt || p.approval_reviewer_notes === null;
  };
  ctx.onValues(v => {
    dflt = v.approval_reviewer_notes_default || '';
    if (document.activeElement !== area) {
      const saved = typeof v.approval_reviewer_notes === 'string' ? v.approval_reviewer_notes : '';
      area.value = v.approval_reviewer_notes_off === true ? '' : (saved.trim() ? saved : dflt);
    }
    area.disabled = ctx.readonly;
    show();
  });
  area.addEventListener('input', show);
  area.addEventListener('change', () => ctx.save(payload()).then(show).catch(() => {}));
  reset.addEventListener('click', async () => {
    const p = payload();
    if (!p.approval_reviewer_notes_off && p.approval_reviewer_notes !== null) {
      const ok = await window.styledConfirm('Replace your reviewer notes with the built-in default?',
        { title: 'Reset to default', confirmText: 'Reset', danger: true });
      if (!ok) return;
    }
    area.value = dflt;
    show();
    ctx.save(payload()).catch(() => {});
  });
  return el('div', { class: 'set-row-wrap set-row-block', 'data-setting-row': 'approval_reviewer_notes' },
    el('label', { class: 'settings-label', for: area.id || null }, 'Reviewer notes'), area,
    el('div', { class: 'settings-row' }, reset, state));
}

function _health(ctx) {
  const reviewer = el('div', { class: 'admin-toggle-sub', id: ctx.isPage ? 'set-reviewerHealth' : null });
  const sandbox = el('div', { class: 'admin-toggle-sub', id: ctx.isPage ? 'set-sandboxHealth' : null });
  import('./approvals.js').then(m => { m.renderReviewerHealth?.(reviewer); m.renderSandboxHealth?.(sandbox); }).catch(() => {});
  return el('div', {}, reviewer, sandbox);
}

const _MARK = {
  ok: icon('check', { size: 14 }),
  warn: icon('x', { size: 14 }),
};

function _forgeLine(tone, text, check) {
  const line = el('div', { class: 'set-status-line set-forge-check', 'data-tone': tone || null, 'data-forge-check': check });
  if (tone) line.append(el('span', { class: 'set-forge-mark', html: _MARK[tone] }));
  line.append(el('span', {}, text));
  return line;
}

function _forgeStatus(ctx) {
  const lines = el('div', { class: 'set-forge-status', 'aria-live': 'polite' });
  const again = btn('Check again', 'admin-btn-sm', null, { attrs: { 'data-forge-recheck': '' } });
  const wrap = el('div', { class: 'set-row-wrap', id: ctx.isPage ? 'set-forgeStatus' : null }, lines, again);
  let seq = 0;
  async function load(fresh) {
    const mine = ++seq;
    again.disabled = true;
    if (!lines.childElementCount) lines.append(_note('Checking…'));
    try {
      const s = await apiJson('/api/settings/forge/status' + (fresh ? '?fresh=1' : ''));
      if (mine !== seq) return;
      const p = s.proxy || {};
      const target = s.target ? `${s.scheme || 'https'}://${s.target}` : (p.target || 'the forge');
      const via = s.scheme === 'http' ? ` — ${s.transport || 'plain HTTP (same-host only)'}` : '';
      const v = s.vault_entry || {};
      if (!s.configured && !s.stack_url) {
        lines.replaceChildren(_forgeLine('', 'No forge set up. Add a Forge URL above to let the agent use git with your Forgejo.', 'none'));
        return;
      }
      lines.replaceChildren(
        _forgeLine(p.ok ? 'ok' : 'warn', (p.ok ? `Proxy reaches ${target}` + (p.status ? ` (HTTP ${p.status})` : '')
          : `Proxy does not reach ${target}: ${p.error || 'no answer'}`) + via, 'proxy'),
        _forgeLine(s.mismatch ? 'warn' : 'ok', s.mismatch || `Settings match the stack (FORGEJO_URL ${s.stack_url})`, 'stack'),
        _forgeLine(v.ok ? 'ok' : 'warn', v.message || `Keys entry ${v.name || ''}`, 'vault'),
        _forgeLine('', (s.source_repo || {}).message || '', 'source'),
        ...(s.identity && s.identity.message ? [
          _forgeLine(s.identity.ok ? 'ok' : 'warn', s.identity.message, 'identity'),
          _forgeLine('', s.identity.coauthor_message || '', 'coauthor'),
          ...(s.identity.source_message ? [_forgeLine('', s.identity.source_message, 'source-identity')] : []),
        ] : []),
      );
    } catch (e) {
      if (mine !== seq) return;
      lines.replaceChildren(_note(e.status === 403 ? 'Admin access is required.' : errorText(e, 'Could not check the forge.'), { role: 'alert' }));
    } finally {
      if (mine === seq) again.disabled = false;
    }
  }
  again.addEventListener('click', () => load(true));
  let shown = null;
  ctx.onValues(v => {
    const now = JSON.stringify(['forge_url', 'forge_vault_entry', 'outis_source_repo', 'forge_commit_name', 'forge_commit_email',
      'forge_coauthor', 'forge_agent_name', 'forge_agent_email'].map(k => v[k] ?? ''));
    if (now === shown) return;
    const fresh = shown !== null;
    shown = now;
    load(fresh);
  });
  return wrap;
}

function _draftModes(ctx) {
  const spec = ctx.spec('draft_cards_mode');
  if (!spec) return null;
  const sels = [];
  const wrap = el('div', { class: 'set-row-wrap' }, el('div', { class: 'settings-row' },
    el('span', { class: 'settings-label' }, 'Agent changes')));
  for (const entry of spec.entries || []) {
    const id = ctx.isPage ? (entry.key === 'automations' ? 'set-draftCardsAutomations' : `set-draftCards-${entry.key}`) : null;
    const sel = el('select', { class: 'settings-select', id, 'aria-label': `Agent changes: ${entry.label}`,
      'data-setting-key': entry.key === 'automations' ? 'draft_cards_mode' : null, disabled: true });
    (spec.choices || []).forEach(c => sel.append(el('option', { value: c.value }, c.label)));
    sels.push([entry, sel]);
    wrap.append(el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: id }, entry.label), sel));
    sel.addEventListener('change', () => {
      const current = (ctx.values.draft_cards_mode && typeof ctx.values.draft_cards_mode === 'object') ? ctx.values.draft_cards_mode : {};
      ctx.save({ draft_cards_mode: { ...current, [entry.key]: sel.value } }).catch(() => {});
    });
  }
  wrap.append(_note('What you see when the agent creates, changes or deletes something in chat, per kind. Save and show: it is saved at once and a card shows what changed, with Edit and Undo. Ask before saving: a card shows the change first and nothing is saved until you click Save or reply "save it". Ask for big changes: only deletes, changes to many fields and long rewrites ask; small edits (completing a task, a rename) are saved with no card. Save silently: everything is saved at once with no card (the item\'s history keeps the change). Outside content alone never makes a card ask; after it, only an automation that sends its results to someone else or runs a script asks. Automations\' own runs never get cards.'));
  ctx.onValues(v => {
    const modes = (v.draft_cards_mode && typeof v.draft_cards_mode === 'object') ? v.draft_cards_mode : {};
    for (const [entry, sel] of sels) {
      const val = modes[entry.key];
      sel.value = (spec.choices || []).some(c => c.value === val) ? val : entry.default;
      sel.disabled = ctx.readonly;
    }
  });
  return wrap;
}

function _draftSkips(ctx) {
  const box = el('div', { class: 'admin-toggle-sub', id: ctx.isPage ? 'set-draftSkips' : null, 'aria-live': 'polite' });
  async function load() {
    let rules;
    try {
      rules = ((await apiJson('/api/drafts/skips')) || {}).skips || [];
    } catch (e) {
      box.textContent = 'Could not load the rules.';
      return;
    }
    if (!rules.length) { box.textContent = 'None.'; return; }
    box.replaceChildren(...rules.map(r => {
      const what = r.scope_kind === 'chat' ? 'In one chat' : ('For automation ' + (r.label ? '"' + r.label + '"' : r.scope_id));
      const until = r.expires_at ? ' · until ' + fmtDate(r.expires_at) : '';
      const btn = el('button', { type: 'button', class: 'memory-toolbar-btn' }, 'Revoke');
      btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          const del = await fetch('/api/drafts/skips/' + encodeURIComponent(r.id), { method: 'DELETE', credentials: 'same-origin' });
          if (!del.ok && del.status !== 404) throw new Error('HTTP ' + del.status);
          await load();
        } catch (_) {
          btn.disabled = false;
          ctx.status.failed('Could not revoke the rule.');
        }
      });
      return el('div', { class: 'settings-row' }, el('span', { class: 'settings-label' }, what + until), btn);
    }));
  }
  load();
  return el('div', {}, el('div', { class: 'settings-row' }, el('span', { class: 'settings-label' }, 'Don\'t-ask-again rules')), box,
    _note('Rules from a card\'s "Save and don\'t ask again". Each lasts 30 days and is ignored in a chat once the agent has read outside content there.'));
}

const _SOURCE_LABELS = { settings: '(custom)', file: '(from file)', default: '(built-in defaults)' };

function _approvalRules(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const watch = el('textarea', { class: 'settings-select set-card-text', id: id('set-watchPatterns'), rows: '6', spellcheck: 'false',
    'data-setting-key': 'approval_watch_patterns', 'aria-label': 'Watch list', disabled: true });
  const blocked = el('textarea', { class: 'settings-select set-card-text', id: id('set-blockedPatterns'), rows: '6', spellcheck: 'false',
    'data-setting-key': 'approval_blocked_patterns', 'aria-label': 'Hard-block list', disabled: true });
  const watchSrc = el('span', { class: 'vis-hint', id: id('set-watchSource') });
  const blockedSrc = el('span', { class: 'vis-hint', id: id('set-blockedSource') });
  const save = btn('Save', 'admin-btn-sm', null, { attrs: { id: id('set-patternsSave'), disabled: true } });
  const reset = btn('Reset to defaults', 'admin-btn-sm', null, { attrs: { id: id('set-patternsReset'), disabled: true } });
  const test = el('input', { type: 'text', class: 'settings-select', id: id('set-patternTest'), spellcheck: 'false',
    'aria-label': 'Test a command against the patterns', placeholder: 'Test a command, e.g. git push --force' });
  const check = btn('Check', 'admin-btn-sm', null, { attrs: { id: id('set-patternTestBtn') } });
  const msg = el('div', { class: 'admin-toggle-sub', id: id('set-patternsMsg'), role: 'status', 'aria-live': 'polite' });
  const lines = (t) => String(t.value || '').split('\n').map(l => l.trim()).filter(Boolean);
  let shown = { watch: '', blocked: '' };
  const say = (text, bad = false) => { msg.textContent = text; msg.style.color = bad ? 'var(--red)' : ''; };
  async function load() {
    try {
      const data = await apiJson('/api/approval-reviews/patterns');
      shown = { watch: (data.watch.patterns || []).join('\n'), blocked: (data.blocked.patterns || []).join('\n') };
      if (document.activeElement !== watch) watch.value = shown.watch;
      if (document.activeElement !== blocked) blocked.value = shown.blocked;
      watchSrc.textContent = _SOURCE_LABELS[data.watch.source] || '';
      blockedSrc.textContent = _SOURCE_LABELS[data.blocked.source] || '';
      [watch, blocked, save, reset].forEach(n => { n.disabled = ctx.readonly; });
    } catch (e) {
      say(friendlyError(e, 'The pattern lists could not be loaded.'), true);
    }
  }
  async function commit() {
    const patch = {};
    if (watch.value.trim() !== shown.watch.trim()) patch.approval_watch_patterns = lines(watch);
    if (blocked.value.trim() !== shown.blocked.trim()) patch.approval_blocked_patterns = lines(blocked);
    if (!Object.keys(patch).length) { say('Nothing changed.'); return; }
    try {
      await ctx.save(patch);
      await load();
      say('Saved');
    } catch (e) {
      say(e.status === 403 ? 'Admin access is required.' : `Not saved: ${errorText(e, 'check that every line is a valid regular expression.')}`, true);
    }
  }
  save.addEventListener('click', commit);
  reset.addEventListener('click', async () => {
    const before = { approval_watch_patterns: ctx.values.approval_watch_patterns || [],
      approval_blocked_patterns: ctx.values.approval_blocked_patterns || [] };
    const ok = await window.styledConfirm('Put both pattern lists back to the defaults (a file named by the server, else the built-in lists)?',
      { title: 'Approval rules', confirmText: 'Reset', danger: true });
    if (!ok) return;
    try {
      await ctx.save({ approval_watch_patterns: [], approval_blocked_patterns: [] });
      await load();
      say('Reset to ' + (watchSrc.textContent || 'defaults').replace(/[()]/g, ''));
      const ui = (await import('../ui/widgets/ui.js?v=20261027b9')).default;
      ui.undoToastFor('Approval rules reset', async () => {
          try { await ctx.save(before); await load(); say('Restored'); } catch (e) { say(errorText(e, 'Not restored.'), true); }
        });
    } catch (e) { say(errorText(e, 'Failed to reset.'), true); }
  });
  async function runCheck() {
    const command = test.value.trim();
    if (!command) return;
    try {
      const r = await apiJson('/api/approval-reviews/check', {
        method: 'POST', body: { command }
      });
      if (r.outcome === 'blocked') say('Hard-blocked: never runs ("' + (r.blocked_match || command) + '" matches a hard-block rule).', true);
      else if (r.outcome === 'reviewed') say('Reviewed first: "' + r.watch_match + '" is on the watch list.');
      else if (r.watch_match) say('"' + r.watch_match + '" is on the watch list, but Manual only is on: runs unless the approval gate holds it.');
      else say('Runs directly (unless the approval gate holds it).');
    } catch (_) { say('Check failed', true); }
  }
  check.addEventListener('click', runCheck);
  test.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); runCheck(); } });
  ctx.onValues((_v, keys) => {
    if (!keys || keys.some(k => k === 'approval_watch_patterns' || k === 'approval_blocked_patterns')) load();
  });
  return el('div', { class: 'settings-col' },
    el('label', { class: 'settings-label', for: watch.id || null }, 'Watch list ', watchSrc), watch,
    el('label', { class: 'settings-label', for: blocked.id || null }, 'Hard-block list ', blockedSrc), blocked,
    el('div', { class: 'settings-row set-row-actions' }, reset, save),
    el('div', { class: 'settings-row' }, test, check), msg);
}

function _projectFacts(ctx) {
  const host = el('div', { class: 'settings-col project-facts-set', 'data-setting-key': 'project_card_facts' });
  let meta = null;
  const render = () => {
    if (!meta) return;
    const now = ctx.values.project_card_facts || {};
    const types = Object.entries(meta.types);
    host.replaceChildren(
      el('span', { class: 'settings-label' }, ctx.label('project_card_facts')),
      el('div', { class: 'admin-toggle-sub' }, 'What a project card shows in the Detailed view, by the sections the project has on. A project with several sections shows the facts of each; a fact without data is left out.'),
      compactTable({
        label: ctx.label('project_card_facts'),
        columns: [{ key: 'name', label: 'Fact' }, ...types.map(([key, label]) => ({ key, label, class: 'set-table-check' }))],
        rows: Object.entries(meta.facts).map(([fact, name]) => ({ cells: { name, ...Object.fromEntries(types.map(([type, label]) => {
          const input = el('input', { type: 'checkbox', 'data-type': type, value: fact, 'aria-label': `${name}: ${label}`, disabled: ctx.readonly || null });
          input.checked = (now[type] || []).includes(fact);
          return [type, input];
        })) } })),
      }));
  };
  host.addEventListener('change', () => {
    const next = Object.fromEntries(Object.keys(meta.types).map(type => [type,
      [...host.querySelectorAll(`input[data-type="${type}"]:checked`)].map(i => i.value)]));
    ctx.save({ project_card_facts: next }).catch(() => render());
  });
  apiJson('/api/projects/card-facts').then(m => { meta = m; render(); })
    .catch(e => host.replaceChildren(_note(friendlyError(e, 'The card facts could not be loaded.'))));
  ctx.onValues((_v, keys) => { if (!keys || keys.includes('project_card_facts')) render(); });
  return host;
}

function _trustLists(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const mcpBox = el('div', { class: 'set-offered', id: id('set-trustMcp'), 'data-setting-key': 'trusted_mcp_servers' });
  const intBox = el('div', { class: 'set-offered', id: id('set-trustIntegrations'), 'data-setting-key': 'trusted_integrations' });
  const envLine = el('div', { class: 'admin-toggle-sub', id: id('set-trustEnv') });
  let options = null;
  const offline = new Set();
  const offlineInt = new Set();
  const lc = (list) => (Array.isArray(list) ? list : []).map(v => String(v).toLowerCase());
  const box = (value, on, label, column) => {
    const input = el('input', { type: 'checkbox', value, 'aria-label': `${label}: ${column.toLowerCase()}`, disabled: ctx.readonly || null });
    input.checked = on;
    return input;
  };
  const table = (host, items, empty, label, column) => {
    const sig = items.map(r => `${r.value}\u0000${r.detail}`).join('\u0001');
    if (host.dataset.sig === sig && host.querySelector('table')) {
      items.forEach(r => {
        const input = host.querySelector(`input[value="${CSS.escape(r.value)}"]`);
        if (input) input.checked = r.on;
      });
      return;
    }
    host.dataset.sig = sig;
    host.replaceChildren(items.length ? compactTable({
      label,
      columns: [{ key: 'name', label: 'Name' }, { key: 'detail', label: 'Status' }, { key: 'on', label: column, class: 'set-table-check' }],
      rows: items.map(r => ({ cells: { name: r.name, detail: r.detail, on: box(r.value, r.on, r.name, column) } })),
    }) : _note(empty));
  };
  function render() {
    if (!options) return;
    const v = ctx.values;
    const mcpOn = lc(v.trusted_mcp_servers);
    const intOn = lc(v.trusted_integrations);
    const known = new Set((options.mcp_servers || []).map(s => s.name.toLowerCase()));
    const mcp = (options.mcp_servers || []).map(s => ({ name: s.name, value: s.name, detail: `${s.tools.length} tools`,
      on: mcpOn.includes(s.name.toLowerCase()) }));
    for (const name of (v.trusted_mcp_servers || [])) offline.add(String(name));
    for (const name of offline) {
      if (known.has(name.toLowerCase())) continue;
      mcp.push({ name, value: name, detail: 'not connected now', on: mcpOn.includes(name.toLowerCase()) });
    }
    table(mcpBox, mcp, 'No MCP servers connected.', 'MCP servers', 'Trusted');
    const knownInt = new Set();
    const ints = (options.integrations || []).map(i => {
      const name = i.name || i.id;
      knownInt.add(String(name).toLowerCase());
      knownInt.add(String(i.id).toLowerCase());
      return { name, value: name, detail: 'via api_call',
        on: intOn.includes(String(i.name).toLowerCase()) || intOn.includes(String(i.id).toLowerCase()) };
    });
    for (const name of (v.trusted_integrations || [])) offlineInt.add(String(name));
    for (const name of offlineInt) {
      if (knownInt.has(name.toLowerCase())) continue;
      ints.push({ name, value: name, detail: 'not configured now', on: intOn.includes(name.toLowerCase()) });
    }
    table(intBox, ints, 'No integrations configured.', 'Integrations', 'Always offered');
    const env = options.env || {};
    const parts = [];
    if (env.trusted_mcp_servers) parts.push('MCP servers: ' + env.trusted_mcp_servers);
    if (env.trusted_integrations) parts.push('integrations: ' + env.trusted_integrations);
    envLine.textContent = parts.length ? 'Also trusted / offered by environment variables (edit on the server): ' + parts.join(' · ') : '';
  }
  const checked = (host) => [...host.querySelectorAll('input[type=checkbox]')].filter(i => i.checked).map(i => i.value);
  mcpBox.addEventListener('change', () => ctx.save({ trusted_mcp_servers: checked(mcpBox) }).catch(() => render()));
  intBox.addEventListener('change', () => ctx.save({ trusted_integrations: checked(intBox) }).catch(() => render()));
  apiJson('/api/approval-reviews/trust-options').then(o => { options = o; render(); })
    .catch(e => mcpBox.replaceChildren(_note(friendlyError(e, 'The MCP servers and integrations could not be loaded.'))));
  ctx.onValues(render);
  return el('div', { class: 'settings-col' },
    el('label', { class: 'settings-label' }, 'Trusted MCP servers'), mcpBox,
    el('label', { class: 'settings-label' }, 'Integrations always offered'), intBox, envLine);
}

function _unattendedEnv(ctx) {
  const line = el('div', { class: 'admin-toggle-sub' });
  apiJson('/api/approval-reviews/trust-options').then(o => {
    const env = (o && o.env) || {};
    line.textContent = env.automation_unattended_tools ? 'Also set by an environment variable (edit on the server): ' + env.automation_unattended_tools : '';
  }).catch(() => {});
  return line;
}


const _LINK = (href, text) => el('a', { href, target: '_blank', rel: 'noopener noreferrer' }, text);
const _SEARCH_HINTS = {
  searxng: () => ['Private, self-hosted instance. Leave URL empty to use the address set on the server (the field then shows "Set on the server").'],
  duckduckgo: () => ['No API key needed, but rate-limited: heavy use can return empty results. Configure a fallback below.'],
  brave: () => ['Get your API key from ', _LINK('https://brave.com/search/api/', 'brave.com/search/api')],
  google_pse: () => ['Requires a Google API key and a Programmable Search Engine ID (CX). Create one at ', _LINK('https://programmablesearchengine.google.com/', 'programmablesearchengine.google.com')],
  tavily: () => ['AI-optimized search. 1,000 free credits/month at ', _LINK('https://tavily.com/', 'tavily.com')],
  serper: () => ['Google results via API. 2,500 free queries at ', _LINK('https://serper.dev/', 'serper.dev')],
  you_com: () => ['Works without a key: 100 searches a day, 50 results each. More with a key from ', _LINK('https://you.com/platform', 'you.com/platform')],
  disabled: () => ['Web search and research tools will be unavailable.'],
  auto: () => ['SearXNG, with its fallbacks below. Pages are read by WebExplorer when the stack runs it (Page reader).'],
};
const _KEY_FIELD = { brave: 'brave_api_key', google_pse: 'google_pse_key', tavily: 'tavily_api_key', serper: 'serper_api_key', you_com: 'ydc_api_key' };
const _KEY_OPTIONAL = new Set(['you_com']);
const _TRASH = icon('trash-2', { size: 20 });

async function _envSources() {
  try { return await apiJson('/api/auth/settings/env-sources'); } catch (_) { return {}; }
}

function _envPlaceholder(input, key, sources, fallback) {
  const name = sources && sources[key];
  input.placeholder = name ? 'Set on the server' : fallback;
  input.title = name ? 'Empty here, so the ' + name + ' environment variable is used. A value saved here wins.' : '';
}

async function _webSearch(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const { SEARCH_PROVIDER_LOGOS } = await import('../search/providerIcons.js');
  const spec = ctx.spec('search_provider');
  const choices = (spec && spec.choices) || [];
  const logo = (v) => SEARCH_PROVIDER_LOGOS[v] || '';
  const sel = el('select', { class: 'settings-select', id: id('set-searchProvider'), 'aria-label': 'Search provider',
    'data-setting-key': 'search_provider', hidden: true });
  choices.forEach(c => sel.append(el('option', { value: c.value, 'data-search-logo': c.value }, c.label)));
  const current = el('span', { class: 'adm-provider-current' }, el('span', { class: 'adm-provider-logo' }), el('span', { class: 'adm-provider-name' }));
  const pickBtn = el('button', { type: 'button', class: 'adm-provider-btn', id: id('search-provider-btn'), 'aria-haspopup': 'listbox' }, current,
    el('span', { html: icon('chevron-down', { size: 10, cls: 'adm-provider-caret' }) }));
  const menu = el('div', { class: 'adm-provider-menu hidden', id: id('search-provider-menu'), role: 'listbox' });
  const picker = el('div', { class: 'adm-provider-picker search-provider-picker', id: id('search-provider-picker') }, pickBtn, menu);
  const testBtn = btn('Test', 'admin-btn-sm', null, { attrs: { id: id('set-searchTestBtn'), title: 'Run a test query against the configured provider' } });
  const url = el('input', { type: 'text', class: 'settings-select', id: id('set-searchUrl'), 'data-setting-key': 'search_url', 'aria-label': 'SearXNG URL' });
  const key = el('input', { type: 'password', class: 'settings-select', id: id('set-searchApiKey'), 'aria-label': 'API key', autocomplete: 'off' });
  const cx = el('input', { type: 'text', class: 'settings-select', id: id('set-searchCx'), 'data-setting-key': 'google_pse_cx', 'aria-label': 'Google PSE engine id' });
  const urlRow = el('div', { class: 'settings-row set-row', id: id('set-searchUrlRow') }, el('label', { class: 'settings-label', for: url.id || null }, 'URL'), url);
  const keyClear = btn('Clear', 'admin-btn-sm', null, { attrs: { id: id('set-searchKeyClear'), title: 'Remove the saved API key' } });
  const keyRow = el('div', { class: 'settings-row set-row', id: id('set-searchKeyRow') }, el('label', { class: 'settings-label', for: key.id || null }, 'API key'), key, keyClear);
  const cxRow = el('div', { class: 'settings-row set-row', id: id('set-searchCxRow') }, el('label', { class: 'settings-label', for: cx.id || null }, 'CX ID'), cx);
  const fbWrap = el('div', { class: 'settings-fallbacks', id: id('set-searchFallbackChain'), 'data-setting-key': 'search_fallback_chain' });
  const addBtn = el('button', { type: 'button', class: 'settings-fallback-add', id: id('set-searchAddFallback'), title: 'Add a search provider to try if the primary fails' }, '+ Add fallback');
  const hint = el('div', { class: 'admin-toggle-sub', id: id('set-searchHint') });
  const msg = el('div', { class: 'admin-toggle-sub', id: id('set-searchMsg'), role: 'status', 'aria-live': 'polite' });
  let env = {};
  const v = () => ctx.values;
  const needsKey = (p) => !!_KEY_FIELD[p];
  function syncPicker() {
    const c = choices.find(x => x.value === sel.value) || choices[0];
    if (!c) return;
    current.querySelector('.adm-provider-logo').innerHTML = logo(c.value);
    current.querySelector('.adm-provider-name').textContent = c.label;
    menu.replaceChildren(...choices.map(x => {
      const item = el('div', { class: 'adm-provider-item' + (x.value === sel.value ? ' active' : ''), role: 'option', 'data-value': x.value },
        el('span', { class: 'adm-provider-logo', html: logo(x.value) }), el('span', {}, x.label));
      return item;
    }));
  }
  function visibility() {
    const p = sel.value;
    _shown(urlRow, p === 'searxng' || p === 'auto');
    _shown(keyRow, needsKey(p));
    _shown(cxRow, p === 'google_pse');
    hint.replaceChildren(...(_SEARCH_HINTS[p] ? _SEARCH_HINTS[p]() : []));
    const label = { brave: 'Brave API key', google_pse: 'Google API key', tavily: 'Tavily API key', serper: 'Serper API key', you_com: 'You.com API key (optional)' }[p] || 'API key';
    _envPlaceholder(key, _KEY_FIELD[p], env, label);
    _envPlaceholder(url, 'search_url', env, 'http://localhost:8080 (optional)');
    _envPlaceholder(cx, 'google_pse_cx', env, 'Google PSE engine ID');
    key.value = '';
    key.dataset.keyField = _KEY_FIELD[p] || '';
    const saved = !!(_KEY_FIELD[p] && v()[_KEY_FIELD[p]]);
    if (saved) key.placeholder = 'Saved (type to replace)';
    _shown(keyClear, saved && !ctx.readonly);
  }
  function status() {
    const s = v();
    const active = s.search_provider || 'auto';
    const label = (choices.find(c => c.value === active) || {}).label || active;
    const kf = _KEY_FIELD[active];
    const hasKey = kf ? (s[kf] || env[kf]) : false;
    let extra = '';
    if (kf) extra = !hasKey ? ' (no key)' : (s[kf] ? ' (key set)' : ' (key set by ' + env[kf] + ')');
    else if (active === 'searxng' && (s.search_url || '').trim()) extra = ' (' + s.search_url + ')';
    else if (active === 'searxng' && env.search_url) extra = ' (set by ' + env.search_url + ')';
    msg.textContent = 'Active: ' + label + extra + ' · ' + (s.search_result_count || 5) + ' results';
    msg.style.color = active === 'disabled' || (kf && !hasKey && !_KEY_OPTIONAL.has(active)) ? 'var(--red)' : '';
  }
  const chainOf = () => (v().search_fallback_chain || []).filter(p => p !== 'disabled');
  const saveChain = (next) => ctx.save({ search_fallback_chain: next.length ? next : ['disabled'] })
    .catch(() => {}).finally(renderFallbacks);
  function renderFallbacks() {
    const chain = chainOf();
    const primary = sel.value;
    const usable = choices.filter(c => c.value !== 'auto' && c.value !== 'disabled');
    fbWrap.replaceChildren(...chain.map((p, idx) => {
      const others = new Set(chain.filter(x => x !== p).concat([primary]));
      const s = el('select', { class: 'settings-select', 'aria-label': 'Fallback search provider ' + (idx + 1), disabled: ctx.readonly || null });
      usable.filter(c => c.value === p || !others.has(c.value)).forEach(c => s.append(el('option', { value: c.value }, c.label)));
      s.value = p;
      const mark = el('span', { class: 'settings-fallback-logo', html: logo(p) });
      s.addEventListener('change', () => {
        const next = chain.slice();
        next[idx] = s.value;
        saveChain(next);
      });
      const rm = el('button', { type: 'button', class: 'settings-fallback-remove', title: 'Remove fallback', 'aria-label': 'Remove fallback ' + (idx + 1), html: _TRASH, disabled: ctx.readonly || null });
      rm.addEventListener('click', () => saveChain(chain.filter((_x, i) => i !== idx)));
      return el('div', { class: 'settings-fallback-row' }, el('span', { class: 'settings-fallback-num' }, (idx + 1) + '.'), mark, s, rm);
    }));
    if (!chain.length) {
      fbWrap.append(_note((v().search_fallback_chain || []).includes('disabled')
        ? 'No fallbacks: only the provider above is asked.' : 'The built-in fallback: DuckDuckGo.'));
    }
    const inChain = new Set(chain.concat([primary]));
    _shown(addBtn, !ctx.readonly && usable.some(c => !inChain.has(c.value)));
  }
  addBtn.addEventListener('click', () => {
    const chain = chainOf();
    const inChain = new Set(chain.concat([sel.value]));
    const next = choices.find(c => c.value !== 'auto' && c.value !== 'disabled' && !inChain.has(c.value));
    if (!next) return;
    saveChain(chain.concat([next.value]));
  });
  async function refreshSearchModule() {
    try { const m = (await import('../search/settings.js')).default; if (m && m.refresh) m.refresh(); } catch (_) { /* not loaded */ }
  }
  sel.addEventListener('change', () => {
    visibility();
    syncPicker();
    ctx.save({ search_provider: sel.value }).then(() => { status(); refreshSearchModule(); }).catch(() => {});
    renderFallbacks();
  });
  pickBtn.addEventListener('click', (e) => { e.stopPropagation(); if (!ctx.readonly) menu.classList.toggle('hidden'); });
  menu.addEventListener('click', (e) => {
    const item = e.target.closest('.adm-provider-item');
    if (!item) return;
    sel.value = item.dataset.value;
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    menu.classList.add('hidden');
  });
  ctx.listen(document, 'click', (e) => { if (!picker.contains(e.target)) menu.classList.add('hidden'); });
  url.addEventListener('change', () => ctx.save({ search_url: url.value.trim() }).then(status).catch(() => {}));
  cx.addEventListener('change', () => ctx.save({ google_pse_cx: cx.value.trim() }).then(status).catch(() => {}));
  key.addEventListener('change', () => {
    const field = key.dataset.keyField;
    if (!field) return;
    ctx.save({ [field]: key.value.trim() }).then(() => { key.value = ''; visibility(); status(); }).catch(() => {});
  });
  keyClear.addEventListener('click', () => {
    const field = key.dataset.keyField;
    if (!field || ctx.readonly) return;
    ctx.save({ [field]: '' }).then(() => { visibility(); status(); }).catch(() => {});
  });
  testBtn.addEventListener('click', async () => {
    const prov = sel.value;
    if (!prov || prov === 'disabled') { msg.textContent = 'Pick a provider first'; msg.style.color = 'var(--red)'; return; }
    testBtn.disabled = true;
    const t0 = performance.now();
    msg.textContent = 'Testing…';
    msg.style.color = '';
    try {
      const fd = new FormData();
      fd.append('query', 'hello world');
      fd.append('provider', prov);
      fd.append('count', '3');
      const r = await fetch('/api/search/query', { method: 'POST', body: fd, credentials: 'same-origin' });
      const d = await r.json();
      const ms = Math.round(performance.now() - t0);
      if (d.error) { msg.textContent = 'Failed: ' + d.error + ' (' + ms + ' ms)'; msg.style.color = 'var(--red)'; }
      else if (!d.results || !d.results.length) { msg.textContent = 'No results returned (' + ms + ' ms)'; msg.style.color = 'var(--red)'; }
      else {
        const top = (d.results[0].title || d.results[0].url || '').slice(0, 60);
        msg.textContent = d.results.length + ' result' + (d.results.length === 1 ? '' : 's') + ' · ' + ms + ' ms · top: ' + top;
      }
    } catch (e) {
      msg.textContent = errorText(e, 'The test failed.');
      msg.style.color = 'var(--red)';
    } finally {
      testBtn.disabled = false;
    }
  });
  env = await _envSources();
  ctx.onValues(() => {
    sel.value = v().search_provider || 'auto';
    if (![...sel.options].some(o => o.value === sel.value)) sel.value = 'auto';
    if (document.activeElement !== url) url.value = v().search_url || '';
    if (document.activeElement !== cx) cx.value = v().google_pse_cx || '';
    [sel, url, key, cx, testBtn].forEach(n => { n.disabled = ctx.readonly; });
    syncPicker();
    visibility();
    renderFallbacks();
    status();
  });
  return el('div', { class: 'settings-col' },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: sel.id || null }, 'Provider'), picker, sel, testBtn),
    urlRow, keyRow, cxRow,
    el('div', { class: 'settings-row set-row set-row-top' }, el('span', { class: 'settings-label', title: 'Providers tried in order when the primary fails or hits a rate limit' }, 'Fallbacks'),
      el('div', { class: 'set-fallback-col' }, fbWrap, addBtn)),
    hint, msg);
}

function _readerStatus(ctx) {
  const line = el('div', { class: 'admin-toggle-sub', id: ctx.isPage ? 'set-fetchBackendStatus' : null });
  const load = async () => {
    try {
      const h = await apiJson('/api/diagnostics/webexplorer');
      line.textContent = h.status === 'ok' ? ('WebExplorer: ' + h.detail) : h.detail;
      line.style.color = h.status === 'down' ? 'var(--red)' : '';
    } catch (_) { line.textContent = ''; }
  };
  ctx.onValues((_v, keys) => { if (!keys || keys.includes('fetch_backend') || keys.includes('web_fetch_render')) load(); });
  return line;
}


function _documentStyle(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const area = el('textarea', { class: 'settings-select set-card-text', id: id('set-document-style'), rows: '6',
    'aria-label': 'Document writing style', 'data-setting-key': 'document_writing_style', disabled: true,
    placeholder: 'e.g. Concise and conversational. Prefer short paragraphs, plain language, and concrete examples.' });
  const file = el('input', { type: 'file', hidden: true, id: id('set-document-style-file'),
    accept: '.txt,.md,.markdown,.pdf,.doc,.docx,.odt,.rtf,.html,.htm,.csv,.tsv,.json,.yaml,.yml' });
  const extract = el('button', { type: 'button', class: 'admin-btn-sm', id: id('set-document-style-extract') }, 'Extract from file…');
  const save = el('button', { type: 'button', class: 'admin-btn-add', id: id('set-document-style-save'), disabled: true }, 'Save');
  const msg = el('span', { class: 'admin-toggle-sub', id: id('set-document-style-msg'), role: 'status' });
  let dirty = false;
  area.addEventListener('input', () => { dirty = true; });
  ctx.onValues((v, keys) => {
    if (!keys || keys.includes('document_writing_style')) {
      if (document.activeElement !== area && !dirty) area.value = String(v.document_writing_style || '');
    }
    area.disabled = save.disabled = extract.disabled = ctx.readonly;
  });
  save.addEventListener('click', () => {
    const sent = area.value;
    ctx.save({ document_writing_style: sent }).then(() => {
      if (area.value === sent) dirty = false;
      msg.textContent = 'Saved';
    }).catch(e => { msg.textContent = errorText(e, 'Not saved.'); });
  });
  extract.addEventListener('click', () => file.click());
  file.addEventListener('change', async () => {
    const f = file.files && file.files[0];
    if (!f) return;
    extract.disabled = true;
    msg.textContent = 'Analyzing…';
    try {
      const body = new FormData();
      body.append('file', f);
      const data = await apiJson('/api/auth/settings/document-style/extract', { form: body, fallback: 'Extraction failed' });
      if (!data.style) throw new Error(detailText(data, 'Extraction failed'));
      area.value = String(data.style);
      dirty = true;
      msg.textContent = 'Extracted: review and save';
    } catch (e) {
      msg.textContent = errorText(e, 'Extraction failed.');
    } finally {
      extract.disabled = false;
      file.value = '';
    }
  });
  return el('div', { class: 'set-row-wrap set-row-block', 'data-setting-row': 'document_writing_style' },
    el('label', { class: 'settings-label', for: area.id || null }, 'Document writing style'),
    _note('General voice for normal documents. Email greetings and sign-offs are under Email > Email preferences > Email reply writing style.'),
    area, el('div', { class: 'settings-row set-row-actions' }, msg, file, extract, save));
}

function _trustSwitch(label, hint, get, set) {
  const input = el('input', { type: 'checkbox', 'aria-label': label });
  const sw = el('label', { class: 'admin-switch' }, input, el('span', { class: 'admin-slider' }));
  let touched = false;  // early click wins
  get().then(v => { if (!touched) input.checked = !!v; }).catch(() => {});
  input.addEventListener('change', () => { touched = true; set(input.checked).catch(() => { input.checked = !input.checked; }); });
  return settingRow({ label, control: sw, hint });
}

function _trustWindowRows() {
  const box = el('div', { class: 'settings-col' });
  const trust = () => import('../trust/review.js');
  box.append(
    _trustSwitch('Count on the stripe', 'Your account only: show the number of untrusted items to review on the Trust stripe icon.',
      async () => (await trust()).getBadgePref(), async (on) => (await trust()).setBadgePref(on)));
  const line = el('span', { class: 'admin-toggle-sub', style: 'flex:1' }, 'Source rules: loading…');
  const rules = btn('Trust rules', 'admin-btn-sm');
  rules.addEventListener('click', async () => (await trust()).openTrust({ view: 'rules' }));
  apiJson('/api/trust/rules').then(d => {
    const n = (d.rules || []).length;
    line.textContent = n ? `${n} source rule${n === 1 ? '' : 's'}: ${(d.rules || []).slice(0, 3).map(r => r.label).join('; ')}${n > 3 ? '…' : ''}`
      : 'No source rules. Add one with "Trust this source" on a group in Trust.';
  }).catch(() => { line.textContent = 'Source rules are listed in Trust > Trust rules.'; });
  box.append(el('div', { class: 'settings-row' }, line, rules));
  return box;
}

// per-source Trusted / Untrusted. Internet locked; admin-only edit.
function _trustSourceRows(ctx = {}) {
  const box = el('div', { class: 'settings-col' });
  const line = el('span', { class: 'admin-toggle-sub' }, 'Loading sources…');
  box.append(line);
  const render = (rows) => {
    box.replaceChildren();
    for (const row of rows.filter(r => r.source !== 'uploads')) {
      const select = el('select', { class: 'settings-select', 'aria-label': `${row.label} trust`,
        'data-trust-source': row.source, disabled: row.locked || ctx.readonly ? true : null },
      el('option', { value: 'trusted' }, 'Trusted'), el('option', { value: 'untrusted' }, 'Untrusted'));
      select.value = row.state;
      select.addEventListener('change', async () => {
        const want = select.value;
        select.disabled = true;
        try {
          const d = await apiJson('/api/trust/sources', { method: 'PUT',
            body: { source: row.source, state: want } });
          render(d.sources || []);
        } catch (e) {
          select.value = row.state;
          select.disabled = false;
          line.textContent = errorText(e);
          box.append(line);
        }
      });
      const hint = row.locked ? 'Always untrusted.'
        : (row.state === row.default ? 'Default.' : `Default: ${row.default}.`);
      box.append(settingRow({ label: row.label, control: select, hint }));
    }
    box.querySelector('select[data-trust-source]')?.setAttribute('data-setting-key', 'source_trust');
  };
  const load = () => apiJson('/api/trust/sources').then(d => render(d.sources || [])).catch((e) => { line.textContent = errorText(e); });
  load();
  let seen = null;
  ctx.onValues?.((v) => {
    const now = JSON.stringify([v.source_trust ?? null, v.chat_uploads_trusted ?? null]);
    if (seen !== null && now !== seen) load();
    seen = now;
  });
  return box;
}

function _vaultLink() {
  const vault = btn('Open Keys', 'admin-btn-sm');
  vault.id = 'vault-open-btn';
  return el('div', { class: 'settings-row', 'data-vault-link': '' },
    el('span', { class: 'admin-toggle-sub', style: 'flex:1' }, 'API keys, passwords and SSH keys the agent uses by name, never by value.'), vault);
}

const _ktok = n => (n && n % 1024 === 0 ? `${n / 1024}k` : _num(n));

/** Output caps live per model (Models window, the model's tab); this row shows Auto and opens the chat's model. */
function _modelSettingsLink() {
  const open = btn('Set per model', 'admin-btn-sm');
  open.addEventListener('click', () => lazyOpen(() => import('../models/settings.js'), m => m.openModelTab(), 'the Models window'));
  const text = el('span', { class: 'admin-toggle-sub', style: 'flex:1' }, 'Auto on local hosts; a model\'s Max output tokens (Models window, its tab) fixes it or sets No cap.');
  _contextFigures().then(d => {
    if (d?.local_max_tokens) {
      text.textContent = `Auto ${_ktok(d.local_max_tokens)} agent rounds, ${_ktok(d.local_side_max_tokens)} side jobs on local hosts; a model's Max output tokens (Models window, its tab) fixes it or sets No cap.`;
    }
  }).catch(() => {});
  return el('div', { class: 'settings-row', 'data-model-settings-link': '' },
    el('span', { class: 'settings-label' }, 'Output caps'), text, open);
}

/** Server / host waits other pages hold, so the Requests card names the output cap and per-model slots too. */
function _hostRequestsPointer() {
  const open = btn('Open a model tab', 'admin-btn-sm');
  open.addEventListener('click', () => lazyOpen(() => import('../models/settings.js'), m => m.openModelTab(), 'the Models window'));
  return el('div', { class: 'settings-row', 'data-model-settings-link': '' }, el('span', { class: 'admin-toggle-sub', style: 'flex:1' },
    'Max output tokens and parallel slots are per model: the Models window, the model\'s tab. Waiting for a model: a cache wait (Server tab) comes first, then this first-reply wait, then the stream timeout (Agent Tools > Agent).'), open);
}

/** Roles > Sharing: slot counts are per model now. */
function _slotsLink() {
  const open = btn('Open a model tab', 'admin-btn-sm');
  open.addEventListener('click', () => lazyOpen(() => import('../models/settings.js'), m => m.openModelTab(), 'the Models window'));
  return el('div', { class: 'settings-row', 'data-model-settings-link': '' }, el('span', { class: 'admin-toggle-sub', style: 'flex:1' },
    'Slots: what each host reports, unless a model sets Parallel slots (the Models window, the model\'s tab).'), open);
}

function _trustLink() {
  const open = btn('Open Trust', 'admin-btn-sm');
  open.addEventListener('click', () => import('../trust/review.js').then(m => m.openTrust()));
  return el('div', { class: 'settings-row' }, el('span', { class: 'admin-toggle-sub', style: 'flex:1' },
    'Outside content you keep (pages, documents, memories, entities, skills, chats) stays untrusted until you mark it in Trust.'), open);
}


async function _endpoints() {
  try { return (await apiJson('/api/model-endpoints')) || []; } catch (_) { return []; }
}

const _TTS_MODELS = ['tts-1', 'tts-1-hd', 'gpt-4o-mini-tts'];
const _TTS_MODEL_RE = /tts|audio|speech|kokoro/i;
const _STT_MODEL_RE = /whisper|stt|transcri|parakeet|asr|audio|speech/i;
const _TTS_VOICES = ['alloy', 'ash', 'coral', 'echo', 'fable', 'nova', 'onyx', 'sage', 'shimmer'];
const _STT_MODELS = [['tiny', 'tiny (fastest)'], ['base', 'base'], ['small', 'small'], ['medium', 'medium'], ['large-v3', 'large-v3 (best)']];
const _PRIVACY = {
  none: 'No audio reaches the server: each device listens and speaks on its own.',
  local: 'Audio goes to your Outis server only and is processed there.',
  endpoint: 'Audio goes to the host you added (Settings > Hosts) and nowhere else. Use a host on your own network to keep it private.',
};

function _fmtMB(bytes) { return `${Math.round((bytes || 0) / 1e6)} MB`; }

function _providerSelect(ctx, key, builtins, endpoints, others = []) {
  const sel = el('select', { class: 'settings-select', id: ctx.isPage ? (key === 'tts_provider' ? 'set-ttsProviderSelect' : 'set-sttProviderSelect') : null,
    'aria-label': key === 'tts_provider' ? 'Text to speech server engine' : 'Speech to text server engine', 'data-setting-key': key, disabled: true });
  builtins.forEach(([v, label]) => sel.append(el('option', { value: v }, label)));
  endpoints.forEach(ep => sel.append(el('option', { value: 'endpoint:' + ep.id }, ep.name + ' (a host you added)')));
  others.forEach(ep => sel.append(el('option', { value: 'endpoint:' + ep.id, 'data-unlisted': '' }, ep.name + ' (no transcription model listed)')));
  const set = (value) => {
    sel.querySelectorAll('option[data-saved]').forEach(o => o.remove());
    if (value && value.startsWith('endpoint:') && ![...sel.options].some(o => o.value === value)) {
      sel.append(el('option', { value, 'data-saved': '' }, `${value} (not available now)`));
    }
    sel.value = [...sel.options].some(o => o.value === value) ? value : 'none';
  };
  return { sel, set };
}

function _privacyLine(sel) {
  const v = sel.value || 'none';
  return _PRIVACY[v.startsWith('endpoint:') ? 'endpoint' : v] || '';
}

/** Text input with suggestions (free text allowed): {input, list, fill(values)}. */
function _comboInput(id, aria, placeholder, key) {
  const list = el('datalist', { id: id ? `${id}-list` : null });
  const input = el('input', { type: 'text', class: 'settings-select', id, 'aria-label': aria, placeholder, autocomplete: 'off',
    spellcheck: 'false', 'data-setting-key': key || null });
  if (id) input.setAttribute('list', `${id}-list`);
  const fill = (values) => list.replaceChildren(...[...new Set(values.filter(Boolean))].map(v => el('option', { value: v })));
  return { input, list, fill };
}

async function _tts(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const eps = (await _endpoints()).filter(ep => ep.is_enabled && (ep.models || []).some(m => _TTS_MODEL_RE.test(m)));
  const prov = _providerSelect(ctx, 'tts_provider', [['none', 'None: devices speak with their own voices'], ['local', 'Kokoro-82M on this server']], eps);
  const privacy = _note('', { 'data-privacy': 'tts' });
  const model = _comboInput(id('set-ttsModelInput'), 'Speech model', 'tts-1 (default)', 'tts_model');
  const voice = _comboInput(id('set-ttsVoiceInput'), 'Voice', 'provider default', 'tts_voice');
  const modelRow = el('div', { class: 'settings-row set-row', id: id('set-ttsModelRow') }, el('label', { class: 'settings-label', for: model.input.id || null }, 'Model'), model.input, model.list);
  const voiceRow = el('div', { class: 'settings-row set-row', id: id('set-ttsVoiceRow') }, el('label', { class: 'settings-label', for: voice.input.id || null }, 'Voice'), voice.input, voice.list);
  const preview = btn('Preview', 'admin-btn-sm', null, { attrs: { id: id('set-ttsPreviewBtn') } });
  const isEp = () => prov.sel.value.startsWith('endpoint:');
  let kokoroVoices = [];
  let voiceNote = '';
  const voiceNoteEl = _note('', { 'data-voice-note': 'tts', role: 'status' });
  const loadVoices = () => apiJson('/api/tts/stats').then((st) => {
    kokoroVoices = Array.isArray(st && st.voices) ? st.voices : [];
    voiceNote = String((st && st.voice_note) || '');
    if (ctx.values) sync(ctx.values);
  }).catch(() => { /* suggestions only */ });
  loadVoices();
  function sync(v) {
    prov.set(v.tts_provider);
    privacy.textContent = _privacyLine(prov.sel);
    const ep = isEp();
    const host = ep ? eps.find(x => `endpoint:${x.id}` === prov.sel.value) : null;
    model.fill([...((host?.models || []).filter(m => _TTS_MODEL_RE.test(m))), ..._TTS_MODELS, v.tts_model]);
    voice.fill(ep ? [..._TTS_VOICES, v.tts_voice] : [...kokoroVoices, v.tts_voice]);
    voice.input.placeholder = ep ? 'provider default (e.g. alloy)' : 'af_heart (default; bf_ / bm_ = British)';
    if (document.activeElement !== model.input) model.input.value = v.tts_model || '';
    if (document.activeElement !== voice.input) voice.input.value = v.tts_voice || '';
    _shown(modelRow, ep);
    _shown(voiceRow, prov.sel.value !== 'none');
    voiceNoteEl.textContent = prov.sel.value === 'local' ? voiceNote : '';
    _shown(voiceNoteEl, !!voiceNoteEl.textContent);
    [prov.sel, model.input, voice.input, preview].forEach(n => { n.disabled = ctx.readonly || v.tts_enabled !== true; });
    prov.sel.disabled = ctx.readonly;
  }
  ctx.onValues(sync);
  // Old voice audio stays cached otherwise
  const clearCache = () => apiJson('/api/tts/clear-cache', { method: 'POST', fallback: 'Cache not cleared' }).catch((err) => {
    console.warn('[settings] TTS cache not cleared', err);
    window.uiModule?.showError?.("Voice saved, but the old audio cache wasn't cleared.");
  });
  const after = () => { if (window.aiTTSManager) window.aiTTSManager.checkAvailability(); };
  prov.sel.addEventListener('change', () => {
    const p = prov.sel.value;
    const patch = { tts_provider: p, tts_voice: '' };
    if (p.startsWith('endpoint:')) {
      const host = eps.find(x => `endpoint:${x.id}` === p);
      const own = (host?.models || []).filter(m => _TTS_MODEL_RE.test(m));
      const cur = ctx.values.tts_model || '';
      patch.tts_model = own.includes(cur) ? cur : (own[0] || 'tts-1');
    }
    ctx.save(patch).then(after).then(loadVoices).catch(() => {});
  });
  model.input.addEventListener('change', () => ctx.save({ tts_model: model.input.value.trim() || 'tts-1' }).then(clearCache).catch(() => {}));
  voice.input.addEventListener('change', () => ctx.save({ tts_voice: voice.input.value.trim() }).then(clearCache).then(loadVoices).catch(() => {}));
  let playing = null;
  preview.addEventListener('click', async () => {
    if (playing) { playing.stop(); return; }
    const text = 'Hello, this is a test of text to speech.';
    preview.textContent = 'Loading…';
    try {
      if (prov.sel.value === 'none') {
        const E = await import('../speech/engines.js');
        const voices = E.localVoices();
        if (!voices.length) throw new Error('This device has no offline voice installed.');
        const utt = new SpeechSynthesisUtterance(text);
        const want = String((await E.loadPrefs()).tts_device_voice || '').toLowerCase();
        utt.voice = (want && voices.find(x => x.name.toLowerCase() === want)) || voices.find(x => x.default) || voices[0];
        utt.rate = parseFloat(ctx.values.tts_speed) || 1;
        playing = { stop: () => window.speechSynthesis.cancel() };
        preview.textContent = 'Stop';
        await new Promise((resolve, reject) => {
          utt.onend = resolve;
          utt.onerror = (e) => (e.error === 'interrupted' || e.error === 'canceled') ? resolve() : reject(new Error('Speech: ' + e.error));
          window.speechSynthesis.speak(utt);
        });
      } else {
        const res = await fetch('/api/tts/synthesize', {
          method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text, format: 'audio' }),
        });
        await throwIfNotOk(res, 'Synthesis failed');
        const url = URL.createObjectURL(await res.blob());
        const audio = new Audio(url);
        playing = { stop: () => { audio.pause(); URL.revokeObjectURL(url); } };
        preview.textContent = 'Stop';
        await new Promise((resolve, reject) => {
          audio.onended = () => { URL.revokeObjectURL(url); resolve(); };
          audio.onerror = () => { URL.revokeObjectURL(url); reject(new Error('Playback failed')); };
          audio.onpause = () => resolve();
          audio.play().catch(reject);
        });
      }
    } catch (e) {
      ctx.status.failed(errorText(e, 'Preview failed.'));
    } finally {
      playing = null;
      preview.textContent = 'Preview';
    }
  });
  return el('div', { class: 'settings-col' },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: prov.sel.id || null }, 'Server engine'), prov.sel),
    privacy, modelRow, voiceRow, voiceNoteEl,
    el('div', { class: 'settings-row' }, el('span', { class: 'settings-label' }), preview));
}

/** Composer overflow TTS Mode button follows Text to speech on / off (no reload). */
function _syncOverflowTts(on) {
  const b = document.getElementById('overflow-tts-btn');
  if (!b) return;
  b.hidden = !on;
  b.style.display = on ? '' : 'none';
  if (!on) {
    b.classList.remove('active');
    if (window.aiTTSManager) window.aiTTSManager.autoPlay = false;
  }
}

async function _refreshMic() {
  try {
    const rec = (await import('../speech/voiceRecorder.js')).default;
    await rec.refreshSttProvider();
  } catch (_) { /* no recorder */ }
}

async function _stt(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const enabled = (await _endpoints()).filter(ep => ep.is_enabled);
  const hears = ep => (ep.models || []).some(m => _STT_MODEL_RE.test(m));
  const prov = _providerSelect(ctx, 'stt_provider', [['none', 'None: devices transcribe on their own'], ['local', 'faster-whisper on this server']],
    enabled.filter(hears), enabled.filter(ep => !hears(ep)));
  const privacy = _note('', { 'data-privacy': 'stt' });
  const modelSel = el('select', { class: 'settings-select', id: id('set-sttModelSelect'), 'aria-label': 'Transcription model', 'data-setting-key': 'stt_model' });
  _STT_MODELS.forEach(([v, l]) => modelSel.append(el('option', { value: v }, l)));
  const modelIn = el('input', { type: 'text', class: 'settings-select', id: id('set-sttModelInput'), placeholder: 'whisper-1, parakeet-tdt-0.6b-v3 ...', 'aria-label': 'Transcription model' });
  const lang = el('input', { type: 'text', class: 'settings-select', id: id('set-sttLangInput'), placeholder: 'auto (or en, de, sv ...)', 'aria-label': 'Language', 'data-setting-key': 'stt_language' });
  const modelRow = el('div', { class: 'settings-row set-row', id: id('set-sttModelRow') }, el('label', { class: 'settings-label' }, 'Model'), modelSel, modelIn);
  const isEp = () => prov.sel.value.startsWith('endpoint:');
  let last = null;
  ctx.onValues(v => {
    prov.set(v.stt_provider);
    privacy.textContent = _privacyLine(prov.sel);
    if (document.activeElement !== modelIn) modelIn.value = v.stt_model || '';
    modelSel.value = _STT_MODELS.some(([m]) => m === v.stt_model) ? v.stt_model : 'base';
    if (document.activeElement !== lang) lang.value = v.stt_language || '';
    const ep = isEp();
    _shown(modelRow, prov.sel.value === 'local' || ep);
    _shown(modelSel, !ep); _shown(modelIn, ep);
    const off = ctx.readonly || v.stt_enabled !== true;
    [modelSel, modelIn, lang].forEach(n => { n.disabled = off; });
    prov.sel.disabled = ctx.readonly;
    const key = `${v.stt_enabled}|${v.stt_provider}`;
    if (key !== last) { last = key; _refreshMic(); }
  });
  prov.sel.addEventListener('change', () => {
    const p = prov.sel.value;
    const patch = { stt_provider: p };
    if (p === 'local') patch.stt_model = 'base';
    else if (p.startsWith('endpoint:')) patch.stt_model = '';
    ctx.save(patch).catch(() => {});
  });
  modelSel.addEventListener('change', () => ctx.save({ stt_model: modelSel.value }).catch(() => {}));
  modelIn.addEventListener('change', () => ctx.save({ stt_model: modelIn.value.trim() }).catch(() => {}));
  lang.addEventListener('change', () => ctx.save({ stt_language: lang.value.trim() }).catch(() => {}));
  return el('div', { class: 'settings-col', id: id('set-sttConfigWrap') },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: prov.sel.id || null }, 'Server engine'), prov.sel),
    privacy, modelRow,
    el('div', { class: 'settings-row set-row', id: id('set-sttLangRow') }, el('label', { class: 'settings-label', for: lang.id || null }, 'Language'), lang));
}

const _ENGINE_LABELS = [['auto', 'Auto (this device when it can, else the server)'], ['device', 'On this device'], ['server', 'On the server']];

async function _speechEngines(ctx) {
  const E = await import('../speech/engines.js');
  const box = el('div', { class: 'settings-col', 'data-speech-engines': '' });
  const select = (label, options, aria) => {
    const sel = el('select', { class: 'settings-select', 'aria-label': aria });
    options.forEach(([v, l]) => sel.append(el('option', { value: v }, l)));
    const row = el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label' }, label), sel);
    return { sel, row };
  };
  const stt = select('Dictation runs', _ENGINE_LABELS, 'Where speech to text runs');
  const sttNow = _note('', { 'data-engine-now': 'stt' });
  const model = select('On-device model', [], 'On-device speech model');
  const tts = select('Read aloud runs', _ENGINE_LABELS, 'Where text to speech runs');
  const ttsNow = _note('', { 'data-engine-now': 'tts' });
  const voice = select('Device voice', [], 'Voice on this device');
  const mic = select('Microphone button', [['toggle', 'Tap to start, tap to stop'], ['hold', 'Hold to talk']], 'Microphone button');
  const only = el('input', { type: 'checkbox', id: ctx.isPage ? 'set-speechDeviceOnly' : null });
  const onlyRow = el('label', { class: 'settings-row admin-toggle-sub' }, only, ' Only on this device (other devices keep their own choice)');
  box.append(
    _note('Audio never goes to a third party: on this device it stays on the device; on the server it goes to your Outis server (or a host you added) only.'),
    stt.row, sttNow, model.row, tts.row, ttsNow, voice.row, mic.row, onlyRow);
  let pref = await E.loadPrefs();
  async function show() {
    let sttStats = {}, ttsStats = {};
    try { sttStats = await apiJson('/api/stt/stats'); } catch (_) { /* off */ }
    try { ttsStats = await apiJson('/api/tts/stats'); } catch (_) { /* off */ }
    stt.sel.value = pref.stt_engine; tts.sel.value = pref.tts_engine; mic.sel.value = pref.mic_mode;
    only.checked = !!pref.deviceOnly;
    const packs = sttStats.device_models || [];
    const fallback = packs.includes(sttStats.device_default) ? sttStats.device_default : packs[0];
    model.sel.replaceChildren(el('option', { value: '' }, fallback ? `Default (${fallback})` : 'Default'));
    packs.forEach(m => model.sel.append(el('option', { value: m }, m)));
    model.sel.value = pref.stt_device_model || '';
    _shown(model.row, packs.length > 0);
    const voices = E.localVoices();
    voice.sel.replaceChildren(el('option', { value: '' }, "Device's default"),
      ...voices.map(x => el('option', { value: x.name }, x.name)));
    if (pref.tts_device_voice && !voices.some(x => x.name === pref.tts_device_voice)) {
      voice.sel.append(el('option', { value: pref.tts_device_voice }, `${pref.tts_device_voice} (not on this device)`));
    }
    voice.sel.value = pref.tts_device_voice || '';
    _shown(voice.row, voices.length > 0 || !!pref.tts_device_voice);
    const caps = await E.probeCapsFull(sttStats.device_models || []);
    sttNow.textContent = 'Now: ' + E.describe(E.chooseStt(pref, sttStats, caps));
    ttsNow.textContent = 'Now: ' + E.describe(E.chooseTts(pref, ttsStats, E.localVoices(), caps));
  }
  async function save() {
    pref = { ...pref, stt_engine: stt.sel.value, tts_engine: tts.sel.value, mic_mode: mic.sel.value, stt_device_model: model.sel.value,
      tts_device_voice: voice.sel.value };
    try {
      await E.savePrefs(pref, { deviceOnly: only.checked });
      pref.deviceOnly = only.checked;
    } catch (e) { ctx.status.failed(errorText(e, 'Could not save.')); }
    await show();
    _refreshMic();
    if (window.aiTTSManager) window.aiTTSManager.checkAvailability();
  }
  [stt.sel, tts.sel, mic.sel, model.sel, voice.sel, only].forEach(n => n.addEventListener('change', save));
  ctx.onValues(() => { show(); });
  return box;
}

async function _speechPacks(ctx) {
  const box = el('div', { class: 'settings-col', 'data-speech-packs': '' });
  const list = el('div', { class: 'settings-col' });
  box.append(_note('Downloaded once by this server (checksums verified) and served to your browsers from here: browsers never fetch models from the internet.'), list);
  let timer = null;
  let off = null;
  let live = null;
  function follow(busy) {
    clearTimeout(timer);
    if (!busy || !box.isConnected) { if (off) { off(); off = null; } return; }
    const first = !off;
    if (first) {
      off = () => {};
      import('../ui/live.js').then((m) => {
        if (!off) return;
        live = m;
        off = m.subscribe('status', (ping) => {
          if (ping.resync || (ping.what || []).includes('speech_pack')) render();
        });
      }).catch(() => { /* no feed: the timer reads */ });
    }
    // feed up: STATUS_BACKSTOP_SECONDS; first read soon (a ping before the feed opened is lost)
    timer = setTimeout(render, first ? 1000 : live?.connected() ? 60000 : 3000);
  }
  async function render() {
    let packs = [];
    try { packs = (await apiJson('/api/speech/packs')).packs || []; } catch (e) { list.replaceChildren(_note(errorText(e))); return; }
    list.replaceChildren();
    let busy = false;
    for (const p of packs) {
      const pct = p.total ? Math.round((p.done / p.total) * 100) : 0;
      let state = p.installed ? 'Ready' : 'Not downloaded';
      if (p.state === 'downloading') { state = `Downloading ${pct}%`; busy = true; }
      else if (p.state === 'failed') state = `Failed: ${p.error}`;
      else if (p.state === 'cancelled') state = 'Cancelled';
      const meta = _note(`${_fmtMB(p.size)}${p.languages ? ' · ' + p.languages : ''} · ${state}`, { 'data-pack-state': p.state });
      const act = el('span', { class: 'settings-row-actions' });
      const call = (method, path) => async () => {
        try { await apiJson(`/api/speech/packs/${encodeURIComponent(p.id)}${path}`, { method }); } catch (e) { ctx.status.failed(errorText(e)); }
        render();
      };
      if (!ctx.readonly) {
        let b;
        if (p.state === 'downloading') { b = btn('Cancel', 'admin-btn-sm'); b.addEventListener('click', call('POST', '/cancel')); }
        else if (!p.installed) { b = btn(`Download (${_fmtMB(p.size)})`, 'admin-btn-sm', null, { attrs: { 'data-pack-download': p.id } }); b.addEventListener('click', call('POST', '/download')); }
        else { b = btn('Delete', 'admin-btn-sm'); b.addEventListener('click', call('DELETE', '')); }
        act.append(b);
      }
      const bar = el('progress', { max: '100', value: String(pct), class: 'set-progress' });
      _shown(bar, p.state === 'downloading');
      list.append(el('div', { class: 'settings-row', 'data-pack': p.id },
        el('div', { class: 'settings-col', style: 'flex:1;min-width:0' }, el('span', { class: 'settings-label' }, p.label), meta, bar), act));
    }
    follow(busy);
  }
  ctx.onValues(() => { render(); });
  return box;
}


const _SHARE_WHO = {
  lookout: ['Lookout', 'Automatic reviews of the chat. Ask Lookout and Review now always start at once.'],
  reviewer: ['Approval reviewer', 'Checks held tool calls. The agent turn waits for its answer, so it rarely competes with your chat.'],
  automations: ['Automations', 'Scheduled runs: when a due one starts and how its calls share the model. Run now always starts at once.'],
  background: ['After-turn and tidy work', 'Chat titles, memory, entity and skill extraction after a turn, Tidy perspectives.'],
  helpers: ['Helpers', 'Sub-agents a chat runs in the background. On a host with one slot the chat pauses while a helper runs.'],
};

const _SHARE_LEGEND = 'Wait until idle: never slows your chat, may start late. Use a free slot: starts at once while '
  + 'the slots left for chat stay free, otherwise waits (a single-slot host has none to spare). Run anyway: '
  + 'sends at once and the server queues it; your next message may wait behind it. Automations can also stop '
  + 'when you start chatting. Cloud APIs are never held back.';

function _shareTable(ctx) {
  const rows = [];
  for (const consumer of C_SHARE_ORDER) {
    const key = `model_share_${consumer}`;
    const [name, who] = _SHARE_WHO[consumer];
    const uses = ctx.row(key, { label: `${name}: uses` });
    const leave = ctx.row(`${key}_leave`, { label: `${name}: slots left for chat`, enabledWhen: v => v[key] === 'slot',
      offTitle: 'Used by "Use a free slot"',
      describe: n => (n ? `${name} leaves ${_plural(n, 'slot')} free for your chat.` : `${name} may take the last free slot.`) });
    if (!uses || !leave) continue;
    rows.push({ attrs: { 'data-share-consumer': consumer },
      cells: { who: el('span', { class: 'settings-label', title: who }, name), uses, leave } });
  }
  const table = compactTable({ label: 'Sharing a local host', rows, columns: [
    { key: 'who', label: 'Work' }, { key: 'uses', label: 'Uses' }, { key: 'leave', label: 'Slots left for chat' }] });
  table.classList.add('set-share-table');
  return el('div', { class: 'settings-col set-share' },
    el('div', { class: 'settings-advanced-heading' }, 'Sharing a local host'),
    _note('How work besides your chat uses a local model host with several parallel slots.'),
    table, _note(_SHARE_LEGEND, { 'data-share-legend': '' }));
}

const C_SHARE_ORDER = ['reviewer', 'lookout', 'background', 'helpers', 'automations'];

function _timezone(ctx) {
  const id = (s) => (ctx.isPage ? s : null);
  const input = el('input', { type: 'text', class: 'settings-select', id: id('set-automation-timezone'), list: ctx.isPage ? 'set-automation-timezone-list' : null,
    spellcheck: 'false', placeholder: 'Blank = your device', 'aria-label': 'Fixed automations timezone', 'data-setting-key': 'automation_timezone', disabled: true });
  const list = el('datalist', { id: ctx.isPage ? 'set-automation-timezone-list' : null });
  try { ((Intl.supportedValuesOf && Intl.supportedValuesOf('timeZone')) || []).forEach(z => list.append(el('option', { value: z }))); } catch (_) { /* old browser */ }
  if (!ctx.isPage) {
    const lid = `${ctx.token}-tz`;
    list.id = lid;
    input.setAttribute('list', lid);
  }
  const browserBtn = btn("Use this browser's time zone", 'admin-btn-sm', null, { attrs: { id: id('set-automation-timezone-browser') } });
  const source = el('div', { class: 'admin-toggle-sub', id: id('set-automation-timezone-source') });
  const err = el('div', { class: 'sp-error', role: 'alert' });
  const commit = () => {
    const value = input.value.trim();
    if (value === (ctx.values.automation_timezone || '')) return;
    ctx.save({ automation_timezone: value }, {
      describe: () => (value ? `Automation times are now fixed to ${value}; existing automations were converted.` : 'Automation times now follow your device; existing automations were converted.'),
    }).then(() => { err.textContent = ''; }).catch(e => { err.textContent = errorText(e, 'Not saved.'); });
  };
  input.addEventListener('change', commit);
  input.addEventListener('input', () => { err.textContent = ''; });
  browserBtn.addEventListener('click', () => {
    try { input.value = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch (_) { /* no Intl */ }
    commit();
  });
  ctx.onValues(v => {
    if (document.activeElement !== input) input.value = v.automation_timezone || '';
    input.disabled = browserBtn.disabled = ctx.readonly;
    source.textContent = v.automation_timezone ? '' : 'Blank: automations follow the zone of the device you last used.';
  });
  return el('div', { class: 'set-row-wrap', 'data-setting-row': 'automation_timezone' },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: input.id || null }, 'Timezone'),
      el('div', { class: 'set-row-control' }, input, list, browserBtn)), source, err);
}

function _auditTime(ctx) {
  const input = el('input', { type: 'text', class: 'settings-select settings-num', id: ctx.isPage ? 'set-automation-audit-time' : null,
    inputmode: 'numeric', placeholder: '08:00', 'aria-label': 'Audit time', 'data-setting-key': 'automation_audit_time', disabled: true });
  const err = el('div', { class: 'sp-error', role: 'alert' });
  input.addEventListener('change', () => {
    const value = input.value.trim();
    if (!/^([01]?\d|2[0-3]):[0-5]\d$/.test(value)) { err.textContent = 'Audit time must be a time like 08:00. Not saved.'; return; }
    err.textContent = '';
    ctx.save({ automation_audit_time: value }).catch(e => { err.textContent = errorText(e, 'Not saved.'); });
  });
  ctx.onValues(v => {
    if (document.activeElement !== input) input.value = v.automation_audit_time || '08:00';
    input.disabled = ctx.readonly || v.automation_audit_enabled === false;
  });
  return el('div', { class: 'set-row-wrap', 'data-setting-row': 'automation_audit_time' },
    el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label', for: input.id || null }, 'Audit time'),
      el('div', { class: 'set-row-control' }, input, el('span', { class: 'set-unit' }, 'in the automations timezone'))), err);
}

function _clockRow(key, label, { allowEmpty = false, unit = 'in your time zone', fallback = '' } = {}) {
  return (ctx) => {
    const input = el('input', { type: 'text', class: 'settings-select settings-num', inputmode: 'numeric',
      placeholder: allowEmpty ? 'none' : (fallback || '07:00'), 'aria-label': label, 'data-setting-key': key, disabled: true });
    const err = el('div', { class: 'sp-error', role: 'alert' });
    input.addEventListener('change', () => {
      const value = input.value.trim();
      if (!(allowEmpty && !value) && !/^([01]?\d|2[0-3]):[0-5]\d$/.test(value)) {
        err.textContent = `${label} must be a time like 07:00${allowEmpty ? ' or empty' : ''}. Not saved.`;
        return;
      }
      err.textContent = '';
      ctx.save({ [key]: value }).catch(e => { err.textContent = errorText(e, 'Not saved.'); });
    });
    ctx.onValues(v => {
      if (document.activeElement !== input) input.value = v[key] ?? fallback;
      input.disabled = ctx.readonly || v.overnight_queue_enabled === false;
    });
    return el('div', { class: 'set-row-wrap', 'data-setting-row': key },
      el('div', { class: 'settings-row set-row' }, el('label', { class: 'settings-label' }, label),
        el('div', { class: 'set-row-control' }, input, el('span', { class: 'set-unit' }, unit))), err);
  };
}

const _plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;


export function mediaMoveText(m) {
  if (m.state === 'failed') return `Moving media to ${m.to}/ failed: ${(m.problems || [])[0] || 'unknown error'}`;
  if (m.state === 'running') return `Moving ${m.files} media files to ${m.to}/...`;
  if (!m.moved) return `No saved media to move; new files go to ${m.to}/`;
  const parts = [`Moved ${m.moved} media file${m.moved === 1 ? '' : 's'} to ${m.to}/`];
  if (m.renamed) parts.push(`${m.renamed} renamed (name taken)`);
  if (m.pages) parts.push(`links in ${m.pages} page${m.pages === 1 ? '' : 's'} updated`);
  if (m.messages) parts.push(`${m.messages} chat message${m.messages === 1 ? '' : 's'} updated`);
  if ((m.problems || []).length) parts.push(`${m.problems.length} not moved`);
  return parts.join('; ');
}

async function _followMediaMove(move) {
  let ui = null;
  try { ui = (await import('../ui/widgets/ui.js?v=20261027b9')).default; } catch (_) { return; }
  const toast = (m) => {
    if (m.state === 'failed') ui.showError(mediaMoveText(m));
    else ui.showToast(mediaMoveText(m), { duration: m.state === 'running' ? 4000 : 6000 });
  };
  toast(move);
  let m = move;
  for (let i = 0; m.state === 'running' && i < 600; i++) {
    await new Promise(r => setTimeout(r, 2000));
    try {
      m = await apiJson('/api/auth/settings/media-move');
    } catch (_) { return; }
    if (m.id && move.id && m.id !== move.id) return;
  }
  if (m !== move) toast(m);
}

function _feedbackTypes(ctx) {
  const host = el('div', { class: 'lookout-set-kinds', id: ctx.isPage ? 'set-lookoutFeedback' : null,
    'data-setting-key': 'lookout_feedback' });
  let meta = null;
  let saving = false;
  const columns = [
    { key: 'type', label: 'Type', class: 'lk-col-type' },
    { key: 'on', label: 'On', class: 'lk-col-on' },
    { key: 'label', label: 'Card name', class: 'lk-col-label' },
  ];
  const render = () => {
    if (!meta) return;
    const groups = [['chat', 'Chat review'], ['pane', 'Window view (Lookout from the top bar)']];
    const nodes = [];
    for (const [mode, title] of groups) {
      const rows = (meta.kinds || []).filter(x => x.mode === mode).map(k => {
        const on = el('input', { type: 'checkbox', 'data-kind-on': '', 'aria-label': k.default_label, disabled: ctx.readonly || null });
        on.checked = !!k.on;
        const label = el('input', {
          type: 'text', class: 'settings-select', 'data-kind-label': '', maxlength: meta.label_max || 40,
          placeholder: k.default_label, 'aria-label': `Card name for ${k.default_label}`, disabled: ctx.readonly || null,
        });
        label.value = k.label !== k.default_label ? k.label : '';
        return {
          attrs: { 'data-kind': k.id, title: k.about || null },
          cells: {
            type: el('span', {}, el('span', { class: 'settings-label' }, k.default_label),
              el('span', { class: 'lk-about' }, k.about || '')),
            on: el('label', { class: 'admin-switch', title: `${k.default_label} on or off` }, on, el('span', { class: 'admin-slider' })),
            label,
          },
        };
      });
      nodes.push(el('div', { class: 'lookout-set-kind-group' }, title));
      nodes.push(compactTable({ columns, rows, label: `${title}: feedback types` }));
    }
    host.replaceChildren(...nodes);
  };
  const refresh = async (fresh) => {
    try {
      meta = await _meta(fresh);
      render();
    } catch (e) {
      host.replaceChildren(_note(friendlyError(e, 'The feedback types could not be loaded.')));
    }
  };
  const read = () => {
    const out = {};
    host.querySelectorAll('[data-kind]').forEach(row => {
      const entry = {};
      if (!row.querySelector('[data-kind-on]').checked) entry.off = true;
      const label = row.querySelector('[data-kind-label]').value.trim();
      if (label) entry.label = label;
      if (Object.keys(entry).length) out[row.dataset.kind] = entry;
    });
    return out;
  };
  host.addEventListener('change', async () => {
    saving = true;
    let ok = true;
    try { await ctx.save({ lookout_feedback: read() }); } catch (_) { ok = false; }
    saving = false;
    // Refusal restores saved state.
    if (ok) _meta(true).then(m => { meta = m; }).catch(() => {});
    else refresh(true);
  });
  ctx.onValues((_v, keys) => {
    if (saving || (keys && !keys.includes('lookout_feedback') && !keys.includes('*'))) return;
    // Never over name being typed.
    if (meta && host.contains(document.activeElement) && document.activeElement.type === 'text') return;
    refresh(!!meta);
  });
  return host;
}

const ACTION_WORDS = { favorite: 'favourite', unfavorite: 'unfavourite' };

function _actionLabel(a) {
  const action = a.action ? (ACTION_WORDS[a.action] || a.action.replace(/_/g, ' ')) : '';
  return action ? `${a.title}: ${action}` : a.title;
}

function _paneActions(ctx) {
  const host = el('div', { class: 'lookout-set-actions', id: ctx.isPage ? 'set-lookoutActionsOff' : null,
    'data-setting-key': 'lookout_actions_off' });
  let meta = null;
  let saving = false;
  const render = () => {
    if (!meta) return;
    const off = new Set(Array.isArray(ctx.values.lookout_actions_off) ? ctx.values.lookout_actions_off : []);
    const fb = ctx.values.lookout_feedback;
    const typeOff = !!(fb && typeof fb === 'object' && fb.action && fb.action.off === true);
    const areas = (meta.action_areas || []).map(area => el('div', { class: 'lookout-set-area', 'data-area': area.id },
      el('div', { class: 'settings-label' }, area.label),
      el('div', { class: 'lookout-set-area-actions set-chips' }, ...area.actions.map(a => {
        const box = el('input', { type: 'checkbox', 'data-action-id': a.id, disabled: (ctx.readonly || typeOff) || null });
        box.checked = !off.has(a.id);
        return el('label', {}, box, ` ${_actionLabel(a)}`);
      }))));
    host.replaceChildren(...(typeOff ? [_note('Suggested action is off above, so no action is offered. Turn it on to use these.')] : []), ...areas);
    host.toggleAttribute('data-type-off', typeOff);
  };
  host.addEventListener('outis:lookout-feedback-saved', render);
  _meta().then(m => { meta = m; render(); })
    .catch(e => host.replaceChildren(_note(friendlyError(e, 'The window actions could not be loaded.'))));
  host.addEventListener('change', async () => {
    const off = [...host.querySelectorAll('[data-action-id]')].filter(c => !c.checked).map(c => c.dataset.actionId);
    saving = true;
    try { await ctx.save({ lookout_actions_off: off }); } catch (_) { saving = false; render(); return; }
    saving = false;
  });
  ctx.onValues((_v, keys) => {
    if (saving || (keys && !keys.includes('lookout_actions_off') && !keys.includes('lookout_feedback') && !keys.includes('*'))) return;
    render();
  });
  return host;
}

function _reviewLenses(ctx) {
  if (!ctx.isPage) return null;
  const box = el('div', { class: 'settings-col set-grammar', id: 'set-lookout-review-steps' });
  let drawn = false;
  ctx.onValues((_v, keys) => {
    if (drawn && keys && !keys.includes('lookout_review_personas') && !keys.includes('*')) return;
    drawn = true;
    import('./tidyPage.js').then(m => m.refreshTidyPage(document.getElementById('settings-modal'))).catch(() => {});
  });
  return box;
}

const _never = (n, what, zero) => (n ? what(n) : zero);

function _tidyLenses(ctx) {
  if (!ctx.isPage) return null;
  const box = el('div', { class: 'settings-col set-grammar', id: 'set-organise-steps' });
  let drawn = false;
  ctx.onValues((_v, keys) => {
    if (drawn && keys && !keys.some(k => k === '*' || /^organise_.*_personas$/.test(k))) return;
    drawn = true;
    import('./tidyPage.js').then(m => m.refreshTidyPage(document.getElementById('settings-modal'))).catch(() => {});
  });
  return el('div', { class: 'settings-col' },
    _note('In order; perspectives run at once when the Utility host has free slots, else one after another. Each persona\'s lens is edited in Settings > Personas.'), box);
}

function _tagAllRow(ctx) {
  const tagBtn = btn('Add aliases to all pages now', 'admin-btn-sm', null, { attrs: { id: ctx.isPage ? 'set-library-tag-all' : null, disabled: ctx.readonly || null } });
  const msg = el('span', { class: 'set-status', role: 'status', 'aria-live': 'polite' });
  tagBtn.addEventListener('click', async () => {
    tagBtn.disabled = true;
    msg.textContent = 'Adding aliases…';
    try {
      const { runHousekeeping, progressCount } = await import('../data/housekeepingRuns.js');
      await runHousekeeping('organise_cards', { area: 'wiki', tag_all: true }, {
        onProgress: (run) => { const n = progressCount(run); msg.textContent = n ? `Adding aliases ${n}` : 'Adding aliases…'; },
      });
      msg.textContent = '';
    } catch (e) {
      msg.textContent = friendlyError(e, 'The run did not start.');
    } finally {
      tagBtn.disabled = !!ctx.readonly;
    }
  });
  return el('div', { class: 'settings-row', style: 'justify-content:flex-start;gap:8px;' },
    tagBtn, msg, _note('Does the whole library at once in the background (Utility model); the nightly pass covers new and changed pages.'));
}


async function _aboutRows() {
  let v = {};
  try { v = await apiJson('/api/version'); } catch (_) { /* offline: credit still shows */ }
  const commit = String(v.source_commit || '').slice(0, 12);
  const version = (formatSettingsBuildInfo(v) || {}).versionLabel || '';
  const source = safeUrl(v.source_url, { allow: WEB }) || UPSTREAM_URL;
  const line = (label, ...value) => el('div', { class: 'settings-row set-about-row' },
    el('span', { class: 'settings-label' }, label), el('span', { class: 'set-about-value' }, ...value));
  const box = el('div', { class: 'settings-col', id: 'set-about' });
  box.append(
    line('Version', version || 'unknown',
      commit ? el('span', { class: 'set-about-commit', title: v.source_commit }, ` · ${commit}`) : null),
    line('Project', `${v.name || BRAND_NAME}, a fork of `, _LINK(UPSTREAM_URL, UPSTREAM_NAME),
      ' (github.com/odysseus-dev/odysseus)'),
    line('Licence', _LINK(LICENSE_URL, LICENSE_NAME)),
    line('Source', _LINK(source, source.replace(/^https?:\/\//, ''))),
  );
  return box;
}


let _ctxFigP = null;
let _ctxFigAt = 0;

/** GET /api/auth/settings/context-effective, shared for 500 ms. */
function _contextFigures() {
  const now = Date.now();
  if (!_ctxFigP || now - _ctxFigAt > 500) {
    _ctxFigAt = now;
    _ctxFigP = apiJson('/api/auth/settings/context-effective').catch(e => { _ctxFigP = null; throw e; });
  }
  return _ctxFigP;
}

const _num = n => Number(n || 0).toLocaleString('en-US');

function _contextLines(d) {
  const inp = d.input || {};
  const who = d.model ? `${d.model}` : 'your default model';
  let budget;
  if (inp.mode === 'off') budget = 'Input budget: off (only the window limits a step).';
  else if (inp.mode === 'set') budget = `Input budget: ${_num(inp.budget)} tokens (set by you).`;
  else if (inp.mode === 'auto') budget = `Input budget: ${_num(inp.budget)} tokens (auto: ${d.headroom_percent}% of the window).`;
  else budget = `Input budget: ${_num(inp.budget)} tokens until the model's window is known.`;
  if (inp.small) budget += ' Small-window limit applies.';
  const lines = [];
  if (d.window) {
    lines.push(`With ${who} (${_num(d.window)}-token window):`, budget);
    lines.push(d.auto_compact
      ? `Compaction starts at ${_num(d.compact_at_tokens)} tokens (${d.compact_at_percent}%); a summary takes at most ${_num(d.summary_max_tokens)}; about ${_num(d.keep_recent_tokens)} recent tokens stay word for word.`
      : `Automatic summaries are off: past ${_num(d.compact_at_tokens)} tokens (${d.compact_at_percent}%) old turns are only folded or dropped.`);
  } else {
    lines.push(`No context window is known for ${who} yet.`, budget);
  }
  if (d.tools) lines.push(`Tool results: up to ${_num(d.tools.result_chars)} characters each (MCP ${_num(d.tools.mcp_chars)}), ${_num(d.tools.step_chars)} per step; reads page ${_num(d.tools.read_chars)} at a time. Bigger output is saved to a file the agent reads in parts.`);
  return lines;
}

function _contextEffective(ctx) {
  const box = el('div', { class: 'admin-toggle-sub set-context-effective', 'data-context-effective': '', role: 'status' },
    'Working out the figures for your model…');
  let seq = 0;
  ctx.onValues(async () => {
    const mine = ++seq;
    let d;
    try { d = await _contextFigures(); } catch (e) {
      if (mine === seq) box.textContent = friendlyError(e, 'The figures for your model could not be loaded.');
      return;
    }
    if (mine !== seq) return;
    box.replaceChildren(..._contextLines(d).map((t, i) => el('div', i ? {} : { class: 'settings-label' }, t)));
  });
  return box;
}

function _promptCacheLine(r) {
  const pct = r.hit_ratio == null ? '?' : `${Math.round(r.hit_ratio * 100)}%`;
  let t = `${r.model || r.endpoint} (${r.workload}): ${pct} of prompt tokens reused over the last ${r.window} requests`;
  if (r.reprocessed_recent) t += `; ${r.reprocessed_recent} later turn${r.reprocessed_recent === 1 ? '' : 's'} re-read the whole prompt`;
  return t + '.';
}

function _promptCache() {
  const box = el('div', { class: 'admin-toggle-sub', 'data-prompt-cache': '', role: 'status', hidden: true });
  apiJson('/api/diagnostics/prompt-cache').then(d => {
    const rows = (d && d.prompt_cache) || [];
    if (!rows.length) return;
    box.replaceChildren(el('div', { class: 'settings-label' }, 'Prompt cache (local hosts, since start):'),
      ...rows.map(r => el('div', { style: r.reprocessed_recent ? 'color: var(--red)' : null }, _promptCacheLine(r))));
    box.hidden = false;
  }).catch(() => {});
  return box;
}

const _AGENT_TIME_WINDOWS = [[1, '1 h'], [24, '24 h'], [168, '7 days']];

function _secs(v) {
  const n = Number(v || 0);
  if (n >= 3600) return `${(n / 3600).toFixed(1)} h`;
  if (n >= 60) return `${(n / 60).toFixed(1)} min`;
  return `${n.toFixed(1)} s`;
}

function _agentTimeBody(d, hours) {
  const nodes = [];
  const label = (_AGENT_TIME_WINDOWS.find(w => w[0] === hours) || [0, `${hours} h`])[1];
  nodes.push(el('div', { class: 'settings-label' },
    `Where agent time went (last ${label}): ${d.runs_count} run${d.runs_count === 1 ? '' : 's'}, ${_secs(d.wall_s)}.`));
  if (!d.runs_count) {
    nodes.push(_note(d.enabled === false ? 'Recording is off.' : 'No agent runs recorded in this window.'));
    return nodes;
  }
  const labels = d.labels || {};
  const cats = Object.entries(d.split_s || {}).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
  nodes.push(compactTable({
    label: 'Run time by kind of work',
    columns: [{ key: 'what', label: 'Work' }, { key: 'pct', label: 'Share' }, { key: 'time', label: 'Time' }],
    rows: cats.map(([k, v]) => ({ cells: { what: labels[k] || k, pct: `${d.split_pct[k]}%`, time: _secs(v) } })),
  }));
  const hit = d.cache_hit_ratio == null ? 'not reported' : `${Math.round(d.cache_hit_ratio * 100)}% reused`;
  nodes.push(el('div', {}, `Output over whole runs: ${d.effective_tps ?? '?'} tokens/s (model decode: ${d.decode_tps ?? '?'} tokens/s). `
    + `Prompt cache: ${hit}; per round ${_num(d.new_tokens_per_round)} new and ${_num(d.cached_tokens_per_round)} cached prompt tokens.`));
  for (const f of d.flags || []) nodes.push(el('div', { style: 'color: var(--red)', 'data-agent-time-flag': f.key }, f.text));
  const slow = (d.top_spans || []).slice(0, 5);
  if (slow.length) {
    nodes.push(compactTable({
      label: 'Slowest steps',
      columns: [{ key: 'what', label: 'Slowest steps' }, { key: 'time', label: 'Time' }, { key: 'note', label: '' }],
      rows: slow.map(s => ({ cells: {
        what: `${s.kind} ${s.purpose}`, time: _secs(s.dur),
        note: [s.outcome !== 'ok' ? s.outcome : '', s.wait_ms > 1000 && s.held_by ? `waited ${_secs(s.wait_ms / 1000)} behind ${s.held_by}` : '']
          .filter(Boolean).join('; '),
      } })),
    }));
  }
  nodes.push(_note('Full report on the server: scripts/dev/perf/agent_time.py.'));
  return nodes;
}

function _agentTime() {
  const box = el('div', { class: 'admin-toggle-sub', 'data-agent-time': '', role: 'status' });
  const out = el('div', { class: 'settings-col' });
  let hours = 24;
  let seq = 0;
  const pick = el('div', { class: 'settings-row', style: 'justify-content:flex-start;gap:8px;' },
    ..._AGENT_TIME_WINDOWS.map(([h, text]) => {
      const b = btn(text, 'admin-btn-sm', null, { attrs: { 'data-hours': String(h), 'aria-pressed': String(h === hours) } });
      b.addEventListener('click', () => { hours = h; load(); });
      return b;
    }));
  async function load() {
    const mine = ++seq;
    pick.querySelectorAll('[data-hours]').forEach(b => b.setAttribute('aria-pressed', String(Number(b.dataset.hours) === hours)));
    renderLoading(out, 'Adding up agent time…');
    let d;
    try { d = await apiJson(`/api/diagnostics/agent-time?hours=${hours}&runs=3`); } catch (e) {
      if (mine !== seq) return;
      if (e.status === 403) { box.hidden = true; return; }
      renderError(out, { text: 'The agent time report could not be loaded.', error: e, onRetry: load });
      return;
    }
    if (mine !== seq) return;
    out.replaceChildren(..._agentTimeBody(d, hours));
  }
  box.append(pick, out);
  load();
  return box;
}

const _shownValue = v => (v === true ? 'on' : v === false ? 'off' : _num(v));

function _contextElsewhere(ctx) {
  const box = el('div', { class: 'admin-toggle-sub', 'data-context-elsewhere': '' });
  let seq = 0;
  ctx.onValues(async () => {
    const mine = ++seq;
    let d;
    try { d = await _contextFigures(); } catch (_) { return; }
    if (mine !== seq) return;
    box.replaceChildren(el('div', {}, 'Also limits each turn (set elsewhere):'),
      ...(d.elsewhere || []).map(r => el('div', {}, `${r.label}: ${_shownValue(r.value)} (${r.where})`)));
  });
  return box;
}


export const CARD_DEFS = {
  'lookout.core': {
    title: 'Lookout', page: 'lookout', icon: ICON.eye, strip: ['Lookout '],
    intro: 'A quiet side reviewer (the cow above the message box, and Lookout in the top bar for the window you are in). It reads, looks things up read-only and offers suggestions. Nothing happens until you click, except tips it may pass to the agent when you allow that below.',
    keys: ['lookout_pane_auto', 'lookout_tell_agent'],
    rows: [
      { key: 'lookout_mode', hint: 'Chat reviews, Ask, the window view and the agent\'s ask_lookout. The weekly System review runs separately (pause its automation in Automations).' },
      { key: 'lookout_tell_agent', hint: 'Off: tips wait in the Lookout popup (click the cow above the message box) until you click Send to agent. On: tips and checks go to the agent with your next message, labelled as advisory notes.' },
      { key: 'lookout_every', hint: 'Counts your messages since the last review. A persona can set its own (Personas). Review in the Lookout popup always works. Like an automation, a review takes a free slot on its model host, during an answer too; with none free it waits (Settings > Roles > Advanced, Sharing a local host). One review at a time per chat.' },
      { key: 'lookout_lessons', hint: 'After a turn, the review may propose one lasting improvement: a fix after a mistake, or a pattern, approach, preference or shortcut worth keeping. It is a memory, a fact on an entity, a wiki page edit or a skill change, shown exactly; the card says which kind. Nothing is written until you click Save (Undo after); a skill change becomes an update for review. "Only when something went wrong": fixes only, after a failed or repeated tool call, a stopped turn, a message you sent during the turn, or a plan issue the agent logged. Off: switch off Lesson in What Lookout may suggest.' },
      { key: 'lookout_mute_new_chats', hint: 'New chats get no automatic reviews until you unmute them in the Lookout popup.' },
      { key: 'lookout_needs_you', hint: 'Off: Lookout stays quiet; only the cow above the message box shows a count.' },
    ],
    advanced: [
      { key: 'lookout_interrupt', enabledWhen: _tellOn, offTitle: 'Turn on May tell the agent directly first',
        hint: 'Tips found while the agent works reach it at its next step. Off: they wait for your next message.' },
      { key: 'lookout_interrupts_per_turn', enabledWhen: v => _tellOn(v) && v.lookout_interrupt !== 'off', offTitle: 'Turn on May tell the agent directly first',
        hint: 'With "May tell the agent directly" on, a tip found while the agent works reaches it at its next step, as Lookout\'s advice (up to this many per answer; the rest go with your next message). Important = wrong path, missed instruction, unsafe step, much better tool.' },
      { key: 'lookout_first_answer', enabledWhen: _tellOn, offTitle: 'Turn on May tell the agent directly first',
        hint: 'Quick check: when you send a message, Lookout makes one short call (no tools) for a must-know tip, and the agent waits up to 4 seconds for it before it starts. Only when the Lookout model has a free slot right now; otherwise the agent starts at once. The full review after it never repeats that tip.' },
      { key: 'lookout_context_tasks', hint: 'Chat reviews and Ask start with your open tasks and upcoming subscribed events that share words with the chat, so a card can name or tick one. Off: Lookout looks them up itself only when it thinks to.' },
      { custom: _paneAuto },
      { link: 'wakeup_lookout_watch', page: 'tools' },
    ],
    onSaved(keys) {
      if (keys.includes('lookout_mode')) {
        try { window.lookout?.refresh?.(); window.lookoutPane?.reloadConfig?.(); } catch (_) { /* not loaded */ }
      }
    },
  },
  'lookout.feedback': {
    title: 'What Lookout may suggest', page: 'lookout', icon: ICON.list,
    intro: 'What Lookout may suggest, and the name each card shows. A type that is off is not asked for and never shown.',
    keys: ['lookout_feedback', 'lookout_actions_off'],
    rows: [{ custom: _feedbackTypes }],
    advanced: [
      { heading: 'Actions on windows' },
      { custom: (ctx) => el('div', { class: 'settings-col' },
        _note('Changes a "Suggested action" card may offer, per window. Each still runs only after you confirm it, as you. Lookout never deletes and never sends mail.'),
        _paneActions(ctx)) },
    ],
    onSaved(keys) {
      if (!keys.includes('lookout_feedback')) return;
      document.querySelectorAll('.lookout-set-actions').forEach(n => n.dispatchEvent(new CustomEvent('outis:lookout-feedback-saved')));
    },
  },
  'lookout.limits': {
    title: 'Model and limits', page: 'lookout', icon: ICON.sliders, strip: ['Lookout '],
    keys: ['lookout_endpoint_id', 'lookout_model', 'lookout_instructions'],
    rows: [
      { custom: _roleLine('lookout') },
    ],
    advanced: [
      { key: 'lookout_thinking', hint: 'Off (default): reviews, Ask and window looks ask the model to answer without thinking first, which is much faster on a local model and leaves the reply budget to the answer. On: a thinking model reasons first (slower; may hit the time limit). The quick check before the first answer never thinks.' },
      { key: 'lookout_effects_compact',
        get hint() {
          return 'On (default): the Utility model shortens the stored records of what each Lookout note did to the agent and labels the reaction (followed, partly, ignored, pushed back). '
            + (window._isAdmin !== false ? 'It runs before Export for analysis, and overnight once the records pass 50 MB. ' : 'It runs overnight once the records pass 50 MB. ')
            + 'Off: records stay whole until they age out (180 days).';
        } },
      { key: 'lookout_max_rounds', hint: 'Per chat review, Ask or window look (1 to 10). The weekly System review has its own budget.' },
      { key: 'lookout_max_tool_calls', hint: 'Per chat review, Ask or window look (1 to 20).' },
      { key: 'lookout_timeout_seconds', hint: 'A chat review stops at this limit. Ask waits at most 120 s and a window look 150 s, or this limit when it is lower.' },
      { heading: 'Instructions' },
      { custom: (ctx) => el('div', { class: 'settings-col' },
        _note('Lookout\'s own instructions for each mode: what to focus on and how to write. They sit inside a fixed frame that keeps its tools read-only, the rule that chat and window content is data, the feedback types and the reply format. If a reply no longer parses, Lookout uses the built-in instructions for that run and notes it in the log.'),
        _lookoutInstructions(ctx)) },
    ],
  },
  'lookout.review': {
    title: 'System review', page: 'lookout', icon: ICON.research, strip: ['System review: '],
    intro: 'A weekly outside look at how you use Outis (the "Lookout: System Review" automation, Mondays; Review now in Lookout > System review). It writes memories, entities and wiki pages with Undo, offers setting, automation and skill cards in Lookout and files its report in the wiki Reviews folder.',
    keys: ['lookout_review_personas'],
    rows: [
      { custom: _reviewLenses },
    ],
    advanced: [
      { key: 'lookout_review_tokens', hint: 'Estimated model tokens one review may use; each call stays under 60000.' },
    ],
  },
  'agent.loop': {
    title: 'Agent', page: 'tools', icon: ICON.wrench,
    intro: 'How the agent plans, answers and keeps the tools it asked for.',
    rows: [
      { key: 'plan_cards_mode', hint: 'When the agent proposes a plan (kept with the chat, shown in its plan rail). First message and big tasks (default): a chat\'s first request gets a short plan unless it is short or obvious; later, big tasks only. Big tasks: 3 or more steps that change things. Who approves follows Tool approvals (Security > Approve): auto-review approves a plan and it runs, unless a step is destructive and you did not ask for it, or risky and can\'t be undone (permanent deletes, sending, payments, other people\'s data, permissions); then it waits for you with the reason. Manual: every plan waits for you. Plan mode (the Plan chip, Shift+Tab in the message box or /plan) always ends with a plan that waits for you.' },
      { key: 'plan_verify', hint: 'After the agent ticks the last step of an approved plan, one more short turn checks with read-only tools that the goal was really met. Passed: the plan is done, with the check\'s note. Failed: the steps to redo open again and the plan continues. Stop in the plan view (or Stop this chat) ends the check.' },
      { key: 'long_output_to_page', hint: 'Material over about 15 lines that is kept, shared or exported (code, reports, drafts, lists) is saved as a document, knowledge for later as a wiki page, and linked; the chat gets a short summary.' },
      { key: 'chat_tool_grants', hint: 'On (default): a tool the agent requested stays offered for the rest of that chat (with its full description), so it asks only for more. Each call is still checked as usual. The granted tools show as chips above the message box; x removes one. Off: grants last one message.' },
    ],
    advanced: [
      { key: 'agent_max_rounds', describe: n => `${n} steps per message` },
      { key: 'agent_max_tool_calls', blank: 0, placeholder: 'No limit', describe: n => (n > 0 ? `Limit: ${n} tool calls` : 'Unlimited tool calls') },
      { key: 'agent_stream_timeout_seconds', hint: 'Silence limit: a model that sends nothing for this long is stopped. A whole round is capped at 4 times this (at least 20 minutes). Before it: a cache wait (Models window, Server tab) and the first-reply wait (Settings > Hosts > Requests).' },
      { key: 'agent_empty_final_retry', hint: 'When a step ends with reasoning only (no tool call, no answer), the run goes on (up to 3 in a row), and a chat whose reply after tools says only "Done" gets one report round. Off: such a run ends there.' },
      { key: 'agent_verifier_subagent', hint: 'A second model checks the claims of an answer that used tools before it is shown (slower).' },
      { key: 'full_tool_descriptions', hint: 'The agent starts with a tool catalog and requests the tools it needs (your wording never grants tools: reads run, writes and code go to Tool approvals). On (default): every tool\'s full description, every turn (larger prompt; the tool list stays the same within a chat, so the model server\'s prompt cache keeps later turns cheap). Off: a one-line description each, which can drop detail the model needs; the full one comes when the agent requests the tool or asks for details, and after a wrong call.' },
      { key: 'chat_grant_groups', hint: 'When the agent requests a whole category or MCP server. At once (default): all its tools stay for the chat. Once one of them is called: they stay only if the agent calls one of them in that message; otherwise they last that message.' },
      { key: 'tool_grants_as_messages', hint: 'On (default): the tool list sent to the model stays the same for the whole chat, so the model server can reuse its cache. A tool granted mid-chat is described once in a message instead ("You can now use ..."), and joins the tool list at the next compaction. Off: granted tools are added to the tool list straight away (the model re-reads the whole chat).' },
    ],
  },
  'agent.continuations': {
    title: 'Long runs', page: 'tools', icon: ICON.clock,
    intro: 'The agent keeps a chat going by itself when the work needs more than one turn, without asking: it arms a loop of N continuation turns (after its turn) and re-arms on the last, or waits for a helper, a job, a file change or a time. It also starts helpers (background sub-agents). Everything shows in the chat (helper cards, the "Continues · 3 of 5 left" chip, the Background tab) and stops with one click; writing in the chat cancels the rest of a loop. In a continued turn or a helper, auto-review decides: a call it holds is denied with its reason and the agent changes course; only cards that always ask (outside-sandbox runs in manual mode, Keys, package installs) wait for you.',
    rows: [
      { key: 'helper_max_parallel', hint: 'Helpers running or waiting at once in one chat; 0 turns background helpers off. They also wait for a free model slot (Settings > Roles > Advanced, Sharing a local host).' },
      { key: 'wakeup_max_per_day', hint: 'Continuations per chat per day, helper results and plan steps included. 0 turns wakeups off.' },
      { key: 'wakeup_lookout_watch', hint: 'Lookout looks at long-running helpers and continuation chains (and the "no progress" flags) and can steer or stop one it finds stuck, with a note in the chat; write to resume.' },
    ],
    advanced: [
      { key: 'wakeup_loop_max', hint: 'Most continuation turns one loop may pre-arm (schedule_wakeup repeat). The agent estimates the turns it needs and re-arms on the last one; each turn counts against the daily wakeups.' },
      { key: 'wakeup_max_pending', describe: n => `${n} wakeups may wait per chat` },
      { key: 'wakeup_max_idle', hint: 'After this many continued turns in a row that changed nothing the agent gets a strong note to change course, ask or stop, and Lookout looks (nothing is stopped by this guess).' },
      { key: 'wakeup_min_delay_minutes', hint: 'The shortest "in N minutes" a wakeup may use (after-this-turn wakeups are not affected).' },
      { key: 'goal_max_turns', hint: 'A goal (Plan control orange) ends after this many turns, with a chat line and a notification. Goal turns do not count against the daily wakeups.' },
      { key: 'goal_max_hours', hint: 'A goal ends this many hours after it started (a restart pause counts too).' },
      { key: 'video_render_max_minutes', hint: 'A video render (render_video, the timeline window) running in the sandbox is stopped after this long.' },
      { key: 'goal_max_idle', hint: 'After this many goal turns in a row whose progress (update_goal) did not change the agent gets a strong note to change course, and Lookout looks (nothing is stopped by this guess).' },
      { key: 'helper_max_per_day', hint: 'Helpers a chat may start per day.' },
      { key: 'helper_max_rounds', describe: n => `${n} steps per helper` },
      { key: 'helper_timeout_minutes', hint: 'Wall time per helper (waiting for your approval does not count).' },
    ],
  },
  'agent.context': {
    title: 'Context', page: 'tools', icon: ICON.page,
    intro: 'What the model sees each step, and what is cut, folded or summarised when a chat outgrows its context window. Defaults suit most models; each row says what you gain and what you lose.',
    rows: [
      { custom: _contextEffective },
      { custom: _modelSettingsLink },
      { key: 'context_auto_compact', hint: 'On: a chat near the threshold gets its older turns summarised by the model (kept in the archive). Gain: the gist of the whole chat stays. Lose: a summary call (time, tokens) and details only the summary keeps. Off: no summaries; trimming drops old turns whole.' },
      { key: 'auto_compact_threshold_percent', hint: 'When a chat reaches this share of the model\'s context, compaction starts (after an answer it may run ahead, up to 5 points sooner). A Fixed input budget or the small-window limit can make it start sooner; the line above shows where. Lower: gain: room to spare, fewer trims; lose: summaries sooner.' },
    ],
    advanced: [
      { heading: 'Budget' },
      { key: 'agent_input_token_budget_mode', hint: 'Auto (default): follows the model\'s window and Auto-compact at; a model whose window is unknown gets 16,000 tokens of chat history on top of its system prompt, tools and turn notes, which are never cut. Fixed: the number below: gain: steady cost and speed; lose: a big-window model sees less. Off: no trimming: gain: nothing is cut by the budget; lose: an over-full prompt fails at the host.' },
      { key: 'agent_input_token_budget', enabledWhen: v => v.agent_input_token_budget_mode === 'fixed', offTitle: 'Set Input token budget to Fixed first', hint: 'The fixed cap, clamped to the model\'s window.' },
      { key: 'context_small_window_tokens', enabledWhen: v => v.agent_input_token_budget_mode !== 'off', offTitle: 'Not used while Input token budget is Off', hint: 'Windows up to this size get a stricter budget (next row), since small local servers count tokens higher than the estimate. 0 = off: gain: more input on small models; lose: a tool round can overflow the server\'s window.' },
      { key: 'context_small_window_input_percent', enabledWhen: v => v.agent_input_token_budget_mode !== 'off' && Number(v.context_small_window_tokens) > 0, offTitle: 'Needs Input token budget on and Treat as a small model up to above 0', hint: 'On a small window, input may fill at most this share (never under 1200 tokens). Higher: gain: more input; lose: overflow risk on the host.' },
      { heading: 'Trimming' },
      { key: 'context_fold_old_results', hint: 'On: before anything is dropped, older tool results become one-line digests. Gain: whole turns survive long tasks. Lose: the model sees "result pruned" lines instead of older full outputs (read_chat still has them). Off: whole old turns are dropped sooner.' },
      { key: 'context_system_prompt_keep_chars', hint: 'When even that is not enough, the operating prompt is cut to this many characters (plan / guide directives at its end are kept). Higher: gain: the agent keeps more of its rules; lose: older turns drop sooner.' },
      { key: 'context_skills_pointer', hint: 'On: when the skills index does not fit, a names-only pointer replaces it. Gain: the agent still knows which skills exist. Off: the index is cut with everything else (fewer skills found).' },
      { heading: 'Compaction' },
      { key: 'context_compact_cheap_pass', hint: 'On: old tool results and call args are folded first, and no summary runs when that is enough. Gain: fewer summary calls. Lose: older results read as digests. Off (default): every compaction is a summary, which frees far more room, so compactions come less often.' },
      { key: 'context_compact_keep_recent_percent', enabledWhen: v => v.context_auto_compact !== false, hint: 'The recent part kept word for word (share of the window). Higher: gain: more exact recent history; lose: compaction frees less and runs more often.' },
      { key: 'compaction_summary_max_percent', hint: 'A compaction or recap summary may take at most this much of the model\'s context. Higher: gain: fuller summaries; lose: less room for new work.' },
      { key: 'auto_compact_summary_timeout', enabledWhen: v => v.context_auto_compact !== false, hint: 'How long the summary call may take. Too short on a slow local model: the summary is skipped and only trimming runs.' },
      { heading: 'Tool results' },
      { key: 'tool_output_spill', hint: 'Tool output too long for the chat is saved to a file the agent can read instead of being cut off.' },
      { key: 'context_tool_output_chars', hint: 'One tool result the agent sees (any tool; MCP gets half). Longer output is saved to a file and the agent gets its start and end plus the path, and reads the rest with sed / grep / read_file (row above). 0 = auto: 100,000 on big windows, less on small ones (15% of the window). Higher: gain: fewer extra reads; lose: one result can fill the window.' },
      { key: 'context_tool_step_chars', hint: 'All tool results of one step together; over it the largest are saved to files first. 0 = auto: 200,000 on big windows (30% of a small one). Higher: gain: many parallel reads stay whole; lose: a busy step fills the window.' },
      { key: 'context_read_chars', hint: 'One read_file or document read; longer files are read in pages (offset / limit), never saved to a file. 0 = auto: 100,000 on big windows. Higher: gain: fewer pages; lose: one read fills more of the window.' },
      { key: 'context_digest_chars', hint: 'Older tool results longer than this are folded into one-line digests (trimming and compaction). Higher: gain: more older results stay whole; lose: less room freed per fold.' },
      { key: 'context_repeat_refs', hint: 'On: a wiki read whose result is still in context word for word answers with a pointer to it. Gain: no duplicate text. Lose: nothing, unless the earlier copy is cut later (then the read is sent again).' },
      { key: 'context_repeat_ref_min_chars', enabledWhen: v => v.context_repeat_refs !== false, hint: 'Only results at least this long get a pointer (shorter ones are cheaper to send again).' },
      { key: 'context_earlier_work', hint: 'On: earlier turns come back exactly as they were sent (their context, tool calls, results, and thinking where the model keeps it: Models window, Keep earlier thinking), so the next turn reuses the cache and knows what was already done. Gain: no redone work, exact earlier facts, a fast start. Lose: tokens; compaction runs sooner. Off: earlier turns are their answers only, and each new turn reads the previous one again.' },
      { heading: 'Memory and knowledge' },
      { key: 'context_project_doc_chars', hint: 'A project chat gets this much of its project page\'s Goals / Progress and of PROJECT.md (workspace notes) each turn. Higher: gain: goals and progress always in view; lose: tokens each turn. 0 = auto: 6% of the model window (20k-500k characters); over it the agent reads the project page / PROJECT.md.' },
      { key: 'context_ref_max_chars', hint: 'Text kept per attached reference (/attach: notes, documents, chats, files). Higher: gain: whole documents; lose: tokens; the rest is cut. 0 = auto: no per-reference limit within the turn\'s share.' },
      { key: 'context_ref_total_chars', hint: 'All attached references of one turn together. 0 = auto: half the model window.' },
      { link: 'tool_vectors', page: 'memory', label: 'Tool suggestions', hint: 'Meaning search for tool suggestions sits with the other vector switches (Memory & Skills > Memories, Advanced).' },
      { custom: _contextElsewhere },
    ],
  },
  'agent.diagnostics': {
    title: 'Diagnostics', page: 'tools', icon: ICON.clock,
    intro: 'Where agent time goes, how well local hosts reuse their prompt cache, and what each answer\'s model saw.',
    rows: [
      { custom: _agentTime },
      { custom: _promptCache },
    ],
    advanced: [
      { key: 'agent_time_ledger', hint: 'On (default): every agent run, model call, tool call and wait is timed (no message text) so the report above can show where the time goes. Kept 30 days. Off: nothing is recorded.' },
      { key: 'prompt_manifest', hint: 'Each answer keeps the list of prompt parts the model got ("What the model saw"), and their text for a while.' },
    ],
  },
  // Security > Approve (tool approvals, agent changes, rules, plan and email exemptions).
  'approvals.review': {
    title: 'Approve', page: 'trust', icon: ICON.shield,
    keys: ['approval_script_review', 'approval_script_min_lines', 'approval_reviewer_notes', 'approval_reviewer_notes_off',
      'draft_cards_mode', 'approval_watch_patterns', 'approval_blocked_patterns'],
    rows: [
      { key: 'agent_approval_mode', hint: 'Auto-review asks you only about high-risk calls, and approves the agent\'s plans unless one has a destructive step you did not ask for or a risk that can\'t be undone; Manual only asks about every held call and every plan. Hard-blocked commands never run.' },
      { key: 'approval_card_timeout_minutes', describe: n => (n ? `Unanswered held-call cards are denied after ${_plural(n, 'minute')}.` : 'Held-call cards wait until you answer them.'),
        hint: 'A call auto-review holds for you gets an Allow / Deny card. Not answered in this time, it is denied; a goal, project lead, plan loop, queued or continued turn then carries on without it, a plain chat turn just stays ended. 0 = the card waits until you answer.' },
      { key: 'outside_sandbox_runs', hint: 'Lets the agent ask to run one bash or python call outside the sandbox: in the Outis container (sees uploads, app data and every workspace) or on the host over SSH (only when OUTIS_HOST_SHELL_SSH_TARGET is set). Every such call is refused or asked as Outside-sandbox approval says; "Allow for this chat" and rules never allow it. Off: such calls are refused.' },
      { key: 'outside_sandbox_approval', enabledWhen: v => v.outside_sandbox_runs !== 'off', offTitle: 'Turn on Outside-sandbox runs first', hint: 'Who answers a call outside the sandbox. Ask every call: a card each time. Auto-review: a read-only command (ls, cat, grep, ...) that names no config, key, SSH, auth or Keys file runs without a card; anything else goes to the reviewer, and when it is unsure you get the card. Ask once per chat: cards until you approve one call of that scope in the chat, then Auto-review there. Python, scripts and pipes into a shell always go to the reviewer. Auto-review and Ask once per chat work only while Tool approvals is Auto-review; with Manual only, every outside call gets a card. Automations, Lookout, API tokens, Keys secrets and #!bg stay refused.' },
      { custom: _scriptReview },
      { custom: _draftModes },
      { key: 'plan_edits_ask', hint: 'When the agent rewords, reorders or removes steps of a plan. Never (default): the change applies at once, the plan shows it as changed with Undo, and the plan note keeps its history; steps reworded after the turn read web pages, mail or files are marked "after outside content". Always: a plan change card to approve or reject every time. Only after outside content: the card only when the turn read web pages, mail or files. Ticks, added steps and its appended notes always apply directly (added steps after outside content: Advanced, Steps added after outside content).' },
      { key: 'agent_email_confirm', hint: 'Mail the agent writes to other people needs an OK: under Auto-review the reviewer clears it (or you, on a card when it is unsure) and it sends; otherwise it waits in Email > Scheduled for your Send. Mail to your own addresses always sends. Off: the agent sends everything directly.' },
      { key: 'rule_checks', hint: 'Rules on the Rules page and project pages that are about tool calls are turned into checks when you save them. A call that breaks a checked rule waits for your OK on a card naming the rule; rules that need judgement go to the reviewer. Off: rules are guidance only.' },
      { link: 'reviewer_model', page: 'roles', label: 'Reviewer', empty: 'Same as the chat', hint: 'The model that rates held tool calls in Auto-review is the Approval reviewer role (empty: the chat\'s own model).' },
      { custom: _health },
    ],
    advanced: [
      { key: 'plan_outside_adds', hint: 'New steps the agent adds after the turn read web pages, mail or files. Apply directly (default): the steps are added at once, marked "after outside content"; later turns keep the outside-content checks until you remove them. Ask: a plan change card to approve or reject.' },
      { key: 'approval_reviewer_timeout', hint: 'How long the reviewer model may take per held call. No answer in time: you get the card (a sandbox shell call is reviewed once more first).' },
      { key: 'pending_expiry_days', describe: n => (n ? `Pending approvals expire after ${_plural(n, 'day')}.` : 'Pending approvals wait until you answer them.'),
        hint: 'Approval and draft cards not answered by then expire; 0 = they wait until answered.' },
      { custom: _reviewerNotes },
      { custom: _draftSkips },
      { heading: 'Approval rules' },
      { custom: (ctx) => el('div', { class: 'settings-col' },
        _note('Shell commands (bash, python) matching a watch pattern go to the reviewer; a hard-block match never runs (host_shell too), in either mode. One regular expression per line, case-insensitive.'),
        _approvalRules(ctx)) },
      { heading: 'Automations' },
      { key: 'automation_unattended_tools', placeholder: 'One per line: a built-in tool (api_call) or server:tool (ticktick:update_task)',
        hint: 'Automations run these tools without an approval card (the reviewer still checks held calls).' },
      { custom: _unattendedEnv },
    ],
  },
  'files.access': {
    title: 'Files', page: 'tools', icon: ICON.folder,
    rows: [
      { key: 'file_write_guard', hint: 'write_file refuses to overwrite a file the agent has not read in this chat, or one that changed since it read it.' },
      { key: 'tool_path_extra_roots', placeholder: '/srv/shared', hint: 'Absolute folders read_file / write_file may use besides the app data and temp folders, one per line. Keys, shell profiles and .ssh / .gnupg stay blocked.' },
    ],
    advanced: [
      { key: 'workspace_upload_max_mb', hint: 'Largest upload (all files of one upload together, a .zip counted unpacked) to the Workspace window, project Files and the extract_archive tool. 4096 MB = 4 GB.' },
      { key: 'workspace_upload_max_files', hint: 'Most files one upload may add, every file in a .zip included. Big Obsidian vaults run to tens of thousands.' },
    ],
  },
  'python.packages': {
    title: 'Python packages', page: 'tools', icon: ICON.case,
    intro: 'Extra pip packages for the agent\'s python and bash in the sandbox, in a venv on top of the image\'s preinstalled set. Shared by default; a chat or project can have its own. Installs run in the sandbox (needs PyPI egress).',
    rows: [
      { custom: async (ctx) => (await import('./pythonPackages.js?v=20261027b9')).renderPythonPackages(ctx) },
    ],
    advanced: [
      { key: 'python_packages_allow_custom_index', hint: 'Off (default): pip installs from PyPI only. On: from the index below.' },
      { key: 'python_packages_index_url', placeholder: 'https://pypi.example.org/simple',
          hint: 'https only, no credentials. Used only with the switch above on.',
          enabledWhen: v => !!v.python_packages_allow_custom_index },
    ],
  },
  'integrations.offered': {
    title: 'MCP & integrations', page: 'integrations', icon: ICON.link,
    intro: 'Trust only an MCP server you run or fully control. A trusted server\'s tools are in every request, and each follows its own annotations in chats, automations and run requests: read-only and non-destructive tools run without a card or auto-review while what the agent read came from you; its results count as your own content; its instructions go into the agent\'s prompt; Agent run tokens may use it. Destructive or unannotated tools still wait for your Yes. Integrations ticked here are always offered to api_call; the approval gate still checks their held calls.',
    keys: ['trusted_mcp_servers', 'trusted_integrations'],
    rows: [{ custom: _trustLists }],
    advanced: [
      { key: 'mcp_call_timeout_seconds', hint: 'One MCP tool call is abandoned (mcp_timeout) after this long. Needs OUTIS_MCP_AUTO_RECONNECT on (the default); =0 turns call timeouts off.' },
      { key: 'mcp_connect_timeout_seconds', hint: 'At startup, an MCP server that has not connected after this long is marked timed out (Reconnect retries it).' },
    ],
  },
  'integrations.wiki_mcp': {
    title: 'Wiki MCP server', page: 'integrations', icon: ICON.link,
    intro: 'Lets an outside agent (Claude Code, Codex) search, read and list your wiki and create or append pages over MCP. It runs as a stdio command on the Outis host: python -m src.vault.mcp_server (in Docker: docker exec -i <outis container> python -m src.vault.mcp_server), with OUTIS_MCP_WIKI_OWNER set to your Outis user when there are several wikis. Anyone who can run that command can use it.',
    rows: [
      { key: 'wiki_mcp_enabled', hint: 'Off by default: every call is refused. Pages it writes are marked untrusted (outside content) with page history and Undo; app folders (Profile, Memory, Skills, ...) and the manual are refused.' },
    ],
  },
  'integrations.forge': {
    title: 'Git forge', page: 'integrations', icon: ICON.link,
    intro: 'Your Forgejo for the agent\'s git in the sandbox (clone, pull, push projects; Outis\' own source when investigating an issue). The agent gets these in its prompt. Reaching it from the sandbox needs the stack env FORGEJO_URL (egress proxy).',
    rows: [
      { key: 'forge_url', placeholder: 'https://<forgejo-host>:<port>',
        hint: 'https only, no password. Empty = the stack env FORGEJO_URL, else no forge.' },
      { key: 'forge_vault_entry', placeholder: 'forgejo_token',
        hint: 'Keys entry holding the forge token (scope shell, hosts = the forge host:port). Bound to one git call at a time as FORGEJO_TOKEN.' },
      { key: 'outis_source_repo', placeholder: 'owner/outis',
        hint: 'Outis\' own repository on the forge (owner/repo) or a full https address. The agent clones it at the running commit to look into Outis issues. Empty = none.' },
      { custom: _forgeStatus },
      { custom: forgeWatchCard },
    ],
    advanced: [
      { heading: 'Commit identity' },
        { key: 'forge_commit_name', placeholder: 'token account name',
          hint: 'Author and committer of the agent\'s commits in forge repos. Empty = the token account\'s full name (else login).' },
        { key: 'forge_commit_email', placeholder: 'token account email',
          hint: 'Empty = the token account\'s email. Applied by Outis on each git call with the token, fresh clones included.' },
        { key: 'forge_coauthor', hint: 'Off by default. On: a Co-authored-by trailer naming the Outis agent below on each commit.' },
        { key: 'forge_agent_name', placeholder: 'Outis agent',
          hint: 'Name in the trailer and the author in Outis\' own source. Empty = Outis agent.' },
        { key: 'forge_agent_email', placeholder: 'agent@noreply.<forge host>',
          hint: 'Email in the trailer and in Outis\' own source. Empty = agent@noreply.<forge host>.' },
    ],
  },
  'integrations.machines': {
    title: 'Machines', page: 'integrations', icon: ICON.case,
    intro: 'The PCs and servers your projects live on (project Code sections name them). A machine with an SSH target and a Keys entry (an SSH key) gets Start / Stop / Push buttons for Claude Code sessions; its SSH key may only run the Outis guard there (install: Manual > Machines). Only you start sessions; the agent cannot.',
    keys: ['machines'],
    rows: [{ custom: machinesCard }],
  },
  'automations.run': {
    title: 'Automations', page: 'automations', icon: ICON.clock, strip: ['Automations: '],
    intro: 'When and how automations run. Daily, weekly, monthly and cron times follow the zone of the device you last used (daylight saving handled), so 08:00 stays 08:00 when you travel. Set a fixed timezone to pin them; changing it keeps automations at the same moment.',
    keys: ['automation_timezone', 'automation_audit_time', 'overnight_window_from', 'overnight_window_to', 'overnight_morning_time'],
    rows: [
      { custom: _timezone },
      { key: 'automation_pause_all', hint: 'Due runs wait and start once when resumed; running ones finish; Run now still works.' },
      { key: 'automation_audit_enabled', hint: 'A report of failures, overdue, held and always-quiet automations, sent where failure alerts go (Settings > Notifications), else shown in Automations; no model.' },
      { key: 'overnight_queue_enabled', hint: 'Heavy jobs (nightly Organise passes, photo reading, reading-list podcast, transcripts, re-embedding, automations set to run in the overnight window) run one at a time while Outis is idle inside the window below, stop when you come back and go on later; a morning card says what got done. Automations > Queue shows tonight\'s plan.' },
      { key: 'automation_suggestions', hint: 'Once a week, requests you repeat in chats at a regular time or weekday may become one suggested automation in Needs you (local model only; nothing is saved until you save it in the editor).' },
      { custom: (ctx) => {
        const open = btn('Set in Roles', 'admin-btn-sm', null, { attrs: { id: ctx.isPage ? 'set-automation-sharing-link' : null } });
        open.addEventListener('click', () => _openSettingsPage('roles', ['model_share_automations']));
        return el('div', { class: 'settings-row' }, el('span', { class: 'admin-toggle-sub', style: 'flex:1' },
          'Whether a due automation waits while you chat, or uses a free model slot, is set under Roles > Advanced, Sharing a local host.'), open);
      } },
      { custom: (ctx) => _note('To get an automation\'s result on your phone, pick "Outis app" or "Notify me" as its delivery. Failure, approval and audit alerts go where Settings > Notifications says.', { id: ctx.isPage ? 'set-automation-delivery-hint' : null }) },
      { link: 'automation_unattended_tools', page: 'trust', label: 'Unattended tools', hint: 'Tools automations run without an approval card.' },
    ],
    advanced: [
      { heading: 'Waiting' },
      { key: 'automation_prewake_minutes', describe: n => (n ? `The model is woken ${n} min before LLM automations.` : 'Pre-wake off.') },
      { key: 'automation_max_wait_minutes', hint: 'Then run anyway; 0 = no limit.', describe: n => (n ? `A waiting automation runs anyway after ${n} min.` : 'Automations wait without a limit.') },
      { heading: 'Limits' },
      { key: 'automation_run_timeout_seconds', hint: 'Hard limit: a run that takes longer fails (and may retry). Tidy, Cards and Harvest have none: they stop on Library & Wiki > Tidy > Stop a Tidy run with no progress after.',
          describe: n => `A run is stopped after ${n / 60} min at the latest.` },
      { key: 'automation_idle_timeout_seconds', hint: 'Agent runs only: stop one that makes no progress this long; 0 = off. Research stops on its own no-progress limit (Research & Web > Research) plus the run timeout above.',
          describe: n => (n ? `A run with no progress for ${n / 60} min is stopped.` : 'No idle limit; only the run timeout applies.') },
      { key: 'automation_catchup_max_minutes', hint: 'After downtime; 0 = always catch up.', describe: n => (n ? `Runs missed by more than ${n} min are skipped.` : 'Missed runs always catch up.') },
      { key: 'automation_retries_enabled', hint: 'Uses each automation\'s retry setting; a run that already changed something is never repeated.' },
      { key: 'automation_plain_llm_fallback', hint: 'If the agent fails, answer without tools: can invent results it never fetched; off = fail and retry.' },
      { heading: 'History' },
      { key: 'automation_run_history_limit', describe: n => `The last ${n} runs of each automation are kept.` },
      { key: 'automation_run_keep_days', describe: n => (n ? `Activity runs older than ${_plural(n, 'day')} are deleted.` : 'Runs are kept by count only.') },
      { heading: 'Audit' },
      { key: 'automation_audit_day', enabledWhen: v => v.automation_audit_enabled !== false },
      { custom: _auditTime },
      { heading: 'Overnight queue' },
      { key: 'overnight_idle_minutes', enabledWhen: v => v.overnight_queue_enabled !== false,
        hint: 'No chat, agent run or other use of Outis for this long (an open tab alone does not count).',
        describe: n => (n ? `Jobs start after ${n} idle min.` : 'Jobs start as soon as Outis is idle.') },
      { custom: _clockRow('overnight_window_from', 'Window from', { allowEmpty: true }) },
      { custom: _clockRow('overnight_window_to', 'Window to', { allowEmpty: true }) },
      { custom: _clockRow('overnight_morning_time', 'Morning card at', { fallback: '07:30' }) },
      { key: 'overnight_allow_model_swap', enabledWhen: v => v.overnight_queue_enabled !== false,
        hint: 'A job may load the model it needs while you are away; off = it waits until that model is loaded anyway.' },
    ],
  },
  'web.search': {
    title: 'Web search', page: 'search', icon: ICON.search,
    intro: 'Search API used for web search and research.',
    keys: ['search_provider', 'search_url', 'google_pse_cx', 'brave_api_key', 'google_pse_key', 'tavily_api_key', 'serper_api_key', 'ydc_api_key', 'search_fallback_chain'],
    rows: [
      { custom: _webSearch },
      { key: 'search_safesearch', hint: 'Filtering level sent to SearXNG, Brave, DuckDuckGo, Google PSE, Serper and You.com. Tavily decides itself.' },
    ],
    advanced: [
      { key: 'search_result_count', hint: 'How many web search results to fetch per query.' },
    ],
  },
  'web.reader': {
    title: 'Reading pages', page: 'search', icon: ICON.page,
    rows: [
      { key: 'fetch_backend', hint: 'How web_fetch (pages, PDFs, digests) and Research read pages.' },
      { key: 'web_fetch_render', hint: 'WebExplorer renders JavaScript pages in a sandboxed browser when the static read is incomplete, or when web_fetch asks (render, steps). Off: static reads only.' },
      { custom: _readerStatus },
    ],
    advanced: [
      { heading: 'Web digest' },
      { custom: () => _note('The web_fetch agent tool in digest mode reads many pages through WebExplorer, has the Utility model pull key facts from each, and merges them into one overview with source links.') },
      { key: 'web_digest_max_urls', hint: 'Most pages one web_fetch digest reads.' },
      { key: 'web_digest_parallel_fetches', hint: 'Pages fetched at the same time (WebExplorer also caps its own concurrency).' },
      { key: 'web_digest_utility_concurrency', hint: 'Utility model calls at the same time; never more than the host\'s free slots.' },
      { key: 'web_digest_timeout_seconds', hint: 'Whole digest; pages not done by then are listed as skipped.' },
    ],
  },
  'research.defaults': {
    title: 'Research', page: 'search', icon: ICON.research,
    intro: 'Defaults for new research; each research can change them (the Research window shows them as its defaults). The model is the Research role.',
    keys: ['research_endpoint_id', 'research_model'],
    rows: [
      { custom: _roleLine('research') },
      { key: 'research_search_provider', hint: 'Replaces Web search for research; each research can pick its own.' },
      { key: 'research_default_format', hint: 'What the finished report looks like. Let the agent decide: picked from what the research found.' },
      { key: 'research_default_style', hint: 'How a full report or brief is written: analytical (summary, themes, what is uncertain), narrative, argument, comparative, technical or briefing. Let the agent decide: picked from the findings.' },
      { key: 'research_default_length', hint: 'For the format: each format\'s own length. Let the agent decide: from how much the research found.' },
      { key: 'research_default_depth', hint: 'Web rounds when a research sets none: quick 2, outline 4, full 6 (a long report more, up to Research rounds). The agent stops earlier when the research is complete.' },
      { key: 'research_citation_style', hint: 'How sources are cited in the report.' },
      { key: 'research_diagrams', hint: 'How diagrams in reports are drawn: the report\'s own layout, or the Visuals renderer.' },
      { key: 'research_questions', hint: 'Questions about the topic before research starts.' },
      { key: 'research_followup_questions', hint: 'A second round of questions after the first scan.' },
      { key: 'research_personal_context', hint: 'Memory, entities and preferences when the report is written.' },
      { key: 'research_reviewer', hint: 'The Tidy review jury checks each draft\'s claims against their sources: softens unsupported ones, adds missing citations, marks disagreements as disputed.' },
      { key: 'research_max_tokens', hint: 'Report length for research from chat and automations. Research started in the Research window sizes its report from its own length setting instead.' },
    ],
    advanced: [
      { heading: 'Runs' },
      { key: 'research_rounds_max', hint: 'Ceiling on search rounds of one run or revision. The agent stops earlier when the research is complete; a long report without a round count may use more rounds than the depth default.' },
      { key: 'research_extraction_timeout_seconds', hint: 'How long the researcher waits for one page to fetch and extract; slow sites are skipped.' },
      { key: 'research_extraction_concurrency', hint: 'Pages fetched and extracted in parallel. Higher is faster but uses more memory and CPU.' },
      { key: 'research_stall_timeout_seconds', hint: 'A research run (chat, Research window or automation) that makes no progress for this long is stopped and keeps what it found. There is no total time limit; automations are still capped by their run timeout.' },
      { key: 'research_source_chunks_max', hint: 'A long page, PDF or document is read in chunks of about 15,000 characters (one model call each), up to this many per source.' },
      { key: 'research_library_items_max', hint: 'Library documents and uploads one research reads (picked ones and folder contents together).' },
      { key: 'research_images_max', hint: 'Ceiling; the count scales with report length. Images are described by the Vision role when one is set.' },
      { heading: 'Planning calls' },
      { key: 'research_action_planning', hint: 'Plan each research step with a short model call (off: a fixed search, read, write order).' },
      { key: 'research_planning_timeout_seconds', hint: 'Longest wait for the model call that plans the next step.' },
      { key: 'research_query_timeout_seconds', hint: 'Longest wait for the model call that writes the search queries.' },
      { heading: 'Questions' },
      { key: 'research_questions_timeout_minutes', hint: 'Unanswered questions then run with the defaults.' },
      { heading: 'Visibility' },
      { key: 'research_in_search', hint: 'Research documents show in Documents and document search.' },
      { heading: 'Review and tidying' },
      { key: 'research_reviewer_tokens', hint: 'Estimated model tokens the claim reviewer may use on one draft.' },
      { key: 'research_tidy_after_days', hint: 'Old unpinned research is condensed (0 = never).' },
      { key: 'research_tidy_grace_days', hint: 'Days archived research can be restored before its documents move to the Trash.' },
    ],
  },
  'documents.writing': {
    title: 'Documents', page: 'library', icon: ICON.pen,
    keys: ['document_writing_style'],
    rows: [
      { custom: _documentStyle },
      { key: 'documents_ai_tidy', hint: 'The Tidy button in Library > Documents also asks a model for junk documents; nothing moves to the Trash until you confirm. Not the Tidy card below.' },
      { heading: 'LaTeX export' },
      { key: 'latex_document_theme', hint: 'Theme the LaTeX export starts with for documents; the export dialog shows a preview of each.' },
      { key: 'latex_document_variation', hint: 'Colours, fonts and density: Neutral (greys), Accent (theme colour), App theme (your app colours and fonts, compact) or Two-column print.' },
      { key: 'latex_report_theme', hint: 'Theme the LaTeX export starts with for research reports (title page, contents, sources, appendix).' },
      { key: 'latex_report_variation', hint: 'Colours, fonts and density for research reports.' },
    ],
  },
  'library.structure': {
    title: 'Wiki upkeep', page: 'library', icon: ICON.folder,
    intro: 'Each night new and changed wiki pages that are the record of a subject (where its facts belong, not guides or research about it) get "aliases": the words people use for it, so search finds the page and the agent adds to it instead of making a second one. Aliases are only added; yours are kept. Map of contents pages show each linked page\'s outline: what it holds, never its values. New pages with no area land in Inbox/; each night they are filed into an area folder. Library > Wiki > Restructure lets a project lead propose a new structure.',
    rows: [
      { key: 'organise_inbox_filing', hint: 'Each night trusted Inbox pages left alone for a while are moved into the area folder they belong in (links follow) and listed in its map of contents; each move is undoable in Activity. Untrusted pages wait in Inbox for Trust.' },
      { key: 'organise_consolidate', hint: 'Tidy and the nightly run write pages that cover the same subject as one page, organised by subject. Nothing is dropped: a rewrite that loses a fact, link, number or open task is not saved. The old pages go to Trash, their names stay as aliases; each one is undoable in Activity.' },
      { key: 'vault_enrich', hint: 'In the background, a few pages at a time: pages you wrote that have no tags get them in their properties (pages edited in the last 10 minutes wait). Run by the "Wiki: Enrich metadata" automation, which also embeds sections for search. Summaries come from the nightly "Organise: Cards" automation.' },
      { custom: _tagAllRow },
      { heading: 'Media folder' },
      { custom: () => _note('Every image and video (Gallery uploads, Create, generated and chat images) is a file in this wiki folder; the Gallery shows them and wiki pages embed them. Files a page uses (inserted, pasted, attached) get a copy beside it in <folder>/Attachments/<page>/. Changing the folder moves the saved files into the new one (a taken name keeps both) and updates the wiki links and chat images that show them.') },
      { key: 'vault_media_folder', hint: 'Blank = the default folder.' },
    ],
    render(ctx) {
      const input = ctx.body.querySelector('[data-setting-key="vault_media_folder"]');
      const spec = ctx.spec('vault_media_folder');
      if (input && spec && spec.default) { input.placeholder = String(spec.default); input.spellcheck = false; }
    },
    onSaved(keys, _values, _ctx, saved) {
      if (keys.includes('vault_media_folder') && saved && saved.media_move) _followMediaMove(saved.media_move);
    },
  },
  'library.trash': {
    title: 'Trash', page: 'library', icon: ICON.folder,
    rows: [
      { key: 'trash_keep_days', hint: 'Housekeeping (daily, its Trash purge option) deletes items older than this for good; 0 = until you empty the Trash.',
        describe: n => (n ? `Items in the Trash are deleted for good after ${_plural(n, 'day')}.` : 'The Trash keeps items until you empty it.') },
      { key: 'archive_trash_days', hint: 'Archived chats unchanged this long go to the Trash (never pinned or project chats; Housekeeping, daily); 0 = off.',
        describe: n => (n ? `Archived chats unchanged for ${_plural(n, 'day')} go to the Trash (never pinned or project chats).` : 'Archived chats stay archived.') },
      { key: 'workspace_cleanup_days', hint: 'Folders of archived or deleted chats (workspace Chats/Archived) unchanged this long go to the Trash (with Housekeeping, daily; Workspace > Clean up now shows the list first); 0 = off. A live chat\'s folder is never trashed by age.',
        describe: n => (n ? `Archived chat folders unchanged for ${_plural(n, 'day')} go to the Trash.` : 'Archived chat folders stay until you delete them.') },
    ],
  },
  'tidy.run': {
    title: 'Tidy', page: 'library', icon: ICON.tidy, strip: ['Tidy: '],
    intro: 'Tidy sorts, links and cleans chats, documents, notes and the wiki on its own; every change shows in Running > Activity with Undo. Each step is looked at by several personas (their Tidy lens), then merged into one plan.',
    rows: [
      { key: 'organise_chat_lens', hint: 'Its lens goes first in every step (when it has one); the step lists below follow.' },
      { key: 'organise_harvest_email', hint: 'The nightly Harvest reads mail you sent (read only) into memories, entities and the wiki. Only mail in your own accounts\' Sent folders; your mailbox is never changed and other mail is skipped.' },
      { link: 'knowledge_lifting', page: 'memory', hint: 'The weekly Tidy also learns rules, skills and pages from what repeats.' },
      { key: 'organise_run_limit_seconds', hint: 'Tidy, Harvest and Cards work through everything in small batches until all of it is done or this much time has passed; the rest waits for the next run. 0 = until all is done.' },
      { key: 'organise_review_days', hint: 'A page, memory or topic Tidy looked at rests this many days before the next look, unless it changes first. A page with its own review rhythm (week, month, year, never) keeps that. 0 = not looked at again until it changes.' },
    ],
    advanced: [
      { key: 'organise_batch_items', hint: 'How many due pages or memories one re-check call reads. Fewer = each gets more attention, more calls.' },
      { key: 'organise_run_tokens', hint: '0 = no limit (the time limit ends a run). Estimated model tokens one Tidy run may use, all its model calls together (nightly and weekly Tidy, Tidy now, Cards, timeline and fold steps); what it could not look at waits for the next run.' },
      { key: 'organise_call_tokens', hint: 'Largest single model call inside a Tidy run (its prompt plus reply). A batch bigger than this is split or skipped and noted in Activity; it still counts against the run budget above. Lower it for a model with a small context window; raising it past what the model reads well makes answers worse.' },
      { key: 'organise_thinking', hint: 'Whether the model thinks before answering in Tidy, Organise, Cards, filing, aliases and the change review (background cleanup calls only; anything you wait on never thinks). Off (default) is fastest. On uses the model\'s own default; Low / Medium / High pick a level, mapped to the nearest one the model has. Thinking is slower and adds reply budget to each call.' },
      { key: 'organise_stall_timeout_seconds', hint: 'A Tidy, Cards or Harvest run that makes no progress (no model call, card, cluster or batch finished) for this long is stopped. What it applied keeps its Undo, and running it again continues where it stopped.' },
      { key: 'organise_hunk_review', hint: 'Each text change (rewrite, link, merge, split, new page) also gets a short model look after the code checks: accept, reject or fix it, with a reason in Activity. Without a model it is skipped and the checks alone decide.' },
      { key: 'organise_hunk_review_tokens', hint: 'Estimated tokens the change review may use in one run (part of the run budget); changes past it are applied on the code checks alone.' },
      { heading: 'Perspectives per step' },
      { custom: _tidyLenses },
    ],
  },
  'projects.lifecycle': {
    title: 'Projects', page: 'library', icon: ICON.case,
    intro: 'Projects are never archived automatically: you archive one (its files are sorted and kept first). An archived project moves to the Trash after the period below (a project can keep its own: Keep how long… in its menu); Housekeeping (its Projects lifecycle option) applies it daily. Also how often a project\'s Log is updated and what its card shows.',
    rows: [
      { key: 'project_delete_days', hint: 'Days after you archive a project; it moves to the Trash with its chats and files. Its files were already kept when it was archived; 0 = never.',
        describe: n => _never(n, d => `Archived projects go to the Trash after ${_plural(d, 'day')}.`, 'Archived projects are kept.') },
      { key: 'project_warn_days', hint: 'A notification and a mark on the Archived list; 0 = no early warning.',
        describe: n => _never(n, d => `A warning shows ${_plural(d, 'day')} before a project moves to the Trash.`, 'No early warning.') },
      { key: 'project_purge_archive_folder', hint: 'In the workspace. Archiving a project (and deleting one for good) zips its other files here, with git bundles of repos that have nowhere to push. Blank = Shared/Archive.' },
      { key: 'project_recap_every', hint: 'New messages in a project chat before what it did, decided and tried goes into the project\'s Log (a line about real progress also marks the card); 0 = only Update now. Chats outside projects are read by the nightly Harvest.',
        describe: n => _never(n, d => `The Log is updated every ${_plural(d, 'message')}.`, 'The Log is updated only with Update now.') },
      { key: 'project_quiet_again_days', hint: 'Projects > Weekly review offers projects without progress for a while. One you keep is not offered again for this long.',
        describe: n => `A kept quiet project is offered again after ${_plural(n, 'day')}.` },
      { custom: _projectFacts },
      { link: 'workspace_upload_max_mb', page: 'tools', label: 'Largest upload', hint: 'Uploads to project Files and the Workspace window (Agent Tools > Files, Advanced, with the file count).' },
    ],
    advanced: [
      { heading: 'Project lead (Hand off defaults)' },
      { key: 'lead_max_hours', hint: 'Default for a project lead run (Hand off can lower or raise it): the run, its lead and every worker stop after this many hours.' },
      { key: 'lead_max_turns', hint: 'Default turns for a whole project lead run, the lead and all its workers together; the run stops when they are used.' },
      { key: 'lead_max_chats', hint: 'Total chats the lead may start over the run; how many run at once follows your model host\'s slots (one kept for Lookout and the lead).' },
    ],
  },
  // Email page links to Security (agent_email_confirm lives in Approvals).
  'email.agent': {
    title: 'Agent email', page: 'email', icon: ICON.mail,
    rows: [
      { link: 'agent_email_confirm', page: 'trust' },
      { key: 'urgent_email_prompt', label: 'Email triage rules', hint: 'What counts as urgent for the Inbox assistant\'s urgency reminders. Same text as the triage rules in the Automations form.' },
    ],
  },
  // Security > Trust (per-source trust, triage, new memories).
  'trust.sources': {
    title: 'Trust', page: 'trust', icon: ICON.shield,
    intro: 'What the agent reads from an untrusted source is outside content: its changes, sends and code after that ask first (review or a card). A trusted source never arms that check. New MCP servers and integrations appear here with their default.',
    keys: ['source_trust'],
    rows: [
      { custom: _trustSourceRows },
      { key: 'chat_uploads_trusted', hint: 'Files you attach in chat are your own data when the agent reads them. A file marked "from outside sources" when you attach it stays untrusted until you mark it in Trust. Off: every chat upload is outside content.' },
      { key: 'trust_triage', hint: 'Every 15 minutes, new untrusted items are scanned (hidden characters, role tokens, lines aimed at an AI, fill-in image links, a contradiction or a change to text you trusted) and then read by the reviewer model. Both clean: the item is trusted (Trust > Trusted automatically, with Undo). Otherwise it is flagged with a one-line reason and you get one notification. Scan only flags and never trusts. Chats are scanned only and keep their outside mark; outside skills are always yours to check.' },
      { key: 'memory_ask_check', hint: 'Which new memories wait for your check in Trust (listed, counted on the stripe, notified). All new memories: every memory the agent or extraction saves. Only from outside content: memories written after the agent read outside content (web, email, files). Off: no badge, no list, no notification. With Check outside content on, triage decides instead and only the memories it flags notify you.' },
      { custom: _trustLink },
    ],
    advanced: [
      { key: 'memory_digest_when', enabledWhen: v => v.trust_triage === 'off' && v.memory_ask_check !== 'off', offTitle: 'Only used while Check outside content is Off and new memories are checked',
        hint: 'When the new-memory notification goes out (only while Check outside content is Off). Once per run: one notification after the chat run that saved them ends. Memories saved outside a chat run (harvest, extraction) are sent when the writes stop.' },
      { key: 'trust_triage_strip', hint: 'Before checking, triage removes invisible, bidi and tag characters (not the joiners emoji and RTL text need), saving the cleaned text through the page, document or memory history, so Undo is there. Off: such characters flag the item.' },
      { custom: _trustWindowRows },
    ],
  },
  // Security > Keys.
  'trust.vault': {
    title: 'Keys', page: 'trust', icon: ICON.case,
    rows: [
      { key: 'vault_secret_guard', hint: 'Before a new memory, a wiki fold, a project recap or a harvest is saved, the Utility model checks it for passwords, keys and tokens. A credential it finds is left out and goes to Keys (stored at once with the switch below, else a proposal to approve). Model not reachable: the text is saved and checked by the next "Find passwords" pass in Keys.' },
      { key: 'vault_auto_store_proposals', hint: 'On: an entry the agent proposes, or a password the check keeps out of your notes, is stored at once as a new entry (never over an existing one; Use without asking and Agent may read off; hosts as proposed, none = every use asks). The chat shows "Stored in Keys" with Undo; one notification per burst. Off: each waits in Keys > Proposed for Approve. Finds in pages and memories always wait (their text changes on Move to Keys; Move all moves them in one go).' },
      { key: 'vault_after_outside', hint: 'With Tool approvals on Auto-review, a Keys secret used by a sandbox shell command for one of its listed hosts (or a forge git / curl) is decided by the reviewer. After outside content: Auto-review decides keeps that; Ask me each use shows you the per-use card, since content the agent read from the web, email or an untrusted source could try to misuse the secret.' },
      { custom: _vaultLink },
    ],
  },
  'entities.chat': {
    title: 'Entities', page: 'memory', icon: ICON.people,
    rows: [
      { key: 'entity_context', hint: 'An @Name in a message adds that entity\'s facts to the chat for that turn.' },
      { key: 'entity_recall', hint: 'Entities the search finds for your message (by name or meaning) go to the AI as one-line possible matches it checks before relying on.' },
      { key: 'entity_extraction', hint: 'People and organisations mentioned in chats, tasks and notes are added or updated; new ones wait in the New inbox.' },
    ],
  },
  'memory.retrieval': {
    title: 'Memories', page: 'memory', icon: ICON.spark, strip: ['Memory: '],
    rows: [
      { borrow: '#set-memories-auto' },
      { key: 'wiki_recall', hint: 'Wiki sections that match a message are offered to the AI with it, like memories.' },
    ],
    advanced: [
      { heading: 'Which memories reach the AI' },
      { custom: () => _note('Each message gets every memory (fact or target) that matches it (and the previous one or two messages) well enough: its meaning is close enough, or it shares a distinctive word. No count or size limit; an oversized recall is saved to a file the agent can read. Rules are never matched: they are always on from the Rules page. A memory tied to a project only comes in that project\'s chats. Applies to everyone.') },
      { key: 'memory_min_vector_score', hint: 'How closely a memory\'s meaning must match (same scale for every embedding model). Higher = fewer, more on-topic memories. A memory sharing a distinctive word with the message gets in either way.' },
      { key: 'memory_stale_days', hint: 'Old auto-saved memories that are not often sent score lower. 0 = never stale.' },
      { key: 'memory_chat_target_days', hint: 'A target that only matters in one chat is recalled only there and, after this many days (1 to 3), waits in the Memory window for you to keep it, make it lasting or move it to the Trash.' },
      { key: 'memory_dedupe_turns', hint: 'Counts your messages only. 0 = send a memory whenever it matches. Above 0: a memory sent within that many of your messages is not sent again (recall is per turn and never replayed, so 0 is usually right).' },
      { heading: 'Search by meaning' },
      { custom: () => _note('Search by meaning uses a vector index (an embedding model, and ChromaDB for memories). Off: that use falls back to keywords or full text. With all three off, ChromaDB and the embedding model are never loaded, which saves memory; switching off frees that memory after a restart.') },
      { key: 'memory_vectors', describe: on => (on ? 'Memories: the vector index loads on the next memory lookup.' : 'Memories are matched by keywords. Restart to free the memory it used.') },
      { key: 'wiki_vectors', describe: on => (on ? 'Wiki pages: sections are embedded in the background.' : 'Wiki search is full text only. Restart to free the memory it used.') },
      { key: 'tool_vectors', describe: on => (on ? 'Tool suggestions: the semantic tool index loads on its next use.' : 'Tool suggestions use keywords. Restart to free the memory it used.') },
      { borrow: '#memory-dryrun-card' },
    ],
  },
  'memory.library': {
    title: 'Knowledge library', page: 'memory', icon: ICON.sliders,
    intro: 'The wiki is the agent\'s library. Always on, with every chat: your user page summary (Profile/, the "About the user" prompt section) and the Rules page (Profile/Rules.md, one directive per line); in a project\'s chats also the "## Rules" section of its page (<Category>/<name>/<name>.md, made with the project: ## Goals, ## Rules, ## Notes; its Log.md sits beside it). New pages about a project\'s subject go in its folder; other new pages go in their area\'s folder next to the nearest subject page, else Inbox/ (filed nightly). These pages sit in the hidden Profile/ folder (show all files to see them). Only trusted text is sent: while a change waits in Trust, the last trusted version is used. Each chat turn records which memories, wiki sections, skills, entities and rules were sent and which the agent used (Memory window counts; incognito chats record nothing).',
    rows: [
      { key: 'knowledge_lifting', hint: 'In the weekly Tidy: a correction you repeat across chats (Deny, Stop, Regenerate, Edit and resend) becomes a one-line rule on the Rules page; a procedure the agent ran in two or more chats becomes a skill draft; memories that fit no page for a week, several on one subject, get their own page. Each change is in Running > Activity with Undo. Chats that read outside content never feed it.' },
    ],
    advanced: [
      { key: 'knowledge_word_only_floor', hint: 'A memory, wiki section, entity or how-to that shares only words with the message (no match by meaning or by name) is sent only when its meaning is at least this close too, so on-topic but useless hits stay out. Same scale for every embedding model; while no embedder runs, a distinctive shared word is enough. 0 = shared words alone pass.' },
    ],
  },
  'skills.injection': {
    title: 'Skills', page: 'memory', icon: ICON.spark,
    rows: [{ borrow: '#set-skills-auto' }],
    advanced: [
      { custom: () => _note('Which skills reach the agent: a skill whose When to Use matches a request is listed with it as one line (name + when); the agent opens the body before the work. How many per request, the confidence a skill needs, and matching by meaning. Applies to everyone.') },
      { key: 'skill_max_injected', hint: 'Published skills whose When to Use matches, listed with each agent request (best last); 0 lists none.' },
      { key: 'skill_autosave_min_confidence', hint: 'The audit publishes a drafted skill, and a published skill reaches requests, only at or above this confidence. Exempt: built-ins, your own skills and agent skills past their quick check. Drafts never reach requests. 0 = no floor. Ignored while Auto-approve skills is off (above): then every published skill reaches requests.' },
      { key: 'skill_semantic_retrieval', hint: 'Compare a skill\'s When to Use with a request by meaning (the embeddings model) as well as by shared words.' },
      { key: 'skill_semantic_threshold', hint: '0 to 1, higher is stricter.', enabledWhen: v => v.skill_semantic_retrieval !== false },
    ],
  },
  'voice.engines': {
    title: 'Where speech runs', page: 'voice', icon: ICON.sliders, adminOnly: false,
    intro: 'For you on this device: dictation and read aloud on the device, on the server, or Auto.',
    rows: [{ custom: _speechEngines }],
  },
  'voice.tts': {
    title: 'Text to speech', page: 'voice', icon: ICON.speaker,
    intro: 'Read assistant messages aloud: devices use their own offline voices, a server engine is optional.',
    keys: ['tts_provider', 'tts_model', 'tts_voice'],
    rows: [
      { key: 'tts_enabled', hint: 'Off = no read aloud on any device, offline device voices included; the Read aloud buttons are hidden.' },
      { custom: _tts },
      { key: 'tts_speed', enabledWhen: v => v.tts_enabled === true, hint: 'Applies to device and server voices.' },
    ],
    advanced: [
      { key: 'tts_cache_max_mb', hint: 'Spoken replies kept on the server; the oldest go first. 0 = no limit.' },
    ],
    onSaved(keys, values) {
      if (window.aiTTSManager) window.aiTTSManager.checkAvailability();
      if (keys.includes('tts_enabled')) _syncOverflowTts(values.tts_enabled === true);
    },
  },
  'voice.stt': {
    title: 'Speech to text', page: 'voice', icon: ICON.mic,
    intro: 'Dictation with the microphone button in the message box: devices can transcribe with an on-device model, a server engine is optional.',
    keys: ['stt_provider', 'stt_model', 'stt_language'],
    rows: [
      { key: 'stt_enabled', hint: 'Off = no dictation on any device; the send button never turns into a microphone.' },
      { custom: _stt },
      { key: 'stt_vad_filter', hint: 'Dictation on the server\'s faster-whisper leaves out stretches with no voice (hum, fan, room noise), so Whisper does not invent words for them. A host you added (OpenAI-compatible) cannot be told this: it does its own thing. On-device models ignore it.' },
    ],
    advanced: [
      { key: 'stt_media_model', hint: 'The Whisper model the agent\'s transcribe_media tool uses for audio and video files on the server (separate from dictation). Auto uses small for clips up to 5 minutes, else base.' },
    ],
  },
  'voice.packs': {
    title: 'On-device models', page: 'voice', icon: ICON.mic,
    intro: 'Speech models browsers run themselves (WebGPU or WebAssembly). The runtime is needed once for all of them.',
    rows: [{ custom: _speechPacks }],
  },

  ...Object.fromEntries(['teacher', 'image', 'vision', 'task'].map(role => [`role.${role}`, {
    title: `${_ROLE_LABELS[role]} role`, page: 'roles', icon: ICON.user,
    keys: [`${role}_endpoint_id`, `${role}_model`],
    rows: [{ custom: _roleLine(role) }, ...(_ROLE_OPTION_ROWS[role] || [])],
    onSaved(keys, values) {
      if (keys.includes('vision_max_image_side')) {
        window.dispatchEvent(new CustomEvent('vision-max-side-changed', { detail: values.vision_max_image_side }));
      }
    },
  }])),
  'roles.sharing': {
    title: 'Sharing a local host', page: 'roles', icon: ICON.sliders,
    advanced: [
      { custom: _shareTable },
      { custom: _slotsLink },
    ],
  },
  'hosts.requests': {
    title: 'Requests', page: 'hosts', icon: ICON.sliders,
    intro: 'How Outis waits on the hosts above.',
    rows: [
      { key: 'first_token_timeout_seconds', hint: 'A local or private host that accepts a request and then sends nothing is retried once after this wait (a host\'s Wake timeout raises it). Capped by the agent stream timeout. Public APIs are never cut off. 0 = off.' },
      { custom: _hostRequestsPointer },
    ],
  },
  'personas.switch': {
    title: 'Persona switching', page: 'personas', icon: ICON.user,
    rows: [
      { key: 'persona_auto_switch', hint: 'Whether the agent may propose a better-suited persona (Researcher, Sysadmin, ...). Suggest: it shows a "Switch to ..." chip. Automatically: it switches at once (the new persona carries on with the current request; a chat-only persona from the next message), with a handoff card you can undo. At most one switch per message, and never straight back and forth. A plan names the persona that carries it out (changeable on the card); approving the plan switches to it. Off: plans name none.' },
    ],
  },
  'chat.compact': {
    title: 'Auto compact', page: 'tools',
    rows: [{ key: 'auto_compact_threshold_percent', hint: 'All chats: the same setting as Settings > Agent Tools > Context.' }],
  },
  'account.about': {
    title: 'About', page: 'account', icon: ICON.page,
    rows: [{ custom: _aboutRows }],
  },

};

for (const def of Object.values(CARD_DEFS)) {
  def.rows = (def.rows || []).slice();
  if (Array.isArray(def.advanced)) def.rows.push(...def.advanced.map(r => ({ ...r, advanced: true })));
}

export default CARD_DEFS;
