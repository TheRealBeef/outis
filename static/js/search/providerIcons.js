import { icon } from '../ui/widgets/icons.js';
export const SEARCH_PROVIDER_LOGOS = {
  searxng: icon('brand-searxng', { size: null }),
  duckduckgo: icon('brand-duckduckgo', { size: null }),
  brave: icon('brand-brave', { size: null }),
  google_pse: icon('brand-google-2', { size: null }),
  tavily: icon('brand-tavily', { size: null }),
  serper: icon('brand-serper', { size: null }),
  you_com: icon('brand-you-com', { size: null }),
  auto: icon('search-auto', { size: null }),
  disabled: icon('search-off', { size: null }),
};

export function searchProviderLogo(provider) {
  const key = provider === 'google' ? 'google_pse' : provider;
  return SEARCH_PROVIDER_LOGOS[key] || '';
}
