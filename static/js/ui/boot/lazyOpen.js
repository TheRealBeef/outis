/**
 * Load via `importFn`, run `fn(module)`; on failure toast "Couldn't open <what>."
 * (a stand-in's own failure notice, `lazyReported`, is not repeated).
 * `importFn` stays in the caller so relative specifiers resolve there.
 */
export function lazyOpen(importFn, fn, what) {
  return Promise.resolve().then(importFn).then(fn).catch((err) => {
    if (err?.lazyReported) return undefined;
    console.warn(`[lazy] could not open ${what}`, err);
    try {
      globalThis.window?.uiModule?.showError?.(`Couldn't open ${what}. Reload the page and try again.`);
    } catch (_) { /* no toast */ }
    return undefined;
  });
}
