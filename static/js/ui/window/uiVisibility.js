export const UI_VIS_STORAGE_KEY = 'outis-ui-visibility';

export const UI_VIS_MAP = {
  'chat-meta':           '.chat-meta-overlay',
  'welcome-text':        '.welcome-name, .welcome-sub, #welcome-tip',
  'home-dashboard':      '#home-dashboard',
  'incognito-btn':       '.incognito-btn',
  'web-toggle-btn':      '#web-toggle-btn',
  'doc-toggle-btn':      '#overflow-doc-btn',
  'bash-toggle-btn':     '#bash-toggle-btn',
  'overflow-plus-btn':   '.overflow-wrapper',
  'preset-mini-btn':     '#overflow-preset-btn',
  'attach-btn':          '#overflow-attach-btn',
};

export const UI_VIS_DEFAULT_OFF = new Set(['text-emojis', 'chat-fullwidth']);

/** Visibility key of registry window `key` (Appearance > Windows). */
export const windowVisKey = (key) => `window-${key}`;

/** One key's visibility. */
export const isVisKeyShown = (key, state = {}) =>
  key in state ? state[key] !== false : !UI_VIS_DEFAULT_OFF.has(key);

/** Window `key` shown on stripes, menus and the palette (hidden windows still open by /open). */
export const isWindowVisible = (key, state = {}) => isVisKeyShown(windowVisKey(key), state);

/** Home dashboard switch on (Appearance > Chat). */
export const homeDashboardShown = () =>
  isVisKeyShown('home-dashboard', typeof window !== 'undefined' && window.loadUIVis ? window.loadUIVis() : {});

/**
 * Resolve selectors to visible / hidden. Pure.
 * @param {Record<string, boolean>} state
 * @returns {Record<string, boolean>} selector → visible
 */
export const resolveVisibility = (state = {}) => {
  const out = {};
  for (const [key, selector] of Object.entries(UI_VIS_MAP)) out[selector] = isVisKeyShown(key, state);
  return out;
};
