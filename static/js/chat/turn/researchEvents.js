import sessionModule from '../sessions.js';
import createResearchSynapse from '../../research/synapse.js?v=20260910roundlabels2';
import * as researchJobs from '../../research/jobs.js?v=20261027b9';
import ticker from '../../ui/widgets/ticker.js';
import { chatState } from '../chatState.js';
import { _buildSourcesBox, _clearResearchTimer, _notifyResearchComplete, _researchingStreamIds } from './support.js';
import { _backgroundStreams } from '../streamRegistry.js';

/** Inline research clock under the spinner: server start on the shared ticker; "avg" beside it. */
export function mountResearchClock(parent, after, { startedAt = null, avg = null } = {}) {
  const wrap = document.createElement('div');
  wrap.className = 'research-timer';
  const clock = document.createElement('span');
  clock.dataset.researchClock = '';
  wrap.appendChild(clock);
  if (avg) {
    const avgEl = document.createElement('span');
    avgEl.textContent = ` / avg ${ticker.fmtElapsed(avg * 1000)}`;
    wrap.appendChild(avgEl);
  }
  parent.insertBefore(wrap, after ? after.nextSibling : null);
  setResearchClock(wrap, startedAt, null);
  return wrap;
}

/** Point a research clock at server times (ms); frozen once ended. */
export function setResearchClock(wrap, startedAt, endedAt) {
  const clock = wrap?.querySelector('[data-research-clock]');
  if (!clock || !startedAt) return;
  clock.dataset.since = String(Math.round(startedAt));
  if (endedAt) clock.dataset.until = String(Math.round(endedAt));
  ticker.add(clock);
}

/** Spinner words, clock and synapse of one chat's run follow the store (server words + clock).
 *  Returns off(); stops by itself once the run leaves the store or the spinner is gone. */
export function followResearch(sessionId, { spinner = null, clockEl = null, synapse = null } = {}) {
  let off = () => {};
  const apply = () => {
    if (spinner && spinner.element && !spinner.element.isConnected) { off(); return; }
    const j = researchJobs.job(sessionId);
    if (!j) return;
    const words = researchJobs.phaseText(j);
    if (words && spinner?.updateMessage) spinner.updateMessage(words);
    if (clockEl) setResearchClock(clockEl, j.startedAt, j.endedAt);
    const syn = synapse || chatState._researchSynapse;
    if (words && syn?.setWords) syn.setWords(words);
    if (synapse && j.progress && j.progress.phase) {
      synapse.setPhase(j.progress.phase, j.progress);
      if (typeof j.progress.round === 'number') synapse.setRound(j.progress.round);
      if (typeof j.progress.total_sources === 'number') synapse.setSourceCount(j.progress.total_sources);
    }
  };
  off = researchJobs.subscribe(apply);
  apply();
  return () => off();
}

export function onResearchProgress(ctx, json, _isBg) {
  if (_isBg) return;
  _researchingStreamIds.add(ctx.streamSessionId);
  var _rToggle = document.getElementById('research-toggle-btn');
  if (_rToggle) _rToggle.classList.add('research-running');
  if ('Notification' in window && Notification.permission === 'default') {
    Notification.requestPermission();
  }
  var _rSid = sessionModule && sessionModule.getCurrentSessionId();
  if (_rSid && sessionModule.markResearching) sessionModule.markResearching(_rSid);
  const rp = json.data || {};
  if (!chatState._researchTimerEl && ctx.spinner && ctx.spinner.element) {
    const known = researchJobs.job(ctx.streamSessionId);
    chatState._researchStartTime = rp.started_at ? Math.floor(rp.started_at) * 1000 : (known?.startedAt || 0);
    chatState._researchAvgDuration = rp.avg_duration || null;
    chatState._researchTimerEl = mountResearchClock(ctx.spinner.element.parentNode, ctx.spinner.element,
      { startedAt: chatState._researchStartTime || null, avg: chatState._researchAvgDuration });
    try {
      chatState._researchSynapse = createResearchSynapse(ctx.spinner.element.parentNode, {
        query: ctx.holder._researchQuery || rp.query || '',
        startedAt: chatState._researchStartTime || Date.now(),
      });
      if (chatState._researchSynapse.element && chatState._researchTimerEl) {
        ctx.spinner.element.parentNode.insertBefore(chatState._researchSynapse.element, chatState._researchTimerEl);
      }
    } catch (e) { console.warn('synapse init failed', e); }
    followResearch(ctx.streamSessionId, { spinner: ctx.spinner, clockEl: chatState._researchTimerEl });
  }
  if (chatState._researchSynapse) {
    chatState._researchSynapse.setPhase(rp.phase, rp);
    if (typeof rp.round === 'number') chatState._researchSynapse.setRound(rp.round);
    if (typeof rp.total_sources === 'number') chatState._researchSynapse.setSourceCount(rp.total_sources);
    if (rp.phase === 'error') chatState._researchSynapse.complete();
  }
  if (rp.phase === 'error' && ctx.spinner && ctx.spinner.element) {
    ctx.spinner.updateMessage(rp.message || 'Search error');
  }
}

export function onResearchSources(ctx, json, _isBg) {
  if (_isBg) {
    if (json.data && json.data.length > 0) {
      ctx._sourcesHtml = _buildSourcesBox(json.data, 'research');
      var bgE = _backgroundStreams.get(ctx.streamSessionId);
      if (bgE) bgE.sourcesHtml = ctx._sourcesHtml;
    }
    if (sessionModule && sessionModule.clearResearching) sessionModule.clearResearching(ctx.streamSessionId);
    return;
  }
  _clearResearchTimer();
  ctx.holder._researchSources = json.data;
  var _rSid2 = sessionModule && sessionModule.getCurrentSessionId();
  if (_rSid2 && sessionModule.clearResearching) sessionModule.clearResearching(_rSid2);
  if (json.data && json.data.length > 0) {
    ctx._sourcesData = json.data; ctx._sourcesType = 'research';
    ctx._sourcesHtml = _buildSourcesBox(json.data, 'research');
  }
}

export function onResearchFindings(ctx, json, _isBg) {
  if (_isBg) {
    var bgEf = _backgroundStreams.get(ctx.streamSessionId);
    if (bgEf) bgEf.findingsData = json.data;
    return;
  }
  if (json.data && json.data.length > 0) {
    ctx._findingsData = json.data;
  }
}

export function onResearchDone(ctx, json, _isBg) {
  _clearResearchTimer();
  if (!_isBg && document.hidden) {
    const _rd = json.data || {};
    _notifyResearchComplete(ctx.streamSessionId, ctx.holder._researchQuery || '',
      _rd.status === 'stopped' ? (_rd.stopped_reason || '') : undefined);
  }
  if (sessionModule && sessionModule.clearResearching) {
    sessionModule.clearResearching(ctx.streamSessionId);
  }
  _researchingStreamIds.delete(ctx.streamSessionId);
  setTimeout(async () => {
    // Don't yank user back if they navigated away; refresh the chat list.
    if (sessionModule.getCurrentSessionId && sessionModule.getCurrentSessionId() === ctx.streamSessionId) {
      await sessionModule.selectSession(ctx.streamSessionId);
    } else {
      await sessionModule.loadSessions();
    }
  }, 500);
  return;
}

export function onWebSources(ctx, json, _isBg) {
  if (_isBg) {
    if (json.data && json.data.length > 0) {
      ctx._sourcesHtml = _buildSourcesBox(json.data, 'web');
      var bgE2 = _backgroundStreams.get(ctx.streamSessionId);
      if (bgE2) bgE2.sourcesHtml = ctx._sourcesHtml;
    }
    return;
  }
  ctx.holder._webSources = json.data;
  if (json.data && json.data.length > 0) {
    ctx._sourcesData = json.data; ctx._sourcesType = 'web';
    ctx._sourcesHtml = _buildSourcesBox(json.data, 'web');
  }
}
