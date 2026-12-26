export const S = {
  automations: [],
  byId: new Map(),
  loaded: false,
  loadError: '',
  zone: 'UTC',
  idle: null,
  pauseAll: null,
  view: 'list',
  detailId: null,
  listScroll: 0,
  statusFilter: 'all',
  category: null,
  tag: null,
  search: '',
  sort: 'next',
  selected: new Set(),
  builtinOpen: false,
  scope: 'mine',
  info: null,
  hidden: new Set(),
};

export function setAutomations(list) {
  S.automations = (list || []).filter(t => !S.hidden.has(t.id));
  S.byId = new Map(S.automations.map(t => [t.id, t]));
}

/** True when no model is set up for unpinned automations (runs would fail). */
export function noModel() {
  return !!(S.info && S.info.model && S.info.model.configured === false);
}

export const nav = {
  showList: () => {},
  showDetail: (_id) => {},
  showForm: (_automation, _opts) => {},
  refresh: async () => {},
  openSettings: (_tab) => {},
  closePanel: () => {},
  menu: (_anchor, _items) => {},
  confirmLeave: async () => true,
  automationMenuItems: (_automation, _opts) => [],
};
