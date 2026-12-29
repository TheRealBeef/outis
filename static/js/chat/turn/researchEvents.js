import * as researchJobs from '../../research/jobs.js?v=20261027b9';
import ticker from '../../ui/widgets/ticker.js';
import { chatState } from '../chatState.js';
import { _buildSourcesBox } from './support.js';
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
