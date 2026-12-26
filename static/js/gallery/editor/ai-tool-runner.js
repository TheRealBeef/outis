/**
 * Shared AI-tool runner: flatten, POST PNG to image endpoint, result as new layer.
 *
 * @param {{
 *   flatten:                    () => HTMLCanvasElement,
 *   saveState:                  (label?: string) => void,
 *   createLayer:                (name: string, w: number, h: number) => object,
 *   composite:                  () => void,
 *   renderLayerPanel:           () => void,
 *   deriveBusyLabel:            (layerName: string) => string,
 *   getSelectedAIEndpoint:      (type: string | null) => { endpoint?: string, model?: string },
 *   spinnerModule:              object,
 *   uiModule:                   object | null,
 * }} deps
 *
 * @returns {(endpoint: string, extraPayload: object, layerName: string, btn: HTMLButtonElement, opts?: { busyLabel?: string }) => Promise<void>}
 */
import { state } from './state.js';
import { throwIfNotOk } from '../../ui/boot/http.js';
import { beginAIOperation, decodeAIImage } from './ai-operation.js';
import { isImageFailure, imageFailureError, askImageRetry } from '../../ui/widgets/panelStates.js';

const KNOWN_DEPS = ['realesrgan', 'rembg'];

export function createApplyImageTool({
  flatten, saveState, createLayer, composite, renderLayerPanel,
  deriveBusyLabel, getSelectedAIEndpoint,
  spinnerModule, uiModule,
}) {
  return async function applyImageTool(endpoint, extraPayload, layerName, btn, opts) {
    const origHTML = btn.innerHTML;
    const origWidth = btn.offsetWidth;
    const operation = beginAIOperation(btn, () => uiModule?.showToast('Cancelled'));
    btn.classList.add('ge-btn-processing');
    btn.style.minWidth = origWidth + 'px';
    const busyLabel = (opts && opts.busyLabel) || deriveBusyLabel(layerName);
    let retry = false;
    btn.innerHTML = '';
    let btnSpinner = null;
    try {
      btnSpinner = spinnerModule.create('', 'clean', 'whirlpool');
      const sp = btnSpinner.createElement();
      btn.appendChild(sp);
      const txt = document.createElement('span');
      txt.className = 'ge-btn-busy-label';
      txt.textContent = busyLabel;
      btn.appendChild(txt);
      btnSpinner.start();
    } catch { btn.textContent = busyLabel; }
    // Per-tool model picker, else global fallback.
    try {
      if (!extraPayload._endpoint) {
        const m = /\/api\/image\/([\w-]+)/.exec(endpoint || '');
        const type = m ? m[1].replace('upscale-ai', 'upscale').replace('remove-bg', 'rembg') : null;
        const sel = getSelectedAIEndpoint(type);
        if (sel.endpoint) extraPayload._endpoint = sel.endpoint;
        if (sel.model && !extraPayload._model) extraPayload._model = sel.model;
      }
      const flatCanvas = flatten();
      const imageB64 = flatCanvas.toDataURL('image/png').split(',')[1];
      const body = { image: imageB64, ...extraPayload };
      const res = await fetch(endpoint, {
        signal: operation.signal,
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!res.ok && isImageFailure(res)) throw await imageFailureError(res);
      await throwIfNotOk(res, 'Image tool failed');
      const data = await res.json();
      if (data.error) throw new Error(data.error);
      if (!data.image) throw new Error('No image returned');
      const img = await decodeAIImage(data.image, operation.signal);
      operation.signal.throwIfAborted();
      if (!state.editorOpen) return;
      {
        saveState();
        const layer = createLayer(layerName, state.imgWidth, state.imgHeight);
        layer.ctx.drawImage(img, 0, 0);
        state.layers.push(layer);
        state.activeLayerId = layer.id;
        composite();
        renderLayerPanel();
        if (uiModule) uiModule.showToast(layerName + ' complete', 4500);
      }
    } catch (e) {
      if (operation.signal.aborted) return;
      if (e?.imageFailed) {
        retry = await askImageRetry(`${layerName} failed. ${e.message}`);
        return;
      }
      const msg = (e?.message || '').toLowerCase();
      const needsImg2Img = (
        msg.includes('img2img') ||
        msg.includes('diffusion server') ||
        msg.includes("doesn't expose")
      );
      let depMatch = null;
      for (const pkg of KNOWN_DEPS) {
        if (msg.includes(`${pkg} not installed`) || msg.includes(`no module named '${pkg}'`)) {
          depMatch = pkg; break;
        }
      }
      if (uiModule) {
        if (depMatch) {
          uiModule.showToast(layerName + ' failed: ' + depMatch + ' is not installed on the server. Install it there, then retry.', 9000);
        } else if (needsImg2Img) {
          uiModule.showToast(layerName + ' failed: ' + e.message + ' Serve an image model on a model host and add it in Settings.', 9000);
        } else {
          uiModule.showToast(layerName + ' failed: ' + e.message, 6000);
        }
      }
    } finally {
      operation.finish();
      btn.disabled = false;
      btn.classList.remove('ge-btn-processing');
      try { btnSpinner?.destroy(); } catch {}
      btn.innerHTML = origHTML;
      btn.style.minWidth = '';
      if (retry) queueMicrotask(() => applyImageTool(endpoint, extraPayload, layerName, btn, opts));
    }
  };
}
