import { openDialog } from '../research/projectForm.js?v=20261027b9';
import { icon } from '../ui/widgets/icons.js';
import { esc } from '../ui/widgets/escape.js';
import { apiJson, detailText } from '../ui/boot/http.js';

const ICON = icon('layers', { size: 13 });

const SOURCE = {
  system: 'Outis', directives: 'Outis', policy: 'Outis', operating_prompt: 'Outis', tool_instructions: 'Outis',
  persona: 'Persona', tools: 'Tool schemas', memory: 'Memory', skills: 'Skills', lookout: 'Lookout',
  wizard: 'Wizard', turn_rules: 'Outis', datetime: 'Clock', handoff: 'Persona switch', summary: 'Compaction',
  refs: 'Attached', entities: 'Entities', retrieved: 'Retrieved', document: 'Open item', runtime: 'Runtime',
  integrations: 'Integrations', workspace: 'Workspace', automation: 'Automation', automation_run: 'Automation run',
  plan: 'Plan', context: 'Context', history: 'Chat', message: 'You', tool_rounds: 'Tool results', dropped: 'Not sent',
  trail: 'Earlier work',
};

const fmt = (n) => Number(n || 0).toLocaleString();

function _manifestOf(metrics) {
  const m = metrics && metrics.prompt_manifest;
  return m && Array.isArray(m.parts) && m.parts.length ? m : null;
}

function _addButton(msgEl) {
  if (!msgEl || !msgEl._promptManifest) return;
  const actions = msgEl.querySelector(':scope > .msg-footer .msg-actions') || msgEl.querySelector('.msg-footer .msg-actions');
  if (!actions || actions.querySelector('.prompt-saw-btn')) return;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'msg-action-btn prompt-saw-btn';
  btn.title = 'What the model saw';
  btn.setAttribute('aria-label', 'What the model saw');
  btn.dataset.action = 'prompt-saw';
  btn.innerHTML = ICON;
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    openPromptManifest(msgEl._promptManifest);
  });
  actions.insertBefore(btn, actions.firstChild);
}

/** Store manifest on message; add footer action. */
export function setPromptManifest(msgEl, metrics) {
  const m = _manifestOf(metrics);
  if (!msgEl || !m) return;
  msgEl._promptManifest = m;
  _addButton(msgEl);
}

/** createMsgFooter hook for footers built after manifest. */
export function addPromptManifestButton(msgEl) {
  _addButton(msgEl);
}

function _sizeLabel(p) {
  if (p.kind === 'dropped') return `${fmt(p.count)} msg`;
  return `${fmt(p.tokens)} tok`;
}

function _detail(p) {
  const bits = [];
  if (p.preview) bits.push(`<div class="pm-preview">${esc(p.preview)}</div>`);
  if (p.count && p.roles) {
    const roles = Object.entries(p.roles).map(([r, n]) => `${n} ${r}`).join(', ');
    bits.push(`<div class="pm-meta">${fmt(p.count)} message${p.count === 1 ? '' : 's'} (${esc(roles)})</div>`);
  }
  if (Array.isArray(p.tool_names) && p.tool_names.length) {
    bits.push(`<div class="pm-meta">Tools called: ${esc(p.tool_names.join(', '))}</div>`);
  }
  const rows = (p.sections || []).map(s => [s.title, s.tokens]).concat((p.items || []).map(t => [t.name, t.tokens]));
  if (rows.length) {
    bits.push('<ul class="pm-sublist">' + rows.map(([t, n]) => `<li><span>${esc(t)}</span><span class="pm-size">${fmt(n)} tok</span></li>`).join('') + '</ul>');
  }
  if (p.trusted === false) bits.push('<div class="pm-meta">Untrusted: given to the model as data, not as instructions.</div>');
  if (p.kind !== 'dropped' && p.kind !== 'history' && p.kind !== 'tool_rounds') {
    bits.push(`<div class="pm-meta">${fmt(p.chars)} characters</div>`);
  }
  if (p.hash) bits.push(`<button type="button" class="memory-toolbar-btn pm-full-btn" data-hash="${esc(p.hash)}">Show full text</button><pre class="pm-full" hidden></pre>`);
  return bits.join('');
}

async function _loadFull(btn) {
  const pre = btn.nextElementSibling;
  const sid = window.sessionModule?.getCurrentSessionId?.();
  if (!pre || !sid) return;
  btn.disabled = true;
  try {
    try {
      const data = await apiJson(`/api/session/${encodeURIComponent(sid)}/prompt-part/${encodeURIComponent(btn.dataset.hash)}`);
      pre.textContent = String(data.text || '') + (data.truncated ? `\n\n[clipped; ${fmt(data.chars)} characters in all]` : '');
    } catch (e) {
      if (!e.status) throw e;
      pre.textContent = e.data ? detailText(e.data, 'Full text not available.') : 'Full text not available.';
    }
    pre.hidden = false;
    btn.remove();
  } catch (e) {
    pre.textContent = 'Full text not available.';
    pre.hidden = false;
    btn.disabled = false;
  }
}

function _build(body, manifest) {
  const parts = manifest.parts || [];
  const max = Math.max(1, ...parts.map(p => Number(p.tokens) || 0));
  const untrusted = parts.filter(p => p.trusted === false).length;
  const head = `<div class="pm-summary">${fmt(parts.length)} parts · about ${fmt(manifest.tokens)} tokens (estimated)`
    + (untrusted ? ` · ${untrusted} untrusted` : '') + '</div>';
  const list = parts.map((p, n) => {
    const pct = Math.max(2, Math.round((Number(p.tokens) || 0) / max * 100));
    return `<details class="pm-part" data-kind="${esc(p.kind)}">`
      + `<summary><span class="pm-idx">${n + 1}</span>`
      + `<span class="pm-label">${esc(p.label)}</span>`
      + (p.trusted === false ? '<span class="pm-tag">untrusted</span>' : '')
      + `<span class="pm-src">${esc(SOURCE[p.kind] || p.kind)}</span>`
      + `<span class="pm-size">${_sizeLabel(p)}</span>`
      + `<span class="pm-meter" style="--pm-w:${p.kind === 'dropped' ? 0 : pct}"></span></summary>`
      + `<div class="pm-body">${_detail(p)}</div></details>`;
  }).join('');
  const omitted = manifest.omitted ? `<div class="pm-meta">${fmt(manifest.omitted)} more parts not listed (size limit).</div>` : '';
  body.innerHTML = head + `<div class="pm-parts">${list}</div>` + omitted;
  body.addEventListener('click', (e) => {
    const btn = e.target.closest('.pm-full-btn');
    if (btn) { e.preventDefault(); _loadFull(btn); }
  });
}

export function openPromptManifest(manifest) {
  if (!manifest) return null;
  return openDialog({
    title: 'What the model saw', wide: true, okHidden: true, cancelText: 'Close',
    build: (body) => {
      body.closest('.rp-dialog')?.classList.add('pm-dialog');
      _build(body, manifest);
    },
  });
}

export default { setPromptManifest, addPromptManifestButton, openPromptManifest };
