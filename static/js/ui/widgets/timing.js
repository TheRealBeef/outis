/**
 * Trailing debounce: calls `fn` once, `ms` after the last call, with that call's
 * arguments and `this`. `.cancel()` drops a pending call; `.flush()` runs it now.
 */
export function debounce(fn, ms = 300) {
  let timer = null;
  let pending = null;
  const run = () => {
    timer = null;
    const p = pending;
    pending = null;
    if (p) fn.apply(p.self, p.args);
  };
  function debounced(...args) {
    pending = { self: this, args };
    clearTimeout(timer);
    timer = setTimeout(run, ms);
  }
  debounced.cancel = () => { clearTimeout(timer); timer = null; pending = null; };
  debounced.flush = () => { if (timer !== null) { clearTimeout(timer); run(); } };
  debounced.pending = () => timer !== null;
  return debounced;
}
