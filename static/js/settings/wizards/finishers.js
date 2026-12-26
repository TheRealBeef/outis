import { startChatWizard } from './chatWizard.js';
import { errorText } from '../../ui/widgets/panelStates.js';
import { apiJson } from '../../ui/boot/http.js';
import { getEmailPresets } from '../../ui/boot/appConfig.js';
import { clamp } from '../../ui/widgets/placement.js';
import { lazyOpen } from '../../ui/boot/lazyOpen.js';

const _s = (v) => (v == null ? '' : Array.isArray(v) ? v.join(', ') : String(v)).trim();

/** Fill `{id}` in kickoff template with readable answers ('-' if empty). */
export function fillKickoff(template, answers) {
  return String(template || '').replace(/\{([a-z][a-z0-9_]*)\}/g, (_m, id) => _s((answers || {})[id]) || '-');
}

function _openSettings(tab) {
  return import('../index.js?v=20261027b9').then((m) => {
    const open = m.open || (m.default && m.default.open);
    if (open) open(tab);
  }).catch(() => {});
}

/** Error shown with buttons. */
function _actionError(message, actions) {
  const err = new Error(message);
  err.actions = actions;
  return err;
}

/** Failed after `saved` made: say so, offer removal. */
function _partialError(message, saved, remove) {
  const err = _actionError(`${message} Saved so far: ${saved}.`, [{
    label: 'Remove what was saved',
    run: async () => { await remove(); return { title: 'Removed', message: `Removed ${saved}; nothing is left over.` }; },
  }]);
  err.partial = true;
  return err;
}

function _optionValue(def, questionId, label) {
  for (const step of (def && def.steps) || []) {
    const q = (step.questions || []).find(x => x.id === questionId);
    const opt = q && (q.options || []).find(o => o.label === label);
    if (opt) return opt.value !== undefined ? opt.value : opt.label;
  }
  return null;
}

const MODEL_HOST_ROLE_IDS = {
  Main: 'main', Utility: 'utility', Lookout: 'lookout', 'Approval reviewer': 'reviewer', 'Automations & jobs': 'task',
  Vision: 'vision', Research: 'research', Teacher: 'teacher', Image: 'image', Embeddings: 'embeddings',
};
const MODEL_HOST_RUNTIMES = {
  Detect: 'auto', NInfer: 'ninfer', 'LM Studio': 'lmstudio', 'llama.cpp': 'llamacpp', Ollama: 'ollama', vLLM: 'vllm',
  'OpenAI-compatible': 'openai',
};
export const CLOUD_API_PROVIDERS = {
  OpenAI: 'https://api.openai.com/v1',
  Anthropic: 'https://api.anthropic.com',
  DeepSeek: 'https://api.deepseek.com/v1',
  OpenRouter: 'https://openrouter.ai/api/v1',
  Groq: 'https://api.groq.com/openai/v1',
  'Google Gemini': 'https://generativelanguage.googleapis.com/v1beta/openai',
  'xAI Grok': 'https://api.x.ai/v1',
  Mistral: 'https://api.mistral.ai/v1',
  'Together AI': 'https://api.together.xyz/v1',
  'Ollama Cloud': 'https://ollama.com/api',
  NVIDIA: 'https://integrate.api.nvidia.com/v1',
};

async function _form(method, url, fields) {
  const fd = new FormData();
  Object.entries(fields).forEach(([k, v]) => { if (v != null && v !== '') fd.append(k, String(v)); });
  return apiJson(url, { method, form: fd });
}

async function _deleteEndpoint(id) {
  try {
    await apiJson(`/api/model-endpoints/${encodeURIComponent(id)}`, { method: 'DELETE', fallback: 'Not removed' });
  } catch (e) {
    if (e.status !== 404) throw e;
  }
}

/** Point picked roles at new host's model; returns {done, failed}. */
async function _assignRoles(a, epId, models) {
  const roles = (Array.isArray(a.roles) ? a.roles : [a.roles]).map(_s).filter(Boolean);
  const list = (Array.isArray(models) ? models : []).map((m) => (typeof m === 'string' ? { id: m } : m)).filter((m) => m && m.id);
  const isEmbed = (m) => /embed/i.test(m.type || m.id || '');
  const pick = (embed) => {
    const want = _s(a.model);
    if (want) return want;
    const pool = list.filter(m => isEmbed(m) === embed);
    return (pool.find(m => m.loaded) || pool[0] || list[0] || {}).id || '';
  };
  const done = [];
  const failed = [];
  for (const label of roles) {
    const role = MODEL_HOST_ROLE_IDS[label] || label.toLowerCase();
    const model = pick(role === 'embeddings');
    if (!model) { failed.push(label); continue; }
    try {
      await apiJson('/api/model-hosts/roles', { body: { role, endpoint_id: epId, model } });
      done.push(label);
    } catch (_) { failed.push(label); }
  }
  return { done, failed };
}

async function _hostDone(_a, ep, name, done, failed, extra) {
  let message = `"${name}" is added.${extra}`;
  if (done.length) message += ` Roles: ${done.join(', ')}.`;
  if (!done.includes('Main') && !failed.includes('Main')) {
    try {
      const main = ((await apiJson('/api/model-hosts/roles')).roles || {}).main || {};
      const cfg = main.configured || {};
      if (cfg.endpoint_id === ep.id) message += ` Main was set to it automatically${cfg.model ? ` (${cfg.model})` : ''}.`;
    } catch (_) {}
  }
  if (failed.length) message += ` Not set: ${failed.join(', ')} (pick them in Settings > Roles).`;
  if (done.includes('Embeddings')) {
    try { await apiJson('/api/reindex', { body: { reason: 'embeddings' } }); message += ' Re-indexing started.'; } catch (_) {}
  }
  try { window.dispatchEvent(new CustomEvent('ge:model-endpoints-updated', { detail: {} })); } catch (_) {}
  const tab = done.length ? 'roles' : 'hosts';
  return {
    title: 'Host added', message,
    afterLabel: done.length ? 'Open Roles' : 'Open Hosts',
    after: () => _openSettings(tab),
  };
}

function _serverAnswers(a) {
  return {
    runtime: MODEL_HOST_RUNTIMES[_s(a.runtime)] || 'auto',
    wake: _s(a.wake_proxy).toLowerCase() === 'yes' || a.wake_proxy === true,
    token: _s(a.token),
    tokenEnv: _s(a.token_env),
  };
}

/** POST /api/model-hosts/test for wizard answers; returns status. */
async function _serverTest(a) {
  const { runtime, wake, token, tokenEnv } = _serverAnswers(a);
  const test = await apiJson('/api/model-hosts/test', { body: {
    base_url: _s(a.url), api_key: token, api_key_env: tokenEnv, runtime, wake_proxy: wake, name: _s(a.name),
  } });
  return test.status || {};
}

function _cloudUrl(a) {
  const provider = _s(a.provider);
  return provider.startsWith('Other') ? _s(a.api_url) : CLOUD_API_PROVIDERS[provider];
}

/** Model ids host offers now; [] if no answer. */
async function _hostModelIds(a) {
  let models = [];
  if (_s(a.host_kind) === 'Cloud API') {
    const url = _cloudUrl(a);
    if (!url) return [];
    const test = await _form('POST', '/api/model-endpoints/test', {
      base_url: url, api_key: _s(a.api_key), endpoint_kind: 'api', model_refresh_timeout: '30',
    });
    models = test.online ? (test.models || []) : [];
  } else {
    if (!_s(a.url)) return [];
    const st = await _serverTest(a);
    models = st.state === 'down' || st.state === 'error' ? [] : (st.models || []);
  }
  const ids = models.map((m) => (typeof m === 'string' ? m : m && m.id)).filter(Boolean);
  return [...new Set(ids)];
}

export const STEP_PREPARERS = {
  host_models: {
    key: (a) => JSON.stringify([_s(a.host_kind), _s(a.url), _s(a.runtime), _s(a.wake_proxy), _s(a.token_env),
      !!_s(a.token), _s(a.provider), _s(a.api_url), !!_s(a.api_key)]),
    async load(step, a) {
      const ids = await _hostModelIds(a);
      if (!ids.length) return step.questions;
      if (_s(a.model) && !ids.includes(_s(a.model))) delete a.model;
      return (step.questions || []).map((q) => (q.id !== 'model' ? q : {
        ...q, kind: 'dropdown', placeholder: 'Loaded or first model',
        question: `Model for these roles (${ids.length} found)`,
        options: ids.map((id) => ({ label: id })),
      }));
    },
  },
};

export const FINISHERS = {
  async chat(def, answers) {
    const text = fillKickoff(def.finish?.kickoff || '', answers);
    const ok = await startChatWizard(def.id, { text, answers });
    if (!ok) throw new Error('The chat could not be started.');
    return { message: '' };
  },

  async automation_chat(def, answers) {
    const ok = await startChatWizard('automation', { text: fillKickoff(def.finish?.kickoff || '', answers) });
    if (!ok) throw new Error('The chat could not be started.');
    return { message: '' };
  },

  async persona(_def, a) {
    const tone = _s(a.tone);
    const extra = _s(a.instructions);
    const instructions = [tone ? `Tone: ${tone.toLowerCase()}.` : '', extra].filter(Boolean).join('\n');
    const out = await apiJson('/api/personas', { body: {
      name: _s(a.name), description: _s(a.description), intro: _s(a.intro), instructions,
      mode: _s(a.mode).toLowerCase() === 'chat' ? 'chat' : 'agent', plan_default: _s(a.plan) === 'Yes',
    } });
    const id = out?.persona?.id;
    return {
      title: 'Persona created',
      message: `"${_s(a.name)}" is in the persona chooser. Open it to fine-tune its tone, preferred tools, skills, greeting and switching hints.`,
      afterLabel: 'Open persona',
      after: () => { try { window.personaEditor?.open?.(id || null); } catch (_) {} },
    };
  },

  async research_project(def, a) {
    const spec = {};
    const format = _optionValue(def, 'format', _s(a.format));
    if (format) spec.format = format;
    const style = _optionValue(def, 'style', _s(a.style));
    if (style) spec.style = style;
    const length = _optionValue(def, 'length', _s(a.length));
    if (length) spec.length = length;
    const depth = _optionValue(def, 'depth', _s(a.depth));
    if (depth) spec.depth = depth;
    if (_s(a.sources)) spec.sources = _s(a.sources).toLowerCase();
    const body = { question: _s(a.question), spec };
    if (_s(a.title)) body.title = _s(a.title);
    const out = await apiJson('/api/research/projects', { body });
    return {
      title: 'Research started',
      message: 'The run has started; it keeps going when you close this. Progress and the report are in Research.',
      afterLabel: 'Open research',
      after: () => lazyOpen(() => import('../../research/panel.js?v=20261027b9'), (m) => (out?.id ? m.openProject(out.id) : m.openPanel()), 'Research'),
    };
  },

  async mcp_server(_def, a) {
    const t = _s(a.transport);
    const transport = t.startsWith('HTTP') ? 'http' : t.startsWith('SSE') ? 'sse' : 'stdio';
    const fd = new FormData();
    fd.append('name', _s(a.name));
    fd.append('transport', transport);
    if (transport === 'stdio') {
      const parts = _s(a.command).split(/\s+/).filter(Boolean);
      if (!parts.length) throw new Error('Which command? Go back and fill it in.');
      fd.append('command', parts[0]);
      fd.append('args', JSON.stringify(parts.slice(1)));
    } else {
      if (!_s(a.url)) throw new Error('Which address? Go back and fill it in.');
      fd.append('url', _s(a.url));
      if (_s(a.token)) fd.append('token', _s(a.token));
    }
    const out = await apiJson('/api/mcp/servers', { form: fd, fallback: 'Not added' });
    const needs = out.needs_oauth || out.needs_auth;
    return {
      title: needs || !out.connected ? 'Added, not connected yet' : 'Tool server connected',
      message: needs ? `"${out.name}" needs you to sign in: open it in Settings > Integrations.`
        : out.connected ? `"${out.name}" is connected with ${out.tool_count || 0} tools. Turn them on or off on Agent Tools.`
          : `"${out.name}" did not connect${out.error ? `: ${out.error}` : ''}. Check it in Settings > Integrations.`,
      afterLabel: 'Open Integrations',
      after: () => _openSettings('integrations'),
    };
  },

  async email_account(_def, a) {
    const preset = (await getEmailPresets()).find(p => p.wizard === _s(a.provider)) || null;
    const address = _s(a.address);
    const password = String(a.password ?? '');
    if (!address) throw new Error('Which address? Go back and fill it in.');
    if (!password) throw new Error('The password is missing (it is not kept across a reload). Go back and enter it.');
    const body = {
      name: _s(a.name) || address, from_address: address, display_name: _s(a.display_name),
      imap_user: address, smtp_user: address, imap_password: password, smtp_password: password,
      imap_port: preset?.imap.port || 993, smtp_port: preset?.smtp.port || 465,
      imap_host: preset?.imap.host || _s(a.imap_host), smtp_host: preset?.smtp.host || _s(a.smtp_host),
    };
    if (preset) { body.imap_starttls = !!preset.imap.starttls; body.smtp_security = preset.smtp.security; }
    if (!body.imap_host) throw new Error('Which IMAP server? Go back and fill it in.');
    const add = async (enabled) => {
      const out = await apiJson('/api/email/accounts', { body: { ...body, enabled } });
      if (out && out.ok === false) throw new Error(out.error || 'The account was not added.');
      try { window.dispatchEvent(new CustomEvent('outis:email-accounts-changed')); } catch (_) {}
      return out;
    };
    let test = {};
    try {
      test = await apiJson('/api/email/accounts/test', { body });
    } catch (e) {
      test = { ok: false, imap: { ok: false, error: e.message } };
    }
    if (!test.ok) {
      const why = [];
      if (test.imap && !test.imap.ok) why.push(`incoming (IMAP): ${test.imap.error || 'no answer'}`);
      if (test.smtp && !test.smtp.ok) why.push(`outgoing (SMTP): ${test.smtp.error || 'no answer'}`);
      throw _actionError(`The connection test failed${why.length ? ' - ' + why.join('; ') : ''}. Nothing was saved; go back to fix it.`, [{
        label: 'Save it turned off',
        run: async () => {
          await add(false);
          return {
            title: 'Saved, turned off',
            message: 'The account is saved but off. Fix it in Settings > Integrations, test it there, then turn it on.',
            afterLabel: 'Open Integrations', after: () => _openSettings('integrations'),
          };
        },
      }]);
    }
    await add(true);
    return {
      title: 'Email connected',
      message: `${address} answered on both incoming and outgoing mail and is turned on.`,
      afterLabel: 'Open Email settings',
      after: () => _openSettings('email'),
    };
  },

  async ticktick(_def, a) {
    await apiJson('/api/integrations/ticktick/token', { body: { token: _s(a.token) } });
    const minutes = /^manual/i.test(_s(a.interval)) ? 0 : parseInt(_s(a.interval), 10);
    let intervalNote = '';
    if (Number.isFinite(minutes)) {
      try {
        await apiJson('/api/integrations/ticktick/settings', { body: { interval_minutes: clamp(Math.round(minutes), 0, 1440) } });
      } catch (e) {
        intervalNote = ` The sync interval was not saved (${errorText(e, 'the server refused it')}); set it on Settings > Integrations > TickTick.`;
      }
    }
    return {
      title: 'TickTick connected',
      message: 'The first sync ran; your lists are in Tasks.' + intervalNote,
      afterLabel: 'Open Tasks',
      after: () => window.dispatchEvent(new CustomEvent('outis:open-todo', { detail: {} })),
    };
  },

  async model_host(_def, a) {
    if (_s(a.host_kind) === 'Cloud API') return FINISHERS._cloudApi(_def, a);
    const url = _s(a.url);
    if (!url) throw new Error('Which address? Go back and fill it in.');
    const { runtime, wake, token, tokenEnv } = _serverAnswers(a);
    const st = await _serverTest(a);
    if (st.state === 'down' || st.state === 'error') {
      throw new Error(`The host did not answer (${st.error || st.state}). Nothing was added; check the address and token.`);
    }
    const isImage = /image/i.test(_s(a.serves));
    const ep = await _form('POST', '/api/model-endpoints', {
      base_url: url, name: _s(a.name), api_key: token, endpoint_kind: 'local',
      model_type: isImage ? 'image' : '',
      skip_probe: st.state === 'waking' ? 'true' : 'false',
    });
    if (!ep.id) throw new Error('Not added (no id came back).');
    const name = ep.name || _s(a.name) || url;
    try {
      await apiJson(`/api/model-hosts/${encodeURIComponent(ep.id)}/options`, { method: 'PATCH', body: {
        runtime, wake_proxy: wake, ...(tokenEnv ? { api_key_env: tokenEnv } : {}),
      } });
    } catch (e) {
      throw _partialError(`The host was added but its options were not saved (${e.message}).`, `the host "${name}"`,
        () => _deleteEndpoint(ep.id));
    }
    const { done, failed } = await _assignRoles(a, ep.id, st.models);
    const n = (st.models || []).length;
    const extra = (n ? ` ${n} model${n === 1 ? '' : 's'} found.` : '') + (st.state === 'waking' ? ' It is waking up.' : '');
    return _hostDone(a, ep, name, done, failed, extra);
  },

  async _cloudApi(_def, a) {
    const provider = _s(a.provider);
    const other = provider.startsWith('Other');
    const url = other ? _s(a.api_url) : CLOUD_API_PROVIDERS[provider];
    const key = _s(a.api_key);
    if (!url) throw new Error(other ? 'Which address? Go back and fill it in.' : 'Pick a provider.');
    if (!key && !other) throw new Error('The API key is missing (it is not kept across a reload). Go back and enter it.');
    const test = await _form('POST', '/api/model-endpoints/test', {
      base_url: url, api_key: key, endpoint_kind: 'api', model_refresh_timeout: '30',
    });
    if (!test.online) {
      throw new Error(`${provider} did not answer${test.ping_error ? ` (${test.ping_error})` : ''}. Nothing was added; check the key${other ? ' and address' : ''}.`);
    }
    const ep = await _form('POST', '/api/model-endpoints', {
      base_url: url, api_key: key, endpoint_kind: 'api', model_refresh_timeout: '30',
      name: other ? _s(a.api_name) : provider,
      model_refresh_mode: /generativelanguage\.googleapis\.com/.test(url) ? '' : 'auto',
      ...(/openrouter\.ai|ollama\.com/.test(url) ? { require_models: 'true' } : { skip_probe: 'false' }),
    });
    if (!ep.id) throw new Error('Not added (no id came back).');
    const name = ep.name || provider;
    const { done, failed } = await _assignRoles(a, ep.id, ep.models || test.models);
    const n = (ep.models || test.models || []).length;
    return _hostDone(a, ep, name, done, failed, n ? ` ${n} model${n === 1 ? '' : 's'} found.` : '');
  },

  async none() { return { message: '' }; },
};

export default FINISHERS;
