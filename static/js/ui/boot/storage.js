export const KEYS = {
  THEME: 'outis-theme',
  TOGGLES: 'outis-toggles',
  CURRENT_SESSION: 'currentSessionId',
  MODELS_EXPANDED: 'outis-model-expanded',
  MODEL_ENDPOINTS: 'outis-model-endpoints',
  MODEL_SELECTED: 'outis-selected-model',
  SORT_ORDER: 'outis-sessions-sort',
  CHAT_SEARCH_SCOPE: 'outis-search-scope',
  INCOGNITO: 'outis-incognito',
  RAG_ACTIVE: 'outis-rag-active',
  MCP_ACTIVE: 'outis-mcp-active',
  ADMIN_LAST_TAB: 'admin-last-tab',
  DENSITY: 'outis-density',
  UI_SCALE: 'outis-ui-scale',
  WORKSPACE: 'outis-workspace',
  GALLERY_ACTIVE_EDITOR: 'outis-gallery-active-editor-v1',
};

// One helper set per Web Storage area; `area()` resolves lazily (global may be missing or throw).
function _area(area, label) {
  const fb = (fallback) => (fallback !== undefined ? fallback : null);
  const api = {
    /** Parsed JSON; fallback on error. */
    getJSON(key, fallback) {
      try {
        const raw = area().getItem(key);
        if (raw === null) return fb(fallback);
        return JSON.parse(raw);
      } catch (e) {
        console.warn('[Storage] Failed to parse ' + label + 'key "' + key + '":', e.message);
        return fb(fallback);
      }
    },
    /** Store value as JSON; false when storage refused it. */
    setJSON(key, value) {
      try {
        area().setItem(key, JSON.stringify(value));
        return true;
      } catch (e) {
        console.warn('[Storage] Failed to set ' + label + 'key "' + key + '":', e.message);
        return false;
      }
    },
    get(key, fallback) {
      try {
        const val = area().getItem(key);
        return val !== null ? val : fb(fallback);
      } catch (e) {
        return fb(fallback);
      }
    },
    /** Store string; false when storage refused it. */
    set(key, value) {
      try {
        area().setItem(key, value);
        return true;
      } catch (e) {
        console.warn('[Storage] Failed to set ' + label + 'key "' + key + '":', e.message);
        return false;
      }
    },
    remove(key) {
      try {
        area().removeItem(key);
        return true;
      } catch (e) {
        return false;
      }
    },
    /** '1' / 'true' -> true, '0' / 'false' -> false; anything else (or missing) -> fallback. */
    getBool(key, fallback = false) {
      const raw = api.get(key);
      if (raw === '1' || raw === 'true') return true;
      if (raw === '0' || raw === 'false') return false;
      return fallback;
    },
    /** Store boolean as '1' / '0'. */
    setBool(key, value) {
      return api.set(key, value ? '1' : '0');
    },
    /** Finite number from the stored string; fallback when missing or not a number. */
    getNum(key, fallback = null) {
      const raw = api.get(key);
      if (raw === null || raw === '') return fallback;
      const n = Number(raw);
      return Number.isFinite(n) ? n : fallback;
    },
    /** JSON read-modify-write: stores and returns fn(current). */
    update(key, fn, fallback) {
      const next = fn(api.getJSON(key, fallback));
      api.setJSON(key, next);
      return next;
    },
    /** All stored keys; [] when storage is unavailable. */
    keys() {
      try {
        const st = area();
        const out = [];
        for (let i = 0; i < st.length; i++) {
          const k = st.key(i);
          if (k !== null) out.push(k);
        }
        return out;
      } catch (e) {
        return [];
      }
    },
    /** False when the area is missing or blocked. */
    available() {
      try {
        return typeof area().length === 'number';
      } catch (e) {
        return false;
      }
    },
    /** Drop every key in this area; false when storage refused it. */
    clear() {
      try {
        area().clear();
        return true;
      } catch (e) {
        return false;
      }
    },
  };
  return api;
}

const _local = _area(() => localStorage, '');
/** Same helpers over sessionStorage (per tab, gone when the tab closes). */
export const session = _area(() => sessionStorage, 'session ');

export const { getJSON, setJSON, get, set, remove, getBool, setBool, getNum, update, keys } = _local;


export function loadToggleState() {
  return getJSON(KEYS.TOGGLES, {});
}

export function saveToggleState(state) {
  setJSON(KEYS.TOGGLES, state);
}

export function getToggle(name, fallback) {
  const state = loadToggleState();
  return state[name] !== undefined ? state[name] : (fallback !== undefined ? fallback : false);
}

export function setToggle(name, value) {
  const state = loadToggleState();
  state[name] = value;
  saveToggleState(state);
}

const Storage = {
  KEYS,
  session,
  getJSON,
  setJSON,
  get,
  set,
  remove,
  getBool,
  setBool,
  getNum,
  update,
  keys,
  loadToggleState,
  saveToggleState,
  getToggle,
  setToggle
};

export default Storage;
