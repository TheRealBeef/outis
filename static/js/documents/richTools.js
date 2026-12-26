/** Document editor: rich-text selection toolbar, slash menu, block input rules, checklists, spacing, inline code and paste. */

import markdownModule from '../ui/widgets/markdown.js';
import { bindMenuDismiss } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { CLOSE_ICON } from '../ui/window/shell.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { placeNear, PLACE_MARGIN, clamp } from '../ui/widgets/placement.js';
import { _scheduleEmailRichbodySave, _syncEmailRichbody } from './emailBody.js';
import { _normalizeRichLinkUrl, _richLinkAtRange, applyMdFormat } from './richFormat.js';
import { _showRichImageSourceMenu } from './richImages.js';
import { _richInlineCodeTypingArmed, _richSlashActiveIndex, _setRichImageInsertRange, _setRichInlineCodeTypingArmed, _setRichSlashActiveIndex, activeDocId, docs } from './state.js';
import { _scheduleDocumentHistoryControls } from './status.js';
  export let _richSelectionToolbar = null;
  let _richSelectionToolbarFrame = 0;
  let _richSelectionToolbarFollowFrame = 0;
  let _richSelectionToolbarRange = null;
  export let _richSlashMenu = null;
  let _richSlashClose = null;
  let _richSlashOwner = null;

  export function _hideRichSelectionToolbar() {
    if (_richSelectionToolbarFrame) cancelAnimationFrame(_richSelectionToolbarFrame);
    _richSelectionToolbarFrame = 0;
    _richSelectionToolbarRange = null;
    _richSelectionToolbar?.remove();
    _richSelectionToolbar = null;
  }

  function _restoreRichSelectionToolbarRange(rich) {
    const range = _richSelectionToolbarRange;
    if (!range || !rich?.isConnected) return false;
    try {
      // Focus first: mobile collapses range otherwise.
      rich.focus({ preventScroll: true });
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range.cloneRange());
      return true;
    } catch (_) {
      return false;
    }
  }

  function _richSelectionToolbarButton(action, label, html, title) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.richSelectionAction = action;
    button.setAttribute('aria-label', label);
    button.title = title || label;
    button.innerHTML = html;
    return button;
  }

  function _richSelectionHasFormatting(rich, range) {
    if (!rich || !range) return false;
    const formattedTags = /^(b|i|u|s|strong|em|del|strike|a|font|h[1-6]|blockquote|pre|li)$/i;
    const hasFormattedAncestor = (node) => {
      for (let current = node?.nodeType === Node.TEXT_NODE ? node.parentElement : node;
           current && current !== rich;
           current = current.parentElement) {
        if (formattedTags.test(current.tagName || '') ||
            (current.tagName === 'SPAN' && current.hasAttribute('style'))) return true;
      }
      return false;
    };
    if (hasFormattedAncestor(range.startContainer) || hasFormattedAncestor(range.endContainer)) return true;
    const fragment = range.cloneContents();
    return !!fragment.querySelector?.('b,i,u,s,strong,em,del,strike,a,font,h1,h2,h3,h4,h5,h6,blockquote,pre,li,span[style]');
  }

  export function _clearRichSelectionFormatting(rich) {
    const selection = window.getSelection?.();
    const range = selection?.rangeCount ? selection.getRangeAt(0) : null;
    if (!rich || !range || range.collapsed || !rich.contains(range.commonAncestorContainer)) return false;
    const plainText = range.toString();
    if (!plainText) return false;
    rich.focus({ preventScroll: true });
    if (!document.execCommand('insertText', false, plainText)) return false;
    return true;
  }

  function _ensureRichSelectionToolbar(rich) {
    if (_richSelectionToolbar?.isConnected) return _richSelectionToolbar;
    const toolbar = document.createElement('div');
    toolbar.id = 'doc-rich-selection-toolbar';
    toolbar.className = 'doc-rich-selection-toolbar';
    toolbar.setAttribute('role', 'toolbar');
    toolbar.setAttribute('aria-label', 'Format selected text');
    toolbar.append(
      _richSelectionToolbarButton('bold', 'Bold', '<b>B</b>', 'Bold (Ctrl+B)'),
      _richSelectionToolbarButton('italic', 'Italic', '<i>I</i>', 'Italic (Ctrl+I)'),
      _richSelectionToolbarButton('underline', 'Underline', '<u>U</u>', 'Underline (Ctrl+U)'),
      _richSelectionToolbarButton('strike', 'Strikethrough', '<s>S</s>', 'Strikethrough'),
      _richSelectionToolbarButton('link', 'Link', svgIcon('link', { size: 14 })),
      _richSelectionToolbarButton('highlight:#fef08a', 'Highlight', svgIcon('highlighter', { size: 14, cls: 'rich-highlight-icon' })),
      _richSelectionToolbarButton('insert-image', 'Add image', svgIcon('images', { size: 14 })),
      _richSelectionToolbarButton('removeformat', 'Clear formatting', svgIcon('remove-formatting', { size: 14 }))
    );
    const closeButton = document.createElement('button');
    closeButton.type = 'button';
    closeButton.className = 'doc-rich-selection-close';
    closeButton.setAttribute('aria-label', 'Close formatting toolbar');
    closeButton.title = 'Close';
    closeButton.innerHTML = CLOSE_ICON;
    toolbar.appendChild(closeButton);
    const preserve = event => event.preventDefault();
    toolbar.addEventListener('pointerdown', preserve);
    toolbar.addEventListener('mousedown', preserve);
    toolbar.addEventListener('click', event => {
      const close = event.target.closest('.doc-rich-selection-close');
      if (close) {
        event.preventDefault();
        event.stopPropagation();
        _hideRichSelectionToolbar();
        return;
      }
      const button = event.target.closest('[data-rich-selection-action]');
      if (!button || !_restoreRichSelectionToolbarRange(rich)) return;
      event.preventDefault();
      event.stopPropagation();
      if (button.dataset.richSelectionAction === 'insert-image') {
        _setRichImageInsertRange(_richSelectionToolbarRange?.cloneRange?.() || null);
        _showRichImageSourceMenu(button);
        _hideRichSelectionToolbar();
        return;
      }
      applyMdFormat(button.dataset.richSelectionAction);
      if (button.dataset.richSelectionAction !== 'link') {
        requestAnimationFrame(() => _scheduleRichSelectionToolbar(rich));
      } else {
        _hideRichSelectionToolbar();
      }
    });
    document.body.appendChild(toolbar);
    _richSelectionToolbar = toolbar;
    return toolbar;
  }

  function _renderRichSelectionToolbar(rich) {
    _richSelectionToolbarFrame = 0;
    if (!rich?.isConnected || rich.style.display === 'none') {
      _hideRichSelectionToolbar();
      return;
    }
    const selection = window.getSelection?.();
    if (!selection?.rangeCount || selection.isCollapsed) {
      _hideRichSelectionToolbar();
      return;
    }
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer) || !range.toString().trim()) {
      _hideRichSelectionToolbar();
      return;
    }
    const rects = Array.from(range.getClientRects());
    const visibleRects = rects.filter(item => item.width > 0 && item.height > 0);
    const bounds = range.getBoundingClientRect();
    const anchorRect = visibleRects[0] || bounds;
    const selectionTop = visibleRects.length
      ? Math.min(...visibleRects.map(item => item.top))
      : bounds.top;
    const selectionBottom = visibleRects.length
      ? Math.max(...visibleRects.map(item => item.bottom))
      : bounds.bottom;
    const visualViewport = window.visualViewport;
    const viewportLeft = visualViewport?.offsetLeft || 0;
    const viewportTop = visualViewport?.offsetTop || 0;
    const viewportWidth = visualViewport?.width || window.innerWidth;
    const viewportHeight = visualViewport?.height || window.innerHeight;
    const viewportRight = viewportLeft + viewportWidth;
    const viewportBottom = viewportTop + viewportHeight;
    if (!bounds || (!bounds.width && !bounds.height)
        || selectionBottom < viewportTop || selectionTop > viewportBottom) {
      _hideRichSelectionToolbar();
      return;
    }

    _richSelectionToolbarRange = range.cloneRange();
    const toolbar = _ensureRichSelectionToolbar(rich);
    toolbar.querySelectorAll('[data-rich-selection-action]').forEach(button => button.classList.remove('is-active'));
    const activeCommands = {
      bold: 'bold',
      italic: 'italic',
      underline: 'underline',
      strike: 'strikeThrough',
    };
    for (const [action, command] of Object.entries(activeCommands)) {
      try {
        toolbar.querySelector(`[data-rich-selection-action="${action}"]`)
          ?.classList.toggle('is-active', document.queryCommandState(command));
      } catch (_) {}
    }
    toolbar.querySelector('[data-rich-selection-action="link"]')
      ?.classList.toggle('is-active', !!_richLinkAtRange(rich, range));
    const clearButton = toolbar.querySelector('[data-rich-selection-action="removeformat"]');
    if (clearButton) clearButton.style.display = _richSelectionHasFormatting(rich, range) ? '' : 'none';

    toolbar.style.visibility = 'hidden';
    toolbar.style.zIndex = String(topPortalZ());
    const toolbarRect = toolbar.getBoundingClientRect();
    const richRect = rich.getBoundingClientRect();
    let safeLeft = Math.max(viewportLeft + 8, richRect.left + 4);
    let safeRight = Math.min(viewportRight - 8, richRect.right - 4);
    let safeTop = Math.max(viewportTop + 8, richRect.top + 4);
    const safeBottom = Math.min(viewportBottom - 8, richRect.bottom - 4);

    for (const blocker of [
      document.getElementById('doc-md-toolbar'),
      document.getElementById('doc-find-bar'),
    ]) {
      if (!blocker || blocker.hidden || blocker.offsetParent === null) continue;
      const blockerRect = blocker.getBoundingClientRect();
      const overlapsHorizontally = blockerRect.right > safeLeft && blockerRect.left < safeRight;
      if (overlapsHorizontally && blockerRect.top < selectionBottom && blockerRect.bottom > safeTop) {
        safeTop = blockerRect.bottom + 6;
      }
    }
    if (safeRight - safeLeft < toolbarRect.width) {
      safeLeft = viewportLeft + 8;
      safeRight = viewportRight - 8;
    }
    const maxLeft = Math.max(safeLeft, safeRight - toolbarRect.width);
    const left = clamp(anchorRect.left + anchorRect.width / 2 - toolbarRect.width / 2, safeLeft, maxLeft);
    const maxTop = Math.max(safeTop, safeBottom - toolbarRect.height);
    const above = selectionTop - toolbarRect.height - 8;
    const below = selectionBottom + 8;
    const isMobileViewport = viewportWidth <= 768;
    const top = isMobileViewport
      ? clamp(safeBottom - toolbarRect.height, safeTop, maxTop)
      : (above >= safeTop
        ? above
        : (below + toolbarRect.height <= safeBottom ? below : Math.min(maxTop, below)));
    toolbar.style.left = `${left}px`;
    toolbar.style.top = `${Math.max(safeTop, top)}px`;
    toolbar.style.visibility = '';
  }

  export function _scheduleRichSelectionToolbar(rich) {
    if (_richSelectionToolbarFrame) cancelAnimationFrame(_richSelectionToolbarFrame);
    _richSelectionToolbarFrame = requestAnimationFrame(() => _renderRichSelectionToolbar(rich));
  }

  export function _followRichSelectionToolbarLayout(rich, duration = 360) {
    if (_richSelectionToolbarFollowFrame) cancelAnimationFrame(_richSelectionToolbarFollowFrame);
    const deadline = performance.now() + duration;
    const follow = () => {
      _renderRichSelectionToolbar(rich);
      if (performance.now() < deadline) {
        _richSelectionToolbarFollowFrame = requestAnimationFrame(follow);
      } else {
        _richSelectionToolbarFollowFrame = 0;
      }
    };
    _richSelectionToolbarFollowFrame = requestAnimationFrame(follow);
  }

  const _RICH_SLASH_COMMANDS = [
    { action: 'paragraph', label: 'Text', icon: 'P', keywords: 'paragraph normal body' },
    { action: 'h1', label: 'Heading 1', icon: 'H1', keywords: 'title large' },
    { action: 'h2', label: 'Heading 2', icon: 'H2', keywords: 'subtitle medium' },
    { action: 'h3', label: 'Heading 3', icon: 'H3', keywords: 'section small' },
    { action: 'h4', label: 'Heading 4', icon: 'H4', keywords: 'subsection small' },
    { action: 'h5', label: 'Heading 5', icon: 'H5', keywords: 'subsection minor' },
    { action: 'h6', label: 'Heading 6', icon: 'H6', keywords: 'subsection minor' },
    { action: 'ul', label: 'Bullet list', icon: '•', keywords: 'unordered bullets' },
    { action: 'ol', label: 'Numbered list', icon: '1.', keywords: 'ordered numbers' },
    { action: 'check', label: 'Checklist', icon: '✓', keywords: 'todo task checkbox' },
    { action: 'quote', label: 'Quote', icon: '“', keywords: 'blockquote citation' },
    { action: 'codeblock', label: 'Code block', icon: '</>', keywords: 'preformatted snippet' },
    { action: 'hr', label: 'Divider', icon: '—', keywords: 'rule separator line' },
    { action: 'pagebreak', label: 'Page break', icon: '↵', keywords: 'new page print break export' },
    { action: 'table:insert:3:3', label: 'Table', icon: '▦', keywords: 'grid rows columns' },
    { action: 'image', label: 'Image', icon: '▧', keywords: 'photo picture upload' },
  ];

  const _RICH_BLOCK_INPUT_RULES = new Map([
    ['#', { action: 'h1' }],
    ['##', { action: 'h2' }],
    ['###', { action: 'h3' }],
    ['####', { action: 'h4' }],
    ['#####', { action: 'h5' }],
    ['######', { action: 'h6' }],
    ['-', { action: 'ul' }],
    ['*', { action: 'ul' }],
    ['1.', { action: 'ol' }],
    ['>', { action: 'quote' }],
    ['```', { action: 'codeblock' }],
    ['[]', { action: 'check' }],
    ['- []', { action: 'check' }],
    ['- [ ]', { action: 'check' }],
    ['- [x]', { action: 'check', checked: true }],
    ['- [X]', { action: 'check', checked: true }],
  ]);

  export function _applyRichBlockInputRule(rich) {
    const selection = window.getSelection?.();
    if (!selection?.rangeCount || !selection.isCollapsed) return false;
    const caretRange = selection.getRangeAt(0);
    if (!rich.contains(caretRange.commonAncestorContainer)) return false;
    const node = caretRange.startContainer;
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    if (!element) return false;
    const listItem = element.closest('li');
    if (listItem && rich.contains(listItem) && listItem.parentElement?.tagName === 'UL') {
      const markerRange = document.createRange();
      try {
        markerRange.selectNodeContents(listItem);
        markerRange.setEnd(caretRange.startContainer, caretRange.startOffset);
      } catch (_) {
        return false;
      }
      const marker = markerRange.toString();
      if (marker !== '[]' && marker !== '[ ]' && marker !== '[x]' && marker !== '[X]') return false;
      selection.removeAllRanges();
      selection.addRange(markerRange);
      document.execCommand('delete');
      listItem.parentElement.classList.add('rich-checklist');
      _normalizeRichChecklists(listItem.parentElement);
      const checked = marker === '[x]' || marker === '[X]';
      listItem.dataset.checked = checked ? 'true' : 'false';
      listItem.setAttribute('aria-checked', checked ? 'true' : 'false');
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      rich._syncActive?.();
      return true;
    }
    if (element.closest('pre, blockquote, td, th')) return false;
    const block = element.closest('p, div');
    if (!block || block === rich || !rich.contains(block)) return false;
    const markerRange = document.createRange();
    try {
      markerRange.selectNodeContents(block);
      markerRange.setEnd(caretRange.startContainer, caretRange.startOffset);
    } catch (_) {
      return false;
    }
    const rule = _RICH_BLOCK_INPUT_RULES.get(markerRange.toString());
    if (!rule) return false;
    selection.removeAllRanges();
    selection.addRange(markerRange);
    document.execCommand('delete');
    applyMdFormat(rule.action);
    if (rule.checked) {
      const item = _richSelectionChecklistItem(rich);
      if (item) _setRichChecklistItemChecked(rich, item, true);
    }
    return true;
  }

  export function _richSlashContext(rich) {
    const selection = window.getSelection?.();
    if (!selection?.rangeCount || !selection.isCollapsed) return null;
    const caretRange = selection.getRangeAt(0);
    if (!rich.contains(caretRange.commonAncestorContainer)) return null;
    const node = caretRange.startContainer;
    const element = node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
    const block = element?.closest?.('p, div, h1, h2, h3, h4, h5, h6, blockquote, li, pre') || rich;
    if (block !== rich && !rich.contains(block)) return null;
    const queryRange = document.createRange();
    try {
      queryRange.selectNodeContents(block);
      queryRange.setEnd(caretRange.startContainer, caretRange.startOffset);
    } catch (_) {
      return null;
    }
    const match = queryRange.toString().match(/^\/([^\s/]*)$/);
    if (!match) return null;
    return { block, caretRange: caretRange.cloneRange(), queryRange, query: match[1].toLowerCase() };
  }

  function _richSlashCommands(query, rich) {
    const doc = activeDocId && docs.get(activeDocId);
    return _RICH_SLASH_COMMANDS.filter(command => {
      if (doc?.language === 'email' && command.action === 'check') return false;
      if (!query) return true;
      return `${command.label} ${command.keywords}`.toLowerCase().includes(query);
    });
  }

  export function _hideRichSlashMenu() {
    if (_richSlashClose) {
      _richSlashClose();
      return;
    }
    _richSlashMenu?.remove();
    _richSlashMenu = null;
    if (_richSlashOwner) {
      _richSlashOwner.removeAttribute('aria-controls');
      _richSlashOwner.removeAttribute('aria-expanded');
      _richSlashOwner.removeAttribute('aria-activedescendant');
      _richSlashOwner.removeAttribute('aria-haspopup');
      _richSlashOwner = null;
    }
    _setRichSlashActiveIndex(0);
  }

  function _syncRichSlashActiveOption(menu, rich, { reveal = false } = {}) {
    const items = Array.from(menu.querySelectorAll('.doc-rich-slash-item'));
    items.forEach((item, index) => {
      const active = index === _richSlashActiveIndex;
      item.classList.toggle('is-active', active);
      item.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    const activeItem = items[_richSlashActiveIndex];
    if (activeItem) rich.setAttribute('aria-activedescendant', activeItem.id);
    else rich.removeAttribute('aria-activedescendant');
    if (!reveal || !activeItem) return;
    const list = menu.querySelector('.doc-rich-slash-list');
    const itemTop = activeItem.offsetTop - list.offsetTop;
    const itemBottom = itemTop + activeItem.offsetHeight;
    if (itemTop < list.scrollTop) list.scrollTop = itemTop;
    else if (itemBottom > list.scrollTop + list.clientHeight) {
      list.scrollTop = itemBottom - list.clientHeight;
    }
  }

  export function _renderRichSlashMenu(rich, context) {
    const menu = _richSlashMenu;
    if (!menu) return;
    const commands = _richSlashCommands(context.query, rich);
    _setRichSlashActiveIndex(clamp(_richSlashActiveIndex, 0, commands.length - 1));
    menu._commands = commands;
    const list = menu.querySelector('.doc-rich-slash-list');
    list.replaceChildren();
    if (!commands.length) {
      const empty = document.createElement('div');
      empty.className = 'doc-rich-slash-empty';
      empty.textContent = 'No commands';
      list.appendChild(empty);
    } else {
      commands.forEach((command, index) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'doc-rich-slash-item';
        button.classList.toggle('is-active', index === _richSlashActiveIndex);
        button.setAttribute('role', 'option');
        button.setAttribute('aria-selected', index === _richSlashActiveIndex ? 'true' : 'false');
        button.id = `doc-rich-slash-option-${index}`;
        button.dataset.slashIndex = String(index);
        button.innerHTML = '<span class="doc-rich-slash-icon"></span><span class="doc-rich-slash-label"></span>';
        button.querySelector('.doc-rich-slash-icon').textContent = command.icon;
        button.querySelector('.doc-rich-slash-label').textContent = command.label;
        button.addEventListener('pointerenter', () => {
          _setRichSlashActiveIndex(index);
          _syncRichSlashActiveOption(menu, rich);
        });
        list.appendChild(button);
      });
    }
    const count = menu.querySelector('.doc-rich-slash-count');
    if (count) count.textContent = commands.length ? String(commands.length) : '';

    menu.style.width = `${Math.min(280, window.innerWidth - 2 * PLACE_MARGIN)}px`;
    menu.style.zIndex = String(topPortalZ());
    menu.style.visibility = 'hidden';
    placeNear(context.queryRange.getBoundingClientRect(), menu, { gap: 7 });
    menu.style.visibility = '';
    _syncRichSlashActiveOption(menu, rich, { reveal: true });
  }

  export function _chooseRichSlashCommand(rich, index = _richSlashActiveIndex) {
    const context = _richSlashContext(rich);
    const commands = context ? _richSlashCommands(context.query, rich) : [];
    const command = commands[index];
    if (!context || !command) return;
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(context.queryRange);
    rich.focus({ preventScroll: true });
    document.execCommand('delete');
    _hideRichSlashMenu();
    if (command.action === 'image') {
      _syncEmailRichbody(rich);
      _scheduleEmailRichbodySave();
      document.getElementById('doc-md-image-input')?.click();
      return;
    }
    applyMdFormat(command.action);
  }

  export function _syncRichSlashMenu(rich) {
    const context = _richSlashContext(rich);
    if (!context) {
      _hideRichSlashMenu();
      return;
    }
    if (!_richSlashMenu) {
      const menu = document.createElement('div');
      menu.id = 'doc-rich-slash-menu';
      menu.className = 'doc-rich-slash-menu';
      menu.setAttribute('role', 'listbox');
      menu.setAttribute('aria-label', 'Insert block');
      menu.innerHTML = '<div class="doc-rich-slash-header"><span>Insert</span><span class="doc-rich-slash-count"></span></div><div class="doc-rich-slash-list"></div>';
      menu.addEventListener('pointerdown', event => event.preventDefault());
      menu.addEventListener('mousedown', event => event.preventDefault());
      menu.addEventListener('click', event => {
        const item = event.target.closest('[data-slash-index]');
        if (!item) return;
        event.preventDefault();
        event.stopPropagation();
        _chooseRichSlashCommand(rich, Number(item.dataset.slashIndex));
      });
      document.body.appendChild(menu);
      _richSlashMenu = menu;
      _richSlashOwner = rich;
      rich.setAttribute('aria-controls', menu.id);
      rich.setAttribute('aria-expanded', 'true');
      rich.setAttribute('aria-haspopup', 'listbox');
      const close = bindMenuDismiss(menu, () => {
        menu.remove();
        if (_richSlashMenu === menu) _richSlashMenu = null;
        if (_richSlashClose === close) _richSlashClose = null;
        if (_richSlashOwner === rich) {
          rich.removeAttribute('aria-controls');
          rich.removeAttribute('aria-expanded');
          rich.removeAttribute('aria-activedescendant');
          rich.removeAttribute('aria-haspopup');
          _richSlashOwner = null;
        }
        _setRichSlashActiveIndex(0);
      });
      _richSlashClose = close;
    }
    _renderRichSlashMenu(rich, context);
  }

  export function _richSelectionElement(rich) {
    const selection = window.getSelection();
    if (!selection?.rangeCount) return null;
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer)) return null;
    const node = range.startContainer;
    return node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement;
  }

  function _richSelectionListItem(rich) {
    const item = _richSelectionElement(rich)?.closest?.('li');
    return item && rich.contains(item) ? item : null;
  }

  export function _richSelectionChecklistItem(rich) {
    const item = _richSelectionListItem(rich);
    return item?.parentElement?.classList.contains('rich-checklist') ? item : null;
  }

  function _richChecklistItems(list) {
    return Array.from(list?.children || []).filter(child => child.tagName === 'LI');
  }

  export function _normalizeRichChecklists(root) {
    const lists = root.matches?.('ul.rich-checklist')
      ? [root, ...root.querySelectorAll('ul.rich-checklist')]
      : Array.from(root.querySelectorAll('ul.rich-checklist'));
    lists.forEach(list => {
      _richChecklistItems(list).forEach(item => {
        const checked = item.dataset.checked === 'true';
        item.dataset.checked = checked ? 'true' : 'false';
        item.setAttribute('aria-checked', checked ? 'true' : 'false');
      });
    });
  }

  function _richTextOffsetWithin(root) {
    const selection = window.getSelection();
    if (!selection?.rangeCount || !root.contains(selection.anchorNode)) return null;
    const before = document.createRange();
    before.selectNodeContents(root);
    before.setEnd(selection.anchorNode, selection.anchorOffset);
    return before.toString().length;
  }

  const _richSpacingBlockSelector = 'h1,h2,h3,h4,h5,h6,p,div,pre,blockquote,li,td,th';

  function _richSelectionTextOffsets(root) {
    const selection = window.getSelection();
    if (!selection?.rangeCount) return null;
    const range = selection.getRangeAt(0);
    if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return null;
    const prefix = document.createRange();
    prefix.selectNodeContents(root);
    prefix.setEnd(range.startContainer, range.startOffset);
    const throughSelection = document.createRange();
    throughSelection.selectNodeContents(root);
    throughSelection.setEnd(range.endContainer, range.endOffset);
    return { start: prefix.toString().length, end: throughSelection.toString().length };
  }

  function _richTextPointAtOffset(root, requestedOffset) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let remaining = Math.max(0, requestedOffset);
    let node;
    let last = null;
    while ((node = walker.nextNode())) {
      last = node;
      const length = (node.nodeValue || '').length;
      if (remaining <= length) return { node, offset: remaining };
      remaining -= length;
    }
    if (last) return { node: last, offset: (last.nodeValue || '').length };
    return { node: root, offset: 0 };
  }

  function _restoreRichSelectionTextOffsets(root, offsets) {
    if (!offsets) return;
    const start = _richTextPointAtOffset(root, offsets.start);
    const end = _richTextPointAtOffset(root, offsets.end);
    const range = document.createRange();
    range.setStart(start.node, start.offset);
    range.setEnd(end.node, end.offset);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  export function _richSpacingBlocks(root) {
    return Array.from(root.querySelectorAll(_richSpacingBlockSelector));
  }

  function _richClosestSpacingBlock(root, node) {
    let element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
    if (!element || element === root) return null;
    const block = element.matches?.(_richSpacingBlockSelector)
      ? element
      : element.closest?.(_richSpacingBlockSelector);
    return block && root.contains(block) ? block : null;
  }

  export function _richSelectedSpacingBlockIndexes(root) {
    const selection = window.getSelection();
    if (!selection?.rangeCount) return [];
    const range = selection.getRangeAt(0);
    if (!root.contains(range.startContainer) || !root.contains(range.endContainer)) return [];
    const blocks = _richSpacingBlocks(root);
    let startNode = range.startContainer;
    if (startNode === root && root.childNodes.length) {
      startNode = root.childNodes[Math.min(range.startOffset, root.childNodes.length - 1)];
    }
    if (range.collapsed) {
      const block = _richClosestSpacingBlock(root, startNode);
      const index = blocks.indexOf(block);
      return index >= 0 ? [index] : [];
    }

    const selected = new Set();
    const addBlockForNode = node => {
      const block = _richClosestSpacingBlock(root, node);
      const index = blocks.indexOf(block);
      if (index >= 0) selected.add(index);
    };
    addBlockForNode(startNode);
    addBlockForNode(range.endContainer);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let textNode;
    while ((textNode = walker.nextNode())) {
      try { if (range.intersectsNode(textNode)) addBlockForNode(textNode); } catch (_) {}
    }
    return [...selected].sort((a, b) => a - b);
  }

  export function _applyRichLineSpacing(rich, value) {
    const indexes = _richSelectedSpacingBlockIndexes(rich);
    const offsets = _richSelectionTextOffsets(rich);
    if (!indexes.length || !offsets) return false;
    const clone = rich.cloneNode(true);
    const blocks = _richSpacingBlocks(clone);
    indexes.forEach(index => {
      const block = blocks[index];
      if (!block) return;
      if (value === 'normal') block.style.removeProperty('line-height');
      else block.style.lineHeight = value;
      if (!block.getAttribute('style')) block.removeAttribute('style');
    });
    clone.querySelectorAll('[data-editor-image-selected]').forEach(image => {
      image.removeAttribute('data-editor-image-selected');
    });

    const wholeDocument = document.createRange();
    wholeDocument.selectNodeContents(rich);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(wholeDocument);
    rich.focus();
    if (!document.execCommand('insertHTML', false, clone.innerHTML)) return false;
    _restoreRichSelectionTextOffsets(rich, offsets);
    return true;
  }

  function _focusRichTextOffset(rich, root, textOffset = null) {
    if (!root) return;
    rich.focus();
    const range = document.createRange();
    if (!Number.isFinite(textOffset)) {
      range.selectNodeContents(root);
      range.collapse(false);
    } else {
      const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let remaining = Math.max(0, textOffset);
      let textNode = walker.nextNode();
      while (textNode && remaining > textNode.data.length) {
        remaining -= textNode.data.length;
        textNode = walker.nextNode();
      }
      if (textNode) range.setStart(textNode, Math.min(remaining, textNode.data.length));
      else {
        range.selectNodeContents(root);
        range.collapse(false);
      }
      range.collapse(true);
    }
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  function _replaceRichChecklist(rich, original, replacement, targetIndex = 0, textOffset = null) {
    const token = `doc-checklist-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    replacement.dataset.editorChecklistToken = token;
    const range = document.createRange();
    range.selectNode(original);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    document.execCommand('insertHTML', false, replacement.outerHTML);
    const inserted = rich.querySelector(`[data-editor-checklist-token="${token}"]`);
    if (!inserted) return;
    inserted.removeAttribute('data-editor-checklist-token');
    _normalizeRichChecklists(inserted);
    const items = _richChecklistItems(inserted);
    _focusRichTextOffset(rich, items[clamp(targetIndex, 0, items.length - 1)], textOffset);
  }

  export function _setRichChecklistItemChecked(rich, item, checked) {
    const list = item.parentElement;
    const items = _richChecklistItems(list);
    const itemIndex = items.indexOf(item);
    const textOffset = _richTextOffsetWithin(item);
    const clone = list.cloneNode(true);
    const cloneItem = _richChecklistItems(clone)[itemIndex];
    if (!cloneItem) return;
    cloneItem.dataset.checked = checked ? 'true' : 'false';
    cloneItem.setAttribute('aria-checked', checked ? 'true' : 'false');
    _replaceRichChecklist(rich, list, clone, itemIndex, textOffset);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    rich._syncActive?.();
  }

  export function _toggleRichChecklist(rich) {
    const currentItem = _richSelectionListItem(rich);
    const currentList = currentItem?.parentElement;
    const itemIndex = currentList ? _richChecklistItems(currentList).indexOf(currentItem) : 0;
    const textOffset = currentItem ? _richTextOffsetWithin(currentItem) : null;

    if (currentList?.classList.contains('rich-checklist')) {
      const clone = currentList.cloneNode(true);
      clone.classList.remove('rich-checklist');
      _richChecklistItems(clone).forEach(item => {
        item.removeAttribute('data-checked');
        item.removeAttribute('aria-checked');
      });
      _replaceRichChecklist(rich, currentList, clone, itemIndex, textOffset);
      return true;
    }

    if (currentList && (currentList.tagName === 'UL' || currentList.tagName === 'OL')) {
      const clone = document.createElement('ul');
      clone.className = 'rich-checklist';
      _richChecklistItems(currentList).forEach(item => clone.appendChild(item.cloneNode(true)));
      _normalizeRichChecklists(clone);
      _replaceRichChecklist(rich, currentList, clone, itemIndex, textOffset);
      return true;
    }

    document.execCommand('insertUnorderedList');
    const insertedItem = _richSelectionListItem(rich);
    const insertedList = insertedItem?.parentElement;
    if (!insertedList) return false;
    insertedList.classList.add('rich-checklist');
    _normalizeRichChecklists(insertedList);
    return true;
  }

  export function _handleRichChecklistEnter(rich) {
    const item = _richSelectionChecklistItem(rich);
    if (!item) return false;
    const hasContent = !!item.textContent.trim() || !!item.querySelector('img, table, hr');
    if (hasContent) {
      document.execCommand('insertParagraph');
      const nextItem = _richSelectionChecklistItem(rich);
      if (nextItem) {
        nextItem.dataset.checked = 'false';
        nextItem.setAttribute('aria-checked', 'false');
      }
    } else {
      document.execCommand('outdent');
      document.execCommand('removeFormat');
      document.execCommand('formatBlock', false, 'p');
    }
    _normalizeRichChecklists(rich);
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    rich._syncActive?.();
    return true;
  }

  export function _handleRichHeadingEnter(rich) {
    const selection = window.getSelection();
    if (!selection?.rangeCount || !selection.isCollapsed) return false;
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer)) return false;
    const element = range.startContainer.nodeType === Node.ELEMENT_NODE
      ? range.startContainer
      : range.startContainer.parentElement;
    const heading = element?.closest?.('h1, h2, h3, h4, h5, h6');
    if (!heading || !rich.contains(heading)) return false;

    const afterRange = document.createRange();
    afterRange.selectNodeContents(heading);
    afterRange.setStart(range.startContainer, range.startOffset);
    const after = afterRange.cloneContents();
    const headingHasContent = !!heading.textContent?.trim() || !!heading.querySelector('img, hr');
    const caretAtEnd = !after.textContent?.trim() && !after.querySelector?.('img, hr');
    if (headingHasContent && !caretAtEnd) return false;

    let applied = false;
    if (!headingHasContent) {
      applied = document.execCommand('formatBlock', false, 'p');
    } else {
      document.execCommand('defaultParagraphSeparator', false, 'p');
      applied = document.execCommand('insertParagraph');
    }
    if (!applied) return false;
    _syncEmailRichbody(rich);
    _scheduleEmailRichbodySave();
    _scheduleDocumentHistoryControls();
    rich._syncActive?.();
    return true;
  }

  export function _richSelectionInlineCode(rich) {
    const candidate = _richSelectionElement(rich)?.closest?.('code, span');
    if (!candidate || !rich.contains(candidate) || candidate.closest('pre')) return null;
    if (candidate.tagName === 'CODE' || _isRichInlineCodeMarker(candidate)) return candidate;
    return null;
  }

  export function _isRichInlineCodeMarker(element) {
    return element?.tagName === 'SPAN'
      && String(element.style?.fontFamily || '').includes('OutisInlineCode');
  }

  export function _normalizeRichInlineCode(root) {
    root.querySelectorAll('code, span').forEach(code => {
      if (code.closest('pre') || (code.tagName !== 'CODE' && !_isRichInlineCodeMarker(code))) return;
      code.removeAttribute('data-editor-inline-code-token');
    });
  }

  export function _toggleRichInlineCode(rich) {
    if (_richInlineCodeTypingArmed) {
      document.execCommand('removeFormat');
      document.execCommand('styleWithCSS', false, false);
      _setRichInlineCodeTypingArmed(false);
      return true;
    }
    const existing = _richSelectionInlineCode(rich);
    if (existing) {
      const range = document.createRange();
      range.selectNodeContents(existing);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      document.execCommand('removeFormat');
      return true;
    }

    const selection = window.getSelection();
    if (!selection?.rangeCount) return false;
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer)) return false;
    if (range.collapsed) {
      document.execCommand('styleWithCSS', false, true);
      document.execCommand('fontName', false, 'OutisInlineCode, ui-monospace, monospace');
      document.execCommand('backColor', false, 'rgba(127, 127, 127, 0.12)');
      _setRichInlineCodeTypingArmed(true);
      return true;
    }
    const code = document.createElement('span');
    code.style.fontFamily = 'OutisInlineCode, ui-monospace, monospace';
    code.style.backgroundColor = 'rgba(127, 127, 127, 0.12)';
    const selectedText = range.toString();
    code.textContent = selectedText;
    document.execCommand('insertHTML', false, code.outerHTML);
    const inserted = _richSelectionInlineCode(rich);
    if (!inserted) return false;
    const caret = document.createRange();
    caret.selectNodeContents(inserted);
    selection.removeAllRanges();
    selection.addRange(caret);
    return true;
  }

  function _smartRichPasteUrl(rawText) {
    const candidate = String(rawText || '').trim();
    if (!candidate || /\s/.test(candidate)) return '';
    if (/^[^@/:\s]+@[^@/:\s]+\.[^@/:\s]+$/.test(candidate)) return `mailto:${candidate}`;
    if (/^mailto:/i.test(candidate)) {
      return /^mailto:[^@\s]+@[^@\s]+\.[^@\s]+$/i.test(candidate)
        ? _normalizeRichLinkUrl(candidate)
        : '';
    }
    if (/^tel:/i.test(candidate)) {
      return /^tel:\+?[\d().-]+$/i.test(candidate) ? _normalizeRichLinkUrl(candidate) : '';
    }
    const absoluteWebUrl = /^(?:https?:)?\/\/[^/\s]+(?:\/[^\s]*)?$/i.test(candidate);
    const bareDomain = /^(?:www\.)?[^./:\s]+\.[^/\s]+(?:\/[^\s]*)?$/i.test(candidate);
    if (!absoluteWebUrl && !bareDomain) return '';
    const safeUrl = _normalizeRichLinkUrl(candidate);
    if (!safeUrl) return '';
    try {
      const parsed = new URL(safeUrl);
      return /^https?:$/.test(parsed.protocol) && parsed.hostname ? parsed.href : '';
    } catch (_) {
      return '';
    }
  }

  export function _insertSmartRichPasteLink(rich, rawText) {
    const url = _smartRichPasteUrl(rawText);
    if (!url) return false;
    const selection = window.getSelection();
    if (!selection?.rangeCount) return false;
    const range = selection.getRangeAt(0);
    if (!rich.contains(range.commonAncestorContainer)) return false;
    if (!range.collapsed) {
      const selectionBlock = node => {
        const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
        return element?.closest?.('p, div, h1, h2, h3, h4, h5, h6, li, blockquote, pre, td, th');
      };
      if (selectionBlock(range.startContainer) !== selectionBlock(range.endContainer)) return false;
    }

    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.rel = 'noopener noreferrer';
    if (range.collapsed) {
      anchor.textContent = String(rawText || '').trim();
    } else {
      const contents = range.cloneContents();
      contents.querySelectorAll?.('a').forEach(link => link.replaceWith(...Array.from(link.childNodes)));
      anchor.appendChild(contents);
    }
    const token = `doc-link-paste-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    anchor.dataset.editorLinkToken = token;
    if (!document.execCommand('insertHTML', false, anchor.outerHTML)) return false;
    const inserted = rich.querySelector(`[data-editor-link-token="${token}"]`);
    if (!inserted) return false;
    inserted.removeAttribute('data-editor-link-token');
    const after = document.createRange();
    after.setStartAfter(inserted);
    after.collapse(true);
    selection.removeAllRanges();
    selection.addRange(after);
    return true;
  }

  export function _cleanRichTextPasteHtml(rawHtml) {
    const sanitized = markdownModule.sanitizeAllowedHtml
      ? markdownModule.sanitizeAllowedHtml(String(rawHtml || ''))
      : String(rawHtml || '');
    const tpl = document.createElement('template');
    tpl.innerHTML = sanitized;
    const allowedTags = new Set([
      'A', 'B', 'STRONG', 'I', 'EM', 'U', 'S', 'STRIKE', 'DEL', 'SPAN',
      'P', 'DIV', 'BR', 'HR', 'UL', 'OL', 'LI', 'H1', 'H2', 'H3', 'H4',
      'BLOCKQUOTE', 'CODE', 'PRE', 'SUP', 'SUB',
      'TABLE', 'THEAD', 'TBODY', 'TFOOT', 'TR', 'TH', 'TD',
    ]);

    tpl.content.querySelectorAll('img, video, audio, canvas').forEach(el => el.remove());
    tpl.content.querySelectorAll('*').forEach(el => {
      if (!allowedTags.has(el.tagName)) {
        el.replaceWith(...Array.from(el.childNodes));
        return;
      }
      for (const attr of Array.from(el.attributes)) {
        const name = attr.name.toLowerCase();
        const keepLink = el.tagName === 'A' && name === 'href';
        const keepTableSpan = (el.tagName === 'TD' || el.tagName === 'TH')
          && (name === 'colspan' || name === 'rowspan');
        const keepChecklistClass = el.tagName === 'UL' && name === 'class'
          && el.classList.contains('rich-checklist');
        const keepChecklistState = el.tagName === 'LI'
          && (name === 'data-checked' || name === 'aria-checked')
          && el.parentElement?.classList.contains('rich-checklist');
        if (!keepLink && !keepTableSpan && !keepChecklistClass && !keepChecklistState) {
          el.removeAttribute(attr.name);
        }
      }
      if (el.tagName === 'A') {
        const safeUrl = _normalizeRichLinkUrl(el.getAttribute('href'));
        if (!safeUrl) el.replaceWith(...Array.from(el.childNodes));
        else {
          el.setAttribute('href', safeUrl);
          el.setAttribute('rel', 'noopener noreferrer');
        }
      }
    });
    return tpl.innerHTML;
  }
