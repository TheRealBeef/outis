/** Editor DOM build and wiring (_buildEditor). */
import uiModule from '../../ui/widgets/ui.js?v=20261027b9';
import spinnerModule from '../../ui/widgets/spinner.js';
import { isImageFailure, imageFailureError, askImageRetry } from '../../ui/widgets/panelStates.js';
import { attachColorPicker } from '../../ui/theme/colorPicker.js?v=20261027b9';
import { dilateMask as _dilateMask, applyInpaintFeather as _applyInpaintFeather } from './mask-utils.js';
import { buildToolbar as _buildToolbar } from './build/toolbar.js?v=20261027b9';
import { buildTopbar as _buildTopbar, buildZoomFooter as _buildZoomFooter } from './build/topbar.js';
import { controlsHTML as _controlsHTML, layerPanelHTML as _layerPanelHTML } from './build/controls.js?v=20261027b9';
import { state } from './state.js';
import { drawTracked as _drawTracked } from './history-dirty.js';
import { createTextEditOverlay } from './text-edit-overlay.js';
import { isLayerTransparencyLocked as _isLayerTransparencyLocked } from './layer-groups.js';
import { clampRect as _clampRect, maskBounds as _maskBounds, setCachedForCanvas as _setCachedForCanvas } from './mask-bounds.js';
import { wireCanvasEvents } from './canvas-events.js';
import { buildRightPanel } from './build/right-panel.js';
import { wireSliderUx } from './slider-ux.js';
import { createShortcutsPopover } from './shortcuts-popover.js';
import { wireKeyboardShortcuts } from './keyboard-shortcuts.js?v=20261027b9';
import { wireClipboardAndDrop } from './clipboard-and-drop.js';
import { wireAIModelSelectors } from './ai-models.js';
import { wireInpaintButtons } from './ai-inpaint.js?v=20260708match1';
import { wireAIToolsMisc } from './ai-tools-misc.js';
import { wireRembgAndSharpen } from './ai-rembg.js';
import { wireStrokeToolSliders } from './stroke-tool-sliders.js';
import { wireImport } from './wire-import.js';
import { wireMergeButtons } from './wire-merge-buttons.js';
import { wireSelectionControls } from './wire-selection-controls.js';
import { wireInpaintControls } from './wire-inpaint-controls.js?v=20260708match1';
import { wireTopbar, closeOtherTopbarMenus as _closeOtherTopbarMenus } from './wire-topbar.js';
import { wireTopbarOverflow } from './wire-topbar-overflow.js';
import { wireTopbarMenus } from './wire-topbar-menus.js';
import { createPrecisionGuides } from './precision-guides.js';
import { wireViewMenu } from './wire-view-menu.js';
import { CLOSE_ICON } from '../../ui/widgets/closeIcon.js';
import { icon as svgIcon } from '../../ui/widgets/icons.js';
import { throwIfNotOk } from '../../ui/boot/http.js';
import { fmtBytes } from '../../ui/widgets/fmtBytes.js';
import {
  _applyImageTool,
  _buildAiCommandBox,
  _getSelectedAIEndpoint,
  _openSamPrompt,
  _wireAiCommandBox,
} from './ai-command.js';
import { _promptCanvasSize } from './canvas-size-prompt.js';
import {
  _renderLayerOutput,
  _scheduleHistoryPrecapture,
  _toggleCompare,
  composite,
} from './compositor.js';
import { _schedulePersist, _setPhotoSaveState } from './drafts.js';
import {
  _flashSaveButtonOk,
  _loadProjectPrompt,
  _saveButtonBusy,
  _saveProject,
  _saveToFileTarget,
  downloadPNG,
  exportToGallery,
} from './export-save.js';
import {
  _addRetainedEffect,
  _addRetainedGaussianBlur,
  _applyEdgeFeather,
  _applyGaussianBlur,
  _applyZoomBlur,
} from './filter-commands.js';
import {
  _UNIFORM_KEY,
  _saveState,
  _toggleHistoryPanel,
  redo,
  undo,
} from './history-snapshots.js';
import {
  _activeParentLayer,
  _addAdjustmentLayer,
  _buildLayerBodyMask,
  _buildMergedMaskCanvas,
  _buildSeamMask,
  _ensureActiveMaskLayer,
  _flipAllLayers,
  _getActiveMaskLayer,
  _layerPanelRenderer,
  _renderLayerPanel,
  _rotateAllLayers,
  activeLayer,
  createLayer,
  flatten,
} from './layer-model.js';
import {
  _autoMatchLastInpaintLayer,
  _copyPixelsToClipboard,
  _lassoCopyToLayer,
  _lassoDeleteSelection,
  _lassoToMask,
  _preparePixelTarget,
  _syncToolClearIndicators,
  _wandCopyToNewLayer,
  _wandDeleteSelection,
} from './pixel-ops.js';
import {
  _buildLassoMask,
  _deleteNamedSelection,
  _deselectSelection,
  _drawLassoOverlay,
  _invertSelection,
  _isOpaqueColor,
  _loadNamedSelection,
  _refineSelection,
  _reselectSelection,
  _runMagicWand,
  _runSamTextSelection,
  _saveNamedSelection,
  _selectAllSelection,
  _selectionMaskAsDocument,
  _syncSelectionOverlay,
  _wandClear,
  _wandToMask,
} from './selection-ops.js';
import {
  _cancelShapeDraft,
  _rerenderTextLayer,
  _shapeDraft,
  _syncShapeControls,
  _syncTextControls,
  _wireShapeControls,
  _wireTextControls,
} from './text-shape-controls.js';
import {
  _applyCrop,
  _beginDraw,
  _cancelCrop,
  _cancelLasso,
  _cancelTransform,
  _clearCrop,
  _confirmTransform,
  _continueDraw,
  _cropTool,
  _drawTransformHandles,
  _endDraw,
  _eyedropperTool,
  _gradientTool,
  _layerGeometry,
  _marqueeTool,
  _nudgeTransform,
  _offerRasterizeForTool,
  _penTool,
  _pickCropRatio,
  _startSelectionTransform,
  _startTransform,
  _strokeTool,
  _syncCloneSourceUi,
  _syncCropSection,
  _transformDragTool,
  _updateBrushCursor,
} from './tool-controllers.js';
import {
  _applyZoom,
  _buildQuickMaskBar,
  _fitZoom,
  _nudgeSelectionBoundary,
  _positionInpaintPanel,
  _syncZoomControls,
  _toggleQuickMask,
  _wireInpaintPopoverWindow,
} from './viewport.js';

export const API_BASE = window.location.origin;
const _INPAINT_DEFAULT_BRUSH = 100;

function _registerDocClickAway(handler) {
  document.addEventListener('click', handler);
  state.editorDocClickHandlers.push(handler);
}


export function _buildEditor(container) {
  document.querySelectorAll('body > #ge-save-menu').forEach(el => el.remove());
  container.innerHTML = '';
  container.className = 'gallery-editor';

  let canvasNavigation = null;
  const { toolbar, toolKeyMap: _toolKeyMap } = _buildToolbar({
    currentTool: state.tool,
    onClearSelection: (which) => {
      if (which === 'lasso') {
        state.lassoPoints = [];
        state.lassoActive = false;
        composite();
      } else if (which === 'marquee' || which === 'wand') {
        _wandClear();
      } else if (which === 'sam') {
        _openSamPrompt();
        return;
      }
      _syncToolClearIndicators();
    },
    onSelectTool: (toolId, _btn, toolbarEl) => {
      if (state.tool !== toolId) {
        _penTool.cancel();
        if (state.drawing) _strokeTool.tryEnd();
        _cropTool.cancel('tool-switch');
        _marqueeTool.cancel('tool-switch');
        if (state.gradientActive) _gradientTool.cancel();
        _transformDragTool.tryEnd();
      }
      if (state.transformActive && toolId !== 'transform') _confirmTransform();
      if (toolId !== 'text' && state.textEditor?.isOpen()) state.textEditor.close(true);
      const reactivated = state.tool === toolId;
      state.tool = toolId;
      if (toolId === 'wand') _scheduleHistoryPrecapture();
      void _offerRasterizeForTool(toolId);
      state.hoveredHandle = null;
      const controls = document.getElementById('ge-controls') || document.querySelector('.ge-controls');
      if (controls) {
        if (reactivated && window.innerWidth <= 820) controls.classList.toggle('dismissed');
        else controls.classList.remove('dismissed');
      }
      const isMobile = window.innerWidth <= 820;
      const hasToolControls = ['move', 'transform', 'brush', 'gradient', 'eraser', 'clone', 'heal', 'smudge', 'dodge', 'burn', 'eyedropper', 'text', 'shape', 'marquee', 'lasso', 'pen', 'wand', 'inpaint', 'sam'].includes(toolId);
      const controlsVisible = controls && !controls.classList.contains('dismissed');
      if (isMobile && hasToolControls && controlsVisible) {
        const rp = document.querySelector('.ge-right-panel');
        if (rp) {
          rp.classList.remove('expanded');
          rp.classList.add('minimized');
        }
      }
      toolbarEl.querySelectorAll('.ge-tool-btn').forEach(b => b.classList.toggle('active', b.dataset.tool === state.tool));
      if (toolId === 'transform' && !state.transformActive) _startTransform();
      const brushControls = document.getElementById('ge-brush-controls');
      const needsBrush = ['brush', 'eraser', 'clone', 'heal', 'smudge', 'dodge', 'burn'].includes(toolId);
      if (brushControls) brushControls.style.display = needsBrush ? '' : 'none';
      const textSection = document.getElementById('ge-text-section');
      const penSection = document.getElementById('ge-pen-section');
      if (penSection) penSection.style.display = toolId === 'pen' ? '' : 'none';
      const cropSection = document.getElementById('ge-crop-section');
      if (cropSection) cropSection.style.display = toolId === 'crop' ? '' : 'none';
      if (toolId === 'crop') _syncCropSection();
      if (textSection) textSection.style.display = toolId === 'text' ? '' : 'none';
      if (toolId === 'text') _syncTextControls();
      const shapeSection = document.getElementById('ge-shape-section');
      if (shapeSection) shapeSection.style.display = toolId === 'shape' ? '' : 'none';
      if (toolId === 'shape') _syncShapeControls();
      const gradientSection = document.getElementById('ge-gradient-section');
      if (gradientSection) gradientSection.style.display = toolId === 'gradient' ? '' : 'none';
      const geometrySection = document.getElementById('ge-layer-geometry-section');
      if (geometrySection) geometrySection.style.display = ['move', 'transform'].includes(toolId) ? '' : 'none';
      if (['move', 'transform'].includes(toolId)) _layerGeometry.sync();
      const colorRow = document.getElementById('ge-color-row');
      if (colorRow) colorRow.style.display = ['eraser', 'clone', 'heal', 'smudge', 'dodge', 'burn'].includes(toolId) ? 'none' : '';
      const colorLabel = colorRow?.querySelector('label');
      if (colorLabel) colorLabel.textContent = 'Colour';
      const sizeLabelEl = brushControls?.querySelector('.ge-size-slider')?.parentElement?.querySelector('label');
      if (sizeLabelEl && sizeLabelEl.firstChild && sizeLabelEl.firstChild.nodeType === Node.TEXT_NODE) {
        sizeLabelEl.firstChild.nodeValue = (toolId === 'eraser') ? 'Brush Size ' : 'Size ';
      }
      const brushSection = document.getElementById('ge-brush-section');
      if (brushSection) brushSection.style.display = ['brush', 'smudge', 'dodge', 'burn'].includes(toolId) ? '' : 'none';
      const brushTitle = brushSection?.querySelector('.ge-section-title > span');
      if (brushTitle) brushTitle.textContent = toolId === 'smudge' ? 'Smudge' : 'Brush';
      const smudgeStrengthRow = document.getElementById('ge-smudge-strength-row');
      if (smudgeStrengthRow) smudgeStrengthRow.style.display = toolId === 'smudge' ? '' : 'none';
      const cloneSection = document.getElementById('ge-clone-section');
      if (cloneSection) cloneSection.style.display = ['clone', 'heal'].includes(toolId) ? '' : 'none';
      const cloneTitle = cloneSection?.querySelector('.ge-section-title > span');
      if (cloneTitle) cloneTitle.textContent = toolId === 'heal' ? 'Healing' : 'Clone';
      const cloneHelp = cloneSection?.querySelector('.ge-section-help');
      if (cloneHelp) {
        cloneHelp.setAttribute('aria-label', toolId === 'heal' ? 'How healing works' : 'How clone works');
        cloneHelp.title = toolId === 'heal'
          ? 'Paint over a small blemish to blend it with nearby pixels, or Alt-click (desktop) / double-tap (mobile) to sample a source first. Size / Opacity / Flow / Softness come from the Brush panel.'
          : 'Alt-click (desktop) or double-tap (mobile) somewhere on the canvas to set the sample source. Then drag elsewhere to clone those pixels onto the active layer. The source point moves with your brush so the offset stays constant. Size / Opacity / Flow / Softness come from the Brush panel.';
      }
      const cloneHintDesktop = cloneSection?.querySelector('.ge-clone-hint-desktop');
      const cloneHintMobile = cloneSection?.querySelector('.ge-clone-hint-mobile');
      if (toolId === 'heal') {
        if (cloneHintDesktop) cloneHintDesktop.textContent = 'Paint over, or Alt-click to sample';
        if (cloneHintMobile) cloneHintMobile.textContent = 'Paint over, or double-tap to sample';
      } else {
        if (cloneHintDesktop) cloneHintDesktop.textContent = 'Alt-click';
        if (cloneHintMobile) cloneHintMobile.textContent = 'Double-tap';
      }
      const eyedropperSection = document.getElementById('ge-eyedropper-section');
      if (eyedropperSection) eyedropperSection.style.display = toolId === 'eyedropper' ? '' : 'none';
      const lassoSection = document.getElementById('ge-lasso-section');
      if (lassoSection) lassoSection.style.display = state.tool === 'lasso' ? '' : 'none';
      const marqueeSection = document.getElementById('ge-marquee-section');
      if (marqueeSection) marqueeSection.style.display = state.tool === 'marquee' ? '' : 'none';
      const wandSection = document.getElementById('ge-wand-section');
      if (wandSection) wandSection.style.display = state.tool === 'wand' ? '' : 'none';
      const samSection = document.getElementById('ge-sam-section');
      if (samSection) samSection.style.display = state.tool === 'sam' ? '' : 'none';
      const inpaintSection = document.getElementById('ge-inpaint-section');
      if (inpaintSection) {
        if (state.tool === 'inpaint') {
          if (reactivated) inpaintSection.classList.toggle('dismissed');
          else inpaintSection.classList.remove('dismissed');
          inpaintSection.style.display = inpaintSection.classList.contains('dismissed') ? 'none' : '';
          const inpaintOpen = !inpaintSection.classList.contains('dismissed');
          controls?.classList.toggle('ge-inpaint-popover-host', inpaintOpen && window.innerWidth > 820);
          if (inpaintOpen) _positionInpaintPanel(_btn);
        } else {
          controls?.classList.remove('ge-inpaint-popover-host');
          inpaintSection.classList.remove('dismissed');
          inpaintSection.style.display = 'none';
        }
      }
      if (state.tool === 'inpaint') {
        if (state.wandMask && state.wandLayerId) {
          _wandToMask();
        }
        if (!state.inpaintBrushInitialised) {
          state.brushSize = _INPAINT_DEFAULT_BRUSH;
          state.inpaintBrushInitialised = true;
          const inp = document.getElementById('ge-inpaint-brush-slider');
          if (inp) {
            const pos = Math.round(Math.log(Math.max(1, state.brushSize)) / Math.log(800) * 1000);
            inp.value = String(pos);
            const lbl = document.getElementById('ge-inpaint-brush-label');
            if (lbl) lbl.textContent = `${state.brushSize}px`;
          }
        }
        const parent = _activeParentLayer();
        const selectionMasks = (parent?.masks || []).filter(m => m.mode !== 'layer');
        if (selectionMasks.length) {
          const current = _getActiveMaskLayer();
          if (!current || current.mode === 'layer') {
            parent.activeMaskId = selectionMasks[selectionMasks.length - 1].id;
          }
          const m = _getActiveMaskLayer();
          if (m) { state.maskCanvas = m.canvas; state.maskCtx = m.ctx; }
        } else {
          const mask = _ensureActiveMaskLayer();
          if (mask) {
            state.maskCanvas = mask.canvas;
            state.maskCtx = mask.ctx;
            _renderLayerPanel();
          }
        }
        if (!state.maskVisible) {
          state.maskVisible = true;
          const maskBtn = document.getElementById('ge-mask-vis');
          if (maskBtn) {
            maskBtn.innerHTML = svgIcon('eye', { size: 14 });
            maskBtn.title = 'Hide mask';
            maskBtn.classList.add('visible');
          }
        }
      }
      const eraserSection = document.getElementById('ge-eraser-section');
      if (eraserSection) eraserSection.style.display = state.tool === 'eraser' ? '' : 'none';
      const sharpenSection = document.getElementById('ge-sharpen-section');
      if (sharpenSection) sharpenSection.style.display = state.tool === 'sharpen' ? '' : 'none';
      const rembgSection = document.getElementById('ge-rembg-section');
      if (rembgSection) {
        const show = state.tool === 'rembg';
        rembgSection.style.display = show ? '' : 'none';
      }
      const importSection = document.getElementById('ge-import-section');
      if (importSection) importSection.style.display = state.tool === 'import' ? '' : 'none';
      const harmonizeSection = document.getElementById('ge-harmonize-section');
      if (harmonizeSection) harmonizeSection.style.display = state.tool === 'harmonize' ? '' : 'none';
      const upscaleSection = document.getElementById('ge-upscale-section');
      if (upscaleSection) upscaleSection.style.display = state.tool === 'upscale' ? '' : 'none';
      const styleSection = document.getElementById('ge-style-section');
      if (styleSection) styleSection.style.display = state.tool === 'style' ? '' : 'none';
      const useCircle = ['brush', 'eraser', 'inpaint', 'lasso', 'clone', 'heal', 'smudge', 'dodge', 'burn'].includes(state.tool);
      if (state.mainCanvas) {
        const moveCursorSvg = `data:image/svg+xml;utf8,${encodeURIComponent(
          svgIcon('move', { size: 24, attrs: 'xmlns="http://www.w3.org/2000/svg" style="color:#000;fill:#fff"' })
        )}`;
        let cursor = 'crosshair';
        if (state.tool === 'move') cursor = `url("${moveCursorSvg}") 12 12, move`;
        else if (state.tool === 'hand') cursor = 'grab';
        else if (state.tool === 'transform') cursor = 'default';
        else if (useCircle) cursor = 'none';
        state.mainCanvas.style.cursor = cursor;
      }
      if (state.cursorEl) state.cursorEl.style.display = useCircle ? '' : 'none';
      canvasNavigation?.updateCursor();
      composite();
    },
  });
  const topBar = _buildTopbar();
  container.appendChild(topBar);

  const editorBody = document.createElement('div');
  editorBody.className = 'ge-editor-body';
  editorBody.appendChild(toolbar);

  const canvasArea = document.createElement('div');
  canvasArea.className = 'ge-canvas-area';
  state.mainCanvas = document.createElement('canvas');
  state.mainCanvas.className = 'ge-main-canvas';
  state.mainCtx = state.mainCanvas.getContext('2d');
  if (state.tool === 'move') {
    const svg = `data:image/svg+xml;utf8,${encodeURIComponent(
      svgIcon('move', { size: 24, attrs: 'xmlns="http://www.w3.org/2000/svg" style="color:#000;fill:#fff"' })
    )}`;
    state.mainCanvas.style.cursor = `url("${svg}") 12 12, move`;
  } else {
    state.mainCanvas.style.cursor = 'crosshair';
  }
  canvasArea.appendChild(state.mainCanvas);
  state.textEditor = createTextEditOverlay({
    state,
    onInput: (layer, value, input, frameWidth) => {
      if (!layer?.text) return;
      _rerenderTextLayer(layer, {
        ...layer.text,
        content: value,
        frameWidth: frameWidth || layer.text.frameWidth,
        autoWidth: false,
      }, false);
      _syncTextControls();
    },
    onCommit: layer => {
      if (!layer) return;
      _renderLayerPanel();
      _syncTextControls();
      _schedulePersist();
    },
    onCancel: () => undo(),
  });

  state.selectionOverlay = document.createElement('canvas');
  state.selectionOverlay.className = 'ge-selection-overlay';
  state.selectionOverlayCtx = state.selectionOverlay.getContext('2d');
  canvasArea.appendChild(state.selectionOverlay);

  state.transformOverlay = document.createElement('canvas');
  state.transformOverlay.className = 'ge-transform-overlay';
  state.transformOverlayCtx = state.transformOverlay.getContext('2d');
  canvasArea.appendChild(state.transformOverlay);
  canvasArea.appendChild(_buildQuickMaskBar());
  canvasArea.appendChild(_buildAiCommandBox());
  state.precisionGuides = createPrecisionGuides({
    canvasArea,
    composite,
    saveState: _saveState,
    schedulePersist: _schedulePersist,
  });
  canvasArea.addEventListener('scroll', () => {
    _syncSelectionOverlay();
    if (state.transformActive) _drawTransformHandles();
  }, { passive: true });

  canvasNavigation = wireCanvasEvents({
    canvasArea,
    beginDraw: _beginDraw,
    continueDraw: _continueDraw,
    endDraw: _endDraw,
    cancelDraw: () => {
      if (state.tool === 'pen') { _penTool.cancel(); return; }
      if (state.transformActive) _cancelTransform();
      else if (state.drawing) _strokeTool.cancel();
      else if (state.gradientActive) _gradientTool.cancel();
      else if (state.marqueeActive || state.selectionMoving) _marqueeTool.cancel('pointercancel');
      else if (state.lassoActive || state.lassoPoints.length) _cancelLasso();
      else if (state.cropRect || state.cropping || state.cropMoving) _cancelCrop('pointercancel');
      else if (_shapeDraft) _cancelShapeDraft();
    },
    updateBrushCursor: (e) => _updateBrushCursor(e),
    updateEyedropperPreview: (e, leaving = false) => {
      if (leaving) return _eyedropperTool.clearPreview();
      if (e) _eyedropperTool.preview(e);
    },
    syncZoomControls: () => _syncZoomControls(),
    onViewportChange: () => state.precisionGuides?.redrawRulers(),
  });

  editorBody.appendChild(canvasArea);

  const { rightPanel, controls, layerPanel } = buildRightPanel({
    controlsHTML: _controlsHTML,
    layerPanelHTML: _layerPanelHTML,
  });
  editorBody.appendChild(rightPanel);
  container.appendChild(editorBody);
  container.appendChild(_buildZoomFooter());
  _wireInpaintPopoverWindow();

  wireSliderUx({ registerDocClickAway: _registerDocClickAway });

  const _shortcutsPopover = createShortcutsPopover();
  const _toggleShortcuts = _shortcutsPopover.toggleShortcuts;
  document.getElementById('ge-shortcuts-btn')?.addEventListener('click', () => _toggleShortcuts());

  controls.querySelector('.ge-color-picker').addEventListener('input', (e) => { state.color = e.target.value; });
  controls.querySelectorAll('.ge-color-picker').forEach(attachColorPicker);
  const gradientStart = controls.querySelector('#ge-gradient-start');
  const gradientEnd = controls.querySelector('#ge-gradient-end');
  const gradientMid = controls.querySelector('#ge-gradient-mid');
  const gradientMidEnabled = controls.querySelector('#ge-gradient-mid-enabled');
  const gradientMidPosition = controls.querySelector('#ge-gradient-mid-position');
  const gradientExtraStops = controls.querySelector('#ge-gradient-extra-stops');
  const gradientEndAlpha = controls.querySelector('#ge-gradient-end-alpha');
  const gradientOpacity = controls.querySelector('#ge-gradient-opacity');
  const gradientType = controls.querySelector('#ge-gradient-type');
  gradientType?.addEventListener('change', e => { state.gradientType = e.target.value; });
  if (gradientType) gradientType.value = state.gradientType || 'linear-gradient';
  gradientStart?.addEventListener('input', e => { state.gradientStart = e.target.value; });
  gradientEnd?.addEventListener('input', e => { state.gradientEnd = e.target.value; });
  gradientMid?.addEventListener('input', e => { state.gradientMid = e.target.value; });
  gradientMidEnabled?.addEventListener('change', e => {
    state.gradientMidEnabled = e.target.checked;
    if (gradientMid) gradientMid.disabled = !state.gradientMidEnabled;
    if (gradientMidPosition) gradientMidPosition.disabled = !state.gradientMidEnabled;
  });
  gradientMidPosition?.addEventListener('input', e => {
    state.gradientMidPosition = Number(e.target.value);
    const label = controls.querySelector('#ge-gradient-mid-position-label');
    if (label) label.textContent = `${state.gradientMidPosition}%`;
  });
  if (gradientMid) gradientMid.value = state.gradientMid;
  if (gradientMidEnabled) gradientMidEnabled.checked = state.gradientMidEnabled;
  if (gradientMidPosition) gradientMidPosition.value = String(state.gradientMidPosition);
  if (gradientMid) gradientMid.disabled = !state.gradientMidEnabled;
  if (gradientMidPosition) gradientMidPosition.disabled = !state.gradientMidEnabled;
  const gradientMidPositionLabel = controls.querySelector('#ge-gradient-mid-position-label');
  if (gradientMidPositionLabel) gradientMidPositionLabel.textContent = `${state.gradientMidPosition}%`;
  const readGradientExtraStops = () => [...(gradientExtraStops?.querySelectorAll('[data-gradient-extra-stop]') || [])].map(row => ({
    color: row.querySelector('[data-gradient-stop-color]')?.value || '#808080',
    position: Number(row.querySelector('[data-gradient-stop-position]')?.value) || 50,
  }));
  const renderGradientExtraStops = () => {
    if (!gradientExtraStops) return;
    const stops = state.gradientStops?.length ? state.gradientStops : readGradientExtraStops();
    gradientExtraStops.innerHTML = stops.map((stop, index) => `
      <div class="ge-gradient-extra-stop" data-gradient-extra-stop>
        <label class="ge-text-field"><span>Stop ${index + 1}</span><input type="color" class="ge-color-picker" data-gradient-stop-color value="${String(stop.color).replace(/"/g, '&quot;')}" /></label>
        <label class="ge-text-field"><span>Position</span><input type="number" min="1" max="99" step="1" data-gradient-stop-position value="${Math.max(1, Math.min(99, stop.position))}" /></label>
        <button type="button" class="ge-btn ge-btn-sm ge-gradient-stop-remove" data-gradient-stop-remove title="Remove gradient stop" aria-label="Remove gradient stop">${CLOSE_ICON}</button>
      </div>`).join('');
    gradientExtraStops.querySelectorAll('.ge-color-picker').forEach(attachColorPicker);
  };
  if (gradientExtraStops && state.gradientStops?.length) renderGradientExtraStops();
  controls.querySelector('#ge-gradient-add-stop')?.addEventListener('click', () => {
    const stops = [
      { position: 0 },
      ...(gradientMidEnabled?.checked ? [{ position: Number(gradientMidPosition?.value) || 50 }] : []),
      ...readGradientExtraStops(),
      { position: 100 },
    ].sort((a, b) => a.position - b.position);
    if (stops.length >= 12) return;
    let largestGap = 0;
    let position = 50;
    for (let index = 1; index < stops.length; index += 1) {
      const gap = stops[index].position - stops[index - 1].position;
      if (gap > largestGap) {
        largestGap = gap;
        position = Math.round(stops[index - 1].position + gap / 2);
      }
    }
    _saveState('Add gradient stop');
    state.gradientStops = [...readGradientExtraStops(), { position, color: '#808080' }];
    renderGradientExtraStops();
  });
  gradientExtraStops?.addEventListener('click', event => {
    const remove = event.target.closest('[data-gradient-stop-remove]');
    if (!remove) return;
    const row = remove.closest('[data-gradient-extra-stop]');
    const rows = [...gradientExtraStops.querySelectorAll('[data-gradient-extra-stop]')];
    const index = rows.indexOf(row);
    if (index < 0) return;
    const next = readGradientExtraStops();
    _saveState('Remove gradient stop');
    next.splice(index, 1);
    state.gradientStops = next;
    renderGradientExtraStops();
  });
  gradientExtraStops?.addEventListener('focusin', event => {
    if (event.target.matches('[data-gradient-stop-color], [data-gradient-stop-position]')) event.target.dataset.geHistorySaved = 'false';
  });
  gradientExtraStops?.addEventListener('input', event => {
    if (!event.target.matches('[data-gradient-stop-color], [data-gradient-stop-position]')) return;
    if (event.target.dataset.geHistorySaved !== 'true') {
      _saveState('Edit gradient stop');
      event.target.dataset.geHistorySaved = 'true';
    }
    state.gradientStops = readGradientExtraStops();
  });
  gradientEndAlpha?.addEventListener('input', e => {
    state.gradientEndAlpha = Number(e.target.value);
    const label = controls.querySelector('#ge-gradient-end-alpha-label');
    if (label) label.textContent = `${state.gradientEndAlpha}%`;
  });
  gradientOpacity?.addEventListener('input', e => {
    state.gradientOpacity = Number(e.target.value);
    const label = controls.querySelector('#ge-gradient-opacity-label');
    if (label) label.textContent = `${state.gradientOpacity}%`;
  });
  controls.querySelector('#ge-clone-source-clear')?.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();
    state.cloneSourceX = null;
    state.cloneSourceY = null;
    state.cloneSourceLayerId = null;
    state.cloneSourceSnapshot = null;
    state.cloneSourceOffsetX = 0;
    state.cloneSourceOffsetY = 0;
    _syncCloneSourceUi();
    uiModule?.showToast?.('Sampled source cleared');
  });
  const cloneSampleMode = controls.querySelector('#ge-clone-sample-mode');
  if (cloneSampleMode) {
    cloneSampleMode.value = state.cloneSampleMode || 'active-layer';
    cloneSampleMode.addEventListener('change', event => {
      state.cloneSampleMode = event.target.value === 'composite' ? 'composite' : 'active-layer';
      state.cloneSourceX = null;
      state.cloneSourceY = null;
      state.cloneSourceLayerId = null;
      state.cloneSourceSnapshot = null;
      state.cloneSourceOffsetX = 0;
      state.cloneSourceOffsetY = 0;
      _syncCloneSourceUi();
      uiModule?.showToast?.('Sample source cleared');
    });
  }
  _syncCloneSourceUi();
  _wireTextControls(controls);
  _wireShapeControls(controls);
  _layerGeometry.wire(controls);
  controls.querySelectorAll('.ge-color-picker').forEach(el => {
    el.value = el.value;
  });
  const initBrushCtrl = document.getElementById('ge-brush-controls');
  if (initBrushCtrl) initBrushCtrl.style.display = 'none';
  const initGradientCtrl = document.getElementById('ge-gradient-section');
  if (initGradientCtrl) initGradientCtrl.style.display = 'none';
  function _brushSizeSync(source) {
    const globalLabel = controls.querySelector('.ge-size-label');
    const globalInput = controls.querySelector('.ge-size-slider');
    const inpaintLabel = document.getElementById('ge-inpaint-brush-label');
    const inpaintInput = document.getElementById('ge-inpaint-brush-slider');
    const pos = Math.round(Math.log(Math.max(1, state.brushSize)) / Math.log(800) * 1000);
    if (globalLabel) globalLabel.textContent = state.brushSize + 'px';
    if (inpaintLabel) inpaintLabel.textContent = state.brushSize + 'px';
    if (globalInput && source !== globalInput) globalInput.value = String(pos);
    if (inpaintInput && source !== inpaintInput) inpaintInput.value = String(pos);
    const cursorX = Number(state.cursorEl?.dataset.clientX);
    const cursorY = Number(state.cursorEl?.dataset.clientY);
    if (state.cursorEl && state.cursorEl.style.display !== 'none'
      && Number.isFinite(cursorX) && Number.isFinite(cursorY)) {
      _updateBrushCursor({ clientX: cursorX, clientY: cursorY });
    }
  }
  function _wireBrushSlider(el) {
    if (!el) return;
    el.addEventListener('input', (e) => {
      const pos = parseInt(e.target.value, 10);
      state.brushSize = Math.max(1, Math.round(Math.pow(800, pos / 1000)));
      _brushSizeSync(e.target);
    });
  }
  _wireBrushSlider(controls.querySelector('.ge-size-slider'));
  _wireBrushSlider(document.getElementById('ge-inpaint-brush-slider'));
  wireTopbar({
    undo, redo,
    toggleHistoryPanel: _toggleHistoryPanel,
    toggleCompare: _toggleCompare,
    fitZoom: () => _fitZoom(),
    applyZoom: () => _applyZoom(),
    exportToGallery, downloadPNG,
    saveProject: () => _saveProject(),
    loadProjectPrompt: () => _loadProjectPrompt(),
    activeLayer,
    saveState: _saveState,
    applyEdgeFeather: _applyEdgeFeather,
    composite,
    registerDocClickAway: _registerDocClickAway,
    uiModule,
  });
  wireViewMenu({
    closeOtherTopbarMenus: _closeOtherTopbarMenus,
    registerDocClickAway: _registerDocClickAway,
    precisionGuides: state.precisionGuides,
    composite,
    schedulePersist: _schedulePersist,
  });
  async function _doFillSelection() {
    const selection = _selectionMaskAsDocument({ materializeLasso: true });
    const layer = await _preparePixelTarget('filling pixels');
    if (!layer) return;
    const off = layer.offset;
    const w = layer.canvas.width;
    const h = layer.canvas.height;
    const ox = Number(off?.x) || 0, oy = Number(off?.y) || 0;
    let rect = { x: 0, y: 0, w, h };
    if (selection) {
      const bounds = _maskBounds(selection);
      const pad = Number.isInteger(ox) && Number.isInteger(oy) ? 0 : 1;
      rect = _clampRect(bounds && {
        x: bounds.x - ox - pad, y: bounds.y - oy - pad, w: bounds.w + 2 * pad, h: bounds.h + 2 * pad,
      }, w, h);
    }
    _saveState(selection ? 'Fill selection' : 'Fill layer');
    const locked = !layer.mask && _isLayerTransparencyLocked(state, layer.parent);
    if (!selection && !locked && _isOpaqueColor(state.color)) {
      _drawTracked(layer.ctx, rect, () => {
        layer.ctx.save();
        layer.ctx.globalAlpha = 1;
        layer.ctx.globalCompositeOperation = 'source-over';
        layer.ctx.fillStyle = state.color;
        layer.ctx.fillRect(0, 0, w, h);
        layer.ctx.restore();
      });
      const pixel = layer.ctx.getImageData(0, 0, 1, 1).data;
      _setCachedForCanvas(layer.canvas, _UNIFORM_KEY, new Uint32Array(pixel.buffer, pixel.byteOffset, 1)[0]);
    } else if (rect) {
      const stencil = document.createElement('canvas');
      stencil.width = rect.w; stencil.height = rect.h;
      const sctx = stencil.getContext('2d');
      if (selection) {
        sctx.drawImage(selection, -ox - rect.x, -oy - rect.y);
      } else {
        sctx.fillStyle = '#fff';
        sctx.fillRect(0, 0, rect.w, rect.h);
      }
      sctx.globalCompositeOperation = 'source-in';
      sctx.fillStyle = state.color;
      sctx.fillRect(0, 0, rect.w, rect.h);
      _drawTracked(layer.ctx, rect, () => {
        layer.ctx.save();
        if (locked) layer.ctx.globalCompositeOperation = 'source-atop';
        layer.ctx.drawImage(stencil, rect.x, rect.y);
        layer.ctx.restore();
      });
    }
    composite();
    _renderLayerPanel();
    if (uiModule) uiModule.showToast('Filled');
    _schedulePersist();
  }
  document.getElementById('ge-layer-fill')?.addEventListener('click', () => _doFillSelection());
  document.getElementById('ge-pen-commit')?.addEventListener('click', () => _penTool.commit());
  document.getElementById('ge-pen-cancel')?.addEventListener('click', () => _penTool.cancel());
  document.getElementById('ge-crop-apply')?.addEventListener('click', () => _applyCrop());
  document.getElementById('ge-crop-cancel')?.addEventListener('click', () => _clearCrop());
  document.getElementById('ge-crop-section')?.addEventListener('click', (e) => {
    const b = e.target.closest('[data-crop-ratio]');
    if (b) _pickCropRatio(b.dataset.cropRatio);
  });

  wireAIModelSelectors({
    container,
    apiBase: API_BASE,
  });

  document.getElementById('ge-save').addEventListener('click', async () => {
    if (state.fileSaveTarget) { await _saveToFileTarget(); return; }
    if (!state.imageId) {
      await exportToGallery();
      return;
    }
    const endBusy = _saveButtonBusy('Saving…');
    let blob = null;
    let savedOk = false;
    let imageFailedText = '';
    const t0 = performance.now();
    try {
      const flat = flatten();
      const ext = (state.originalExt || 'png').toLowerCase();
      const isJpeg = ext === 'jpg' || ext === 'jpeg';
      const mime = isJpeg ? 'image/jpeg' : 'image/png';
      const quality = isJpeg ? 0.92 : undefined;
      blob = await new Promise((resolve, reject) => {
        flat.toBlob(b => b ? resolve(b) : reject(new Error('Canvas encode failed')), mime, quality);
      });
      const fd = new FormData();
      fd.append('image', blob, `edited.${isJpeg ? 'jpg' : 'png'}`);
      const resp = await fetch(`${API_BASE}/api/gallery/${state.imageId}/replace`, {
        method: 'POST',
        credentials: 'same-origin',
        body: fd,
      });
      if (!resp.ok && isImageFailure(resp)) throw await imageFailureError(resp);
      await throwIfNotOk(resp, 'Server error');
      const totalMs = Math.round(performance.now() - t0);
      if (uiModule) uiModule.showToast(`Saved over original (${fmtBytes(blob.size)} · ${(totalMs / 1000).toFixed(1)}s)`, 4000);
      window.dispatchEvent(new CustomEvent('gallery-refresh'));
      savedOk = true;
    } catch (e) {
      console.error('[save] error:', e);
      if (e?.imageFailed) {
        imageFailedText = e.message;
        return;
      }
      const sizeMB = blob ? ` (${fmtBytes(blob.size)})` : '';
      let msg = e?.message || 'unknown';
      if (e?.name === 'TypeError' || /fetch|network|load failed/i.test(msg)) {
        msg = `network dropped${sizeMB} — try "Save as copy" or check connection`;
      } else {
        msg += sizeMB;
      }
      if (uiModule) uiModule.showToast('Failed to save: ' + msg, 6000);
    } finally {
      endBusy();
      if (savedOk) {
        _setPhotoSaveState('saved');
        _flashSaveButtonOk();
      } else {
        _setPhotoSaveState('error');
      }
      if (imageFailedText) {
        queueMicrotask(async () => {
          if (await askImageRetry(`Save failed. ${imageFailedText}`)) document.getElementById('ge-save')?.click();
        });
      }
    }
  });

  wireTopbarOverflow({ container, registerDocClickAway: _registerDocClickAway });

  const { resizeCustomPrompt: _resizeCustomPrompt, renderSelectionMenu } = wireTopbarMenus({
    closeOtherTopbarMenus: _closeOtherTopbarMenus,
    registerDocClickAway: _registerDocClickAway,
    saveState: _saveState,
    composite,
    fitZoom: () => _fitZoom(),
    renderLayerPanel: () => _renderLayerPanel(),
    promptCanvasSize: (opts) => _promptCanvasSize(opts),
    doFillSelection: () => _doFillSelection(),
    rotateAllLayers: (deg) => _rotateAllLayers(deg),
    flipAllLayers: (axis) => _flipAllLayers(axis),
    applyGaussianBlur: () => _applyGaussianBlur(),
    applyZoomBlur: () => _applyZoomBlur(),
    addRetainedGaussianBlur: (presetName) => _addRetainedGaussianBlur(presetName),
    addRetainedEffect: (type, presetName) => _addRetainedEffect(type, presetName),
    selectAll: _selectAllSelection,
    deselectSelection: () => _deselectSelection(),
    reselectSelection: _reselectSelection,
    invertSelection: _invertSelection,
    transformSelection: _startSelectionTransform,
    refineSelection: _refineSelection,
    saveNamedSelection: _saveNamedSelection,
    loadNamedSelection: _loadNamedSelection,
    deleteNamedSelection: _deleteNamedSelection,
    uiModule,
  });
  state.renderSavedSelectionsMenu = renderSelectionMenu;

  wireInpaintControls({
    composite,
    applyInpaintFeather: _applyInpaintFeather,
    autoMatchInpaint: _autoMatchLastInpaintLayer,
    syncToolClearIndicators: () => _syncToolClearIndicators(),
    attachColorPicker,
    uiModule,
  });

  wireInpaintButtons({
    renderLayer: (layer) => _renderLayerOutput(layer),
    buildMergedMaskCanvas: () => _buildMergedMaskCanvas(),
    dilateMask: _dilateMask,
    applyInpaintFeather: _applyInpaintFeather,
    getSelectedAIEndpoint: (type) => _getSelectedAIEndpoint(type),
    ensureActiveMaskLayer: () => _ensureActiveMaskLayer(),
    saveState: _saveState,
    createLayer,
    composite,
    flatten,
    renderLayerPanel: () => _renderLayerPanel(),
    spinnerModule,
    uiModule,
  });

  wireStrokeToolSliders({
    onPresetApplied: () => {
      _brushSizeSync(null);
      const values = {
        'ge-brush-opacity': state.brushOpacity,
        'ge-brush-flow': state.brushFlow,
        'ge-brush-softness': state.brushSoftness,
      };
      Object.entries(values).forEach(([id, value]) => {
        const input = document.getElementById(id);
        if (!input) return;
        input.value = String(value);
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
    },
  });

  const { buildSelectionHintMask: _buildSelectionHintMask } = wireRembgAndSharpen({
    applyImageTool: _applyImageTool,
    composite,
    renderLayerPanel: () => _renderLayerPanel(),
    uiModule,
  });

  const { handleImportedImage: _handleImportedImage } = wireImport({
    container,
    saveState: _saveState,
    createLayer,
    composite,
    renderLayerPanel: () => _renderLayerPanel(),
    uiModule,
  });

  const { addEmptyLayer: _addEmptyLayer } = wireAIToolsMisc({
    apiBase: API_BASE,
    buildLayerBodyMask: _buildLayerBodyMask,
    buildSeamMask: _buildSeamMask,
    applyImageTool: _applyImageTool,
    flatten,
    saveState: _saveState,
    fitZoom: () => _fitZoom(),
    composite,
    createLayer,
    renderLayerPanel: () => _renderLayerPanel(),
    spinnerModule,
    uiModule,
    openAdjustmentLayer: (type, anchor) => _addAdjustmentLayer(type, anchor),
  });

  wireSelectionControls({
    composite,
    invertSelection: _invertSelection,
    lassoDeleteSelection: _lassoDeleteSelection,
    lassoCopyToLayer: _lassoCopyToLayer,
    lassoToMask: _lassoToMask,
    runMagicWand: (x, y, mode, opts) => _runMagicWand(x, y, mode, opts),
    wandClear: _wandClear,
    wandDeleteSelection: _wandDeleteSelection,
    wandCopyToNewLayer: _wandCopyToNewLayer,
    wandToMask: _wandToMask,
    buildSelectionHintMask: _buildSelectionHintMask,
    applyImageTool: _applyImageTool,
    uiModule,
    toggleQuickMask: _toggleQuickMask,
  });
  document.getElementById('ge-sam-find')?.addEventListener('click', () => _runSamTextSelection());
  document.getElementById('ge-sam-query')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      _runSamTextSelection();
    }
  });
  document.getElementById('ge-sam-clear')?.addEventListener('click', () => _wandClear());
  document.getElementById('ge-sam-mask')?.addEventListener('click', () => _wandToMask());
  document.getElementById('ge-sam-vis')?.addEventListener('click', () => {
    state.wandMaskVisible = !state.wandMaskVisible;
    const btn = document.getElementById('ge-sam-vis');
    if (btn) {
      btn.innerHTML = state.wandMaskVisible
        ? svgIcon('eye', { size: 14 })
        : svgIcon('eye-off', { size: 14 });
      btn.title = state.wandMaskVisible ? 'Hide selection overlay' : 'Show selection overlay';
      btn.classList.toggle('visible', state.wandMaskVisible);
    }
    composite();
  });
  _wireAiCommandBox();

  wireMergeButtons({
    saveState: _saveState,
    createLayer,
    renderLayerPanel: () => _renderLayerPanel(),
    composite,
    renderLayer: (layer) => _renderLayerOutput(layer),
    flatten,
    uiModule,
  });

  // Capture-phase Escape: editor cancels never close gallery.
  state.editorDocAbort?.abort();
  state.editorDocAbort = new AbortController();
  document.addEventListener('keydown', (e) => {
    if (!state.editorOpen) return;
    if (e.target?.closest?.('#styled-confirm-overlay')) return;
    // Inline rename owns Escape.
    const renameInput = e.key === 'Escape' && e.target?.closest?.('.ge-layer-name-input');
    if (renameInput) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      renameInput.dataset.cancelRename = 'true';
      renameInput.blur();
      return;
    }
    const sizePrompt = e.key === 'Escape' && e.target?.closest?.('#ge-canvas-size-overlay');
    if (sizePrompt) {
      sizePrompt._cancelCanvasSize?.();
      return;
    }
    if (e.key === 'Escape' && _shortcutsPopover.isOpen()) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _toggleShortcuts(false);
      return;
    }
    if (e.key === 'Enter' && state.cropRect && !state.cropping && !state.cropMoving) {
      const t = e.target;
      if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
      e.preventDefault();
      e.stopPropagation();
      _applyCrop();
      return;
    }
    if (e.key === 'Escape' && state.transformActive) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelTransform();
      return;
    }
    if (e.key === 'Escape' && (state.cropRect || state.cropping || state.cropMoving)) {
      e.preventDefault();
      e.stopPropagation();
      e.stopImmediatePropagation();
      _cancelCrop('escape');
      return;
    }
    if (e.key !== 'Escape') return;
    // Escape inert in Gallery Edit.
    e.preventDefault();
    e.stopPropagation();
    e.stopImmediatePropagation();
  }, { capture: true, signal: state.editorDocAbort.signal });

  wireKeyboardShortcuts({
    fillSelection: _doFillSelection,
    copyPixelsToClipboard: _copyPixelsToClipboard,
    toolbar, toolKeyMap: _toolKeyMap,
    composite, saveState: _saveState, undo, redo,
    toggleShortcuts: _toggleShortcuts,
    confirmTransform: _confirmTransform,
    cancelTransform: _cancelTransform,
    startTransform: _startTransform,
    nudgeTransform: _nudgeTransform,
    resizeCustomPrompt: _resizeCustomPrompt,
    addEmptyLayer: _addEmptyLayer,
    brushSizeSync: _brushSizeSync,
    invertSelection: _invertSelection,
    wandDeleteSelection: _wandDeleteSelection,
    wandCopyToNewLayer: _wandCopyToNewLayer,
    lassoDeleteSelection: _lassoDeleteSelection,
    lassoCopyToLayer: _lassoCopyToLayer,
    lassoToMask: _lassoToMask,
    buildLassoMask: _buildLassoMask,
    drawLassoOverlay: _drawLassoOverlay,
    activeLayer,
    deleteSelectedLayers: () => _layerPanelRenderer.deleteSelectedLayers?.(),
    duplicateActiveLayer: () => _layerPanelRenderer.duplicateActiveLayer?.(),
    uiModule,
    setTemporaryPan: (active) => canvasNavigation?.setTemporaryPan(active),
    nudgeActiveLayer: (dx, dy) => _layerGeometry.nudge(dx, dy),
    endLayerNudge: () => _layerGeometry.endNudge(),
    toggleQuickMask: _toggleQuickMask,
    nudgeSelection: _nudgeSelectionBoundary,
    deselectSelection: () => _deselectSelection(),
  });
  container.setAttribute('tabindex', '0');

  wireClipboardAndDrop({
    container,
    saveState: _saveState,
    createLayer,
    renderLayerPanel: () => _renderLayerPanel(),
    composite,
    handleImportedImage: (img, sourceName) => _handleImportedImage(img, sourceName),
    uiModule,
  });
}
