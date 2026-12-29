import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import * as api from './api.js';
import { S, nav } from './state.js';
import { CACHE_LABELS, scheduleTextFromAutomation, toolLabel } from './util.js';
import { undoToast } from '../data/trash.js';

const fail = (m) => { try { uiModule.showError(m); } catch (_) {} };

const _busy = new Set();
async function _once(key, fn) {
  if (_busy.has(key)) return;
  _busy.add(key);
  try { return await fn(); } finally { _busy.delete(key); }
}

export function runNow(id, force = false) {
  return _once(`run:${id}`, async () => {
    try {
      await api.runAutomation(id, force);
      uiModule.showToast(S.pauseAll?.paused
        ? 'Started — all automations are paused, but Run now still runs this one'
        : (force ? 'Started (not waiting for a free slot)' : 'Automation started'));
    } catch (e) {
      fail(e.message);
    }
    await nav.refresh({ soon: true });
  });
}

export function dryRun(id) {
  return _once(`run:${id}`, async () => {
    try {
      await api.dryRunAutomation(id);
      uiModule.showToast('Test started: reads only, nothing is changed or delivered');
    } catch (e) {
      fail(e.message);
    }
    await nav.refresh({ soon: true });
  });
}

export function rerun(automationId, runId, dryRun = false) {
  return _once(`run:${automationId}`, async () => {
    try {
      await api.rerunRun(runId, dryRun);
      uiModule.showToast(dryRun ? 'Test started with that input: nothing is changed or delivered'
        : 'Started again with that input');
    } catch (e) {
      fail(e.message);
    }
    await nav.refresh({ soon: true });
  });
}

export function stop(id) {
  return _once(`stop:${id}`, async () => {
    try { await api.stopAutomation(id); uiModule.showToast('Automation stopped'); } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

export function setPaused(id, paused) {
  return _once(`pause:${id}`, async () => {
    try {
      if (paused) await api.pauseAutomation(id); else await api.resumeAutomation(id);
      uiModule.showToast(paused ? 'Automation paused' : 'Automation resumed');
    } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

export async function remove(id) {
  return _once(`del:${id}`, async () => {
    try {
      const name = S.byId?.get?.(id)?.name;
      const out = await api.deleteAutomation(id);
      if (out?.undo) undoToast(name ? `Moved ${name} to the Trash` : 'Automation moved to the Trash', out.undo.source, out.undo.id, { onRestored: () => nav.refresh() });
      else uiModule.showToast('Automation deleted');
      if (S.detailId === id) nav.showList();
      await nav.refresh();
      return true;
    } catch (e) { fail(e.message); return false; }
  });
}

export async function revert(id) {
  const ok = await uiModule.styledConfirm('Revert this built-in automation to its default schedule and settings?', { confirmText: 'Revert' });
  if (!ok) return;
  try { await api.revertAutomation(id); uiModule.showToast('Reverted to default'); } catch (e) { fail(e.message); }
  await nav.refresh();
}

export function setCadence(id, cadence) {
  return _once(`cadence:${id}`, async () => {
    try { await api.setCadence(id, cadence); uiModule.showToast(cadence === 'daily' ? 'Runs every day now' : 'Runs every week now'); } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

export function cacheLabel(automationOrEntry) {
  return CACHE_LABELS[automationOrEntry?.action || ''] || '';
}

export async function clearCache(id, label = 'cache') {
  const ok = await uiModule.styledConfirm(`Clear cached ${label} for this automation?`, { confirmText: 'Clear' });
  if (!ok) return;
  try {
    const data = await api.clearAutomationCache(id);
    if (data && data.ok === false) throw new Error(data.error || 'Clear cache failed');
    const n = Object.values(data.cleared || {}).reduce((a, b) => a + Number(b || 0), 0) + Number(data.files || 0);
    uiModule.showToast(`Cleared ${label}${n ? ` (${n})` : ''}`);
  } catch (e) { fail(e.message); }
}

export const approving = new Map();

export function held(id, action, body) {
  return _once(`held:${id}`, async () => {
    try {
      const res = await api.heldCall(id, action, body);
      window.dispatchEvent(new Event('outis:needs-you-refresh'));
      if (action === 'approve-held' && res && res.run_id) {
        uiModule.showToast(body && body.remember ? 'Approved and remembered — answering your reply again' : 'Approved — answering your reply again');
      } else if (action === 'approve-held') {
        approving.set(id, Date.now());
        uiModule.showToast(body && body.remember ? 'Approved and remembered — re-running' : 'Approved — re-running');
      } else {
        uiModule.showToast('Dismissed');
      }
    } catch (e) { fail(e.message); }
    await nav.refresh({ soon: true });
  });
}

/** Dismiss the failure: cleared everywhere (Needs you, inbox alert, Needs attention, Activity New). */
export function dismissFailure(id) {
  return _once(`dismiss:${id}`, async () => {
    try {
      await api.dismissFailure(id);
      uiModule.showToast('Failure dismissed');
      window.dispatchEvent(new Event('outis:needs-you-refresh'));
    } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

/** Mute failure alerts until the next good run ('success'), for ``days`` ('until'), or 'off'. Runs still land in
 * history. */
export function muteAlerts(id, mode, days = 0) {
  return _once(`mute:${id}`, async () => {
    try {
      const body = mode === 'until' ? { mode, until: new Date(Date.now() + days * 86400000).toISOString() } : { mode };
      await api.muteAlerts(id, body);
      uiModule.showToast(mode === 'off' ? 'Failure alerts on again' : 'Failure alerts muted');
    } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

/** No repeats: forget the items the automation remembers reporting. */
export function forgetReported(id) {
  return _once(`forget:${id}`, async () => {
    try {
      const res = await api.forgetReported(id);
      uiModule.showToast(`Forgot ${res?.forgot || 0} reported item${res?.forgot === 1 ? '' : 's'}`);
    } catch (e) { fail(e.message); }
    await nav.refresh();
  });
}

/** "Deny and remember": drop held call, refuse same shape later. */
export async function denyRemember(automation) {
  const h = automation?.held_call;
  if (!h) return;
  const ok = await uiModule.styledConfirm(
    `Refuse calls like this on "${automation.name}" from now on? `
    + `Later runs get "you denied this for this automation" for any call matching: ${h.remember_as || h.tool}. `
    + 'You can remove this under Remembered approvals.',
    { title: 'Deny and remember', confirmText: 'Deny and remember' });
  if (!ok) return;
  await _once(`held:${automation.id}`, async () => {
    try {
      await api.heldCall(automation.id, 'deny-held', { remember: true });
      window.dispatchEvent(new Event('outis:needs-you-refresh'));
      uiModule.showToast('Denied and remembered');
    } catch (e) { fail(e.message); }
    await nav.refresh({ soon: true });
  });
}

/** Forget one remembered approval of an automation. */
export async function removeRule(automation, ruleId) {
  if (!automation || !ruleId) return;
  const rule = (automation.approval_rules || []).find(r => r.id === ruleId);
  const ok = await uiModule.styledConfirm(
    `Forget this remembered ${rule && rule.decision === 'deny' ? 'denial' : 'approval'}? Matching calls ask again.`
    + (rule ? ` (${rule.description})` : ''),
    { title: 'Remove remembered approval', confirmText: 'Remove' });
  if (!ok) return;
  try {
    await api.deleteApprovalRule(automation.id, ruleId);
    uiModule.showToast('Removed');
  } catch (e) { fail(e.message); }
  await nav.refresh({ soon: true });
}

/** "Always allow for this automation": add held tool, approve, re-run; asks first. */
export async function allowHeldTool(automation) {
  const tool = automation?.held_call?.tool;
  if (!tool) return;
  const name = toolLabel(tool);
  const ok = await uiModule.styledConfirm(
    `Always allow ${name} for "${automation.name}"? `
    + `It is added to this automation's tools, so later runs can use it without it counting as outside the automation. `
    + `The safety checks still apply: a call they flag (for example after the run read outside content) can still ask you. `
    + `This held call is approved once and the automation runs again now. You can remove the tool later by editing the automation.`,
    { title: 'Always allow for this automation', confirmText: 'Allow and re-run' });
  if (!ok) return;
  await _once(`held:${automation.id}`, async () => {
    try {
      await api.allowTool(automation.id, tool);
    } catch (e) { fail(e.message); return; }
    try {
      await api.heldCall(automation.id, 'approve-held', { via: 'allow_tool' });
      window.dispatchEvent(new Event('outis:needs-you-refresh'));
      approving.set(automation.id, Date.now());
      uiModule.showToast(`${name} allowed for this automation — re-running`);
    } catch (e) {
      uiModule.showToast(`${name} allowed for this automation`);
      fail(e.message);
    }
    await nav.refresh({ soon: true });
  });
}

/** "Duplicate": New automation form pre-filled from `automation`, unsaved. */
export function duplicate(automation) {
  const draft = {
    name: `Copy of ${automation.name || 'automation'}`.slice(0, 120),
    prompt: automation.prompt || '', automation_type: automation.automation_type || 'llm', action: automation.action || '',
    trigger_type: automation.trigger_type || 'schedule', trigger_event: automation.trigger_event || '',
    trigger_count: automation.trigger_count || 5, output_target: automation.output_target || 'inbox',
    model: automation.model || '', endpoint_url: automation.endpoint_url || '', character_id: automation.character_id || '',
    notifications_enabled: automation.notifications_enabled, use_memory: !!automation.use_memory, keep_runs: automation.keep_runs || 0,
    self_check: !!automation.self_check, output_checks: automation.output_checks || [], no_repeats: !!automation.no_repeats,
    task_filter: automation.task_filter || '',
    format: automation.format || '',
    gather_context: !!automation.gather_context, reply_note: automation.reply_note || '',
    since_viewed: !!automation.since_viewed,
    overnight: !!automation.overnight,
    needs_you: automation.needs_you !== false,
    tool_families: Array.isArray(automation.tool_families) ? automation.tool_families : null,
    tool_names: Array.isArray(automation.tool_names) ? automation.tool_names : null,
    outside_tools: automation.outside_tools || 'review', event_filter: automation.event_filter || null,
    trigger_window: automation.trigger_window || null, trigger_offset: automation.trigger_offset ?? null,
    trigger_expect: automation.trigger_expect || null,
    trigger_folder: automation.trigger_folder || null,
    research_spec: automation.research_spec || null,
    save_to: automation.save_to || null,
    category: automation.category || null, tags: Array.isArray(automation.tags) ? automation.tags.slice() : [],
    schedule_text: scheduleTextFromAutomation(automation, automation.timezone || S.zone) || 'daily 09:00',
  };
  nav.showForm(draft, { from: 'list' });
}

export async function copyText(text, label = 'Copied') {
  try { await uiModule.copyToClipboard(String(text || '')); } catch (_) { fail('Copy failed'); return; }
  if (label !== 'Copied') uiModule.showToast(label);
}

function _snippet(text) {
  return String(text || '')
    .replace(/<think>[\s\S]*?<\/think>/gi, ' ')
    .replace(/[`*_#>|[\]()~-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 48)
    .toLowerCase();
}

/** After the chat opened, scroll to the message holding this run's output. */
function _scrollToRun(result) {
  const want = _snippet(result);
  if (want.length < 12) return;
  let tries = 0;
  const look = () => {
    const msgs = [...document.querySelectorAll('#chat-history .msg-ai')];
    const hit = msgs.reverse().find(m => _snippet(m.textContent).includes(want.slice(0, 32))
      || _snippet(m.textContent.slice(0, 400)).includes(want.slice(0, 24)));
    if (hit) { hit.scrollIntoView({ block: 'start' }); return; }
    if (++tries < 15) setTimeout(look, 200);
  };
  setTimeout(look, 300);
}

/**
* Open automation's own chat ("[Automation] <name>"), scroll to `run` if given.
* No chat written yet: says so. `close`: what to close first (default the Automations window).
*/
export async function openInChat(automation, run = null, { close = nav.closePanel } = {}) {
  const sid = automation?.session_id || run?.session_id || '';
  if (!sid) {
    fail('This automation has no chat yet — it gets one on its first run.');
    return;
  }
  try {
    await api.request(`/api/history/${encodeURIComponent(sid)}?limit=1`, { fallback: 'Could not open the automation chat' });
  } catch (e) {
    fail(e.status === 404 ? 'The automation\'s chat was deleted; the next run makes a new one.' : `Open in chat failed: ${e.message}`);
    return;
  }
  close?.();
  try {
    const sm = window.sessionModule;
    if (sm?.loadSessions) await sm.loadSessions();
    if (sm?.selectSession) await sm.selectSession(sid);
    if (run?.result) _scrollToRun(run.result);
  } catch (e) {
    fail(`Open in chat failed: ${e.message || e}`);
  }
}

/** Adjust: open the automation's chat to talk it through and change it (src/automations/adjust.py). From a run
 * (`run`) the chat gets a line naming that run. `close` as openInChat. */
export async function adjust(automation, run = null, { close = nav.closePanel } = {}) {
  if (!automation?.id) return;
  let sid = '';
  try {
    sid = (await api.adjustAutomation(automation.id, run?.id || '')).session_id || '';
  } catch (e) {
    fail(e.message);
    return;
  }
  if (!sid) return;
  close?.();
  try {
    const sm = window.sessionModule;
    if (sm?.loadSessions) await sm.loadSessions();
    if (sm?.selectSession) await sm.selectSession(sid);
  } catch (e) {
    fail(`Adjust failed: ${e.message || e}`);
  }
}

/** Harvest source refs Activity can open. */
export function canOpenRef(ref) {
  return /^(chat|doc|note|research|email):./.test(String(ref || ''));
}

/** Open harvest change source `ref`: chat:<id>, doc:<id>, note:<path>, research:<id>, email:<Message-ID>. `close`
 * as openInChat. */
export async function openSourceRef(ref, { close = nav.closePanel } = {}) {
  const raw = String(ref || '');
  const cut = raw.indexOf(':');
  const kind = raw.slice(0, cut);
  const id = raw.slice(cut + 1);
  if (!canOpenRef(raw)) return;
  close?.();
  try {
    if (kind === 'chat') {
      const mod = await import('../chat/sessions.js');
      await (mod.selectSession || mod.default?.selectSession)?.(id, { showLoading: true });
    } else if (kind === 'doc') {
      if (!window.libraryModule?.openDocument?.(id)) {
        const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('document'));
        await (mod.loadDocument || mod.default?.loadDocument)?.(id);
      }
    } else if (kind === 'note') {
      const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('library'));
      await (mod.openPage || mod.default?.openPage)?.(id);
    } else if (kind === 'research') {
      const mod = await import('../research/panel.js?v=20261027b9');
      (mod.openProject || mod.default?.openProject)?.(id);
    } else if (kind === 'email') {
      const hit = await api.locateEmail(raw);
      const mod = await import('../ui/boot/lazyModules.js').then(L => L.loaded('email'));
      await mod.openEmailFromTool({ account: hit.account_id, folder: hit.folder, uid: hit.uid });
    }
  } catch (e) {
    fail(`Could not open it: ${e.message || e}`);
  }
}
