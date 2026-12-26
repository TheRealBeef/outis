import { apiJson } from '../ui/boot/http.js';
import { openWindow } from '../ui/window/registry.js';
import { errorText } from '../ui/widgets/panelStates.js';

/** A Gallery row made by render_video (its edit list is kept beside it). */
export function isVideoRender(img) {
  return !!img && img.source === 'wiki' && img.model === 'make_video:render';
}

async function _restore(img, render) {
  try {
    return await apiJson(`/api/video/from-gallery/${encodeURIComponent(img.id)}`, { method: 'POST', body: { render } });
  } catch (e) {
    window.uiModule?.showError?.(errorText(e));
    return null;
  }
}

function _open(out) {
  const s = out.scope || {};
  openWindow('video', { [s.kind === 'project' ? 'project' : 'chat']: s.id, video: out.video?.id || '' });
}

export async function openInTimeline(img) {
  const out = await _restore(img, false);
  if (out) _open(out);
  return out;
}

export async function renderAgain(img) {
  const out = await _restore(img, true);
  if (!out) return null;
  window.uiModule?.showToast?.('Rendering again: the new video lands in the Gallery (Videos)');
  _open(out);
  return out;
}

export default { isVideoRender, openInTimeline, renderAgain };
