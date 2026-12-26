/**
 * Panel loader registry: lazy-imports panel modules on first use.
 * Only panels free of startup-relevant import side effects belong here.
 */

const _retried = (spec) => import('../boot/lazyModules.js').then(L => L.importRetry(new URL(spec, import.meta.url).href));

const LOADERS = {
  editor: () => _retried('../../gallery/imageEditor.js?v=20261027b9'),
};

/** Memoising loader over name -> import-thunk map. */
export function createPanelLoader(loaders) {
  const cache = new Map();
  return function load(name) {
    const cached = cache.get(name);
    if (cached) return cached;
    const loader = loaders[name];
    if (!loader) throw new Error(`loadPanel: unknown panel "${name}"`);
    const pending = Promise.resolve().then(loader).catch((err) => {
      cache.delete(name);
      throw err;
    });
    cache.set(name, pending);
    return pending;
  };
}

/** Load panel module once; same promise per name. Throws for unknown name. */
export const loadPanel = createPanelLoader(LOADERS);

/** Registered panel names. */
export function panelNames() {
  return Object.keys(LOADERS);
}
