/** Search settings: active provider from admin settings. */

import { getSettings, invalidateSettings } from '../ui/boot/appConfig.js';

let _provider = 'searxng';
let _loaded = false;

export function init() {
  _fetchProvider();
}

async function _fetchProvider() {
  try {
    const s = await getSettings();
    _provider = s.search_provider || 'searxng';
    _loaded = true;
  } catch (e) { /* keep default */ }
}

export function getCurrentProvider() {
  return _provider;
}

const _labels = {
  searxng: 'SearXNG', brave: 'Brave', duckduckgo: 'DuckDuckGo',
  google_pse: 'Google', tavily: 'Tavily', serper: 'Serper', you_com: 'You.com',
  disabled: 'search (disabled)',
  auto: 'web search',
};

export function getProviderLabel() {
  return _labels[_provider] || _provider;
}

/** Re-fetch after admin saves settings. */
export function refresh() {
  // Drop shared snapshot: must see fresh write.
  invalidateSettings();
  _fetchProvider();
}

const searchModule = {
  init,
  getCurrentProvider,
  getProviderLabel,
  refresh
};

export default searchModule;
