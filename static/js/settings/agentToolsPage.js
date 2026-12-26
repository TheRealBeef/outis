import { el, applyRowGrammar, openDrawer, markChangedRows } from './kit.js';
import { openSetting } from './toolPages.js?v=20261027b9';
import { CARD_DEFS } from './cardDefs.js';
import { specOf } from './cards.js';
import { getSettingsPanel } from './registry.js';

const _converted = new WeakSet();

/** Tools list first; cards stay open (each card's Advanced group is the only closed part). Once per panel. */
export function convertAgentToolsPage(panel) {
  if (!panel || _converted.has(panel)) return;
  _converted.add(panel);
  const toolsCard = panel.querySelector('#adm-builtin-tools-card');
  if (toolsCard) { panel.prepend(toolsCard); applyRowGrammar(toolsCard); }
  let timer = null;
  panel.addEventListener('change', () => {
    clearTimeout(timer);
    timer = setTimeout(() => markChangedRows(panel), 900);
  });
  document.addEventListener('outis:settings-reset', () => { if (panel.isConnected) markChangedRows(panel); });
}

/** Refresh changed-from-default dots. */
export function refreshAgentToolsPage(panel) {
  if (panel) markChangedRows(panel);
}

/**
 * Tool side drawer: switch, then one link per settings card (its one home; no rows repeated here).
 * @param {{id:string,name?:string,desc?:string,settings?:{cards:string[],keys:string[],tab:string}}} tool
 * @param {{opener?:Element, toggle?:HTMLInputElement}} opts  toggle = the row's switch
 */
export function openToolDrawer(tool, { opener = null, toggle = null } = {}) {
  if (!tool) return null;
  const settings = tool.settings || {};
  let cleanup = () => {};
  const drawer = openDrawer({
    id: `tool-${tool.id}`,
    title: tool.name || tool.id,
    subtitle: tool.desc || '',
    opener,
    onClose: () => cleanup(),
  });
  if (!drawer) return null;
  const { body, foot } = drawer;

  if (toggle) {
    const sw = el('input', { type: 'checkbox', 'aria-label': `${tool.name || tool.id}: the agent may call it` });
    sw.checked = toggle.checked;
    sw.addEventListener('change', () => {
      if (toggle.checked === sw.checked) return;
      toggle.checked = sw.checked;
      toggle.dispatchEvent(new Event('change', { bubbles: true }));
    });
    const sync = () => { sw.checked = toggle.checked; };
    toggle.addEventListener('change', sync);
    const prev = cleanup;
    cleanup = () => { toggle.removeEventListener('change', sync); prev(); };
    body.append(el('div', { class: 'set-drawer-section-title' }, 'Tool'),
      el('div', { class: 'settings-row set-row tool-drawer-switch' },
        el('span', { class: 'settings-label' }, 'Agent may call it'),
        el('label', { class: 'admin-switch' }, sw, el('span', { class: 'admin-slider' }))),
      el('div', { class: 'admin-toggle-sub' }, 'Turns only this tool on or off. The settings below apply everywhere they are used.'));
  }

  const links = toolCardLinks(settings);
  if (links.length) {
    body.append(el('div', { class: 'set-drawer-section-title' }, 'Settings'));
    for (const link of links) {
      const btn = el('button', { type: 'button', class: 'admin-btn-sm', 'data-drawer-card-link': link.card }, `Open ${link.page}`);
      btn.addEventListener('click', () => {
        drawer.close();
        openSetting({ keys: link.keys, tab: link.tab });
      });
      body.append(el('div', { class: 'settings-row set-row tool-drawer-link' },
        el('span', { class: 'settings-label' }, link.title), btn));
    }
  }
  void foot;
  return drawer;
}

/** [{card, title, tab, page, keys}] for a tool's settings cards (CARD_DEFS page = the card's home). */
export function toolCardLinks(settings = {}) {
  const keys = settings.keys || [];
  return (settings.cards || []).filter(id => CARD_DEFS[id]).map(id => {
    const def = CARD_DEFS[id];
    const tab = def.page || settings.tab || '';
    const own = keys.filter(k => (specOf(k) || {}).card === id);
    return { card: id, title: def.title, tab, page: (getSettingsPanel(tab) || {}).label || tab, keys: own.length ? own : keys };
  });
}

export default { convertAgentToolsPage, refreshAgentToolsPage, openToolDrawer, toolCardLinks };
