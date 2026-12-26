/**
 * Topbar wiring: undo, save, zoom, edge, menu coordination.
 *
 * @param {{
 *   undo:                 () => void,
 *   redo:                 () => void,
 *   toggleHistoryPanel:   () => void,
 *   toggleCompare:        () => void,
 *   fitZoom:              () => void,
 *   applyZoom:            () => void,
 *   exportToGallery:      () => void,
 *   downloadPNG:          () => void,
 *   saveProject:          () => void,
 *   loadProjectPrompt:    () => void,
 *   activeLayer:          () => object | null,
 *   saveState:            (label?: string) => void,
 *   applyEdgeFeather:     (layer: object, width: number, hardDelete: boolean) => void,
 *   composite:            () => void,
 *   registerDocClickAway: (handler: (e: Event) => void) => void,
 *   uiModule:             object,
 * }} deps
 */
import { state } from './state.js';
import { isLayerPixelLocked, isLayerTransparencyLocked } from './layer-groups.js';
import { placeNear } from '../../ui/widgets/placement.js';

const TOPBAR_MENU_IDS = ['ge-view-menu', 'ge-image-menu', 'ge-selection-menu', 'ge-filter-menu', 'ge-resize-menu', 'ge-save-menu'];
const TOPBAR_TRIGGER_IDS = ['ge-view-menu-btn', 'ge-image-menu-btn', 'ge-selection-menu-btn', 'ge-filter-menu-btn', 'ge-resize-menu-btn', 'ge-save-menu-btn'];

/** Close every topbar dropdown except `keepId`. */
export function closeOtherTopbarMenus(keepId) {
  for (const id of TOPBAR_MENU_IDS) {
    if (id === keepId) continue;
    const m = document.getElementById(id);
    if (m && !m.hidden) m.hidden = true;
  }
}

export function wireTopbar(deps) {
  const {
    undo, redo, toggleHistoryPanel, toggleCompare,
    fitZoom, applyZoom,
    exportToGallery, downloadPNG, saveProject, loadProjectPrompt,
    activeLayer, saveState, applyEdgeFeather, composite,
    registerDocClickAway, uiModule,
  } = deps;

  document.getElementById('ge-undo')?.addEventListener('click', undo);
  document.getElementById('ge-redo')?.addEventListener('click', redo);
  document.getElementById('ge-history-btn')?.addEventListener('click', toggleHistoryPanel);
  document.getElementById('ge-compare-btn')?.addEventListener('click', toggleCompare);

  {
    const editorRoot = document.getElementById('gallery-editor-container') || document;
    const saveBtn = editorRoot.querySelector('#ge-save-menu-btn');
    const saveWrap = saveBtn?.closest('.ge-save-wrap');
    const saveMenu = saveWrap?.querySelector('#ge-save-menu');
    if (saveBtn && saveMenu) {
      const saveTopbar = saveBtn.closest('.ge-topbar');
      document.querySelectorAll('body > #ge-save-menu').forEach((menu) => {
        if (menu !== saveMenu) menu.remove();
      });
      // reparent: modal transform breaks position: fixed
      if (saveMenu.parentNode !== document.body) {
        document.body.appendChild(saveMenu);
      }
      const setSaveMenuOpen = (open) => {
        saveMenu.hidden = !open;
        saveTopbar?.classList.toggle('ge-topbar-menu-open', !!open);
      };
      const positionSaveMenu = () => {
        placeNear(saveBtn, saveMenu, { align: 'end', gap: 2 });
      };
      saveBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const willOpen = saveMenu.hidden;
        setSaveMenuOpen(willOpen);
        if (willOpen) positionSaveMenu();
      });
      saveMenu.addEventListener('click', () => { setSaveMenuOpen(false); });
      window.addEventListener('resize', () => { if (!saveMenu.hidden) positionSaveMenu(); });
      registerDocClickAway((e) => {
        if (!saveMenu.hidden && !saveMenu.contains(e.target) && !saveBtn.contains(e.target)) {
          setSaveMenuOpen(false);
        }
      });
    }
  }

  document.getElementById('ge-zoom-100')?.addEventListener('click', () => {
    if (state.zoomViewMode === 'scale' ||
        (Math.abs(state.zoom - 1) < 0.001 && state.zoomViewMode !== 'fit')) fitZoom();
    else { state.zoom = 1; state.zoomViewMode = 'scale'; applyZoom(); }
  });
  document.getElementById('ge-zoom-in')?.addEventListener('click', () => { state.zoom = Math.min(5, state.zoom * 1.25); applyZoom(); });
  document.getElementById('ge-zoom-out')?.addEventListener('click', () => { state.zoom = Math.max(0.1, state.zoom / 1.25); applyZoom(); });

  document.getElementById('ge-export-gallery')?.addEventListener('click', exportToGallery);
  document.getElementById('ge-download')?.addEventListener('click', downloadPNG);
  document.getElementById('ge-save-project')?.addEventListener('click', saveProject);
  document.getElementById('ge-load-project')?.addEventListener('click', loadProjectPrompt);

  // Global outside-click net for all menus.
  document.addEventListener('pointerdown', (e) => {
    for (const id of TOPBAR_MENU_IDS.concat(TOPBAR_TRIGGER_IDS)) {
      const el = document.getElementById(id);
      if (el && el.contains(e.target)) return;
    }
    for (const id of TOPBAR_MENU_IDS) {
      const m = document.getElementById(id);
      if (m && !m.hidden) m.hidden = true;
    }
  });

  async function applyEdgeAction(hardDelete) {
    const layer = activeLayer();
    if (!layer || isLayerPixelLocked(state, layer) || isLayerTransparencyLocked(state, layer)) {
      uiModule.showToast('Unlock image and transparent pixels before changing edges');
      return;
    }
    const widthInput = document.getElementById('ge-edge-width');
    const width = parseInt(widthInput?.value || '8');
    if (isNaN(width) || width < 1) { uiModule.showToast('Invalid width'); return; }
    if (!await applyEdgeFeather(layer, width, hardDelete)) return;
    composite();
    uiModule.showToast(hardDelete ? `Edges deleted ${width}px` : `Edges feathered ${width}px`);
  }
  {
    const btn = document.getElementById('ge-edge-menu-btn');
    const menu = document.getElementById('ge-edge-menu');
    if (btn && menu) {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const willOpen = menu.hidden;
        if (willOpen) closeOtherTopbarMenus('ge-edge-menu');
        menu.hidden = !menu.hidden;
        if (!menu.hidden) {
          setTimeout(() => document.getElementById('ge-edge-width')?.select(), 0);
        }
      });
      document.getElementById('ge-edge-feather')?.addEventListener('click', () => {
        menu.hidden = true;
        applyEdgeAction(false);
      });
      document.getElementById('ge-edge-delete')?.addEventListener('click', () => {
        menu.hidden = true;
        applyEdgeAction(true);
      });
      document.getElementById('ge-edge-width')?.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          menu.hidden = true;
          applyEdgeAction(false);
        }
      });
      registerDocClickAway((e) => {
        if (!menu.hidden && !menu.contains(e.target) && e.target !== btn) menu.hidden = true;
      });
    }
  }
}
