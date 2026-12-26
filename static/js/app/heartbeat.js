function initForegroundActivityHeartbeat() {
  let lastSent = 0;
  let lastState = '';
  const minGapMs = 12000;
  const forcedGapMs = 1000;
  let tab = '';
  try {
    tab = (crypto.randomUUID ? crypto.randomUUID() : String(Math.random()).slice(2)).replace(/-/g, '').slice(0, 24);
  } catch (_) { tab = String(Date.now()); }
  const state = () => {
    const visible = document.visibilityState === 'visible';
    let focused = false;
    try { focused = visible && document.hasFocus(); } catch (_) {}
    return { focused, visible };
  };
  const post = (body) => {
    try {
      if (navigator.sendBeacon) {
        const blob = new Blob([body], { type: 'application/json' });
        if (navigator.sendBeacon('/api/activity/heartbeat', blob)) return;
      }
    } catch (_) {}
    fetch('/api/activity/heartbeat', {
      method: 'POST',
      credentials: 'same-origin',
      keepalive: true,
      headers: { 'Content-Type': 'application/json' },
      body,
    }).catch(() => {});
  };
  const send = (force = false) => {
    const s = state();
    const key = `${s.focused}|${s.visible}`;
    const changed = key !== lastState;
    if (!s.visible && (!changed || !lastState)) return;
    const now = Date.now();
    if (!changed && now - lastSent < (force ? forcedGapMs : minGapMs)) return;
    lastSent = now;
    lastState = key;
    post(JSON.stringify({ focused: s.focused, visible: s.visible, tab }));
  };
  send(true);
  window.addEventListener('focus', () => send(true));
  window.addEventListener('blur', () => setTimeout(() => send(true), 0));
  window.addEventListener('pagehide', () => send(true));
  document.addEventListener('visibilitychange', () => send(true));
  ['pointerdown', 'keydown', 'touchstart', 'scroll'].forEach(type => {
    window.addEventListener(type, () => send(false), { passive: true, capture: true });
  });
  setInterval(() => send(false), 15000);
}

export { initForegroundActivityHeartbeat };
