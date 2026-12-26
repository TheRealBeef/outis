/**
 * Editor top bar markup. Caller wires IDs.
 * @returns {HTMLDivElement}
 */
import { CLOSE_ICON } from '../../../ui/widgets/closeIcon.js';
import { icon } from '../../../ui/widgets/icons.js';

export function buildTopbar() {
  const topBar = document.createElement('div');
  topBar.className = 'ge-topbar';
  topBar.innerHTML = `
    <div class="ge-topbar-left">
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-undo" title="Undo">
        <span class="ge-stacked-glyph">↩</span>
        <span class="ge-stacked-label">UNDO</span>
      </button>
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-redo" title="Redo">
        <span class="ge-stacked-glyph">↪</span>
        <span class="ge-stacked-label">REDO</span>
      </button>
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-history-btn" title="History — click an entry to jump to that state" aria-label="History">
        <span class="ge-stacked-glyph">${icon('file-clock', { size: 14 })}</span>
        <span class="ge-stacked-label">HISTORY</span>
      </button>
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-compare-btn" title="Show the document before editing" aria-label="Show the document before editing" aria-pressed="false">
        <span class="ge-stacked-glyph">${icon('ge-compare', { size: 14 })}</span>
        <span class="ge-stacked-label">BEFORE</span>
      </button>
    </div>
    <div class="ge-topbar-right">
      <div class="ge-view-wrap">
        <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-view-menu-btn" title="Canvas view" aria-haspopup="true">
          <span class="ge-stacked-glyph">${icon('eye', { size: 14 })}<span class="ge-stacked-caret">▾</span></span>
          <span class="ge-stacked-label">VIEW</span>
        </button>
        <div class="ge-view-menu dropdown" id="ge-view-menu" hidden>
          <button class="dropdown-item-compact ge-view-toggle" role="menuitemcheckbox" data-view-action="rulers"><span class="dropdown-icon ge-view-check">${icon('check', { size: 12 })}</span><span>Rulers</span></button>
          <button class="dropdown-item-compact ge-view-toggle" role="menuitemcheckbox" data-view-action="grid"><span class="dropdown-icon ge-view-check">${icon('check', { size: 12 })}</span><span>Grid</span></button>
          <label class="ge-view-grid-size"><span>Grid size</span><input id="ge-grid-size" type="number" min="2" max="1000" step="1" value="16"><span>px</span></label>
          <div class="dropdown-section-divider"></div>
          <button class="dropdown-item-compact ge-view-toggle" role="menuitemcheckbox" data-view-action="snap"><span class="dropdown-icon ge-view-check">${icon('check', { size: 12 })}</span><span>Snap</span></button>
          <button class="dropdown-item-compact ge-view-toggle" role="menuitemcheckbox" data-view-action="snap-grid"><span class="dropdown-icon ge-view-check">${icon('check', { size: 12 })}</span><span>Snap to grid</span></button>
          <button class="dropdown-item-compact" data-view-action="clear-guides"><span class="dropdown-icon">${CLOSE_ICON}</span><span>Clear guides</span></button>
        </div>
      </div>
      <div class="ge-image-wrap">
        <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-image-menu-btn" title="Image actions" aria-haspopup="true">
          <span class="ge-stacked-glyph">${icon('image', { size: 14 })}<span class="ge-stacked-caret">▾</span></span>
          <span class="ge-stacked-label">IMAGE</span>
        </button>
        <div class="ge-image-menu dropdown" id="ge-image-menu" hidden>
          <button class="dropdown-item-compact" data-image-action="fill" title="Fill with foreground colour (Alt+Backspace)"><span>Fill</span></button>
          <button class="dropdown-item-compact" data-image-action="canvas-size">
            <span class="dropdown-icon">⤢</span>
            <span>Canvas Size...</span>
          </button>
          <button class="dropdown-item-compact" data-image-action="image-size">
            <span class="dropdown-icon">${icon('maximize', { size: 12 })}</span>
            <span>Image Size...</span>
          </button>
          <div class="ge-filter-submenu-label">Transform</div>
          <button class="dropdown-item-compact" data-image-action="rotate-90">
            <span class="dropdown-icon">${icon('refresh-cw', { size: 12 })}</span>
            <span>Rotate 90° CW</span>
          </button>
          <button class="dropdown-item-compact" data-image-action="rotate-180">
            <span class="dropdown-icon">${icon('rotate-ccw', { size: 12 })}</span>
            <span>Rotate 180°</span>
          </button>
          <button class="dropdown-item-compact" data-image-action="flip-h">
            <span class="dropdown-icon">${icon('ge-flip-h', { size: 12 })}</span>
            <span>Flip horizontal</span>
          </button>
          <button class="dropdown-item-compact" data-image-action="flip-v">
            <span class="dropdown-icon">${icon('ge-flip-v', { size: 12 })}</span>
            <span>Flip vertical</span>
          </button>
        </div>
      </div>
      <div class="ge-selection-wrap">
        <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-selection-menu-btn" title="Selection actions" aria-haspopup="true">
          <span class="ge-stacked-glyph">${icon('square-dashed', { size: 14 })}<span class="ge-stacked-caret">▾</span></span>
          <span class="ge-stacked-label">SELECT</span>
        </button>
        <div class="ge-selection-menu dropdown" id="ge-selection-menu" hidden>
          <button class="dropdown-item-compact" data-selection-action="all"><span>Select All</span><span class="dropdown-shortcut">Ctrl+A</span></button>
          <button class="dropdown-item-compact" data-selection-action="deselect"><span>Deselect</span><span class="dropdown-shortcut">Ctrl+D</span></button>
          <button class="dropdown-item-compact" data-selection-action="reselect"><span>Reselect</span></button>
          <button class="dropdown-item-compact" data-selection-action="invert"><span>Invert</span><span class="dropdown-shortcut">Ctrl+Alt+Shift+I</span></button>
          <button class="dropdown-item-compact" data-selection-action="transform"><span>Transform Selection</span></button>
          <button class="dropdown-item-compact" data-selection-action="refine"><span>Refine Selection…</span></button>
          <div class="dropdown-section-divider"></div>
          <div class="ge-selection-save-row">
            <input id="ge-selection-name" type="text" maxlength="100" placeholder="Selection name" aria-label="Saved selection name" />
            <button type="button" class="ge-icon-btn" data-selection-action="save" title="Save current selection" aria-label="Save current selection">
              ${icon('save', { size: 13 })}
            </button>
          </div>
          <div class="ge-filter-submenu-label">Saved selections</div>
          <div id="ge-saved-selection-list" class="ge-saved-selection-list"></div>
        </div>
      </div>
      <div class="ge-filter-wrap">
        <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-filter-menu-btn" title="Filters" aria-haspopup="true">
          <span class="ge-stacked-glyph">${icon('funnel', { size: 14 })}<span class="ge-stacked-caret">▾</span></span>
          <span class="ge-stacked-label">FILTER</span>
        </button>
        <div class="ge-filter-menu dropdown" id="ge-filter-menu" hidden>
          <div class="ge-filter-submenu-label">Retained effects</div>
          <button class="dropdown-item-compact" data-filter-action="effect-blur-gaussian">
            <span class="dropdown-icon ge-blur-icon ge-blur-gaussian" aria-hidden="true"></span>
            <span>Gaussian Blur (retained)…</span>
          </button>
          <button class="dropdown-item-compact" data-filter-action="effect-sharpen">
            <span class="dropdown-icon" aria-hidden="true">◈</span>
            <span>Sharpen (retained)…</span>
          </button>
          <button class="dropdown-item-compact" data-filter-action="effect-color-overlay">
            <span class="dropdown-icon" aria-hidden="true">◐</span>
            <span>Colour Overlay (retained)…</span>
          </button>
          <button class="dropdown-item-compact" data-filter-action="effect-drop-shadow">
            <span class="dropdown-icon" aria-hidden="true">◒</span>
            <span>Drop Shadow (retained)…</span>
          </button>
          <button class="dropdown-item-compact" data-filter-action="effect-stroke">
            <span class="dropdown-icon" aria-hidden="true">□</span>
            <span>Stroke (retained)…</span>
          </button>
          <div class="ge-filter-submenu-label">Presets</div>
          <button class="dropdown-item-compact" data-filter-action="effect-preset-soft-blur"><span>Soft Blur</span></button>
          <button class="dropdown-item-compact" data-filter-action="effect-preset-crisp-detail"><span>Crisp Detail</span></button>
          <button class="dropdown-item-compact" data-filter-action="effect-preset-soft-shadow"><span>Soft Shadow</span></button>
          <button class="dropdown-item-compact" data-filter-action="effect-preset-white-outline"><span>White Outline</span></button>
          <div class="ge-filter-submenu-label">Blur</div>
          <button class="dropdown-item-compact" data-filter-action="blur-gaussian">
            <span class="dropdown-icon ge-blur-icon ge-blur-gaussian" aria-hidden="true"></span>
            <span>Gaussian Blur…</span>
          </button>
          <button class="dropdown-item-compact" data-filter-action="blur-zoom">
            <span class="dropdown-icon ge-blur-icon ge-blur-zoom" aria-hidden="true"></span>
            <span>Zoom Blur…</span>
          </button>
        </div>
      </div>
      <span class="ge-topbar-sep"></span>
      <button class="ge-btn ge-btn-sm" id="ge-shortcuts-btn" title="Keyboard shortcuts (?)" aria-label="Shortcuts">
        ${icon('keyboard', { size: 14 })}
      </button>
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-import-topbar" title="Import image as layer">
        <span class="ge-stacked-glyph">${icon('share', { size: 14 })}</span>
        <span class="ge-stacked-label">IMPORT</span>
      </button>
      <div class="ge-save-wrap">

        <span class="ge-draft-status" id="ge-draft-status" role="status" aria-live="polite" data-state="saved" hidden></span>
        <button class="ge-btn ge-btn-sm ge-btn-primary ge-stacked-btn" id="ge-save-menu-btn" title="Save options" data-state="clean">
          <span class="ge-stacked-glyph">
            ${icon('save', { size: 14, cls: 'ge-save-state-icon ge-save-state-dirty' })}
            ${icon('check', { size: 14, cls: 'ge-save-state-icon ge-save-state-saved', attrs: 'hidden' })}
            ${icon('circle-alert', { size: 14, cls: 'ge-save-state-icon ge-save-state-error', attrs: 'hidden' })}
          </span>
          <span class="ge-stacked-label ge-save-label" id="ge-save-label">Save</span>
        </button>
        <div class="ge-save-menu dropdown" id="ge-save-menu" hidden>
          <div class="dropdown-section-label">Image</div>
          <button class="dropdown-item-compact" id="ge-save" title="Overwrite the original image">
            <span class="dropdown-icon">${icon('save', { size: 14 })}</span>
            <span>Save over original</span>
            <span class="dropdown-shortcut">Ctrl+S</span>
          </button>
          <button class="dropdown-item-compact" id="ge-export-gallery" title="Save as a new image in the gallery">
            <span class="dropdown-icon">${icon('file-plus', { size: 14 })}</span>
            <span>Save as copy</span>
            <span class="dropdown-shortcut">Ctrl+Shift+S</span>
          </button>
          <button class="dropdown-item-compact" id="ge-download" title="Export an image to your computer">
            <span class="dropdown-icon">${icon('download', { size: 14 })}</span>
            <span>Export image...</span>
          </button>
          <div class="dropdown-section-divider"></div>
          <div class="dropdown-section-label">Project</div>
          <button class="dropdown-item-compact" id="ge-save-project" title="Save layered project (.json) — keeps every layer editable for later">
            <span class="dropdown-icon">${icon('copy', { size: 14 })}</span>
            <span>Save project (.json)</span>
          </button>
          <button class="dropdown-item-compact" id="ge-load-project" title="Open a previously-saved project file">
            <span class="dropdown-icon">${icon('folder', { size: 14 })}</span>
            <span>Load project…</span>
          </button>
        </div>
      </div>
    </div>
  `;
  return topBar;
}

export function buildZoomFooter() {
  const footer = document.createElement('div');
  footer.className = 'ge-editor-footer';
  footer.innerHTML = `
    <span class="ge-canvas-size" id="ge-canvas-size" title="Canvas size" hidden></span>
    <div class="ge-footer-zoom" role="group" aria-label="Canvas zoom">
      <button class="ge-btn ge-btn-sm" id="ge-zoom-out" title="Zoom out" aria-label="Zoom out">&minus;</button>
      <span class="ge-zoom-stack" aria-live="off">
        <span class="ge-zoom-glyph">${icon('search', { size: 14 })}</span>
        <span class="ge-zoom-label">100%</span>
      </span>
      <button class="ge-btn ge-btn-sm" id="ge-zoom-in" title="Zoom in" aria-label="Zoom in">+</button>
      <button class="ge-btn ge-btn-sm ge-stacked-btn" id="ge-zoom-100" title="Switch to actual size" aria-label="Fit view; switch to actual size" aria-pressed="false">
        <span class="ge-stacked-glyph">1:1</span><span class="ge-stacked-label">FIT</span>
      </button>
    </div>`;
  return footer;
}
