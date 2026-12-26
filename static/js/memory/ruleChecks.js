import uiModule from '../ui/widgets/ui.js?v=20261027b9';
import { apiJson } from '../ui/boot/http.js';
import { btn } from '../ui/widgets/dom.js';
import { emptyHtml, errorHtml, loadingHtml } from '../ui/widgets/panelStates.js';

const BASE = () => `${window.location.origin}/api/memory/rule-checks`;
const FORM_LABEL = { check: 'Checked', llm_check: 'Reviewed', guidance: 'Guidance', inactive: 'Inactive', pending: 'Not compiled' };

export async function fetchRuleChecks() {
  const out = await apiJson(BASE(), { method: 'GET' });
  return Array.isArray(out?.rules) ? out.rules : [];
}

function _actBtn(label, title, onClick) {
  const b = btn(label, 'memory-toolbar-btn', async () => {
    b.disabled = true;
    try { await onClick(); } finally { if (b.isConnected) b.disabled = false; }
  }, { title });
  return b;
}

async function _act(action, key) {
  const out = await apiJson(`${BASE()}/${action}`, { body: { key } });
  return out?.rule || null;
}

function _openRule(rule) {
  if (rule?.path) window.libraryModule?.openPage?.(rule.path);
}

export function ruleCheckLine(rule, { onChange = null, withText = false, edit = true } = {}) {
  const row = document.createElement('div');
  row.className = 'rule-check-line';
  row.dataset.ruleKey = rule.key || '';
  row.dataset.form = rule.form || 'pending';
  if (withText) {
    const text = document.createElement('div');
    text.className = 'memory-review-text rule-check-text';
    text.textContent = rule.text || '';
    row.appendChild(text);
  }
  const words = document.createElement('div');
  words.className = 'memory-review-text rule-check-words';
  if (rule.form !== 'check' && rule.form !== 'llm_check') words.style.opacity = '0.75';
  words.textContent = rule.words || FORM_LABEL[rule.form] || '';
  if (rule.error && rule.by !== 'user') words.title = rule.error;
  row.appendChild(words);
  const acts = document.createElement('div');
  acts.className = 'memory-review-actions rule-check-actions';
  const done = (v) => { if (v) { onChange?.(v); uiModule.showToast?.(v.words || 'Updated'); } };
  acts.appendChild(_actBtn('Recompile', 'Turn this rule into a check again (model call)', async () => {
    try { done(await _act('recompile', rule.key)); } catch (e) { uiModule.showToast?.(`Could not recompile: ${e.message || e}`); }
  }));
  if (rule.form !== 'guidance' || rule.by !== 'user') {
    acts.appendChild(_actBtn('Make guidance only', 'Keep the rule as text for the agent; no check before calls', async () => {
      try { done(await _act('guidance', rule.key)); } catch (e) { uiModule.showToast?.(`Could not change: ${e.message || e}`); }
    }));
  }
  if (edit) acts.appendChild(_actBtn('Edit', 'Open the page that holds this rule', async () => _openRule(rule)));
  row.appendChild(acts);
  return row;
}

export async function mountRuleChecks(host, { path = '', title = 'Rule checks' } = {}) {
  if (!host) return null;
  let box = host.querySelector(':scope > .rule-checks-box');
  if (!box) {
    box = document.createElement('div');
    box.className = 'memory-review-box rule-checks-box';
    host.appendChild(box);
  }
  box.innerHTML = loadingHtml('Loading rule checks…');
  let rules;
  try {
    rules = await fetchRuleChecks();
  } catch (e) {
    box.innerHTML = errorHtml({ text: `Rule checks unavailable: ${e.message || e}`, compact: true });
    return box;
  }
  if (path) rules = rules.filter(r => String(r.path || '').toLowerCase() === String(path).toLowerCase());
  box.replaceChildren();
  const head = document.createElement('div');
  head.className = 'memory-review-head';
  const t = document.createElement('span');
  t.className = 'memory-review-title';
  const checked = rules.filter(r => r.form === 'check' || r.form === 'llm_check').length;
  t.textContent = `${title} (${checked} of ${rules.length} checked)`;
  head.appendChild(t);
  box.appendChild(head);
  if (!rules.length) {
    box.insertAdjacentHTML('beforeend', emptyHtml({ text: 'No rules yet. Rules about tool calls become checks when you save them.' }));
    return box;
  }
  for (const rule of rules) {
    const holder = document.createElement('div');
    holder.className = 'memory-review-row';
    const render = (r) => holder.replaceChildren(ruleCheckLine(r, { withText: true, onChange: render }));
    render(rule);
    box.appendChild(holder);
  }
  return box;
}
