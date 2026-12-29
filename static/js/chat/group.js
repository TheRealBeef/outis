import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import markdownModule from '../ui/widgets/markdown.js';
import chatRenderer from './renderer.js?v=20261027b9';
import spinnerModule from '../ui/widgets/spinner.js';
import { sortModelObjects } from '../models/sort.js';
import Storage from '../ui/boot/storage.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import { CLOSE_ICON } from '../ui/widgets/closeIcon.js';
import { fmtTime } from '../ui/widgets/fmtTime.js';
import { icon } from '../ui/widgets/icons.js';
import { apiJson } from '../ui/boot/http.js';

registerContextMenu('#group-presets-list .preset-save-btn', el => (el._presetMenuItems ? el._presetMenuItems() : []));

let API_BASE = '';
let _active = false;
let _models = [];
let _participantSessions = [];
const _groupParticipants = [];
let _abortControllers = [];
let _mode = 'round-robin';
let _roundRobinIdx = 0;
let _parentSessionId = null;
const GROUP_STATE_KEY = 'outis-group-state';

export function init(apiBase) {
  API_BASE = apiBase;
  setTimeout(_initGroupTab, 500);
}

function _initGroupTab() {
  const participantsEl = document.getElementById('group-participants');
  const addBtn = document.getElementById('group-add-btn');
  const startBtn = document.getElementById('save-custom-preset');
  const modeBtn = document.getElementById('group-mode-btn');
  if (!participantsEl || !addBtn) return;

  let _modelsCache = null;

  async function _getModels() {
    if (_modelsCache) return _modelsCache;
    let items = (window.modelsModule && window.modelsModule.getCachedItems) ? window.modelsModule.getCachedItems() : [];
    if (!items || items.length === 0) {
      try {
        const res = await fetch(API_BASE + '/api/models', { credentials: 'same-origin' });
        items = (await res.json()).items || [];
      } catch (e) {}
    }
    const result = [];
    const seen = new Set();
    items.forEach(item => {
      if (item.offline) return;
      (item.models || []).concat(item.models_extra || []).forEach((mid, i) => {
        if (seen.has(mid)) return;
        seen.add(mid);
        const display = ((item.models_display || []).concat(item.models_extra_display || []))[i] || mid;
        result.push({ mid, display: display.split('/').pop(), url: item.url, endpointId: item.endpoint_id });
      });
    });
    _modelsCache = sortModelObjects(result);
    return _modelsCache;
  }

  function _render() {
    participantsEl.innerHTML = '';
    _groupParticipants.forEach((p, idx) => {
      const row = document.createElement('div');
      row.style.cssText = 'display:flex;align-items:center;gap:6px;padding:4px 6px;background:color-mix(in srgb, var(--fg) 3%, transparent);border-radius:6px;';
      const label = p.character ? p.character.name : (p.model ? p.model.display : '?');
      const sublabel = p.model ? p.model.display : '';
      row.innerHTML = `
        <span style="flex:1;min-width:0;">
          <span style="font-size:var(--text-sm);font-weight:500;">${uiModule.esc(label)}</span>
          ${sublabel && sublabel !== label ? '<span style="font-size:calc(10px * var(--font-scale));color:var(--color-muted);margin-left:4px;">' + uiModule.esc(sublabel) + '</span>' : ''}
        </span>
        <button style="background:none;border:none;color:var(--fg);opacity:max(0.5, var(--dim-min));cursor:pointer;font-size:var(--text-lg);padding:0 4px;line-height:1;position:relative;top:-4px;" data-idx="${idx}" title="Remove">${CLOSE_ICON}</button>
      `;
      row.querySelector('button').addEventListener('click', () => { _groupParticipants.splice(idx, 1); _render(); });
      participantsEl.appendChild(row);
    });
    // shared; never disable
  }

  addBtn.addEventListener('click', async () => {
    const [models, characters] = await Promise.all([_getModels(), _getCharacterList()]);

    const picker = document.createElement('div');
    picker.style.cssText = 'display:flex;gap:4px;align-items:center;';

    const charSel = document.createElement('select');
    charSel.className = 'preset-input';
    charSel.dataset.selectionType = "character"
    charSel.style.cssText = 'font-size:var(--text-xs);flex:1;height:26px;';
    charSel.innerHTML = '<option value="">Empty...</option>' +
      characters.map(c => '<option value="' + c.id + '">' + uiModule.esc(c.name) + '</option>').join('');

    const modelSel = document.createElement('select');
    modelSel.className = 'preset-input';
    modelSel.dataset.selectionType = "model"
    modelSel.style.cssText = 'font-size:var(--text-xs);flex:1;height:26px;';
    modelSel.innerHTML = '<option value="">Model…</option>' +
      models.map(m => '<option value="' + m.mid + '">' + uiModule.esc(m.display) + '</option>').join('');

    modelSel.addEventListener('change', () => {
      if (!modelSel.value) return;
      if (_groupParticipants.length >= 8) { uiModule.showToast('Max 8'); return; }
      const entry = { character: null, model: null };
      entry.model = models.find(m => m.mid === modelSel.value) || null;
      if (charSel.value) entry.character = characters.find(c => c.id === charSel.value) || null;
      _groupParticipants.push(entry);
      picker.remove();
      _render();
    });

    picker.appendChild(charSel);
    picker.appendChild(modelSel);
    participantsEl.appendChild(picker);
  });

  if (modeBtn) {
    const ICON_PAR = icon('menu', { size: 18 });
    const ICON_SEQ = icon('list', { size: 18 });
    modeBtn.addEventListener('click', () => {
      _mode = _mode === 'parallel' ? 'round-robin' : 'parallel';
      modeBtn.classList.toggle('active', _mode === 'parallel');
      modeBtn.innerHTML = (_mode === 'parallel' ? ICON_PAR : ICON_SEQ) + '<span class="group-mode-label">' + (_mode === 'parallel' ? 'Parallel' : 'Sequential') + '</span>';
    });
  }

  if (startBtn) startBtn.addEventListener('click', async () => {
    const activeTab = document.querySelector('.preset-tab.active');
    if (!activeTab || activeTab.dataset.chartab !== 'group') return;
    const _defaultModel = (window.sessionModule && window.sessionModule.getSessions) ?
      (() => {
        const s = window.sessionModule.getSessions().find(x => x.id === window.sessionModule.getCurrentSessionId());
        if (s) return { mid: s.model, display: s.model.split('/').pop(), url: s.endpoint_url, endpointId: '' };
        return null;
      })() : null;

    const picked = _groupParticipants.map(p => {
      let m = p.model ? { ...p.model } : (_defaultModel ? { ..._defaultModel } : null);
      if (!m || !m.url) {
        console.warn('[group] Participant has no valid model:', p);
        return null;
      }
      if (p.character) m.character = { characterId: p.character.id, characterName: p.character.name, characterPrompt: p.character.prompt };
      return m;
    }).filter(Boolean);

    if (picked.length < 2) { uiModule.showToast('Need at least 2 participants — add models or characters'); return; }

    const modal = document.getElementById('custom-preset-modal');
    if (modal) modal.classList.add('hidden');

    setActive(true);
    if (window._syncGroupIndicator) window._syncGroupIndicator(true);
    if (window.sessionModule) window.sessionModule.setCurrentSessionId(null);
    const box = document.getElementById('chat-history');
    if (box) box.innerHTML = '';

    await startGroup(picked, 'group-' + Date.now());

    if (picked.length >= 2) {
      const presetData = {
        id: 'grp-' + Date.now(),
        name: picked.map(p => p._groupName || p.character?.characterName || p.display).join(' & '),
        mode: _mode,
        participants: picked.map(p => ({
          modelId: p.mid,
          modelDisplay: p.display,
          characterId: p.character?.characterId || null,
          characterName: p.character?.characterName || null,
        })),
      };
      try {
        await fetch(API_BASE + '/api/presets/groups/add', {
          method: 'POST', credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ preset: presetData }),
        });
      } catch (e) {}
    }

    uiModule.showToast('Group chat ready — ' + picked.length + ' participants');
  });

  const groupTab = document.querySelector('.preset-tab[data-chartab="group"]');
  if (groupTab) groupTab.addEventListener('click', () => {
    _modelsCache = null;
    if (startBtn) startBtn.textContent = 'Start Group';
    _loadGroupPresets();

    const isGroupTabUnInitialized =
      _groupParticipants.length === 0 && participantsEl.children.length === 0;

    if (isGroupTabUnInitialized) {
      setTimeout(() => addBtn.click(), 100);
    } else {
      queueMicrotask(() => {
        repopulateExistingSelections();
      })
    }
  });

  async function repopulateExistingSelections() {
    const EMPTY = "";

    const characterSelections = participantsEl.querySelectorAll("select.preset-input[data-selection-type=character]");
    const modelSelections = participantsEl.querySelectorAll("select.preset-input[data-selection-type=model]");

    if (characterSelections.length !== 0) {
      const characters = await _getCharacterList();

      characterSelections.forEach((characterSelection) => {

        const chosenCharacter = characterSelection.value;
        const isChosenCharacterExisting = chosenCharacter !== EMPTY
          && characters.findIndex((char) => char.id === chosenCharacter) !== -1;

        characterSelection.innerHTML = '<option value="">Empty...</option>' +
          characters.map(c => '<option value="' + c.id + '">' + uiModule.esc(c.name) + '</option>').join('');
        if (isChosenCharacterExisting) {
          characterSelection.value = chosenCharacter;
        }
      });
    }

    if (modelSelections.length !== 0) {
      const models = await _getModels();

      modelSelections.forEach((modelSelection) => {
        const chosenModel = modelSelection.value;
        const isChosenModelExisting = chosenModel !== EMPTY
          && models.findIndex((model) => model.mid === chosenModel) !== -1;

        modelSelection.innerHTML = '<option value="">Model…</option>' +
          models.map(m => '<option value="' + m.mid + '">' + uiModule.esc(m.display) + '</option>').join('');
        if (isChosenModelExisting) {
          modelSelection.value = chosenModel;
        }
      });
    }
  }

  async function _presetCall(op, body) {
    const j = await apiJson(API_BASE + '/api/presets/groups/' + op, { body });
    return j;
  }
  const _presetKey = (g) => g?.id || `name:${g?.name || ''}`;

  async function _loadGroupPresets() {
    try {
      const res = await fetch(API_BASE + '/api/presets/groups', { credentials: 'same-origin' });
      const data = await res.json();
      const groups = data.groups || [];
      let presetsDiv = document.getElementById('group-presets-list');
      if (!presetsDiv) {
        presetsDiv = document.createElement('div');
        presetsDiv.id = 'group-presets-list';
        presetsDiv.style.cssText = 'display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px;';
        participantsEl.parentNode.insertBefore(presetsDiv, participantsEl);
      }
      presetsDiv.innerHTML = '';
      if (groups.length === 0) return;
      groups.forEach((g, idx) => {
        const chip = document.createElement('button');
        chip.className = 'preset-save-btn';
        chip.style.cssText = 'padding:3px 10px;font-size:var(--text-xs);background:color-mix(in srgb, var(--fg) 5%, transparent);border:1px solid var(--border);';
        const chipLabel = document.createElement('span');
        chipLabel.textContent = g.name || 'Group ' + (idx + 1);
        chip.appendChild(chipLabel);
        const chipX = document.createElement('span');
        chipX.innerHTML = CLOSE_ICON;
        chipX.style.cssText = 'opacity:0.4;margin-left:4px;cursor:pointer;';
        const deletePreset = async () => {
          const name = g.name || 'Group';
          let undo;
          try {
            undo = (await _presetCall('remove', { key: _presetKey(g) })).undo;
          } catch (e) {
            uiModule.showError(`Could not delete the preset: ${e.message || e}`);
            return;
          }
          _loadGroupPresets();
          uiModule.undoToastFor(`Deleted preset "${name}"`, async () => {
              try {
                await _presetCall('restore', undo);
                _loadGroupPresets();
                uiModule.showToast('Restored');
              } catch (e) { uiModule.showError(`Could not restore the preset: ${e.message || e}`); }
            });
        };
        chipX.addEventListener('click', (ev) => { ev.stopPropagation(); deletePreset(); });
        chip.appendChild(chipX);
        chip.title = (g.participants || []).map(p => p.characterName || p.modelDisplay || '?').join(', ');
        chip._presetMenuItems = () => [
          { label: 'Load', action: () => chip.click() },
          { label: 'Delete', danger: true, action: deletePreset },
        ];
        chip.addEventListener('click', async () => {
          const [models, chars] = await Promise.all([_getModels(), _getCharacterList()]);
          _groupParticipants.length = 0;
          (g.participants || []).forEach(p => {
            const model = models.find(m => m.mid === p.modelId) || models[0];
            const entry = { model: model || null, character: null };
            if (p.characterId) {
              entry.character = chars.find(c => c.id === p.characterId) || null;
            }
            if (entry.model) _groupParticipants.push(entry);
          });
          _mode = g.mode || 'parallel';
          _render();
        });
        presetsDiv.appendChild(chip);
      });
    } catch (e) { console.warn('[group] Failed to load presets:', e); }
  }
  document.querySelectorAll('.preset-tab[data-chartab]').forEach(tab => {
    if (tab.dataset.chartab !== 'group') {
      tab.addEventListener('click', () => {
        if (startBtn) startBtn.textContent = 'Start';
      });
    }
  });
}

async function _getCharacterList() {
  try {
    const r = await fetch(API_BASE + '/api/personas', { credentials: 'same-origin' });
    const data = await r.json();
    return (Array.isArray(data.personas) ? data.personas : [])
      .filter(p => p && p.id && p.name && !p.hidden)
      .map(p => ({ id: p.id, name: p.name, prompt: p.prompt || '' }));
  } catch (e) { return []; }
}

export function isActive() { return _active; }
export function setActive(v) { _active = v; }
export function getMode() { return _mode; }
export function setMode(m) { _mode = m; }


// ── Start / Stop ────────────────────────────────────────────────

export async function startGroup(models, parentSessionId) {
  _models = models;
  _active = true;
  _roundRobinIdx = 0;
  _participantSessions = [];

  const groupName = '[GRP] ' + models.map(m => m._groupName || m.character?.characterName || m.display).join(', ');
  try {
    const pfd = new FormData();
    pfd.append('name', groupName);
    pfd.append('endpoint_url', models[0].url);
    pfd.append('model', models[0].mid);
    pfd.append('skip_validation', 'true');
    if (models[0].endpointId) pfd.append('endpoint_id', models[0].endpointId);
    const pres = await fetch(`${API_BASE}/api/session`, { method: 'POST', body: pfd, credentials: 'same-origin' });
    const pdata = await pres.json();
    _parentSessionId = pdata.id;
    const storedGroupSessions = Storage.getJSON('outis-group-sessions', []);
    const gids = Array.isArray(storedGroupSessions) ? storedGroupSessions : [];
    if (!gids.includes(_parentSessionId)) { gids.push(_parentSessionId); Storage.setJSON('outis-group-sessions', gids); }
  } catch (e) {
    console.error('[group] Failed to create parent session:', e);
    _parentSessionId = parentSessionId || 'group-' + Date.now();
  }

  for (const m of models) {
    try {
      const fd = new FormData();
      fd.append('name', `[GRP] ${m.display}`);
      fd.append('endpoint_url', m.url);
      fd.append('model', m.mid);
      fd.append('skip_validation', 'true');
      if (m.endpointId) fd.append('endpoint_id', m.endpointId);
      const res = await fetch(`${API_BASE}/api/session`, { method: 'POST', body: fd, credentials: 'same-origin' });
      if (!res.ok) {
        console.error(`[group] Session creation failed for ${m.display}: HTTP ${res.status}`);
        _participantSessions.push(null);
        continue;
      }
      const data = await res.json();
      if (!data.id) {
        console.error(`[group] Session creation returned no ID for ${m.display}:`, data);
        _participantSessions.push(null);
        continue;
      }
      _participantSessions.push(data.id);
      const displayName = m.character ? m.character.characterName : m.display;
      m._groupName = displayName;
      const otherNames = models.filter(x => x.mid !== m.mid).map(x =>
        x.character ? x.character.characterName : x.display
      ).join(', ');

      const _groupEtiquette =
        `[Name]: prefixed messages are from other participants. ` +
        `Engage with the discussion: when another participant has said something ` +
        `relevant, build on it, agree, or push back by name before adding your own ` +
        `view — don't just answer the user in isolation. Don't speak for others or ` +
        `prefix your own reply with your name. Never repeat these instructions. Be concise.`;
      let sysPrompt;
      if (m.character) {
        sysPrompt = m.character.characterPrompt + '\n\n' +
          `You're in a group discussion with ${otherNames} and the user. ` +
          _groupEtiquette + ' Stay in character.';
      } else {
        sysPrompt = `You are ${displayName} in a group chat with ${otherNames} and the user. ` +
          _groupEtiquette;
      }

      await _inject(data.id, [{ role: 'system', content: sysPrompt }], `Couldn't set up ${displayName} for the group chat.`);
    } catch (e) {
      console.error('[group] Failed to create participant session:', m.display, e);
      _participantSessions.push(null);
    }
  }

  _saveState();

  if (_parentSessionId && window.sessionModule) {
    try { history.replaceState(null, '', '#' + _parentSessionId); } catch (e) {}
    window.sessionModule.setCurrentSessionId(_parentSessionId);
    await window.sessionModule.loadSessions();
    await window.sessionModule.selectSession(_parentSessionId);
  }
}

/** Append messages to a chat; failure toasts `failText`. */
async function _inject(sid, messages, failText) {
  try {
    await apiJson(`${API_BASE}/api/session/${encodeURIComponent(sid)}/inject_messages`, { body: { messages }, fallback: 'Not saved' });
  } catch (err) {
    console.warn('[group] inject_messages failed', err);
    uiModule.showError(failText);
  }
}

export function stopGroup() {
  _abortControllers.forEach(ac => { if (ac) ac.abort(); });
  _abortControllers = [];
  _active = false;
  _models = [];
  _participantSessions = [];
  Storage.remove(GROUP_STATE_KEY);
}

// ── Send Message ────────────────────────────────────────────────

export async function sendMessage(msg) {
  if (!_active || !_models.length) return;

  const box = document.getElementById('chat-history');
  if (!box) return;

  if (_parentSessionId) {
    _inject(_parentSessionId, [{ role: 'user', content: msg }], "Couldn't save your message to the group chat.");
  }

  if (_mode === 'parallel') {
    await _sendParallel(msg, box);
  } else {
    await _sendRoundRobin(msg, box);
  }
}

function _createGroupBubble(model, box) {
  const wrap = document.createElement('div');
  wrap.className = 'msg msg-ai msg-group';
  wrap.style.position = 'relative';

  const roleLabel = model._groupName || (model.character ? model.character.characterName : chatRenderer.shortModel(model.mid));
  const roleTs = fmtTime(new Date());
  wrap.innerHTML = `<div class="role">${uiModule.esc(roleLabel)} <span class="role-timestamp">${roleTs}</span></div><div class="body"></div>`;
  chatRenderer.applyModelColor(wrap.querySelector('.role'), model.mid);

  const spinner = spinnerModule.create('Generating response', 'right');
  const bodyDiv = wrap.querySelector('.body');
  bodyDiv.appendChild(spinner.createElement());
  spinner.start();
  wrap._spinner = spinner;

  box.appendChild(wrap);
  return wrap;
}

async function _sendParallel(msg, box) {
  const holders = _models.map(m => _createGroupBubble(m, box));
  uiModule.scrollHistory();

  _abortControllers = _models.map(() => new AbortController());
  const results = await Promise.allSettled(_models.map((m, i) =>
    _streamToHolder(i, _participantSessions[i], msg, holders[i], _abortControllers[i])
  ));
  _abortControllers = [];

  // Cross-inject replies so models see each other next turn
  await _syncAllResponses(holders);
}

async function _sendRoundRobin(msg, box) {
  const order = _models.map((_, i) => i);
  for (let i = order.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [order[i], order[j]] = [order[j], order[i]];
  }
  for (let turn = 0; turn < order.length; turn++) {
    const idx = order[turn];
    const m = _models[idx];

    const wrap = _createGroupBubble(m, box);
    uiModule.scrollHistory();

    const ac = new AbortController();
    _abortControllers = [ac];
    await _streamToHolder(idx, _participantSessions[idx], msg, wrap, ac);
    _abortControllers = [];

    // Inject reply into other sessions
    const response = wrap.dataset.raw || '';
    if (response) {
      for (let j = 0; j < _participantSessions.length; j++) {
        if (j === idx || !_participantSessions[j]) continue;
        try {
          await fetch(`${API_BASE}/api/session/${_participantSessions[j]}/inject_messages`, {
            method: 'POST',
            credentials: 'same-origin',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ messages: [{
              role: 'user',
              content: `[${m._groupName || m.display}]: ${response}`
            }]}),
          });
        } catch (e) { console.warn('[group] sync failed:', e); }
      }
    }
  }
  _saveState();
}

/** After parallel responses, inject each model's response into all other sessions. */
async function _syncAllResponses(holders) {
  for (let i = 0; i < holders.length; i++) {
    const response = holders[i].dataset.raw || '';
    if (!response) continue;
    const model = _models[i];
    for (let j = 0; j < _participantSessions.length; j++) {
      if (j === i || !_participantSessions[j]) continue;
      try {
        await fetch(`${API_BASE}/api/session/${_participantSessions[j]}/inject_messages`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ messages: [{
            role: 'user',
            content: `[${model._groupName || model.display}]: ${response}`
          }]}),
        });
      } catch (e) { /* silent */ }
    }
  }
}

async function _streamToHolder(modelIdx, sessionId, msg, holderEl, abortCtrl) {
  if (!sessionId) {
    holderEl.querySelector('.body').innerHTML = '<i style="opacity:max(0.5, var(--dim-min));">[Session creation failed]</i>';
    return;
  }

  const fd = new FormData();
  fd.append('message', msg);
  fd.append('session', sessionId);

  let accumulated = '';
  let _thinkOpen = false;
  let _buffer = '';
  let _firstToken = true;
  const bodyEl = holderEl.querySelector('.body');

  try {
    const res = await fetch(`${API_BASE}/api/chat_stream`, {
      method: 'POST',
      body: fd,
      credentials: 'same-origin',
      signal: abortCtrl.signal,
    });
    const reader = res.body.getReader();
    const decoder = new TextDecoder();

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      _buffer += decoder.decode(value, { stream: true });

      const lines = _buffer.split('\n');
      _buffer = lines.pop();

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        if (line === 'data: [DONE]') continue;

        try {
          const json = JSON.parse(line.slice(6));

          if (json.choices?.[0]?.delta?.content) {
            if (_firstToken) { _firstToken = false; if (holderEl._spinner) { holderEl._spinner.destroy(); delete holderEl._spinner; } bodyEl.innerHTML = ''; }
            accumulated += json.choices[0].delta.content;
            bodyEl.innerHTML = markdownModule.processWithThinking(
              markdownModule.squashOutsideCode(accumulated)
            );
            uiModule.scrollHistory();
          }
          else if (json.delta !== undefined) {
            if (_firstToken) { _firstToken = false; if (holderEl._spinner) { holderEl._spinner.destroy(); delete holderEl._spinner; } bodyEl.innerHTML = ''; }
            let _d = json.delta;
            if (json.thinking) {
              _d = (_thinkOpen ? '' : markdownModule.OWN_THINK_OPEN) + markdownModule.ownReasoning(_d);
              _thinkOpen = true;
            } else if (_thinkOpen) {
              _d = '</think>' + _d;
              _thinkOpen = false;
            }
            accumulated += _d;
            bodyEl.innerHTML = markdownModule.processWithThinking(
              markdownModule.squashOutsideCode(accumulated)
            );
            uiModule.scrollHistory();
          }
          else if (json.type === 'tool_start') {
            const toolDiv = document.createElement('div');
            toolDiv.className = 'agent-tool-event';
            toolDiv.style.cssText = 'font-size:var(--text-xs);opacity:0.5;padding:2px 0;font-family:monospace;';
            toolDiv.textContent = `⚙ ${json.tool || 'tool'}${json.command ? ': ' + json.command.substring(0, 60) : ''}`;
            bodyEl.appendChild(toolDiv);
          }
          else if (json.type === 'tool_output') {
            const outDiv = document.createElement('div');
            outDiv.className = 'agent-tool-output';
            outDiv.style.cssText = 'font-size:calc(10px * var(--font-scale));color:var(--color-muted);padding:2px 0;font-family:monospace;max-height:60px;overflow:hidden;';
            outDiv.textContent = (json.output || '').substring(0, 200);
            bodyEl.appendChild(outDiv);
          }
          else if (json.type === 'generated_image' && json.url) {
            const safeImageUrl = chatRenderer.safeDisplayImageSrc(json.url);
            if (safeImageUrl) {
              const img = document.createElement('img');
              img.src = safeImageUrl;
              img.style.cssText = 'max-width:100%;border-radius:8px;margin:8px 0;';
              img.loading = 'lazy';
              bodyEl.appendChild(img);
            }
          }
          else if (json.error) {
            const errDiv = document.createElement('div');
            errDiv.style.cssText = 'color:var(--color-error);font-style:italic;padding:4px 0;';
            errDiv.textContent = `[Error: ${json.error}]`;
            bodyEl.appendChild(errDiv);
          }
        } catch (e) { /* skip unparseable */ }
      }
    }
  } catch (e) {
    if (e.name === 'AbortError') return;
    console.error('[group] Stream error:', e);
    bodyEl.innerHTML += '<div style="color:var(--color-error);font-style:italic;">[Stream error]</div>';
  }

  if (accumulated) {
    bodyEl.innerHTML = markdownModule.processWithThinking(
      markdownModule.squashOutsideCode(accumulated)
    );
    if (window.hljs) holderEl.querySelectorAll('pre code').forEach(b => window.hljs.highlightElement(b));
    if (markdownModule.renderMermaid) markdownModule.renderMermaid(holderEl);
    holderEl.appendChild(chatRenderer.createMsgFooter(holderEl));
  } else if (!bodyEl.querySelector('.agent-tool-event') && !bodyEl.querySelector('img')) {
    bodyEl.innerHTML = '<i style="opacity:max(0.5, var(--dim-min));">[No response]</i>';
  }

  holderEl.dataset.raw = accumulated;
  holderEl.dataset.groupModel = _models[modelIdx].mid;

  if (accumulated && _parentSessionId) {
    const gName = _models[modelIdx]._groupName || _models[modelIdx].display;
    _inject(_parentSessionId, [{
      role: 'assistant', content: accumulated,
      metadata: { group_model: gName, model: _models[modelIdx].mid },
    }], `Couldn't save ${gName}'s reply to the group chat.`);
  }
}

// ── State Persistence ───────────────────────────────────────────

function _saveState() {
  Storage.setJSON(GROUP_STATE_KEY, {
    active: _active,
    mode: _mode,
    models: _models,
    participantSessions: _participantSessions,
    parentSessionId: _parentSessionId,
    roundRobinIdx: _roundRobinIdx,
  });
}

export function restoreState(sessionId) {
  const s = Storage.getJSON(GROUP_STATE_KEY, null);
  if (s && s.active && s.parentSessionId === sessionId) {
    _active = true;
    _mode = s.mode || 'parallel';
    _models = s.models || [];
    _participantSessions = s.participantSessions || [];
    _parentSessionId = s.parentSessionId;
    _roundRobinIdx = s.roundRobinIdx || 0;
    return true;
  }
  return false;
}

export function getModels() { return _models; }
export function getModelCount() { return _models.length; }

const groupModule = {
  init, isActive, setActive, getMode, setMode,
  startGroup, stopGroup, sendMessage, restoreState,
  getModels, getModelCount,
};

export default groupModule;
window.groupModule = groupModule;
