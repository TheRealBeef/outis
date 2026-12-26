import uiModule from '../ui/widgets/ui.js?v=20261027b9';

/**
 * @param {object} options
 * @param {(tab: string) => void} options.openSettings  Settings open() entry point
 */
export function handleSettingsOauthReturn({ openSettings } = {}) {
  const sp = new URLSearchParams(window.location.search);
  if (!sp.has('email_oauth_success') && !sp.has('email_oauth_error')) return;
  const clean = window.location.pathname + window.location.hash;
  window.history.replaceState(null, '', clean);
  const success = sp.has('email_oauth_success');
  const errMsg = sp.get('email_oauth_error') || '';

  function _showResult() {
    openSettings('integrations');
    if (success) uiModule.showToast('Google account connected: email is ready', { duration: 5000, leadingIcon: 'check', source: 'Settings' });
    else uiModule.showError(`Google sign-in failed: ${errMsg || 'unknown error'}`, { source: 'Settings' });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _showResult, { once: true });
  } else {
    _showResult();
  }
}
