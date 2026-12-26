/**
 * Left tool palette, pure DOM; tool-switch logic via `onSelectTool`.
 *
 * @param {{
 *   currentTool: string,
 *   onSelectTool: (toolId: string, btn: HTMLButtonElement, toolbar: HTMLDivElement) => void,
 *   onClearSelection: (which: 'marquee'|'lasso'|'wand') => void,
 * }} ctx
 * @returns {{ toolbar: HTMLDivElement, toolKeyMap: Record<string,string> }}
 */
import { TOOL_SHORTCUTS } from '../tool-shortcuts.js';
import { bindMenuDismiss } from '../../../ui/window/escMenuStack.js';
import { icon } from '../../../ui/widgets/icons.js';
import { placeNear } from '../../../ui/widgets/placement.js';

const TOOL_GROUPS = {
  move: 'move', hand: 'move',
  crop: 'crop', transform: 'crop',
  text: 'text', shape: 'text',
  brush: 'paint', eraser: 'paint', gradient: 'paint',
  smudge: 'retouch', clone: 'retouch', heal: 'retouch', dodge: 'retouch', burn: 'retouch',
  marquee: 'select', lasso: 'select', pen: 'select', wand: 'select', sam: 'select',
  inpaint: 'ai', rembg: 'ai', sharpen: 'ai',
};
const MORE_MARK = '<span class="ge-tool-more" data-tool-more title="More tools" aria-hidden="true"></span>';

export function buildToolbar({ currentTool, onSelectTool, onClearSelection }) {
  const toolbar = document.createElement('div');
  toolbar.className = 'ge-toolbar';
  const tools = [
    { id: 'move', label: 'Move', icon: icon('move', { size: 18 }) },
    { id: 'hand', label: 'Hand', icon: icon('hand', { size: 18 }) },
    { id: 'crop', label: 'Crop', icon: icon('crop', { size: 18 }) },
    { id: 'transform', label: 'Transform', icon: icon('maximize', { size: 18 }) },
    { id: 'text', label: 'Text', icon: icon('type', { size: 18 }) },
    { id: 'shape', label: 'Shape', icon: icon('shapes', { size: 18 }) },
    { sep: true },
    { id: 'brush', label: 'Brush', icon: icon('brush', { size: 18 }) },
    { id: 'gradient', label: 'Gradient', icon: icon('slash', { size: 18 }) },
    { id: 'eraser', label: 'Eraser', icon: icon('eraser', { size: 18 }) },
    { id: 'eyedropper', label: 'Eyedropper', icon: icon('pipette', { size: 18 }) },
    { id: 'smudge', label: 'Smudge', icon: icon('ge-smudge', { size: 18 }) },
    { sep: true },
    { id: 'clone', label: 'Clone', icon: icon('ge-stamp', { size: 18 }) },
    { id: 'heal', label: 'Healing', icon: icon('ge-heal', { size: 18 }) },
    { id: 'dodge', label: 'Dodge', icon: icon('search', { size: 18 }) },
    { id: 'burn', label: 'Burn', icon: icon('droplet', { size: 18 }) },
    { id: 'marquee', label: 'Marquee', icon: icon('square-dashed', { size: 18 }) },
    { id: 'lasso', label: 'Lasso', icon: icon('lasso', { size: 18 }) },
    { id: 'pen', label: 'Pen selection', icon: icon('pen-tool', { size: 18 }) },
    { id: 'wand', label: 'Wand', icon: icon('wand', { size: 18 }) },
    { id: 'sam', label: 'SAM', ai: true, icon: icon('ge-sam', { size: 18 }) },
    { sep: true },
    { id: 'inpaint', label: 'Inpaint', ai: true, icon: icon('brush', { size: 18 }) },
    { id: 'rembg', ai: true, label: 'Cut out', icon: icon('scissors', { size: 18 }) },
    { id: 'sharpen', ai: true, label: 'Sharpen', icon: icon('ge-sharpen', { size: 18 }) },
  ];
  const toolKeyMap = {};
  for (const t of tools) {
    t.key = TOOL_SHORTCUTS[t.id];
    if (t.sep) {
      const sep = document.createElement('div');
      sep.className = 'ge-tool-sep';
      sep.textContent = t.label;
      toolbar.appendChild(sep);
      continue;
    }
    if (t.key) toolKeyMap[t.key.toLowerCase()] = t.id;
    const btn = document.createElement('button');
    btn.className = 'ge-tool-btn' + (t.id === currentTool ? ' active' : '');
    btn.dataset.tool = t.id;
    btn.title = t.label + (t.key ? ` (${t.key})` : '');
    if (t.id === 'pen') btn.title += ' - Click anchors; drag for curves; close path or press Enter';
    const aiStar = t.ai ? '<span class="ge-tool-ai" title="AI">' + icon('sparkles', { size: 8 }) + '</span>' : '';
    btn.classList.toggle('is-ai', !!t.ai);
    const clearTitle = t.id === 'sam' ? 'Open SAM prompt' : 'Clear selection';
    const clearBadge = (t.id === 'marquee' || t.id === 'lasso' || t.id === 'wand' || t.id === 'sam')
      ? '<span class="ge-tool-clear" title="' + clearTitle + '" data-clear-tool="' + t.id + '">' +
          icon('x', { size: 9 }) +
        '</span>'
      : '';
    const group = TOOL_GROUPS[t.id] || '';
    const grouped = group && tools.filter(o => TOOL_GROUPS[o.id] === group).length > 1;
    if (grouped) { btn.dataset.toolGroup = group; btn.setAttribute('aria-haspopup', 'menu'); }
    btn.innerHTML = `${aiStar}<span class="ge-tool-icon"${t.small ? ' style="font-size:var(--text-base)"' : ''}>${t.icon}</span><span class="ge-tool-label">${t.label}</span>${clearBadge}${grouped ? MORE_MARK : ''}`;
    btn.querySelector('.ge-tool-clear')?.addEventListener('click', (ev) => {
      ev.stopPropagation();
      onClearSelection(ev.currentTarget.dataset.clearTool);
    });
    btn.addEventListener('click', () => onSelectTool(t.id, btn, toolbar));
    toolbar.appendChild(btn);
  }
  _wireToolGroups(toolbar, tools, currentTool);
  return { toolbar, toolKeyMap };
}

function _wireToolGroups(toolbar, tools, currentTool) {
  const byId = Object.fromEntries(tools.filter(t => t.id).map(t => [t.id, t]));
  const buttons = (group) => [...toolbar.querySelectorAll(`.ge-tool-btn[data-tool-group="${group}"]`)];
  const show = (btn) => {
    buttons(btn.dataset.toolGroup).forEach(b => b.classList.toggle('ge-tool-tucked', b !== btn));
  };
  const groups = [...new Set(tools.map(t => TOOL_GROUPS[t.id]).filter(Boolean))];
  groups.forEach(group => {
    const list = buttons(group);
    if (!list.length) return;
    show(list.find(b => b.dataset.tool === currentTool) || list[0]);
  });
  new MutationObserver(records => {
    for (const r of records) {
      const b = r.target;
      if (b.classList?.contains('active') && b.dataset.toolGroup && b.classList.contains('ge-tool-tucked')) show(b);
    }
  }).observe(toolbar, { subtree: true, attributes: true, attributeFilter: ['class'] });

  let closeFlyout = null;
  const openFlyout = (anchor) => {
    closeFlyout?.();
    const group = anchor.dataset.toolGroup;
    const pop = document.createElement('div');
    pop.className = 'dropdown ge-tool-flyout';
    pop.setAttribute('role', 'menu');
    pop.setAttribute('aria-label', 'Tools');
    buttons(group).forEach(b => {
      const t = byId[b.dataset.tool] || {};
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'dropdown-item-compact' + (b.classList.contains('active') ? ' active' : '');
      item.setAttribute('role', 'menuitem');
      item.dataset.flyoutTool = b.dataset.tool;
      item.innerHTML = `<span class="dropdown-icon ge-tool-flyout-icon" aria-hidden="true">${t.icon || ''}</span><span>${t.label || b.dataset.tool}</span>${t.key ? `<span class="dropdown-shortcut">${t.key}</span>` : ''}`;
      item.addEventListener('click', (ev) => {
        ev.stopPropagation();
        closeFlyout?.();
        show(b);
        b.click();
      });
      pop.appendChild(item);
    });
    document.body.appendChild(pop);
    const horizontal = toolbar.scrollWidth > toolbar.clientHeight;
    placeNear(anchor, pop, { side: horizontal ? 'below' : 'right' });
    const done = bindMenuDismiss(pop, () => { pop.remove(); if (closeFlyout === done) closeFlyout = null; },
      (ev) => !held && !pop.contains(ev.target));
    closeFlyout = done;
    pop.querySelector('.active, [role="menuitem"]')?.focus();
  };
  toolbar.addEventListener('click', (ev) => {
    const mark = ev.target.closest?.('[data-tool-more]');
    if (!mark) return;
    ev.stopPropagation();
    ev.preventDefault();
    openFlyout(mark.closest('.ge-tool-btn'));
  }, true);
  toolbar.addEventListener('contextmenu', (ev) => {
    const btn = ev.target.closest?.('.ge-tool-btn[data-tool-group]');
    if (!btn) return;
    ev.preventDefault();
    openFlyout(btn);
  });
  let holdTimer = null;
  let held = false;
  toolbar.addEventListener('pointerdown', (ev) => {
    held = false;
    clearTimeout(holdTimer);
    const btn = ev.target.closest?.('.ge-tool-btn[data-tool-group]');
    if (!btn || ev.target.closest('[data-tool-more], .ge-tool-clear')) return;
    holdTimer = setTimeout(() => { held = true; openFlyout(btn); }, 450);
  });
  const cancelHold = () => clearTimeout(holdTimer);
  ['pointerup', 'pointerleave', 'pointercancel'].forEach(n => toolbar.addEventListener(n, cancelHold));
  toolbar.addEventListener('click', (ev) => {
    if (held) { held = false; ev.stopPropagation(); ev.preventDefault(); }
  }, true);
}
