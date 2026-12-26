const UNATTACHED_GRACE_MS = 2000;
const OFFSCREEN_CHECK_MS = 2000;
const OFFSCREEN_CHECK_MAX_MS = 30000;

class Spinner {
  constructor(message = "AI is processing", style = "right", animation = "spinner") {
    this.animations = {
      spinner: ['|', '/', '-', '\\'],
      wave: ['▁▂▃', '▂▃▄', '▃▄▅', '▄▅▆', '▅▆▅', '▆▅▄', '▅▄▃', '▄▃▂', '▃▂▁']
    };

    this.animation = animation;
    this.frames = this.animations[animation] || this.animations.spinner;
    this.message = message;
    this.style = style;
    this.isRunning = false;
    this.currentFrame = 0;
    this.intervalId = null;
    this.rafId = null;
    this.element = null;
    this._wpWasConnected = false;
    this._wpUnattachedSince = null;
    this._visHandler = null;
    this._io = null;
    this._offscreen = false;
    this._offscreenTimer = null;
  }

  /** Build spinner element. */
  createElement() {
    if (this.animation === 'sinewave') {
      return this._createSineWaveElement();
    }
    if (this.animation === 'whirlpool') {
      return this._createWhirlpoolElement();
    }
    const span = document.createElement('span');
    span.className = 'ai-spinner';
    span.style.cssText = 'font-family: monospace; white-space: pre;';
    this.element = span;
    this.updateDisplay();
    return span;
  }

  _createSineWaveElement() {
    const wrapper = document.createElement('span');
    wrapper.className = 'ai-spinner ai-spinner-sinewave';
    wrapper.style.cssText = 'font-family: monospace; white-space: pre; display: inline-flex; align-items: center; gap: 6px;';

    const canvas = document.createElement('canvas');
    canvas.width = 50;
    canvas.height = 18;
    canvas.style.cssText = 'display: inline-block; vertical-align: middle;';

    const msgSpan = document.createElement('span');
    msgSpan.textContent = this.message;
    this._msgSpan = msgSpan;

    if (this.style === 'left') {
      wrapper.appendChild(canvas);
      wrapper.appendChild(msgSpan);
    } else if (this.style === 'right') {
      wrapper.appendChild(msgSpan);
      wrapper.appendChild(canvas);
    } else {
      wrapper.appendChild(msgSpan);
    }

    this._canvas = canvas;
    this._ctx = canvas.getContext('2d');
    this._waveT = 0;
    this._wavePrev = performance.now();
    this.element = wrapper;
    return wrapper;
  }

  _drawSineWave() {
    if (!this.isRunning) return;
    const ctx = this._ctx;
    const W = this._canvas.width;
    const H = this._canvas.height;
    const midY = H / 2;
    const AMP = 7;
    const CYCLES = 2.5;
    const PAD = 3;
    const trackW = W - 2 * PAD;
    const BASE_SPEED = 0.44;
    const MIN_SPEED = 0.4;
    const MAX_SPEED = 2.5;

    const now = performance.now();
    const dt = (now - this._wavePrev) / 1000;
    this._wavePrev = now;

    const dotPhase = 0.5 * CYCLES * 2 * Math.PI + this._waveT;
    const norm = (1 + Math.sin(dotPhase)) / 2;
    const speedMul = MIN_SPEED + (MAX_SPEED - MIN_SPEED) * Math.pow(norm, 1.3);
    this._waveT += dt * BASE_SPEED * speedMul * CYCLES * 2 * Math.PI;

    ctx.clearRect(0, 0, W, H);

    ctx.beginPath();
    for (let i = 0; i <= 80; i++) {
      const frac = i / 80;
      const x = PAD + frac * trackW;
      const phase = frac * CYCLES * 2 * Math.PI + this._waveT;
      const y = midY + Math.sin(phase) * AMP;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.strokeStyle = 'rgba(156, 222, 242, 0.5)';
    ctx.lineWidth = 1.5;
    ctx.stroke();

    const cx = W / 2;
    const cPhase = 0.5 * CYCLES * 2 * Math.PI + this._waveT;
    const cy = midY + Math.sin(cPhase) * AMP;
    ctx.beginPath();
    ctx.arc(cx, cy, 1.5, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(156, 222, 242, 0.9)';
    ctx.fill();

    if (this.isRunning && !this._offscreen) this._requestFrame();
  }

  _createWhirlpoolElement() {
    const wrapper = document.createElement('span');
    wrapper.className = 'ai-spinner ai-spinner-whirlpool';
    wrapper.style.cssText = 'font-family: monospace; white-space: pre; display: inline-flex; align-items: center; gap: 6px;';

    const size = this._wpSize || 18;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    canvas.style.cssText = 'display: inline-block; vertical-align: middle;';

    const msgSpan = document.createElement('span');
    msgSpan.textContent = this.message;
    this._msgSpan = msgSpan;

    if (this.style === 'left') {
      wrapper.appendChild(canvas);
      wrapper.appendChild(msgSpan);
    } else if (this.style === 'right') {
      wrapper.appendChild(msgSpan);
      wrapper.appendChild(canvas);
    } else {
      wrapper.appendChild(canvas);
    }

    this._wpCanvas = canvas;
    this._wpCtx = canvas.getContext('2d');
    this._wpStartedAt = null;
    this.element = wrapper;
    return wrapper;
  }

  _drawWhirlpool() {
    if (!this.isRunning) return;
    const ctx = this._wpCtx;
    const W = this._wpCanvas.width;
    const H = this._wpCanvas.height;
    const cx = W / 2, cy = H / 2;
    const maxR = Math.min(W, H) / 2 - 1;
    const lw = W > 30 ? 3 : W > 20 ? 2 : 1.5;
    const TOTAL_TURNS = 2.7;
    const STEPS = 84;
    const LOOP_MS = 1100;
    if (!this._wpStartedAt) this._wpStartedAt = performance.now();
    const loop = ((performance.now() - this._wpStartedAt) % LOOP_MS) / LOOP_MS;
    const rot = loop * Math.PI * 2;

    if (!this._wpColors) {
      const s = getComputedStyle(document.documentElement);
      this._wpColors = {
        fg: s.getPropertyValue('--red').trim() || s.getPropertyValue('--fg').trim() || '#9cdef2',
        track: s.getPropertyValue('--border').trim() || '#355a66',
      };
    }
    const fg = this._wpColors.fg;
    const track = this._wpColors.track;

    function spiralPoint(frac) {
      const eased = Math.pow(frac, 0.82);
      const r = maxR * eased;
      const angle = frac * TOTAL_TURNS * Math.PI * 2 + rot;
      return { x: cx + Math.cos(angle) * r, y: cy + Math.sin(angle) * r };
    }

    ctx.clearRect(0, 0, W, H);

    ctx.beginPath();
    ctx.arc(cx, cy, maxR - lw / 2, 0, Math.PI * 2);
    ctx.strokeStyle = track;
    ctx.lineWidth = lw;
    ctx.globalAlpha = 0.35;
    ctx.stroke();
    ctx.globalAlpha = 1;

    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    for (let i = 1; i <= STEPS; i++) {
      const a = (i - 1) / STEPS;
      const b = i / STEPS;
      const p0 = spiralPoint(a);
      const p1 = spiralPoint(b);
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.strokeStyle = fg;
      ctx.lineWidth = lw * (0.52 + b * 0.32);
      ctx.globalAlpha = 0.12 + Math.pow(b, 1.8) * 0.72;
      ctx.stroke();
    }

    const head = spiralPoint(1);
    ctx.beginPath();
    ctx.arc(head.x, head.y, Math.max(1.05, lw * 0.48), 0, Math.PI * 2);
    ctx.fillStyle = fg;
    ctx.globalAlpha = 0.9;
    ctx.fill();
    ctx.globalAlpha = 1;

    // Self-stop when unseen: removed from DOM, or never inserted within grace.
    const connected = !!(this.element && this.element.isConnected);
    if (connected) {
      this._wpWasConnected = true;
      this._wpUnattachedSince = null;
    } else if (!this._wpWasConnected) {
      if (this._wpUnattachedSince === null) this._wpUnattachedSince = performance.now();
      if (performance.now() - this._wpUnattachedSince > UNATTACHED_GRACE_MS) {
        this.stop();
        return;
      }
    }

    if (connected || !this._wpWasConnected) {
      if (!this._offscreen) this._requestFrame();
    } else {
      this.stop();
    }
  }

  /** Arm next frame; rafId cleared on entry = truthful "frame pending" flag. */
  _requestFrame() {
    this.rafId = requestAnimationFrame(() => {
      this.rafId = null;
      if (this.animation === 'sinewave') this._drawSineWave();
      else this._drawWhirlpool();
    });
  }

  /** Pause drawing while tab hidden; listener owned by start()/stop(). */
  _armVisibilityPause() {
    if (this._visHandler) return;
    this._visHandler = () => {
      if (document.hidden) {
        if (this.rafId) {
          cancelAnimationFrame(this.rafId);
          this.rafId = null;
        }
      } else if (this.isRunning && !this.rafId && !this._offscreen) {
        this._wavePrev = performance.now();
        this._requestFrame();
      }
    };
    document.addEventListener('visibilitychange', this._visHandler);
    this._armViewPause();
  }

  /** Pause drawing while attached but not rendered (hidden window, display:none, scrolled away). */
  _armViewPause() {
    if (this._io || typeof IntersectionObserver !== 'function' || !this.element) return;
    this._offscreen = false;
    this._io = new IntersectionObserver((entries) => {
      const e = entries[entries.length - 1];
      if (!e || !this.isRunning) return;
      if (e.isIntersecting) {
        this._offscreen = false;
        this._clearOffscreenCheck();
        if (!this.rafId && !document.hidden) {
          this._wavePrev = performance.now();
          this._requestFrame();
        }
      } else if (this.element && this.element.isConnected) {
        this._wpWasConnected = true;
        this._offscreen = true;
        if (this.rafId) {
          cancelAnimationFrame(this.rafId);
          this.rafId = null;
        }
        this._scheduleOffscreenCheck();
      }
    });
    this._io.observe(this.element);
  }

  /** Paused spinner removed from DOM: stop (no frame left to notice). */
  _scheduleOffscreenCheck(wait = OFFSCREEN_CHECK_MS) {
    this._clearOffscreenCheck();
    this._offscreenTimer = setTimeout(() => {
      this._offscreenTimer = null;
      if (!this.isRunning || !this._offscreen) return;
      if (!this.element || !this.element.isConnected) this.stop();
      else this._scheduleOffscreenCheck(Math.min(wait * 2, OFFSCREEN_CHECK_MAX_MS));
    }, wait);
  }

  _clearOffscreenCheck() {
    if (this._offscreenTimer) clearTimeout(this._offscreenTimer);
    this._offscreenTimer = null;
  }

  _disarmVisibilityPause() {
    if (this._io) {
      this._io.disconnect();
      this._io = null;
    }
    this._offscreen = false;
    this._clearOffscreenCheck();
    if (!this._visHandler) return;
    document.removeEventListener('visibilitychange', this._visHandler);
    this._visHandler = null;
  }

  updateDisplay() {
    if (!this.element) return;

    const frame = this.frames[this.currentFrame % this.frames.length];

    let display = '';
    if (this.style === "left") {
      display = `${frame} ${this.message}`;
    } else if (this.style === "right") {
      display = `${this.message} ${frame}`;
    } else {
      display = this.message;
    }

    this.element.innerHTML = display;
  }

  start(speed = 150) {
    if (this.isRunning) return;
    this.isRunning = true;

    if (this.animation === 'sinewave') {
      this._wavePrev = performance.now();
      this._armVisibilityPause();
      this._drawSineWave();
      return;
    }

    if (this.animation === 'whirlpool') {
      this._wpStartedAt = performance.now();
      this._wpUnattachedSince = null;
      this._armVisibilityPause();
      this._drawWhirlpool();
      return;
    }

    this.currentFrame = 0;
    this.intervalId = setInterval(() => {
      this.currentFrame++;
      this.updateDisplay();
    }, speed);
  }

  stop() {
    this.isRunning = false;
    if (this.intervalId) {
      clearInterval(this.intervalId);
      this.intervalId = null;
    }
    if (this.rafId) {
      cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    this._disarmVisibilityPause();
  }

  /** Update message while running. */
  updateMessage(newMessage) {
    this.message = newMessage;
    if ((this.animation === 'sinewave' || this.animation === 'whirlpool') && this._msgSpan) {
      this._msgSpan.textContent = newMessage;
    } else {
      this.updateDisplay();
    }
  }

  /** Update label text. */
  updateLabel(newMessage) {
    this.message = newMessage;
    if (this._msgSpan) {
      this._msgSpan.textContent = newMessage;
    } else {
      this.updateDisplay();
    }
  }

  destroy() {
    this.stop();
    if (this.element && this.element.parentNode) {
      this.element.parentNode.removeChild(this.element);
    }
    this.element = null;
  }
}

export function create(message, style = "right", animation = "wave") {
  return new Spinner(message, style, animation);
}

/**
* Standalone whirlpool circle spinner.
* Returns { element, start(), stop(), destroy() }.
*/
export function createWhirlpool(size = 24) {
  const sp = new Spinner('', 'clean', 'whirlpool');
  sp._wpSize = size;
  const el = sp.createElement();
  const wrap = document.createElement('div');
  wrap.className = 'spinner-whirlpool';
  wrap.style.cssText = `width:${size}px;height:${size}px;margin:8px auto;`;
  wrap.appendChild(el);
  sp.start();
  return { element: wrap, stop: () => sp.stop(), destroy: () => sp.destroy() };
}

/**
* Inline loading row: label + whirlpool. Returns detached element;
* spinner self-stops once removed, no cleanup needed.
*/
export function createLoadingRow(text = 'Loading…', size = 16) {
  const sp = new Spinner('', 'clean', 'whirlpool');
  sp._wpSize = size;
  const canvas = sp.createElement();
  const row = document.createElement('div');
  row.className = 'lib-loading-row';
  const label = document.createElement('span');
  label.textContent = text;
  row.appendChild(label);
  row.appendChild(canvas);
  sp.start();
  return row;
}

export { Spinner };

const spinnerModule = { create, createWhirlpool, createLoadingRow, Spinner };
export default spinnerModule;
