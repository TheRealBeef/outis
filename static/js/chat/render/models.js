import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import { BRAND_NAME } from '../../ui/theme/branding.js';
import { providerLogo, providerLabel } from '../../models/providers.js';
import { bindMenuDismiss } from '../../ui/window/escMenuStack.js';
import { matchModelKey } from '../../models/matchKey.js';
import Storage from '../../ui/boot/storage.js';
import { placeNear } from '../../ui/widgets/placement.js';

const MODEL_INFO = {
  // ── Anthropic ───────────────────────────────────────────────────
  'claude-sonnet-4-5':    { input: 3.00,  output: 15.00, ctx: 200000 },
  'claude-sonnet-4-6':    { input: 3.00,  output: 15.00, ctx: 200000 },
  'claude-sonnet-4':      { input: 3.00,  output: 15.00, ctx: 200000 },
  'claude-opus-4':        { input: 15.00, output: 75.00, ctx: 200000 },
  'claude-opus-4-6':      { input: 15.00, output: 75.00, ctx: 200000 },
  'claude-haiku-4':       { input: 0.80,  output: 4.00,  ctx: 200000 },
  'claude-haiku-3-5':     { input: 0.80,  output: 4.00,  ctx: 200000 },
  'claude-3-5-sonnet':    { input: 3.00,  output: 15.00, ctx: 200000 },
  'claude-3-5-haiku':     { input: 0.80,  output: 4.00,  ctx: 200000 },
  'claude-3-opus':        { input: 15.00, output: 75.00, ctx: 200000 },
  'claude-3-sonnet':      { input: 3.00,  output: 15.00, ctx: 200000 },
  'claude-3-haiku':       { input: 0.25,  output: 1.25,  ctx: 200000 },
  // ── OpenAI ──────────────────────────────────────────────────────
  'gpt-5':                { input: 2.00,  output: 8.00,  ctx: 400000 },
  'gpt-4.1':              { input: 2.00,  output: 8.00,  ctx: 1047576 },
  'gpt-4.1-mini':         { input: 0.40,  output: 1.60,  ctx: 1047576 },
  'gpt-4.1-nano':         { input: 0.10,  output: 0.40,  ctx: 1047576 },
  'gpt-4o':               { input: 2.50,  output: 10.00, ctx: 128000 },
  'gpt-4o-mini':          { input: 0.15,  output: 0.60,  ctx: 128000 },
  'gpt-4-turbo':          { input: 10.00, output: 30.00, ctx: 128000 },
  'o1':                   { input: 15.00, output: 60.00, ctx: 200000 },
  'o1-mini':              { input: 3.00,  output: 12.00, ctx: 128000 },
  'o1-pro':               { input: 150.0, output: 600.0, ctx: 200000 },
  'o3':                   { input: 2.00,  output: 8.00,  ctx: 200000 },
  'o3-mini':              { input: 1.10,  output: 4.40,  ctx: 200000 },
  'o4-mini':              { input: 1.10,  output: 4.40,  ctx: 200000 },
  // ── DeepSeek ────────────────────────────────────────────────────
  'deepseek-chat':        { input: 0.27,  output: 1.10,  ctx: 64000 },
  'deepseek-coder':       { input: 0.27,  output: 1.10,  ctx: 64000 },
  'deepseek-reasoner':    { input: 0.55,  output: 2.19,  ctx: 64000 },
  'deepseek-r1':          { input: 0.55,  output: 2.19,  ctx: 64000 },
  'deepseek-v3':          { input: 0.27,  output: 1.10,  ctx: 64000 },
  'deepseek-v2':          { input: 0.14,  output: 0.28,  ctx: 64000 },
  // ── Google ──────────────────────────────────────────────────────
  'gemini-2.5-pro':       { input: 1.25,  output: 10.00, ctx: 1048576 },
  'gemini-2.5-flash':     { input: 0.15,  output: 0.60,  ctx: 1048576 },
  'gemini-2.0-flash':     { input: 0.10,  output: 0.40,  ctx: 1048576 },
  'gemini-1.5-pro':       { input: 1.25,  output: 5.00,  ctx: 1048576 },
  'gemini-1.5-flash':     { input: 0.075, output: 0.30,  ctx: 1048576 },
  'gemma-3':              { input: 0.10,  output: 0.10,  ctx: 128000 },
  // ── Mistral ─────────────────────────────────────────────────────
  'mistral-large':        { input: 2.00,  output: 6.00,  ctx: 128000 },
  'mistral-medium':       { input: 2.00,  output: 6.00,  ctx: 32000 },
  'mistral-small':        { input: 0.20,  output: 0.60,  ctx: 32000 },
  'mistral-nemo':         { input: 0.15,  output: 0.15,  ctx: 128000 },
  'mixtral':              { input: 0.24,  output: 0.24,  ctx: 32000 },
  'codestral':            { input: 0.30,  output: 0.90,  ctx: 32000 },
  'pixtral':              { input: 2.00,  output: 6.00,  ctx: 128000 },
  // ── xAI ─────────────────────────────────────────────────────────
  'grok-4':               { input: 3.00,  output: 15.00, ctx: 131072 },
  'grok-3':               { input: 3.00,  output: 15.00, ctx: 131072 },
  'grok-2':               { input: 2.00,  output: 10.00, ctx: 131072 },
  // ── Meta ────────────────────────────────────────────────────────
  'llama-4':              { input: 0.20,  output: 0.20,  ctx: 1048576 },
  'llama-3.3':            { input: 0.20,  output: 0.20,  ctx: 131072 },
  'llama-3.2':            { input: 0.20,  output: 0.20,  ctx: 131072 },
  'llama-3.1':            { input: 0.20,  output: 0.20,  ctx: 131072 },
  'llama-3':              { input: 0.20,  output: 0.20,  ctx: 131072 },
  // ── Qwen ────────────────────────────────────────────────────────
  'qwen3':                { input: 0.30,  output: 1.20,  ctx: 131072 },
  'qwen2.5':              { input: 0.30,  output: 1.20,  ctx: 131072 },
  'qwq':                  { input: 0.30,  output: 1.20,  ctx: 32768 },
  // ── Cohere ──────────────────────────────────────────────────────
  'command-a':            { input: 2.50,  output: 10.00, ctx: 256000 },
  'command-r-plus':       { input: 2.50,  output: 10.00, ctx: 128000 },
  'command-r':            { input: 0.15,  output: 0.60,  ctx: 128000 },
  // ── Perplexity ──────────────────────────────────────────────────
  'sonar-pro':            { input: 3.00,  output: 15.00, ctx: 200000 },
  'sonar':                { input: 1.00,  output: 1.00,  ctx: 128000 },
  // ── MiniMax ─────────────────────────────────────────────────────
  'minimax':              { input: 0.70,  output: 0.70,  ctx: 1000000 },
  // ── Kimi / Moonshot ─────────────────────────────────────────────
  'moonshot':             { input: 1.00,  output: 1.00,  ctx: 128000 },
  'kimi':                 { input: 1.00,  output: 1.00,  ctx: 128000 },
  // ── Microsoft ───────────────────────────────────────────────────
  'phi-4':                { input: 0.07,  output: 0.14,  ctx: 16000 },
  'phi-3':                { input: 0.07,  output: 0.14,  ctx: 128000 },
  // ── Nvidia ──────────────────────────────────────────────────────
  'nemotron':             { input: 0.30,  output: 1.20,  ctx: 131072 },
  // ── Nous ────────────────────────────────────────────────────────
  'hermes':               { input: 0.20,  output: 0.20,  ctx: 131072 },
};

const MODEL_PRICING = MODEL_INFO;

const IMAGE_PRICING = {
  'gpt-image-1.5': { 'low': { '1024x1024': 0.009, '1024x1536': 0.013, '1536x1024': 0.013 }, 'medium': { '1024x1024': 0.034, '1024x1536': 0.05, '1536x1024': 0.05 }, 'high': { '1024x1024': 0.133, '1024x1536': 0.2, '1536x1024': 0.2 } },
  'gpt-image-1':   { 'low': { '1024x1024': 0.011, '1024x1536': 0.016, '1536x1024': 0.016 }, 'medium': { '1024x1024': 0.042, '1024x1536': 0.063, '1536x1024': 0.063 }, 'high': { '1024x1024': 0.167, '1024x1536': 0.25, '1536x1024': 0.25 } },
  'gpt-image-1-mini': { 'low': { '1024x1024': 0.005, '1024x1536': 0.006, '1536x1024': 0.006 }, 'medium': { '1024x1024': 0.011, '1024x1536': 0.015, '1536x1024': 0.015 }, 'high': { '1024x1024': 0.036, '1024x1536': 0.052, '1536x1024': 0.052 } },
};

export function shortModel(name) {
  if (!name) return BRAND_NAME;
  if (typeof name !== 'string') name = String(name);
  let short = name.split('/').pop();
  short = short.replace(/\.gguf$/i, '');
  short = short.replace(/-0000\d-of-\d+$/, '');
  short = short.replace(/[-_](Q\d[_A-Z\d]*|F16|F32|BF16|fp16|fp32)$/i, '');
  if (short.length > 25) {
    // Break after model size (-35B, -7B)
    const sizeMatch = short.match(/^(.+?-\d+[BbMm])/);
    if (sizeMatch) short = sizeMatch[1];
    else short = short.substring(0, 22) + '…';
  }
  return short;
}

function modelValue(name) {
  if (name == null) return '';
  return String(name).trim();
}

export function sameModelName(left, right) {
  const a = modelValue(left);
  const b = modelValue(right);
  if (!a || !b) return false;
  return a.toLowerCase() === b.toLowerCase()
    || shortModel(a).toLowerCase() === shortModel(b).toLowerCase();
}

function shortEndpointLabel(label) {
  const value = modelValue(label);
  if (!value) return '';
  return value.length > 18 ? value.slice(0, 17) + '…' : value;
}

export function modelRouteLabel(
  requestedModel,
  actualModel,
  requestedEndpointLabel = '',
  actualEndpointLabel = '',
  requestedEndpointId = '',
  actualEndpointId = '',
) {
  const requested = modelValue(requestedModel);
  const actual = modelValue(actualModel) || requested;
  const requestedRoute = modelValue(requestedEndpointId || requestedEndpointLabel);
  const actualRoute = modelValue(actualEndpointId || actualEndpointLabel);
  const routeChanged = Boolean(
    actualRoute
    && requestedRoute
    && actualRoute !== requestedRoute
  );
  if (!requested || sameModelName(requested, actual)) {
    const model = shortModel(actual || requested);
    if (!routeChanged) return model;
    const from = shortEndpointLabel(requestedEndpointLabel || 'Selected route');
    const to = shortEndpointLabel(actualEndpointLabel || actualEndpointId);
    return model + ' (' + from + ' -> ' + to + ')';
  }
  return shortModel(requested) + ' -> ' + shortModel(actual);
}

export function replyModelPair(modelName, metadata) {
  const meta = metadata || {};
  const actualFromMeta = modelValue(meta.model || meta.actual_model);
  const requestedFromMeta = modelValue(meta.requested_model || meta.selected_model);
  if (actualFromMeta || requestedFromMeta) {
    const actual = actualFromMeta || requestedFromMeta || modelValue(modelName);
    const requested = requestedFromMeta || actual;
    return {
      requestedModel: requested,
      actualModel: actual,
      requestedEndpointId: meta.requested_endpoint_id || null,
      requestedEndpointLabel: meta.requested_endpoint_label || 'Selected route',
      actualEndpointId: meta.endpoint_id || null,
      actualEndpointLabel: meta.endpoint_label || meta.requested_endpoint_label || 'Selected route',
    };
  }
  const fallback = modelValue(modelName);
  return {
    requestedModel: fallback,
    actualModel: fallback,
    requestedEndpointId: null,
    requestedEndpointLabel: 'Selected route',
    actualEndpointId: null,
    actualEndpointLabel: 'Selected route',
  };
}

/**
 * A fixed colour for a model name.
 * The hue comes from a string hash; light themes darken it through --label-shade.
 */
export function modelColor(name) {
  if (!name) return null;
  const key = name.toLowerCase();
  let hash = 0;
  for (let i = 0; i < key.length; i++) {
    hash = ((hash << 5) - hash + key.charCodeAt(i)) | 0;
  }
  const hue = ((hash % 360) + 360) % 360;
  return `color-mix(in srgb, #000 var(--label-shade, 0%), hsl(${hue}, 55%, 65%))`;
}

/** Look up model info (pricing + context) by substring match */
export function getModelInfo(modelName) {
  if (!modelName) return null;
  const key = matchModelKey(modelName, Object.keys(MODEL_INFO));
  return key ? { key, ...MODEL_INFO[key] } : null;
}

function _fmtCtx(n) {
  if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
  return Math.round(n / 1000) + 'K';
}

/** Apply model color to role element (text + dot). */
export function applyModelColor(roleEl, modelName) {
  if (!modelName) return;
  const color = modelColor(modelName);
  if (color) {
    roleEl.style.color = color;
    roleEl.style.setProperty('--model-dot', color);
  }
  const logo = providerLogo(modelName);
  const existingLogo = roleEl.querySelector('.role-provider-logo');
  if (!logo) {
    if (existingLogo) existingLogo.remove();
    roleEl.classList.remove('has-logo');
  } else if (!existingLogo) {
    const span = document.createElement('span');
    span.className = 'role-provider-logo';
    span.innerHTML = logo;
    roleEl.classList.add('has-logo');
    roleEl.prepend(span);
  }
  if (!roleEl._hasInfoClick) {
    roleEl._hasInfoClick = true;
    roleEl.style.cursor = 'pointer';
    roleEl.addEventListener('click', (e) => {
      e.stopPropagation();
      document.querySelectorAll('.ctx-popup').forEach(p => { if (typeof p._dismiss === 'function') p._dismiss(); else p.remove(); });
      const info = getModelInfo(modelName);
      const short = shortModel(modelName);
      const logoHtml = providerLogo(modelName);
      const popup = document.createElement('div');
      popup.className = 'ctx-popup';
      let html = '<div style="font-weight:600;margin-bottom:6px;color:var(--fg);display:flex;align-items:center;gap:6px;">';
      if (logoHtml) html += '<span class="role-provider-logo" style="opacity:max(0.7, var(--dim-min))">' + logoHtml + '</span>';
      html += uiModule.esc(short) + '</div>';
      html += '<div><span class="ctx-label">Model</span> ' + uiModule.esc(modelName.split('/').pop()) + '</div>';
      const _epUrl = (window.sessionModule && window.sessionModule.getCurrentEndpointUrl)
        ? window.sessionModule.getCurrentEndpointUrl() : null;
      const _provLabel = providerLabel(_epUrl);
      if (_provLabel) html += '<div><span class="ctx-label">Provider</span> ' + uiModule.esc(_provLabel) + '</div>';
      const _realCtx = window._realContextLengths && window._realContextLengths[modelName];
      if (_realCtx) {
        html += '<div><span class="ctx-label">Context</span> ' + _fmtCtx(_realCtx) + ' tokens';
        if (info && info.ctx && info.ctx !== _realCtx) html += ' <span style="opacity:max(0.35, var(--dim-min))">(spec: ' + _fmtCtx(info.ctx) + ')</span>';
        html += '</div>';
      } else if (info && info.ctx) {
        html += '<div><span class="ctx-label">Context</span> <span id="_ctx-val">' + _fmtCtx(info.ctx) + ' tokens</span></div>';
      }
      if (!_realCtx && window.sessionModule) {
        const _sid = window.sessionModule.getCurrentSessionId();
        if (_sid) {
          fetch('/api/session/' + _sid + '/context_info').then(r => r.ok ? r.json() : null).then(d => {
            if (d && d.context_length) {
              if (!window._realContextLengths) window._realContextLengths = {};
              window._realContextLengths[modelName] = d.context_length;
              const el = document.getElementById('_ctx-val');
              if (el) {
                el.innerHTML = _fmtCtx(d.context_length) + ' tokens';
                if (info && info.ctx && info.ctx !== d.context_length) {
                  el.innerHTML += ' <span style="opacity:max(0.35, var(--dim-min))">(spec: ' + _fmtCtx(info.ctx) + ')</span>';
                }
              }
            }
          }).catch(() => {});
        }
      }
      if (isCostTrackedEndpoint(_epUrl)) {
        if (info && info.input != null) html += '<div><span class="ctx-label">Input</span> $' + info.input.toFixed(2) + ' / 1M</div>';
        if (info && info.output != null) html += '<div><span class="ctx-label">Output</span> $' + info.output.toFixed(2) + ' / 1M</div>';
        if (!info) html += '<div style="color:var(--color-muted);font-size:0.85em;margin-top:4px;">No pricing data available</div>';
      }
      popup.innerHTML = html;
      document.body.appendChild(popup);
      placeNear(roleEl, popup);
      bindMenuDismiss(popup, () => popup.remove());
    });
  }
}

export function getModelCost(modelName, inputTokens, outputTokens) {
  if (!modelName) return null;
  const key = matchModelKey(modelName, Object.keys(MODEL_PRICING));
  if (!key) return null;
  const price = MODEL_PRICING[key];
  return (inputTokens * price.input + outputTokens * price.output) / 1_000_000;
}

/**
 * Is endpoint local / self-hosted (free, never billed at cloud rates)?
 * Loopback, private LAN, Tailscale CGNAT, `.local`, own host, or unknown = local.
 */
export function isLocalEndpoint(url) {
  if (!url) return true;
  let host;
  try { host = new URL(url).hostname; } catch (_e) { return true; }
  if (!host) return true;
  if (host === 'localhost' || host === '0.0.0.0' || host === 'host.docker.internal' || host.endsWith('.local')) return true;
  if (typeof window !== 'undefined' && window.location && host === window.location.hostname) return true;
  if (!host.includes('.')) return true;
  if (/^127\./.test(host)) return true;
  if (/^10\./.test(host)) return true;
  if (/^192\.168\./.test(host)) return true;
  if (/^172\.(1[6-9]|2\d|3[01])\./.test(host)) return true;
  const cg = host.match(/^100\.(\d+)\./);
  if (cg && +cg[1] >= 64 && +cg[1] <= 127) return true;
  return false;
}

function _currentEndpointUrl() {
  return (window.sessionModule && window.sessionModule.getCurrentEndpointUrl)
    ? window.sessionModule.getCurrentEndpointUrl() : null;
}

export function isCostTrackedEndpoint(url) {
  return !isLocalEndpoint(url);
}

/** Cost for current turn; null for non-billable endpoints. */
function _billableCost(model, inputTokens, outputTokens, endpointCostTracked, selectedEndpointUrl) {
  if (endpointCostTracked === false) return null;
  const selectedUrl = selectedEndpointUrl === undefined
    ? _currentEndpointUrl()
    : selectedEndpointUrl;
  if (endpointCostTracked !== true && !isCostTrackedEndpoint(selectedUrl)) {
    return null;
  }
  return getModelCost(model, inputTokens, outputTokens);
}

/** Sum cost per Agent round's route/model. */
export function _metricsBillableCost(metrics, model, inputTokens, outputTokens, selectedEndpointUrl) {
  const buckets = Array.isArray(metrics.usage_buckets) ? metrics.usage_buckets : [];
  if (!buckets.length) {
    return _billableCost(
      model,
      inputTokens,
      outputTokens,
      metrics.endpoint_cost_tracked,
      selectedEndpointUrl,
    );
  }
  let total = 0;
  let hasPricedUsage = false;
  for (const bucket of buckets) {
    if (!bucket || typeof bucket !== 'object') continue;
    const bucketCost = _billableCost(
      bucket.model || model,
      Number(bucket.input_tokens) || 0,
      Number(bucket.output_tokens) || 0,
      bucket.endpoint_cost_tracked,
      selectedEndpointUrl,
    );
    if (bucketCost === null) continue;
    total += bucketCost;
    hasPricedUsage = true;
  }
  return hasPricedUsage ? total : null;
}

export function getImageCost(model, quality, size) {
  if (!model) return null;
  const m = model.toLowerCase();
  for (const [key, quals] of Object.entries(IMAGE_PRICING)) {
    if (m.includes(key)) {
      const q = quals[(quality || 'medium').toLowerCase()] || quals['medium'];
      return q ? (q[size] || q['1024x1024'] || null) : null;
    }
  }
  return null;
}

/* ── Session cost helpers ── */
const _COST_KEY = 'ody-session-cost';
const _COST_RUNS_KEY = 'ody-session-cost-runs';
const _MAX_COST_RUNS_PER_SESSION = 256;
const _COST_LEDGER_LOCK = 'outis-session-cost-ledger';

/** Decode persisted ledger object into Map (keys never touch Object.prototype). */
function _readCostLedger(storageKey) {
  const parsed = Storage.getJSON(storageKey, {});
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return new Map();
  return new Map(Object.entries(parsed));
}

function _writeCostLedger(storageKey, ledger) {
  Storage.setJSON(storageKey, Object.fromEntries(ledger));
}

function _readCostRunLedger() {
  const sessions = _readCostLedger(_COST_RUNS_KEY);
  for (const [sid, runs] of sessions) {
    sessions.set(
      sid,
      runs && typeof runs === 'object' && !Array.isArray(runs)
        ? new Map(Object.entries(runs))
        : new Map(),
    );
  }
  return sessions;
}

function _writeCostRunLedger(sessions) {
  const serialized = new Map();
  for (const [sid, runs] of sessions) {
    serialized.set(sid, Object.fromEntries(runs));
  }
  _writeCostLedger(_COST_RUNS_KEY, serialized);
}

/** Accumulated cost for current (or given) session. */
export function getSessionCost(sessionId) {
  const sid = sessionId || (window.sessionModule && window.sessionModule.getCurrentSessionId());
  if (!sid) return 0;
  try {
    const costs = _readCostLedger(_COST_KEY);
    const runCosts = _readCostRunLedger();
    const recordedRuns = runCosts.get(sid) || new Map();
    return (costs.get(sid) || 0) + Array.from(recordedRuns.values()).reduce(
      (total, value) => total + (Number(value) || 0),
      0,
    );
  } catch (_e) { return 0; }
}

/** Reset session cost (default: current session). */
export function resetSessionCost(sessionId) {
  const sid = sessionId || (window.sessionModule && window.sessionModule.getCurrentSessionId());
  if (!sid) return;
  try {
    const costs = _readCostLedger(_COST_KEY);
    costs.delete(sid);
    _writeCostLedger(_COST_KEY, costs);
    const runCosts = _readCostRunLedger();
    runCosts.delete(sid);
    _writeCostRunLedger(runCosts);
  } catch (_e) { /* ignore */ }
  updateSessionCostUI();
}

/** Update session-cost badge in input bar. */
export function updateSessionCostUI() {
  const el = document.getElementById('session-cost-display');
  if (!el) return;
  const cost = getSessionCost();
  if (cost > 0) {
    el.textContent = '$' + (cost < 0.01 ? cost.toFixed(4) : cost < 1 ? cost.toFixed(3) : cost.toFixed(2));
    el.style.display = '';
  } else {
    el.style.display = 'none';
  }
}

/** Record metrics payload in session ledger at most once. */
export function recordSessionMetricsCost(metrics, sessionId, selectedEndpointUrl) {
  if (!metrics || typeof metrics !== 'object') return null;
  const cost = _metricsBillableCost(
    metrics,
    metrics.model || 'Unknown',
    metrics.input_tokens || 0,
    metrics.output_tokens || 0,
    selectedEndpointUrl,
  );
  if (metrics._fromHistory) return cost;
  const sid = sessionId || (
    window.sessionModule && window.sessionModule.getCurrentSessionId()
  );
  if (typeof sid !== 'string' || !sid || cost === null) return cost;
  const runId = typeof metrics._costRecordId === 'string'
    ? metrics._costRecordId.trim()
    : '';
  // Never resolve ledger entries via Object.prototype.
  if (['__proto__', 'prototype', 'constructor'].includes(sid)
      || ['__proto__', 'prototype', 'constructor'].includes(runId)) return cost;
  if ((metrics._costRecorded || metrics._costRecordPending) && !runId) return cost;
  metrics._costRecordPending = true;
  const writeCost = () => {
    if (runId) {
      try {
        const runCosts = _readCostRunLedger();
        const sessionRuns = runCosts.get(sid) || new Map();
        sessionRuns.set(runId, cost);
        const entries = Array.from(sessionRuns.entries());
        if (entries.length > _MAX_COST_RUNS_PER_SESSION) {
          const overflow = entries.slice(0, entries.length - _MAX_COST_RUNS_PER_SESSION);
          const costs = _readCostLedger(_COST_KEY);
          costs.set(
            sid,
            (costs.get(sid) || 0) + overflow.reduce(
              (total, entry) => total + (Number(entry[1]) || 0),
              0,
            ),
          );
          overflow.forEach(([oldRunId]) => sessionRuns.delete(oldRunId));
          _writeCostLedger(_COST_KEY, costs);
        }
        runCosts.set(sid, sessionRuns);
        _writeCostRunLedger(runCosts);
      } catch (_e) { /* ignore */ }
    } else {
      try {
        const costs = _readCostLedger(_COST_KEY);
        costs.set(sid, (costs.get(sid) || 0) + cost);
        _writeCostLedger(_COST_KEY, costs);
      } catch (_e) { /* ignore */ }
    }
    metrics._costRecorded = true;
    metrics._costRecordPending = false;
    const currentSid = window.sessionModule && window.sessionModule.getCurrentSessionId();
    if (currentSid === sid) updateSessionCostUI();
  };

  let writeStarted = false;
  const guardedWrite = () => {
    writeStarted = true;
    writeCost();
  };
  try {
    if (
      typeof navigator !== 'undefined'
      && navigator.locks
      && typeof navigator.locks.request === 'function'
    ) {
      const pendingWrite = navigator.locks.request(_COST_LEDGER_LOCK, guardedWrite);
      if (pendingWrite && typeof pendingWrite.catch === 'function') {
        pendingWrite.catch(() => {
          if (!writeStarted) guardedWrite();
        });
      }
    } else {
      guardedWrite();
    }
  } catch (_e) {
    if (!writeStarted) guardedWrite();
  }
  return cost;
}
