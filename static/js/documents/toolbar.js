/** Document editor: formatting toolbar: dropdowns, colors, AI writing menu, overflow and layout. */

import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import sessionModule from '../chat/sessions.js';
import spinnerModule from '../ui/widgets/spinner.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { attachColorPicker } from '../ui/theme/colorPicker.js?v=20261027b9';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { placeNear, clamp } from '../ui/widgets/placement.js';
import { _emailRichbodyActive } from './emailBody.js';
import { toggleFullscreen } from './previews.js';
import { _currentBlockTag, _focusRichTableCell, _restoreRichLinkRange, _richSelectionCell, _richTableCanMergeRight, _richTableCanSplitCell, applyMdFormat } from './richFormat.js';
import { _selectedRichImage } from './richImages.js';
import { _hideRichSelectionToolbar, _richSelectedSpacingBlockIndexes, _richSelectionChecklistItem, _richSelectionInlineCode, _richSpacingBlocks } from './richTools.js';
import { saveDocument } from './save.js';
import { _richInlineCodeTypingArmed, _setSavedFormatRichRange, _setSavedFormatTextareaSelection, activeDocId, docs } from './state.js';
import { docEditor } from './editorPort.js';

  // Grouped dropdown on <body>; panel transform can't clip.
  let _mdDdOpenedAt = 0;
  let _mdDdActivationSerial = 0;
  let _mdDdLastActivation = { kind: '', token: 0, time: 0 };
  export const _RICH_FONT_SIZE_PX = Object.freeze({
    1: 10,
    2: 13,
    3: 16,
    4: 18,
    5: 24,
    6: 32,
    7: 48,
  });
  const _RICH_COLOR_PALETTE = Object.freeze({
    dark: Object.freeze([
      ['#111827', 'Ink'],
      ['#7f1d1d', 'Crimson'],
      ['#7c2d12', 'Copper'],
      ['#713f12', 'Gold'],
      ['#14532d', 'Forest'],
      ['#0c4a6e', 'Ocean'],
      ['#4c1d95', 'Plum'],
    ]),
    light: Object.freeze([
      ['#ffffff', 'White'],
      ['#fecdd3', 'Rose'],
      ['#fed7aa', 'Peach'],
      ['#fef3c7', 'Lemon'],
      ['#bbf7d0', 'Mint'],
      ['#bae6fd', 'Sky'],
      ['#ddd6fe', 'Lavender'],
    ]),
  });

  function _richColorMenuItems(kind) {
    const prefix = kind === 'color' ? 'forecolor' : 'highlight';
    const reset = kind === 'color'
      ? [`${prefix}:default`, 'No colour', 'transparent', 'reset']
      : [`${prefix}:transparent`, 'No highlight', 'transparent', 'reset'];
    return [
      reset,
      ..._RICH_COLOR_PALETTE.dark.map(([color, label]) => [`${prefix}:${color}`, label, color, 'dark']),
      ..._RICH_COLOR_PALETTE.light.map(([color, label]) => [`${prefix}:${color}`, label, color, 'light']),
    ];
  }

  function _normalizedRichMenuColor(value) {
    const probe = document.createElement('span');
    probe.style.color = String(value || '');
    return (probe.style.color || String(value || '')).replace(/\s+/g, '').toLowerCase();
  }

  function _richMenuColorHex(value, fallback) {
    const normalized = _normalizedRichMenuColor(value);
    const shortHex = normalized.match(/^#([0-9a-f]{3})$/i);
    if (shortHex) return `#${shortHex[1].split('').map(char => char + char).join('')}`.toLowerCase();
    if (/^#[0-9a-f]{6}$/i.test(normalized)) return normalized.toLowerCase();
    const rgb = normalized.match(/^rgba?\((\d+),(\d+),(\d+)/i);
    if (!rgb) return fallback;
    return `#${rgb.slice(1, 4).map(channel => clamp(Number(channel), 0, 255)
      .toString(16).padStart(2, '0')).join('')}`;
  }

  function _richContrastTextColor(background) {
    const hex = _richMenuColorHex(background, '#ffffff');
    const channels = [1, 3, 5].map(offset => parseInt(hex.slice(offset, offset + 2), 16) / 255);
    const luminance = channels
      .map(channel => channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4)
      .reduce((total, channel, index) => total + channel * [0.2126, 0.7152, 0.0722][index], 0);
    const darkContrast = (luminance + 0.05) / 0.0603;
    const lightContrast = 1.05 / (luminance + 0.05);
    return darkContrast >= lightContrast ? '#111827' : '#f9fafb';
  }

  export function _applyRichHighlight(rich, color, preservedRange = null) {
    const selection = window.getSelection?.();
    const range = preservedRange || (selection?.rangeCount ? selection.getRangeAt(0) : null);
    const clearHighlight = !color || color === 'transparent' || color === 'rgba(0,0,0,0)';
    if (!range || range.collapsed || !rich.contains(range.commonAncestorContainer)) {
      if (preservedRange && rich.contains(preservedRange.commonAncestorContainer)) {
        try {
          selection.removeAllRanges();
          selection.addRange(preservedRange.cloneRange());
        } catch (_) {}
      }
      const applied = document.execCommand('hiliteColor', false, clearHighlight ? 'transparent' : color)
        || document.execCommand('backColor', false, clearHighlight ? 'transparent' : color);
      if (!clearHighlight) document.execCommand('foreColor', false, _richContrastTextColor(color));
      else document.execCommand('foreColor', false, 'var(--fg)');
      return applied;
    }

    const selectedText = range.toString();
    const fragment = range.cloneContents();
    if (clearHighlight) {
      fragment.querySelectorAll?.('[data-rich-highlight-contrast="auto"]').forEach(element => {
        element.style.removeProperty('background');
        element.style.removeProperty('background-color');
        element.style.removeProperty('color');
        element.removeAttribute('data-rich-highlight-contrast');
        if (!element.getAttribute('style')) element.removeAttribute('style');
      });
    } else {
      fragment.querySelectorAll?.('[style]').forEach(element => {
        element.style.removeProperty('color');
        if (!element.getAttribute('style')) element.removeAttribute('style');
      });
      fragment.querySelectorAll?.('font[color]').forEach(element => element.removeAttribute('color'));
    }

    const token = `rich-highlight-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const span = document.createElement('span');
    span.dataset.richHighlightToken = token;
    span.style.backgroundColor = clearHighlight ? 'transparent' : color;
    span.style.color = clearHighlight ? 'var(--fg)' : _richContrastTextColor(color);
    if (!clearHighlight) span.dataset.richHighlightContrast = 'auto';
    span.appendChild(fragment);
    const holder = document.createElement('div');
    holder.appendChild(span);
    const applyNativeHighlight = () => {
      const nativeColor = clearHighlight ? 'transparent' : color;
      const applied = document.execCommand('hiliteColor', false, nativeColor)
        || document.execCommand('backColor', false, nativeColor);
      document.execCommand('foreColor', false, clearHighlight ? 'var(--fg)' : _richContrastTextColor(color));
      return applied;
    };

    try {
      selection.removeAllRanges();
      selection.addRange(range.cloneRange());
    } catch (_) {}
    rich.focus({ preventScroll: true });
    try {
      selection.removeAllRanges();
      selection.addRange(range.cloneRange());
    } catch (_) {}
    const insertedHtml = document.execCommand('insertHTML', false, holder.innerHTML);
    if (!insertedHtml) {
      return applyNativeHighlight();
    }
    const inserted = rich.querySelector(`[data-rich-highlight-token="${token}"]`);
    const insertedText = inserted?.textContent || '';
    if (!inserted || insertedText !== selectedText) return applyNativeHighlight();
    inserted.removeAttribute('data-rich-highlight-token');
    const selected = document.createRange();
    selected.selectNodeContents(inserted);
    selection.removeAllRanges();
    selection.addRange(selected);
    return true;
  }

  export function _applyRichDefaultTextColor(rich) {
    const selection = window.getSelection?.();
    const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
    if (!range || range.collapsed || !rich.contains(range.commonAncestorContainer)) {
      return document.execCommand('foreColor', false, getComputedStyle(rich).color);
    }
    const fragment = range.cloneContents();
    fragment.querySelectorAll?.('[style]').forEach(element => {
      element.style.removeProperty('color');
      if (!element.getAttribute('style')) element.removeAttribute('style');
    });
    fragment.querySelectorAll?.('font[color]').forEach(element => element.removeAttribute('color'));
    const token = `rich-default-color-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const span = document.createElement('span');
    span.dataset.richDefaultColorToken = token;
    span.style.color = 'var(--fg)';
    span.appendChild(fragment);
    const holder = document.createElement('div');
    holder.appendChild(span);
    rich.focus({ preventScroll: true });
    if (!document.execCommand('insertHTML', false, holder.innerHTML)) {
      return document.execCommand('foreColor', false, getComputedStyle(rich).color);
    }
    const inserted = rich.querySelector(`[data-rich-default-color-token="${token}"]`);
    if (!inserted) return document.execCommand('foreColor', false, getComputedStyle(rich).color);
    inserted.removeAttribute('data-rich-default-color-token');
    const selected = document.createRange();
    selected.selectNodeContents(inserted);
    selection.removeAllRanges();
    selection.addRange(selected);
    return true;
  }

  export function _richDropdownCurrentActions(kind, rich, selectedImage, selectedCell) {
    const current = new Set();
    if (!rich) return current;
    const block = _currentBlockTag(rich);
    try {
      if (kind === 'heading') {
        current.add(/^h[1-6]$/.test(block) ? block : 'paragraph');
      } else if (kind === 'code') {
        if (block === 'pre') current.add('codeblock');
        if (_richInlineCodeTypingArmed || _richSelectionInlineCode(rich)) current.add('code');
      } else if (kind === 'list') {
        if (_richSelectionChecklistItem(rich)) current.add('check');
        else if (document.queryCommandState('insertOrderedList')) current.add('ol');
        else if (document.queryCommandState('insertUnorderedList')) current.add('ul');
      } else if (kind === 'font') {
        const value = String(document.queryCommandValue('fontName') || '').replace(/["']/g, '').toLowerCase();
        for (const name of ['Arial', 'Georgia', 'Times New Roman', 'Verdana', 'Courier New']) {
          if (value.includes(name.toLowerCase())) current.add(`fontname:${name}`);
        }
      } else if (kind === 'textsize') {
        const value = String(document.queryCommandValue('fontSize') || '3');
        current.add(`fontsize:${Object.hasOwn(_RICH_FONT_SIZE_PX, value) ? value : '3'}`);
      } else if (kind === 'align') {
        const selection = window.getSelection();
        const node = selection?.anchorNode;
        const element = node?.nodeType === Node.TEXT_NODE ? node.parentElement : node;
        const selectedBlock = element?.closest?.('p,div,li,h1,h2,h3,h4,h5,h6,blockquote,pre') || rich;
        const alignment = String(selectedBlock?.style?.textAlign || getComputedStyle(selectedBlock).textAlign || '').toLowerCase();
        if (alignment === 'center') current.add('aligncenter');
        else if (alignment === 'right' || alignment === 'end') current.add('alignright');
        else if (alignment === 'justify') current.add('alignjustify');
        else current.add('alignleft');
      } else if (kind === 'spacing') {
        const blocks = _richSpacingBlocks(rich);
        const indexes = _richSelectedSpacingBlockIndexes(rich);
        const values = new Set(indexes.map(index => blocks[index]?.style.lineHeight || 'normal'));
        if (values.size === 1) current.add(`linespacing:${values.values().next().value}`);
      } else if (kind === 'color' || kind === 'highlight') {
        const command = kind === 'color' ? 'foreColor' : 'hiliteColor';
        const value = _normalizedRichMenuColor(document.queryCommandValue(command));
        const themeFg = _normalizedRichMenuColor(getComputedStyle(rich).color);
        const choices = Object.values(_RICH_COLOR_PALETTE).flat().map(([choice]) => choice);
        const noHighlight = kind === 'highlight' && (!value || value === 'transparent' || value === 'rgba(0,0,0,0)');
        if (noHighlight) current.add('highlight:transparent');
        else {
          const isDefaultColor = kind === 'color' && (!value || (themeFg && value === themeFg));
          if (isDefaultColor) current.add('forecolor:default');
          else {
            const match = choices.find(choice => _normalizedRichMenuColor(choice) === value);
            if (match) current.add(`${kind === 'color' ? 'forecolor' : 'highlight'}:${match}`);
          }
        }
      } else if (kind === 'image' && selectedImage) {
        const sizeClass = Array.from(selectedImage.classList).find(name => name.startsWith('richtext-image-size-'));
        const alignClass = Array.from(selectedImage.classList).find(name => name.startsWith('richtext-image-align-'));
        current.add(sizeClass ? `image:size:${sizeClass.slice('richtext-image-size-'.length)}` : 'image:size:auto');
        current.add(`image:align:${alignClass ? alignClass.slice('richtext-image-align-'.length) : 'left'}`);
      } else if (kind === 'table' && selectedCell) {
        const table = selectedCell.closest('table');
        const cellAlignment = selectedCell.style.verticalAlign || 'top';
        current.add(`table:cell-align:${['middle', 'bottom'].includes(cellAlignment) ? cellAlignment : 'top'}`);
        const firstRow = table?.rows?.[0];
        if (firstRow && Array.from(firstRow.cells).every(item => item.tagName === 'TH')) {
          current.add('table:toggle-header-row');
        }
        if (table?.rows?.length && Array.from(table.rows).every(row => row.cells[0]?.tagName === 'TH')) {
          current.add('table:toggle-header-column');
        }
      }
    } catch (_) {}
    return current;
  }

  export function _showMdDropdown(toggleBtn, focusIndex = null, activationToken = null) {
    const kind = toggleBtn.dataset.dd;
    const now = Date.now();
    const token = activationToken || toggleBtn._mdDdActivationToken || ++_mdDdActivationSerial;
    toggleBtn._mdDdActivationToken = token;
    const duplicateActivation = _mdDdLastActivation.kind === kind
      && _mdDdLastActivation.token === token
      && (now - _mdDdLastActivation.time) < 400;
    if (duplicateActivation) return;
    _mdDdLastActivation = { kind, token, time: now };
    const existing = document.getElementById('doc-md-dd-menu');
    const prevKind = existing && existing.dataset.dd;
    if (existing) {
      if (existing._dismiss) existing._dismiss(false);
      else existing.remove();
    }
    if (existing && prevKind === kind) return;
    _mdDdOpenedAt = now;

    const groups = {
      heading: [
        ['paragraph', 'Paragraph', 'P'],
        ['h1', 'Heading 1', 'H1'],
        ['h2', 'Heading 2', 'H2'],
        ['h3', 'Heading 3', 'H3'],
        ['h4', 'Heading 4', 'H4'],
        ['h5', 'Heading 5', 'H5'],
        ['h6', 'Heading 6', 'H6'],
      ],
      font: [
        ['fontname:Arial', 'Arial', 'Aa'],
        ['fontname:Georgia', 'Georgia', 'Gg'],
        ['fontname:Times New Roman', 'Times New Roman', 'Tt'],
        ['fontname:Verdana', 'Verdana', 'Vv'],
        ['fontname:Courier New', 'Courier New', 'Cc'],
      ],
      code: [['code', 'Inline code', '`'], ['codeblock', 'Code block', '```']],
      list: [
        ['ul', 'Bullet list', '•'],
        ['ol', 'Numbered list', '1.'],
        ['check', 'Checklist', '☑'],
      ],
      textsize: [
        ['fontsize:8px', '8 px', '8'],
        ['fontsize:10px', '10 px', '10'],
        ['fontsize:12px', '12 px', '12'],
        ['fontsize:16px', '16 px', '16'],
      ],
      align: [
        ['alignleft', 'Align left', 'icon:align-left'],
        ['aligncenter', 'Align centre', 'icon:align-center'],
        ['alignright', 'Align right', 'icon:align-right'],
        ['alignjustify', 'Justify', 'icon:align-justify'],
      ],
      spacing: [
        ['linespacing:normal', 'Normal', 'Auto'],
        ['linespacing:1', 'Single', '1.0'],
        ['linespacing:1.15', 'Comfortable', '1.15'],
        ['linespacing:1.5', 'One and a half', '1.5'],
        ['linespacing:2', 'Double', '2.0'],
      ],
      table: [
        ['table:insert:2:2', 'Insert 2 × 2', '2×2'],
        ['table:insert:3:3', 'Insert 3 × 3', '3×3'],
        ['table:insert:4:4', 'Insert 4 × 4', '4×4'],
        ['table:toggle-header-row', 'Header row', 'H↔'],
        ['table:toggle-header-column', 'Header column', 'H↕'],
        ['table:merge-right', 'Merge with right', '↔'],
        ['table:split-cell', 'Split cell', '÷'],
        ['table:cell-align:top', 'Align cell top', '↑'],
        ['table:cell-align:middle', 'Align cell middle', '↕'],
        ['table:cell-align:bottom', 'Align cell bottom', '↓'],
        ['table:row-above', 'Add row above', '↑'],
        ['table:row-below', 'Add row below', '↓'],
        ['table:column-left', 'Add column left', '←'],
        ['table:column-right', 'Add column right', '→'],
        ['table:delete-row', 'Delete row', '−'],
        ['table:delete-column', 'Delete column', '−'],
        ['table:delete', 'Delete table', 'icon:trash-2'],
      ],
      image: [
        ['image:size:auto', 'Original size', 'Auto'],
        ['image:size:100', 'Full width', '100%'],
        ['image:size:60', 'Medium', '60%'],
        ['image:size:35', 'Small', '35%'],
        ['image:align:left', 'Align left', '←'],
        ['image:align:center', 'Align centre', '↔'],
        ['image:align:right', 'Align right', '→'],
        ['image:caption', 'Edit caption', 'T'],
        ['image:alt', 'Edit description', 'Aa'],
        ['image:delete', 'Remove image', 'icon:trash-2'],
      ],
      color: _richColorMenuItems('color'),
      highlight: _richColorMenuItems('highlight'),
      separator: [
        ['separator:solid', 'Solid line', '—'],
        ['separator:dashed', 'Dashed line', '╌'],
        ['separator:dotted', 'Dotted line', '···'],
        ['separator:double', 'Double line', '═'],
      ],
    };
    let items = groups[kind];
    const activeDoc = activeDocId && docs.get(activeDocId);
    if (kind === 'list' && activeDoc?.language === 'email') {
      items = items?.filter(([action]) => action !== 'check');
    }
    if (!items) return;

    const rect = toggleBtn.getBoundingClientRect();
    const menu = document.createElement('div');
    menu.id = 'doc-md-dd-menu';
    menu.dataset.dd = kind;
    menu.className = 'doc-overflow-menu open';
    menu.setAttribute('role', 'menu');
    const toggleId = toggleBtn.id || `doc-md-dd-toggle-${kind}`;
    toggleBtn.id = toggleId;
    toggleBtn.setAttribute('aria-haspopup', 'menu');
    toggleBtn.setAttribute('aria-controls', menu.id);
    toggleBtn.setAttribute('aria-expanded', 'true');
    menu.setAttribute('aria-labelledby', toggleId);
    if (kind === 'color' || kind === 'highlight') menu.classList.add('rich-color-palette-menu');
    menu.style.position = 'fixed';
    menu.style.top = (rect.bottom + 4) + 'px';
    menu.style.left = rect.left + 'px';
    menu.style.zIndex = String(topPortalZ());
    const rich = _emailRichbodyActive();
    const selectedCell = rich ? _richSelectionCell(rich) : null;
    const selectedImage = rich ? _selectedRichImage(rich) : null;
    const currentActions = _richDropdownCurrentActions(kind, rich, selectedImage, selectedCell);
    const statefulKinds = new Set(['heading', 'code', 'list', 'font', 'textsize', 'align', 'spacing', 'color', 'highlight', 'image']);
    const checkboxKinds = new Set(['code', 'image']);
    let savedRichRange = null;
    const selection = window.getSelection();
    if (rich && selection?.rangeCount) {
      const range = selection.getRangeAt(0);
      if (rich.contains(range.commonAncestorContainer)) savedRichRange = range.cloneRange();
    }
    const paletteGroups = {};
    const ensurePaletteGroup = tone => {
      if (paletteGroups[tone]) return paletteGroups[tone];
      let grid = menu.querySelector('.rich-color-palette-grid');
      if (!grid) {
        grid = document.createElement('div');
        grid.className = 'rich-color-palette-grid';
        grid.setAttribute('role', 'none');
        menu.appendChild(grid);
      }
      const group = document.createElement('div');
      group.className = 'rich-color-palette-group';
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', tone === 'dark' ? 'Dark colours' : 'Light colours');
      const heading = document.createElement('div');
      heading.className = 'rich-color-palette-label';
      heading.textContent = tone === 'dark' ? 'Dark' : 'Light';
      group.appendChild(heading);
      grid.appendChild(group);
      paletteGroups[tone] = group;
      return group;
    };
    items.forEach(([md, label, ico, tone]) => {
      const it = document.createElement('button');
      it.type = 'button';
      it.className = 'doc-overflow-item';
      const tableHeaderToggle = md === 'table:toggle-header-row' || md === 'table:toggle-header-column';
      const tableCellAlignment = md.startsWith('table:cell-align:');
      const statefulItem = tableHeaderToggle || tableCellAlignment || (statefulKinds.has(kind) && !md.endsWith(':alt') && !md.endsWith(':delete'));
      it.setAttribute('role', statefulItem ? ((checkboxKinds.has(kind) || tableHeaderToggle) ? 'menuitemcheckbox' : 'menuitemradio') : 'menuitem');
      it.tabIndex = -1;
      if (statefulItem) it.setAttribute('aria-checked', currentActions.has(md) ? 'true' : 'false');
      if (currentActions.has(md)) it.classList.add('is-current');
      if (md.startsWith('table:delete') || md === 'image:delete') it.classList.add('rich-table-danger');
      const needsTableSelection = md.startsWith('table:') && !md.startsWith('table:insert:');
      const needsImageSelection = md.startsWith('image:');
      const unavailableTableAction = selectedCell && (
        (md === 'table:merge-right' && !_richTableCanMergeRight(selectedCell))
        || (md === 'table:split-cell' && !_richTableCanSplitCell(selectedCell))
      );
      if ((needsTableSelection && (!selectedCell || unavailableTableAction)) || (needsImageSelection && !selectedImage)) {
        it.disabled = true;
        it.setAttribute('aria-disabled', 'true');
      }
      const icoSpan = document.createElement('span');
      icoSpan.className = 'md-dd-ico';
      if (kind === 'color' || kind === 'highlight') {
        icoSpan.classList.add('rich-color-swatch');
        if (kind === 'highlight') icoSpan.classList.add('rich-highlight-swatch');
        if (ico === 'transparent') icoSpan.classList.add('is-transparent');
        else icoSpan.style.background = ico;
      } else {
        if (String(ico).startsWith('icon:')) icoSpan.innerHTML = svgIcon(ico.slice(5), { size: 13 });
        else icoSpan.textContent = ico;
        if (kind === 'align') icoSpan.classList.add(`rich-align-${md.replace('align', '')}`);
        if (kind === 'font') icoSpan.style.fontFamily = md.slice('fontname:'.length);
      }
      const lbl = document.createElement('span');
      lbl.textContent = label;
      if (kind === 'align') {
        const previewAlign = {
          alignleft: 'left',
          aligncenter: 'center',
          alignright: 'right',
          alignjustify: 'justify',
        }[md];
        lbl.classList.add('rich-align-preview');
        lbl.style.textAlign = previewAlign || 'left';
        lbl.style.flex = '1 1 120px';
        lbl.style.minWidth = '120px';
      }
      if (kind === 'heading') {
        const level = md === 'paragraph' ? 0 : Number(md.slice(1));
        const scale = level ? [1.35, 1.22, 1.12, 1.04, 0.97, 0.91][level - 1] : 0.9;
        lbl.style.fontSize = `${scale}em`;
        lbl.style.lineHeight = '1.15';
        if (level > 0) lbl.style.fontWeight = level <= 2 ? '600' : '500';
      }
      if (kind === 'font') lbl.style.fontFamily = md.slice('fontname:'.length);
      it.append(icoSpan, lbl);
      if (statefulItem) {
        const currentMark = document.createElement('span');
        currentMark.className = 'md-dd-current';
        currentMark.setAttribute('aria-hidden', 'true');
        currentMark.innerHTML = svgIcon('check', { size: 12 });
        it.appendChild(currentMark);
      }
      it.addEventListener('mousedown', (ev) => ev.preventDefault());
      it.addEventListener('click', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        if (it.disabled) return;
        menu._dismiss?.(false);
        const applyDropdownAction = () => {
          if (md.startsWith('table:') && rich && selectedCell?.isConnected) {
            _focusRichTableCell(rich, selectedCell);
          } else if (rich && savedRichRange) {
            _restoreRichLinkRange(rich, savedRichRange);
          }
          applyMdFormat(md);
        };
        if (md.startsWith('table:')) requestAnimationFrame(applyDropdownAction);
        else applyDropdownAction();
      });
      if (tone === 'dark' || tone === 'light') ensurePaletteGroup(tone).appendChild(it);
      else {
        if (tone === 'reset') it.classList.add('rich-color-reset');
        menu.appendChild(it);
      }
    });
    if (kind === 'textsize') {
      let sizeValue = '3';
      try { sizeValue = String(document.queryCommandValue('fontSize') || '3'); } catch (_) {}
      if (!Object.hasOwn(_RICH_FONT_SIZE_PX, sizeValue)) sizeValue = '3';

      const sliderRow = document.createElement('div');
      sliderRow.className = 'rich-toolbar-slider-row';
      sliderRow.setAttribute('role', 'none');
      const sliderLabel = document.createElement('span');
      sliderLabel.textContent = 'Font size';
      const slider = document.createElement('input');
      slider.type = 'range';
      slider.className = 'rich-toolbar-range';
      slider.min = '1';
      slider.max = '7';
      slider.step = '1';
      slider.value = sizeValue;
      slider.setAttribute('aria-label', 'Font size');
      slider.setAttribute('aria-valuetext', `${_RICH_FONT_SIZE_PX[sizeValue]} pixels`);
      let sliderPointerActive = false;
      const valueLabel = document.createElement('input');
      valueLabel.type = 'number';
      valueLabel.className = 'rich-toolbar-slider-value';
      valueLabel.value = String(_RICH_FONT_SIZE_PX[sizeValue]);
      valueLabel.min = '8';
      valueLabel.max = '96';
      valueLabel.step = '1';
      valueLabel.inputMode = 'numeric';
      valueLabel.setAttribute('aria-label', 'Font size in pixels');
      valueLabel.title = 'Type a font size in pixels';
      const _showToolbarFontSize = (pixels) => {
        const icon = document.querySelector('#doc-md-toolbar .rich-font-size-icon');
        if (icon) icon.textContent = String(pixels);
      };
      const applySliderSize = () => {
        const pixels = _RICH_FONT_SIZE_PX[slider.value] || 16;
        valueLabel.value = String(pixels);
        slider.setAttribute('aria-valuetext', `${pixels} pixels`);
        if (rich && savedRichRange) _restoreRichLinkRange(rich, savedRichRange);
        applyMdFormat(`fontsize:${slider.value}`);
        _showToolbarFontSize(pixels);
        const liveSelection = window.getSelection();
        if (rich && liveSelection?.rangeCount && rich.contains(liveSelection.getRangeAt(0).commonAncestorContainer)) {
          savedRichRange = liveSelection.getRangeAt(0).cloneRange();
        }
      };
      slider.addEventListener('pointerdown', () => {
        sliderPointerActive = true;
      });
      slider.addEventListener('pointerup', () => {
        sliderPointerActive = false;
      });
      slider.addEventListener('pointercancel', () => {
        sliderPointerActive = false;
      });
      slider.addEventListener('input', () => {
        const pixels = _RICH_FONT_SIZE_PX[slider.value] || 16;
        valueLabel.value = String(pixels);
        slider.setAttribute('aria-valuetext', `${pixels} pixels`);
        if (!sliderPointerActive) applySliderSize();
      });
      slider.addEventListener('change', applySliderSize);
      const applyTypedSize = () => {
        const pixels = clamp(Math.round(Number(valueLabel.value) || 16), 8, 96);
        valueLabel.value = String(pixels);
        const closest = Object.entries(_RICH_FONT_SIZE_PX)
          .sort(([, a], [, b]) => Math.abs(a - pixels) - Math.abs(b - pixels))[0]?.[0] || '3';
        slider.value = closest;
        if (rich && savedRichRange) _restoreRichLinkRange(rich, savedRichRange);
        applyMdFormat(`fontsize:${pixels}px`);
        _showToolbarFontSize(pixels);
        const liveSelection = window.getSelection();
        if (rich && liveSelection?.rangeCount && rich.contains(liveSelection.getRangeAt(0).commonAncestorContainer)) {
          savedRichRange = liveSelection.getRangeAt(0).cloneRange();
        }
      };
      valueLabel.addEventListener('change', applyTypedSize);
      valueLabel.addEventListener('keydown', event => {
        if (event.key === 'Enter') {
          event.preventDefault();
          applyTypedSize();
          valueLabel.blur();
        }
      });
      sliderRow.append(sliderLabel, slider, valueLabel);
      menu.appendChild(sliderRow);
    }
    if (kind === 'color' || kind === 'highlight') {
      const command = kind === 'color' ? 'foreColor' : 'hiliteColor';
      const fallback = kind === 'color'
        ? _richMenuColorHex(getComputedStyle(rich).color, '#1f2937')
        : '#fef08a';
      let currentColor = fallback;
      try { currentColor = _richMenuColorHex(document.queryCommandValue(command), fallback); } catch (_) {}

      const customRow = document.createElement('div');
      customRow.className = 'rich-toolbar-color-custom';
      customRow.setAttribute('role', 'none');
      const customLabel = document.createElement('span');
      customLabel.textContent = 'Custom';
      const customInput = document.createElement('input');
      customInput.type = 'color';
      customInput.className = 'rich-toolbar-color-input';
      customInput.value = currentColor;
      customInput.title = kind === 'color' ? 'Custom text colour' : 'Custom highlight colour';
      customInput.setAttribute('aria-label', customInput.title);
      customInput.addEventListener('input', () => {
        if (rich && savedRichRange) _restoreRichLinkRange(rich, savedRichRange);
        applyMdFormat(`${kind === 'color' ? 'forecolor' : 'highlight'}:${customInput.value}`);
      });
      customRow.append(customLabel, customInput);
      menu.appendChild(customRow);
      attachColorPicker(customInput);
    }
    document.body.appendChild(menu);

    menu.style.overflowY = 'auto';
    placeNear(rect, menu, { capHeight: 'viewport' });

    const dismiss = (restoreFocus = false) => {
      if (!menu.isConnected) return;
      menu.remove();
      toggleBtn.setAttribute('aria-expanded', 'false');
      toggleBtn.removeAttribute('aria-controls');
      document.removeEventListener('click', close, true);
      document.removeEventListener('keydown', close, true);
      window.removeEventListener('scroll', close, true);
      window.removeEventListener('resize', close, true);
      window.visualViewport?.removeEventListener('resize', close, true);
      if (restoreFocus) toggleBtn.focus();
    };
    menu._dismiss = dismiss;
    const enabledItems = () => Array.from(menu.querySelectorAll('.doc-overflow-item:not(:disabled), .rich-toolbar-range'));
    menu.addEventListener('keydown', (ev) => {
      if (ev.target.matches?.('.rich-toolbar-range')
          && ['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(ev.key)) return;
      const entries = enabledItems();
      if (!entries.length) return;
      const current = entries.indexOf(document.activeElement);
      let next = null;
      if (ev.key === 'ArrowDown') next = current < 0 ? 0 : (current + 1) % entries.length;
      else if (ev.key === 'ArrowUp') next = current < 0 ? entries.length - 1 : (current - 1 + entries.length) % entries.length;
      else if (ev.key === 'Home') next = 0;
      else if (ev.key === 'End') next = entries.length - 1;
      else if (ev.key === 'Escape') {
        ev.preventDefault();
        ev.stopPropagation();
        dismiss(true);
        return;
      } else if (ev.key === 'Tab') {
        dismiss(false);
        return;
      }
      if (next !== null) {
        ev.preventDefault();
        entries[next].focus();
      }
    });

    const close = (ev) => {
      if (ev?.type === 'scroll' && ev.target?.closest?.('.md-toolbar-items')) return;
      if (ev && ev.type === 'keydown') {
        if (ev.key !== 'Escape') return;
        if (menu.contains(ev.target)) return;
        ev.preventDefault();
        ev.stopPropagation();
        ev.stopImmediatePropagation?.();
      }
      if (ev && ev.type === 'click') {
        if (ev.target?.closest?.('.cp-popover')) return;
        if (menu.contains(ev.target) || toggleBtn.contains(ev.target)) return;
      }
      dismiss(ev?.type === 'keydown');
    };
    setTimeout(() => {
      document.addEventListener('click', close, true);
      document.addEventListener('keydown', close, true);
      window.addEventListener('scroll', close, true);
      window.addEventListener('resize', close, true);
      window.visualViewport?.addEventListener('resize', close, true);
    }, 0);
    if (focusIndex !== null) {
      const entries = enabledItems();
      const index = focusIndex < 0 ? entries.length - 1 : Math.min(focusIndex, entries.length - 1);
      requestAnimationFrame(() => entries[index]?.focus());
    }
  }

  const _DOCUMENT_TOOLBAR_GROUPS = [
    {
      name: 'display-size',
      selectors: ['#doc-fontsize-btn'],
    },
    {
      name: 'type',
      selectors: [
        '#doc-email-ai-reply-btn',
        '#md-toolbar-sep-after-ai-reply',
        '#doc-ai-writing-btn',
        '[data-dd="heading"]',
        '[data-dd="font"]',
        '#md-toolbar-sep-after-heading',
        '[data-dd="textsize"]',
      ],
    },
    {
      name: 'inline-basic',
      selectors: [
        '[data-md="bold"]',
        '[data-md="italic"]',
        '[data-md="underline"]',
        '[data-md="strike"]',
      ],
    },
    {
      name: 'inline-color',
      selectors: [
        '[data-dd="color"]',
        '[data-dd="highlight"]',
        '#md-toolbar-sep-after-highlight',
        '[data-md="removeformat"]',
        '#md-toolbar-attach-btn',
        '[data-md="link"]',
        '#md-toolbar-inline-image-btn',
      ],
    },
    {
      name: 'alignment',
      selectors: ['[data-dd="align"]'],
    },
    {
      name: 'spacing',
      selectors: ['[data-dd="spacing"]'],
    },
    {
      name: 'paragraph',
      selectors: [
        '[data-dd="list"]',
        '[data-dd="separator"]',
        '[data-md="outdent"]',
        '[data-md="indent"]',
        '[data-md="quote"]',
        '[data-dd="code"]',
      ],
    },
    {
      name: 'insert',
      selectors: [
        '[data-dd="image"]',
        '[data-dd="table"]',
        '[data-md="pagebreak"]',
      ],
    },
    {
      name: 'inline-rich',
      selectors: ['[data-md="superscript"]', '[data-md="subscript"]'],
    },
    {
      name: 'document',
      selectors: [
        '#doc-find-toolbar-btn',
        '#doc-outline-toolbar-btn',
        '#md-toolbar-emoji-slot',
      ],
    },
    {
      name: 'view',
      selectors: ['#doc-diff-toggle-btn'],
    },
  ];

  const _AI_WRITING_ACTIONS = Object.freeze({
    proofread: 'Fix spelling and grammar in the open document. Apply corrections directly using targeted edits. Preserve the meaning, voice, and formatting; do not rewrite for style. Keep already-correct sentences unchanged. Use each affected paragraph as an exact unique FIND anchor and change only the spelling or grammar errors in its replacement. Check every paragraph, including repeated errors. Do not just list corrections in chat.',
    improve: 'Review the open document and create inline suggestions for clarity, wording, structure, and readability. Do not apply changes.',
    concise: 'Make the open document more concise by proposing one concrete, shorter replacement per affected paragraph. Each REPLACE must actually shorten the prose, not merely correct spelling or grammar. Each FIND must quote the entire original paragraph exactly, including any HTML tags. Keep distinct paragraphs separate and preserve their facts and meaning. Create inline suggestions only; do not apply changes.',
    style: 'Rewrite the open document to match my configured Writing Style setting. Preserve the meaning and create inline suggestions only; do not apply changes.',
    sources: 'Check factual claims in the open document using web research. For each claim, verify it, suggest a source link/citation when valid, or clearly mark it as unverified when you cannot find reliable evidence. Create inline suggestions only; do not apply changes.',
  });

  const _aiWritingButtonMarkup = svgIcon('sparkles', { size: 13 }) + svgIcon('chevron-down', { size: 7 });

function _styleSettingHint(isEmail) {
  return isEmail ? 'Settings > Email > Email preferences > Email reply writing style' : 'Settings > Library & Wiki > Documents > Document writing style';
}

function _openStyleSetting(isEmail) {
  import('../settings/toolPages.js?v=20261027b9')
    .then(m => m.openSetting(isEmail ? { keys: [], tab: 'email' } : { keys: ['document_writing_style'], tab: 'library' }))
    .catch(() => window.adminModule?.open?.(isEmail ? 'email' : 'library'));
}

function _aiWritingSelectionText() {
    const rich = _emailRichbodyActive();
    const browserSelection = window.getSelection?.();
    if (rich && browserSelection?.rangeCount && rich.contains(browserSelection.anchorNode)) {
      const text = browserSelection.toString().trim();
      if (text) return text;
    }
    const textarea = docEditor();
    if (textarea && textarea.selectionStart !== textarea.selectionEnd) {
      const text = textarea.value.slice(textarea.selectionStart, textarea.selectionEnd).trim();
      if (text) return text;
    }
    return '';
  }

  function _setAiWritingLoading(loading) {
    const button = document.getElementById('doc-ai-writing-btn');
    if (!button) return;
    if (button._writingSpinner) {
      button._writingSpinner.destroy?.();
      button._writingSpinner = null;
    }
    button.disabled = !!loading;
    button.classList.toggle('is-loading', !!loading);
    button.innerHTML = _aiWritingButtonMarkup;
    if (!loading) return;
    const whirlpool = spinnerModule.createWhirlpool(13);
    whirlpool.element.classList.add('doc-ai-writing-whirlpool');
    whirlpool.element.style.cssText = 'width:13px;height:13px;margin:0;display:inline-flex;align-items:center;justify-content:center;';
    button.replaceChildren(whirlpool.element, button.lastElementChild);
    button._writingSpinner = whirlpool;
  }

  function _closeAiWritingMenu() {
    const menu = document.getElementById('doc-ai-writing-menu');
    if (menu) {
      menu._cleanup?.();
      menu.remove();
    }
    document.getElementById('doc-ai-writing-btn')?.setAttribute('aria-expanded', 'false');
  }

  function _showAiWritingMenu(button) {
    _closeAiWritingMenu();
    const selectedTextAtOpen = _aiWritingSelectionText();
    const menu = document.createElement('div');
    menu.id = 'doc-ai-writing-menu';
    menu.className = 'doc-overflow-menu doc-ai-writing-menu open';
    menu.setAttribute('role', 'menu');
    menu.innerHTML = `
      <div class="doc-ai-writing-menu-title">${svgIcon('sparkles', { size: 12 })}<span>Writing tools</span></div>
      <button type="button" class="doc-overflow-item" data-ai-writing-action="proofread" role="menuitem"><span class="doc-ai-writing-item-icon">${svgIcon('spell-check', { size: 12 })}</span><span>Spelling &amp; grammar</span></button>
      <button type="button" class="doc-overflow-item" data-ai-writing-action="improve" role="menuitem"><span class="doc-ai-writing-item-icon">${svgIcon('sparkles', { size: 8 })}</span><span>Suggest improvements</span></button>
      <button type="button" class="doc-overflow-item" data-ai-writing-action="concise" role="menuitem"><span class="doc-ai-writing-item-icon">${svgIcon('align-left', { size: 12 })}</span><span>Make more concise</span></button>
      <button type="button" class="doc-overflow-item" data-ai-writing-action="style" role="menuitem"><span class="doc-ai-writing-item-icon">${svgIcon('bot', { size: 12 })}</span><span>Match my writing style</span></button>
      <button type="button" class="doc-overflow-item" data-ai-writing-action="sources" role="menuitem"><span class="doc-ai-writing-item-icon">${svgIcon('link', { size: 12 })}</span><span>Check sources</span></button>`;
    document.body.appendChild(menu);
    placeNear(button, menu, { gap: 5 });
    button.setAttribute('aria-expanded', 'true');

    const dismiss = (event) => {
      if (event && (menu.contains(event.target) || event.target === button)) return;
      _closeAiWritingMenu();
      document.removeEventListener('pointerdown', dismiss, true);
      document.removeEventListener('keydown', onKeydown, true);
    };
    const onKeydown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        _closeAiWritingMenu();
        document.removeEventListener('pointerdown', dismiss, true);
        document.removeEventListener('keydown', onKeydown, true);
        button.focus({ preventScroll: true });
      }
    };
    menu._cleanup = () => {
      document.removeEventListener('pointerdown', dismiss, true);
      document.removeEventListener('keydown', onKeydown, true);
    };
    menu.querySelectorAll('[data-ai-writing-action]').forEach(item => {
      item.addEventListener('mousedown', event => event.preventDefault());
      item.addEventListener('click', async () => {
        const action = item.dataset.aiWritingAction;
        _closeAiWritingMenu();
        const prompt = _AI_WRITING_ACTIONS[action];
        if (!prompt) return;
        let configuredStyle = '';
        if (action === 'style') {
          const activeDocument = activeDocId ? docs.get(activeDocId) : null;
          const isEmailDocument = activeDocument?.language === 'email';
          try {
            const accountId = String(window.__outisActiveEmailAccount || '').trim();
            const suffix = accountId ? `?account_id=${encodeURIComponent(accountId)}` : '';
            const generalResponse = await fetch('/api/auth/settings', { credentials: 'same-origin' });
            const generalData = await generalResponse.json().catch(() => ({}));
            const generalStyle = String(generalData.document_writing_style || '').trim();
            let emailStyle = '';
            if (isEmailDocument) {
              const emailResponse = await fetch(`/api/email/style${suffix}`, { credentials: 'same-origin' });
              const emailData = await emailResponse.json().catch(() => ({}));
              if (emailResponse.ok) emailStyle = String(emailData.style || '').trim();
            }
            configuredStyle = isEmailDocument
              ? [
                  generalStyle && `GENERAL WRITING STYLE:\n${generalStyle}`,
                  emailStyle && `EMAIL CONVENTIONS:\n${emailStyle}`,
                ].filter(Boolean).join('\n\n')
              : generalStyle;
            if (!generalResponse.ok || !configuredStyle) {
              uiModule?.showToast?.('You haven\'t set up a writing style yet.', {
                duration: 7000,
                action: 'Set up in Settings',
                actionHint: _styleSettingHint(isEmailDocument),
                onAction: () => _openStyleSetting(isEmailDocument),
              });
              return;
            }
          } catch (_) {
            uiModule?.showToast?.('You haven\'t set up a writing style yet.', {
              duration: 7000,
              action: 'Set up in Settings',
              actionHint: _styleSettingHint(isEmailDocument),
              onAction: () => _openStyleSetting(isEmailDocument),
            });
            return;
          }
        }
        const selectedText = selectedTextAtOpen || _aiWritingSelectionText();
        const styleContext = configuredStyle
          ? `\n\nUse this configured writing style as the source of truth:\n---\n${configuredStyle.slice(0, 8000)}\n---`
          : '';
        const scopedPrompt = selectedText
          ? `${prompt}${styleContext}\n\nImportant scope: work only on this selected passage and do not change or suggest changes elsewhere in the document. Use the exact matching text from the active document as the FIND target even if the editor stores formatting markup around it. Selected passage:\n---\n${selectedText.slice(0, 12000)}\n---`
          : `${prompt}${styleContext}\n\nThere is no text selection, so work on the whole open document.`;
        if (window.innerWidth > 768 && document.querySelector('.doc-editor-pane.doc-fullscreen')) {
          toggleFullscreen();
        }
        try { await saveDocument({ silent: true }); } catch (_) {}
        const input = document.getElementById('message');
        const send = document.querySelector('.send-btn');
        if (!input || !send || !window.chatModule?.handleChatSubmit) {
          uiModule?.showError?.('Chat is not ready for writing tools.');
          return;
        }
        input.value = scopedPrompt;
        window.chatModule.setHideUserBubble?.();
        _setAiWritingLoading(true);
        send.click();
        const streamSessionId = sessionModule.getCurrentSessionId?.();
        const loadingStartedAt = Date.now();
        const waitForWritingStream = () => {
          const active = !!window.chatModule?.hasActiveStream?.(streamSessionId);
          const tooLong = Date.now() - loadingStartedAt > 10 * 60 * 1000;
          if ((!active && Date.now() - loadingStartedAt > 500) || tooLong) _setAiWritingLoading(false);
          else setTimeout(waitForWritingStream, 250);
        };
        setTimeout(waitForWritingStream, 250);
      });
    });
    setTimeout(() => {
      document.addEventListener('pointerdown', dismiss, true);
      document.addEventListener('keydown', onKeydown, true);
    }, 0);
  }

  function _orderDocumentToolbar(itemsWrap) {
    if (!itemsWrap) return;
    const pdfItems = Array.from(itemsWrap.querySelectorAll(':scope > .md-toolbar-pdf-only'));
    itemsWrap.querySelectorAll(':scope > .md-toolbar-sep:not(.md-toolbar-pdf-only):not(.md-toolbar-manual-sep)').forEach(separator => separator.remove());

    _DOCUMENT_TOOLBAR_GROUPS.forEach((group, index) => {
      group.selectors.forEach(selector => {
        const item = itemsWrap.querySelector(`:scope > ${selector}`);
        if (!item) return;
        item.dataset.toolbarGroup = group.name;
        itemsWrap.appendChild(item);
      });
      if (index === _DOCUMENT_TOOLBAR_GROUPS.length - 1) return;
      const separator = document.createElement('span');
      separator.className = 'md-toolbar-sep md-toolbar-edit-only';
      separator.dataset.toolbarSeparator = `${group.name}-${_DOCUMENT_TOOLBAR_GROUPS[index + 1].name}`;
      separator.setAttribute('aria-hidden', 'true');
      itemsWrap.appendChild(separator);
    });

    pdfItems.forEach(item => itemsWrap.appendChild(item));
  }

  export function _syncDocumentToolbarSeparators(itemsWrap) {
    if (!itemsWrap) return;
    const isVisible = (el) => el && !el.hidden && el.style.display !== 'none';
    itemsWrap.querySelectorAll(':scope > .md-toolbar-sep:not(.md-toolbar-pdf-only)').forEach((separator) => {
      if (separator.classList.contains('md-toolbar-manual-sep')) {
        let following = separator.nextElementSibling;
        while (following && !isVisible(following)) following = following.nextElementSibling;
        separator.style.display = isVisible(separator.previousElementSibling) && following ? '' : 'none';
        return;
      }
      separator.style.display = isVisible(separator.previousElementSibling) &&
        isVisible(separator.nextElementSibling) ? '' : 'none';
    });
  }

  function _saveFormatSelection(event) {
    const target = event.target.closest?.('[data-md], .md-dd-toggle');
    if (!target) return false;

    if (event.type === 'pointerdown') {
      _setSavedFormatTextareaSelection(null);
      _setSavedFormatRichRange(null);
    }

    const textarea = docEditor();
    if (textarea && textarea.selectionStart !== textarea.selectionEnd) {
      _setSavedFormatTextareaSelection({
        start: textarea.selectionStart,
        end: textarea.selectionEnd,
      });
    }

    const rich = _emailRichbodyActive();
    const selection = window.getSelection?.();
    const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
    if (rich && range && !range.collapsed && rich.contains(range.commonAncestorContainer)) {
      _setSavedFormatRichRange(range.cloneRange());
    }
    return true;
  }

  export function initMdToolbar() {
    const toolbar = document.getElementById('doc-md-toolbar');
    if (!toolbar) return;

    const itemsWrap = document.getElementById('md-toolbar-items');
    const overflowWrapper = document.getElementById('md-toolbar-overflow-wrapper');
    const overflowToggle = document.getElementById('md-toolbar-overflow-toggle');
    const overflowMenu = document.getElementById('md-toolbar-overflow-menu');
    const undoBtn = document.getElementById('md-toolbar-undo');

    _orderDocumentToolbar(itemsWrap);

    toolbar.querySelectorAll('.md-dd-toggle').forEach(button => {
      button.setAttribute('aria-haspopup', 'menu');
      button.setAttribute('aria-expanded', 'false');
    });

    toolbar.addEventListener('pointerdown', (e) => {
      const dd = e.target.closest('.md-dd-toggle');
      if (dd) dd._mdDdActivationToken = ++_mdDdActivationSerial;
      _saveFormatSelection(e);
    });

    toolbar.addEventListener('mousedown', (e) => {
      if (_saveFormatSelection(e)) e.preventDefault();
    });

    toolbar.addEventListener('click', (e) => {
      const aiWriting = e.target.closest('.doc-ai-writing-btn');
      if (aiWriting) { e.preventDefault(); _showAiWritingMenu(aiWriting); return; }
      const dd = e.target.closest('.md-dd-toggle');
      if (dd) {
        e.preventDefault();
        _hideRichSelectionToolbar();
        _showMdDropdown(dd, null, dd._mdDdActivationToken);
        return;
      }
      const btn = e.target.closest('[data-md]');
      if (!btn) return;
      e.preventDefault();
      applyMdFormat(btn.dataset.md);
    });
    toolbar.addEventListener('keydown', (e) => {
      const dd = e.target.closest?.('.md-dd-toggle');
      if (!dd) return;
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp' && e.key !== 'Enter' && e.key !== ' ') return;
      e.preventDefault();
      e.stopPropagation();
      _showMdDropdown(dd, e.key === 'ArrowUp' ? -1 : 0, ++_mdDdActivationSerial);
    });

    if (undoBtn) {
      undoBtn.addEventListener('click', (e) => {
        e.preventDefault();
        const ta = docEditor();
        if (ta) ta.undo();
      });
    }

    let _mdMenuOpen = false;
    const scrollLeftBtn = document.getElementById('md-scroll-left');
    const scrollRightBtn = document.getElementById('md-scroll-right');
    function updateScrollArrows() {
      if (!itemsWrap || !scrollLeftBtn || !scrollRightBtn) return;
      const maxScroll = itemsWrap.scrollWidth - itemsWrap.clientWidth;
      const overflowing = maxScroll > 2;
      const showLeft = overflowing && itemsWrap.scrollLeft > 1;
      const showRight = overflowing && itemsWrap.scrollLeft < maxScroll - 1;
      toolbar.classList.toggle('has-left-scroll-arrow', showLeft);
      toolbar.classList.toggle('has-right-scroll-arrow', showRight);
      scrollLeftBtn.style.display = showLeft ? 'flex' : 'none';
      scrollRightBtn.style.display = showRight ? 'flex' : 'none';
    }
    scrollLeftBtn?.addEventListener('click', () => itemsWrap.scrollTo({ left: 0, behavior: 'smooth' }));
    scrollRightBtn?.addEventListener('click', () => itemsWrap.scrollTo({ left: itemsWrap.scrollWidth, behavior: 'smooth' }));
    itemsWrap?.addEventListener('scroll', updateScrollArrows, { passive: true });
    if (window.ResizeObserver && itemsWrap) {
      new ResizeObserver(updateScrollArrows).observe(itemsWrap);
    }

    function syncMdOverflow() {
      if (overflowWrapper) overflowWrapper.style.display = 'none';
      updateScrollArrows();
    }

    function closeMdMenu() {
      _mdMenuOpen = false;
      if (overflowMenu) overflowMenu.classList.remove('open');
    }

    if (overflowToggle) {
      overflowToggle.addEventListener('click', (e) => {
        e.stopPropagation();
        _mdMenuOpen = !_mdMenuOpen;
        if (_mdMenuOpen) {
          document.body.appendChild(overflowMenu);
          overflowMenu.style.position = 'fixed';
        } else {
          overflowWrapper.appendChild(overflowMenu);
        }
        overflowMenu.classList.toggle('open', _mdMenuOpen);
        if (_mdMenuOpen) placeNear(overflowToggle, overflowMenu, { align: 'end', gap: 2 });
      });
    }
    document.addEventListener('click', () => {
      if (_mdMenuOpen) { closeMdMenu(); overflowWrapper.appendChild(overflowMenu); }
    });

    let _mdResizeTimer;
    window.addEventListener('resize', () => {
      clearTimeout(_mdResizeTimer);
      _mdResizeTimer = setTimeout(syncMdOverflow, 100);
    });

    const lang = document.getElementById('doc-language-select')?.value;
    if (lang === 'markdown') toolbar.style.display = '';

    requestAnimationFrame(syncMdOverflow);
    toolbar._syncOverflow = syncMdOverflow;
  }
