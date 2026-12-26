/** Divider marker in flat list. */
export const DIVIDER = '|';

/** Order of exactly `present` keys per `saved`; unknown keys append to their default half. */
export function resolveOrder(saved, present, defaults) {
  const here = new Set(present);
  const base = saved || defaults;
  const top = base.top.filter((id) => here.has(id));
  const bottom = base.bottom.filter((id) => here.has(id));
  const placed = new Set([...top, ...bottom]);
  for (const id of present) {
    if (placed.has(id)) continue;
    placed.add(id);
    (defaults.bottom.includes(id) ? bottom : top).push(id);
  }
  return { top, bottom };
}

export function toFlat(order) {
  return [...order.top, DIVIDER, ...order.bottom];
}

export function fromFlat(flat) {
  const i = flat.indexOf(DIVIDER);
  return i < 0 ? { top: [...flat], bottom: [] } : { top: flat.slice(0, i), bottom: flat.slice(i + 1) };
}

export function sameOrder(a, b) {
  return !!a && !!b && toFlat(a).join(',') === toFlat(b).join(',');
}

/** Move `id` one step (-1 / +1); crossing divider changes half. */
export function moveItem(order, id, delta) {
  const flat = toFlat(order);
  const i = flat.indexOf(id);
  const j = i + (delta < 0 ? -1 : 1);
  if (i < 0 || j < 0 || j >= flat.length) return order;
  [flat[i], flat[j]] = [flat[j], flat[i]];
  return fromFlat(flat);
}

/** Move `id` to other half (first of second half / last of first half). */
export function moveToOther(order, id) {
  if (order.top.includes(id)) {
    return { top: order.top.filter((x) => x !== id), bottom: [id, ...order.bottom] };
  }
  if (order.bottom.includes(id)) {
    return { top: [...order.top, id], bottom: order.bottom.filter((x) => x !== id) };
  }
  return order;
}

/** Move divider one icon (-1 up / left, +1 down / right). */
export function moveDivider(order, delta) {
  return moveItem(order, DIVIDER, delta);
}

/** Half of `id`: 'top', 'bottom' or null. */
export function groupOf(order, id) {
  if (order.top.includes(id)) return 'top';
  if (order.bottom.includes(id)) return 'bottom';
  return null;
}
