/** Document editor: shared mutable state written from several modules, and its setters. */

  export let API_BASE = '';
  export let isOpen = false;

  export let _libraryHostResume = null;
  export let _libraryHostDeferredLoad = null;
  export let _libraryHostDeferNoted = false;

  export let _hlDebounce = null;

  export let _autoTitleDebounce = null;
  export let _autoSaveDebounce = null;

  export let _htmlPreviewActive = false;

  export let _emailStreamAnimFrame = null;
  export let _emailStreamRenderedBody = '';
  export let _emailStreamTargetBody = '';

  export const _isRenderLang = (l) => ['html', 'svg', 'xml'].includes((l || '').toLowerCase());
  export const _isRichTextLang = (l) => ['richtext', 'rich-text'].includes((l || '').toLowerCase());
  export const _isDocxLang = (l) => (l || '').toLowerCase() === 'docx';
  export const _hasViewToggle = (l) => {
    const lang = (l || '').toLowerCase();
    return [
      'csv', 'python', 'javascript', 'typescript', 'bash', 'sh', 'shell',
      'php', 'ruby', 'sql', 'java', 'go', 'rust',
      'c', 'cpp', 'c++', 'csharp', 'c#',
      'yaml', 'json', 'css',
      'ini', 'toml',
    ].includes(lang) || _isRenderLang(lang) || _isDocxLang(lang) || _isRichTextLang(lang);
  };

  export let activeDocId = null;
  export let _lastSessionId = '';
  export const docs = new Map();

  export let _richSlashActiveIndex = 0;

  export let _richInlineCodeTypingArmed = false;

  export let _outisAttachMenu = null;

  export let _attachMenuEscUnreg = null;

  export let _richImageInsertRange = null;

  export let _savedFormatTextareaSelection = null;
  export let _savedFormatRichRange = null;

  // Setters: importers cannot assign these bindings.
  export function setApiBase(v) { return (API_BASE = v); }
  export function setIsOpen(v) { return (isOpen = v); }
  export function _setLibraryHostResume(v) { return (_libraryHostResume = v); }
  export function _setLibraryHostDeferredLoad(v) { return (_libraryHostDeferredLoad = v); }
  export function _setLibraryHostDeferNoted(v) { return (_libraryHostDeferNoted = v); }
  export function _setHlDebounce(v) { return (_hlDebounce = v); }
  export function _setAutoTitleDebounce(v) { return (_autoTitleDebounce = v); }
  export function _setAutoSaveDebounce(v) { return (_autoSaveDebounce = v); }
  export function _setHtmlPreviewActive(v) { return (_htmlPreviewActive = v); }
  export function _setEmailStreamAnimFrame(v) { return (_emailStreamAnimFrame = v); }
  export function _setEmailStreamRenderedBody(v) { return (_emailStreamRenderedBody = v); }
  export function _setEmailStreamTargetBody(v) { return (_emailStreamTargetBody = v); }
  export function setActiveDocId(v) { return (activeDocId = v); }
  export function _setLastSessionId(v) { return (_lastSessionId = v); }
  export function _setRichSlashActiveIndex(v) { return (_richSlashActiveIndex = v); }
  export function _setRichInlineCodeTypingArmed(v) { return (_richInlineCodeTypingArmed = v); }
  export function _setOutisAttachMenu(v) { return (_outisAttachMenu = v); }
  export function _setAttachMenuEscUnreg(v) { return (_attachMenuEscUnreg = v); }
  export function _setRichImageInsertRange(v) { return (_richImageInsertRange = v); }
  export function _setSavedFormatTextareaSelection(v) { return (_savedFormatTextareaSelection = v); }
  export function _setSavedFormatRichRange(v) { return (_savedFormatRichRange = v); }
