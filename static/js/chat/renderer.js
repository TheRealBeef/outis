import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import '../ui/theme/branding.js';
import '../ui/widgets/markdown.js';
import './generatedImageResult.js';
import './tail.js';
import '../ui/widgets/markdown.js';
import '../speech/tts.js';
import '../models/providers.js';
import '../settings/index.js?v=20261027b9';
import '../ui/widgets/spinner.js';
import '../ui/window/escMenuStack.js';
import '../ui/window/panels.js?v=20261027b9';
import '../models/matchKey.js';
import '../ui/boot/appConfig.js';
import '../agent/draftCard.js?v=20261027b9';
import '../plans/card.js';
import '../plans/change.js';
import '../ui/widgets/lineDiff.js';
import './contextRefs.js';
import './chipKinds.js';
import './summaries.js';
import './branch.js';
import '../trust/outsideContent.js';
import '../agent/askUserForm.js';
import '../agent/promptManifestView.js';
import '../ui/window/registry.js';
import { registerContextMenu } from '../ui/widgets/contextMenu.js';
import '../projects/answerBubble.js';
import '../ui/widgets/fmtTime.js';
import '../ui/widgets/icons.js';
import '../ui/widgets/fmtBytes.js';
import '../ui/boot/storage.js';
import '../ui/widgets/safeUrl.js';
import '../ui/boot/http.js';
import '../ui/widgets/placement.js';
import { copyMessageText, loadExecFenceRegex, stripToolBlocks } from './render/textClean.js';
import { _activateEntityAnchor, appendReportButton, buildFindingsBox, buildSourcesBox } from './render/links.js';
import { _IMG_ADJUST_ICON, _IMG_ALBUM_ICON, _IMG_DOWNLOAD_ICON, _IMG_OPEN_ICON, _REF_ICON, _downloadImage, buildAttachCards, buildImageBubble, updateMessageAttachments } from './render/attachments.js';
import { _importRetry } from './render/shared.js';
import { _handleAskUserShortcut, _installOpenQuestionRule, keepOpenQuestionLast, markApprovalAnswered, markApprovedRunning, mergeApprovedRun, removeAskUserCards, renderAskUserCard } from './render/askUser.js';
import { applyModelColor, getImageCost, getModelCost, getSessionCost, isCostTrackedEndpoint, modelColor, modelRouteLabel, recordSessionMetricsCost, replyModelPair, resetSessionCost, sameModelName, shortModel, updateSessionCostUI } from './render/models.js';
import { addMessage, roleTimestamp } from './render/message.js';
import { _historyToolNode, buildInjectedContextNode, buildSteerBubble, safeDisplayImageSrc, safeToolScreenshotSrc, toolDescribeParts, toolReviewHtml, toolReviewProgress, toolStatus } from './render/toolCards.js';
import { createMsgFooter, displayMetrics, hideWelcomeScreen, showWelcomeScreen } from './render/footer.js';
import { appendServerCheck, continueCutOffAnswer, jumpToServerCheckCall, liftLegacyServerCheck, markUnverifiedClaim, refreshServerCheckMarks, retryFailedTurn } from './render/serverCheck.js';
export { isCalendarReadTool, getToolIcon, safeToolScreenshotSrc, toolReviewProgress, toolStatus, toolCallHtml, toolReviewHtml, toolDescribeParts, buildContinuationLine, buildSteerBubble, buildInjectedContextNode, safeDisplayImageSrc, getToolActionTarget, renderToolIcon, toolDisplayInfo, suppressRawToolOutput } from './render/toolCards.js';
export { buildAttachCards, updateMessageAttachments, buildImageBubble } from './render/attachments.js';
export { shortModel, sameModelName, modelRouteLabel, replyModelPair, modelColor, getModelInfo, applyModelColor, getModelCost, isLocalEndpoint, isCostTrackedEndpoint, getImageCost, getSessionCost, resetSessionCost, updateSessionCostUI, recordSessionMetricsCost } from './render/models.js';
export { roleTimestamp, setUserModePill, addMessage } from './render/message.js';
export { stripToolBlocks, copyMessageText } from './render/textClean.js';
export { buildSourcesBox, buildFindingsBox, appendReportButton } from './render/links.js';
export { hideWelcomeScreen, showWelcomeScreen, _splitFooterActions, createMsgFooter, createUserMsgFooter, displayMetrics } from './render/footer.js';
export { removeAskUserCards, keepOpenQuestionLast, markApprovedRunning, markApprovalAnswered, mergeApprovedRun, renderAskUserCard } from './render/askUser.js';
export { serverCheckNode, appendServerCheck, refreshServerCheckMarks, markUnverifiedClaim, continueCutOffAnswer, jumpToServerCheckCall, liftLegacyServerCheck, retryFailedTurn } from './render/serverCheck.js';
loadExecFenceRegex();

window.toggleSources = function(id) {
  var now = Date.now();
  if (window._lastSourcesToggle && now - window._lastSourcesToggle < 100) return;
  window._lastSourcesToggle = now;

  var content = document.getElementById(id);
  var toggle = document.getElementById(id + '-toggle');
  if (content && toggle) {
    var expanded = content.classList.contains('expanded');
    content.classList.toggle('expanded', !expanded);
    toggle.dataset.arrow = expanded ? 'right' : 'down';
  }
};

document.addEventListener('click', function(e) {
  var el = e.target;
  while (el && el !== document) {
    if (el.classList && el.classList.contains('sources-header') && el.dataset && el.dataset.sourcesId) {
      e.stopPropagation();
      window.toggleSources(el.dataset.sourcesId);
      return;
    }
    el = el.parentElement || el.parentNode;
  }
}, true);

let _streamEntityPointer = null;
let _streamEntitySuppressClick = null;
const _isEntityHref = (href) => /^#(?:(?:calendar|memory|notes|tasks|todos|automations|documents|skills|research)$|(?:session|document|note|memory|image|email|event|automation|todo|entity|skill|research|audio)-)/.test(String(href || ''));
document.addEventListener('pointerdown', function(e) {
  const a = e.target?.closest?.('#chat-history .msg-ai.streaming a[href]');
  const href = a?.getAttribute('href') || '';
  _streamEntityPointer = a && _isEntityHref(href)
    ? { a, href, x: e.clientX, y: e.clientY, pointerId: e.pointerId }
    : null;
}, true);
document.addEventListener('pointerup', function(e) {
  const pending = _streamEntityPointer;
  _streamEntityPointer = null;
  if (!pending || pending.pointerId !== e.pointerId) return;
  if (Math.hypot(e.clientX - pending.x, e.clientY - pending.y) > 10) return;
  _streamEntitySuppressClick = { href: pending.href, until: performance.now() + 800 };
  _activateEntityAnchor(e, pending.a);
}, true);
document.addEventListener('pointercancel', function() {
  _streamEntityPointer = null;
}, true);
document.addEventListener('click', function(e) {
  const a = e.target?.closest?.('a[href]');
  const href = a?.getAttribute('href') || '';
  if (_streamEntitySuppressClick
      && performance.now() <= _streamEntitySuppressClick.until
      && href === _streamEntitySuppressClick.href) {
    _streamEntitySuppressClick = null;
    e.preventDefault();
    e.stopPropagation();
    return;
  }
  _streamEntitySuppressClick = null;
  _activateEntityAnchor(e);
}, true);
registerContextMenu('.attach-card[data-file-id]', (card) => {
  const name = card.dataset.name || '';
  if (!/\.pdf$/i.test(name)) return null;
  return [{ label: 'Keep as reference', icon: _REF_ICON,
    action: () => _importRetry(new URL('../documents/referenceDialog.js', import.meta.url).href)
      .then(m => m.keepUpload(card.dataset.fileId, { name }))
      .catch(err => uiModule.showError?.('Keep as reference failed: ' + (err.message || err))) }];
});

registerContextMenu('.generated-image-wrap .generated-image', async (img) => {
  const wrap = img.closest('.generated-image-wrap');
  const url = img.getAttribute('src') || '';
  const prompt = img.alt === 'Generated image' ? '' : (img.alt || '');
  const items = [
    { label: 'Open image', icon: _IMG_OPEN_ICON, action: () => window.open(url, '_blank', 'noopener,noreferrer') },
    { label: 'Download', icon: _IMG_DOWNLOAD_ICON, action: () => _downloadImage(url, prompt)
      .catch(err => uiModule.showError?.('Download failed: ' + (err.message || err))) },
  ];
  if (wrap && wrap.dataset.imageId) {
    const id = wrap.dataset.imageId;
    items.push({ label: 'Move to album…', icon: _IMG_ALBUM_ICON, action: () => _importRetry(new URL('../gallery/albumPicker.js', import.meta.url).href)
      .then(m => m.addToAlbum([id]))
      .catch(err => uiModule.showError?.('Move to album failed: ' + (err.message || err))) });
  }
  if (wrap && wrap.dataset.visual && wrap.dataset.imageId && !wrap.dataset.record) {
    const adj = wrap.querySelector('[data-adjust]');
    if (adj) items.push({ label: adj.dataset.adjust === 'storyboard' ? 'Open in storyboard' : 'Adjust…', icon: _IMG_ADJUST_ICON, action: () => adj.click() });
    try {
      const blk = await _importRetry(new URL('../vault/blockEdit.js', import.meta.url).href);
      const info = await blk.visualInfo(wrap.dataset.imageId, { title: 'Chat image' });
      if (info) items.push({ separator: true }, ...blk.blockMenuItems(info));
    } catch (_) { /* Open / Download still work */ }
  }
  return items;
}, { overText: true });
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', _installOpenQuestionRule, { once: true });
else _installOpenQuestionRule();

document.addEventListener('keydown', _handleAskUserShortcut);

const chatRenderer = {
  shortModel,
  sameModelName,
  modelRouteLabel,
  replyModelPair,
  modelColor,
  applyModelColor,
  getModelCost,
  isCostTrackedEndpoint,
  getImageCost,
  getSessionCost,
  resetSessionCost,
  updateSessionCostUI,
  recordSessionMetricsCost,
  roleTimestamp,
  stripToolBlocks,
  copyMessageText,
  safeToolScreenshotSrc,
  toolStatus,
  toolReviewProgress,
  toolReviewHtml,
  toolDescribeParts,
  historyToolNode: _historyToolNode,
  buildInjectedContextNode,
  buildSteerBubble,
  safeDisplayImageSrc,
  removeAskUserCards,
  renderAskUserCard,
  mergeApprovedRun,
  markApprovedRunning,
  markApprovalAnswered,
  keepOpenQuestionLast,
  buildSourcesBox,
  buildFindingsBox,
  appendReportButton,
  buildImageBubble,
  hideWelcomeScreen,
  showWelcomeScreen,
  createMsgFooter,
  displayMetrics,
  addMessage,
  appendServerCheck,
  refreshServerCheckMarks,
  markUnverifiedClaim,
  jumpToServerCheckCall,
  continueCutOffAnswer,
  retryFailedTurn,
  liftLegacyServerCheck,
  buildAttachCards,
  updateMessageAttachments,
};

export default chatRenderer;

