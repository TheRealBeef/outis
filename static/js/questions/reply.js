import { registerStripChips, renderStrip } from '../chat/contextRefs.js';
import { attached, detach } from './pending.js';

registerStripChips(() => {
  const a = attached();
  if (!a) return [];
  return [{ kind: 'answer', label: a.title, title: `Your message answers: ${a.title}`,
    onRemove: () => { detach(a.id); renderStrip(); } }];
});

let _sync = null;
const _refresh = () => {
  clearTimeout(_sync);
  _sync = setTimeout(() => { try { renderStrip(); } catch (_) { /* no strip */ } }, 0);
};
try {
  document.addEventListener('outis:questions-changed', _refresh);
  document.addEventListener('outis:question-settled', _refresh);
} catch (_) { /* no document */ }

export default { refresh: _refresh };
