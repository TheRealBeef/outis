import { providerLogo, providerLabel } from './providers.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import settingsModule from '../settings/index.js?v=20261027b9';
import { lazyOpen } from '../ui/boot/lazyOpen.js';
import { sortModelObjects } from './sort.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { hostDotEl } from './hostStatus.js';
import { icon } from '../ui/widgets/icons.js';
import { isPhone } from '../ui/boot/viewport.js';
import { apiJson } from '../ui/boot/http.js';
import Storage from '../ui/boot/storage.js';
import { clampLeft, PLACE_MARGIN } from '../ui/widgets/placement.js';

const API_BASE = window.location.origin;

const RECENT_KEY = 'outis-model-recent';
const FAVORITES_KEY = 'outis-model-favorites';
const RECENT_MAX = 5;
const BROWSE_ALL_LIMIT = 12;

function _loadList(key) {
  const a = Storage.getJSON(key, []);
  return Array.isArray(a) ? a : [];
}
function _saveList(key, list) {
  Storage.setJSON(key, list);
}
function _loadRecent() { return _loadList(RECENT_KEY); }
function _pushRecent(mid) {
  if (!mid) return;
  const next = _loadRecent().filter(x => x !== mid);
  next.unshift(mid);
  _saveList(RECENT_KEY, next.slice(0, RECENT_MAX));
}
function _loadFavorites() { return _loadList(FAVORITES_KEY); }
function _toggleFavorite(mid) {
  const favs = _loadFavorites();
  const i = favs.indexOf(mid);
  if (i >= 0) favs.splice(i, 1);
  else favs.push(mid);
  _saveList(FAVORITES_KEY, favs);
  try {
    if (window.modelsModule && typeof window.modelsModule.refreshModels === 'function') {
      window.modelsModule.refreshModels();
    }
  } catch { /* not mounted */ }
  return i < 0;
}

function _pickerModelKey(m) {
  if (!m) return '';
  return `${m.endpointId || m.url || m.epName || 'model'}::${m.mid || ''}`;
}

function _handlePickerKeydown(e, listEl, itemSelector, closeFn) {
  if (e.key === 'Escape') { closeFn(); return; }
  if (e.key === 'Enter') {
    e.preventDefault();
    const active = listEl.querySelector(itemSelector + '.kb-active') || listEl.querySelector(itemSelector);
    if (active) active.click();
    return;
  }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    const items = [...listEl.querySelectorAll(itemSelector)].filter(el => el.style.display !== 'none');
    if (!items.length) return;
    const cur = items.findIndex(el => el.classList.contains('kb-active'));
    items.forEach(el => el.classList.remove('kb-active'));
    let next;
    if (e.key === 'ArrowDown') next = cur < items.length - 1 ? cur + 1 : 0;
    else next = cur > 0 ? cur - 1 : items.length - 1;
    items[next].classList.add('kb-active');
    items[next].scrollIntoView({ block: 'nearest' });
  }
}

// Injected via initModelPicker()
let _deps = null;
let _autoSelectingDefault = false;
let _defaultChatPickInFlight = false;
let _defaultPendingSeq = 0;

function _modelExists(modelId, url) {
  if (!modelId || !window.modelsModule || !window.modelsModule.getCachedItems) return false;
  const items = window.modelsModule.getCachedItems() || [];
  if (!items.length) return true;
  const targetUrl = (url || '').replace(/\/+$/, '');
  return items.some(item => {
    if (item.offline) return false;
    const itemUrl = (item.url || '').replace(/\/+$/, '');
    const models = (item.models || []).concat(item.models_extra || []);
    return models.includes(modelId) && (!targetUrl || itemUrl === targetUrl);
  });
}

function _firstAvailableModel() {
  if (!window.modelsModule || !window.modelsModule.getCachedItems) return null;
  const items = window.modelsModule.getCachedItems() || [];
  for (const item of items) {
    if (item.offline) continue;
    const models = (item.models || []).concat(item.models_extra || []);
    if (!models.length) continue;
    return {
      url: item.url,
      modelId: models[0],
      endpointId: item.endpoint_id || '',
    };
  }
  return null;
}

async function _ensureModelCacheForFallback() {
  if (!window.modelsModule || !window.modelsModule.getCachedItems) return;
  const items = window.modelsModule.getCachedItems() || [];
  if (items.length) return;
  if (typeof window.modelsModule.refreshModels === 'function') {
    try { await window.modelsModule.refreshModels(false); } catch (_) {}
  }
}

async function _ensureDefaultPendingChat() {
  if (!_deps || _defaultChatPickInFlight) return;
  if (_deps.getCurrentSessionId && _deps.getCurrentSessionId()) return;
  const pending = _deps.getPendingChat && _deps.getPendingChat();
  if (pending && pending.modelId && pending.source !== 'fallback') return;
  _defaultChatPickInFlight = true;
  const seq = ++_defaultPendingSeq;
  try {
    let dc = null;
    try {
      dc = window.__outisDefaultChat || null;
    } catch (_) {}
    if (!dc || !dc.endpoint_url || !dc.model) {
      try {
        dc = await apiJson(`${API_BASE}/api/default-chat`);
      } catch (_) {}
    }
    if (dc && dc.endpoint_url && dc.model) {
      if (seq !== _defaultPendingSeq) return;
      const latest = _deps.getPendingChat && _deps.getPendingChat();
      if (latest && latest.modelId && latest.source !== 'default' && latest.source !== 'fallback') return;
      window.__outisDefaultChat = dc;
      Storage.setJSON('outis-default-chat-cache', dc);
      // Still unavailable: keep the fallback
      if (latest && latest.source === 'fallback' && !_modelExists(dc.model, '')) return;
      const pendingUrl = String((latest && latest.url) || '').replace(/\/+$/, '');
      const defaultUrl = String(dc.endpoint_url || '').replace(/\/+$/, '');
      _deps.setPendingChat({
        url: dc.endpoint_url,
        modelId: dc.model,
        endpointId: dc.endpoint_id || '',
        endpointName: dc.endpoint_name || '',
        source: 'default',
      });
      if (!latest || latest.modelId !== dc.model || pendingUrl !== defaultUrl || latest.source !== 'default') {
        updateModelPicker();
      }
      return;
    }
    if (pending && pending.modelId) return;
    await _ensureModelCacheForFallback();
    const fallback = _firstAvailableModel();
    if (fallback) {
      if (seq !== _defaultPendingSeq) return;
      const latest = _deps.getPendingChat && _deps.getPendingChat();
      if (latest && latest.modelId && latest.source !== 'default' && latest.source !== 'fallback') return;
      _deps.setPendingChat({ ...fallback, source: 'fallback' });
      updateModelPicker();
    }
  } finally {
    _defaultChatPickInFlight = false;
  }
}

/**
 * Init model picker dropdown.
 * @param {Object} deps
 * @param {function} deps.getCurrentSessionId - current session ID
 * @param {function} deps.getSessions - sessions array
 * @param {function} deps.getPendingChat - _pendingChat object
 * @param {function} deps.setPendingChat - sets _pendingChat
 * @param {function} deps.createDirectChat - new direct chat session
 */
export function initModelPicker(deps) {
  _deps = deps;
  _initModelPickerDropdown();
  if (!_defaultChatListenerBound) {
    _defaultChatListenerBound = true;
    document.addEventListener('outis:default-chat-changed', () => { resetDefaultChat(); });
    window.addEventListener('storage', (e) => {
      if (e.key === 'outis-default-chat-cache' && e.newValue === null) resetDefaultChat();
    });
  }
}

let _defaultChatListenerBound = false;
export async function resetDefaultChat() {
  window.__outisDefaultChat = null;
  Storage.remove('outis-default-chat-cache');
  if (!_deps) return;
  _defaultPendingSeq++;
  const pending = _deps.getPendingChat && _deps.getPendingChat();
  if (pending && (pending.source === 'default' || pending.source === 'fallback')) {
    _deps.setPendingChat(null);
  }
  if (_deps.getCurrentSessionId && _deps.getCurrentSessionId()) return;
  _defaultChatPickInFlight = false;
  await _ensureDefaultPendingChat();
  updateModelPicker();
}

function _initModelPickerDropdown() {
  const wrap = document.getElementById('model-picker-wrap');
  const btn = document.getElementById('model-picker-btn');
  const menu = document.getElementById('model-picker-menu');
  const search = document.getElementById('model-picker-search');
  const listEl = document.getElementById('model-picker-list');
  const searchRow = menu ? menu.querySelector('.model-picker-search-row') : null;
  const refreshBtn = document.getElementById('model-picker-refresh-btn');
  document.querySelectorAll('[data-thinking-control]').forEach(_bindThinkingControl);
  if (!wrap || !btn || !menu || !search || !listEl) return;
  if (wrap.dataset.modelPickerBound === '1') return;
  wrap.dataset.modelPickerBound = '1';

  function _close() {
    if (menu.classList.contains('hidden')) return;
    const _scrollBtn = document.getElementById('scroll-bottom-btn');
    if (_scrollBtn) _scrollBtn.style.display = '';
    menu.classList.add('closing');
    menu.addEventListener('animationend', function _onDone() {
      menu.removeEventListener('animationend', _onDone);
      menu.classList.remove('closing');
      menu.classList.add('hidden');
      search.value = '';
    }, { once: true });
    // Fallback if animationend never fires.
    setTimeout(() => {
      if (!menu.classList.contains('hidden')) {
        menu.classList.remove('closing');
        menu.classList.add('hidden');
        search.value = '';
      }
    }, 200);
  }

  function _openPickerShortcut(kind) {
    _close();
    try {
      if (kind === 'settings') {
        if (settingsModule && typeof settingsModule.open === 'function') settingsModule.open();
      } else if (window.adminModule && typeof window.adminModule.open === 'function') {
        window.adminModule.open('hosts');
      } else if (settingsModule && typeof settingsModule.open === 'function') {
        settingsModule.open('hosts');
      }
    } catch (_) {}
  }

  let _localProbe = {};
  let _localProbeFetchedAt = 0;
  const _LOCAL_PROBE_TTL_MS = 5000;
  let _pickerLoading = false;
  let _pickerLoadSeq = 0;

  async function _refreshLocalProbe() {
    try {
      if (window.__outisChatBusy || Date.now() < (window.__outisChatBusyUntil || 0)) return;
    } catch (_) {}
    const now = Date.now();
    if (now - _localProbeFetchedAt < _LOCAL_PROBE_TTL_MS) return;
    _localProbeFetchedAt = now;
    try {
      _localProbe = (await apiJson('/api/model-endpoints/probe-local')) || {};
    } catch (_) { /* keep stale data */ }
  }

  function _getAllModels() {
    const items = (window.modelsModule && window.modelsModule.getCachedItems) ? window.modelsModule.getCachedItems() : [];
    const result = [];
    const seen = new Set();
    items.forEach(item => {
      const epOffline = !!item.offline;
      const allModels = (item.models || []).concat(item.models_extra || []);
      const allDisplay = (item.models_display || []).concat(item.models_extra_display || []);
      const probeResult = item.endpoint_id ? _localProbe[item.endpoint_id] : null;
      const isLocalDead = !!(probeResult && probeResult.alive === false);
      const hostProblem = (probeResult && probeResult.host_problem) || null;
      allModels.forEach((mid, i) => {
        // Registered route = user choice: never merge by model ID.
        const isApiEndpoint = item.category && item.category !== 'local';
        const seenKey = isApiEndpoint
          ? `${item.endpoint_id || item.url || item.endpoint_name || 'api'}::${mid}`
          : _pickerModelKey({ endpointId: item.endpoint_id, url: item.url, epName: item.endpoint_name, mid });
        if (seen.has(seenKey)) return;
        seen.add(seenKey);
        result.push({
          key: seenKey,
          mid,
          display: (allDisplay[i] || mid).split('/').pop(),
          url: item.url,
          endpointId: item.endpoint_id,
          epName: item.endpoint_name || '',
          category: item.category || '',
          modelsMetadata: item.models_metadata || {},
          providerText: [
            item.endpoint_name || '',
            item.category || '',
            item.host || '',
            item.url || '',
          ].filter(Boolean).join(' '),
          stale: isLocalDead || epOffline,
          staleReason: epOffline
            ? (item.ping_error || 'endpoint offline')
            : (isLocalDead ? (probeResult.error || 'not responding') : ''),
          offline: epOffline,
          hostProblem,
        });
      });
    });
    return sortModelObjects(result);
  }

  function _hasModelCache() {
    try {
      return !!(window.modelsModule && window.modelsModule.getCachedItems && (window.modelsModule.getCachedItems() || []).length);
    } catch (_) {
      return false;
    }
  }

  function _renderLoading(text = 'Loading models…') {
    listEl.innerHTML = '';
    listEl.classList.remove('is-empty');
    listEl.classList.add('is-loading');
    menu.classList.remove('no-models');
    if (search) search.placeholder = text;
    let row = null;
    try {
      row = spinnerModule.createLoadingRow(text, 15);
    } catch (_) {
      row = document.createElement('div');
      row.className = 'model-switch-empty';
      row.textContent = text;
    }
    row.classList.add('model-picker-loading-row');
    listEl.appendChild(row);
  }

  async function _refreshPickerModels({ force = false, showLoading = false } = {}) {
    if (!window.modelsModule || typeof window.modelsModule.refreshModels !== 'function') return false;
    const seq = ++_pickerLoadSeq;
    _pickerLoading = true;
    if (showLoading) _renderLoading(force ? 'Refreshing models…' : 'Loading models…');
    try {
      await window.modelsModule.refreshModels(force, { waitForRefresh: force });
      await _refreshLocalProbe();
    } finally {
      if (seq === _pickerLoadSeq) {
        _pickerLoading = false;
        listEl.classList.remove('is-loading');
      }
    }
    return seq === _pickerLoadSeq;
  }

  const _PROVIDER_NAMES = {
    '01-ai': 'Yi', 'abacusai': 'Abacus AI', 'adept': 'Adept',
    'ai21': 'AI21 Labs', 'ai21labs': 'AI21 Labs', 'aion-labs': 'Aion Labs',
    'aisingapore': 'AI Singapore', 'allenai': 'Allen AI', 'amazon': 'Amazon',
    'anthracite-org': 'Anthracite', 'anthropic': 'Anthropic', 'arcee-ai': 'Arcee AI',
    'baai': 'BAAI', 'baidu': 'Baidu', 'bigcode': 'BigCode',
    'black-forest-labs': 'Black Forest Labs', 'bytedance': 'ByteDance',
    'bytedance-seed': 'ByteDance', 'cognitivecomputations': 'Cognitive Computations',
    'cohere': 'Cohere', 'databricks': 'Databricks', 'deepcogito': 'DeepCogito',
    'deepseek': 'DeepSeek', 'deepseek-ai': 'DeepSeek', 'essentialai': 'Essential AI',
    'google': 'Google', 'gryphe': 'Gryphe', 'ibm': 'IBM',
    'ibm-granite': 'IBM Granite', 'inception': 'Inception',
    'inclusionai': 'Inclusion AI', 'inflection': 'Inflection',
    'kwaipilot': 'KwaiPilot', 'liquid': 'Liquid AI', 'mancer': 'Mancer',
    'meta': 'Llama', 'meta-llama': 'Llama', 'microsoft': 'Microsoft',
    'minimax': 'MiniMax', 'minimaxai': 'MiniMax', 'mistralai': 'Mistral',
    'moonshotai': 'Moonshot', 'morph': 'Morph', 'nex-agi': 'Nex AGI',
    'nousresearch': 'Nous Research', 'nv-mistralai': 'NVIDIA x Mistral',
    'nvidia': 'NVIDIA', 'openai': 'OpenAI', 'openrouter': 'OpenRouter',
    'perceptron': 'Perceptron', 'perplexity': 'Perplexity', 'poolside': 'Poolside',
    'prime-intellect': 'Prime Intellect', 'qwen': 'Qwen', 'rekaai': 'Reka',
    'relace': 'Relace', 'sao10k': 'Sao10k', 'sarvamai': 'Sarvam AI',
    'snowflake': 'Snowflake', 'stepfun': 'StepFun', 'stepfun-ai': 'StepFun',
    'stockmark': 'Stockmark', 'switchpoint': 'SwitchPoint', 'tencent': 'Tencent',
    'thedrummer': 'TheDrummer', 'undi95': 'Undi95', 'upstage': 'Upstage',
    'writer': 'Writer', 'x-ai': 'xAI', 'xiaomi': 'Xiaomi',
    'z-ai': 'Zhipu', 'zyphra': 'Zyphra',
    '~anthropic': 'Anthropic', '~google': 'Google',
    '~moonshotai': 'Moonshot', '~openai': 'OpenAI',
  };
  const _PROVIDER_ALIAS = {
    'meta-llama': 'meta', 'deepseek': 'deepseek-ai', 'minimaxai': 'minimax',
    'stepfun-ai': 'stepfun', 'ai21labs': 'ai21', 'ibm-granite': 'ibm',
    'bytedance-seed': 'bytedance', '~anthropic': 'anthropic',
    '~google': 'google', '~moonshotai': 'moonshotai', '~openai': 'openai',
  };
  const _endpointGroupNames = new Map();
  function _providerGroupKey(m) {
    if (!m) return 'other';
    const gid = m.endpointId || m.url || (m.category && m.category !== 'local' && m.epName ? m.epName : '');
    if (gid) {
      const gname = m.epName || (m.endpointId ? m.endpointId : (m.url || 'Other Models'));
      _endpointGroupNames.set(gid, gname);
      return `~endpoint:${gid}`;
    }
    if (m.category && m.category !== 'local' && m.epName) {
      _endpointGroupNames.set(m.epName, m.epName);
      return `~endpoint:${m.epName}`;
    }
    return _providerSlug((m && m.mid) || '');
  }
  function _providerDisplayName(slug) {
    return _PROVIDER_NAMES[slug] || slug.charAt(0).toUpperCase() + slug.slice(1).replace(/-/g, ' ');
  }
  function _providerGroupName(provider) {
    if (String(provider || '').startsWith('~endpoint:')) {
      const raw = String(provider).slice('~endpoint:'.length);
      return _endpointGroupNames.get(raw) || raw;
    }
    return _providerDisplayName(provider);
  }
  function _providerSlug(mid) {
    const slash = mid.indexOf('/');
    let slug = slash > 0 ? mid.substring(0, slash) : 'other';
    return _PROVIDER_ALIAS[slug] || slug;
  }
  const _collapsedProviders = new Set(_loadList('outis-model-collapsed'));
  let _justExpandedProvider = null;

  function _populate(filter) {
    listEl.innerHTML = '';
    listEl.classList.remove('is-loading');
    const all = _getAllModels();
    const q = (filter || '').trim().toLowerCase();
    const hasAnyModel = all.length > 0;
    listEl.classList.toggle('is-empty', !hasAnyModel);
    menu.classList.toggle('no-models', !hasAnyModel);
    if (search) {
      search.placeholder = hasAnyModel ? 'Search models…' : 'No models connected';
    }
    if (searchRow) {
      searchRow.classList.toggle('searching', !!q);
    }

    if (!hasAnyModel) return;

    const byId = new Map();
    const byKey = new Map();
    all.forEach(m => {
      const key = _pickerModelKey(m);
      if (key && !byKey.has(key)) byKey.set(key, m);
      if (!byId.has(m.mid)) byId.set(m.mid, m);
    });

    const favs = _loadFavorites();

    function _addSection(label) {
      const el = document.createElement('div');
      el.className = 'mp-section-label';
      el.textContent = label;
      listEl.appendChild(el);
    }
    function _addEmpty(text) {
      const empty = document.createElement('div');
      empty.className = 'model-switch-empty';
      empty.textContent = text;
      listEl.appendChild(empty);
    }
    function _addRow(m, { inGroup = false } = {}) {
      const row = document.createElement('div');
      row.className = 'model-switch-item';
      if (m.stale) {
        row.classList.add('model-switch-stale');
        row.style.opacity = '0.45';
        row.title = `Local server appears offline: ${m.staleReason}. Click to try anyway, or restart it on its model host.`;
      }
      const _mlogo = providerLogo(m.mid);
      if (_mlogo) {
        const logoSpan = document.createElement('span');
        logoSpan.className = 'provider-logo';
        logoSpan.style.opacity = '0.6';
        logoSpan.innerHTML = _mlogo;
        row.appendChild(logoSpan);
      }
      const nameSpan = document.createElement('span');
      nameSpan.className = 'mp-model-name';
      nameSpan.textContent = m.display;
      nameSpan.title = m.display;
      const hostDot = hostDotEl(m.hostProblem);
      if (hostDot) row.appendChild(hostDot);
      row.appendChild(nameSpan);
      const epSpan = document.createElement('span');
      epSpan.className = 'model-switch-ep';
      const _epDisplay = (!inGroup && m.epName && !m.display.toLowerCase().includes(m.epName.toLowerCase().split('/').pop())) ? m.epName : '';
      epSpan.textContent = _epDisplay;
      row.appendChild(epSpan);

      // Fav toggle; never picks.
      const favDot = document.createElement('button');
      favDot.type = 'button';
      favDot.className = 'mp-fav-dot' + (favs.includes(m.mid) ? ' active' : '');
      const _setFavState = (on) => {
        favDot.classList.toggle('active', on);
        favDot.innerHTML = icon('star', { size: 13, fill: on });
        favDot.title = on ? 'Remove from favourites' : 'Add to favourites';
        favDot.setAttribute('aria-label', on ? 'Remove from favourites' : 'Add to favourites');
        favDot.setAttribute('aria-pressed', on ? 'true' : 'false');
      };
      _setFavState(favs.includes(m.mid));
      favDot.addEventListener('click', (e) => {
        e.stopPropagation();
        const nowFav = _toggleFavorite(m.mid);
        _setFavState(nowFav);
        favDot.classList.remove('pulse');
        void favDot.offsetWidth;
        favDot.classList.add('pulse');
        const idx = favs.indexOf(m.mid);
        if (nowFav && idx < 0) favs.push(m.mid);
        else if (!nowFav && idx >= 0) favs.splice(idx, 1);
        if (uiModule && uiModule.showToast) uiModule.showToast(nowFav ? 'Favourited' : 'Unfavourited');
        if (!q) {
          const st = listEl.scrollTop;
          _populate('');
          listEl.scrollTop = st;
        }
      });
      row.appendChild(favDot);

      row.addEventListener('click', () => _pick(m));
      listEl.appendChild(row);
    }

    function _renderGroup(provider, models, { isSearch = false } = {}) {
      if (!models || !models.length) return;
      const isCollapsed = !isSearch && _collapsedProviders.has(provider);
      const header = document.createElement('div');
      header.className = 'mp-provider-header';
      header.innerHTML =
        `${icon('chevron-down', { size: 10, cls: `mp-provider-chevron${isCollapsed ? ' collapsed' : ''}` })}`;
      const nameSpan = document.createElement('span');
      nameSpan.className = 'mp-provider-name';
      nameSpan.textContent = _providerGroupName(provider);
      header.appendChild(nameSpan);
      const countSpan = document.createElement('span');
      countSpan.className = 'mp-provider-count';
      countSpan.textContent = `${models.length} model${models.length === 1 ? '' : 's'}`;
      header.appendChild(countSpan);

      header.addEventListener('click', (e) => {
        e.stopPropagation();
        if (_collapsedProviders.has(provider)) {
          _collapsedProviders.delete(provider);
          _justExpandedProvider = provider;
        } else {
          _collapsedProviders.add(provider);
          _justExpandedProvider = null;
        }
        _saveList('outis-model-collapsed', [..._collapsedProviders]);
        const st = listEl.scrollTop;
        _populate(search ? search.value : '');
        listEl.scrollTop = st;
      });
      listEl.appendChild(header);

      if (!isCollapsed) {
        const group = document.createElement('div');
        group.className = 'mp-provider-group' + (_justExpandedProvider === provider ? ' mp-just-expanded' : '');
        models.forEach(m => {
          _addRow(m, { inGroup: true });
          group.appendChild(listEl.lastElementChild);
        });
        listEl.appendChild(group);
        if (_justExpandedProvider === provider) _justExpandedProvider = null;
      }
    }

    if (q) {
      const matches = all.filter(m => {
        const groupKey = _providerGroupKey(m);
        const groupName = _providerGroupName(groupKey).toLowerCase();
        return [m.mid, m.display, m.epName, m.providerText, groupName]
          .filter(Boolean).join(' ').toLowerCase().includes(q);
      });
      if (matches.length === 0) {
        _addEmpty('No matching models');
      } else {
        const groups = new Map();
        matches.forEach(m => {
          const key = _providerGroupKey(m);
          if (!groups.has(key)) groups.set(key, []);
          groups.get(key).push(m);
        });
        const sorted = [...groups.keys()].sort((a, b) =>
          _providerGroupName(a).localeCompare(_providerGroupName(b)));
        sorted.forEach(provider => {
          _renderGroup(provider, groups.get(provider), { isSearch: true });
        });
      }
      return;
    }

    const shown = new Set();
    const favModels = favs.map(id => byKey.get(id) || byId.get(id)).filter(Boolean);
    if (favModels.length) {
      _addSection('Favourites');
      favModels.forEach(m => { shown.add(_pickerModelKey(m)); _addRow(m, { inGroup: false }); });
    }
    if (all.length > BROWSE_ALL_LIMIT) {
      const recentModels = _loadRecent()
        .map(id => byKey.get(id) || byId.get(id))
        .filter(Boolean)
        .filter(m => !shown.has(_pickerModelKey(m)))
        .slice(0, RECENT_MAX);
      if (recentModels.length) {
        _addSection('Recent');
        recentModels.forEach(m => { shown.add(_pickerModelKey(m)); _addRow(m, { inGroup: false }); });
      }
    }

    const rest = all.filter(m => !shown.has(_pickerModelKey(m)));
    const groups = new Map();
    rest.forEach(m => {
      const key = _providerGroupKey(m);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(m);
    });
    const sorted = [...groups.keys()].sort((a, b) =>
      _providerGroupName(a).localeCompare(_providerGroupName(b)));

    sorted.forEach(provider => {
      _renderGroup(provider, groups.get(provider), { isSearch: false });
    });
  }

async function _pick(m) {
    _defaultPendingSeq++;
    try {
      window.__outisLastPickedRoute = {
        model: m.mid || '',
        endpoint_url: m.url || '',
        endpoint_id: m.endpointId || '',
        display: m.display || m.mid || '',
        picked_at: Date.now(),
        session_id: _deps.getCurrentSessionId() || null,
      };
    } catch (_) {}
    let switchDone = null;
    const switchPromise = new Promise(resolve => { switchDone = resolve; });
    try { window.__outisModelSwitchPromise = switchPromise; } catch (_) {}
    const finishSwitch = () => {
      try {
        if (switchDone) switchDone();
        if (window.__outisModelSwitchPromise === switchPromise) delete window.__outisModelSwitchPromise;
      } catch (_) {}
    };
    const currentSessionId = _deps.getCurrentSessionId();
    const _pendingChat = _deps.getPendingChat();

    if (m && m.mid) _pushRecent(_pickerModelKey(m) || m.mid);

    // Broadcast now; don't wait for session create.
    try { document.dispatchEvent(new CustomEvent('outis:model-picked', { detail: m })); } catch {}

    if (document.activeElement) document.activeElement.blur();
    _close();
    if (!isPhone()) {
      const _ta = document.getElementById('message');
      if (_ta) setTimeout(() => _ta.focus(), 50);
    }
    if (!currentSessionId && _pendingChat) {
      _deps.setPendingChat({ url: m.url, modelId: m.mid, endpointId: m.endpointId, source: 'manual' });
      updateModelPicker();
      uiModule.showToast(`Using ${m.display}`);
      finishSwitch();
      return;
    } else if (!currentSessionId) {
      try {
        await _deps.createDirectChat(m.url, m.mid, m.endpointId);
      } catch (e) {
        uiModule.showError(`Failed to start chat: ${e?.message || e}`);
        finishSwitch();
        return;
      }
    } else {
      const sessions = _deps.getSessions();
      const s = sessions.find(x => x.id === currentSessionId);
      if (s) { s.model = m.mid; s.endpoint_url = m.url; s.endpoint_id = m.endpointId || ''; s.endpoint_name = m.epName || ''; }
      updateModelPicker();
      const fd = new FormData();
      fd.append('model', m.mid);
      fd.append('endpoint_url', m.url);
      if (m.endpointId) fd.append('endpoint_id', m.endpointId);
      try {
        await apiJson(`${API_BASE}/api/session/${currentSessionId}`, { method: 'PATCH', form: fd });
      } catch (e) {
        uiModule.showError(`Failed to set model: ${e?.message || e}`);
        finishSwitch();
        return;
      }
    }
    updateModelPicker();
    if (window.refreshChatContextHeader) window.refreshChatContextHeader('model-pick');
    uiModule.showToast(`Using ${m.display}`);
    finishSwitch();
  }

  document.addEventListener('outis:auto-select-model', async (e) => {
    const detail = (e && e.detail) || {};
    const currentSessionId = _deps.getCurrentSessionId();
    const sessions = _deps.getSessions();
    const current = sessions.find(x => x.id === currentSessionId);
    const pending = _deps.getPendingChat();
    if ((current && current.model) || (pending && pending.modelId)) return;

    if (window.modelsModule && window.modelsModule.refreshModels) {
      try { await window.modelsModule.refreshModels(false); } catch (_) {}
    }
    const items = window.modelsModule && window.modelsModule.getCachedItems ? window.modelsModule.getCachedItems() : [];
    const targetEndpointId = detail.endpointId ? String(detail.endpointId) : '';
    const targetModel = detail.modelId || '';
    let match = null;
    for (const item of items) {
      if (item.offline) continue;
      if (targetEndpointId && String(item.endpoint_id || '') !== targetEndpointId) continue;
      const models = (item.models || []).concat(item.models_extra || []);
      const displays = (item.models_display || []).concat(item.models_extra_display || []);
      const idx = targetModel ? models.indexOf(targetModel) : (models.length ? 0 : -1);
      if (idx >= 0) {
        match = {
          mid: models[idx],
          display: (displays[idx] || models[idx]).split('/').pop(),
          url: item.url || detail.url || '',
          endpointId: item.endpoint_id || detail.endpointId || '',
          epName: item.endpoint_name || detail.endpointName || '',
          providerText: [item.endpoint_name || detail.endpointName || '', item.url || detail.url || ''].filter(Boolean).join(' '),
        };
        break;
      }
    }
    if (!match && detail.modelId && detail.url) {
      match = {
        mid: detail.modelId,
        display: String(detail.modelId).split('/').pop(),
        url: detail.url,
        endpointId: detail.endpointId || '',
        epName: detail.endpointName || '',
        providerText: [detail.endpointName || '', detail.url || ''].filter(Boolean).join(' '),
      };
    }
    if (match) await _pick(match);
  });

  btn.addEventListener('pointerdown', (e) => {
    e.stopPropagation();
  });
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (menu.classList.contains('hidden') || menu.classList.contains('closing')) {
      menu.classList.remove('closing', 'hidden');
      const hasCache = _hasModelCache();
      if (hasCache) {
        _populate('');
      } else {
        _renderLoading('Loading models…');
      }
      if (window.modelsModule && window.modelsModule.refreshModels) {
        _refreshPickerModels({ force: true, showLoading: !hasCache }).then(isLatest => {
          if (isLatest && !menu.classList.contains('hidden')) _populate(search.value || '');
          updateModelPicker();
        }).catch(() => {});
      }
      if (!isPhone()) search.focus();
      const _scrollBtn = document.getElementById('scroll-bottom-btn');
      if (_scrollBtn) _scrollBtn.style.display = 'none';
    } else {
      _close();
    }
  });

  search.addEventListener('input', () => {
    if (_pickerLoading) return;
    _populate(search.value);
  });
  search.addEventListener('click', (e) => e.stopPropagation());
  if (refreshBtn) {
    refreshBtn.addEventListener('click', async (e) => {
      e.stopPropagation();
      refreshBtn.disabled = true;
      refreshBtn.classList.add('spinning');
      try {
        await _refreshPickerModels({ force: true, showLoading: true });
        if (!menu.classList.contains('hidden')) _populate(search.value || '');
        updateModelPicker();
      } catch (_) {
        uiModule.showToast('Model refresh failed');
      } finally {
        refreshBtn.disabled = false;
        refreshBtn.classList.remove('spinning');
      }
    });
  }
  search.addEventListener('keydown', (e) => {
    _handlePickerKeydown(e, listEl, '.model-switch-item', _close);
  });
  const addModelsBtn = document.getElementById('model-picker-add-models-btn');
  if (addModelsBtn) {
    addModelsBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _openPickerShortcut('models');
    });
  }
  const modelSettingsBtn = document.getElementById('model-picker-settings-btn');
  if (modelSettingsBtn) {
    modelSettingsBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      _close();
      lazyOpen(() => import('./settings.js'), m => m.openModelSettingsForChat(), 'the Models window');
    });
  }
  document.addEventListener('click', (e) => {
    if (!menu.classList.contains('hidden') && !wrap.contains(e.target)) {
      _close();
    }
  });
}

/** Update picker label: current model or "Select model". */
export function updateModelPicker() {
  if (!_deps) return;
  const label = document.getElementById('model-picker-label');
  if (!label) return;
  const wrap = document.getElementById('model-picker-wrap');
  if (window.groupModule && window.groupModule.isActive()) {
    if (wrap) { wrap.style.display = 'none'; }
    return;
  }
  if (wrap) {
    wrap.style.display = '';
    wrap.style.opacity = '';
    wrap.style.pointerEvents = '';
  }
  const currentSessionId = _deps.getCurrentSessionId();
  const sessions = _deps.getSessions();
  const _pendingChat = _deps.getPendingChat();
  const s = sessions.find(x => x.id === currentSessionId);
  let modelId = null;
  if (s && s.model) {
    modelId = s.model;
  } else if (_pendingChat && _pendingChat.modelId) {
    modelId = _pendingChat.modelId;
    if (_pendingChat.source === 'fallback' && !_modelExists(modelId, _pendingChat.url || '')) {
      _deps.setPendingChat(null);
      modelId = null;
    }
  }
  if (!modelId && !currentSessionId && !_pendingChat && _deps.setPendingChat) {
    let cachedDefault = null;
    try {
      cachedDefault = window.__outisDefaultChat || null;
    } catch (_) {}
    if (!cachedDefault || !cachedDefault.endpoint_url || !cachedDefault.model) {
      cachedDefault = Storage.getJSON('outis-default-chat-cache', null);
    }
    if (cachedDefault && cachedDefault.endpoint_url && cachedDefault.model) {
      modelId = cachedDefault.model;
      _deps.setPendingChat({
        url: cachedDefault.endpoint_url,
        modelId,
        endpointId: cachedDefault.endpoint_id || '',
        endpointName: cachedDefault.endpoint_name || '',
        source: 'default',
      });
    }
  }
  // SECURITY: no auto-inject of favorites[0]; localStorage is per-browser, would leak prior account's pick.
  // Fallback only for pending chats; never override session model.
  if (
    modelId &&
    !currentSessionId &&
    _pendingChat &&
    _pendingChat.source !== 'manual' &&
    window.modelsModule &&
    window.modelsModule.getCachedItems
  ) {
    const items = window.modelsModule.getCachedItems();
    const allAvailable = [];
    items.forEach(item => {
      if (item.offline) return;
      (item.models || []).concat(item.models_extra || []).forEach(m => allAvailable.push(m));
    });
    if (allAvailable.length > 0 && !allAvailable.includes(modelId)) {
      const fallback = items.find(item => !item.offline && (item.models || []).length > 0);
      if (fallback) {
        modelId = fallback.models[0];
        _deps.setPendingChat({ url: fallback.url, modelId, endpointId: fallback.endpoint_id, source: 'fallback' });
      }
    }
  }
  const latestPending = _deps.getPendingChat && _deps.getPendingChat();
  if (
    !currentSessionId &&
    !_autoSelectingDefault &&
    window.modelsModule &&
    window.modelsModule.getCachedItems &&
    (!modelId || (latestPending && latestPending.source === 'fallback'))
  ) {
    _ensureDefaultPendingChat();
  }

  let displayName = modelId ? modelId.split('/').pop() : 'Select model';
  const routeItems = window.modelsModule?.getCachedItems?.() || [];
  const candidates = routeItems.filter(item => (item.models || []).concat(item.models_extra || []).includes(modelId));
  const selectedId = s?.endpoint_id || latestPending?.endpointId;
  const selectedUrl = s?.endpoint_url || latestPending?.url || '';
  const normalizeRouteUrl = url => String(url || '').replace(/\/chat\/completions\/?$/, '').replace(/\/$/, '');
  const selectedEndpoint = candidates.find(item => selectedId ? item.endpoint_id === selectedId
    : normalizeRouteUrl(item.url) === normalizeRouteUrl(selectedUrl));
  let pendingName = !s ? (latestPending?.endpointName || '') : '';
  if (!s && !pendingName && latestPending) {
    try {
      const dc = window.__outisDefaultChat;
      const same = dc && (latestPending.endpointId ? dc.endpoint_id === latestPending.endpointId
        : (dc.model === latestPending.modelId && normalizeRouteUrl(dc.endpoint_url) === normalizeRouteUrl(latestPending.url)));
      if (same) pendingName = dc.endpoint_name || '';
    } catch (_) {}
  }
  const routeName = s?.endpoint_name || selectedEndpoint?.endpoint_name || pendingName;
  const endpointUrl = selectedUrl || selectedEndpoint?.url || '';
  const detectedProvider = selectedEndpoint?.category === 'local'
    ? 'Local' : providerLabel(endpointUrl || routeName);
  let addressLabel = !routeName;
  try {
    const endpoint = new URL(endpointUrl);
    addressLabel = addressLabel || [endpoint.host, endpoint.hostname, endpointUrl].includes(routeName);
  } catch (_) {}
  const provider = addressLabel ? detectedProvider : routeName;
  if (modelId && provider) displayName = `${provider} · ${displayName}`;
  label.title = modelId ? [...new Set([modelId, routeName, endpointUrl].filter(Boolean))].join(' · ') : '';
  const logo = modelId ? providerLogo(modelId) : null;
  if (logo) {
    label.innerHTML = '<span class="model-picker-logo">' + logo + '</span> ';
    label.appendChild(document.createTextNode(displayName));
  } else {
    label.textContent = displayName;
  }
  _updateReasoningEffortUI(modelId, s, latestPending, selectedEndpoint);
}

let _thinkingBound = new WeakSet();
let _pendingThinking = null;
let _thinkingArgs = null;
let _thinkingListLoaded = false;

function _currentSession() {
  if (!_deps) return null;
  const sid = _deps.getCurrentSessionId ? _deps.getCurrentSessionId() : null;
  if (!sid) return null;
  const sessions = _deps.getSessions ? _deps.getSessions() : [];
  return sessions.find(x => x.id === sid) || null;
}

export function getSelectedReasoningEffort() {
  const s = _currentSession();
  const mode = s ? (s.thinking_mode || '') : (_pendingThinking || '');
  return mode.startsWith('effort:') ? mode.slice(7).trim().toLowerCase() : null;
}

/** Send fields: pre-chat choice saved to chat now; else server reads chat's. */
export function takeThinkingForSend(sessionId) {
  if (_pendingThinking === null || !sessionId) return {};
  const mode = _pendingThinking;
  _pendingThinking = null;
  _saveThinkingChoice(sessionId, mode);
  const s = (_deps?.getSessions ? _deps.getSessions() : []).find(x => x.id === sessionId);
  if (s) s.thinking_mode = mode;
  if (mode.startsWith('effort:')) return { reasoning_effort: mode.slice(7) };
  return (mode === 'on' || mode === 'off') ? { thinking_mode: mode } : {};
}
try {
  window.__outisGetReasoningEffort = getSelectedReasoningEffort;
  window.__outisThinkingForSend = takeThinkingForSend;
  window.__outisRefreshThinking = () => { if (_thinkingArgs) _updateReasoningEffortUI(..._thinkingArgs); };
} catch (_) {}

function _saveThinkingChoice(sessionId, mode) {
  return fetch(`${API_BASE}/api/session/${encodeURIComponent(sessionId)}/generation-settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({ thinking_mode: mode }),
  }).then(r => r.ok).catch(() => false);
}

function _closeThinkingMenu(wrap) {
  const menu = wrap.querySelector('.reasoning-effort-menu');
  const btn = wrap.querySelector('.reasoning-effort-btn');
  if (menu) menu.classList.add('hidden');
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

function _bindThinkingControl(wrap) {
  if (_thinkingBound.has(wrap)) return;
  const btn = wrap.querySelector('.reasoning-effort-btn');
  const menu = wrap.querySelector('.reasoning-effort-menu');
  if (!btn || !menu) return;
  _thinkingBound.add(wrap);
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (!menu.classList.contains('hidden')) { _closeThinkingMenu(wrap); return; }
    menu.classList.remove('hidden');
    btn.setAttribute('aria-expanded', 'true');
    if (wrap.dataset.thinkingControl === 'composer') {
      const r = btn.getBoundingClientRect();
      const w = Math.min(Math.max(menu.offsetWidth, 180), window.innerWidth - 2 * PLACE_MARGIN);
      menu.style.left = clampLeft(r.right - w, w) + 'px';
      menu.style.bottom = (window.innerHeight - r.top + 6) + 'px';
    }
    (menu.querySelector('.reasoning-effort-option.active') || menu.querySelector('.reasoning-effort-option'))?.focus();
  });
  menu.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.stopPropagation(); _closeThinkingMenu(wrap); btn.focus(); return; }
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    const opts = Array.from(menu.querySelectorAll('.reasoning-effort-option'));
    if (!opts.length) return;
    e.preventDefault();
    const i = opts.indexOf(document.activeElement);
    const n = e.key === 'Home' ? 0 : e.key === 'End' ? opts.length - 1
      : e.key === 'ArrowDown' ? (i + 1) % opts.length : (i <= 0 ? opts.length - 1 : i - 1);
    opts[n].focus();
  });
  document.addEventListener('click', (e) => {
    if (!wrap.contains(e.target) && !menu.classList.contains('hidden')) _closeThinkingMenu(wrap);
  });
}

function _findModelMetadata(modelId, selectedEndpoint) {
  if (selectedEndpoint?.models_metadata?.[modelId]) {
    return selectedEndpoint.models_metadata[modelId];
  }
  const routeItems = window.modelsModule?.getCachedItems?.() || [];
  for (const ep of routeItems) {
    if (ep.models_metadata && ep.models_metadata[modelId]) {
      return ep.models_metadata[modelId];
    }
  }
  return null;
}

const _cap = (v) => v.charAt(0).toUpperCase() + v.slice(1);

/** Choices for route: [{value, label, short, desc}]. */
function _thinkingChoices(metadata) {
  const levels = Array.isArray(metadata.supported_reasoning_levels) ? metadata.supported_reasoning_levels : [];
  const rowName = (v) => {
    const row = levels.find(l => typeof l === 'object' && (l.aliases || []).includes(v));
    return row ? row.effort : v;
  };
  const def = String(metadata.thinking_default || '');
  const defDesc = def === 'off' ? 'Model default: off'
    : def === 'on' ? 'Model default: on'
    : def ? `Model default (${rowName(def)})`
    : (metadata.default_reasoning_level ? `Provider default (${rowName(metadata.default_reasoning_level)})` : 'Provider default');
  const out = [{ value: '', label: 'Default', short: 'Default', desc: `${defDesc}; set in the Models window` }];
  if (metadata.can_turn_off) out.push({ value: 'off', label: 'Off', short: 'Off', desc: 'No thinking' });
  if (metadata.thinking_toggle) out.push({ value: 'on', label: 'On', short: 'On', desc: 'Thinking on at the provider level' });
  const budget = metadata.reasoning_style === 'anthropic_budget';
  levels.forEach((l, i) => {
    const eff = (typeof l === 'string' ? l : l.effort).toLowerCase();
    const desc = (typeof l === 'object' && l.description) ? l.description : '';
    const aliases = (typeof l === 'object' && Array.isArray(l.aliases)) ? l.aliases.map(a => `effort:${String(a).toLowerCase()}`) : [];
    const tokens = budget ? (desc.match(/(\d+)-token/) || [])[1] : '';
    const top = aliases.length && i === levels.length - 1 && !['max', 'ultra'].includes(eff) ? ' (max for this model)' : '';
    out.push({ value: `effort:${eff}`, label: tokens ? `${_cap(eff)} · ${tokens} tokens` : _cap(eff) + top,
      short: _cap(eff), desc, aliases, note: tokens ? '' : desc.replace(/ \(chat only;.*$/, '') });
  });
  return out;
}

async function _updateReasoningEffortUI(modelId, s, latestPending, selectedEndpoint) {
  _thinkingArgs = [modelId, s, latestPending, selectedEndpoint];
  const wraps = [...document.querySelectorAll('[data-thinking-control]')];
  wraps.forEach(_bindThinkingControl);
  const metadata = modelId ? _findModelMetadata(modelId, selectedEndpoint) : null;
  if (!metadata && modelId && !_thinkingListLoaded && window.modelsModule?.refreshModels
      && !(window.modelsModule.getCachedItems?.() || []).length) {
    _thinkingListLoaded = true;
    window.modelsModule.refreshModels(false).then((ok) => {
      if (ok === false) { _thinkingListLoaded = false; return; }
      if (_thinkingArgs) _updateReasoningEffortUI(..._thinkingArgs);
    }, (err) => {
      console.warn('[models] model list for the thinking control failed', err);
      _thinkingListLoaded = false;
    });
  }
  if (!metadata) {
    wraps.forEach(w => { w.style.display = 'none'; });
    return;
  }
  const choices = _thinkingChoices(metadata);
  if (choices.length < 2) {
    wraps.forEach(w => { w.style.display = 'none'; });
    return;
  }
  const saved = (s && s.id) ? String(s.thinking_mode || '') : String(_pendingThinking || '');
  const owner = choices.find(c => c.value === saved || (c.aliases || []).includes(saved));
  const active = owner ? owner.value : '';
  const activeChoice = choices.find(c => c.value === active);
  const def = String(metadata.thinking_default || '');
  const thinkingOn = active === '' ? (def !== '' && def !== 'off') : active !== 'off';

  for (const wrap of wraps) {
    const btn = wrap.querySelector('.reasoning-effort-btn');
    const current = wrap.querySelector('.reasoning-effort-current');
    const menu = wrap.querySelector('.reasoning-effort-menu');
    if (!btn || !current || !menu) continue;
    wrap.style.display = 'inline-flex';
    current.textContent = activeChoice.short;
    btn.title = `Thinking: ${activeChoice.label} (${activeChoice.desc || activeChoice.label})`;
    btn.setAttribute('aria-label', `Thinking: ${activeChoice.label}`);
    btn.classList.toggle('active', thinkingOn && wrap.dataset.thinkingControl === 'composer');
    menu.innerHTML = '';
    const head = document.createElement('div');
    head.className = 'reasoning-effort-head';
    head.textContent = 'Thinking';
    menu.appendChild(head);
    for (const opt of choices) {
      const optBtn = document.createElement('button');
      optBtn.type = 'button';
      optBtn.className = 'reasoning-effort-option' + (opt.value === active ? ' active' : '');
      optBtn.setAttribute('role', 'option');
      optBtn.setAttribute('aria-selected', opt.value === active ? 'true' : 'false');
      optBtn.dataset.thinking = opt.value || 'default';
      if (opt.desc) optBtn.title = opt.desc;
      const lbl = document.createElement('span');
      lbl.textContent = opt.label;
      optBtn.appendChild(lbl);
      if (opt.note) {
        const note = document.createElement('span');
        note.className = 'reasoning-effort-note';
        note.textContent = opt.note;
        optBtn.appendChild(note);
      }
      if (opt.value === active) {
        const check = document.createElement('span');
        check.innerHTML = icon('check', { size: 12 });
        check.style.fontSize = 'var(--text-xs)';
        optBtn.appendChild(check);
      }
      optBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        _closeThinkingMenu(wrap);
        if (s && s.id) {
          const before = s.thinking_mode || '';
          s.thinking_mode = opt.value;
          if (!(await _saveThinkingChoice(s.id, opt.value))) {
            s.thinking_mode = before;
            uiModule?.showToast?.('The thinking choice was not saved', 2500);
          }
        } else {
          _pendingThinking = opt.value;
        }
        _updateReasoningEffortUI(modelId, s, latestPending, selectedEndpoint);
      });
      menu.appendChild(optBtn);
    }
  }
}
