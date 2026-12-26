/** Reconcile server-delivered background replies without resetting chat DOM. */
import { createWhirlpool } from '../ui/widgets/spinner.js';
import { subscribe as liveSubscribe, connected as liveConnected, touches } from '../ui/live.js';
import { icon, CONCEPT } from '../ui/widgets/icons.js';
import ticker from '../ui/widgets/ticker.js';
import { BACKSTOP_MS } from '../ui/widgets/statusChip.js';
import * as researchJobs from '../research/jobs.js?v=20261027b9';

const CHECK_MS = 3000;
const IDLE_MS = 60000;
const IDLE_NO_FEED_MS = 15000;

const researchSpinners = new WeakMap();
function stopResearchSpinner(node) {
  researchSpinners.get(node)?.destroy();
  researchSpinners.delete(node);
  node.querySelector('[data-research-spinner]')?.replaceChildren();
}

export function deliveryMessages(jobs, existingIds) {
  const seen = new Set(existingIds);
  return jobs.flatMap(job => {
    const message = job.status === 'delivered' && job.message;
    const id = message?.metadata?._db_id;
    if (!id || seen.has(id)) return [];
    seen.add(id);
    return [message];
  });
}

/** Store run of a listed job (server phase words + clock), else null. */
function _live(job) { return researchJobs.job(job.id); }

/** Clock of a card: server start / end (ms); end null while it runs. */
export function researchClock(job, live = null) {
  const sec = (v) => (Number(v) > 0 ? Math.floor(Number(v)) * 1000 : null);
  const startedAt = live?.startedAt || sec(job.started_at);
  const ended = live ? live.endedAt : sec(job.ended_at);
  return { startedAt, endedAt: ended || null };
}

export function researchCardState(job, live = null) {
  if (job.outcome === 'error') return { tone: 'error', label: 'Research failed', detail: 'Open research for details.' };
  if (job.outcome === 'no_sources') return { tone: 'error', label: 'No sources found', detail: 'This run did not return source-backed findings.' };
  if (job.outcome === 'stopped' && (job.status === 'delivered' || job.status === 'ready')) {
    const why = job.stopped_reason ? `Stopped early: ${job.stopped_reason}` : 'Stopped early';
    return { tone: job.status === 'delivered' ? 'done' : 'running', label: 'Research stopped early',
      detail: `${why} · ${job.status === 'delivered' ? 'See the partial update in chat.' : 'Preparing chat update.'}` };
  }
  if (job.status === 'delivered') return { tone: 'done', label: 'Research finished', detail: `${job.source_count ?? '—'} sources · See the update in chat.` };
  if (job.status === 'ready') return { tone: 'running', label: 'Preparing chat update', detail: 'The report is ready. You can keep chatting.' };
  const label = live?.phaseLabel || job.phase_label || 'Starting research';
  const facts = live ? live.facts : (job.facts || '');
  return { tone: 'running', label, detail: [facts, 'You can keep chatting.'].filter(Boolean).join(' · ') };
}

export function renderResearchCards(box, jobs) {
  const visible = jobs.filter(j => j.tool === 'research' && /^[A-Za-z0-9_-]+$/.test(j.id) && j.status !== 'discarded');
  let region = box.querySelector('[data-background-tools-status]');
  if (!visible.length) {
    if (region) for (const card of region.children) stopResearchSpinner(card);
    region?.remove(); return;
  }
  if (!region) {
    region = document.createElement('section');
    region.dataset.backgroundToolsStatus = '';
    region.className = 'background-tools-status agent-thread has-top';
    region.setAttribute('aria-label', 'Chat research');
    box.append(region);
  }
  region.classList.toggle('streaming', visible.some(job => researchCardState(job).tone === 'running'));

  const origin = [...visible].reverse().map(job => {
    const href = `#research-${job.id}`;
    return [...box.querySelectorAll('.msg-ai')]
      .find(message => [...message.querySelectorAll('a[href]')].some(candidate => candidate.getAttribute('href') === href));
  }).find(Boolean);
  if (origin) origin.insertAdjacentElement('afterend', region);

  const keep = new Set(visible.map(job => job.id));
  for (const card of Array.from(region.children)) if (!keep.has(card.dataset.jobId)) {
    stopResearchSpinner(card);
    card.remove();
  }
  for (const job of visible) {
    let card = Array.from(region.children).find(node => node.dataset.jobId === job.id);
    if (!card) {
      card = document.createElement('article');
      card.dataset.jobId = job.id;
      card.innerHTML = '<div class="agent-thread-dot" aria-hidden="true"></div><button type="button" class="agent-thread-header" aria-expanded="false"><span class="agent-thread-icon" aria-hidden="true"></span><span class="agent-thread-tool">Research</span><span class="agent-thread-status chat-research-background">BG task <span data-research-spinner aria-hidden="true"></span></span><span class="agent-thread-status" data-stage role="status"></span><span class="agent-thread-status" data-research-clock></span><span class="agent-thread-chevron" aria-hidden="true"></span></button><div class="agent-thread-content"><div class="research-job-query"></div><div class="chat-research-detail"></div><a class="chat-research-open">Open research</a></div>';
      const header = card.querySelector('.agent-thread-header');
      const content = card.querySelector('.agent-thread-content');
      content.id = `chat-research-details-${job.id}`;
      header.setAttribute('aria-controls', content.id);
      header.addEventListener('click', event => {
        event.stopPropagation();
        header.setAttribute('aria-expanded', String(card.classList.toggle('open')));
      });
      region.append(card);
    }
    const live = _live(job);
    const state = researchCardState(job, live);
    card.className = `agent-thread-node chat-research-card ${state.tone}${card.classList.contains('open') ? ' open' : ''}`;
    const setText = (selector, text) => {
      const node = card.querySelector(selector);
      if (node.textContent !== text) node.textContent = text;
    };
    setText('.research-job-query', job.query || 'Research');
    setText('[data-stage]', state.label);
    const mark = state.tone === 'error' ? CONCEPT.failed : state.tone === 'done' ? CONCEPT.done : 'dot';
    const markEl = card.querySelector('.agent-thread-icon');
    if (markEl && markEl.dataset.icon !== mark) { markEl.dataset.icon = mark; markEl.innerHTML = icon(mark, { size: 12 }); }
    setText('.chat-research-detail', state.detail);
    if (state.tone === 'running' && !researchSpinners.has(card)) {
      const spinner = createWhirlpool(16);
      card.querySelector('[data-research-spinner]').append(spinner.element);
      researchSpinners.set(card, spinner);
    } else if (state.tone !== 'running') stopResearchSpinner(card);
    card.querySelector('a').href = `#research-${job.id}`;
    const clockEl = card.querySelector('[data-research-clock]');
    const clock = researchClock(job, live);
    if (clockEl && clock.startedAt) {
      clockEl.dataset.since = String(Math.round(clock.startedAt));
      if (clock.endedAt) clockEl.dataset.until = String(Math.round(clock.endedAt));
      else delete clockEl.dataset.until;
      ticker.add(clockEl);
    } else if (clockEl) { ticker.remove(clockEl); clockEl.textContent = ''; }
  }
}

export function startBackgroundToolJobs({ getSessionId, addMessage, base = '' }) {
  let inFlight = false;
  let dirty = true;
  let fetchedSid = null;
  let fetchedAt = 0;
  let lastJobs = [];
  const busy = () => Boolean(document.querySelector('#chat-history .msg-ai.streaming'));
  const pending = (jobs) => jobs.some(j => j.status === 'running' || j.status === 'ready' || (j.status !== 'delivered' && j.message));
  const tick = async () => {
    const sid = getSessionId();
    if (inFlight || !sid || document.hidden || window.__outisSessionReadyId !== sid) return;
    const waitMs = pending(lastJobs) ? BACKSTOP_MS : (liveConnected() ? IDLE_MS : IDLE_NO_FEED_MS);
    if (!dirty && fetchedSid === sid && Date.now() - fetchedAt < waitMs) return;
    inFlight = true;
    dirty = false;
    try {
      const response = await fetch(`${base}/api/research/chat-jobs/${encodeURIComponent(sid)}`, { credentials: 'same-origin' });
      if (!response.ok) return;
      const { jobs = [] } = await response.json();
      fetchedSid = sid;
      fetchedAt = Date.now();
      if (getSessionId() !== sid || window.__outisSessionReadyId !== sid) return;
      lastJobs = jobs;
      window.dispatchEvent(new CustomEvent('outis:bg-tool-jobs', { detail: { sid, jobs } }));
      const box = document.querySelector('#chat-history');
      if (!box) return;
      renderResearchCards(box, jobs);
      if (busy()) { dirty = true; return; }
      const ids = Array.from(box.querySelectorAll('[data-db-id]'), node => node.dataset.dbId);
      for (const message of deliveryMessages(jobs, ids)) {
        addMessage(message.role, message.content, message.metadata?.model, message.metadata);
      }
    } catch { /* fetch errors never disrupt chat */ }
    finally { inFlight = false; }
  };
  const timer = setInterval(tick, CHECK_MS);
  const nudge = () => { dirty = true; void tick(); };
  const onVisible = () => { if (!document.hidden) nudge(); };
  document.addEventListener('visibilitychange', onVisible);
  const offStore = researchJobs.subscribe(() => {
    const sid = getSessionId();
    if (!sid || fetchedSid !== sid) return;
    const box = document.querySelector('#chat-history');
    if (box && lastJobs.length) renderResearchCards(box, lastJobs);
    const live = new Set(researchJobs.forChat(sid).filter(researchJobs.isLive).map(j => j.id));
    if (lastJobs.some(j => j.status === 'running' && !live.has(j.id) && researchJobs.job(j.id))) nudge();
  });
  const offStatus = liveSubscribe('status', (p) => {
    const sid = getSessionId();
    const rows = Array.isArray(p.what) && p.what.includes('background_tool_jobs');
    if (p.resync || (rows && sid && touches(p, sid))) nudge();
  });
  const offResearch = liveSubscribe('research', (p) => {
    if (p.resync || (Array.isArray(p.what) && p.what.includes('started'))) nudge();
  });
  void tick();
  return () => {
    clearInterval(timer); offStore(); offStatus(); offResearch();
    document.removeEventListener('visibilitychange', onVisible);
  };
}
