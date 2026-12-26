import { icon } from '../ui/widgets/icons.js';
const _PROVIDERS = [
  [/ollama|:11434/i,
    icon('brand-ollama', { size: null })],

  [/openai|gpt-|^o[13]-|chatgpt|dall-e/i,
    icon('brand-openai', { size: null })],

  [/opencode/i,
    icon('brand-opencode', { size: null })],

  [/github/i,
    icon('brand-github', { size: null })],

  [/openrouter|open router/i,
    icon('brand-openrouter', { size: null })],

  [/ollama/i,
    icon('brand-ollama-2', { size: null })],

  [/anthropic|claude/i,
    icon('brand-anthropic', { size: null })],

  [/google|gemini|gemma/i,
    icon('brand-google', { size: null })],

  [/meta|llama(?![.\-_ ]?cpp)/i,
    icon('brand-meta', { size: null })],

  [/mi[sx]tral|ministral/i,
    icon('brand-mistral', { size: null })],

  [/qwen|alibaba/i,
    icon('brand-qwen', { size: null })],

  [/deepseek/i,
    icon('brand-deepseek', { size: null })],

  [/x-ai|xai|grok/i,
    icon('brand-xai', { size: null })],

  [/cohere|command-r/i,
    icon('brand-cohere', { size: null })],

  [/perplexity|sonar/i,
    icon('brand-perplexity', { size: null })],

  [/nous|hermes/i,
    icon('brand-nous', { size: null })],

  [/microsoft|phi-/i,
    icon('brand-microsoft', { size: null })],

  [/zhipu|glm|chatglm/i,
    icon('brand-zhipu', { size: null })],

  [/minimax/i,
    icon('brand-minimax', { size: null })],

  [/kimi|moonshot/i,
    icon('brand-kimi', { size: null })],

  [/nvidia|nemotron/i,
    icon('brand-nvidia', { size: null })],
  [/featherless/i,
    icon('feather', { size: null })],
];

export function providerLogo(modelId) {
  if (!modelId) return null;
  for (const [re, svg] of _PROVIDERS) {
    if (re.test(modelId)) return svg;
  }
  return null;
}

const _ENDPOINT_LABELS = [
  [/(^|\.)featherless\.ai$/i, "Featherless.ai"],
  [/(^|\.)openrouter\.ai$/i, "OpenRouter"],
  [/(^|\.)anthropic\.com$/i, "Anthropic"],
  [/(^|\.)openai\.com$/i, "OpenAI"],
  [/(^|\.)(generativelanguage|aiplatform)\.googleapis\.com$/i, "Google"],
  [/(^|\.)bedrock[\w.-]*\.amazonaws\.com$/i, "AWS Bedrock"],
  [/(^|\.)deepseek\.com$/i, "DeepSeek"],
  [/(^|\.)mistral\.ai$/i, "Mistral"],
  [/(^|\.)groq\.com$/i, "Groq"],
  [/(^|\.)together\.(ai|xyz)$/i, "Together"],
  [/(^|\.)fireworks\.ai$/i, "Fireworks"],
  [/(^|\.)perplexity\.ai$/i, "Perplexity"],
  [/(^|\.)nvidia\.com$/i, "NVIDIA"],
  [/(^|\.)x\.ai$/i, "xAI"],
];

/** Endpoint label from URL: "Local", provider name, bare host, or null. */
export function providerLabel(endpointUrl) {
  if (!endpointUrl || typeof endpointUrl !== "string") return null;
  let host;
  try {
    host = new URL(endpointUrl).hostname;
  } catch (_) {
    const stripped = endpointUrl.replace(/^[a-z]+:\/\//i, "").split("/")[0];
    const colonIdx = stripped.lastIndexOf(":");
    host = colonIdx >= 0 ? stripped.slice(0, colonIdx) : stripped;
  }
  if (!host) return null;
  const isLoopback = /^(localhost|127\.|0\.0\.0\.0|::1)/.test(host);
  if (isLoopback) {
    return "Local";
  }
  if (/^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)/i.test(host)) {
    return "Local";
  }
  if (/^100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\./.test(host)) return "Local";
  for (const [re, label] of _ENDPOINT_LABELS) {
    if (re.test(host)) return label;
  }
  return host.replace(/^api\./i, "");
}

export function providerLogoFromUrl(url) {
  if (!url) return null;
  let host = '', port = '', path = '';
  try {
    const u = new URL(url);
    host = u.hostname; port = u.port; path = u.pathname || '';
  } catch (_) {
    const raw = String(url).replace(/^[a-z]+:\/\//i, '');
    const slashIdx = raw.indexOf('/');
    const hostport = slashIdx >= 0 ? raw.slice(0, slashIdx) : raw;
    path = slashIdx >= 0 ? raw.slice(slashIdx) : '';
    const colon = hostport.lastIndexOf(':');
    host = colon >= 0 ? hostport.slice(0, colon) : hostport;
    port = colon >= 0 ? hostport.slice(colon + 1) : '';
  }
  const candidates = [host, port ? `${host}:${port}` : '', port ? `:${port}` : '', path].filter(Boolean);
  for (const [re, svg] of _PROVIDERS) {
    if (candidates.some(c => re.test(c))) return svg;
  }
  return null;
}

export default { providerLogo, providerLabel, providerLogoFromUrl };
