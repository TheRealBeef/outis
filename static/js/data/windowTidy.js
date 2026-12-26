import { apiJson } from '../ui/boot/http.js';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { openContextMenu } from '../ui/widgets/contextMenu.js';
import { runHousekeeping, progressCount } from './housekeepingRuns.js';

const API = '/api/automations/housekeeping-runs/tidy';
let _windows = null;

/** {window: {action, name, steps: [{key, label, help}]}}, fetched once per page. */
export function tidyWindows() {
  if (!_windows) _windows = apiJson(API).then(d => d.windows || {}).catch((e) => { _windows = null; throw e; });
  return _windows;
}

export async function tidyInfo(win) {
  return (await tidyWindows())[win] || null;
}

/** "Tidy: merge duplicates, fold into pages". */
export function tidyTitle(info) {
  const steps = (info?.steps || []).map(s => String(s.label || '').toLowerCase()).filter(Boolean);
  return steps.length ? `Tidy: ${steps.join(', ')}` : 'Tidy';
}

/** One run of ``win``'s Tidy (``step``: that step only). Resolves with the finished run (or null). */
export async function runTidy(win, step = '', { onDone, onProgress } = {}) {
  const info = await tidyInfo(win);
  if (!info) throw new Error('This window has no Tidy.');
  return runHousekeeping(info.action, step ? { steps: [step] } : {}, { onDone, onUndone: onDone, onProgress });
}

/** Split control: "Tidy" runs every step, the chevron lists "Only: <step>" (2+ steps). opts: onDone(run),
 * run(step, ctl), className (extra button class), id (the Tidy button's id). */
export function tidyControl(win, { onDone, run = null, className = '', id = '' } = {}) {
  const box = document.createElement('span');
  box.className = 'tidy-split';
  box.dataset.tidyWindow = win;
  box.dataset.libKeep = '';
  box.setAttribute('role', 'group');
  box.setAttribute('aria-label', 'Tidy');
  box.innerHTML = `<button type="button" class="memory-toolbar-btn tidy-run ${esc(className)}" data-action="tidy" title="Tidy">${icon('wand', { size: 12 })}<span class="tidy-label">Tidy</span></button>`
    + `<button type="button" class="memory-toolbar-btn tidy-steps" data-action="tidy-steps" aria-label="Tidy steps" aria-haspopup="menu" title="Run one step" hidden>${icon('chevron-down', { size: 12 })}</button>`;
  const main = box.querySelector('.tidy-run');
  const more = box.querySelector('.tidy-steps');
  const label = box.querySelector('.tidy-label');
  if (id) main.id = id;
  let info = null;
  tidyInfo(win).then((got) => {
    info = got;
    main.title = tidyTitle(info);
    more.hidden = (info?.steps || []).length < 2;
  }).catch(() => { /* title stays "Tidy" */ });

  const go = async (step = '') => {
    if (main.disabled) return null;
    main.disabled = true;
    more.disabled = true;
    main.setAttribute('aria-busy', 'true');
    label.textContent = 'Tidying…';
    try {
      if (run) return await run(step, box);
      return await runTidy(win, step, {
        onDone,
        onProgress: (r) => { const n = progressCount(r); label.textContent = n ? `Tidying ${n}` : 'Tidying…'; },
      });
    } catch (e) {
      window.uiModule?.showToast?.(`Tidy: ${e.message || e}`);
      return null;
    } finally {
      main.disabled = false;
      more.disabled = false;
      main.removeAttribute('aria-busy');
      label.textContent = 'Tidy';
    }
  };
  main.addEventListener('click', () => { go(''); });
  more.addEventListener('click', (e) => {
    e.stopPropagation();
    const r = more.getBoundingClientRect();
    const steps = info?.steps || [];
    openContextMenu([
      { label: 'All steps', icon: icon('wand', { size: 14 }), action: () => go('') },
      { separator: true },
      ...steps.map(s => ({ label: `Only: ${s.label}`, action: () => go(s.key) })),
    ], { x: r.left, y: r.bottom, keyboard: e.detail === 0, returnFocus: more, ignore: more });
  });
  box._tidy = { run: go };
  return box;
}

export default { tidyWindows, tidyInfo, tidyTitle, runTidy, tidyControl };
