function defineGroup(definition) {
  return Object.freeze({ ...definition });
}

function definePanel(definition) {
  return Object.freeze({
    controller: 'settings',
    adminOnly: false,
    ...definition,
    keywords: Object.freeze([...(definition.keywords || [])]),
  });
}

export const SETTINGS_GROUPS = Object.freeze([
  defineGroup({ id: 'models', label: 'Models' }),
  defineGroup({ id: 'agent', label: 'Agent' }),
  defineGroup({ id: 'tools', label: 'Tools' }),
  defineGroup({ id: 'integrations', label: 'Integrations' }),
  defineGroup({ id: 'appearance', label: 'Appearance' }),
  defineGroup({ id: 'account', label: 'Account & Data' }),
  defineGroup({ id: 'administration', label: 'Admin', adminOnly: true }),
]);

export const SETTINGS_PANELS = Object.freeze([
  definePanel({
    id: 'setup',
    label: 'Set up',
    group: 'models',
    adminOnly: true,
    keywords: ['set up', 'setup', 'first run', 'getting started', 'onboarding',
      'host', 'roles', 'email', 'ticktick', 'tool server', 'mcp', 'wizards', 'guided'],
  }),
  definePanel({
    id: 'hosts',
    label: 'Hosts',
    group: 'models',
    controller: 'admin',
    adminOnly: true,
    keywords: ['hosts', 'servers', 'endpoint', 'provider', 'api', 'cloud', 'add models', 'lm studio', 'llama.cpp',
      'ollama', 'vllm', 'load', 'unload', 'slots', 'keepalive', 'wake', 'token', 'scan'],
  }),
  definePanel({
    id: 'roles',
    label: 'Roles',
    group: 'models',
    adminOnly: true,
    keywords: ['roles', 'default', 'main', 'chat model', 'utility', 'lookout', 'background', 'automations',
      'vision', 'image', 'research', 'teacher', 'embeddings', 'fallback', 'reindex', 'reviewer',
      'approval reviewer', 'sharing', 'jobs', 'slots', 'parallel'],
  }),

  definePanel({
    id: 'personas',
    label: 'Personas',
    group: 'agent',
    keywords: ['personas', 'persona', 'character', 'greeting', 'avoid', 'tone', 'intro', 'agent manual',
      'operating prompt', 'system prompt', 'mode', 'plan', 'skills', 'preview prompt', 'switching'],
  }),
  definePanel({
    id: 'tools',
    label: 'Agent Tools',
    group: 'agent',
    controller: 'admin',
    keywords: ['agent', 'tools', 'switches', 'context', 'long runs', 'continuations', 'helpers', 'goals',
      'files', 'python packages'],
  }),
  definePanel({
    id: 'lookout',
    label: 'Lookout',
    group: 'agent',
    keywords: ['lookout', 'reviewer', 'tips', 'suggestions'],
  }),
  definePanel({
    id: 'memory',
    label: 'Memory & Skills',
    group: 'agent',
    keywords: ['memory', 'memories', 'skills', 'profile', 'retrieval', 'vectors', 'entities', 'people', 'contacts'],
  }),
  // Settings > Security (id `trust`): Trust plus links.
  definePanel({
    id: 'trust',
    label: 'Security',
    group: 'agent',
    keywords: ['trust', 'security', 'outside content', 'untrusted', 'review', 'rules', 'stripe count', 'needs you',
      'approvals', 'reviewer', 'vault', 'passwords', 'api keys', 'ssh keys', 'agent changes', 'approval log', 'decision log', 'unattended'],
  }),
  definePanel({
    id: 'search',
    label: 'Research & Web',
    group: 'tools',
    keywords: ['search', 'web', 'research', 'provider', 'safesearch', 'report tokens', 'max tokens', 'output',
      '16k', 'digest', 'page reader'],
  }),
  definePanel({
    id: 'library',
    label: 'Library & Wiki',
    group: 'tools',
    keywords: ['library', 'wiki', 'documents', 'writing style', 'tidy', 'notebook', 'organise', 'organize',
      'perspectives', 'harvest', 'jury', 'projects', 'archive', 'recap', 'project lead', 'trash'],
  }),
  definePanel({
    id: 'email',
    label: 'Email',
    group: 'tools',
    keywords: ['email', 'imap', 'smtp', 'oauth'],
  }),
  definePanel({
    id: 'automations',
    label: 'Automations',
    group: 'tools',
    keywords: ['automations', 'scheduled', 'timezone', 'audit', 'pause', 'retry', 'needs you', 'catch up', 'timeout'],
  }),
  definePanel({
    id: 'voice',
    label: 'Voice',
    group: 'tools',
    keywords: ['voice', 'speech', 'tts', 'stt', 'read aloud', 'dictation', 'transcribe'],
  }),

  definePanel({
    id: 'integrations',
    label: 'Integrations',
    group: 'integrations',
    controller: 'admin',
    keywords: ['integrations', 'connections', 'services', 'api tokens', 'webhooks', 'ticktick', 'sync',
      'mcp', 'always offered', 'mcp & integrations', 'forge', 'discord'],
  }),
  definePanel({
    id: 'notifications',
    label: 'Notifications',
    group: 'integrations',
    keywords: ['notifications', 'alerts', 'reminders', 'push', 'phone', 'app', 'email', 'webhook',
      'browser', 'failures', 'approvals', 'log', 'toast', 'toasts', 'bell'],
  }),

  definePanel({
    id: 'appearance',
    label: 'Appearance',
    group: 'appearance',
    keywords: ['appearance', 'theme', 'font', 'density', 'peek'],
  }),
  definePanel({
    id: 'shortcuts',
    label: 'Shortcuts',
    group: 'appearance',
    keywords: ['shortcuts', 'keyboard', 'hotkeys'],
  }),

  definePanel({
    id: 'account',
    label: 'Account',
    group: 'account',
    keywords: ['account', 'password', 'logout', 'about', 'version', 'license', 'source', 'agpl', '2fa', 'totp', 'mfa', 'authenticator', 'sessions', 'devices', 'revoke', 'security'],
  }),
  definePanel({
    id: 'data',
    label: 'Data',
    group: 'account',
    adminOnly: true,
    keywords: ['data', 'export', 'import', 'backup', 'restore', 'reset', 'delete all', 'wipe', 'zip'],
  }),
  // Opens the Archive & Trash window (data/archiveWindow.js); opensWindow = never the page Settings reopens on.
  definePanel({
    id: 'archive',
    label: 'Archive & Trash',
    group: 'account',
    opensWindow: true,
    keywords: ['archive', 'archived', 'trash', 'deleted', 'restore', 'bin', 'recycle', 'undelete'],
  }),

  definePanel({
    id: 'users',
    label: 'Users & server',
    group: 'administration',
    controller: 'admin',
    adminOnly: true,
    keywords: ['users', 'accounts', 'admin', 'system', 'server', 'public url', 'logs'],
  }),
]);

export const DEFAULT_SETTINGS_PANEL_ID = 'hosts';

const _panelsById = new Map(
  SETTINGS_PANELS.map(panel => [panel.id, panel]),
);

export function getSettingsPanel(id) {
  return _panelsById.get(String(id || '')) || null;
}

export function getSettingsPanelsForGroup(groupId) {
  return SETTINGS_PANELS.filter(panel => panel.group === groupId);
}

export function isAdminManagedSettingsTab(id) {
  return getSettingsPanel(id)?.controller === 'admin';
}

export function isAdminOnlySettingsTab(id) {
  return getSettingsPanel(id)?.adminOnly === true;
}

export function getSettingsPanelSearchText(panelOrId) {
  const panel = typeof panelOrId === 'string'
    ? getSettingsPanel(panelOrId)
    : panelOrId;

  if (!panel) return '';

  return [
    panel.label,
    ...(panel.keywords || []),
  ].join(' ').toLowerCase();
}

function normalizeSettingsSearch(value) {
  return String(value || '')
    .trim()
    .toLowerCase()
    .replace(/\s+/g, ' ');
}

export function searchSettingsPanels(query, options = {}) {
  const normalized = normalizeSettingsSearch(query);
  if (!normalized) return [];

  const terms = normalized.split(' ');
  const isAdmin = options.isAdmin === true;

  return SETTINGS_PANELS.filter(panel => {
    if (panel.adminOnly && !isAdmin) return false;

    const haystack = getSettingsPanelSearchText(panel);
    return terms.every(term => haystack.includes(term));
  });
}

export function getSettingsRegistryIssues(modalEl) {
  if (!modalEl) return ['Settings window is unavailable'];

  const tabIds = Array.from(
    modalEl.querySelectorAll('[data-settings-tab]'),
    element => element.dataset.settingsTab,
  ).filter(Boolean);

  const panelIds = Array.from(
    modalEl.querySelectorAll('[data-settings-panel]'),
    element => element.dataset.settingsPanel,
  ).filter(Boolean);

  const registryIds = SETTINGS_PANELS.map(panel => panel.id);
  const issues = [];

  const duplicates = ids => ids.filter(
    (id, index) => ids.indexOf(id) !== index,
  );

  for (const id of new Set(duplicates(tabIds))) {
    issues.push(`Duplicate Settings tab: ${id}`);
  }
  for (const id of new Set(duplicates(panelIds))) {
    issues.push(`Duplicate Settings panel: ${id}`);
  }

  for (const id of registryIds) {
    if (!tabIds.includes(id)) issues.push(`Registry tab missing from DOM: ${id}`);
    if (!panelIds.includes(id)) issues.push(`Registry panel missing from DOM: ${id}`);
  }

  for (const id of tabIds) {
    if (!registryIds.includes(id)) issues.push(`DOM tab missing from registry: ${id}`);
  }
  for (const id of panelIds) {
    if (!registryIds.includes(id)) issues.push(`DOM panel missing from registry: ${id}`);
  }

  return issues;
}
