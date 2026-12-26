import { registerStripChips } from '../chat/contextRefs.js';
import { registerOpener } from '../ui/window/registry.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe } from '../ui/live.js';
import { debounce } from '../ui/widgets/timing.js';

let _sid = '';
let _available = false;

function _setGate(on) {
  const gates = (window.outisWindowGates = window.outisWindowGates || {});
  if (gates.storyboard === on) return;
  gates.storyboard = on;
  window.dispatchEvent(new CustomEvent('outis:window-gates', { detail: { storyboard: on } }));
}

async function refresh(sid = _sid) {
  _sid = sid || '';
  if (!_sid) { _available = false; _setGate(false); return; }
  const want = _sid;
  try {
    const st = await apiJson('/api/storyboard/state', { query: { chat: want } });
    if (want !== _sid) return;
    _available = !!st.available;
  } catch (_) {
    if (want !== _sid) return;
    _available = false;
  }
  _setGate(_available);
}
const _refreshSoon = debounce(() => refresh(), 500);

registerStripChips(null, (sid) => { refresh(sid); });

registerOpener('storyboard', async ({ toggle, chat, project, board, panel } = {}) => {
  const m = await import('./index.js');
  if (toggle && m.isStoryboardWindowOpen()) { m.closeStoryboardWindow(); return; }
  m.openStoryboardWindow({ chat: chat || (project ? '' : _sid), project: project || '', board: board || '', panel });
});

subscribe('storyboard', () => { if (_sid && !_available) _refreshSoon(); });
window.addEventListener('outis:chat-busy-change', (e) => { if (!e?.detail?.active && _sid && !_available) _refreshSoon(); });

export default { refresh };
