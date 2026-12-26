import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { renderLineDiff } from '../ui/widgets/lineDiff.js';
import { loadSpecs, specOf } from '../settings/cards.js';
import { apiJson } from '../ui/boot/http.js';

// Profile box remembers last saved text; server changes don't wipe unsaved edits.
function setProfileBox(saved, { previous = null } = {}) {
  const ta = document.getElementById('memory-profile-text');
  if (!ta) return false;
  const before = ta.dataset.saved != null ? ta.dataset.saved : (previous != null ? previous : ta.value);
  const dirty = ta.value !== before;
  if (dirty) {
    if (saved.startsWith(before)) ta.value += saved.slice(before.length);
  } else {
    ta.value = saved;
  }
  ta.dataset.saved = saved;
  return dirty;
}

const SKIP_REASONS = {
  approval_continuation: 'Continuing after an approval, so no new memories are looked up.',
  no_content: 'The message has no words worth matching.',
  slash_command: 'Slash commands do not get memories.',
  tool_only_turn: 'Only tool calls are involved this turn.',
};
const ITEM_REASONS = {
  below_threshold: 'not relevant enough (below the minimum relevance)',
  word_only: 'shares only words, its meaning is too far (word-only matches: minimum meaning)',
  stale: 'old auto-saved memory; scored lower and fell below the minimum',
  recently_injected: 'already sent in the last few messages',
  in_context: 'already in this chat\'s context (replayed earlier turn or compaction summary)',
  research_context: 'saved during research; kept out of normal chats',
  persona_context: 'saved under a persona; kept out of normal chats',
};

function make(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

const api = (path) => apiJson(path);

function sendJson(path, method, body) {
  return apiJson(path, { method, body: body || {} });
}

function sourceText(source) {
  if (source === 'auto') return 'auto-saved';
  if (source === 'manual' || source === 'user') return 'added by you';
  return source || 'unknown';
}

function num(v, digits) {
  return typeof v === 'number' && isFinite(v) ? v.toFixed(digits) : null;
}



function listRanks(ranks) {
  if (!ranks || typeof ranks !== 'object') return '';
  return ['meaning', 'words'].filter(k => typeof ranks[k] === 'number').map(k => k + ' #' + ranks[k]).join(', ');
}

function rankText(m) {
  const now = listRanks(m.ranks), earlier = listRanks(m.earlier);
  const lists = [now, earlier ? 'earlier messages: ' + earlier : ''].filter(Boolean).join('; ');
  if (typeof m.rank === 'number') return 'rank ' + m.rank + (lists ? ' (' + lists + ')' : '');
  return lists ? 'found by ' + lists : '';
}

function memoryLine(m, extra) {
  const li = make('li', 'mi-item');
  li.appendChild(make('div', '', m.text || ''));
  const meta = [];
  if (extra) meta.push(extra);
  const rank = rankText(m);
  if (rank) meta.push(rank);
  if (typeof m.age_days === 'number') meta.push(Math.round(m.age_days) + ' days old');
  else if (m.saved) meta.push('saved ' + m.saved);
  meta.push(sourceText(m.source));
  if (m.kind) meta.push(m.kind);
  if (m.stale) meta.push('stale');
  if (m.uses) meta.push('shown ' + m.uses + 'x');
  if (m.used) meta.push('used ' + m.used + 'x');
  li.appendChild(make('div', 'mi-item-meta', meta.join(' · ')));
  const hint = nearMissText(m.near_miss);
  if (hint) li.appendChild(make('div', 'mi-item-meta mi-near-miss', hint));
  return li;
}

// "would be included at Minimum relevance (meaning) = 0.42".
function nearMissText(nm) {
  if (!nm || typeof nm !== 'object') return '';
  const at = num(nm.would_pass_at, 2);
  const spec = specOf(nm.setting);
  const label = spec ? spec.label.replace(/^Memory: /, '') : (nm.setting || 'the setting');
  if (at == null) return nm.hint || '';
  const floor = num(nm.floor, 2);
  return 'Would be included at ' + label + ' = ' + at + (floor != null ? ' (now ' + floor + ')' : '') + '.';
}

function section(parent, title, items, emptyText, extraFn) {
  parent.appendChild(make('h3', '', title));
  if (!items || !items.length) {
    parent.appendChild(make('div', 'admin-toggle-sub', emptyText));
    return;
  }
  const ul = make('ul', 'mi-list');
  items.forEach(m => ul.appendChild(memoryLine(m, extraFn ? extraFn(m) : '')));
  parent.appendChild(ul);
}

function entitySection(parent, items) {
  parent.appendChild(make('h3', '', 'Possible entity matches sent with this message'));
  if (!items.length) {
    parent.appendChild(make('div', 'admin-toggle-sub', 'No entity matches this message by name or meaning.'));
    return;
  }
  const ul = make('ul', 'mi-list');
  items.forEach(e => {
    const li = make('li', 'mi-item');
    li.appendChild(make('div', '', (e.name || e.id) + (e.kind ? ' (' + e.kind + ')' : '') + (e.summary ? ': ' + e.summary : '')));
    const meta = [];
    if (typeof e.rank === 'number') meta.push('rank ' + e.rank);
    if (e.matched) meta.push('matched by ' + e.matched);
    li.appendChild(make('div', 'mi-item-meta', meta.join(' · ')));
    ul.appendChild(li);
  });
  parent.appendChild(ul);
}

// Wiki sections the turn would get (best section of each strong trusted page)
function wikiSection(parent, items) {
  parent.appendChild(make('h3', '', 'Wiki sections sent with this message'));
  if (!items.length) {
    parent.appendChild(make('div', 'admin-toggle-sub', 'No trusted wiki page matches this message strongly.'));
    return;
  }
  const ul = make('ul', 'mi-list');
  items.forEach(w => {
    const li = make('li', 'mi-item');
    li.appendChild(make('div', '', w.citation || w.title || w.id));
    const meta = [];
    if (typeof w.rank === 'number') meta.push('rank ' + w.rank);
    if (w.via && w.via.length) meta.push('found by ' + w.via.join(', '));
    li.appendChild(make('div', 'mi-item-meta', meta.join(' · ')));
    ul.appendChild(li);
  });
  parent.appendChild(ul);
}

const COST_KINDS = [['always', 'Always on (rules)'], ['atoms', 'Memories'], ['sections', 'Wiki sections'],
  ['howto', 'Skills'], ['entities', 'Entities'], ['related', 'Related']];

function costSection(parent, cost) {
  if (!cost) return;
  parent.appendChild(make('h3', '', 'Cost per kind'));
  const ul = make('ul', 'mi-list');
  let total = 0;
  COST_KINDS.forEach(([k, label]) => {
    const v = Number(cost[k] || 0);
    total += v;
    const li = make('li', 'mi-item');
    li.appendChild(make('div', '', label + ': ' + v.toLocaleString() + '~ tokens'));
    ul.appendChild(li);
  });
  parent.appendChild(ul);
  parent.appendChild(make('div', 'admin-toggle-sub', 'Total ' + total.toLocaleString() + '~ tokens (estimate).'));
}

let dryRunSeq = 0;

async function runDryRun() {
  try { await loadSpecs(); } catch (_) { /* key as label */ }
  const input = document.getElementById('memory-dryrun-input');
  const out = document.getElementById('memory-dryrun-result');
  if (!input || !out) return;
  const message = input.value.trim();
  if (!message) { input.focus(); return; }
  const seq = ++dryRunSeq;
  out.textContent = 'Checking…';
  let data;
  try {
    data = await api('/api/memory/dry-run?message=' + encodeURIComponent(message));
  } catch (e) {
    if (seq !== dryRunSeq) return;
    out.textContent = e.status === 403 ? 'Admin access is required for the test.' : ('Test failed: ' + e.message);
    return;
  }
  if (seq !== dryRunSeq) return;
  out.textContent = '';
  if (data.index_note || data.vector_index === false) {
    out.appendChild(make('div', 'sp-banner', 'Search index offline: keyword matching only, so memories that say the same ' +
      'thing in other words are missed. ' + (data.index_note && data.index_note !== 'index offline: keyword matching only' ? data.index_note : '')));
  }
  if (data.skip_reason) {
    const why = SKIP_REASONS[data.skip_reason] || data.skip_reason;
    out.appendChild(make('div', 'sp-banner', 'No memories are looked up for this message. ' + why +
      ' Always-on rules are still sent.'));
  }
  const always = data.always || {};
  out.appendChild(make('h3', '', 'Always on (Rules page' + (always.project ? ', project ' + always.project : '') + ')'));
  const lines = (always.rules || []).concat(always.project_rules || []);
  if (!lines.length) out.appendChild(make('div', 'admin-toggle-sub', 'None. Rules go on Profile/Rules.md (a rule memory you save lands there).'));
  else {
    const ul = make('ul', 'mi-list');
    lines.forEach(t => { const li = make('li', 'mi-item'); li.appendChild(make('div', '', t)); ul.appendChild(li); });
    out.appendChild(ul);
  }
  if ((always.pending || []).length) {
    out.appendChild(make('div', 'admin-toggle-sub', 'Changed, waiting in Trust (last trusted version sent): ' + always.pending.join(', ') + '.'));
  }
  out.appendChild(make('div', 'admin-toggle-sub', always.user_summary
    ? 'About the user (user page summary): ' + always.user_summary
    : 'About the user: nothing yet (your user page has no trusted summary).'));
  if (!data.skip_reason) {
    section(out, 'Memories sent with this message', data.memories,
      'None cleared the minimum relevance.');
    const near = data.near_misses || [];
    if (near.length) {
      section(out, 'Almost included', near, '', m => (ITEM_REASONS[m.reason] || m.reason || 'skipped'));
    }
    const nearIds = new Set(near.map(m => m.id));
    section(out, 'Considered but left out', (data.skipped || []).filter(m => !nearIds.has(m.id)), 'Nothing else came close.',
      m => (ITEM_REASONS[m.reason] || m.reason || 'skipped'));
  }
  if (!data.skip_reason) wikiSection(out, data.wiki || []);
  if (!data.skip_reason) entitySection(out, data.entities || []);
  const skills = data.skills || {};
  out.appendChild(make('h3', '', 'Skills'));
  const rel = skills.relevant || [];
  const skillText = (skills.index_count || 0) + ' skill' + (skills.index_count === 1 ? '' : 's') +
    ' listed in the prompt index' + (rel.length ? '; how-tos whose When to use matches this message (best first):' : '; no When to use matches this message closely.');
  out.appendChild(make('div', 'admin-toggle-sub', skillText));
  if (rel.length) {
    const ul = make('ul', 'mi-list');
    rel.forEach(s => {
      const li = make('li', 'mi-item');
      li.appendChild(make('div', '', s.name || ''));
      if (s.when || s.description) li.appendChild(make('div', 'mi-item-meta', s.when || s.description));
      ul.appendChild(li);
    });
    out.appendChild(ul);
  }
  costSection(out, data.cost);
  const rendered = data.rendered || {};
  const parts = [rendered.always, rendered.howto, rendered.related, rendered.retrieved, rendered.entities,
    rendered.wiki].filter(Boolean);
  if (parts.length) {
    const d = make('details', 'sp-rendered');
    d.appendChild(make('summary', 'admin-toggle-sub', 'Exact text the AI gets'));
    const text = parts.join('\n\n');
    d.appendChild(make('pre', 'settings-select sp-pre', text));
    out.appendChild(d);
  }
}


async function loadProfile() {
  const card = document.getElementById('memory-profile-card');
  const ta = document.getElementById('memory-profile-text');
  if (!card || !ta) return;
  try {
    const data = await api('/api/agent/profile');
    ta.value = data.profile || '';
    ta.dataset.saved = ta.value;
    if (data.max_chars) ta.maxLength = data.max_chars;
    card.hidden = false;
  } catch (e) {
    card.hidden = true;
  }
}

function profileMsg(text, isError) {
  const msg = document.getElementById('memory-profile-msg');
  if (!msg) return;
  msg.textContent = text || '';
  msg.style.color = isError ? 'var(--red)' : '';
}

async function saveProfile(text) {
  const data = await sendJson('/api/agent/profile', 'PUT', { profile: text });
  const box = document.getElementById('memory-profile-text');
  if (box) { box.value = data.profile || ''; box.dataset.saved = box.value; }
  return data;
}

async function suggestProfile() {
  const out = document.getElementById('memory-profile-suggestion');
  const btn = document.getElementById('memory-profile-suggest');
  if (!out) return;
  out.hidden = false;
  out.textContent = 'Drafting from your user page summary and often used fact memories…';
  if (btn) btn.disabled = true;
  let data;
  try {
    data = await sendJson('/api/memory/suggest-profile', 'POST', {});
  } catch (e) {
    out.textContent = 'Could not draft a profile: ' + e.message;
    return;
  } finally {
    if (btn) btn.disabled = false;
  }
  out.textContent = '';
  if (!data.memory_ids || !data.memory_ids.length) {
    out.appendChild(make('div', 'admin-toggle-sub', 'Nothing to draft from yet: save fact memories about yourself, or use memories in chats, first.'));
    return;
  }
  if ((data.suggested || '').trim() === (data.current || '').trim()) {
    out.appendChild(make('div', 'admin-toggle-sub', 'Your profile already covers these memories.'));
    return;
  }
  out.appendChild(make('div', 'admin-toggle-sub', 'Draft from ' + data.memory_ids.length + ' memories' +
    (data.model ? ' (' + data.model + ')' : '') + '. Changes from your current profile:'));
  const diff = renderLineDiff(data.current || '', data.suggested || '', { label: 'Current profile to draft' });
  out.appendChild(diff);
  const truncated = diff.dataset.truncated === '1';
  out.appendChild(make('div', 'admin-toggle-sub', truncated
    ? 'The draft is too long to compare in full here, so it cannot be applied from this view. Copy the parts you want into the profile.'
    : 'Applying replaces your whole profile with the draft (- lines are removed, + lines added).'));
  const btns = make('div', 'sp-btns');
  const discard = make('button', 'admin-btn-sm', 'Discard');
  discard.type = 'button';
  discard.addEventListener('click', () => { out.hidden = true; out.textContent = ''; profileMsg('Draft discarded'); });
  const apply = make('button', 'admin-btn-add', 'Apply draft');
  apply.type = 'button';
  apply.disabled = truncated;
  apply.addEventListener('click', async () => {
    if (truncated) return;
    let now = data.current || '';
    try { now = (await api('/api/agent/profile')).profile || ''; } catch (e) {}
    const ta = document.getElementById('memory-profile-text');
    const unsaved = ta && ta.dataset.saved != null && ta.value !== ta.dataset.saved;
    if (now.trim() !== (data.current || '').trim() || unsaved) {
      const ok = await uiModule.styledConfirm(
        (unsaved ? 'You have unsaved edits in the profile box. ' : 'Your profile changed after this draft was made. ') +
        'Applying the draft replaces the whole profile and drops those changes. Apply anyway?',
        { title: 'Replace your profile', confirmText: 'Replace', danger: true });
      if (!ok) return;
    }
    apply.disabled = true;
    try {
      await saveProfile(data.suggested || '');
      out.hidden = true;
      out.textContent = '';
      profileMsg('Profile updated from the draft');
    } catch (e) { apply.disabled = false; profileMsg('Could not save: ' + e.message, true); }
  });
  btns.appendChild(discard);
  btns.appendChild(apply);
  out.appendChild(btns);
  apply.focus();
}


export function showPromotePanel(itemEl, memory, onDone) {
  if (!itemEl || !memory) return;
  const existing = itemEl.parentNode && itemEl.parentNode.querySelector('.mi-promote[data-memory-id="' + CSS.escape(String(memory.id)) + '"]');
  if (existing) { existing.querySelector('input').focus(); return; }
  const panel = make('div', 'mi-promote');
  panel.dataset.memoryId = memory.id;
  panel.setAttribute('role', 'group');
  panel.setAttribute('aria-label', 'Add to your user page');
  panel.appendChild(make('div', '', 'Add this line to your user page summary (Profile/, sent with every chat as "About the user"). Then:'));
  const fs = make('fieldset');
  const legend = make('legend', 'admin-toggle-sub', 'What happens to the memory');
  fs.appendChild(legend);
  const name = 'mi-promote-' + String(memory.id).replace(/[^A-Za-z0-9_-]/g, '_');
  [
    ['archive', 'Archive it (recommended): kept, but no longer sent twice'],
    ['keep', 'Leave it as it is'],
  ].forEach(([value, label], i) => {
    const lab = make('label');
    const r = make('input');
    r.type = 'radio';
    r.name = name;
    r.value = value;
    if (i === 0) r.checked = true;
    lab.appendChild(r);
    lab.appendChild(make('span', '', label));
    fs.appendChild(lab);
  });
  panel.appendChild(fs);
  const err = make('div', 'sp-error');
  err.setAttribute('role', 'alert');
  panel.appendChild(err);
  const btns = make('div', 'sp-btns');
  const cancel = make('button', 'admin-btn-sm', 'Cancel');
  cancel.type = 'button';
  const ok = make('button', 'admin-btn-add', 'Add');
  ok.type = 'button';
  function close() { panel.remove(); try { itemEl.querySelector('.memory-menu-btn').focus(); } catch (e) {} }
  cancel.addEventListener('click', close);
  panel.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); } });
  ok.addEventListener('click', async () => {
    const choice = (panel.querySelector('input[name="' + name + '"]:checked') || {}).value || 'archive';
    ok.disabled = true;
    try {
      const data = await sendJson('/api/memory/' + encodeURIComponent(memory.id) + '/promote-to-profile', 'POST', { then: choice });
      const kept = typeof data.profile === 'string' ? setProfileBox(data.profile) : false;
      panel.remove();
      uiModule.showToast((choice === 'archive' ? 'Added to your user page; memory archived'
        : 'Added to your user page')
        + (kept ? '. Your unsaved profile edits were kept: save them to keep both.' : ''));
      if (onDone) onDone(choice);
    } catch (e) {
      ok.disabled = false;
      err.textContent = e.message;
    }
  });
  btns.appendChild(cancel);
  btns.appendChild(ok);
  panel.appendChild(btns);
  itemEl.after(panel);
  const first = panel.querySelector('input:checked');
  if (first) first.focus();
}


export function initMemoryInjectionTools() {
  loadProfile();
  const dryCard = document.getElementById('memory-dryrun-card');
  if (dryCard) dryCard.hidden = !window._isAdmin;
  const root = document.getElementById('memory-dryrun-card');
  if (root && !root.dataset.miBound) {
    root.dataset.miBound = '1';
    const btn = document.getElementById('memory-dryrun-btn');
    const input = document.getElementById('memory-dryrun-input');
    if (btn) btn.addEventListener('click', runDryRun);
    if (input) input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); runDryRun(); } });
  }
  const pcard = document.getElementById('memory-profile-card');
  if (pcard && !pcard.dataset.miBound) {
    pcard.dataset.miBound = '1';
    const save = document.getElementById('memory-profile-save');
    const ta = document.getElementById('memory-profile-text');
    if (save && ta) save.addEventListener('click', async () => {
      try { await saveProfile(ta.value); profileMsg('Profile saved'); }
      catch (e) { profileMsg('Could not save: ' + e.message, true); }
    });
    const sug = document.getElementById('memory-profile-suggest');
    if (sug) sug.addEventListener('click', suggestProfile);
  }
}
