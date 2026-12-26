import { windowByKey, windowIcon } from '../ui/window/registry.js';
import { icon as drawIcon } from '../ui/widgets/icons.js';
import { cowSvg } from '../ui/theme/branding.js';

const _svg = (name) => drawIcon(name, { size: 12, cls: 'chip-kind-icon' });
const _win = (key, fallback) => windowIcon(windowByKey(key), { size: 12, cls: 'chip-kind-icon' }) || _svg(fallback);

const READ = 'read and given to the model with your next message';
const CHAT_SEND = 'given to the model with every message in this chat';

let _table = null;
function _kinds() {
  if (_table) return _table;
  _table = {
    upload: { label: 'Upload', icon: _svg('file'), send: 'uploaded and sent with your next message', scope: 'once', group: 0 },
    image: { label: 'Image', icon: _svg('image'), send: 'uploaded and shown to the model with your next message', scope: 'once', group: 0 },
    entity: { label: 'Entity', icon: _win('entities', 'dot'), send: 'looked up and given to the model with your next message', scope: 'once', group: 1 },
    note: { label: 'Wiki page', icon: _svg('book-open-text'), send: READ, scope: 'once', group: 1 },
    todo: { label: 'Task', icon: _win('tasks', 'dot'), send: READ, scope: 'once', group: 1 },
    doc: { label: 'Doc', icon: _svg('file-text'), send: READ, scope: 'once', group: 1 },
    chat: { label: 'Chat', icon: _svg('message-square'), send: READ, scope: 'once', group: 1 },
    memory: { label: 'Memory', icon: _win('memory', 'dot'), send: READ, scope: 'once', group: 1 },
    file: { label: 'File', icon: _svg('file'), send: READ, scope: 'once', group: 1 },
    workspace: { label: 'Workspace', icon: _win('workspace', 'file'), send: READ, scope: 'once', group: 1 },
    url: { label: 'Page', icon: _svg('globe'), send: 'fetched and given to the model with your next message', scope: 'once', group: 1 },
    studio: { label: 'Studio item', icon: _win('studio', 'layers'), send: 'its settings and visual tool call given to the model with your next message', scope: 'once', group: 1 },
    point: { label: 'Pointed out', icon: _svg('square-dashed'), send: 'the time, box and note given to the model with your next message (the marked frame goes as an image)', scope: 'once', group: 1 },
    format: { label: 'Format', icon: _svg('file-text'), send: 'its writing guide given to the model with your next message (pin it to keep it for this chat)', scope: 'once', group: 1 },
    lookout: { label: 'Lookout note', icon: cowSvg({ cls: 'chip-kind-icon', size: 12 }), send: 'goes with your next message', scope: 'once', group: 2 },
    answer: { label: 'Answer', icon: _svg('reply'), send: 'your message answers this question card (remove the chip to send a normal message)', scope: 'once', group: 3 },
    wizard: { label: 'Wizard', icon: _win('automations', 'dot'), send: 'the guided setup reads your next message', scope: 'once', group: 3 },
    tool: { label: 'Tool', icon: _svg('wrench'), send: 'offered to the model with every message in this chat', scope: 'chat', group: 4 },
    project: { label: 'Project', icon: _win('projects', 'dot'), send: 'this new chat joins the project when you send', scope: 'chat', group: 4 },
    wakeup: { label: 'Wakeup', icon: _svg('alarm-clock'), send: 'the agent continues this chat by itself then', scope: 'chat', group: 4 },
  };
  return _table;
}

const _UNKNOWN = { icon: _svg('dot'), send: 'goes with your next message', scope: 'once', group: 3 };

/** Kind entry {label, icon, send, scope, group}; unknown -> neutral. */
export function chipKind(kind) {
  const k = _kinds()[kind];
  return k ? { ...k } : { ..._UNKNOWN, label: String(kind || 'Item') };
}

/** Short kind name. */
export function kindLabel(kind) { return chipKind(kind).label; }

/** Upload kind: 'image' or 'upload'. */
export function uploadKind(mimeOrName = '', name = '') {
  const s = String(mimeOrName || '').toLowerCase();
  const n = String(name || mimeOrName || '');
  return s.startsWith('image/') || /\.(png|jpe?g|gif|webp|svg|bmp)$/i.test(n) ? 'image' : 'upload';
}

/** "<Kind>: <name> — <on send>" (aria-label, tooltip). */
export function chipSummary(kind, name, { pinned = false } = {}) {
  const k = chipKind(kind);
  const n = String(name ?? '').replace(/\s+/g, ' ').trim();
  const short = n.length > 80 ? n.slice(0, 79) + '…' : n;
  const send = pinned ? CHAT_SEND : k.send;
  return `${k.label}: ${short} — ${send}`;
}

/** Icon + kind label pair. */
export function kindHead(kind) {
  const k = chipKind(kind);
  const frag = document.createDocumentFragment();
  const icon = document.createElement('span');
  icon.className = 'context-ref-icon';
  icon.innerHTML = k.icon;
  const label = document.createElement('span');
  label.className = 'context-ref-kind';
  label.textContent = k.label;
  frag.append(icon, label);
  return frag;
}

export default { chipKind, kindLabel, uploadKind, chipSummary, kindHead };
