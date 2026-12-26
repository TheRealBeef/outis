const ATTR = 'data-needs-privilege';
let _privs = null;
let _observer = null;

/** True unless the privilege is known to be off. */
export function allowed(key) {
  return !_privs || _privs[key] !== false;
}

function _gate(el) {
  if (allowed(el.getAttribute(ATTR))) return;
  el.hidden = true;
  el.style.display = 'none';
}

/** Hide every gated control under `root` (and `root` itself). */
export function applyPrivilegeGates(root = document) {
  if (!root || !_privs) return;
  if (root.nodeType === 1 && root.hasAttribute(ATTR)) _gate(root);
  root.querySelectorAll?.(`[${ATTR}]`).forEach(_gate);
}

/** Record privileges; hide gated controls now and in later panes. */
export function setPrivileges(privs) {
  _privs = privs && typeof privs === 'object' ? { ...privs } : {};
  applyPrivilegeGates(document);
  const anyOff = Object.values(_privs).some(v => v === false);
  if (!anyOff || _observer || typeof MutationObserver === 'undefined' || !document.body) return;
  _observer = new MutationObserver((records) => {
    for (const r of records) {
      for (const n of r.addedNodes) if (n.nodeType === 1) applyPrivilegeGates(n);
      if (r.type === 'attributes' && r.target.nodeType === 1) _gate(r.target);
    }
  });
  _observer.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: [ATTR] });
}

const privileges = { allowed, applyPrivilegeGates, setPrivileges };
if (typeof window !== 'undefined') window.outisPrivileges = privileges;
export default privileges;
