import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { friendlyError } from '../ui/widgets/panelStates.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { esc as _attr } from '../ui/widgets/escape.js';
import { el } from '../ui/widgets/dom.js';
import { apiJson } from '../ui/boot/http.js';

const _ICON = drawIcon('file-text', { size: 13 });

function _url(name) {
  return `/api/tools/${encodeURIComponent(name)}/instructions`;
}

/** Instructions button HTML for a tool row, or ''. */
export function toolInstructionsButton(tool) {
  if (!tool || !tool.instructions) return '';
  const edited = !!tool.instructions.edited;
  const title = `Instructions for ${tool.name || tool.id}${edited ? ' (edited)' : ''}`;
  return `<button type="button" class="tool-settings-gear${edited ? ' is-edited' : ''}" data-tool-instructions="${_attr(tool.id)}" `
    + `title="${_attr(title)}" aria-label="${_attr(title)}" aria-expanded="false">${_ICON}</button>`;
}

async function _openPanel(row, btn, name) {
  const panel = el('div', 'tool-instructions-panel');
  panel.dataset.toolInstructionsFor = name;
  panel.style.cssText = 'padding:6px 28px 10px 10px;display:flex;flex-direction:column;gap:6px;';
  const warn = el('div', 'skill-builtin-warn',
    'What the assistant is told about this tool. Editing it changes how the tool is used and can break it; Reset restores the shipped text.');
  const ta = el('textarea', 'settings-select sp-textarea');
  ta.rows = 10;
  ta.spellcheck = false;
  ta.setAttribute('aria-label', `Instructions for ${name}`);
  ta.value = 'Loading...';
  ta.disabled = true;
  const msg = el('div', 'admin-toggle-sub');
  msg.setAttribute('role', 'status');
  const btns = el('div', 'sp-btns');
  const reset = el('button', 'admin-btn-sm', 'Reset to default');
  reset.type = 'button';
  const save = el('button', 'admin-btn-add', 'Save');
  save.type = 'button';
  btns.append(reset, save);
  panel.append(warn, ta, btns, msg);
  row.after(panel);
  btn.setAttribute('aria-expanded', 'true');

  const show = (data) => {
    ta.value = data.text || '';
    ta.disabled = false;
    reset.disabled = !data.edited;
    btn.classList.toggle('is-edited', !!data.edited);
  };
  try {
    show(await apiJson(_url(name)));
  } catch (e) {
    ta.value = '';
    msg.textContent = friendlyError(e, 'Could not load the instructions.');
    return;
  }
  save.addEventListener('click', async () => {
    try {
      show(await apiJson(_url(name), { method: 'PUT', body: { text: ta.value } }));
      msg.textContent = 'Saved';
    } catch (e) {
      msg.textContent = friendlyError(e, 'Could not save the instructions (they cannot be empty).');
    }
  });
  reset.addEventListener('click', async () => {
    const ok = await uiModule.styledConfirm(`Reset the instructions for "${name}" to the shipped text?`,
      { confirmText: 'Reset', danger: true });
    if (!ok) return;
    try {
      show(await apiJson(_url(name), { method: 'DELETE' }));
      msg.textContent = 'Reset to default';
    } catch (e) {
      msg.textContent = friendlyError(e, 'Could not reset the instructions.');
    }
  });
}

/** Wire Instructions buttons in ``root``: click toggles editor under row. */
export function wireToolInstructions(root) {
  if (!root) return;
  root.querySelectorAll('[data-tool-instructions]').forEach(btn => {
    btn.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      const name = btn.dataset.toolInstructions;
      const row = btn.closest('[data-tool-row]');
      if (!row) return;
      const open = row.nextElementSibling;
      if (open && open.dataset && open.dataset.toolInstructionsFor === name) {
        open.remove();
        btn.setAttribute('aria-expanded', 'false');
        return;
      }
      _openPanel(row, btn, name);
    });
  });
}
