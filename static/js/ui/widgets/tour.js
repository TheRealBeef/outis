import { registerEscapeLayer } from '../window/escMenuStack.js';
import { icon } from './icons.js';

const EDGE = 10;
const GAP = 12;
const TIP_W = 280;
const HALO_PAD = 4;
const HALO_TRACK_MS = 500;
const DRAFT_HOLD_MS = 3000;

let _active = null;

/** Laid out and not `.hidden`. */
export function isVisible(el) {
  if (!el || el.isConnected === false) return false;
  if (el.classList?.contains('hidden')) return false;
  return typeof el.getClientRects === 'function' && el.getClientRects().length > 0;
}

/** First visible match of `selector`; null after `timeout` ms. */
export function waitForVisible(selector, { timeout = 2000, root = document, interval = 80 } = {}) {
  const find = () => {
    try {
      const el = root.querySelector(selector);
      return isVisible(el) ? el : null;
    } catch (_) { return null; }
  };
  const start = Date.now();
  return new Promise(resolve => {
    const tick = () => {
      const el = find();
      if (el) return resolve(el);
      if (Date.now() - start >= timeout) return resolve(null);
      setTimeout(tick, interval);
    };
    tick();
  });
}

/** Tear down whatever tour is up (global for tourAutoplay). */
export function cancelActiveTour() {
  if (_active) { _active.cancel(); _active.end(); }
  _sweep();
}

function _sweep() {
  document.querySelectorAll('.outis-highlight, .outis-highlight-click')
    .forEach(e => e.classList.remove('outis-highlight', 'outis-highlight-click'));
  document.querySelectorAll('.tour-halo').forEach(e => e.remove());
  document.getElementById('tour-tooltip')?.remove();
  document.body?.classList.remove('tour-active');
}

function _makeHalo(target) {
  const halo = document.createElement('div');
  halo.className = 'tour-halo';
  document.body.appendChild(halo);
  const update = () => {
    const r = target.getBoundingClientRect();
    halo.style.top = (r.top - HALO_PAD) + 'px';
    halo.style.left = (r.left - HALO_PAD) + 'px';
    halo.style.width = (r.width + HALO_PAD * 2) + 'px';
    halo.style.height = (r.height + HALO_PAD * 2) + 'px';
  };
  update();
  const t0 = performance.now();
  let raf = 0;
  const tick = () => {
    update();
    raf = performance.now() - t0 < HALO_TRACK_MS ? requestAnimationFrame(tick) : 0;
  };
  raf = requestAnimationFrame(tick);
  window.addEventListener('resize', update);
  window.addEventListener('scroll', update, true);
  return {
    el: halo,
    destroy() {
      if (raf) cancelAnimationFrame(raf);
      window.removeEventListener('resize', update);
      window.removeEventListener('scroll', update, true);
      halo.remove();
    },
  };
}

function _streamHTML(el, html, speedMs = 14) {
  el.innerHTML = '';
  let i = 0, out = '';
  let timer = setInterval(() => {
    if (i >= html.length) { clearInterval(timer); timer = null; return; }
    if (html[i] === '<') {
      const end = html.indexOf('>', i);
      if (end === -1) { out += html.slice(i); i = html.length; }
      else { out += html.slice(i, end + 1); i = end + 1; }
    } else {
      out += html[i];
      i++;
    }
    el.innerHTML = out;
  }, speedMs);
  return { cancel: () => { if (timer) { clearInterval(timer); timer = null; el.innerHTML = html; } } };
}

function _placeCenter(tip) {
  const tw = tip.offsetWidth || TIP_W;
  const th = tip.offsetHeight || 100;
  tip.style.top = Math.max(EDGE, window.innerHeight * 0.32 - th / 2) + 'px';
  tip.style.left = Math.max(EDGE, window.innerWidth / 2 - tw / 2) + 'px';
}

function _place(tip, target, { placement, arrow } = {}) {
  tip.querySelector('.tour-arrow')?.remove();
  tip.style.visibility = 'hidden';
  tip.style.display = '';
  if (placement === 'center-above') {
    _placeCenter(tip);
    tip.style.visibility = '';
    return;
  }
  const tw = tip.offsetWidth || TIP_W;
  const th = tip.offsetHeight || 100;
  const r = target.getBoundingClientRect();
  let top, left, side;
  if (r.bottom + GAP + th < window.innerHeight - EDGE) {
    top = r.bottom + GAP; left = r.left + r.width / 2 - tw / 2; side = 'top';
  } else if (r.top - GAP - th > EDGE) {
    top = r.top - GAP - th; left = r.left + r.width / 2 - tw / 2; side = 'bottom';
  } else {
    top = r.top + r.height / 2 - th / 2; left = r.right + GAP; side = 'left';
    if (left + tw > window.innerWidth - EDGE) left = r.left - tw - GAP;
  }
  if (left + tw > window.innerWidth - EDGE) left = window.innerWidth - tw - EDGE;
  if (left < EDGE) left = EDGE;
  if (top < EDGE) top = EDGE;
  tip.style.top = top + 'px';
  tip.style.left = left + 'px';
  if (arrow) {
    const a = document.createElement('div');
    a.className = 'tour-arrow tour-arrow-' + side;
    if (side === 'left') a.style.top = Math.min(Math.max(r.top + r.height / 2 - top - 5, 10), th - 20) + 'px';
    else a.style.left = Math.min(Math.max(r.left + r.width / 2 - left - 5, 10), tw - 20) + 'px';
    tip.appendChild(a);
  }
  tip.style.visibility = '';
}

function _guardDraft() {
  const ta = document.getElementById('message');
  if (!ta) return { release() {} };
  let draft = '';
  const onInput = () => { draft = ta.value; };
  const restore = () => {
    if (draft && ta.value === '') {
      ta.value = draft;
      ta.dispatchEvent(new Event('input', { bubbles: true }));
    }
  };
  ta.addEventListener('input', onInput);
  const mo = new MutationObserver(restore);
  mo.observe(ta, { attributes: true, attributeFilter: ['value'] });
  const poll = setInterval(restore, 200);
  return {
    release() {
      setTimeout(() => {
        ta.removeEventListener('input', onInput);
        mo.disconnect();
        clearInterval(poll);
      }, DRAFT_HOLD_MS);
    },
  };
}

function _matchesAny(node, sels) {
  return sels.some(s => { try { return !!node?.closest?.(s); } catch (_) { return false; } });
}

class Tour {
  constructor(o) {
    this.o = o;
    this.cancelled = false;
    this.ended = false;
    this.halos = [];
    this._finish = null;
    this._wakers = new Set();
    document.body.classList.add('tour-active');
    this.tip = document.createElement('div');
    this.tip.id = 'tour-tooltip';
    document.body.appendChild(this.tip);
    this._draft = _guardDraft();
    this._unEsc = registerEscapeLayer(() => this.cancel(), () => !this.ended);
  }

  cancel() {
    if (this.cancelled || this.ended) return;
    this.cancelled = true;
    this._finish?.('cancel');
    this._wakers.forEach(w => w());
  }

  /** Sleep; cut short by cancel. */
  sleep(ms) {
    if (!ms || this.cancelled) return Promise.resolve();
    return new Promise(resolve => {
      const done = () => { clearTimeout(t); this._wakers.delete(done); resolve(); };
      const t = setTimeout(done, ms);
      this._wakers.add(done);
    });
  }

  /** Poll `pred` every `ms`; cut short by cancel. */
  until(pred, ms = 300) {
    return new Promise(resolve => {
      const done = () => { clearInterval(t); this._wakers.delete(done); resolve(); };
      const t = setInterval(() => { if (pred()) done(); }, ms);
      this._wakers.add(done);
      if (this.cancelled || pred()) done();
    });
  }

  hideTip() {
    this.tip.style.display = 'none';
    document.querySelectorAll('.outis-highlight').forEach(e => e.classList.remove('outis-highlight'));
  }

  _clearMarks() {
    document.querySelectorAll('.outis-highlight').forEach(e => e.classList.remove('outis-highlight'));
    this.halos.forEach(h => h.destroy());
    this.halos = [];
    document.querySelectorAll('.tour-halo').forEach(e => e.remove());
  }

  _render(text, { waits, isFirst, isLast, finishLabel, pulseNext }) {
    const back = '<button type="button" class="tour-btn-arrow' + (isFirst ? ' disabled' : '') + '" data-act="back">'
      + icon('arrow-left', { size: 14 }) + '</button>';
    const next = '<button type="button" class="tour-btn-arrow' + (pulseNext ? ' tour-btn-arrow-pulse' : '') + '" data-act="next">'
      + icon(isLast ? 'check' : 'arrow-right', { size: 14 }) + '</button>';
    const skip = '<button type="button" class="tour-btn-skip" data-act="skip">'
      + (finishLabel ? 'finish tour' : isLast ? 'done' : 'skip tour') + '</button>';
    this.tip.classList.remove('tour-fade-in');
    this.tip.style.display = '';
    this.tip.innerHTML = '<div class="tour-text">' + text + '</div>'
      + (waits ? '<div class="tour-click-hint">Click the highlighted element to continue</div>' : '')
      + '<div class="tour-nav' + (waits ? ' tour-nav-center' : '') + '">'
      + (waits ? '' : back) + skip + (waits ? '' : next) + '</div>';
  }

  _show(step, i, n) {
    const o = this.o;
    return new Promise(resolve => {
      if (this.cancelled) return resolve('cancel');
      this._clearMarks();
      if (step.before) { try { step.before(); } catch (_) {} }
      const go = () => {
        if (this.cancelled) return resolve('cancel');
        const sels = step.sel.split(',').map(s => s.trim()).filter(Boolean);
        const targets = sels.map(s => document.querySelector(s)).filter(Boolean);
        if (!targets.length) return resolve('missing');
        const extra = step.extraSel ? document.querySelector(step.extraSel) : null;
        const waits = step.click === 'only' || !!step.enter;
        if (o.outline) targets.forEach(t => t.classList.add('outis-highlight'));
        if (o.haloAlways !== false || waits) this.halos = [...targets, extra].filter(Boolean).map(_makeHalo);
        targets[0].scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
        this._render(step.text, {
          waits,
          isFirst: i === 0 || !!step.noBack,
          isLast: i === n - 1,
          finishLabel: step.finishLabel,
          pulseNext: step.pulseNext,
        });

        let done = false;
        let stream = null;
        const offs = [];
        const on = (node, type, fn, opt) => {
          node.addEventListener(type, fn, opt);
          offs.push(() => node.removeEventListener(type, fn, opt));
        };
        const finish = (act) => {
          if (done) return;
          done = true;
          this._finish = null;
          offs.forEach(off => { try { off(); } catch (_) {} });
          stream?.cancel();
          this.halos.forEach(h => h.destroy());
          this.halos = [];
          if (step.after) { try { step.after(); } catch (_) {} }
          resolve(act);
        };
        this._finish = finish;

        requestAnimationFrame(() => {
          if (done) return;
          _place(this.tip, targets[0], { placement: step.placement, arrow: o.arrow });
          this.tip.classList.add('tour-fade-in');
          this.halos.forEach(h => h.el.classList.add('tour-fade-in'));
          const textEl = this.tip.querySelector('.tour-text');
          if (o.stream && textEl) stream = _streamHTML(textEl, step.text);
        });

        on(this.tip, 'click', (e) => {
          const act = e.target.closest?.('[data-act]')?.dataset.act;
          if (act) finish(act === 'skip' ? 'cancel' : act);
        });
        if (step.click) {
          const hitSels = [...sels, step.extraSel].filter(Boolean);
          const onHit = (e) => { if (_matchesAny(e.target, hitSels)) finish('next'); };
          const evts = o.advanceOnPress ? ['click', 'pointerdown', 'mousedown'] : ['click'];
          evts.forEach(evt => {
            on(document, evt, onHit, true);
            [...targets, extra].filter(Boolean).forEach(t => on(t, evt, onHit, true));
          });
        }
        if (step.enter) {
          on(document, 'keydown', (e) => {
            const ta = document.getElementById('message');
            if (!ta || e.target !== ta) return;
            if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
            if (!ta.value.trim()) return;
            const saved = ta.value;
            e.preventDefault();
            e.stopImmediatePropagation();
            finish('next');
            const restore = () => {
              if (!ta.value && saved) {
                ta.value = saved;
                ta.dispatchEvent(new Event('input', { bubbles: true }));
              }
            };
            restore();
            Promise.resolve().then(restore);
            requestAnimationFrame(restore);
            setTimeout(restore, 50);
            setTimeout(restore, 200);
          }, true);
        }
        if (step.event) on(document, step.event, () => finish('next'), { once: true });
      };
      if (step.before && (o.beforeDelay ?? 160) > 0) setTimeout(go, o.beforeDelay ?? 160);
      else go();
    });
  }

  async walk(steps) {
    const prepared = new Set();
    let i = 0;
    while (i < steps.length) {
      if (this.cancelled) return 'cancel';
      const step = steps[i];
      if (step.prepare && !prepared.has(i)) {
        prepared.add(i);
        const ok = await step.prepare(this);
        if (this.cancelled) return 'cancel';
        if (ok !== true) return { say: typeof ok === 'string' ? ok : '' };
      }
      const res = await this._show(step, i, steps.length);
      if (res === 'cancel') return 'cancel';
      if (res === 'back') { if (i > 0) i--; continue; }
      if (res === 'missing') {
        if (step.optional || this.o.skipMissing) { i++; continue; }
        return 'cancel';
      }
      i++;
      await this.sleep(step.afterDelay || this.o.stepGap || 0);
      if (step.afterNext) await step.afterNext(this);
    }
    return 'done';
  }

  ask(text, label) {
    this._clearMarks();
    this.tip.classList.remove('tour-fade-in');
    this.tip.style.display = '';
    this.tip.innerHTML = '<div class="tour-text">' + text + '</div><div class="tour-nav">'
      + '<button type="button" class="tour-btn-skip" data-act="stop">no thanks</button>'
      + '<button type="button" class="tour-btn-arrow" data-act="continue">' + label + '</button></div>';
    this.tip.style.visibility = 'hidden';
    requestAnimationFrame(() => {
      _placeCenter(this.tip);
      this.tip.style.visibility = '';
      this.tip.classList.add('tour-fade-in');
    });
    return new Promise(resolve => {
      if (this.cancelled) return resolve('cancel');
      const onClick = (e) => {
        const act = e.target.closest?.('[data-act]')?.dataset.act;
        if (act) finish(act);
      };
      const finish = (act) => {
        this.tip.removeEventListener('click', onClick);
        this._finish = null;
        resolve(act);
      };
      this._finish = finish;
      this.tip.addEventListener('click', onClick);
    });
  }

  end() {
    if (this.ended) return;
    this._finish?.('cancel');
    this.ended = true;
    this._wakers.forEach(w => w());
    this._unEsc();
    this._clearMarks();
    document.querySelectorAll('.outis-highlight-click').forEach(e => e.classList.remove('outis-highlight-click'));
    this.tip.remove();
    document.body.classList.remove('tour-active');
    this._draft.release();
    if (_active === this) _active = null;
  }
}

/**
 * Run a guided tour. Resolves 'done' | 'cancel' | 'continue' | 'unavailable'.
 * opts: steps, window (selector), open(), openFail, notify(text), say(text), doneText,
 *   clearComposer (default true), intro(tour), onFinish(), continuePrompt {text, label},
 *   outline, haloAlways (default true), stream, arrow, skipMissing, advanceOnPress,
 *   beforeDelay (ms, default 160), stepGap (ms).
 * step: sel (comma list), text (HTML), placement 'center-above', before(), after(),
 *   extraSel, click 'only'|'also', enter, event, optional, noBack, prepare(tour) -> true|message,
 *   finishLabel, pulseNext, afterDelay, afterNext(tour).
 */
export async function runTour(opts) {
  const o = opts || {};
  if (_active) { _active.cancel(); _active.end(); }
  const ta = document.getElementById('message');
  if (o.clearComposer !== false && ta) {
    ta.value = '';
    ta.dispatchEvent(new Event('input', { bubbles: true }));
  }
  if (o.window) {
    let win = document.querySelector(o.window);
    if (!isVisible(win)) {
      try { o.open?.(); } catch (_) {}
      win = await waitForVisible(o.window, { timeout: o.openTimeout ?? 2000 });
    }
    if (!win) {
      if (o.openFail) o.notify?.(o.openFail);
      return 'unavailable';
    }
  }
  const tour = new Tour(o);
  _active = tour;
  let res = 'cancel';
  try {
    if (o.intro) await o.intro(tour);
    res = tour.cancelled ? 'cancel' : await tour.walk(o.steps || []);
    if (res === 'done' && o.continuePrompt) {
      const c = await tour.ask(o.continuePrompt.text, o.continuePrompt.label);
      if (c === 'continue' || c === 'cancel') res = c;
    }
    if (res === 'done' && o.onFinish) { try { o.onFinish(); } catch (_) {} }
  } finally {
    tour.end();
  }
  const say = typeof res === 'object' ? res.say : res === 'done' ? o.doneText : '';
  if (say && o.say) await o.say(say);
  return typeof res === 'object' ? 'done' : res;
}

export default { runTour, waitForVisible, isVisible, cancelActiveTour };
