import { buildToolWindow, toolWindowFor } from '../ui/window/shell.js';
import { isWindowShown, raise as raiseWindow } from '../ui/window/toolWindowZOrder.js';
import { icon } from '../ui/widgets/icons.js';
import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { emptyHtml, errorHtml, loadingHtml, errorText } from '../ui/widgets/panelStates.js';
import { enhanceTabStrip } from '../ui/widgets/libraryChrome.js';
import { esc as _esc } from '../ui/widgets/escape.js';
import { apiJson } from '../ui/boot/http.js';
import { fmtDateTime } from '../ui/widgets/fmtTime.js';
import { clamp } from '../ui/widgets/placement.js';
import Storage from '../ui/boot/storage.js';
import { badgeHtml, chipHtml, mount as mountChips, update as updateChip } from '../ui/widgets/statusChip.js';

const ROOT_ID = 'set-model-settings';
const MODAL_ID = 'model-settings-modal';
const CLOSE_ID = 'model-settings-close';
const ICON = icon('cpu', { size: 14 });
const WINDOW_BODY = `<div class="ms-window-body">
    <div class="admin-toggle-sub ms-intro">A host's Server tab holds what is one for the whole server: its models and their state, idle timers, chat caches. Each model's tab holds that model's own settings. Hosts and APIs are added in <a href="#" data-ms-act="hosts">Settings &gt; Hosts</a>.</div>
    <details class="fold ms-shown-fold" data-ms-shown-fold><summary class="ms-shown-summary">Shown in pickers <span class="admin-toggle-sub">turn models on or off</span></summary>
      <div id="adm-epList-models">${loadingHtml('Loading…')}</div>
    </details>
    <div class="ms-page" id="${ROOT_ID}"><div class="ms-nav"></div><div class="ms-body" role="tabpanel" aria-label="Models"></div></div>
  </div>`;
const POLL_BUSY_MS = 2000;
const POLL_IDLE_MS = 15000;
const RESTART_HINT_S = 60;
const LOAD_WAIT_S = 900;
const RESTART_SECONDS_KEY = 'outis-model-restart-seconds';
const PATCH_PX = 32;
const FAVORITES_KEY = 'outis-model-favorites';
const REASONING_LEVELS = ['low', 'medium', 'high', 'xhigh', 'max', 'ultra'];
const TOOL_MODES = [['', 'Auto'], ['full', 'Regular tools'], ['compact', 'Outis compact'], ['none', 'Tools off']];
const AUTO_ON_OFF = [['auto', 'Auto'], ['on', 'On'], ['off', 'Off']];
const KEEP_THINKING_HELP_NINFER = 'On: earlier turns keep their thinking, the next turn reuses the cache, and the context fills sooner. Off: the template drops earlier thinking, so each new turn reprocesses the previous turn from its first thinking block; this saves context';
const KEEP_THINKING_HELP_OTHER = 'On: earlier turns and steps keep their thinking, the next turn reuses the cache, and the context fills sooner. Off: thinking is never sent back, not even between steps of a turn; this saves context';

const FIELDS = [
  ['max_context', 'Context window (tokens)', 'context', 'per request; the requests share the KV pool'],
  ['concurrency', 'Concurrent requests', 'int', 'requests served at once; Outis sends this many at once too'],
];
const ROUTER_FIELDS = [
  ['sleep_idle_seconds', 'Sleep after idle (s)', 'int', '0 = never; the next request wakes it in about 2 s', 'A sleeping model gives its GPU memory back and keeps its place; the next request wakes it in about 2 s.'],
  ['unload_idle_seconds', 'Unload after idle (s)', 'int', '0 = never; the next request loads it again', 'Unloads a loaded or sleeping model and frees its pinned host cache. First value 900.'],
  ['idle_stop_minutes', 'Stop after idle (min)', 'int', 'stops the whole server; starting again takes minutes', 'Pinned host RAM is freed too; the next request starts the server again.'],
  ['models_max', 'Models loaded at once', 'int', 'a request for another model swaps the least recently used one out'],
  ['cuda_sync', 'CUDA wait mode', 'enum', 'default = CUDA decides; blocking frees about one CPU core with decode speed unchanged', 'How the engine waits for the GPU (NINFER_CUDA_SYNC). spin answers fastest but keeps a CPU core busy; blocking sleeps until the GPU is done; yield is in between. Compare with a bench before keeping one.'],
  ['host_ram_reserve_mib', 'Host RAM kept free (MiB)', 'int', 'RAM the pinned check leaves for the system; compared with the measured available RAM', 'Each start pins host RAM (host cache, experts in host RAM, streamed KV). The check refuses a start whose pins exceed the RAM available now less this. First value 4096; lower it to plan to the edge, raise it for a busy desktop.'],
  ['engine_arch', 'Engine build', 'enum', 'build = the image\'s own (sm_89); another needs it built into the image', 'Which compiled engine runs: build (the default), 86 or 89. A second build needs EXTRA_ARCHS on the GPU machine and a rebuild; the start fails without it.'],
];
const ROUTER_KEYS = ROUTER_FIELDS.map(f => f[0]);
const ADV_FIELDS = [
  ['kv_dtype', 'KV cache mode', 'enum', 'smaller modes hold more context'],
  ['kv_capacity', 'KV pool (tokens)', 'int', '0 = auto: the GPU memory left after the weights, less the headroom, becomes the pool'],
  ['kv_headroom_mib', 'KV headroom (MiB)', 'int', 'GPU memory an auto pool leaves free; raise it when the desktop uses the GPU'],
  ['spec', 'Speculative decoding', 'enum', 'auto = the engine decides; a draft mode needs its part in the model file'],
  ['draft_tokens', 'Draft tokens', 'int', 'speculative tokens per step'],
  ['adaptive_mtp', 'Adaptive draft width', 'bool', 'each round picks its width from the measured acceptance'],
  ['prefill_chunk', 'Prefill chunk', 'int', 'tokens per prefill step'],
  ['prefill_cublas', 'Fast prefill (cuBLAS)', 'bool', 'faster prompt reading for a small quality cost; pair with a larger chunk'],
  ['vision_residency', 'Vision tower', 'enum', 'auto = the engine picks (on demand beside experts in host RAM or on disk, else resident); overlay = in pinned RAM with GPU memory borrowed per image; resident = always on the GPU'],
  ['rope_yarn', 'Past the native window (YaRN)', 'bool', 'context up to 4 x the native window'],
  ['gdn_state_fp16', 'Half-size state copies', 'bool', 'halves each state copy for a small quality cost'],
  ['embedding_table', 'Embedding table', 'embedding', 'Host RAM frees the whole table from the GPU with output unchanged; Q4 frees about half', 'GPU (Q4): about 640 MiB less VRAM, a tiny quality change. GPU (full): the table as stored. Host RAM: the whole table (about 1.3 GiB on Qwen, 470 MiB on Inkling) moves to pinned RAM on the GPU machine and is read over PCIe; output stays bit-identical and speed should not change. Q4 and Host RAM cannot be combined.'],
  ['lm_head_q6', 'Smaller output head (Q6)', 'bool', 'frees about 340 MiB of weights for a tiny quality cost; DFlash2 ignores it'],
  ['lm_head_draft', 'Draft head', 'bool', 'drafts through the file\'s small proposal head (faster drafts, about 340 MiB); off = the full head'],
  ['fast_prefill_kernel', 'Fast prompt attention', 'bool', 'reads prompts faster for a small quality cost'],
  ['cuda_graph_allowance_mib', 'CUDA graph room (MiB)', 'int', '0 = auto: what the last start of these settings measured, plus a little; else the engine\'s own figure'],
  ['kv_lease_growth', 'Grow KV per reply', 'bool', 'a reply leases KV as it grows instead of reserving its whole length up front; the prompt cache keeps more', 'KV is leased for the prompt plus a 4096-token output window and grown each round. Parallel long turns keep more cached prompts. A long reply that cannot grow evicts older cached prompts. No VRAM or quality change.'],
  ['sampled_mtp_drafts', 'Sampled MTP drafts', 'bool', 'only with Speculative decoding mtp: drafts follow the request\'s sampling, so more of them are kept at temperature above 0', 'At temperature above 0 each MTP draft is sampled from the drafter\'s top 16 candidates and verified by exact rejection, so output keeps the model\'s own distribution. Greedy requests are unchanged. About 80 KiB more buffers, no other memory change. On by default for Qwen: measured on an RTX 4090 at temperature 1 (the 2026-11-25 engine), 4% faster replies and 9% more drafts kept. After an engine update the GPU test checks it first; turn it off here if that test fails.'],
  ['dflash2_drafter_q4', 'DFlash2 drafter Q4', 'bool', 'only with Speculative decoding dflash2: the drafter loads at Q4, about 0.9 GiB less weights; output unchanged', 'Lossless: the model verifies every draft, so output keeps its own distribution; only how many drafts are kept can move. Frees about 0.9 GiB of weights for more context. Measured on an RTX 4090: same speed and acceptance as the full drafter, and DFlash2 itself was no faster than MTP 3 while holding less context.'],
  ['expert_residency', 'Experts', 'enum', 'GPU = every routed expert on the GPU; Host RAM = in pinned host RAM, the GPU caches the most used; Disk = read from the model file, no pinned RAM, the GPU caches the most used', 'Host RAM frees about 16.6 GiB of GPU memory on Qwen4-35B-A3B, so the vision tower and long contexts fit beside the desktop; decode is about 15% slower (upstream RTX 4090: 237 against 277 tok/s at 65k with MTP). Pins about 16.6 GiB of host RAM while the model is loaded. With GPU cache 0 the engine sizes the cache itself from what is left. Output is unchanged.'],
  ['expert_cache_mib', 'Experts in host RAM: GPU cache (MiB)', 'int', '0 = all experts on the GPU, or with Experts place host the automatic cache; else they live in pinned host RAM and this much of the most used stays on the GPU', 'Frees most of the weights for context: on Inkling 2 an 8192 MiB cache measured about 490k tokens at 0.9x decode, 4096 MiB about 700k at 0.65x (the GPU\'s own context: about 280k). Pins about 15 GiB of host RAM while the model is loaded. Output is unchanged.'],
  ['expert_cache_warm_margin_mib', 'GPU kept free (MiB)', 'int', 'GPU memory the automatic expert cache leaves free once warm, for the desktop and kernels (engine default 384); automatic cache only', 'With experts in host RAM the automatic cache takes everything free after startup but this margin, for kernels requests still load and for the desktop. A desktop that grows (browser, compositor, video) needs more: 1024 to 1536. Smaller holds more experts. Output is unchanged.'],
  ['expert_cache_start_margin_mib', 'Expert cache: start margin (MiB)', 'int', 'GPU memory the cache leaves free while it first sizes, before the warm-up (engine default 1536)', 'The cache first takes half of what is free less this margin; the warm-up then completes it, so the margin only matters while the server starts. A fixed cache size stays below free memory less this. Output is unchanged.'],
  ['expert_miss_staging_mib', 'Expert miss staging (MiB)', 'int', 'GPU staging for experts the cache lacks, taken from the cache (engine default 128)', 'Missing experts are copied into this staging while the cached ones run. Each half holds at least two of the largest expert whatever the figure. Output is unchanged.'],
  ['expert_profile', 'Expert routing profile', 'enum', 'off = the cache starts unseeded; record = this run writes one; use = later loads seed the cache from it', 'Qwen4-35B-A3B has no built-in expert profile, so its cache fills from the first replies after each load. Record once (the file grows at request boundaries), then use: the first prompts after a load start with the most routed experts cached. A new download of the model needs a new recording.'],
  ['expert_prefill_buffers', 'Expert prefill buffers', 'enum', 'GPU buffers for a long prompt\'s uncached experts; auto = 2 with the automatic cache (held as cache slots between prompts), else 1', 'With 2 the next layer\'s experts copy while this layer computes: faster long prompts. Between prompts the automatic cache lends them out as expert slots. Output is unchanged.'],
  ['expert_span_share', 'Prompt span share (1/N)', 'int', 'one request: a long prompt\'s span runs to 16 chunks while its further chunks fit 1/N of the GPU memory free at start (engine default 24)', 'Longer spans move a layer\'s uncached experts across the bus fewer times in a long prompt. Lower N = more memory for the span (lent to the expert cache between prompts). Output is unchanged.'],
  ['expert_group_share', 'Span group workspace share (1/N)', 'int', 'experts in host RAM: a span\'s wide expert call groups the whole span while its workspace fits 1/N of that memory (engine default 4)', 'Wider calls run faster prefill; the workspace is lent to the expert cache between prompts. Output is unchanged.'],
  ['expert_group_tokens', 'Span group tokens', 'int', '... else a group holds this many tokens (engine default 6144)'],
  ['expert_device_span_reserve_mib', 'Device experts: span reserve (MiB)', 'int', 'experts on the GPU: memory a prompt span leaves free; 0 = the engine\'s (the larger of 1024 and a quarter of what is free)'],
  ['head_gather_mib', 'Head gather (MiB)', 'int', 'several GPUs (tensor parallelism) only: the output head gather\'s size (engine default 16)'],
  ['host_cache_pin_reserve_mib', 'Context cache pinned at start (MiB)', 'int', 'host RAM inside the host cache pinned at start for the next stored prompt; 0 = the engine\'s (two images of a whole context, within a quarter of the cache)'],
  ['ngram_ram_mib', 'N-gram hot rows RAM (MiB)', 'int', 'with N-gram table rows ram-hot: RAM for the most used rows (engine default 4096)', 'More RAM holds more of the n-gram table, fewer reads from disk. Pinned host RAM, counted in the pinned check.'],
  ['kv_resident', 'KV kept on the GPU (tokens)', 'enum', 'auto = 32k a request with experts in host RAM; past it the KV streams from pinned host RAM', 'Each request keeps this many positions of its sparse-attention KV on the GPU and its whole KV in pinned host RAM, so the context window is bound by host RAM, not the GPU (INT8: about 11.6 KiB a token a request). all = every position on the GPU (only short windows fit). Output is unchanged.'],
  ['ngram_residency', 'N-gram table', 'enum', 'Disk = read from the file (page cache); RAM = the whole table in RAM (about 10.7 GiB); RAM, hot rows = the most used rows in RAM (4 GiB)', 'Qwen4 reads 16 rows of its n-gram table a token. Holding the table in RAM drafted about 2.5% faster upstream and takes 10.7 GiB more host RAM, which then no longer fits beside a sleeping Qwen3.8 on a 60 GiB machine. Output is unchanged.'],
  ['prefill_split_workspace_mib', 'Prefill split workspace (MiB)', 'int', '0 = engine default (64); more speeds up short final prefill chunks at the cost of KV', 'Budget for splitting prompt attention across idle GPU cores. Each extra 64 MiB costs about 3.5k tokens of context. Gains show mostly with a larger prefill chunk; output is unchanged apart from summation order.'],
  ['gdn_value_tile', 'GDN prefill tile', 'enum', 'auto = the engine\'s choice; occupancy or 16 may read prompts faster, output unchanged', 'Width of the recurrent-layer prefill tile. occupancy picks the tile that fills the most GPU cores. The setting is server-wide: when served models ask for different tiles, the engine default is used. Compare with a bench before keeping one.'],
  ['cache_mode', 'Prompt cache', 'enum', 'how chats\' prompt caches are kept', 'hybrid: shared prompt blocks, kept across restarts; catalog: one cache slot per chat; own: the model family\'s cache.'],
  ['host_cache_mib', 'Host cache (MiB)', 'int', 'pinned RAM on the GPU machine for cached prompts; locked while the server runs'],
  ['prefix_cache_persist', 'Keep the cache across restarts', 'bool', 'written at a clean stop, read back at the next start'],
  ['device_snapshot_slots', 'GPU state snapshots', 'int', '0 = engine default (one per request lane + 2)'],
  ['device_state_slots', 'GPU state copies', 'int', '0 = one per request lane'],
  ['max_private_continuations', 'Kept chat cache slots', 'int', 'chats whose cache the server keeps between replies; at least Concurrent requests'],
  ['max_shared_prefixes', 'Shared prompt caches', 'int', 'common prompt starts (system prompt and tools) reused across chats'],
  ['host_kv_mib', 'Host KV memory (MiB)', 'int', "pinned RAM on the GPU machine where a parked chat's cache waits instead of being dropped"],
  ['host_state_slots', 'RAM state copies', 'int', 'pinned; a kept chat needs 2 to 4'],
  ['structured_output', 'Structured output', 'bool', 'a request that asks for a JSON schema gets one; others run as before'],
  ['thinking_budget', 'Default thinking budget (tokens)', 'int', '0 = none; Outis sends its own budget per request'],
  ['default_max_tokens', 'Default reply length (tokens)', 'int', "0 = the engine's own; Outis sends its own max tokens"],
];
const FAMILY_MAIN_KEYS = {
  qwen4_exp: ['expert_residency', 'kv_dtype', 'ngram_residency', 'expert_cache_warm_margin_mib'],
  inkling2: ['kv_dtype', 'spec', 'draft_tokens', 'expert_cache_mib'],
  qwen35: ['kv_dtype', 'spec', 'draft_tokens'],
  '': ['kv_dtype', 'spec'],
};
const FIELD_FOLDS = [
  ['speed', 'Speed', 'drafts and prompt reading', ['spec', 'draft_tokens', 'adaptive_mtp', 'sampled_mtp_drafts',
    'dflash2_drafter_q4', 'lm_head_draft', 'prefill_chunk', 'prefill_cublas', 'fast_prefill_kernel',
    'prefill_split_workspace_mib', 'gdn_value_tile', 'expert_profile', 'expert_prefill_buffers']],
  ['gpu', 'GPU memory', 'what sits on the GPU', ['kv_dtype', 'kv_capacity', 'kv_headroom_mib', 'kv_resident',
    'kv_lease_growth', 'rope_yarn', 'expert_residency', 'expert_cache_mib', 'vision_residency', 'embedding_table',
    'lm_head_q6', 'gdn_state_fp16', 'cuda_graph_allowance_mib', 'device_snapshot_slots', 'device_state_slots']],
  ['ram', 'Host RAM', 'pinned RAM on the GPU machine', ['cache_mode', 'host_cache_mib', 'prefix_cache_persist',
    'host_kv_mib', 'host_state_slots', 'ngram_residency', 'ngram_ram_mib']],
  ['margins', 'Engine margins and fixed sizes', "engine defaults; the room estimate shows each as a line",
    ['expert_cache_warm_margin_mib', 'expert_cache_start_margin_mib', 'expert_miss_staging_mib', 'expert_span_share',
      'expert_group_share', 'expert_group_tokens', 'expert_device_span_reserve_mib', 'head_gather_mib',
      'host_cache_pin_reserve_mib']],
  ['requests', 'Requests', 'per-request defaults and kept caches', ['structured_output', 'thinking_budget',
    'default_max_tokens', 'max_private_continuations', 'max_shared_prefixes']],
];
// a fresh profile's values: the setup script's first profile, only keys no family's "defaults" override (the
// control view sends neither); a key not here never counts as set
const FIELD_DEFAULTS = {
  kv_capacity: 0, cuda_graph_allowance_mib: 0, prefill_split_workspace_mib: 0, device_snapshot_slots: 1,
  device_state_slots: 1, default_max_tokens: 16384, structured_output: true, rope_yarn: false, adaptive_mtp: false,
  prefill_cublas: false, dflash2_drafter_q4: false, lm_head_draft: true, prefix_cache_persist: true,
  max_private_continuations: 16, max_shared_prefixes: 8, host_kv_mib: 16384, host_state_slots: 64,
  gdn_value_tile: 'auto', expert_prefill_buffers: 'auto', expert_profile: 'off',
  expert_cache_start_margin_mib: 1536, expert_cache_warm_margin_mib: 384, expert_miss_staging_mib: 128,
  expert_span_share: 24, expert_group_share: 4, expert_group_tokens: 6144, expert_device_span_reserve_mib: 0,
  head_gather_mib: 16, host_cache_pin_reserve_mib: 0, ngram_ram_mib: 4096,
};
const VALUE_LABELS = {
  expert_residency: { device: 'GPU', host: 'Host RAM', disk: 'Disk' },
  ngram_residency: { disk: 'Disk', ram: 'RAM', 'ram-hot': 'RAM, hot rows' },
};

/** A model tab's layout for ``family``: main keys (FIELDS + the family's levers), then folds of the rest;
 * each ADV_FIELDS key once. */
export function fieldLayout(family) {
  const levers = FAMILY_MAIN_KEYS[family] || FAMILY_MAIN_KEYS[''];
  const main = [...FIELDS.map(f => f[0]), ...levers];
  const folds = FIELD_FOLDS.map(([id, label, note, keys]) => ({ id, label, note, keys: keys.filter(k => !levers.includes(k)) }));
  return { main, folds };
}

// mirrors src/constants.py MODEL_HOST_STATE_LABELS (the server's words win: `usage.model_states`)
const STATE_WORDS = { loaded: 'Loaded', sleeping: 'Asleep', loading: 'Loading…', unloading: 'Unloading…', unloaded: 'Not loaded',
  missing: 'File missing', failed: 'Failed', unservable: 'Cannot be served', stopped: 'Not loaded', starting: 'Starting…',
  sleeping_now: 'Going to sleep…' };
const STATE_CHIP = { loaded: 'running', sleeping: 'waiting', unloaded: 'stopped', stopped: 'stopped', missing: 'failed',
  failed: 'failed', unservable: 'failed' };
const BUSY_STATES = new Set(['loading', 'unloading', 'starting', 'sleeping_now']);
const IMAGE_LABEL = 'Largest image (tokens)';
const FIELD_DEF = Object.fromEntries([...FIELDS, ...ADV_FIELDS].map(f => [f[0], f]));

let _win = null;
let _body = null;
let _nav = null;
let _eps = [];
let _rows = {};
let _hosts = [];
let _roles = {};
let _usage = {};
let _samplingOpen = false;
let _group = '';
let _model = '';
let _want = null;
let _hostId = '';
let _view = null;
let _draft = null;
let _fit = null;
let _busy = '';
let _fieldErr = null;
let _recheck = null;
let _restartSent = false;
let _restartAt = 0;
let _restartSeen = false;
let _pending = {};
let _seen = {};
let _editing = null;
let _viewSeq = 0;
let _loaded = false;
let _loadSeq = 0;
let _saved = null;
let _savedSeq = 0;

const _api = (path = '') => `/api/model-hosts/${encodeURIComponent(_hostId)}/profile${path}`;
const _k = (n) => (n == null ? '?' : `${Math.round(n / 1000)}k`);
const _mib = (n) => (n == null ? '?' : `${Number(n).toLocaleString()} MiB`);
const _tok = (n) => (n && n % 1024 === 0 ? `${n / 1024}k` : Number(n || 0).toLocaleString());

export function imagePixels(tokens) {
  const side = Math.round(Math.sqrt(Math.max(0, tokens || 0)) * PATCH_PX);
  return `≈ ${side}×${side} px`;
}

/** Form keys differing from next-start profile. */
export function changedKeys(draft, profile) {
  return Object.keys(draft || {}).filter(k => (profile || {})[k] !== draft[k]);
}

function _changes() {
  const out = {};
  for (const k of changedKeys(_draft, _view?.profile)) out[k] = _draft[k];
  if (_view && _draft && _draft.model && _draft.model !== _view._serverModel && Object.keys(out).length) out.model = _draft.model;
  return out;
}

/** Router (NInfer-all): the form's base profile for model ``key``: the router keys of the profile plus
 * that model's own settings (models[].settings); the profile itself for the profile's model. */
export function formBase(view, key) {
  const prof = view?.profile || {};
  if (!key || key === prof.model) return { ...prof };
  const row = (view?.models || []).find(m => (m.key || m.id) === key);
  const router = Object.fromEntries(ROUTER_KEYS.filter(k => k in prof).map(k => [k, prof[k]]));
  return { ...(row?.settings || {}), ...router, model: key };
}

/** Form rules for model ``key``: the view's limits; for another model its family's choices and window. */
export function formLimits(view, key) {
  const lim = { ...(view?.limits || {}) };
  const prof = view?.profile || {};
  if (!key || key === prof.model) {
    const own = (view?.models || []).find(m => (m.key || m.id) === prof.model);
    return { ...lim, ...(own?.limits || {}) };
  }
  const row = (view?.models || []).find(m => (m.key || m.id) === key);
  if (!row) return lim;
  if (row.kv_dtypes?.length) lim.kv_dtype = { values: row.kv_dtypes };
  if (row.spec?.length) lim.spec = { values: row.spec };
  if (row.cache_modes?.length) lim.cache_mode = { values: row.cache_modes };
  Object.assign(lim, row.limits || {});
  if (row.native_context && lim.max_context) {
    const yarn = (row.settings || {}).rope_yarn;
    lim.max_context = { ...lim.max_context, max: row.native_context * (yarn ? 4 : 1) };
  }
  return lim;
}

const _key = (m) => m?.key || m?.id || '';

/** The profile's (startup) model of a view. */
export function startupModel(v) {
  return v?.profile?.model || v?._serverProfile?.model || v?.model?.key || v?.model?.id || '';
}

/** Catalogue rows of a view; a view without `models` (one model) gets one row from `model` + the run state. */
export function catalogue(v) {
  if ((v?.models || []).length) return v.models;
  const key = startupModel(v);
  if (!key) return [];
  return [{ key, id: key, native_context: v.model?.native_context, present: v.model?.present,
    state: v.running ? 'loaded' : null, settings: v._serverProfile || v.profile, presets: v.presets || [] }];
}

/** Which models make room when ``key`` loads ("Qwen goes to sleep first"); '' when there is room. */
export function swapText(v, key, name = (k) => k) {
  const r = v?.router || {};
  const loaded = (r.loaded || []).filter(k => k !== key);
  const max = Number((v?._serverProfile || v?.profile || {}).models_max || r.models_max || 1);
  if (!loaded.length || loaded.length < max) return '';
  const out = loaded[loaded.length - 1];
  const row = catalogue(v).find(m => _key(m) === out);
  return `${name(out)} ${row?.suspend ? 'goes to sleep first' : 'unloads first'}`;
}

/**
 * One state per model from the server's view (+ a click not answered yet): {state, label, detail, bad, busy, since}.
 * state: loaded | sleeping | loading | unloading | unloaded | stopped | starting | sleeping_now | missing | failed | unservable.
 */
export function modelState(m, v, pending = null, { words = STATE_WORDS, hint = '', name = (k) => k } = {}) {
  const key = _key(m);
  const w = (s) => words[s] || STATE_WORDS[s] || s;
  const out = (state, detail = '', extra = {}) => ({ state, label: w(state), detail, bad: ['missing', 'failed', 'unservable'].includes(state), busy: BUSY_STATES.has(state), ...extra });
  if (m?.present === false) return out('missing', hint ? hint.replace('{key}', key) : '');
  if (m?.servable === false) return out('unservable', m.problem || '');
  const ph = v?.phase?.phase;
  const r = v?.router || {};
  const st = m?.state || null;
  const others = (r.unloading || []).filter(k => k !== key);
  if (st === 'loading') {
    return out('loading', others.length ? `${others.map(name).join(', ')} unloading first` : (pending?.swap || 'loading the model'));
  }
  if (st === 'unloading') return out('unloading', 'writing its cache file');
  if (pending) {
    if (pending.action === 'sleep') return out('sleeping_now');
    if (pending.action === 'unload') return out('unloading');
    if (!v?.running || ph === 'starting' || ph === 'restoring') return out('starting', 'starting the server first');
    return out('loading', pending.swap || (pending.action === 'wake' ? 'waking it' : 'loading the model'));
  }
  // won't load with its settings (the engine's own numbers or the estimate): said before a load fails
  const warn = m?.load_warning ? { bad: true, warning: m.load_warning } : {};
  if (m?.failed) return out('failed', m.load_warning || m.error || 'the last load failed', warn);
  if ((ph === 'starting' || ph === 'restoring') && key === startupModel(v)) return out('starting', 'the server is starting');
  if (!v?.running || !st) return out('stopped', m?.load_warning || 'server stopped; Load starts it', warn);
  if (st === 'loaded') return out('loaded');
  if (st === 'sleeping') return out('sleeping', 'the next request wakes it in about 2 s');
  return out('unloaded', m?.load_warning || '', warn);
}

/** Server state reached for a click (or it failed / gave up): the pending entry can go. */
export function pendingDone(p, m, now = Date.now(), waitS = LOAD_WAIT_S) {
  if (!p) return true;
  const st = m?.state || null;
  if (st === 'loading' || st === 'unloading') { p.sawBusy = true; return false; }
  if (now - p.at > waitS * 1000) return true;
  if (p.action === 'load' || p.action === 'wake') {
    if (st === 'loaded') return true;
    if (m?.failed && (p.sawBusy || (m.error || '') !== (p.error0 || ''))) return true;
    return p.sawBusy && st !== 'loaded';
  }
  if (p.action === 'sleep') return st === 'sleeping' || (p.sawBusy && st !== 'loaded');
  if (p.action === 'unload') return st === 'unloaded' || st == null;
  return true;
}

/** Actions valid in a state: [{act, label, title}]. */
export function modelActions(m, st, v) {
  if (!(v?.models || []).length) return [];
  if (st.busy || ['missing', 'unservable'].includes(st.state)) return [];
  const out = [];
  const key = _key(m);
  if (st.state === 'sleeping') out.push({ act: 'wake', label: 'Wake', title: 'Wake it now (about 2 s)' });
  else if (st.state !== 'loaded') out.push({ act: 'load', label: st.state === 'failed' ? 'Load again' : 'Load', title: v?.running ? 'Load it now; a request for it would load it too' : 'Starts the server first, then loads it' });
  if (st.state === 'loaded' && m.suspend) out.push({ act: 'sleep', label: 'Sleep', title: 'Give its GPU memory back now; the next request wakes it in about 2 s' });
  if (st.state === 'loaded' || st.state === 'sleeping') out.push({ act: 'unload', label: 'Unload', title: 'Free its GPU memory and host cache (its cache file is written first)' });
  if (key && startPin(v) === key) out.push({ act: 'unpin', label: 'Start with last used', title: 'A start loads the model that served last again' });
  else if (key) out.push({ act: 'pin', label: 'Always start with this', title: 'Every start loads this model, whichever served last' });
  return out;
}

/** The startup setting: a pinned catalogue key, or 'last_used' (control view `startup`). */
export function startPin(v) {
  return v?.startup?.setting || v?.profile?.startup_model || 'last_used';
}

/** "Starts with: last used (Inkling 2 Mini)" / "Starts with: Qwen 3.8 (always)". */
export function startupText(v, name = (k) => k) {
  const pin = startPin(v);
  if (pin !== 'last_used') return `Starts with: ${name(pin)} (always)`;
  const next = v?.startup?.last_used?.model || v?.startup?.next;
  return `Starts with: last used${next ? ` (${name(next)})` : ''}`;
}

/** Model row shown in the picker (pinned list on pin-only APIs, else not hidden). */
export function isShown(row) {
  return row?.picker_requires_pinning ? !!row.is_pinned : !row?.is_hidden;
}

/**
 * Tab groups: [{ep, host, models: [row]}], hosts first, then APIs. A host is listed even with no shown
 * model (its Server tab); an API only with a shown model (or the asked-for model, even hidden).
 */
export function modelGroups(eps, rowsByEp, hostIds, want = null) {
  const groups = [];
  const hosts = hostIds || new Set();
  for (const ep of eps || []) {
    if (!ep || !ep.is_enabled) continue;
    const rows = (rowsByEp || {})[ep.id] || [];
    const models = rows.filter(r => isShown(r)
      || (want && want.model === r.id && (!want.endpoint || want.endpoint === ep.id)));
    const host = hosts.has(ep.id);
    if (models.length || host) groups.push({ ep, host, models });
  }
  return groups.sort((a, b) => Number(b.host) - Number(a.host));
}

/** Roles that use model on endpoint: [{role, label, fallback}]. */
export function rolesFor(roles, epId, model) {
  const out = [];
  for (const [role, chain] of Object.entries(roles || {})) {
    const c = chain?.configured;
    const label = chain?.label || role;
    const l = chain?.loaded;
    if (c && c.endpoint_id === epId && c.model === model) out.push({ role, label, fallback: false });
    else if (l?.usable && l.endpoint_id === epId && l.model === model) out.push({ role, label, follows: true });
    else if ((chain?.fallbacks || []).some(f => f.endpoint_id === epId && f.model === model)) out.push({ role, label, fallback: true });
  }
  return out;
}

/** Host whose NInfer profile this page edits (a control port); context and image size live there. */
export function hasProfile(host) { return Number((host?.options || {}).control_port) > 0; }

/** NInfer host: its cache pool is the server's window (src/models/kv_admission.py `pool_tokens`). */
export function isNinfer(host) {
  return hasProfile(host) || (host?.status?.runtime || host?.options?.runtime) === 'ninfer';
}

export function isModelSettingsOpen() { return isWindowShown(document.getElementById(MODAL_ID)); }

function _buildWindow() {
  document.getElementById(MODAL_ID)?.remove();
  const win = buildToolWindow({
    id: MODAL_ID, title: 'Models', icon: ICON, closeId: CLOSE_ID,
    contentClass: 'todos-modal-content model-settings-content', gear: 'hosts', gearLabel: 'Hosts',
    body: WINDOW_BODY,
    onClose: () => closeModelSettings(),
    onClosed: () => { if (_win === win) _win = null; },
  });
  _win = win;
  const root = win.modal.querySelector(`#${ROOT_ID}`);
  _nav = root.querySelector('.ms-nav');
  _body = root.querySelector('.ms-body');
  _body.addEventListener('input', _onInput);
  _body.addEventListener('change', _onInput);
  _body.addEventListener('click', _onClick);
  _body.addEventListener('toggle', _onFoldToggle, true);
  _nav.addEventListener('click', _onNav);
  win.modal.querySelector('.ms-window-body').addEventListener('click', (e) => {
    if (e.target.closest('[data-ms-act="hosts"]')) { e.preventDefault(); _openHosts(); }
  });
  import('../settings/admin.js?v=20261027b9').then(m => m.loadEndpointLists?.()).catch(() => {});
}

/**
 * Open the Models window at ``model`` (+ ``endpoint``); ``host`` alone or ``server`` picks that host's Server tab;
 * ``current``: the model loaded on that model's host (else that model; no model: the first host's loaded one, else
 * its Server tab). Deep link #open=model_settings&model=<id>[&endpoint=<id>], every "Model settings" button.
 */
export async function openModelSettings({ model = '', endpoint = '', host = '', server = false, anyModel = false, current = false } = {}) {
  _want = { model: model || '', endpoint: endpoint || host || '', server: !!server || (!!host && !model), anyModel: !!anyModel && !model, current: !!current };
  const existing = document.getElementById(MODAL_ID);
  if (_win && _win.isOpen() && existing) {
    existing.classList.remove('hidden');
    raiseWindow(existing);
    if (_loaded) _render(); else _load();
    return;
  }
  _buildWindow();
  await _load();
}

export function closeModelSettings() {
  clearTimeout(_recheck);
  _recheck = null;
  _body = null;
  _nav = null;
  const h = toolWindowFor(MODAL_ID);
  if (h) h.close(); else document.getElementById(MODAL_ID)?.remove();
}

/** Launcher (stripe icon, Windows menu): toggles; opens at the chat's model. */
export function toggleModelSettings() {
  const el = document.getElementById(MODAL_ID);
  if (isModelSettingsOpen()) closeModelSettings();
  else if (_win && _win.isOpen() && el) { el.classList.remove('hidden'); raiseWindow(el); }
  else openModelSettingsForChat();
}

/** Current chat's model ({model, endpoint}); the new-chat pick when no chat is open; null when none. */
export function chatModelTarget(sm = window.sessionModule) {
  try {
    const sid = sm?.getCurrentSessionId?.();
    const s = sid ? (sm.getSessions?.() || []).find(x => x.id === sid) : null;
    if (s?.model) return { model: s.model, endpoint: s.endpoint_id || '' };
    const p = sid ? null : sm?.getPendingChat?.();
    if (p?.modelId) return { model: p.modelId, endpoint: p.endpointId || '' };
  } catch (_) {}
  return null;
}

/** launchers (stripe, picker, /open model_settings) open on the model loaded on the chat model's host, else the
 * chat's model; no chat model: the first host's loaded model, else its Server tab. */
export function openModelSettingsForChat() {
  return openModelSettings({ ...(chatModelTarget() || {}), current: true });
}

/** Model a host has loaded now: loaded first, then asleep. */
export function loadedModelOf(host) {
  const st = host?.status || {};
  const states = st.model_states && typeof st.model_states === 'object' ? st.model_states : null;
  for (const want of ['loaded', 'sleeping']) {
    if (states) { const k = Object.keys(states).find(x => states[x] === want); if (k) return k; }
    const m = (st.models || []).find(x => x?.state === want);
    if (m?.id) return m.id;
  }
  return (st.loaded || [])[0] || '';
}

/** A model's tab (Max output tokens, Parallel slots): the chat's model, else the Main role's, else the first shown. */
export function openModelTab() {
  return openModelSettings(chatModelTarget() || { anyModel: true });
}

function _openHosts() {
  import('../settings/toolPages.js?v=20261027b9').then(m => m.openSetting({ tab: 'hosts', keys: [] }))
    .catch(err => uiModule.showToast(errorText(err, 'Could not open Settings.'), { kind: 'error' }));
}

async function _load({ quiet = false } = {}) {
  if (!_body) return;
  const seq = ++_loadSeq;
  if (!quiet) _body.innerHTML = loadingHtml('Loading models…');
  let eps;
  let hosts = null;
  try {
    [eps, hosts] = await Promise.all([
      apiJson('/api/model-endpoints'),
      apiJson('/api/model-hosts').catch(() => null),
    ]);
  } catch (err) {
    if (_body && seq === _loadSeq) _body.innerHTML = errorHtml({ text: errorText(err, 'Could not load the models.'), action: { label: 'Retry', data: { msAct: 'reload-all' } } });
    return;
  }
  const enabled = (Array.isArray(eps) ? eps : []).filter(e => e.is_enabled);
  const rows = {};
  await Promise.all(enabled.map(ep => apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`)
    .then((r) => { rows[ep.id] = Array.isArray(r) ? r : []; })
    .catch(() => { rows[ep.id] = []; })));
  if (!_body || seq !== _loadSeq) return;
  _eps = enabled;
  _hosts = (hosts?.hosts || []).filter(h => h.enabled);
  _roles = hosts?.roles || {};
  _usage = hosts?.usage || {};
  _rows = rows;
  _loaded = true;
  if (quiet && !_want && _group) {
    _want = { model: _model, endpoint: _group, server: !_model, keep: true };
  }
  _render();
}

const _groups = () => modelGroups(_eps, _rows, new Set(_hosts.map(h => h.id)), _want || (_model ? { model: _model, endpoint: _group } : null));
const _ep = () => _eps.find(e => e.id === _group) || null;
const _row = () => (_rows[_group] || []).find(r => r.id === _model) || null;
const _hostOf = (epId) => _hosts.find(h => h.id === epId) || null;
const _host = () => _hosts.find(h => h.id === _hostId) || null;
const _display = (row) => row?.alias || row?.display || row?.id || '';

/** Pick the tab (asked-for, kept, else first), draw strips and the tab. */
function _render() {
  if (!_body) return;
  _want = _resolveCurrent(_want, _groups());
  const groups = _groups();
  if (!groups.some(g => g.models.length)) {
    const fold = document.querySelector('[data-ms-shown-fold]');
    if (fold) fold.open = true;
  }
  if (!groups.length) {
    _nav.innerHTML = '';
    _body.innerHTML = emptyHtml({ icon: 'models', text: 'No enabled models yet. Add a host or API in Settings > Hosts, then turn models on under Shown in pickers.' });
    return;
  }
  const want = _want;
  _want = null;
  let g = null;
  let m = null;
  if (want?.anyModel) {
    const main = _roles?.main?.configured;
    g = (main && groups.find(x => x.ep.id === main.endpoint_id && x.models.some(r => r.id === main.model)))
      || groups.find(x => x.models.length) || null;
    if (g) m = g.models.some(r => r.id === main?.model) ? main.model : g.models[0].id;
  } else if (want) {
    g = groups.find(x => (!want.endpoint || x.ep.id === want.endpoint)
      && (want.server ? x.host : (!want.model || x.models.some(r => r.id === want.model))));
    if (g) m = want.server || !want.model ? (g.host ? '' : g.models[0]?.id) : want.model;
  }
  if (!g) {
    g = groups.find(x => x.ep.id === _group) || groups[0];
    m = g.models.some(r => r.id === _model) ? _model : (g.host ? '' : g.models[0].id);
  }
  _select(g.ep.id, m || '', { keep: !!want?.keep });
}

/** ``current`` opener: the host the asked-for model runs on (an API: that model), its loaded model's tab. */
function _resolveCurrent(want, groups) {
  if (!want?.current) return want;
  const hostIds = new Set(_hosts.map(h => h.id));
  let hostId = '';
  if (want.endpoint) hostId = hostIds.has(want.endpoint) ? want.endpoint : '';
  else if (want.model) hostId = _hosts.find(h => (_rows[h.id] || []).some(r => r.id === want.model))?.id || '';
  if (want.model && !hostId && (want.endpoint || groups.some(x => !x.host && x.models.some(r => r.id === want.model)))) {
    return { model: want.model, endpoint: want.endpoint };
  }
  if (!want.model) hostId = hostId || groups.find(x => x.host)?.ep.id || '';
  if (!hostId) return want.model ? { model: want.model, endpoint: want.endpoint } : null;
  const loaded = loadedModelOf(_hostOf(hostId));
  const rows = _rows[hostId] || [];
  if (loaded && rows.some(r => r.id === loaded)) return { model: loaded, endpoint: hostId };
  if (want.model && rows.some(r => r.id === want.model)) return { model: want.model, endpoint: hostId };
  return { endpoint: hostId, server: true };
}

function _strip(cls, label, items) {
  return `<div class="lib-tabs ${cls}" data-ms-strip="${cls}" aria-label="${_esc(label)}">${items}</div>`;
}

function _renderNav() {
  if (!_nav) return;
  const groups = _groups();
  const g = groups.find(x => x.ep.id === _group);
  const groupTabs = groups.length > 1 ? _strip('ms-groups', 'Hosts and providers', groups.map(x => `<button type="button" class="lib-tab${x.ep.id === _group ? ' active' : ''}" data-ms-group="${_esc(x.ep.id)}" title="${_esc(x.ep.name)} (${x.host ? 'host' : 'API'})">${_esc(x.ep.name)}</button>`).join('')) : '';
  const server = g?.host ? `<button type="button" class="lib-tab ms-server-tab${_model ? '' : ' active'}" data-ms-server="${_esc(_group)}" title="Context, vision, chat caches and thinking of ${_esc(g.ep.name)}: every model on it">Server</button>` : '';
  const modelTabs = _strip('ms-tabs', `Models on ${g?.ep.name || ''}`, server + (g?.models || []).map(r => `<button type="button" class="lib-tab${r.id === _model ? ' active' : ''}${isShown(r) ? '' : ' is-off'}" data-ms-tab="${_esc(r.id)}" data-ms-ep="${_esc(_group)}" title="${_esc(r.id)}">${_esc(_display(r))}</button>`).join(''));
  _nav.innerHTML = groupTabs + modelTabs;
  for (const strip of _nav.querySelectorAll('[data-ms-strip]')) {
    enhanceTabStrip(strip, { label: strip.getAttribute('aria-label') });
  }
}

function _select(epId, model, { keep = false } = {}) {
  _group = epId;
  _model = model;
  _renderNav();
  _renderTab({ keep });
}

function _onNav(e) {
  const g = e.target.closest('[data-ms-group]');
  if (g) {
    const group = _groups().find(x => x.ep.id === g.dataset.msGroup);
    if (group && group.ep.id !== _group) _select(group.ep.id, group.host ? '' : group.models[0].id);
    return;
  }
  const s = e.target.closest('[data-ms-server]');
  if (s) { if (_model) _select(s.dataset.msServer, ''); return; }
  const t = e.target.closest('[data-ms-tab]');
  if (t && (t.dataset.msTab !== _model || t.dataset.msEp !== _group)) _select(t.dataset.msEp, t.dataset.msTab);
}

/** The shown tab: a model's own settings, or its host's Server tab. */
function _renderTab({ keep = false } = {}) {
  clearTimeout(_recheck);
  _recheck = null;
  const ep = _ep();
  if (!_body || !ep) return;
  const host = _hostOf(ep.id);
  const newHost = (host?.id || '') !== _hostId;
  _hostId = host?.id || '';
  if (newHost) { _view = null; _fit = null; _pending = {}; _seen = {}; }
  _editing = null;
  _fieldErr = null;
  const advOpen = !newHost && _body.dataset.msCurrent === (_model || '') && !!_body.querySelector('[data-ms-advanced]')?.open;
  if (!_model && host) {
    _body.dataset.msCurrent = '';
    _body.dataset.msKind = 'server';
    _body.innerHTML = _serverHtml(host);
    if (advOpen) _body.querySelector('[data-ms-advanced]').open = true;
    _renderAutofit(host.autofit);
    _loadSaved(host.id);
    if (hasProfile(host)) _loadProfile({ keepDraft: keep, cached: !newHost });
    return;
  }
  const row = _row();
  if (!row) return;
  _samplingOpen = !!_body.querySelector('[data-ms-sampling]')?.open;
  _body.dataset.msCurrent = row.id;
  _body.dataset.msKind = host ? 'local' : 'cloud';
  _body.innerHTML = _modelHtml(ep, row, host);
  if (host && hasProfile(host)) {
    _body.insertAdjacentHTML('beforeend', `<div class="ms-use" data-ms-use-block="model-server">
      <div class="ms-profile" data-ms-profile data-ms-form-model="${_esc(row.id)}"></div>
      <details class="fold settings-advanced" data-ms-advanced>
        <summary class="settings-advanced-summary">Fit history</summary>
        <div class="settings-col settings-advanced-body"><div data-ms-history></div></div>
      </details>
      <div class="settings-col ms-chat-rows" data-ms-use-block="saved-presets" hidden>
        <div class="ms-sub-head">Presets <span class="admin-toggle-sub">this model's settings under a name; Apply shows what changes first</span></div>
        <div class="settings-col ms-chat-rows" data-ms-builtin-list></div>
        <div class="settings-col ms-chat-rows" data-ms-saved-list>${loadingHtml('Loading presets…')}</div>
        <div class="ms-actions"><button type="button" class="admin-btn-sm" data-ms-act="preset-save" title="Save this model's settings (the form as shown), its parallel slots and output cap under a name">Save current…</button></div>
      </div>
    </div>`);
    if (advOpen) _body.querySelector('[data-ms-advanced]').open = true;
    _loadSaved(host.id);
    _loadProfile({ keepDraft: keep, cached: !newHost });
  }
}


function _favorites() {
  const list = Storage.getJSON(FAVORITES_KEY, []);
  return Array.isArray(list) ? list : [];
}

function _thinkingOptions(row) {
  const current = String(row.reasoning_default || '');
  const choices = [''];
  if (row.can_turn_off || current === 'off') choices.push('off');
  if (row.thinking_toggle || current === 'on') choices.push('on');
  choices.push(...REASONING_LEVELS);
  return choices.map(level => `<option value="${level}"${level === current ? ' selected' : ''}>${level ? level.charAt(0).toUpperCase() + level.slice(1) : 'Auto'}</option>`).join('');
}

/** "Auto: Agent rounds 16k · Compaction 12k · …" from the server's table. */
export function autoCapText(rows) {
  if (!rows || !rows.length) return '';
  return `Auto: ${rows.map(r => `${r.label} ${_tok(r.tokens)}`).join(' · ')}, fitted to the window.`;
}

/** "agent rounds 16k, side jobs 8k": first and last Auto rows. */
export function autoCapShort(rows) {
  if (!rows || !rows.length) return '';
  const first = rows[0];
  const last = rows[rows.length - 1];
  const part = (r) => `${String(r.label || '').toLowerCase().replace(/^other /, '')} ${_tok(r.tokens)}`;
  return rows.length > 1 ? `${part(first)}, ${part(last)}` : part(first);
}

const _capHelp = (cap, local, none) => {
  if (none) return local ? 'No cap: agent rounds may fill the whole window; side jobs keep Auto' : 'No cap: agent rounds send no limit; side jobs keep Auto';
  if (cap) return 'fixed: every request to this model';
  const short = autoCapShort(_usage.output_cap_auto);
  return local ? (short ? `Auto: ${short}` : 'Auto') : 'Auto: the caller sets it, else the provider\'s default';
};

const _CAP_NONE_HELP = 'No cap: a reply may fill the whole context; on a local host it reserves the whole window, so other work on that host waits (best for single-agent use). Agent rounds only; side jobs keep Auto.';

const _hostSlots = (host) => Number(host?.status?.slots?.total || 0);
/** Parallel slots line: inherits the server's concurrent requests unless this model overrides it. */
export function slotsHelp(n, told) {
  const server = told ? `${told} concurrent request${told === 1 ? '' : 's'}` : 'its own report (1 when it cannot tell)';
  if (n) return `override: Outis assumes ${n} at once while this model runs (server: ${told || '?'})`;
  return `inherits from server: ${server}`;
}
const _slotsHelp = (n, host) => slotsHelp(n, _hostSlots(host));

/** Context line of a model on a host: the server's window, and an auto-fit reduction. */
export function contextHelp(row, host) {
  const m = (host?.status?.models || []).find(x => x.id === row?.id) || {};
  const af = host?.autofit;
  const ctx = (af?.configured?.max_context) || m.context_length || Number(host?.options?.context_window || 0) || m.max_context_length;
  const base = ctx ? `inherits from server: ${_k(ctx)}` : 'inherits from server: what it reports';
  return af?.state === 'reduced' ? `${base} (${af.text})` : base;
}

function _rolesHtml(ep, row) {
  const used = rolesFor(_roles, ep.id, row.id);
  const chips = used.length
    ? used.map(r => `<span class="admin-badge host-role-chip" data-ms-role="${_esc(r.role)}"${r.follows ? ' title="No model picked for this role: it uses the model loaded on the primary host"' : ''}>${_esc(r.label)}${r.fallback ? ' (fallback)' : ''}${r.follows ? ': follows loaded model' : ''}</span>`).join('')
    : '<span class="admin-toggle-sub" style="margin:0">None</span>';
  return `<div class="settings-row ms-row" data-ms-model-row="roles">
      <span class="settings-label">Roles</span>
      <span class="ms-chips">${chips}</span>
      <button type="button" class="admin-btn-sm" data-ms-act="roles" title="Settings > Roles: which model does which job">Assign roles…</button>
    </div>`;
}

function _modelHtml(ep, row, host) {
  const id = _esc(row.id);
  const shown = isShown(row);
  const fav = _favorites().includes(row.id);
  const lo = _usage.output_cap_min || 1024;
  const hi = _usage.output_cap_max || 1000000;
  const cap = Number(row.output_cap || 0);
  const none = !!row.output_cap_none;
  const thinkTitle = (row.reasoning_supported || row.thinking_toggle)
    ? 'Thinking for chats left on Default (new chats start there)'
    : 'No thinking control detected for this model; choosing a level sends it anyway';
  const mode = String(row.tool_mode || '').toLowerCase();
  return `<div class="ms-use" data-ms-use-block="model">
    <div class="ms-use-head">${_esc(_display(row))} <span class="admin-toggle-sub">saved at once</span></div>
    <div class="settings-row ms-row ms-model-where">
      <span class="admin-toggle-sub ms-model-id" title="${id}">${id} · ${host ? 'host' : 'API'} ${_esc(ep.name)}</span>
      ${host ? `<button type="button" class="admin-btn-sm" data-ms-act="server" title="What is one for the whole server ${_esc(host.name)}: its models, idle timers, chat caches">Server</button>` : ''}
    </div>
    ${host && hasProfile(host) ? `<div class="settings-row ms-row ms-model-state-row" data-ms-model-head="${id}" hidden></div>` : ''}
    <div class="settings-row ms-row" data-ms-model-row="shown">
      <span class="settings-label">Shown in pickers</span>
      <span class="admin-toggle-sub ms-model-id" data-ms-shown-state>${shown ? 'yes: chats and roles can pick it' : 'no: hidden from the model picker'}</span>
      <button type="button" class="admin-btn-sm" data-ms-act="shown-list" title="Turn models on or off in the Shown in pickers list at the top of this page">Change…</button>
    </div>
    <div class="settings-row ms-row" data-ms-model-row="favourite">
      <label class="settings-label" for="ms-m-fav">Favourite</label>
      <label class="admin-switch"><input type="checkbox" id="ms-m-fav" data-ms-model="favourite"${fav ? ' checked' : ''}><span class="admin-slider"></span></label>
      <span class="admin-toggle-sub ms-help">listed first in the model picker</span>
    </div>
    <div class="settings-row ms-row" data-ms-model-row="alias">
      <label class="settings-label" for="ms-m-alias">Name</label>
      <input type="text" class="settings-select" id="ms-m-alias" data-ms-model="alias" maxlength="80" placeholder="${_esc(row.id.split('/').pop())}" value="${_esc(row.alias || '')}">
      <span class="admin-toggle-sub ms-help">short name in the model picker (empty: the model id)</span>
    </div>
    <div class="settings-row ms-row" data-ms-model-row="tool_mode">
      <label class="settings-label" for="ms-m-tools">Tools</label>
      <select class="settings-select" id="ms-m-tools" data-ms-model="tool_mode">${TOOL_MODES.map(([v, l]) => `<option value="${v}"${v === mode ? ' selected' : ''}>${l}</option>`).join('')}</select>
      <span class="admin-toggle-sub ms-help">tool schema profile; Auto = Outis compact for Outis / Ajax names, Regular tools for the rest</span>
    </div>
    <div class="settings-row ms-row" data-ms-model-row="reasoning_default">
      <label class="settings-label" for="ms-m-think">Thinking</label>
      <select class="settings-select" id="ms-m-think" data-ms-model="reasoning_default" title="${_esc(thinkTitle)}">${_thinkingOptions(row)}</select>
      <span class="admin-toggle-sub ms-help">${_esc(thinkTitle)}</span>
    </div>
    <div class="settings-row ms-row" data-ms-cap-row="${id}">
      <label class="settings-label" for="ms-cap">Max output tokens</label>
      <input type="number" class="settings-select settings-num" id="ms-cap" data-ms-use="cap" data-model="${id}" min="${lo}" max="${hi}" step="1024" placeholder="${none ? 'No cap' : 'Auto'}" value="${none ? '' : (cap || '')}"${none ? ' disabled' : ''}>
      <label class="admin-switch" title="No cap: agent rounds may use the whole context window"><input type="checkbox" id="ms-cap-none" data-ms-use="cap_none" data-model="${id}"${none ? ' checked' : ''}><span class="admin-slider"></span></label>
      <label class="admin-toggle-sub" for="ms-cap-none" style="margin:0">No cap</label>
      <span class="admin-toggle-sub ms-help">${_capHelp(cap, !!host, none)}</span>
      <details class="fold ms-more admin-toggle-sub" data-ms-auto><summary>More</summary><div>${host ? `${_esc(autoCapText(_usage.output_cap_auto))} Empty = Auto; a number caps every request (${_tok(lo)}+). The server keeps prompt + this much room for each request, so a smaller cap leaves more for other chats' caches; a reply that hits it continues next step. ${_CAP_NONE_HELP}` : `Empty = Auto; a number caps every request to this model (${_tok(lo)}+), fitted to its window. No cap: agent rounds send no limit (the provider's own); side jobs keep Auto.`}</div></details>
    </div>
    ${host ? `<div class="settings-row ms-row" data-ms-model-row="context">
      <span class="settings-label">Context window</span>
      <span class="admin-toggle-sub ms-model-id" data-ms-inherit="context">${_esc(contextHelp(row, host))}</span>
      <button type="button" class="admin-btn-sm" data-ms-act="to-server" title="The context window is the server's: change it on the Server tab">Change on Server</button>
    </div>
    <div class="settings-row ms-row" data-ms-model-row="slots">
      <label class="settings-label" for="ms-slots">Parallel slots</label>
      <input type="number" class="settings-select settings-num" id="ms-slots" data-ms-use="slots" data-model="${id}" min="1" max="${_esc(_usage.model_slots_max || 64)}" step="1" placeholder="${_hostSlots(host) ? `Server: ${_hostSlots(host)}` : 'Server'}" value="${Number(row.parallel_slots || 0) || ''}">
      <button type="button" class="admin-btn-sm" data-ms-act="slots-reset" data-model="${id}"${Number(row.parallel_slots || 0) ? '' : ' hidden'} title="Clear the override: use what the server serves">Use server value</button>
      <span class="admin-toggle-sub ms-help">${_esc(_slotsHelp(Number(row.parallel_slots || 0), host))}</span>
    </div>` : ''}
    ${host ? _thinkingRows(row, host) : ''}
    ${_samplingHtml(row)}
    ${_rolesHtml(ep, row)}
  </div>`;
}

/** per-model Keep earlier thinking (every local host: the one switch for this trade-off) and, on NInfer, the
 * thinking budget (A/B against the defaults). */
function _thinkingRows(row, host) {
  const id = _esc(row.id);
  const keep = String(row.preserve_thinking || 'auto');
  const ninfer = isNinfer(host);
  const autoKeep = row.keep_thinking_auto === false ? 'Off' : 'On';
  const budget = Number(row.thinking_budget || 0);
  const lo = _usage.output_cap_min || 1024;
  const hi = _usage.output_cap_max || 1000000;
  return `<div class="settings-row ms-row" data-ms-model-row="preserve_thinking">
      <label class="settings-label" for="ms-m-keep">Keep earlier thinking</label>
      <select class="settings-select" id="ms-m-keep" data-ms-model="preserve_thinking" data-model="${id}">${AUTO_ON_OFF.map(([v, l]) => `<option value="${v}"${v === keep ? ' selected' : ''}>${v === 'auto' ? `${ninfer ? 'Server' : 'Auto'} (${autoKeep})` : l}</option>`).join('')}</select>
      ${_helpHtml(ninfer ? KEEP_THINKING_HELP_NINFER : KEEP_THINKING_HELP_OTHER, ninfer ? 'Server = the Server tab\'s choice.' : 'Auto = On where the server takes thinking back (local and OpenAI-compatible servers, DeepSeek, Ollama).')}
    </div>${ninfer ? `
    <div class="settings-row ms-row" data-ms-model-row="thinking_budget">
      <label class="settings-label" for="ms-m-budget">Thinking budget (tokens)</label>
      <input type="number" class="settings-select settings-num" id="ms-m-budget" data-ms-model="thinking_budget" data-model="${id}" min="${lo}" max="${hi}" step="1024" placeholder="Auto" value="${budget || ''}">
      ${_helpHtml('most thinking per request; empty = Auto (the output cap less room for the answer)', 'A smaller budget ends thinking sooner on agent rounds; it never raises the Auto budget of a request.')}
    </div>` : ''}`;
}

/** "temperature 0.7, top k 40"; '' when all are the server's own. */
function samplingText(row, spec) {
  const set = row?.sampling || {};
  return (spec || []).filter(s => set[s.field] != null).map(s => `${s.label.toLowerCase()} ${set[s.field]}`).join(', ');
}

function _samplingSummary(row) {
  return _esc(samplingText(row, _usage.sampling) || "the server's own");
}

function _samplingHelp(row, s) {
  const unused = row.sampling_unused?.[s.field];
  if (unused) return unused;
  const max = row.sampling_max?.[s.field];
  return `${s.help} (${s.min} to ${max ?? s.max}${max == null ? '' : ' here'})`;
}

function _samplingOff(row, field) {
  return !!row.sampling_unused?.[field] && row.sampling?.[field] == null;
}

/** Generation settings of a model: empty = not sent. */
function _samplingHtml(row) {
  const spec = _usage.sampling || [];
  if (!spec.length) return '';
  return `<details class="fold settings-advanced" data-ms-sampling${_samplingOpen ? ' open' : ''}>
      <summary class="settings-advanced-summary">Generation <span class="admin-toggle-sub" data-ms-sampling-summary>${_samplingSummary(row)}</span></summary>
      <div class="settings-col settings-advanced-body">
        <p class="admin-toggle-sub ms-help">For chats and agent runs with this model. Empty = the server's own value. A temperature chosen in a chat comes first.</p>
        ${spec.map(s => `<div class="settings-row ms-row${row.sampling?.[s.field] != null ? ' is-changed' : ''}" data-ms-model-row="${s.field}">
          <label class="settings-label" for="ms-s-${s.field}">${_esc(s.label)}</label>
          <input type="number" class="settings-select settings-num" id="ms-s-${s.field}" data-ms-model="sampling" data-field="${s.field}" min="${s.min}" max="${s.max}" step="${s.whole ? 1 : 'any'}" placeholder="Server" value="${row.sampling?.[s.field] ?? ''}"${_samplingOff(row, s.field) ? ' disabled' : ''}>
          <button type="button" class="admin-btn-sm" data-ms-act="sampling-reset" data-field="${s.field}"${row.sampling?.[s.field] != null ? '' : ' hidden'} title="Back to the server's own value">Reset</button>
          <span class="admin-toggle-sub ms-help">${_esc(_samplingHelp(row, s))}</span>
        </div>`).join('')}
      </div>
    </details>`;
}

function _syncSampling(row) {
  const summary = _body?.querySelector('[data-ms-sampling-summary]');
  if (!summary) return;
  summary.innerHTML = _samplingSummary(row);
  for (const s of _usage.sampling || []) {
    const el = _body.querySelector(`[data-ms-model="sampling"][data-field="${s.field}"]`);
    if (!el) continue;
    const set = row.sampling?.[s.field] != null;
    if (el !== document.activeElement) el.value = row.sampling?.[s.field] ?? '';
    el.disabled = _samplingOff(row, s.field);
    const line = el.closest('.ms-row');
    line.classList.toggle('is-changed', set);
    line.querySelector('[data-ms-act="sampling-reset"]').hidden = !set;
    line.querySelector('.ms-help').textContent = _samplingHelp(row, s);
  }
}

/** Save one generation setting; '' = back to the server's own. */
async function _saveSampling(field, raw) {
  const ep = _ep();
  const row = _row();
  const s = (_usage.sampling || []).find(x => x.field === field);
  if (!ep || !row || !s) return;
  const input = _body.querySelector(`[data-ms-model="sampling"][data-field="${field}"]`);
  const text = String(raw ?? '').trim();
  const n = Number(text);
  if (input?.validity?.badInput || (text && (!Number.isFinite(n) || n < s.min || n > s.max || (s.whole && !Number.isInteger(n))))) {
    uiModule.showToast(`${s.label} must be a ${s.whole ? 'whole ' : ''}number from ${s.min} to ${s.max}.`, { kind: 'error' });
    if (input) { input.value = row.sampling?.[field] ?? ''; }
    return;
  }
  if (text === String(row.sampling?.[field] ?? '')) return;
  try {
    const out = await apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`, { method: 'PATCH', body: { sampling: { [row.id]: { [field]: text ? n : null } } } });
    Object.assign(row, out?.sampling?.[row.id] || {});
    _modelsChanged();
    uiModule.showToast(text ? 'Saved' : "Uses the server's own value");
  } catch (err) {
    if (input) input.value = row.sampling?.[field] ?? '';
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
  if (_row() === row) _syncSampling(row);
}

/** The Shown in pickers list at the top of the page, opened at this endpoint's models. */
function _openShownList(epId) {
  const fold = document.querySelector('[data-ms-shown-fold]');
  if (!fold) return;
  fold.open = true;
  const item = fold.querySelector(`[data-adm-ep-id="${CSS.escape(epId)}"]`);
  const panel = item?.querySelector(`[data-adm-ep-models-panel="${CSS.escape(epId)}"]`);
  if (item && panel?.classList.contains('hidden')) item.querySelector('[data-adm-ep-header]')?.click();
  try { (item || fold).scrollIntoView({ block: 'start' }); } catch (_) {}
}

async function _saveModel(input) {
  const ep = _ep();
  const row = _row();
  if (!ep || !row) return;
  const kind = input.dataset.msModel;
  if (kind === 'sampling') { await _saveSampling(input.dataset.field, input.value); return; }
  const url = `/api/model-endpoints/${encodeURIComponent(ep.id)}/models`;
  if (kind === 'favourite') {
    const favs = _favorites().filter(x => x !== row.id);
    if (input.checked) favs.push(row.id);
    Storage.setJSON(FAVORITES_KEY, favs);
    _modelsChanged();
    uiModule.showToast(input.checked ? 'Added to favourites' : 'Removed from favourites');
    return;
  }
  let body;
  if (kind === 'alias') {
    const value = String(input.value || '').trim();
    if (value === (row.alias || '')) return;
    body = { aliases: { [row.id]: value } };
  } else if (kind === 'tool_mode') {
    body = { model_tool_modes: { [row.id]: input.value || '' } };
  } else if (kind === 'reasoning_default') {
    body = { reasoning_defaults: { [row.id]: input.value || '' } };
  } else if (kind === 'preserve_thinking') {
    body = { preserve_thinking: { [row.id]: input.value || 'auto' } };
  } else if (kind === 'thinking_budget') {
    const raw = String(input.value || '').trim();
    if (raw === String(row.thinking_budget || '')) return;
    body = { thinking_budgets: { [row.id]: raw || 'auto' } };
  } else return;
  try {
    await apiJson(url, { method: 'PATCH', body });
    if (kind === 'alias') {
      row.alias = String(input.value || '').trim();
      const tab = _nav?.querySelector(`[data-ms-tab="${CSS.escape(row.id)}"]`);
      if (tab) tab.textContent = _display(row);
      const head = _body?.querySelector('[data-ms-use-block="model"] > .ms-use-head');
      if (head?.firstChild) head.firstChild.textContent = `${_display(row)} `;
    } else if (kind === 'tool_mode') row.tool_mode = input.value || '';
    else if (kind === 'reasoning_default') row.reasoning_default = input.value || '';
    else if (kind === 'preserve_thinking') row.preserve_thinking = input.value || 'auto';
    else if (kind === 'thinking_budget') row.thinking_budget = Number(String(input.value || '').trim() || 0);
    _modelsChanged();
    uiModule.showToast('Saved');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
}

function _modelsChanged() {
  try { window.modelsModule?.refreshModels?.(true); } catch (_) {}
  try { window.dispatchEvent(new CustomEvent('outis:model-settings-changed', { detail: { endpoint: _group, model: _model } })); } catch (_) {}
}


/** Help under a field: one short line; `more` (longer detail) folds under "More". */
function _helpHtml(short, more = '') {
  return `<span class="admin-toggle-sub ms-help">${short}</span>${more ? `
      <details class="fold ms-more admin-toggle-sub"><summary>More</summary><div>${more}</div></details>` : ''}`;
}

function _optRow(key, label, input, help, extra = '', more = '') {
  return `<div class="settings-row ms-row${extra}" data-ms-host-row="${key}">
      <label class="settings-label" for="ms-h-${key}">${label}</label>${input}
      ${help ? _helpHtml(help, more) : ''}
    </div>`;
}

function _optNum(key, value, max, step) {
  return `<input type="number" min="0" max="${max}" step="${step}" class="settings-select settings-num" id="ms-h-${key}" data-ms-host-opt="${key}" value="${_esc(value || 0)}">`;
}

function _optSelect(key, value, choices) {
  return `<select class="settings-select" id="ms-h-${key}" data-ms-host-opt="${key}">${choices.map(([v, l]) => `<option value="${v}"${(value || 'auto') === v ? ' selected' : ''}>${l}</option>`).join('')}</select>`;
}

const _CACHE_HELP = {
  on: "on: a request that won't fit next to a busy chat's cache waits (the chat line says so, with Run anyway)",
  off: "off: requests go at once and the server may push another chat's cache out",
};

function _serverHtml(host) {
  const o = host.options || {};
  const profiled = hasProfile(host);
  const ninfer = isNinfer(host);
  const lim = _usage.cache_wait_max_seconds || {};
  const on = o.cache_wait !== false;
  const shown = (_rows[host.id] || []).filter(isShown).length;
  const ctxWarn = profiled && Number(o.context_window) > 0
    ? `<div class="ms-status" data-ms-state="restarting" data-ms-ctx-warn>A fixed context window of ${Number(o.context_window).toLocaleString()} tokens is set for this host; it wins over the server's own report. <button type="button" class="admin-btn-sm" data-ms-act="clear-context">Clear it</button></div>` : '';
  const noPort = !profiled && ninfer
    ? `<div class="ms-status" data-ms-state="idle">${_esc(host.name)}: no control port, so no server profile here (Settings > Hosts, the host's drawer, Advanced: Control port, 1238 on an NInfer machine).</div>` : '';
  return `<div class="ms-use" data-ms-use-block="server">
    <div class="ms-use-head ms-server-head"><span>Server ${_esc(host.name)} <span class="admin-toggle-sub">${shown > 1 ? 'every model on this host' : 'this host'}</span></span>
      <button type="button" class="admin-btn-sm" data-ms-act="host-settings" data-host="${_esc(host.id)}" title="Settings > Hosts: address, token, wake and sleep, the machine">Connection…</button></div>
    ${ctxWarn}${noPort}
    <div class="ms-profile" data-ms-autofit-box></div>
    <div class="ms-profile" data-ms-profile></div>
    <div class="settings-col ms-chat-rows" data-ms-use-block="saved-presets">
      <div class="ms-sub-head">Server presets <span class="admin-toggle-sub">${profiled ? 'idle timers, models at once and chat caches' : 'this server\'s settings'} under a name; a model's own presets are on its tab</span></div>
      <div class="settings-col ms-chat-rows" data-ms-saved-list>${loadingHtml('Loading presets…')}</div>
      <div class="ms-actions"><button type="button" class="admin-btn-sm" data-ms-act="preset-save" title="Save this server's settings${profiled ? ' (the form as shown)' : ''} under a name">Save current…</button></div>
    </div>
    <div class="settings-col ms-chat-rows" data-ms-use-block="cache">
      <div class="ms-sub-head">Chats <span class="admin-toggle-sub">saved at once</span></div>
      ${profiled ? '' : _optRow('context_window', 'Context window (tokens)', _optNum('context_window', o.context_window, 10000000, 1024), '0 = ask the server')}
      <div class="settings-row ms-row" data-ms-use-row="cache_wait">
        <label class="settings-label" for="ms-use-cache-wait">Wait for room instead of dropping a cache</label>
        <label class="admin-switch" title="Wait when a request won't fit"><input type="checkbox" id="ms-use-cache-wait" data-ms-use="cache_wait"${on ? ' checked' : ''}><span class="admin-slider"></span></label>
        <span class="admin-toggle-sub ms-help">${on ? _CACHE_HELP.on : _CACHE_HELP.off}</span>
      </div>
      <div class="settings-row ms-row${on ? '' : ' is-off'}" data-ms-use-row="cache_wait_max_seconds">
        <label class="settings-label" for="ms-use-cache-max">Longest wait</label>
        <input type="number" class="settings-select settings-num" id="ms-use-cache-max" data-ms-use="cache_wait_max_seconds" min="${_esc(lim.min ?? 10)}" max="${_esc(lim.max ?? 3600)}" step="10" value="${_esc(o.cache_wait_max_seconds ?? lim.default ?? 300)}"${on ? '' : ' disabled'}>
        ${_helpHtml(`seconds before the request goes anyway (${_esc(lim.min ?? 10)}–${_esc(lim.max ?? 3600)})`, 'This queue comes before the first-reply wait and the stream timeout start.')}
      </div>
      ${ninfer ? _optRow('preserve_thinking', 'Keep earlier thinking', _optSelect('preserve_thinking', o.preserve_thinking, AUTO_ON_OFF), KEEP_THINKING_HELP_NINFER + ' (Auto = On)', '', 'Each model tab can set its own.') : ''}
      ${_capPointer(host)}
    </div>
    <details class="fold settings-advanced" data-ms-advanced>
      <summary class="settings-advanced-summary">Advanced</summary>
      <div class="settings-col settings-advanced-body">
        <div data-ms-profile-adv></div>
        ${ninfer ? '' : `<div class="settings-row ms-row" data-ms-use-row="kv_pool_tokens">
          <label class="settings-label" for="ms-use-kvpool">Cache memory for all chats (tokens)</label>
          <input type="number" class="settings-select settings-num" id="ms-use-kvpool" data-ms-use="kv_pool_tokens" min="0" max="${_esc(_usage.kv_pool_max ?? 10000000)}" step="1024" value="${_esc(o.kv_pool_tokens || 0)}">
          <span class="admin-toggle-sub ms-help">0 = the model's context window, times its slots on llama.cpp</span>
        </div>`}
        ${profiled ? '' : _optRow('vision_max_tokens', IMAGE_LABEL, _optNum('vision_max_tokens', o.vision_max_tokens, 1000000, 1024), 'a bigger image is shrunk to fit before sending (0 = send as given)', '', 'Uploads are first resized to Photo size (Settings > Roles > Vision).')}
        ${ninfer ? _optRow('room_margin_mib', 'Room estimate safety margin (MiB)', `<input type="number" min="-1" max="16384" step="64" class="settings-select settings-num" id="ms-h-room_margin_mib" data-ms-host-opt="room_margin_mib" value="${_esc(o.room_margin_mib ?? -1)}">`, '-1 = automatic (the error bars of the parts no start measured yet); 0 = no safety margin: the verdict and the most context plan to the knife edge', 'Shown as "Uncertainty kept" in the room estimate\'s reserves. Test fit measures the real start whatever this is.') : ''}
        <div class="settings-advanced-heading">Requests · saved at once</div>
        ${_optRow('reasoning_levels', 'Effort levels the server accepts', `<input type="text" autocomplete="off" spellcheck="false" class="settings-select" id="ms-h-reasoning_levels" data-ms-host-opt="reasoning_levels" placeholder="detect (e.g. low, medium, xhigh)" value="${_esc(o.reasoning_levels || '')}">`, 'empty = detect; the values Outis may send to this server. Thinking levels map onto these')}
        ${_optRow('qwen_route_thinking', 'Thinking on quick tool turns (local Qwen)', _optSelect('qwen_route_thinking', o.qwen_route_thinking, AUTO_ON_OFF), 'Auto: off for quick personal-tool turns, on for the rest', '', 'Qwen tool-router models on this host; quick personal-tool turns are email, notes and tasks. Order: the chat\'s Thinking, then this, then the model\'s Thinking default, then Auto.')}
        ${_optRow('strict_role_order', 'No user message straight after a tool result', `<label class="admin-switch"><input type="checkbox" id="ms-h-strict_role_order" data-ms-host-opt="strict_role_order"${o.strict_role_order ? ' checked' : ''}><span class="admin-slider"></span></label>`, 'for a Mistral model on an OpenAI-compatible server such as vLLM')}
        <div data-ms-history></div>
      </div>
    </details>
  </div>`;
}

/** Server tab: output caps and parallel slots are per model; links to this host's model tabs. */
function _capPointer(host) {
  const models = (_rows[host.id] || []).filter(isShown);
  const short = autoCapShort(_usage.output_cap_auto);
  const links = models.map(r => `<button type="button" class="admin-btn-sm" data-ms-goto="${_esc(r.id)}">${_esc(_display(r))}</button>`).join('');
  return `<div class="settings-row ms-row" data-ms-host-row="output_caps" data-setting-link-row>
      <span class="settings-label">Max output tokens, parallel slots</span>
      <span class="ms-chips">${links || '<span class="admin-toggle-sub" style="margin:0">no model shown</span>'}</span>
      <span class="admin-toggle-sub ms-help">per model, on its tab${short ? ` (Auto: ${_esc(short)})` : ''}</span>
    </div>`;
}

async function _saveHostOpt(input) {
  const host = _host();
  if (!host) return;
  const key = input.dataset.msHostOpt;
  let value;
  if (input.type === 'checkbox') value = input.checked;
  else if (input.type === 'number') value = clamp(parseInt(input.value, 10) || 0, 0, parseInt(input.max, 10) || 0);
  else value = input.value;
  await _patchHost(host, { [key]: value });
}

async function _patchHost(host, body) {
  try {
    const view = await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/options`, { method: 'PATCH', body });
    if (view?.options) host.options = view.options;
    uiModule.showToast('Saved');
    return true;
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
    return false;
  }
}

/** Saved values into the rows in place (a field being typed in keeps its text). */
function _syncUse() {
  if (!_body) return;
  const put = (el, v) => { if (el && el !== document.activeElement && String(el.value) !== String(v)) el.value = v; };
  const row = _row();
  const cap = _body.querySelector('[data-ms-use="cap"]');
  if (cap && row) {
    const none = !!row.output_cap_none;
    put(cap, none ? '' : (row.output_cap || ''));
    cap.disabled = none;
    cap.placeholder = none ? 'No cap' : 'Auto';
    const sw = _body.querySelector('[data-ms-use="cap_none"]');
    if (sw) sw.checked = none;
    const help = cap.closest('[data-ms-cap-row]')?.querySelector('.ms-help');
    if (help) help.textContent = _capHelp(row.output_cap, !!_host(), none);
  }
  const slots = _body.querySelector('[data-ms-use="slots"]');
  if (slots && row) {
    put(slots, row.parallel_slots || '');
    const help = slots.closest('.ms-row')?.querySelector('.ms-help');
    if (help) help.textContent = _slotsHelp(Number(row.parallel_slots || 0), _host());
    const reset = slots.closest('.ms-row')?.querySelector('[data-ms-act="slots-reset"]');
    if (reset) reset.hidden = !Number(row.parallel_slots || 0);
  }
  const host = _host();
  if (!host || _model) return;
  const o = host.options || {};
  const on = o.cache_wait !== false;
  const sw = _body.querySelector('[data-ms-use="cache_wait"]');
  if (sw) sw.checked = on;
  const help = _body.querySelector('[data-ms-use-row="cache_wait"] .ms-help');
  if (help) help.textContent = on ? _CACHE_HELP.on : _CACHE_HELP.off;
  const max = _body.querySelector('[data-ms-use="cache_wait_max_seconds"]');
  if (max) { max.disabled = !on; put(max, o.cache_wait_max_seconds); }
  _body.querySelector('[data-ms-use-row="cache_wait_max_seconds"]')?.classList.toggle('is-off', !on);
  put(_body.querySelector('[data-ms-use="kv_pool_tokens"]'), o.kv_pool_tokens || 0);
}

async function _saveUse(input) {
  const kind = input.dataset.msUse;
  const raw = String(input.value || '').trim();
  const value = input.type === 'checkbox' ? input.checked : Number(raw || 0);
  try {
    if (kind === 'cap') {
      const ep = _ep();
      const row = _row();
      if (!ep || !row) return;
      if (raw === String(row.output_cap || '')) return;
      const was = [row.output_cap, row.output_cap_none];
      row.output_cap = raw && Number(raw) > 0 ? Number(raw) : 0;
      row.output_cap_none = false;
      try {
        await apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`, { method: 'PATCH', body: { output_caps: { [row.id]: raw || 'auto' } } });
      } catch (err) { [row.output_cap, row.output_cap_none] = was; throw err; }
    } else if (kind === 'cap_none') {
      const ep = _ep();
      const row = _row();
      if (!ep || !row || input.checked === !!row.output_cap_none) return;
      await apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`, { method: 'PATCH', body: { output_caps: { [row.id]: input.checked ? 'none' : 'auto' } } });
      row.output_cap_none = input.checked;
      row.output_cap = 0;
      _syncUse();
    } else if (kind === 'slots') {
      const ep = _ep();
      const row = _row();
      if (!ep || !row) return;
      if (raw === String(row.parallel_slots || '')) return;
      const was = row.parallel_slots;
      row.parallel_slots = raw && Number(raw) > 0 ? Number(raw) : 0;
      try {
        await apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`, { method: 'PATCH', body: { model_slots: { [row.id]: raw || 'auto' } } });
      } catch (err) { row.parallel_slots = was; throw err; }
    } else {
      const host = _host();
      if (!host || value === host.options?.[kind]) return;
      const view = await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/options`, { method: 'PATCH', body: { [kind]: value } });
      if (view?.options) host.options = view.options;
    }
    uiModule.showToast('Saved');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
    if (document.activeElement === input) input.blur();
  }
  _syncUse();
}

/** Model tab: clear the parallel slots override (inherit the server's concurrent requests). */
async function _slotsReset() {
  const ep = _ep();
  const row = _row();
  if (!ep || !row || !Number(row.parallel_slots || 0)) return;
  const was = row.parallel_slots;
  row.parallel_slots = 0;
  try {
    await apiJson(`/api/model-endpoints/${encodeURIComponent(ep.id)}/models`, { method: 'PATCH', body: { model_slots: { [row.id]: 'auto' } } });
    uiModule.showToast('Uses the server value');
  } catch (err) {
    row.parallel_slots = was;
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
  _syncUse();
}


/** Banner of a host's auto-fit state ({state, text, tried, ...} from the server), '' when none. */
export function autofitHtml(af) {
  if (!af) return '';
  const tried = (af.tried || []).map(t => `<li>${_esc(t.detail)}${t.result ? `: ${_esc(t.result)}` : ''}</li>`).join('');
  const list = tried ? `<ul class="ms-notes">${tried}</ul>` : '';
  if (af.state === 'reduced') {
    return `<div class="ms-status" data-ms-state="restarting" data-ms-autofit="reduced">${_esc(String(af.text || '').replace(/^./, c => c.toUpperCase()))}. The configured size did not fit, so it was lowered for this start; the configured values stay as set.${list}
      <div class="ms-actions"><button type="button" class="admin-btn-add" data-ms-act="autofit-full" title="Write the configured values back and start with them">Try full size again</button></div></div>`;
  }
  if (af.state === 'retrying') {
    return `<div class="ms-status" data-ms-state="restarting" data-ms-autofit="retrying">${_esc(af.text)}${list}</div>`;
  }
  return `<div class="ms-status" data-ms-state="failed" data-ms-autofit="gave_up" role="alert">${_esc(af.text)}. Change the settings below, or free GPU memory and start it again.${list}
    <div class="ms-actions"><button type="button" class="admin-btn-sm" data-ms-act="autofit-dismiss">Dismiss</button></div></div>`;
}

function _renderAutofit(af) {
  const box = _body?.querySelector('[data-ms-autofit-box]');
  if (box) box.innerHTML = autofitHtml(af);
  const host = _host();
  if (host) host.autofit = af || null;
}

async function _autofitFull() {
  const ok = await uiModule.styledConfirm('Try full size again?\n\nThe configured settings go back and the server starts with them. If they still do not fit, auto-fit lowers them again.',
    { confirmText: 'Try full size', title: 'Server settings' });
  if (!ok) return;
  try {
    const out = await apiJson(`/api/model-hosts/${encodeURIComponent(_hostId)}/autofit/restore`, { body: {} });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    _renderAutofit(out.autofit);
    uiModule.showToast('Configured size back; the server is starting');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Could not restore the configured size.'), { kind: 'error' });
  }
  await _loadProfile();
}

async function _autofitDismiss() {
  try {
    await apiJson(`/api/model-hosts/${encodeURIComponent(_hostId)}/autofit`, { method: 'DELETE' });
    _renderAutofit(null);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not dismissed.'), { kind: 'error' });
  }
}


async function _loadSaved(hostId) {
  const seq = ++_savedSeq;
  let rows;
  try {
    rows = (await apiJson(`/api/model-hosts/${encodeURIComponent(hostId)}/presets`)).presets || [];
  } catch (err) {
    if (seq !== _savedSeq) return;
    const box = _body?.querySelector('[data-ms-saved-list]');
    if (box) box.innerHTML = errorHtml({ text: errorText(err, 'Could not read the presets.'), compact: true });
    return;
  }
  if (seq !== _savedSeq || hostId !== _hostId) return;
  _saved = { host: hostId, rows };
  _renderSaved();
}

/** Saved presets of the shown tab: a model tab its model's, the Server tab the server's. */
export function presetsOf(rows, model = '') {
  return (rows || []).filter(p => (model ? p.model === model : (p.scope !== 'model' && !p.model)));
}

const _presetBtns = (p, builtin) => `<span class="ms-chips">
    <button type="button" class="admin-btn-sm" data-ms-act="preset-apply" data-preset="${_esc(p.id)}"${builtin ? ' data-builtin="1"' : ''} title="Shows what changes, then applies it">Apply…</button>
    ${_formKey() ? `<button type="button" class="admin-btn-sm" data-ms-act="preset-edit" data-preset="${_esc(p.id)}"${builtin ? ' data-builtin="1"' : ''} title="Edit its values in the form, then Save preset">Edit</button>` : ''}
    ${builtin ? (p.edited ? `<button type="button" class="admin-btn-sm" data-ms-act="preset-reset" data-preset="${_esc(p.id)}" title="Back to the built-in values">Reset to default</button>` : '')
    : `<button type="button" class="admin-btn-sm" data-ms-act="preset-rename" data-preset="${_esc(p.id)}">Rename</button>
      <button type="button" class="admin-btn-sm" data-ms-act="preset-delete" data-preset="${_esc(p.id)}">Delete</button>`}
  </span>`;

function _renderSaved() {
  const box = _body?.querySelector('[data-ms-saved-list]');
  if (!box || !_saved || _saved.host !== _hostId) return;
  const rows = presetsOf(_saved.rows, _model);
  if (!rows.length) {
    box.innerHTML = emptyHtml({ text: _model ? 'No saved presets of this model yet. Save current… keeps its settings under a name.' : 'No saved presets yet. Save current… keeps these settings under a name.', compact: true });
    return;
  }
  box.innerHTML = rows.map(p => `<div class="settings-row ms-row${_editing?.kind === 'saved' && _editing.id === p.id ? ' is-changed' : ''}" data-ms-saved="${_esc(p.id)}">
      <span class="settings-label" title="${_esc(p.name)}">${_esc(p.name)}</span>
      ${_presetBtns(p, false)}
      <span class="admin-toggle-sub ms-help">${_esc(p.summary || 'settings without a server profile')}</span>
    </div>`).join('');
}

/** Built-in presets of the form's model (view `models[].presets`), values editable. */
function _renderBuiltins() {
  const box = _body?.querySelector('[data-ms-builtin-list]');
  if (!box) return;
  const rows = _builtins();
  box.closest('[data-ms-use-block="saved-presets"]')?.removeAttribute('hidden');
  box.innerHTML = rows.map(p => `<div class="settings-row ms-row${_editing?.kind === 'builtin' && _editing.id === p.id ? ' is-changed' : ''}" data-ms-builtin="${_esc(p.id)}">
      <span class="settings-label" title="${_esc(p.label || p.name)}">${_esc(p.name || p.label)}${p.edited ? ' <span class="admin-badge">edited</span>' : ''}</span>
      ${_presetBtns(p, true)}
      <span class="admin-toggle-sub ms-help">${_esc(p.summary || '')}</span>
    </div>`).join('');
}

const _formKey = () => _view?._formKey || '';
const _builtins = () => {
  const key = _formKey();
  if (!_view || !key) return [];
  const row = (_view.models || []).find(m => _key(m) === key);
  return row?.presets || (key === _view._serverModel ? _view.presets || [] : []);
};
const _savedRow = (id) => (_saved?.rows || []).find(p => p.id === id) || null;
const _presetOf = (id, builtin) => (builtin ? _builtins().find(p => p.id === id) : _savedRow(id)) || null;

async function _presetSave() {
  const host = _host();
  if (!host) return;
  const key = _formKey();
  const name = await uiModule.styledPrompt(key ? `Name for ${key}'s settings` : "Name for this server's settings",
    { title: 'Save preset', placeholder: key ? 'e.g. Long context' : 'e.g. Quiet nights', confirmText: 'Save', maxLength: 60 });
  if (name == null || !String(name).trim()) return;
  const body = { name: String(name).trim() };
  if (key) body.model = key;
  if (_view && _draft) {
    const prof = { ..._draft };
    delete prof.model;
    if (Object.keys(prof).length) body.profile = prof;
  }
  try {
    const out = await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/presets`, { body });
    if (_saved?.host === host.id) _saved.rows.push(out.preset);
    _renderSaved();
    uiModule.showToast(`Saved preset ${out.preset.name}`);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
  }
}

/** "Label: old → new" lines of a preset's values against the form's saved settings. */
function _presetChanges(p) {
  const base = _view?.profile || {};
  const out = {};
  for (const [k, val] of Object.entries(p?.profile || {})) {
    if (k === 'model') continue;
    if (base[k] !== val) out[k] = val;
  }
  return out;
}

async function _presetApply(id, builtin) {
  const p = _presetOf(id, builtin);
  const host = _host();
  if (!p || !host) return;
  const profiled = hasProfile(host) && _view;
  const changes = profiled ? _presetChanges(p) : {};
  const models = Object.keys(p.models || {}).length;
  if (profiled && !Object.keys(changes).length && !models && !Object.keys(p.options || {}).length) {
    uiModule.showToast(`${p.name || p.label}: these values are already set`);
    return;
  }
  const dropped = _view && changedKeys(_draft, _view.profile).length ? '\n\nYour edits not applied yet on this tab are dropped.' : '';
  const lines = Object.keys(changes).length ? `${_describe(changes)}\n\n` : '';
  const extra = !builtin && (models || Object.keys(p.options || {}).length) ? 'It also writes its Outis settings (parallel slots, output cap, chat caches).\n\n' : '';
  const ok = await uiModule.styledConfirm(`Apply preset ${p.name || p.label}?\n\n${lines}${extra}${Object.keys(changes).length ? _restartLine() : ''}${dropped}`,
    { confirmText: 'Apply', title: 'Presets' });
  if (!ok) return;
  if (builtin) { await _post({ ...changes }); return; }
  _busy = 'apply';
  _renderApply();
  try {
    const out = await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/presets/${encodeURIComponent(id)}/apply`, { body: {} });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    if (out.host?.options) host.options = out.host.options;
    _renderAutofit(out.host?.autofit || null);
    if (out.profile?.restarting) { _restartSent = true; _restartAt = Date.now(); _restartSeen = false; }
    uiModule.showToast(out.profile?.restarting ? `Applied ${p.name}; the server is restarting` : `Applied ${p.name}`);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Could not apply the preset.'), { kind: 'error' });
    _busy = '';
    _renderApply();
    return;
  }
  _busy = '';
  _modelsChanged();
  _load({ quiet: true });
}

/** Edit a preset's values in the form: the form shows them, Save preset keeps them (built-in: an override). */
function _presetEdit(id, builtin) {
  const p = _presetOf(id, builtin);
  if (!p || !_view) return;
  _editing = { kind: builtin ? 'builtin' : 'saved', id, name: p.name || p.label };
  _draft = { ..._view.profile, ...Object.fromEntries(Object.entries(p.profile || {}).filter(([k]) => k !== 'model')) };
  _fieldErr = null;
  _renderProfile();
  try { _body.querySelector('[data-ms-editing]')?.scrollIntoView({ block: 'nearest' }); } catch (_) {}
}

async function _presetEditSave() {
  const ed = _editing;
  const host = _host();
  const key = _formKey();
  if (!ed || !host || !_view) return;
  const p = _presetOf(ed.id, ed.kind === 'builtin');
  const keep = new Set([...Object.keys(p?.profile || {}), ...changedKeys(_draft, _view.profile)]);
  keep.delete('model');
  const profile = Object.fromEntries([...keep].filter(k => _draft[k] !== undefined).map(k => [k, _draft[k]]));
  try {
    if (ed.kind === 'builtin') {
      await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/presets/builtin/${encodeURIComponent(ed.id)}`, { method: 'PUT', body: { model: key, profile } });
    } else {
      const out = await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/presets/${encodeURIComponent(ed.id)}`, { method: 'PATCH', body: { profile } });
      if (p) Object.assign(p, out.preset);
    }
    uiModule.showToast(`Preset ${ed.name} saved; nothing applied yet`);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not saved.'), { kind: 'error' });
    return;
  }
  _editing = null;
  _draft = { ..._view.profile };
  await _loadProfile();
  _renderSaved();
}

function _presetEditCancel() {
  _editing = null;
  if (_view) _draft = { ..._view.profile };
  _renderProfile();
}

async function _presetReset(id) {
  const p = _presetOf(id, true);
  const host = _host();
  if (!p || !host) return;
  const ok = await uiModule.styledConfirm(`Reset ${p.name} to default?\n\nThe built-in values come back; your edit of this preset goes. The settings in use stay as they are.`,
    { confirmText: 'Reset to default', title: 'Presets' });
  if (!ok) return;
  try {
    await apiJson(`/api/model-hosts/${encodeURIComponent(host.id)}/presets/builtin/${encodeURIComponent(id)}?model=${encodeURIComponent(_formKey())}`, { method: 'DELETE' });
    uiModule.showToast(`${p.name}: built-in values back`);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not reset.'), { kind: 'error' });
    return;
  }
  await _loadProfile({ keepDraft: true });
}

async function _presetRename(id) {
  const p = _savedRow(id);
  if (!p) return;
  const name = await uiModule.styledPrompt('New name', { title: 'Rename preset', defaultValue: p.name, confirmText: 'Rename', maxLength: 60 });
  if (name == null || !String(name).trim() || String(name).trim() === p.name) return;
  try {
    const out = await apiJson(`/api/model-hosts/${encodeURIComponent(_hostId)}/presets/${encodeURIComponent(id)}`, { method: 'PATCH', body: { name: String(name).trim() } });
    Object.assign(p, out.preset);
    _renderSaved();
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not renamed.'), { kind: 'error' });
  }
}

async function _presetDelete(id) {
  const p = _savedRow(id);
  if (!p) return;
  const ok = await uiModule.styledConfirm(`Delete preset ${p.name}?\n\nThe settings in use stay as they are.`, { confirmText: 'Delete', danger: true, title: 'Presets' });
  if (!ok) return;
  try {
    await apiJson(`/api/model-hosts/${encodeURIComponent(_hostId)}/presets/${encodeURIComponent(id)}`, { method: 'DELETE' });
    _saved.rows = _saved.rows.filter(x => x.id !== id);
    _renderSaved();
  } catch (err) {
    uiModule.showToast(errorText(err, 'Not deleted.'), { kind: 'error' });
  }
}


const _prof = () => _body?.querySelector('[data-ms-profile]') || null;
let _raw = null;

/** The form of the shown tab from a view: a model tab its model's settings, the Server tab the router keys. */
function _formFor(v, fkey) {
  const serverModel = startupModel(v);
  if (!fkey) {
    const prof = v.profile || {};
    return { profile: Object.fromEntries(ROUTER_KEYS.filter(k => k in prof).map(k => [k, prof[k]])), limits: v.limits || {} };
  }
  return { profile: formBase(v, fkey === serverModel ? '' : fkey), limits: formLimits(v, fkey === serverModel ? '' : fkey) };
}

const _sig = (v, fkey) => {
  const f = _formFor(v, fkey);
  const row = (v.models || []).find(m => _key(m) === fkey);
  return JSON.stringify([f.profile, f.limits, row?.presets || v.presets, v.inactive_keys, row?.memory || v.memory,
    (v.history || []).length, v.profile_problems, v.estimate?.verdict, startupModel(v), v.startup]);
};

async function _loadProfile({ wake = false, keepDraft = false, quiet = false, cached = false } = {}) {
  clearTimeout(_recheck);
  _recheck = null;
  const box = _prof();
  if (!box) return;
  const id = _hostId;
  const shown = cached && _raw && _raw._host === id;
  if (shown) _applyView(_raw, { keepDraft });
  else if (!_view || _view._host !== id) box.innerHTML = loadingHtml(wake ? 'Waking the machine…' : 'Reading the server settings…');
  const seq = ++_viewSeq;
  let v;
  try {
    v = await apiJson(_api(wake ? '?wake=true' : ''));
  } catch (err) {
    if (!_prof() || _hostId !== id || seq !== _viewSeq) return;
    if (quiet && _view) { _schedulePoll(); return; }
    _view = null;
    _prof().innerHTML = errorHtml({ text: errorText(err, 'Could not read the server settings.'), action: { label: 'Retry', data: { msAct: 'reload' } } });
    return;
  }
  if (!_prof() || _hostId !== id || seq !== _viewSeq) return;
  if (v.ok === false) {
    _view = null;
    _prof().innerHTML = errorHtml({ text: v.error || 'Not supported on this host.' });
    return;
  }
  if (v.asleep) {
    _view = null;
    _prof().innerHTML = `<div class="ms-status" data-ms-state="asleep">Machine asleep. Reading its settings wakes it.</div>
      <div class="ms-actions"><button type="button" class="admin-btn-sm" data-ms-act="wake">Wake and read</button></div>`;
    return;
  }
  _raw = { ...v, _host: id };
  _applyView(_raw, { keepDraft: keepDraft || quiet || shown, quiet: quiet || shown });
}

/** Draw a profile view on the shown tab; a quiet poll with the same form only patches the states. */
function _applyView(v, { keepDraft = false, quiet = false } = {}) {
  const box = _prof();
  if (!box) return;
  const id = v._host;
  const formModel = box.dataset.msFormModel || '';
  if (formModel && formModel !== startupModel(v) && !(v.models || []).some(m => _key(m) === formModel)) {
    box.closest('[data-ms-use-block="model-server"]')?.remove();
    _body?.querySelector('[data-ms-model-head]')?.remove();
    return;
  }
  if (formModel) {
    _body?.querySelector('[data-ms-model-row="context"]')?.remove();
    _body?.querySelector('[data-ms-model-row="slots"]')?.remove();
  }
  const serverModel = startupModel(v);
  const same = _view && _view._host === id && _view._formKey === formModel;
  const sig = _sig(v, formModel);
  _reconcile(v);
  if (quiet && same && _view._sig === sig) {
    Object.assign(_view, { ...v, profile: _view.profile, limits: _view.limits, _sig: sig });
    _patchStates();
    _schedulePoll();
    return;
  }
  const keep = keepDraft && _draft && same ? _changes() : {};
  delete keep.model;
  const f = _formFor(v, formModel);
  _view = { ...v, _host: id, _serverModel: serverModel, _serverProfile: v.profile, _formKey: formModel, _sig: sig, profile: f.profile, limits: f.limits };
  _draft = { ..._view.profile, ...keep };
  _renderProfile();
  _renderAutofit(v.autofit || null);
  _schedulePoll();
}

/** Drop answered clicks; note when a load / unload was first seen (its elapsed). */
function _reconcile(v) {
  const now = Date.now();
  const waitS = _usage.load_wait_seconds || LOAD_WAIT_S;
  for (const m of catalogue(v)) {
    const key = _key(m);
    if (_pending[key] && pendingDone(_pending[key], m, now, waitS)) delete _pending[key];
    for (const st of ['loading', 'unloading']) {
      const k = `${key}:${st}`;
      if (m.state === st) _seen[k] = _seen[k] || now;
      else delete _seen[k];
    }
  }
  const ph = v.phase?.phase;
  if (ph === 'ready' || ph === 'failed') _restartSent = false;
  if (_restartAt && (ph === 'starting' || ph === 'restoring' || v.pending || !v.running)) _restartSeen = true;
  const back = v.running && !v.pending && ph === 'ready' && (_restartSeen || now - _restartAt > 4 * POLL_BUSY_MS);
  if (_restartAt && back) {
    const secs = Math.max(1, Math.round((now - _restartAt) / 1000));
    {
      const all = Storage.getJSON(RESTART_SECONDS_KEY, {}) || {};
      all[_hostId] = secs;
      Storage.setJSON(RESTART_SECONDS_KEY, all);
    }
    _restartAt = 0;
    _restartSeen = false;
  }
  if (ph === 'failed') { _restartAt = 0; _restartSeen = false; }
}

/** Busy (a load, an unload, a start, a click not answered): poll fast; else slowly while the window is shown. */
function _busyNow() {
  const v = _view;
  if (!v) return false;
  const ph = v.phase || {};
  const r = v.router || {};
  return Object.keys(_pending).length > 0 || !!_restartAt || (r.loading || []).length > 0 || (r.unloading || []).length > 0
    || ph.phase === 'starting' || ph.phase === 'restoring' || !!ph.restart_pending || (v.running && v.pending)
    || v.autofit?.state === 'retrying';
}

function _schedulePoll() {
  clearTimeout(_recheck);
  const polls = _usage.state_poll_ms || {};
  const ms = _busyNow() ? (polls.busy || POLL_BUSY_MS) : (polls.idle || POLL_IDLE_MS);
  const tab = _model;
  const host = _hostId;
  _recheck = setTimeout(() => {
    _recheck = null;
    if (!_body?.isConnected || _model !== tab || _hostId !== host || !_prof()) return;
    if (document.hidden || !isModelSettingsOpen()) { _schedulePoll(); return; }
    if (_busy === 'fit') { _schedulePoll(); return; }
    _loadProfile({ quiet: true });
  }, ms);
}

const _name = (key) => _display((_rows[_hostId] || []).find(r => r.id === key)) || key;

/** State of catalogue row ``m`` now (server + an unanswered click). */
function _stateOf(m) {
  return modelState(m, _view, _pending[_key(m)] || null,
    { words: _usage.model_states || STATE_WORDS, hint: _usage.file_missing_hint || '', name: _name });
}

/** Chip of a state: busy = spinner + elapsed (working chip), else the state pill. */
function _chipHtml(key, st) {
  const p = _pending[key];
  if (st.busy) {
    const since = p?.at || _seen[`${key}:${st.state}`] || (st.state === 'starting' && _restartAt) || Date.now();
    if (!p && !_seen[`${key}:${st.state}`] && st.state !== 'starting') _seen[`${key}:${st.state}`] = since;
    return chipHtml({ key: `model_host:${_hostId}:${key}`, kind: 'model_host', state: 'preparing', label: st.label,
      started_at: new Date(since).toISOString() }, { action: false, progress: false, compact: true });
  }
  return `<span class="status-chip is-compact" data-status-key="model_host:${_esc(_hostId)}:${_esc(key)}">${badgeHtml({ state: STATE_CHIP[st.state] || 'stopped', label: st.label, ended_at: '1' })}</span>`;
}

function _actionsHtml(m, st) {
  const key = _key(m);
  return modelActions(m, st, _view).map(a => `<button type="button" class="admin-btn-sm" data-ms-act="model-${a.act}" data-key="${_esc(key)}" title="${_esc(a.title)}">${_esc(a.label)}</button>`).join('');
}

/** One model's state row: name, state chip, what it waits for / what to do, its actions. */
function _stateRowHtml(m, { head = false } = {}) {
  const key = _key(m);
  const st = _stateOf(m);
  const tab = !head && (_rows[_hostId] || []).some(r => r.id === key);
  const pin = startPin(_view);
  const atStart = pin !== 'last_used' ? pin : (_view.startup?.next || _view._serverModel);
  const startup = key === atStart ? `<span class="admin-badge" data-ms-startup title="${_esc(startupText(_view, _name))}">${pin === key ? 'always at start' : 'loads at start'}</span>` : '';
  return `<span class="settings-label" title="${_esc(m.file || key)}">${head ? 'State' : _esc(_name(key))}</span>
    <span class="ms-chips" data-ms-state-slot data-ms-model-state="${_esc(st.state)}">${_chipHtml(key, st)}${startup}</span>
    <span class="ms-chips" data-ms-actions>${_actionsHtml(m, st)}${tab ? `<button type="button" class="admin-btn-sm" data-ms-goto="${_esc(key)}" title="This model's own settings">Settings</button>` : ''}</span>
    <span class="admin-toggle-sub ms-help${st.bad ? ' is-bad' : ''}" data-ms-state-detail${st.bad ? ' role="alert"' : ''}>${_esc(st.detail)}</span>`;
}

/** Server tab: every catalogue model, one state each, its valid actions. */
function _modelsHtml() {
  const rows = catalogue(_view);
  if (!rows.length) return '';
  const items = rows.map(m => `<div class="settings-row ms-row ms-model-state-row" data-ms-model-key="${_esc(_key(m))}">${_stateRowHtml(m)}</div>`).join('');
  const r = _view.router || {};
  const max = Number(_view._serverProfile?.models_max || r.models_max || 1);
  return `<div class="settings-col ms-chat-rows" data-ms-use-block="models">
    <div class="ms-sub-head">Models <span class="admin-toggle-sub">a request loads the model it names; ${max === 1 ? 'one at a time on the GPU' : `${max} at once on the GPU`}</span></div>
    ${items}
  </div>`;
}

/** Patch states in place (poll): rows, the model tab's head, status line, restart progress; no redraw. */
function _patchStates() {
  if (!_body || !_view) return;
  const put = (el, html) => {
    if (!el || el._msSig === html) return;
    el._msSig = html;
    el.innerHTML = html;
    mountChips(el);
  };
  for (const m of catalogue(_view)) {
    const key = _key(m);
    const row = _body.querySelector(`[data-ms-model-key="${CSS.escape(key)}"]`);
    if (row) put(row, _stateRowHtml(m));
  }
  const head = _body.querySelector('[data-ms-model-head]');
  if (head) {
    const m = catalogue(_view).find(x => _key(x) === head.dataset.msModelHead);
    if (m) { head.hidden = false; put(head, _stateRowHtml(m, { head: true })); }
  }
  const st = _statusText(_view);
  const line = _body.querySelector('[data-ms-status]');
  if (line) {
    line.dataset.msState = st.state;
    put(line, _statusLineHtml(st));
  }
  const again = _body.querySelector('[data-ms-start-again]');
  if (again) again.hidden = !st.startAgain;
  const pend = _body.querySelector('[data-ms-pending]');
  if (pend) pend.hidden = !_view.phase?.restart_pending;
  _renderApply();
}

/** Status line: a working chip while it starts / restarts, then the words. */
function _statusLineHtml(st) {
  const busy = st.state === 'restarting';
  const since = _restartAt || _seen.__start || (busy ? (_seen.__start = Date.now()) : 0);
  if (!busy) delete _seen.__start;
  const chip = busy ? chipHtml({ key: `model_host:${_hostId}:server`, kind: 'model_host', state: 'preparing', label: _restartAt ? 'Restarting…' : 'Starting…',
    started_at: new Date(since).toISOString() }, { action: false, progress: false, compact: true }) : '';
  const hint = busy && _restartAt ? ` · about ${_restartSeconds()} s` : '';
  return `${chip}<span>${_esc(st.text)}${_esc(hint)}</span>`;
}

/** Restart time: the last one measured here for this host, else the server's hint. */
function _restartSeconds() {
  const all = Storage.getJSON(RESTART_SECONDS_KEY, {}) || {};
  return Number(all[_hostId]) || _usage.restart_hint_seconds || RESTART_HINT_S;
}

function _restartLine() {
  if (!_view?.running) return 'The server is stopped: these apply at its next start.';
  return `Applying restarts the server (about ${_restartSeconds()} s). Replies in progress on every model stop; new requests wait until it is back.`;
}

/** Status line of the profile view: phase, router models (loaded / asleep / loading), the form's model. */
export function statusText(v, hostName = '', restartSent = false) {
  const run = v.running_profile || v.profile || {};
  const what = `${_k(run.max_context)} × ${run.concurrency ?? '?'} · vision ${run.vision ? 'on' : 'off'}`;
  const model = v.model?.id ? `${v.model.id} · ` : '';
  const ph = v.phase || {};
  const r = v.router || {};
  const name = hostName;
  const verb = restartSent || v.pending ? 'Restarting' : 'Starting';
  if (ph.phase === 'failed') {
    return { state: 'failed', startAgain: !!ph.start_limit,
      text: `${name}: ${ph.start_limit ? 'stopped: started too often' : 'last start failed'}${ph.reason ? ` (${ph.reason})` : ''} · settings apply on next start` };
  }
  if (ph.phase === 'restoring') return { state: 'restarting', text: `${name}: ${verb}… restoring ${ph.restored ?? '?'} of ${ph.restore_total ?? '?'} chats (${model}${what})` };
  if (ph.phase === 'starting') return { state: 'restarting', text: `${name}: ${verb}… loading the model (${model}${what})` };
  if (v.running && v.pending) return { state: 'restarting', text: `${name}: restarting with new settings… (${model}${what})` };
  if ((r.loading || []).length) return { state: 'restarting', text: `${name}: running · loading ${r.loading.join(', ')}…` };
  if (v.running) {
    const parts = [];
    if ((r.loaded || []).length) parts.push(`${r.loaded.join(', ')} loaded`);
    if ((r.sleeping || []).length) parts.push(`${r.sleeping.join(', ')} asleep`);
    if (!parts.length && Array.isArray(r.loaded)) parts.push('no model loaded');
    return { state: (r.loaded || []).length ? 'running' : 'asleep', text: `${name}: running · ${parts.length ? parts.join(' · ') : `${model}${what}`}` };
  }
  if (v.runtime === 'failed') return { state: 'failed', text: `${name}: last start failed · settings apply on next start` };
  return { state: 'idle', text: `${name}: stopped · the next request (or Load) starts it · settings apply on next start` };
}

function _statusText(v) {
  return statusText(v, _host()?.name || '', _restartSent);
}

function _imageHelp() {
  return `${imagePixels(_draft.vision_max_tokens)} per image${_draft.vision ? '' : ' (vision off)'}`;
}

function _formFamily() {
  const row = (_view?.models || []).find(m => (m.key || m.id) === _view?._formKey);
  return row?.family || _view?.model?.family || '';
}

/** A switch the current draft makes pointless (shown greyed, kept). */
function _gated(key) {
  if (key === 'sampled_mtp_drafts') return _draft?.spec !== 'mtp';
  if (key === 'dflash2_drafter_q4') return _draft?.spec !== 'dflash2';
  return false;
}

function _inactive(key) {
  if (_view?._formKey && _view._formKey !== _view._serverModel) return false;
  return (_view?.inactive_keys || []).includes(key) && _view.profile?.[key] === _draft?.[key];
}

// per-model engine switches a family must take (control view: row `options`; the startup model: `checks`)
const FAMILY_OPTION_KEYS = new Set(['prefill_cublas', 'gdn_state_fp16', 'adaptive_mtp', 'embedding_q4', 'lm_head_q6',
  'lm_head_draft', 'fast_prefill_kernel', 'cuda_graph_allowance_mib', 'embedding_residency', 'kv_lease_growth',
  'prefill_split_workspace_mib', 'gdn_value_tile', 'sampled_mtp_drafts', 'dflash2_drafter_q4', 'expert_cache_mib',
  'expert_residency', 'ngram_residency', 'kv_resident', 'expert_cache_warm_margin_mib', 'expert_cache_start_margin_mib',
  'expert_miss_staging_mib', 'expert_profile', 'expert_prefill_buffers', 'ngram_ram_mib', 'expert_span_share',
  'expert_group_share', 'expert_group_tokens', 'expert_device_span_reserve_mib', 'head_gather_mib',
  'host_cache_pin_reserve_mib']);
const NO_POOL_FAMILIES = new Set(['inkling2', 'qwen4_exp']);
function _offered(key) {
  if (key === 'embedding_table') return _embedHas('embedding_q4') || _embedHas('embedding_residency');
  if (key === 'kv_headroom_mib' && NO_POOL_FAMILIES.has(_formFamily())) return false;
  const row = (_view?.models || []).find(m => (m.key || m.id) === _view?._formKey);
  if (Array.isArray(row?.hidden_keys) && row.hidden_keys.includes(key)) return false;  // never used by its family
  if (!FAMILY_OPTION_KEYS.has(key)) return true;
  if (Array.isArray(row?.options)) return row.options.includes(key);
  const checks = _view?.checks || {};
  if (_view?._formKey === _view?._serverModel && Object.keys(checks).length) return key in checks;
  return true;
}

export const EMBED_CHOICES = [['gpu_q4', 'GPU (Q4)'], ['gpu_full', 'GPU (full)'], ['host', 'Host RAM']];

export function embeddingChoice(p) {
  if (p?.embedding_residency === 'host') return 'host';
  return p?.embedding_q4 ? 'gpu_q4' : 'gpu_full';
}

/** Choices a model offers; ``has(key)``: the model takes that key. */
export function embeddingChoices(has) {
  return EMBED_CHOICES.filter(([v]) => v === 'gpu_full' || has(v === 'gpu_q4' ? 'embedding_q4' : 'embedding_residency'));
}

export function embeddingKeys(choice, has) {
  const out = {};
  if (has('embedding_residency')) out.embedding_residency = choice === 'host' ? 'host' : 'device';
  if (has('embedding_q4')) out.embedding_q4 = choice === 'gpu_q4';
  return out;
}

function _embedHas(key) {
  return (_draft?.[key] !== undefined || _view?.profile?.[key] !== undefined) && _offered(key);
}

const _embedChanged = () => embeddingChoice(_draft) !== embeddingChoice(_view.profile);

function _embedHtml(label, help, more) {
  const val = embeddingChoice(_draft);
  const err = _fieldErr && ['embedding_q4', 'embedding_residency'].includes(_fieldErr.key) ? _fieldErr.text : '';
  const opts = embeddingChoices(_embedHas);
  return `<div class="settings-row ms-row${_embedChanged() ? ' is-changed' : ''}" data-ms-row="embedding_table">
    <label class="settings-label" for="ms-f-embedding_table">${_esc(label)}</label>
    <select class="settings-select" id="ms-f-embedding_table" data-ms-embed>${opts.map(([v, l]) => `<option value="${v}"${v === val ? ' selected' : ''}>${_esc(l)}</option>`).join('')}</select>
    <span class="admin-toggle-sub ms-help${err ? ' is-bad' : ''}" data-ms-help="embedding_table"${err ? ' role="alert"' : ''}>${_esc(err || help)}</span>
    ${more ? `<details class="fold ms-more admin-toggle-sub"><summary>More</summary><div>${_esc(more)}</div></details>` : ''}
  </div>`;
}

function _fieldHtml([key, label, kind, help, more]) {
  if (kind === 'embedding') return _offered(key) ? _embedHtml(label, help, more) : '';
  if (_draft[key] === undefined && _view.profile[key] === undefined) return '';
  if (!_offered(key)) return '';
  const lim = _view.limits?.[key] || {};
  const val = _draft[key];
  const changed = _view.profile[key] !== val;
  const id = `ms-f-${key}`;
  const off = (key === 'vision_max_tokens' && !_draft.vision) || _inactive(key) || _gated(key);
  const err = _fieldErr && _fieldErr.key === key ? _fieldErr.text : '';
  let input;
  if (kind === 'enum' || kind === 'kv') {
    const opts = (lim.values || []).length ? lim.values : [val];
    input = `<select class="settings-select" id="${id}" data-ms-field="${key}"${off && key !== 'kv_dtype' ? ' disabled' : ''}>${opts.map(o => `<option value="${_esc(o)}"${o === val ? ' selected' : ''}>${_esc(VALUE_LABELS[key]?.[o] || o)}</option>`).join('')}</select>`;
  } else if (kind === 'bool') {
    input = `<label class="admin-switch"><input type="checkbox" id="${id}" data-ms-field="${key}"${val ? ' checked' : ''}${off ? ' disabled' : ''}><span class="admin-slider"></span></label>`;
  } else if (kind === 'context') {
    input = `<input type="range" class="ms-range" id="${id}-range" aria-label="Context window slider" data-ms-field="${key}" min="${_esc(lim.min)}" max="${_esc(lim.max)}" step="1024" value="${_esc(val)}">
      <input type="number" class="settings-select settings-num" id="${id}" data-ms-field="${key}" min="${_esc(lim.min)}" max="${_esc(lim.max)}" step="${_esc(lim.step)}" value="${_esc(val)}">`;
    if (NO_POOL_FAMILIES.has(_formFamily())) {
      const n = Number(_draft.concurrency) || 1;
      help = `per request; each of the ${n} concurrent request${n === 1 ? '' : 's'} holds its own window`
        + (n > 1 ? ` (${(Number(val) * n).toLocaleString()} in all)` : '');
    }
    help = `${help}; model max ${Number(lim.max || 0).toLocaleString()}`;
  } else {
    const min = lim.zero ? 0 : lim.min;
    input = `<input type="number" class="settings-select settings-num" id="${id}" data-ms-field="${key}" min="${_esc(min)}" max="${_esc(lim.max)}" step="${_esc(lim.step)}" value="${_esc(val)}"${off ? ' disabled' : ''}>`;
    if (lim.zero && lim.min > 1) help = `${help} (0, or ${Number(lim.min).toLocaleString()}–${Number(lim.max).toLocaleString()})`;
  }
  if (key === 'vision_max_tokens') help = _imageHelp();
  if (_inactive(key)) help = `${help} · not used with these settings`;
  return `<div class="settings-row ms-row${changed ? ' is-changed' : ''}${off ? ' is-off' : ''}" data-ms-row="${key}">
    <label class="settings-label" for="${id}">${_esc(label)}</label>
    ${input}
    <span class="admin-toggle-sub ms-help${err ? ' is-bad' : ''}" data-ms-help="${key}"${err ? ' role="alert"' : ''}>${_esc(err || help)}</span>
    ${more ? `<details class="fold ms-more admin-toggle-sub"><summary>More</summary><div>${_esc(more)}</div></details>` : ''}
  </div>`;
}

function _renderProfile() {
  const box = _prof();
  if (!box || !_view) return;
  if (_view._formKey) _renderModelForm(box);
  else _renderServerProfile(box);
  _patchStates();
  _renderApply();
  _renderFit();
}

const _problemsHtml = () => ((_view.profile_problems || []).length ? `<div class="ms-status ms-problems" data-ms-state="failed" role="alert">profile.json on the GPU machine: ${_view.profile_problems.map(_esc).join('; ')}</div>` : '');
/** Every servable model's pinned host RAM at once vs the GPU machine (control view `host_memory.pinned_all`). */
function _pinnedAllHtml() {
  const pa = _view?.host_memory?.pinned_all;
  if (!pa?.warning) return '';
  const by = Object.entries(pa.by_model || {}).map(([k, v]) => `${k} ${Number(v).toLocaleString()} MiB`).join(', ');
  return `<div class="ms-status ms-problems" data-ms-state="failed" data-ms-pinned-all role="alert">${_esc(pa.warning)}${by ? `<div class="admin-toggle-sub">${_esc(by)}</div>` : ''}<div class="admin-toggle-sub">Lower Host cache on the model used least, or remove a catalogue entry kept only for rollback.</div></div>`;
}

const _pendingHtml = () => `<div class="ms-status" data-ms-state="restarting" data-ms-pending${_view.phase?.restart_pending ? '' : ' hidden'}>Change waits until the restart finishes; then one restart applies the latest settings.</div>`;

/** Engine build line (view `engine`): tag / describe, commit, built at. */
function _engineText(e) {
  if (!e || !Object.keys(e).length) return '';
  const what = e.describe || e.tag || e.image || '';
  const patched = e.patch_set ? `${(e.patches || []).length || 'with'} engine patch${(e.patches || []).length === 1 ? '' : 'es'} (p${e.patch_set})` : '';
  const bits = [what, e.commit && !what.includes(e.commit) ? `commit ${e.commit.slice(0, 12)}` : '', patched, e.built_at ? `built ${fmtDateTime(e.built_at) || e.built_at}` : ''].filter(Boolean);
  return bits.length ? `NInfer ${bits.join(' · ')}` : '';
}

/** "Starts with" row: Last used (default) or a pinned model; changed at once, read at the next start. */
function _startupHtml() {
  const rows = catalogue(_view);
  if (rows.length < 2 || !(_view.startup || 'startup_model' in (_view.profile || {}))) return '';
  const pin = startPin(_view);
  const last = _view.startup?.last_used?.model || _view.startup?.next;
  const opts = [['last_used', `Last used${last ? ` (${_name(last)})` : ''}`], ...rows.map(m => [_key(m), _name(_key(m))])];
  return `<div class="settings-col ms-fields"><div class="settings-row ms-row" data-ms-startup-row>
    <label class="settings-label" for="ms-startup">Starts with</label>
    <select class="settings-select" id="ms-startup" data-ms-startup-pick>${opts.map(([v, l]) => `<option value="${_esc(v)}"${v === pin ? ' selected' : ''}>${_esc(l)}</option>`).join('')}</select>
    <span class="admin-toggle-sub ms-help" data-ms-startup-text>${_esc(startupText(_view, _name))}; a settings change keeps the loaded model loaded</span>
  </div></div>`;
}

/** Server tab: status, engine, the Models list, router keys (one restart), last start. */
function _renderServerProfile(box) {
  const st = _statusText(_view);
  const engine = _engineText(_view.engine);
  const router = ROUTER_FIELDS.filter(([k]) => _draft[k] !== undefined || _view.profile[k] !== undefined);
  box.innerHTML = `<div class="ms-status" data-ms-status data-ms-state="${st.state}"></div>
    <div class="ms-actions" data-ms-start-again${st.startAgain ? '' : ' hidden'}><button type="button" class="admin-btn-add" data-ms-act="start-again" title="Clear the start limit and start the server (control endpoint: reset-failed + start)">Start again</button></div>
    ${_pendingHtml()}${_problemsHtml()}${_pinnedAllHtml()}
    ${engine ? `<div class="admin-toggle-sub" data-ms-engine>${_esc(engine)}</div>` : ''}
    ${_startupHtml()}
    ${_modelsHtml()}
    ${router.length ? `<div class="settings-col ms-fields" data-ms-use-block="router">
      <div class="ms-sub-head">Idle and loading <span class="admin-toggle-sub">the whole server</span></div>
      ${router.map(_fieldHtml).join('')}
    </div>
    <div class="admin-toggle-sub" data-ms-restart-note>${_esc(_restartLine())} Make several changes, then apply once.</div>
    <div class="ms-actions">
      <button type="button" class="admin-btn-sm" data-ms-act="reset">Reset</button>
      <span class="host-spacer"></span>
      <button type="button" class="admin-btn-add" data-ms-act="apply">Apply…</button>
    </div>
    <div class="ms-fit admin-toggle-sub" data-ms-fit></div>` : ''}
    <div class="ms-last">${_lastHtml(_view.memory)}</div>`;
  const hist = _body?.querySelector('[data-ms-history]');
  if (hist) hist.innerHTML = _historyHtml(_view.history) + forgetHtml('');
}

/** A model's tab: its server settings, the room estimate, Advanced, presets, one apply with one restart. */
function _renderModelForm(box) {
  const own = _view._formKey === _view._serverModel;
  const ed = _editing;
  const layout = fieldLayout(_formFamily());
  box.innerHTML = `<div class="ms-sub-head">Server settings for this model <span class="admin-toggle-sub">NInfer · applied together, one restart</span></div>
    ${_pendingHtml()}${_problemsHtml()}
    ${ed ? `<div class="ms-status" data-ms-state="restarting" data-ms-editing>Editing preset ${_esc(ed.name)}: change the values below, then Save preset. Nothing is applied.
      <div class="ms-actions"><button type="button" class="admin-btn-sm" data-ms-act="preset-edit-cancel">Cancel</button><span class="host-spacer"></span><button type="button" class="admin-btn-add" data-ms-act="preset-edit-save">Save preset</button></div></div>` : ''}
    <div class="settings-col ms-fields">
      <div class="settings-row ms-row ms-vision-row${_view.profile.vision !== _draft.vision ? ' is-changed' : ''}" data-ms-row="vision">
        <label class="settings-label" for="ms-f-vision">Vision (image input)</label>
        <label class="admin-switch" title="Start the model with its vision tower"><input type="checkbox" id="ms-f-vision" data-ms-field="vision"${_draft.vision ? ' checked' : ''}><span class="admin-slider"></span></label>
        <span class="admin-toggle-sub ms-help">${_draft.vision ? 'on: chats can send photos' : 'off: more VRAM for context'}</span>
      </div>
      ${_fieldHtml(['vision_max_tokens', IMAGE_LABEL, 'int', ''])}
      ${layout.main.map(k => _fieldHtml(FIELD_DEF[k])).join('')}
    </div>
    <div class="ms-room" data-ms-room-estimate></div>
    <div class="ms-status" data-ms-state="failed" data-ms-over role="alert" hidden></div>
    <div class="admin-toggle-sub ms-last-line is-bad" data-ms-host-ram role="alert" hidden></div>
    ${layout.folds.map(_foldHtml).join('')}
    ${ed ? '' : `<div class="admin-toggle-sub" data-ms-restart-note>${_esc(_restartLine())} Make several changes, then apply once; the model loaded now stays loaded after the restart.</div>
    <div class="ms-actions">
      <button type="button" class="admin-btn-sm" data-ms-act="fit" title="Stops the server about 30 s and test-starts these settings">Test fit</button>
      <button type="button" class="admin-btn-sm" data-ms-act="reset">Reset</button>
      <span class="host-spacer"></span>
      <button type="button" class="admin-btn-delete" data-ms-act="apply-anyway" hidden>Apply anyway</button>
      <button type="button" class="admin-btn-add" data-ms-act="apply">Apply…</button>
    </div>`}
    <div class="ms-fit admin-toggle-sub" data-ms-fit></div>
    <div class="ms-last">${_lastHtml(_formMemory())}</div>`;
  const hist = _body?.querySelector('[data-ms-history]');
  if (hist) hist.innerHTML = _historyHtml((_view.history || []).filter(h => !h.model || h.model === _view._formKey)) + forgetHtml(_view._formKey);
  _renderBuiltins();
  _renderSaved();
  _mountRoom();
}

const _foldOpen = {};
const _foldKey = (id) => `${_hostId}|${_view?._formKey || ''}|${id}`;

/** A field off its known default (FIELD_DEFAULTS); keys without one never count. */
function _offDefault(key) {
  return key in FIELD_DEFAULTS && _draft?.[key] !== undefined && String(_draft[key]) !== String(FIELD_DEFAULTS[key]);
}

const _keyChanged = (key) => (key === 'embedding_table' ? _embedChanged() : _view.profile[key] !== _draft[key]);

/** Summary words of a fold: how many of its shown fields are set off default / changed, else its note. */
function _foldMark(fold, shown) {
  const set = shown.filter(_offDefault).length;
  const changed = shown.filter(_keyChanged).length;
  const bits = [set ? `${set} set` : '', changed ? `${changed} changed` : ''].filter(Boolean);
  return { marked: bits.length > 0, text: bits.length ? `${fold.note} · ${bits.join(', ')}` : fold.note };
}

function _foldHtml(fold) {
  const rows = fold.keys.map(k => [k, _fieldHtml(FIELD_DEF[k])]).filter(([, h]) => h);
  if (!rows.length) return '';
  const mark = _foldMark(fold, rows.map(([k]) => k));
  const open = _foldOpen[_foldKey(fold.id)] ?? mark.marked;
  return `<details class="fold settings-advanced" data-ms-fold="${fold.id}"${open ? ' open' : ''}>
    <summary class="settings-advanced-summary">${_esc(fold.label)} <span class="admin-toggle-sub" data-ms-fold-mark>${_esc(mark.text)}</span></summary>
    <div class="settings-col ms-fields settings-advanced-body">${rows.map(([, h]) => h).join('')}</div>
  </details>`;
}

/** Re-count each fold's marks after an edit (rows stay; a fold with a new change opens unless closed by hand). */
function _markFolds() {
  const layout = fieldLayout(_formFamily());
  for (const el of _body?.querySelectorAll('[data-ms-fold]') || []) {
    const fold = layout.folds.find(f => f.id === el.dataset.msFold);
    if (!fold) continue;
    const shown = [...el.querySelectorAll('[data-ms-row]')].map(r => r.dataset.msRow);
    const mark = _foldMark(fold, shown);
    const span = el.querySelector('[data-ms-fold-mark]');
    if (span) span.textContent = mark.text;
  }
}

function _onFoldToggle(e) {
  const el = e.target;
  if (el?.dataset?.msFold && _view) _foldOpen[_foldKey(el.dataset.msFold)] = el.open;
}

/** M3's room estimator (static/js/models/roomEstimate.js: mountRoomEstimate / updateRoomEstimate) when present. */
let _roomMod;
function _mountRoom() {
  const el = _body?.querySelector('[data-ms-room-estimate]');
  if (!el || !_view) return;
  const args = { host: _hostId, model: _view._formKey, profile: { ..._draft } };
  const run = (mod) => {
    if (!mod?.mountRoomEstimate || !el.isConnected) return;
    if (!el._msWatch) {
      el._msWatch = new MutationObserver(() => _renderApply());
      el._msWatch.observe(el, { attributes: true, attributeFilter: ['data-verdict', 'class'] });
    }
    try { mod.mountRoomEstimate(el, args); } catch (_) { el.dataset.verdict = 'unknown'; }
    _renderApply();
  };
  if (_roomMod !== undefined) { if (_roomMod) run(_roomMod); else el.dataset.verdict = 'unknown'; return; }
  import('./roomEstimate.js').then((m) => { _roomMod = m; run(m); })
    .catch(() => { _roomMod = null; el.dataset.verdict = 'unknown'; _renderApply(); });
}

function _updateRoom() {
  const el = _body?.querySelector('[data-ms-room-estimate]');
  if (!el || !_roomMod?.updateRoomEstimate) return;
  try { _roomMod.updateRoomEstimate(el, { ..._draft }); } catch (_) { /* estimator off */ }
}

/** Newest plan of the form's model (router: models[].memory), else the view's last record. */
function _formMemory() {
  const key = _view?._formKey;
  const row = (_view?.models || []).find(m => (m.key || m.id) === key);
  return row?.memory || (key === _view?._serverModel ? _view?.memory : null) || null;
}

function _profileText(p) {
  if (!p) return '';
  const parts = [`${_k(p.max_context)} × ${p.concurrency ?? '?'}`];
  parts.push(p.vision ? `vision ${p.vision_max_tokens ?? '?'}` : 'no vision');
  if (p.device_state_slots) parts.push(`${p.device_state_slots} slot${p.device_state_slots === 1 ? '' : 's'}`);
  if (p.kv_dtype) parts.push(p.kv_dtype);
  return parts.join(' · ');
}

export function resultText(m) {
  if (!m) return '';
  if (m.fits === true) return `fits${m.kv_tokens ? `, KV pool ${_k(m.kv_tokens)} tokens` : ''}${m.slack_mib != null ? `, ${m.slack_mib} MiB spare` : ''}`;
  if (m.fits === false) return m.short_mib != null ? `did not fit, ${m.short_mib} MiB short` : 'did not fit (out of memory)';
  return `did not start${m.error ? `: ${m.error}` : ''}`;
}
const _resultText = resultText;

function _lastHtml(m) {
  if (!m) return '<div class="admin-toggle-sub">No start measured yet. Test fit measures one.</div>';
  const what = { fit: 'test fit', load: 'load', start: 'start' }[m.source] || 'start';
  const bits = [['weights', m.weights_mib], ['KV', m.text_kv_mib], ['KV headroom', m.kv_headroom_mib], ['workspace', m.workspace_mib],
    ['graphs', m.cuda_graph_measured_mib ?? m.cuda_graph_mib], ['free after start', m.free_after_start_mib], ['host cache', m.host_cache_budget_mib]]
    .filter(([, n]) => n != null).map(([l, n]) => `${l} ${n}`).join(' · ');
  return `<div class="admin-toggle-sub ms-last-line${m.fits === true ? '' : ' is-bad'}">Last ${what}${m.model ? ` of ${_esc(m.model)}` : ''}${m.at ? ` ${_esc(fmtDateTime(m.at) || m.at)}` : ''}: ${_esc(_resultText(m))}${m.kv_capacity_mode ? ` (${_esc(m.kv_capacity_mode)} pool)` : ''}${bits ? ` · ${_esc(bits)} MiB` : ''}</div>`;
}

function _historyHtml(hist) {
  if (!hist || !hist.length) return '';
  const rows = hist.slice(0, 12).map(h => `<li><span class="ms-hist-at">${_esc(fmtDateTime(h.at))}</span> ${_esc({ fit: 'fit', load: 'load' }[h.source] || 'start')}${h.model ? ` ${_esc(h.model)}` : ''} · ${_esc(_profileText(h.profile))} → <span class="${h.fits === true ? '' : 'is-bad'}">${_esc(_resultText(h))}</span></li>`).join('');
  return `<details class="ms-history"><summary>History (${hist.length})</summary><ul>${rows}</ul></details>`;
}

export function forgetHtml(key) {
  const label = key ? 'Forget fit history…' : 'Forget all fit history…';
  const help = key ? "the memory estimate relearns this model from its next starts"
    : "the memory estimate relearns every model from its next starts";
  return `<div class="settings-row ms-row" data-ms-forget>
    <span class="settings-label">Fit history</span>
    <button type="button" class="admin-btn-sm" data-ms-act="history-forget" data-key="${_esc(key || '')}" title="Move the measured starts, loads and test fits aside on the server; Undo restores them">${label}</button>
    <span class="admin-toggle-sub ms-help">${help}</span>
  </div>`;
}

export function forgetConfirmText(key, name = key) {
  const what = key ? `${name}'s measured starts, loads and test fits` : "every model's measured starts, loads and test fits";
  return `${key ? `Forget the fit history of ${name}?` : 'Forget all fit history?'}\n\n`
    + `${what[0].toUpperCase()}${what.slice(1)} are moved aside on the server. The estimator relearns from the next starts; `
    + 'until then the memory estimate shows parts as estimated or not yet measured. Undo restores them.';
}

export function forgottenText(n, key, name = key) {
  if (!n) return key ? `No fit history of ${name} to forget` : 'No fit history to forget';
  return `Forgot ${n} fit record${n === 1 ? '' : 's'}${key ? ` of ${name}` : ''}`;
}

async function _forgetHistory(key) {
  if (_busy) return;
  const host = _hostId;
  const ok = await uiModule.styledConfirm(forgetConfirmText(key, _name(key)), { confirmText: 'Forget', danger: true, title: 'Fit history' });
  if (!ok) return;
  _busy = 'forget';
  let out;
  try {
    out = await apiJson(`/api/model-hosts/${encodeURIComponent(host)}/history/forget`, { body: key ? { model: key } : {} });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
  } catch (err) {
    _busy = '';
    uiModule.showToast(errorText(err, 'Could not forget the fit history.'), { kind: 'error' });
    return;
  }
  _busy = '';
  const msg = forgottenText(out.forgotten, key, _name(key));
  if (out.batch) {
    uiModule.undoToastFor(msg, async () => {
      try {
        const back = await apiJson(`/api/model-hosts/${encodeURIComponent(host)}/history/restore`, { body: { batch: out.batch } });
        if (back.ok === false) throw new Error(back.error || 'Not supported');
        uiModule.showToast(`Fit history back (${back.restored} record${back.restored === 1 ? '' : 's'})`);
      } catch (err) {
        uiModule.showToast(errorText(err, 'Could not restore the fit history.'), { kind: 'error' });
      }
      if (_hostId === host) await _loadProfile({ keepDraft: true });
    });
  } else {
    uiModule.showToast(msg);
  }
  if (_hostId === host) await _loadProfile({ keepDraft: true });
}

/** The room estimate's answer: wont_fit blocks Apply (Apply anyway overrides) and says by how much. */
function _roomVerdict() {
  const el = _body?.querySelector('[data-ms-room-estimate]');
  if (!el) return null;
  return { verdict: el.dataset.verdict || '', stale: el.classList.contains('is-stale'), room: _roomMod?.roomEstimateOf?.(el) || null };
}

/** How far over: the engine's own refusal numbers when the records have them, else the estimate. */
function _overMib(room) {
  if (room?.engine_check?.short_mib) return room.engine_check.short_mib;
  return room?.free_mib != null && room.free_mib < 0 ? -room.free_mib : null;
}

export function overText(room) {
  if (!room) return "Won't fit on the GPU.";
  const by = _overMib(room);
  const over = by ? ` by about ${_mib(by)}` : '';
  const ctx = room.max_context_that_fits;
  if (ctx === 0) return `Won't fit on the GPU${over}: no context fits with these settings. Change speculative decoding, concurrent requests or the KV cache mode. Test fit measures it; Apply anyway overrides.`;
  return `Won't fit on the GPU${over}. Lower the context window or concurrent requests${ctx ? ` (most context that fits: ${_k(ctx)})` : ''}, or turn vision off. Test fit measures it; Apply anyway overrides.`;
}

function _renderApply() {
  if (!_body) return;
  const apply = _body.querySelector('[data-ms-act="apply"]');
  const anyway = _body.querySelector('[data-ms-act="apply-anyway"]');
  const changed = changedKeys(_draft, _view?.profile).length > 0;
  const r = _roomVerdict();
  if (!r) {
    if (apply) { apply.disabled = !!_busy || !changed; apply.title = changed ? 'Write these settings and restart the server' : 'Nothing changed'; }
    return;
  }
  const waiting = !r.verdict || (r.stale && changed);
  const wont = r.verdict === 'wont_fit';
  const over = _body.querySelector('[data-ms-over]');
  if (over) {
    over.hidden = !wont;
    if (wont) over.textContent = overText(r.room);
  }
  const ram = _body.querySelector('[data-ms-host-ram]');
  if (ram) {
    const h = r.room?.host_ram;
    ram.hidden = !h?.warn;
    ram.textContent = h?.warn ? h.text : '';
  }
  if (apply) {
    apply.disabled = !!_busy || !changed || wont || waiting;
    apply.title = wont ? "The estimate says these settings won't fit; Test fit measures it, Apply anyway overrides"
      : (waiting && changed ? 'Estimating…' : (changed ? 'Write these settings and restart the server' : 'Nothing changed'));
  }
  if (anyway) { anyway.hidden = !(wont && changed); anyway.disabled = !!_busy; }
  const fitBtn = _body.querySelector('[data-ms-act="fit"]');
  if (fitBtn) fitBtn.disabled = !!_busy;
}

function _renderFit() {
  const box = _body?.querySelector('[data-ms-fit]');
  if (!box) return;
  if (_busy === 'fit') { box.textContent = 'Test fit running: the server is stopped meanwhile (about 15-60 s)…'; return; }
  if (!_fit) { box.textContent = ''; return; }
  const same = JSON.stringify(_fit.profile) === JSON.stringify(_draft);
  box.classList.toggle('is-bad', !_fit.result.fits);
  box.textContent = `Test fit${same ? '' : ' (other settings)'}: ${_resultText(_fit.result)}${_fit.result.needs_mib != null ? ` · needs ${_mib(_fit.result.needs_mib)} of ${_mib(_fit.result.available_mib)}` : ''}${_fit.result.error ? ` · ${_fit.result.error}` : ''}`;
}

function _snap(key, raw) {
  const lim = _view.limits?.[key] || {};
  let n = parseInt(raw, 10);
  if (!Number.isFinite(n)) n = _view.profile[key] ?? lim.min ?? 0;
  if (lim.zero && n <= 0) return 0;
  const step = lim.step || 1;
  const lo = lim.min ?? 0;
  n = lo + Math.round((n - lo) / step) * step;
  if (lim.max) n = Math.min(n, lim.max - ((lim.max - lo) % step));
  return Math.max(lo, n);
}

function _onInput(e) {
  const pick = e.target.closest('[data-ms-startup-pick]');
  if (pick) { if (e.type === 'change') _setStartup(pick.value); return; }
  const model = e.target.closest('[data-ms-model]');
  if (model) { if (e.type === 'change') _saveModel(model); return; }
  const hopt = e.target.closest('[data-ms-host-opt]');
  if (hopt) { if (e.type === 'change') _saveHostOpt(hopt); return; }
  const use = e.target.closest('[data-ms-use]');
  if (use) { if (e.type === 'change') _saveUse(use); return; }
  const emb = e.target.closest('[data-ms-embed]');
  if (emb) {
    if (e.type !== 'change' || !_view) return;
    Object.assign(_draft, embeddingKeys(emb.value, _embedHas));
    if (['embedding_q4', 'embedding_residency'].includes(_fieldErr?.key)) { _fieldErr = null; _renderProfile(); }
    _syncFields();
    return;
  }
  const f = e.target.closest('[data-ms-field]');
  if (!f || !_view) return;
  const key = f.dataset.msField;
  let value;
  if (f.type === 'checkbox') value = f.checked;
  else if (f.tagName === 'SELECT') value = f.value;
  else if (e.type === 'input' && f.type === 'number') return;
  else value = _snap(key, f.value);
  if (_draft[key] === value) { if (String(f.value) !== String(value)) f.value = value; return; }
  _draft[key] = value;
  if (_fieldErr?.key === key) { _fieldErr = null; _renderProfile(); }
  _syncFields();
}

function _syncFields() {
  if (!_body) return;
  for (const el of _body.querySelectorAll('[data-ms-field]')) {
    const key = el.dataset.msField;
    if (el.type === 'checkbox') el.checked = !!_draft[key];
    else if (String(el.value) !== String(_draft[key])) el.value = _draft[key];
  }
  for (const row of _body.querySelectorAll('[data-ms-row]')) {
    const key = row.dataset.msRow;
    row.classList.toggle('is-changed', key === 'embedding_table' ? _embedChanged() : _view.profile[key] !== _draft[key]);
  }
  _markFolds();
  const embed = _body.querySelector('[data-ms-embed]');
  if (embed && embed.value !== embeddingChoice(_draft)) embed.value = embeddingChoice(_draft);
  _body.querySelector('[data-ms-row="vision_max_tokens"]')?.classList.toggle('is-off', !_draft.vision);
  for (const key of ['sampled_mtp_drafts', 'dflash2_drafter_q4']) {
    const box = _body.querySelector(`#ms-f-${key}`);
    if (box) { box.disabled = _gated(key); box.closest('[data-ms-row]')?.classList.toggle('is-off', box.disabled); }
  }
  const img = _body.querySelector('#ms-f-vision_max_tokens');
  if (img) img.disabled = !_draft.vision;
  const help = _body.querySelector('[data-ms-help="vision_max_tokens"]');
  if (help) help.textContent = _imageHelp();
  const vhelp = _body.querySelector('[data-ms-row="vision"] .ms-help');
  if (vhelp) vhelp.textContent = _draft.vision ? 'on: chats can send photos' : 'off: more VRAM for context';
  _renderFit();
  _renderApply();
  _updateRoom();
}

function _describe(changes) {
  const labels = Object.fromEntries([...FIELDS, ...ROUTER_FIELDS, ...ADV_FIELDS].map(([k, l]) => [k, l]));
  labels.vision = 'Vision';
  labels.vision_max_tokens = IMAGE_LABEL;
  labels.model = 'Model';
  labels.embedding_q4 = 'Embedding table Q4';
  labels.embedding_residency = 'Embedding table place';
  return Object.entries(changes).map(([k, v]) => {
    const old = k === 'model' ? _view._serverModel : _view.profile[k];
    const fmt = (x) => (typeof x === 'boolean' ? (x ? 'on' : 'off') : (k === 'max_context' ? Number(x).toLocaleString() : x));
    return `${labels[k] || k}: ${fmt(old)} → ${fmt(v)}`;
  }).join('\n');
}

async function _apply({ anyway = false } = {}) {
  const changes = _changes();
  if (!Object.keys(changes).length) return;
  const room = _roomVerdict()?.room;
  const show = { ...changes };
  delete show.model;
  let msg = `${_describe(show)}\n\n`;
  if (anyway) msg += `The estimate says this is too big${_overMib(room) ? ` by about ${_mib(_overMib(room))}` : ''}. NInfer refuses to start when it does not fit; the server then stays down until the settings change.\n\n`;
  msg += _restartLine();
  const ok = await uiModule.styledConfirm(msg, { confirmText: anyway ? 'Apply anyway' : (_view.running ? 'Apply and restart' : 'Apply'), danger: anyway, title: _view._formKey ? `Settings of ${_name(_view._formKey)}` : 'Server settings' });
  if (!ok) return;
  await _post(changes);
}

async function _post(changes) {
  _busy = 'apply';
  _renderApply();
  try {
    if (_view?._formKey && _view._formKey !== _view._serverModel && !changes.model && Object.keys(changes).length) {
      changes = { ...changes, model: _view._formKey };
    }
    const out = await apiJson(_api(), { body: changes });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    if (out.restarting) { _restartSent = true; _restartAt = Date.now(); _restartSeen = false; }
    if (out.context_cleared) {
      const host = _host();
      if (host?.options) host.options.context_window = 0;
      _body?.querySelector('[data-ms-ctx-warn]')?.remove();
    }
    _fieldErr = null;
    const sw = out.switched;
    if (sw?.loading && sw.to) _pending[sw.to] = { action: 'load', at: Date.now(), swap: swapText(_view, sw.to, _name), error0: '' };
    const swText = sw ? ` · ${_name(sw.to)}: ${sw.restored ? 'its last settings' : 'its first values'}${(sw.reset || []).length ? `; reset for this model: ${sw.reset.join(', ')}` : ''}${sw.loading ? '; loading it now' : ''}` : '';
    uiModule.showToast((out.restart_pending ? 'Settings saved; the change waits until the restart finishes'
      : (out.restarting ? `Settings saved; the server is restarting (about ${_restartSeconds()} s)` : 'Settings saved; they apply on next start')) + swText);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Could not apply the settings.'), { kind: 'error' });
    _busy = '';
    const field = err?.data?.field;
    if (field && _body?.querySelector(`[data-ms-row="${field}"]`)) {
      _fieldErr = { key: field, text: err.message };
      _renderProfile();
      _body.querySelector(`[data-ms-row="${field}"]`)?.closest('details')?.setAttribute('open', '');
      return;
    }
    _renderApply();
    const box = _body?.querySelector('[data-ms-fit]');
    if (box) { box.textContent = err.message; box.classList.add('is-bad'); }
    return;
  }
  _busy = '';
  await _loadProfile();
}

/** Load / Wake / Sleep / Unload one model: busy at once (working chip), the server's state ends it. */
async function _modelAction(key, action) {
  if (!key || _pending[key] || !_view) return;
  const m = catalogue(_view).find(x => _key(x) === key);
  const swap = action === 'load' || action === 'wake' ? swapText(_view, key, _name) : '';
  _pending[key] = { action, at: Date.now(), swap, error0: m?.error || '' };
  _patchStates();
  const who = _name(key);
  if (action === 'load' || action === 'wake') {
    uiModule.showToast(`${action === 'wake' ? 'Waking' : 'Loading'} ${who}${swap ? ` — ${swap}` : (!_view.running ? ' — the server starts first' : '')}`);
  }
  try {
    const out = action === 'sleep'
      ? await apiJson(_api('/sleep'), { body: { model: key } })
      : await apiJson(_api('/model'), { body: { model: key, action: action === 'wake' ? 'load' : action } });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    if (action === 'sleep') uiModule.showToast(`${who} is asleep; the next request wakes it`);
  } catch (err) {
    delete _pending[key];
    _patchStates();
    const head = _body?.querySelector(`[data-ms-model-key="${CSS.escape(key)}"] [data-ms-state-detail], [data-ms-model-head="${CSS.escape(key)}"] [data-ms-state-detail]`);
    if (head) { head.textContent = errorText(err, 'The server refused.'); head.classList.add('is-bad'); head._msSig = null; }
    uiModule.showToast(errorText(err, 'The server refused.'), { kind: 'error' });
    _schedulePoll();
    return;
  }
  await _loadProfile({ quiet: true });
}

/** Which model a start loads: 'last_used' or a catalogue key (a pin). Read at the next start: no restart. */
async function _setStartup(value) {
  if (!_view) return;
  try {
    const out = await apiJson(_api(), { body: { startup_model: value } });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    uiModule.showToast(value === 'last_used' ? 'The server starts with the model that served last'
      : `The server always starts with ${_name(value)}`);
  } catch (err) {
    uiModule.showToast(errorText(err, 'Could not change the startup model.'), { kind: 'error' });
  }
  await _loadProfile({ quiet: true });
}

async function _startAgain() {
  _busy = 'start';
  try {
    const out = await apiJson(_api('/start'), { body: {} });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    _restartSent = false;
    uiModule.showToast('Starting the server again');
  } catch (err) {
    uiModule.showToast(errorText(err, 'Could not start the server.'), { kind: 'error' });
  }
  _busy = '';
  await _loadProfile();
}

async function _testFit() {
  const ok = await uiModule.styledConfirm('Test fit?\n\nThis stops the model server for about 30 s (sessions are saved), test-starts these settings in a throwaway server, then starts the real one again. A reply in progress is cut off.',
    { confirmText: 'Test fit', title: 'Server settings' });
  if (!ok) return;
  const profile = { ..._draft };
  _busy = 'fit';
  _renderApply();
  _renderFit();
  try {
    const out = await apiJson(_api('/fit'), { body: _view?._formKey ? { ...profile, model: _view._formKey } : profile });
    if (out.ok === false) throw new Error(out.error || 'Not supported');
    _fit = { profile, result: out.fit };
  } catch (err) {
    _fit = null;
    _busy = '';
    _renderApply();
    const box = _body?.querySelector('[data-ms-fit]');
    if (box) { box.textContent = errorText(err, 'The test fit failed.'); box.classList.add('is-bad'); }
    return;
  }
  _busy = '';
  _renderFit();
  _mountRoom();
}

function _onClick(e) {
  const go = e.target.closest('[data-ms-goto]');
  if (go) { _select(_group, go.dataset.msGoto); return; }
  const btn = e.target.closest('[data-ms-act]');
  const act = btn?.dataset.msAct;
  if (!act) return;
  if (act === 'reload-all') _load();
  else if (act === 'reload') _loadProfile();
  else if (act === 'wake') _loadProfile({ wake: true });
  else if (act === 'reset' && _view) { _draft = { ..._view.profile }; _syncFields(); }
  else if (act === 'apply') _apply();
  else if (act === 'apply-anyway') _apply({ anyway: true });
  else if (act === 'fit') _testFit();
  else if (act === 'start-again') _startAgain();
  else if (act === 'model-load' || act === 'model-wake' || act === 'model-sleep' || act === 'model-unload') _modelAction(btn.dataset.key, act.slice(6));
  else if (act === 'model-pin') _setStartup(btn.dataset.key);
  else if (act === 'model-unpin') _setStartup('last_used');
  else if (act === 'autofit-full') _autofitFull();
  else if (act === 'autofit-dismiss') _autofitDismiss();
  else if (act === 'history-forget') _forgetHistory(btn.dataset.key || '');
  else if (act === 'preset-save') _presetSave();
  else if (act === 'preset-apply') _presetApply(btn.dataset.preset, !!btn.dataset.builtin);
  else if (act === 'preset-edit') _presetEdit(btn.dataset.preset, !!btn.dataset.builtin);
  else if (act === 'preset-edit-save') _presetEditSave();
  else if (act === 'preset-edit-cancel') _presetEditCancel();
  else if (act === 'preset-reset') _presetReset(btn.dataset.preset);
  else if (act === 'preset-rename') _presetRename(btn.dataset.preset);
  else if (act === 'preset-delete') _presetDelete(btn.dataset.preset);
  else if (act === 'slots-reset') _slotsReset();
  else if (act === 'sampling-reset') _saveSampling(btn.dataset.field, '');
  else if (act === 'server' || act === 'to-server') _select(_group, '');
  else if (act === 'shown-list') _openShownList(_group);
  else if (act === 'clear-context') {
    const host = _host();
    if (host) _patchHost(host, { context_window: 0 }).then(ok => { if (ok) btn.closest('[data-ms-ctx-warn]')?.remove(); });
  } else if (act === 'host-settings') {
    import('./hosts.js').then(m => m.openHostSettings(btn.dataset.host, { source: btn })).catch(err => uiModule.showToast(errorText(err, 'Could not open the host settings.'), { kind: 'error' }));
  } else if (act === 'roles') {
    import('../settings/toolPages.js?v=20261027b9').then(m => m.openSetting({ tab: 'roles', keys: [] })).catch(err => uiModule.showToast(errorText(err, 'Could not open Settings.'), { kind: 'error' }));
  }
}

window.addEventListener('ge:model-endpoints-updated', () => { if (_loaded && _body?.isConnected) _load({ quiet: true }); });

window.modelSettings = { open: openModelSettings, close: closeModelSettings, isOpen: isModelSettingsOpen };

export default { openModelSettings, openModelSettingsForChat, openModelTab, closeModelSettings, isModelSettingsOpen, toggleModelSettings };
