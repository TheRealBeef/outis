/** Document editor: the pane element, its markup and its footer / stats wiring. */

import { CLOSE_ICON } from '../ui/window/shell.js';
import { icon as svgIcon } from '../ui/widgets/icons.js';
import { bindMenuDismiss, dismissOrRemove } from '../ui/window/escMenuStack.js';
import { topPortalZ } from '../ui/window/toolWindowZOrder.js';
import { placeNear } from '../ui/widgets/placement.js';
import { _renderDocumentStats } from './status.js';
import { docEditor } from './editorPort.js';

  /** `#doc-editor-pane` with its markup and footer layout, not yet mounted. */
  export function _buildPane(options) {
    const pane = document.createElement('div');
    pane.id = 'doc-editor-pane';
    pane.className = 'doc-editor-pane';
    if (options.restore) pane.classList.add('doc-pane-restoring');
    _wireTouchButtonTaps(pane);
    pane.innerHTML = _paneShellHtml();

    _moveHeaderControlsToFooter(pane);
    _wireStatsPopover(pane);
    return pane;
  }

  function _wireTouchButtonTaps(pane) {
    let _kbBtn = null;
    pane.addEventListener('pointerdown', (e) => {
      _kbBtn = null;
      if (e.pointerType !== 'touch') return;
      const btn = e.target.closest && e.target.closest('button');
      if (!btn) return;
      const ae = document.activeElement;
      if (!(ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.closest('#doc-formatted')))) return;
      e.preventDefault();
      _kbBtn = btn;
    }, true);
    pane.addEventListener('pointerup', (e) => {
      const btn = _kbBtn; _kbBtn = null;
      if (!btn) return;
      if (e.target.closest && e.target.closest('button') === btn) {
        btn.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }));
      }
    }, true);
    pane.addEventListener('pointercancel', () => { _kbBtn = null; }, true);
  }

  function _paneShellHtml() {
    return `
      <input type="hidden" id="doc-title-input" value="" />
      <div class="doc-mobile-grabber" id="doc-mobile-grabber" aria-hidden="true"></div>
      <div class="doc-host-header" id="doc-host-header"></div>
      <div class="doc-editor-header" id="doc-editor-actions">
        <button id="doc-undo-btn" class="doc-action-icon-btn" title="Undo (Ctrl+Z)" aria-label="Undo" aria-disabled="true" disabled style="gap:4px;">${svgIcon('undo-2', { size: 14 })}<span style="font-size:var(--text-xs);">Undo</span></button>
        <button id="doc-redo-btn" class="doc-action-icon-btn" title="Redo (Ctrl+Shift+Z)" aria-label="Redo" aria-disabled="true" disabled>${svgIcon('rotate-cw', { size: 14 })}</button>
        <button id="doc-header-preview-btn" class="doc-action-icon-btn" title="Run / Preview" style="display:none;opacity:0.85;gap:4px;"></button>
        <span id="doc-stream-indicator" class="doc-stream-indicator" style="display:none"><span class="doc-stream-dot"></span> editing</span>
        <span id="doc-version-badge" class="doc-version-badge" title="Version history" style="display:none">v1</span>
        <span style="flex:1"></span>
        <button id="doc-export-pdf-btn" class="doc-action-icon-btn" title="Export PDF" style="display:none;opacity:0.7;gap:4px;">${svgIcon('file-plus', { size: 14 })} <span style="font-size:var(--text-xs);">Export PDF</span></button>
        <button id="doc-pdf-view-btn" class="doc-action-icon-btn" title="Toggle PDF view" style="display:none;opacity:0.7;gap:4px;">${svgIcon('file-text', { size: 14 })} <span style="font-size:var(--text-xs);">PDF</span></button>
        <select id="doc-language-select" class="doc-language-select">
          <option value="python">python</option>
          <option value="javascript">javascript</option>
          <option value="typescript">typescript</option>
          <option value="html">html</option>
          <option value="css">css</option>
          <option value="richtext">Rich text</option>
          <option value="markdown">markdown</option>
          <option value="docx">Word (.docx)</option>
          <option value="json">json</option>
          <option value="yaml">yaml</option>
          <option value="bash">bash</option>
          <option value="sql">sql</option>
          <option value="rust">rust</option>
          <option value="go">go</option>
          <option value="java">java</option>
          <option value="c">c</option>
          <option value="cpp">c++</option>
          <option value="csharp">c#</option>
          <option value="xml">xml</option>
          <option value="svg">svg</option>
          <option value="toml">toml</option>
          <option value="ini">ini</option>
          <option value="ruby">ruby</option>
          <option value="php">php</option>
          <option value="csv">csv</option>
          <option value="email">email</option>
          <option value="pdf">pdf</option>
        </select>
        <!-- Close + Copy/Export moved to the bottom action footer (#doc-actions-footer)
             so regular docs match the email footer layout. -->
      </div>
      <div class="doc-tab-bar" id="doc-tab-bar"><span class="doc-window-tools" id="doc-window-tools"></span></div>
      <div id="doc-email-header" class="doc-email-header" style="display:none">
        <button type="button" id="doc-email-collapse-btn" class="doc-email-collapse-btn" title="Hide email fields" aria-expanded="true">
          ${svgIcon('chevron-up', { size: 13 })}
          <span id="doc-email-collapse-summary" class="doc-email-collapse-summary">No recipient · No subject</span>
        </button>
        <div id="doc-email-fields" class="doc-email-fields">
          <div class="email-field" style="position:relative">
            <span class="email-field-prefix">To</span>
            <input type="text" id="doc-email-to" placeholder="recipient@example.com" autocomplete="off" />
            <div id="doc-email-to-suggestions" class="email-autocomplete" style="display:none"></div>
            <button type="button" id="doc-email-show-cc" class="email-cc-toggle" title="Show Cc/Bcc">Cc</button>
          </div>
          <div class="email-field" id="doc-email-cc-row" style="display:none;position:relative">
            <span class="email-field-prefix">Cc</span>
            <input type="text" id="doc-email-cc" placeholder="cc@example.com, example2" autocomplete="off" />
            <div id="doc-email-cc-suggestions" class="email-autocomplete" style="display:none"></div>
            <button type="button" class="email-cc-close" data-cc-close title="Hide Cc/Bcc" aria-label="Hide Cc/Bcc">${svgIcon('x', { size: 11 })}</button>
          </div>
          <div class="email-field" id="doc-email-bcc-row" style="display:none;position:relative">
            <span class="email-field-prefix">Bcc</span>
            <input type="text" id="doc-email-bcc" placeholder="bcc@example.com" autocomplete="off" />
            <div id="doc-email-bcc-suggestions" class="email-autocomplete" style="display:none"></div>
            <button type="button" class="email-cc-close" data-cc-close title="Hide Cc/Bcc" aria-label="Hide Cc/Bcc">${svgIcon('x', { size: 11 })}</button>
          </div>
          <div class="email-field" style="position:relative"><span class="email-field-prefix">Subject</span><input type="text" id="doc-email-subject" placeholder="" /></div>
          <div id="doc-email-attachments" class="email-attachments" style="display:none"></div>
          <div id="doc-email-compose-atts" class="email-compose-atts" style="display:none"></div>
        </div>
        <input type="hidden" id="doc-email-in-reply-to" />
        <input type="hidden" id="doc-email-references" />
        <input type="hidden" id="doc-email-source-uid" />
        <input type="hidden" id="doc-email-source-folder" />
        <input type="file" id="doc-email-file-input" multiple style="display:none" />
      </div>
      <input type="file" id="doc-md-image-input" accept="image/*" multiple style="display:none" />
      <div class="doc-md-toolbar" id="doc-md-toolbar" style="display:none">
        <div class="md-toolbar-leading-controls">
          <span class="md-view-toggle" id="doc-md-view-toggle" style="display:none" role="group" aria-label="View">
            <button type="button" class="md-view-opt" data-mdview="formatted" title="Edit as formatted text"><span class="md-view-label">Formatted</span>${svgIcon('square-pen', { size: 13 })}</button>
            <button type="button" class="md-view-opt" data-mdview="source" title="Edit the Markdown source"><span class="md-view-label">Source</span>${svgIcon('code', { size: 13 })}</button>
            <button type="button" class="md-view-opt" data-mdview="preview" title="Preview (Ctrl+Alt+M to toggle)"><span class="md-view-label">Preview</span>${svgIcon('eye', { size: 13 })}</button>
          </span>
          <span class="md-view-toggle" id="doc-render-view-toggle" style="display:none" role="group" aria-label="Code or run">
            <button type="button" class="md-view-opt" data-renderview="code" title="Edit code">${svgIcon('code', { size: 13 })}</button>
            <button type="button" class="md-view-opt" data-renderview="run" title="Run / Preview">${svgIcon('play-filled', { size: 13 })}</button>
          </span>
        </div>
        <button type="button" class="md-scroll-arrow md-scroll-left" id="md-scroll-left" title="Scroll left" style="display:none">${svgIcon('chevron-left')}</button>
        <div class="md-toolbar-items" id="md-toolbar-items">
          <button id="doc-email-ai-reply-btn" class="doc-action-icon-btn md-toolbar-email-only" type="button" title="Draft a reply with AI (fast + optional context)" style="display:none;align-items:center;gap:4px;">${svgIcon('sparkles', { size: 12, attrs: 'style="color:var(--accent);flex-shrink:0;position:relative;top:-1px;"' })}<span style="font-size:var(--text-xs);">Reply</span></button>
          <span id="md-toolbar-sep-after-ai-reply" class="md-toolbar-sep md-toolbar-manual-sep md-toolbar-email-only" aria-hidden="true"></span>
          <button type="button" id="doc-ai-writing-btn" class="doc-ai-writing-btn md-toolbar-edit-only" title="Writing tools" aria-label="Writing tools" aria-haspopup="menu" aria-expanded="false">${svgIcon('sparkles', { size: 13 })}${svgIcon('chevron-down', { size: 7 })}</button>
          <button id="doc-fontsize-btn" class="doc-action-icon-btn" title="Editor display size" aria-label="Editor display size" style="position:relative;width:28px;height:26px;">${svgIcon('type', { size: 14, attrs: 'style="opacity:0.7;"' })}<span class="doc-fontsize-levels"><i data-sz="s">S</i><i data-sz="m">M</i><i data-sz="l">L</i></span></button>
          <button id="doc-diff-toggle-btn" class="doc-action-icon-btn" title="Compare changes" style="opacity:0.7;display:none;">${svgIcon('diff', { size: 14 })}</button>
          <span class="md-toolbar-sep md-toolbar-edit-only"></span>
          <button type="button" class="md-toolbar-edit-only" data-md="bold" title="Bold (Ctrl+B)"><b>B</b></button>
          <button type="button" class="md-toolbar-edit-only" data-md="italic" title="Italic (Ctrl+I)"><i>I</i></button>
          <button type="button" class="md-toolbar-edit-only" data-md="strike" title="Strikethrough (Ctrl+Shift+X)"><s>S</s></button>
          <button type="button" class="md-toolbar-edit-only md-toolbar-rich-only" data-md="underline" title="Underline (Ctrl+U)" style="display:none"><u>U</u></button>
          <button type="button" class="md-toolbar-rich-only" data-md="superscript" title="Superscript" style="display:none"><span class="rich-script-icon">x<sup>2</sup></span></button>
          <button type="button" class="md-toolbar-rich-only" data-md="subscript" title="Subscript" style="display:none"><span class="rich-script-icon">x<sub>2</sub></span></button>
          <span class="md-toolbar-sep md-toolbar-edit-only"></span>
          <button type="button" class="md-dd-toggle md-toolbar-edit-only" data-dd="heading" title="Heading (Ctrl+Alt+1-6)"><b>H</b>${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-rich-only" data-dd="font" title="Font family" aria-label="Font family" style="display:none"><span>Aa</span>${svgIcon('chevron-down', { size: 8 })}</button>
          <span id="md-toolbar-sep-after-heading" class="md-toolbar-sep md-toolbar-manual-sep md-toolbar-edit-only" aria-hidden="true"></span>
          <button type="button" class="md-dd-toggle md-toolbar-edit-only" data-dd="list" title="Bulleted list">${svgIcon('list', { size: 13, cls: 'rich-list-bullet-icon' })}${svgIcon('chevron-down', { size: 8 })}</button>
          <span class="md-toolbar-sep md-toolbar-edit-only"></span>
          <button type="button" id="md-toolbar-attach-btn" class="md-toolbar-attach-btn md-toolbar-edit-only" title="Attach file">${svgIcon('paperclip', { size: 13, cls: 'md-attach-paperclip-icon' })}${svgIcon('image-plus', { size: 13, cls: 'md-attach-image-icon' })}</button>
          <button type="button" id="md-toolbar-inline-image-btn" class="md-toolbar-inline-image-btn md-toolbar-edit-only" title="Insert image" aria-label="Insert image" style="display:none">${svgIcon('image', { size: 13 })}</button>
          <button type="button" class="md-toolbar-edit-only" data-md="link" title="Link (Ctrl+K)">${svgIcon('link', { size: 12 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-rich-only" data-dd="image" title="Image options" style="display:none">${svgIcon('images', { size: 13 })}${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-email-hide md-toolbar-edit-only" data-dd="code" title="Code">\`${svgIcon('chevron-down', { size: 8 })}</button>
          <span class="md-toolbar-sep md-toolbar-rich-only" style="display:none"></span>
          <button type="button" class="md-dd-toggle md-toolbar-rich-only" data-dd="textsize" title="Font size" aria-label="Font size" style="display:none"><span class="rich-font-size-icon">16</span>${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-align-control" data-dd="align" title="Text alignment (Ctrl+Shift+L/E/J)" style="display:none">${svgIcon('align-left', { size: 13 })}${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-rich-only" data-dd="spacing" title="Line spacing" style="display:none">${svgIcon('line-spacing', { size: 13 })}${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-toolbar-rich-only" data-md="outdent" title="Decrease indent (Ctrl+[)" style="display:none">${svgIcon('indent-decrease', { size: 13 })}</button>
          <button type="button" class="md-toolbar-rich-only" data-md="indent" title="Increase indent (Ctrl+])" style="display:none">${svgIcon('indent-increase', { size: 13 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-inline-format" data-dd="color" title="Text colour" style="display:none"><span class="rich-color-letter">A</span>${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-inline-format" data-dd="highlight" title="Highlight colour" style="display:none">${svgIcon('highlighter', { size: 13, cls: 'rich-highlight-icon' })}${svgIcon('chevron-down', { size: 8 })}</button>
          <span id="md-toolbar-sep-after-highlight" class="md-toolbar-sep md-toolbar-manual-sep md-toolbar-edit-only" aria-hidden="true"></span>
          <button type="button" class="md-toolbar-rich-only" data-md="quote" title="Block quote" style="display:none">${svgIcon('quote', { size: 13, fill: true })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-rich-only" data-dd="table" title="Table" style="display:none">${svgIcon('grid-3x3', { size: 13 })}${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-dd-toggle md-toolbar-inline-format" data-dd="separator" title="Insert separator" style="display:none">${svgIcon('minus', { size: 13 })}${svgIcon('chevron-down', { size: 8 })}</button>
          <button type="button" class="md-toolbar-rich-only md-toolbar-email-hide" data-md="pagebreak" title="Page break" aria-label="Page break" style="display:none">${svgIcon('page-break', { size: 13 })}</button>
          <button type="button" class="md-toolbar-rich-only" data-md="unlink" title="Remove link" aria-label="Remove link" disabled style="display:none">${svgIcon('unlink', { size: 13 })}</button>
          <button type="button" class="md-toolbar-rich-only" data-md="removeformat" title="Clear formatting" style="display:none">${svgIcon('remove-formatting', { size: 13 })}</button>
          <span class="md-toolbar-sep md-toolbar-edit-only"></span>
          <button type="button" id="doc-find-toolbar-btn" class="md-toolbar-edit-only" title="Find (Ctrl+F)" aria-label="Find">${svgIcon('search', { size: 13 })}</button>
          <button type="button" id="doc-outline-toolbar-btn" title="Document outline" aria-label="Document outline" aria-haspopup="true" aria-expanded="false">${svgIcon('list', { size: 13 })}</button>
          <span id="md-toolbar-emoji-slot" class="md-toolbar-edit-only"></span>
          <span class="md-toolbar-sep md-toolbar-pdf-only" style="display:none"></span>
          <button type="button" id="doc-pdf-add-sign-btn" class="md-toolbar-pdf-only" title="Add signature (then click on PDF)" style="display:none">${svgIcon('signature', { size: 14 })}<span class="doc-pdf-sign-label">sign</span></button>
          <span class="md-toolbar-sep md-toolbar-pdf-only" style="display:none"></span>
          <button type="button" id="doc-pdf-add-text-btn" class="md-toolbar-pdf-only" title="Add text box (then click on PDF)" style="display:none">${svgIcon('type', { size: 12 })}</button>
          <button type="button" id="doc-pdf-add-check-btn" class="md-toolbar-pdf-only" title="Add checkmark (then click on PDF)" style="display:none">${svgIcon('check', { size: 12 })}</button>
          <button type="button" id="doc-pdf-refresh-btn" class="md-toolbar-pdf-only" title="Reload PDF view" style="display:none">${svgIcon('refresh-cw', { size: 12 })}</button>
        </div>
        <button type="button" class="md-scroll-arrow md-scroll-right" id="md-scroll-right" title="Scroll right" style="display:none">${svgIcon('chevron-right')}</button>
        <div class="md-toolbar-overflow-wrapper" id="md-toolbar-overflow-wrapper" style="display:none">
          <button class="md-toolbar-overflow-toggle" id="md-toolbar-overflow-toggle" title="More formatting">${svgIcon('ellipsis', { size: 14 })}</button>
          <div class="md-toolbar-overflow-menu" id="md-toolbar-overflow-menu"></div>
        </div>
      </div>
      <div id="doc-find-bar" class="doc-find-bar" style="display:none">
        <div class="doc-find-row">
          <input id="doc-find-input" class="doc-find-input" type="text" placeholder="Find..." autocomplete="off" />
          <span id="doc-find-count" class="doc-find-count" aria-live="polite"></span>
          <button type="button" id="doc-find-prev" class="doc-find-nav" title="Previous match" aria-label="Previous match">&uarr;</button>
          <button type="button" id="doc-find-next" class="doc-find-nav" title="Next match" aria-label="Next match">&darr;</button>
          <button type="button" id="doc-find-replace-toggle" class="doc-find-nav" title="Show replace" aria-label="Show replace" aria-expanded="false">${svgIcon('replace', { size: 13 })}</button>
          <button type="button" id="doc-find-close" class="doc-find-close" title="Close" aria-label="Close find">${CLOSE_ICON}</button>
        </div>
        <div id="doc-replace-row" class="doc-replace-row" hidden>
          <input id="doc-replace-input" class="doc-find-input" type="text" placeholder="Replace with..." autocomplete="off" />
          <button type="button" id="doc-replace-current" class="doc-find-action">Replace</button>
          <button type="button" id="doc-replace-all" class="doc-find-action">Replace all</button>
        </div>
      </div>
      <div id="doc-editor-wrap" class="doc-editor-wrap">
        <div id="doc-line-numbers" class="doc-line-numbers">1</div>
        <pre id="doc-editor-highlight" class="doc-editor-highlight"><code id="doc-editor-code"></code></pre>
        <textarea id="doc-editor-textarea" class="doc-editor-textarea" placeholder="Document content..." spellcheck="false"></textarea>
        <div id="doc-formatted" class="doc-formatted"><div class="vault-ed-cm"></div></div>
      </div>
      <!-- WYSIWYG email body. In email mode this replaces the source editor:
           B/I/S act on the live text (execCommand), and on send its HTML becomes
           the email's HTML part. Its plain text is mirrored into the textarea so
           the existing send/draft/change-detection paths keep working. -->
      <div id="doc-email-richbody" class="doc-email-richbody" contenteditable="true" spellcheck="false" style="display:none" data-no-swipe-dismiss></div>
      <div id="doc-rich-empty-import" class="doc-rich-empty-import" style="display:none" aria-live="polite">
        <button type="button" class="doc-preview-hover-edit doc-rich-empty-import-btn" title="Import a document" aria-label="Import a document">
          ${svgIcon('file-plus', { size: 15 })}
          <span>Import document</span>
        </button>
      </div>
      <div id="doc-email-actions" class="doc-email-actions" style="display:none">
        <button id="doc-email-discard-btn" class="email-discard-btn" title="Close email" style="display:inline-flex;align-items:center;gap:5px;">${svgIcon('x', { size: 13 })}<span>Close</span></button>
        <span style="flex:1"></span>
        <div class="email-send-split">
          <button type="button" id="doc-email-send-btn" class="email-send-btn email-send-main" title="Send email (Ctrl+Enter)">${svgIcon('send', { size: 13 })}Send</button>
          <button type="button" id="doc-email-send-caret" class="email-send-btn email-send-caret" title="More send options" aria-haspopup="true" aria-expanded="false">${svgIcon('chevron-down', { size: 12 })}</button>
          <div id="doc-email-more-menu" class="email-more-menu" style="display:none">
            <div class="dropdown-item-compact" id="doc-email-draft-btn"><span class="dropdown-icon">${svgIcon('save', { size: 14 })}</span>Save Draft</div>
            <div class="dropdown-item-compact" id="doc-email-schedule-btn"><span class="dropdown-icon">${svgIcon('hourglass', { size: 14 })}</span>Schedule Send...</div>
            <div class="dropdown-item-compact" id="doc-email-unread-btn"><span class="dropdown-icon">${svgIcon('dot', { size: 14 })}</span>Mark Unread</div>
          </div>
        </div>
      </div>
      <div id="doc-md-preview" class="doc-md-preview" style="display:none"></div>
      <div id="doc-docx-preview" class="doc-docx-preview" style="display:none"></div>
      <div id="doc-csv-preview" class="doc-csv-preview" style="display:none"></div>
      <iframe id="doc-html-preview" class="doc-html-preview" sandbox="allow-scripts allow-modals" style="display:none"></iframe>
      <div id="doc-pdf-view" style="display:none;width:100%;flex:1;min-height:0;overflow:auto;background:#525659;padding:20px 0;position:relative;">
        <div id="doc-pdf-save-pill" style="display:none;position:absolute;top:8px;right:14px;padding:4px 10px;border-radius:12px;font-size:var(--text-xs);z-index:5;pointer-events:none;background:transparent;color:transparent;"></div>
      </div>
      <!-- Action footer sits AFTER all the content/preview panes so it stays
           pinned to the bottom no matter which pane (editor / md-preview /
           csv / html / pdf) is the one growing to fill. -->
      <div id="doc-actions-footer" class="doc-email-actions">
        <span id="doc-stats" class="doc-stats-wrap">
          <button type="button" id="doc-stats-btn" class="doc-stats-btn" aria-haspopup="true" aria-expanded="false" title="0 words in document">
            <span id="doc-stats-count">0</span><span id="doc-stats-unit" class="doc-stats-unit"> words</span>
          </button>
          <div id="doc-stats-popover" class="doc-stats-popover" hidden>
            <div id="doc-stats-scope" class="doc-stats-scope">Document</div>
            <div class="doc-stats-row"><span>Words</span><strong id="doc-stats-words">0</strong></div>
            <div class="doc-stats-row"><span>Characters</span><strong id="doc-stats-characters">0</strong></div>
            <div class="doc-stats-row"><span>Without spaces</span><strong id="doc-stats-characters-no-spaces">0</strong></div>
            <div class="doc-stats-row"><span>Lines</span><strong id="doc-stats-lines">0</strong></div>
            <div class="doc-stats-row"><span>Reading time</span><strong id="doc-stats-reading">0 min</strong></div>
          </div>
        </span>
        <button type="button" id="doc-footer-comments-btn" class="email-send-btn doc-footer-comments-btn" title="Comments (select text first to comment on it)" aria-label="Comments">
          ${svgIcon('message-square', { size: 13 })}
          <span id="doc-footer-comments-count" class="doc-footer-comments-count" hidden></span>
        </button>
        <span class="email-send-split" id="doc-copy-export-split">
          <button type="button" id="doc-footer-copy-btn" class="email-send-btn email-send-main doc-save-button" title="All changes saved (Ctrl+S)" data-mode="save" data-save-state="saved" aria-label="Saved" aria-live="polite">
            ${svgIcon('save-check', { size: 13, cls: 'doc-save-state-icon doc-save-state-dirty' })}
            ${svgIcon('loader-circle', { size: 12, cls: 'doc-save-state-icon doc-save-state-saving' })}
            ${svgIcon('check', { size: 12, cls: 'doc-save-state-icon doc-save-state-saved' })}
            ${svgIcon('circle-alert', { size: 12, cls: 'doc-save-state-icon doc-save-state-error' })}
            <span class="doc-save-button-label">Saved</span>
          </button>
          <button type="button" id="doc-footer-export-btn" class="email-send-btn email-send-caret" title="Export as…" aria-label="Export options">${svgIcon('chevron-up', { size: 12 })}</button>
        </span>
      </div>
      <div id="doc-version-panel" class="doc-version-panel hidden">
        <div class="doc-version-header">
          <span>Version history</span>
          <button id="doc-version-close" class="doc-action-icon-btn" title="Close">${svgIcon('x', { size: 14 })}</button>
        </div>
        <div id="doc-version-list" class="doc-version-list"></div>
      </div>
      <div id="doc-mobile-footer" class="doc-mobile-footer">
        <button id="doc-mobile-close" class="doc-mobile-footer-btn" type="button">Unlink</button>
        <span style="flex:1"></span>
        <button id="doc-mobile-copy" class="doc-mobile-footer-btn" type="button">Copy</button>
      </div>
    `;
  }

  function _moveHeaderControlsToFooter(pane) {
    const _footer = pane.querySelector('#doc-actions-footer');
    const _split = _footer && _footer.querySelector('#doc-copy-export-split');
    const _undo = pane.querySelector('#doc-undo-btn');
    const _redo = pane.querySelector('#doc-redo-btn');
    const _lang = pane.querySelector('#doc-language-select');
    const _preview = pane.querySelector('#doc-header-preview-btn');
    const _exportPdf = pane.querySelector('#doc-export-pdf-btn');
    const _pdfView = pane.querySelector('#doc-pdf-view-btn');
    if (_footer && _split) {
      if (_undo) _footer.insertBefore(_undo, _footer.firstChild);
      const _anchor = _undo;
      if (_redo && _anchor) _anchor.after(_redo);
      const _historyAnchor = _redo || _anchor;
      if (_preview && _historyAnchor) _historyAnchor.after(_preview);
      if (_lang) _split.before(_lang);
      const _streamInd = pane.querySelector('#doc-stream-indicator');
      const _versionBadge = pane.querySelector('#doc-version-badge');
      if (_split) {
        if (_pdfView)      _split.before(_pdfView);
        if (_exportPdf)    _split.before(_exportPdf);
        if (_versionBadge) _split.before(_versionBadge);
        if (_streamInd)    _split.before(_streamInd);
      }
    }
    if (_footer) _footer.addEventListener('pointerdown', (e) => {
      if (!e.target.closest('button, select')) return;
      const editor = docEditor();
      if (editor?.hasFocus()) editor.blur();
    });
  }

  function _wireStatsPopover(pane) {
    const statsRoot = pane.querySelector('#doc-stats');
    const statsButton = pane.querySelector('#doc-stats-btn');
    const statsPopover = pane.querySelector('#doc-stats-popover');
    if (statsRoot && statsButton && statsPopover) {
      statsButton.addEventListener('mousedown', (event) => event.preventDefault());
      statsButton.addEventListener('click', () => {
        if (!statsPopover.hidden) {
          dismissOrRemove(statsPopover);
          return;
        }
        _renderDocumentStats();
        statsPopover.hidden = false;
        statsPopover.style.zIndex = String(topPortalZ());
        placeNear(statsButton, statsPopover, { side: 'above', align: 'end', gap: 7 });
        statsButton.setAttribute('aria-expanded', 'true');
        bindMenuDismiss(
          statsPopover,
          () => {
            statsPopover.hidden = true;
            statsButton.setAttribute('aria-expanded', 'false');
          },
          event => !statsRoot.contains(event.target),
        );
      });
    }
  }
