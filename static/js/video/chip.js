import { registerStripChips } from '../chat/contextRefs.js';
import { registerOpener } from '../ui/window/registry.js';
import { apiJson } from '../ui/boot/http.js';
import { subscribe } from '../ui/live.js';
import { debounce } from '../ui/widgets/timing.js';

let _sid = '';
let _available = false;

function _setGate(on) {
  const gates = (window.outisWindowGates = window.outisWindowGates || {});
  if (gates.video === on) return;
  gates.video = on;
  window.dispatchEvent(new CustomEvent('outis:window-gates', { detail: { video: on } }));
}

async function refresh(sid = _sid) {
  _sid = sid || '';
  if (!_sid) { _available = false; _setGate(false); return; }
  const want = _sid;
  try {
    const st = await apiJson('/api/video/state', { query: { chat: want } });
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

registerOpener('video', async ({ toggle, chat, project, video } = {}) => {
  const m = await import('./index.js');
  if (toggle && m.isVideoWindowOpen()) { m.closeVideoWindow(); return; }
  m.openVideoWindow({ chat: chat || (project ? '' : _sid), project: project || '', video: video || '' });
});

subscribe('video', () => { if (_sid && !_available) _refreshSoon(); });
window.addEventListener('outis:chat-busy-change', (e) => { if (!e?.detail?.active && _sid && !_available) _refreshSoon(); });

export default { refresh };
