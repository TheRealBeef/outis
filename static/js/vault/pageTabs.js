import { mountHistory } from './history.js';
import { esc } from '../ui/widgets/escape.js';
import { renderLoading, renderError } from '../ui/widgets/panelStates.js';

/**
 * Tabs under the editor head. `history`: {flush, reopen} for the History panel.
 * Returns {show(key), tab} (also set as ctl.showTab).
 */
export function mountPageTabs(el, ctl, { flush, reopen }) {
  const main = el.querySelector('.vault-ed-main');
  if (!main) return null;
  const page = ctl.page || {};
  const tabs = [{ key: 'page', label: 'Page' }];
  const bodies = {};
  const pane = (key) => {
    const b = document.createElement('div');
    b.className = 'vault-ed-tabpane';
    b.dataset.tabBody = key;
    b.setAttribute('role', 'tabpanel');
    b.hidden = true;
    main.after(b);
    bodies[key] = b;
    return b;
  };
  let changed = false;
  let active = 'page';
  let timelineDrawn = false;

  const historyHost = pane('history');
  const hist = mountHistory(el, ctl, { flush, reopen, host: historyHost, onClose: () => show('page') });
  if (hist) tabs.push({ key: 'history', label: 'History' });
  else historyHost.remove();
  if (page.id && !page.draft) { tabs.push({ key: 'timeline', label: 'Timeline' }); pane('timeline'); }
  if (tabs.length < 2) return null;

  const strip = document.createElement('div');
  strip.className = 'lk-tabs vault-ed-tabs';
  strip.setAttribute('role', 'tablist');
  strip.setAttribute('aria-label', 'Page sections');
  strip.innerHTML = tabs.map(t => `<button type="button" class="lk-tab${t.key === 'page' ? ' active' : ''}" role="tab" data-tab="${esc(t.key)}"`
    + ` aria-selected="${t.key === 'page'}" tabindex="${t.key === 'page' ? 0 : -1}"><span>${esc(t.label)}</span></button>`).join('');
  main.before(strip);

  async function drawTimeline() {
    const host = bodies.timeline;
    timelineDrawn = true;
    renderLoading(host, 'Loading the Timeline…');
    try {
      await flush?.();
      const m = await import('../ui/widgets/timeline.js');
      if (!host.isConnected) return;
      m.mountTimeline(host, { type: 'page', id: page.id }, { onChanged: () => { changed = true; } });
    } catch (error) {
      timelineDrawn = false;
      renderError(host, { text: "Couldn't load the Timeline.", error, onRetry: () => drawTimeline() });
    }
  }

  function show(key) {
    if (!tabs.some(t => t.key === key) || key === active) return;
    if (key === 'page' && changed) { changed = false; ctl.reopen?.(); return; }
    active = key;
    for (const b of strip.querySelectorAll('.lk-tab')) {
      const on = b.dataset.tab === key;
      b.classList.toggle('active', on);
      b.setAttribute('aria-selected', String(on));
      b.tabIndex = on ? 0 : -1;
    }
    el.classList.toggle('vault-ed-tab-other', key !== 'page');
    for (const [k, b] of Object.entries(bodies)) b.hidden = k !== key;
    if (key === 'history') hist?.open();
    else hist?.close();
    if (key === 'timeline' && !timelineDrawn) drawTimeline();
  }

  strip.addEventListener('click', (e) => {
    const b = e.target.closest('.lk-tab');
    if (b) show(b.dataset.tab);
  });
  strip.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    const keys = tabs.map(t => t.key);
    const next = keys[(keys.indexOf(active) + (e.key === 'ArrowRight' ? 1 : keys.length - 1)) % keys.length];
    e.preventDefault();
    show(next);
    strip.querySelector(`.lk-tab[data-tab="${next}"]`)?.focus();
  });
  ctl.showTab = show;
  return { show, get tab() { return active; } };
}

export default { mountPageTabs };
