import { el, applyRowGrammar, markChangedRows } from './kit.js';
import { emptyHtml, errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';
import { openSettingsPage } from './toolSettings.js';
import { apiJson } from '../ui/boot/http.js';

const _byId = id => document.getElementById(id);


const SHAPES = {
  integrations(panel) {
    const todos = _byId('set-ticktick-card');
    if (todos) applyRowGrammar(todos);
    const tokens = _byId('adm-tokenCard');
    if (tokens) applyRowGrammar(tokens);
    const hooks = _byId('adm-whCard');
    if (hooks) applyRowGrammar(hooks);
    void panel;
  },

  notifications(panel) {
    const channels = _byId('set-notify-channels-card');
    if (channels) applyRowGrammar(channels);
    void panel;
  },

  email(panel) {
    const card = _byId('set-email-accounts-card');
    if (card) applyRowGrammar(card);
    void panel;
  },
};


function _checkText(acc) {
  if (acc.enabled === false) return ['Turned off', 'off'];
  const c = acc.last_check;
  if (!c) return ['Not checked yet', 'off'];
  return c.ok ? ['Connected', 'ok'] : [`Not connected: ${c.error || 'connection failed'}`, 'warn'];
}

/** Draw accounts (GET /api/email/accounts) into #set-email-accounts. */
export async function renderEmailAccounts() {
  const host = _byId('set-email-accounts');
  if (!host) return;
  host.innerHTML = loadingHtml('Loading accounts…');
  let accounts;
  try {
    accounts = (await apiJson('/api/email/accounts')).accounts || [];
  } catch (_) {
    host.innerHTML = errorHtml({ text: 'The mail accounts could not be loaded.', compact: true,
      action: { label: 'Retry', data: { emailAccountsRetry: '1' } } });
    host.querySelector('[data-email-accounts-retry]')?.addEventListener('click', renderEmailAccounts);
    return;
  }
  if (!accounts.length) {
    host.innerHTML = emptyHtml({ icon: 'mail', text: 'No mail account yet.', compact: true });
    return;
  }
  const list = el('ul', { class: 'set-email-account-list', 'aria-label': 'Mail accounts' });
  for (const acc of accounts) {
    const [state, tone] = _checkText(acc);
    const address = acc.from_address || acc.imap_user || acc.smtp_user || '';
    const edit = el('button', { type: 'button', class: 'admin-btn-sm', 'data-email-account-edit': acc.id,
      'aria-label': `Edit ${acc.name || address || 'account'}` }, 'Edit');
    edit.addEventListener('click', () => {
      openSettingsPage('integrations', edit);
      setTimeout(() => window.dispatchEvent(new CustomEvent('outis:intg-edit', { detail: { type: 'email', id: acc.id } })), 60);
    });
    list.append(el('li', { class: 'set-email-account', 'data-email-account': acc.id },
      el('span', { class: 'set-email-account-dot', 'data-tone': tone, title: state, 'aria-hidden': 'true' }),
      el('span', { class: 'set-email-account-text' },
        el('span', { class: 'set-email-account-name' }, acc.name || address || 'Unnamed',
          acc.is_default ? el('span', { class: 'set-email-account-badge' }, 'Default') : null),
        el('span', { class: 'admin-toggle-sub set-email-account-sub' }, [address, acc.imap_host ? '' : 'send only', state].filter(Boolean).join(' · '))),
      edit));
  }
  host.replaceChildren(list);
}


const _shaped = new WeakSet();

function _activate(tab) {
  const panel = document.querySelector(`#settings-modal [data-settings-panel="${tab}"]`);
  if (!panel || !SHAPES[tab]) return;
  if (!_shaped.has(panel)) {
    _shaped.add(panel);
    try { SHAPES[tab](panel); } catch (e) { console.warn('settings page shape', tab, e); }
    let timer = null;
    panel.addEventListener('change', () => {
      clearTimeout(timer);
      timer = setTimeout(() => markChangedRows(panel), 900);
    });
  }
  if (tab === 'email') renderEmailAccounts();
  markChangedRows(panel);
}

let _bound = false;

export function initConnectPages() {
  if (_bound || typeof document === 'undefined') return;
  _bound = true;
  document.addEventListener('outis:settings-panel-activated', e => _activate(e?.detail?.tab || ''));
  document.addEventListener('outis:settings-reset', () => {
    for (const tab of Object.keys(SHAPES)) {
      const panel = document.querySelector(`#settings-modal [data-settings-panel="${tab}"]:not(.hidden)`);
      if (panel) markChangedRows(panel);
    }
  });
  window.addEventListener('outis-integrations-changed', () => {
    if (_byId('set-email-accounts')?.offsetParent) renderEmailAccounts();
  });
  const open = document.querySelector('#settings-modal [data-settings-panel]:not(.hidden)');
  if (open) _activate(open.dataset.settingsPanel);
}

export default { initConnectPages, renderEmailAccounts };
