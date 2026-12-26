import { apiJson } from '../ui/boot/http.js';
import { clamp } from '../ui/widgets/placement.js';
(function() {
  document.addEventListener('keydown', function(e) {
    if (e.key !== 'Escape' || e.defaultPrevented) return;
    var t = e.target;
    if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return;
    var menu = document.getElementById('export-menu');
    if (menu && menu.classList.contains('open')) {
      menu.classList.remove('open');
      var bookmark = menu.closest('.export-bookmark');
      if (bookmark) bookmark.classList.remove('is-open');
      var button = document.getElementById('btn-export');
      if (button) button.setAttribute('aria-expanded', 'false');
      return;
    }
    try { window.close(); } catch (err) {}
    setTimeout(function() { if (!window.closed) history.back(); }, 50);
  });

  var exportBtn = document.getElementById('btn-export');
  var exportMenu = document.getElementById('export-menu');
  var exportBookmark = exportBtn && exportBtn.closest('.export-bookmark');
  function setExportMenuOpen(open) {
    if (!exportMenu || !exportBtn) return;
    exportMenu.classList.toggle('open', open);
    exportBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (exportBookmark) exportBookmark.classList.toggle('is-open', open);
  }
  if (exportBtn && exportMenu) {
    exportBtn.addEventListener('click', function(e) {
      e.stopPropagation();
      setExportMenuOpen(!exportMenu.classList.contains('open'));
    });
    document.addEventListener('click', function() { setExportMenuOpen(false); });
  }

  var pdfBtn = document.getElementById('btn-pdf');
  if (pdfBtn) pdfBtn.addEventListener('click', function() {
    setExportMenuOpen(false);
    window.print();
  });

  var htmlBtn = document.getElementById('btn-html');
  if (htmlBtn) htmlBtn.addEventListener('click', function() {
    setExportMenuOpen(false);
    var exportedDocument = document.documentElement.cloneNode(true);
    var exportedToolbar = exportedDocument.querySelector('.toolbar .dropdown');
    if (exportedToolbar) exportedToolbar.remove();
    exportedDocument.querySelectorAll('[data-export-drop], #btn-restore-images').forEach(function(el) { el.remove(); });
    // MathML alone needs no stylesheet or fonts
    exportedDocument.querySelectorAll('.katex-html, link[href*="/katex/"], script[src*="/katex/"]').forEach(function(el) { el.remove(); });
    var blob = new Blob(['<!DOCTYPE html>\n' + exportedDocument.outerHTML], { type: 'text/html' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = document.title.replace(/[^a-z0-9]+/gi, '-').substring(0, 60) + '.html';
    a.click();
  });

  var hideToolbarBtn = document.getElementById('btn-hide-toolbar');
  if (hideToolbarBtn) hideToolbarBtn.addEventListener('click', function() {
    setExportMenuOpen(false);
    var toolbar = exportBtn && exportBtn.closest('.toolbar');
    if (toolbar) toolbar.style.display = 'none';
  });

  var __config = {};
  try {
    var cfgEl = document.getElementById('report-config');
    if (cfgEl) __config = JSON.parse(cfgEl.textContent || '{}') || {};
  } catch (err) { __config = {}; }
  var __spareImages = Array.isArray(__config.spares) ? __config.spares.slice() : [];

  function __watchImage(img) {
    var wrap = img.closest('[data-img-url]') || img.parentElement;
    var gone = function() { if (wrap) wrap.style.display = 'none'; };
    img.addEventListener('error', gone);
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) gone();
  }
  document.querySelectorAll('[data-img-url] img').forEach(__watchImage);

  function __applyImagePalette(url) {
    if (!url) return;
    var probe = new Image();
    probe.crossOrigin = 'anonymous';
    probe.onload = function() {
      try {
        var canvas = document.createElement('canvas');
        canvas.width = 32; canvas.height = 32;
        var ctx = canvas.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(probe, 0, 0, 32, 32);
        var pixels = ctx.getImageData(0, 0, 32, 32).data;
        var r = 0, g = 0, b = 0, weight = 0;
        for (var i = 0; i < pixels.length; i += 4) {
          if (pixels[i + 3] < 180) continue;
          var hi = Math.max(pixels[i], pixels[i + 1], pixels[i + 2]);
          var lo = Math.min(pixels[i], pixels[i + 1], pixels[i + 2]);
          var saturation = hi ? (hi - lo) / hi : 0;
          if (saturation < 0.2 || hi < 35 || lo > 235) continue;
          var pixelWeight = 0.5 + saturation;
          r += pixels[i] * pixelWeight;
          g += pixels[i + 1] * pixelWeight;
          b += pixels[i + 2] * pixelWeight;
          weight += pixelWeight;
        }
        if (weight < 8) return;
        r = Math.round(r / weight); g = Math.round(g / weight); b = Math.round(b / weight);
        var dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        var luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b;
        var target = dark ? 178 : 112;
        var scale = clamp(target / Math.max(1, luminance), 0.65, 1.8);
        r = clamp(Math.round(r * scale), 0, 255);
        g = clamp(Math.round(g * scale), 0, 255);
        b = clamp(Math.round(b * scale), 0, 255);
        var root = document.documentElement.style;
        root.setProperty('--accent', 'rgb(' + r + ',' + g + ',' + b + ')');
        root.setProperty('--accent-light', 'rgb(' +
          Math.min(255, r + 32) + ',' + Math.min(255, g + 32) + ',' + Math.min(255, b + 32) + ')');
        root.setProperty('--accent-bg', 'rgba(' + r + ',' + g + ',' + b + ',0.08)');
        root.setProperty('--aurora-a', 'rgba(' + r + ',' + g + ',' + b + ',0.12)');
      } catch (err) { /* cross-origin: keep palette */ }
    };
    probe.src = url;
  }

  var heroWrap = document.querySelector('.hero-image[data-img-url]');
  if (heroWrap) __applyImagePalette(heroWrap.dataset.imgUrl);

  function __persistHide(url) {
    if (!__config.hideUrl || !url) return;
    fetch(__config.hideUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url: url }),
    }).catch(function(err) { console.warn('hide-image POST failed', err); });
  }

  function __syncRerollAvailability() {
    if (__spareImages.length) return;
    document.querySelectorAll('.img-reroll-btn').forEach(function(b) { b.disabled = true; });
  }

  document.querySelectorAll('.img-hide-btn').forEach(function(btn) {
    btn.addEventListener('click', function(e) {
      e.preventDefault(); e.stopPropagation();
      var wrap = btn.closest('[data-img-url]');
      if (!wrap) return;
      var url = wrap.dataset.imgUrl;
      wrap.classList.add('fading');
      setTimeout(function() { wrap.remove(); }, 280);
      __persistHide(url);
    });
  });

  document.querySelectorAll('.img-reroll-btn').forEach(function(btn) {
    btn.addEventListener('click', function(e) {
      e.preventDefault(); e.stopPropagation();
      if (btn.dataset._busy === '1') return;
      var wrap = btn.closest('[data-img-url]');
      if (!wrap) return;
      var pool = __spareImages;
      if (pool.length === 0) { btn.disabled = true; return; }
      var img = wrap.querySelector('img');
      if (!img) return;
      btn.dataset._busy = '1';
      var oldUrl = wrap.dataset.imgUrl;
      var newUrl = pool.shift();
      btn.classList.add('spinning');
      var probe = new Image();
      var done = false;
      var finish = function(ok) {
        if (done) return; done = true;
        btn.classList.remove('spinning');
        delete btn.dataset._busy;
        if (ok) {
          img.src = newUrl;
          wrap.dataset.imgUrl = newUrl;
          wrap.style.display = '';
          if (wrap.classList.contains('hero-image')) __applyImagePalette(newUrl);
          __persistHide(oldUrl);
        } else {
          __persistHide(newUrl);
          if (pool.length) btn.click();
        }
        __syncRerollAvailability();
      };
      probe.onload = function() { finish(true); };
      probe.onerror = function() { finish(false); };
      probe.src = newUrl;
    });
  });
  __syncRerollAvailability();

  var restoreBtn = document.getElementById('btn-restore-images');
  if (restoreBtn && __config.unhideUrl) {
    restoreBtn.addEventListener('click', function() {
      restoreBtn.disabled = true;
      restoreBtn.textContent = 'Restoring…';
      fetch(__config.unhideUrl, {
        method: 'POST', credentials: 'same-origin',
      }).then(function() { window.location.reload(); })
        .catch(function(err) {
          restoreBtn.disabled = false;
          restoreBtn.textContent = 'Failed — retry?';
          console.warn('unhide-images POST failed', err);
        });
    });
  }

  // Mermaid from draft, loaded on demand (same-origin, CSP-ok). securityLevel strict: no HTML labels / click
  // handlers.
  function __chartColor() {
    try {
      var c = getComputedStyle(document.body).getPropertyValue('--accent').trim();
      if (/^#[0-9a-f]{6}$/i.test(c)) return c;
      var m = /rgb\((\d+),\s*(\d+),\s*(\d+)/.exec(c);
      if (m) return '#' + [m[1], m[2], m[3]].map(function(v) { return ('0' + parseInt(v, 10).toString(16)).slice(-2); }).join('');
    } catch (err) {}
    return '#b4513a';
  }
  var mermaidBlocks = document.querySelectorAll('pre.mermaid');
  if (mermaidBlocks.length) {
    var mermaidScript = document.createElement('script');
    mermaidScript.src = '/static/lib/mermaid.min.js';
    mermaidScript.onerror = function() { document.documentElement.dataset.mermaid = 'error'; };
    mermaidScript.onload = function() {
      try {
        var dark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
        window.mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', theme: dark ? 'dark' : 'default',
          themeVariables: { xyChart: { backgroundColor: 'transparent', plotColorPalette: __chartColor() }, background: 'transparent' } });
        window.mermaid.run({ nodes: mermaidBlocks }).then(function() {
          document.documentElement.dataset.mermaid = 'done';
        }).catch(function(err) {
          document.documentElement.dataset.mermaid = 'error';
          console.warn('mermaid render failed', err);
        });
      } catch (err) { console.warn('mermaid unavailable', err); }
    };
    document.head.appendChild(mermaidScript);
  }

  if (document.querySelector('.ody-math-pending')) {
    import('../ui/widgets/markdown.js').then(function(md) { return md.renderMath(document); })
      .catch(function(err) { console.warn('maths unavailable', err); });
  }

  var tocLinks = document.querySelectorAll('.toc-sidebar nav a[href^="#"], .vr-toc a[href^="#"]');
  function scrollToHeading(target) {
    var start = window.pageYOffset || document.documentElement.scrollTop || document.body.scrollTop || 0;
    var toolbarOffset = 64;
    var maxTop = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    var destination = clamp(start + target.getBoundingClientRect().top - toolbarOffset, 0, maxTop);
    var distance = destination - start;
    if (Math.abs(distance) < 1) return;
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      window.scrollTo(0, destination);
      return;
    }
    var startedAt = null;
    var duration = 520;
    var step = function(timestamp) {
      if (startedAt === null) startedAt = timestamp;
      var progress = Math.min(1, (timestamp - startedAt) / duration);
      var eased = progress < 0.5
        ? 2 * progress * progress
        : 1 - Math.pow(-2 * progress + 2, 2) / 2;
      window.scrollTo(0, start + distance * eased);
      if (progress < 1) window.requestAnimationFrame(step);
    };
    window.requestAnimationFrame(step);
  }
  tocLinks.forEach(function(link) {
    link.addEventListener('click', function(e) {
      var id = link.getAttribute('href').slice(1);
      var target = document.getElementById(id);
      if (!target) return;
      e.preventDefault();
      scrollToHeading(target);
      history.replaceState(null, '', '#' + id);
    });
  });

  var mobileToc = document.getElementById('mobile-section-select');
  if (mobileToc) {
    mobileToc.addEventListener('change', function() {
      var target = document.getElementById(mobileToc.value);
      if (!target) return;
      scrollToHeading(target);
      history.replaceState(null, '', '#' + mobileToc.value);
    });
  }

  var tocMap = {};
  document.querySelectorAll('.toc-sidebar nav a[href^="#"]').forEach(function(link) {
    tocMap[link.getAttribute('href').slice(1)] = link;
  });
  var activeId = null;
  function setActive(id) {
    if (id === activeId) return;
    if (activeId && tocMap[activeId]) tocMap[activeId].classList.remove('active');
    if (id && tocMap[id]) tocMap[id].classList.add('active');
    if (id && mobileToc && mobileToc.value !== id) mobileToc.value = id;
    activeId = id;
  }
  var headings = document.querySelectorAll('.content h2[id], .content h3[id]');
  if (headings.length && 'IntersectionObserver' in window) {
    var visible = new Set();
    var io = new IntersectionObserver(function(entries) {
      entries.forEach(function(en) {
        if (en.isIntersecting) visible.add(en.target.id);
        else visible.delete(en.target.id);
      });
      var current = null;
      for (var i = 0; i < headings.length; i++) {
        if (visible.has(headings[i].id)) { current = headings[i].id; break; }
      }
      if (current) setActive(current);
    }, { rootMargin: '-10% 0px -75% 0px', threshold: 0 });
    headings.forEach(function(h) { io.observe(h); });
  }

  var progressBar = document.querySelector('.reading-progress-bar');
  var progressTicking = false;
  function updateReadingProgress() {
    if (!progressBar) return;
    var root = document.documentElement;
    var available = Math.max(1, root.scrollHeight - window.innerHeight);
    var current = window.pageYOffset || root.scrollTop || 0;
    progressBar.style.width = clamp(current / available * 100, 0, 100) + '%';
    progressTicking = false;
  }
  window.addEventListener('scroll', function() {
    if (!progressTicking) {
      progressTicking = true;
      window.requestAnimationFrame(updateReadingProgress);
    }
  }, { passive: true });
  updateReadingProgress();

  var chatBtn = document.getElementById('btn-chat-about');
  if (chatBtn) {
    chatBtn.addEventListener('click', function() {
      var researchId = chatBtn.dataset.researchId;
      if (!researchId) return;
      var origLabel = chatBtn.innerHTML;
      chatBtn.disabled = true;
      chatBtn.innerHTML = '<span>Creating chat…</span>';
      apiJson('/api/research/spinoff/' + encodeURIComponent(researchId), { method: 'POST' }).then(function(data) {
        if (!data || !data.session_id) {
          throw new Error('Server did not return a session id');
        }
        var url = '/#' + data.session_id;
        var opened = false;
        try {
          if (window.opener && !window.opener.closed) {
            window.opener.location.href = url;
            window.opener.location.reload();
            window.opener.focus();
            opened = true;
            window.close();
          }
        } catch (e) { /* cross-origin or detached opener */ }
        if (!opened) {
          var w = window.open(url, '_blank');
          if (w) {
            chatBtn.disabled = false;
            chatBtn.innerHTML = '<span>Chat opened in new tab</span>';
          } else {
            window.location.href = url;
            window.location.reload();
          }
        }
      }).catch(function(err) {
        chatBtn.disabled = false;
        chatBtn.innerHTML = origLabel;
        console.warn('[report] chat spinoff', err);
        var msg = err && err.message && !/^HTTP \d{3}$|fetch|network/i.test(err.message) ? err.message : '';
        var note = document.getElementById('btn-chat-about-error');
        if (!note) {
          note = document.createElement('span');
          note.id = 'btn-chat-about-error';
          note.setAttribute('role', 'alert');
          note.style.cssText = 'display:block;margin-top:6px;color:var(--color-error, #e06c75);font-size:0.85em;';
          chatBtn.insertAdjacentElement('afterend', note);
        }
        note.textContent = 'Could not start the chat.' + (msg ? ' ' + msg : ' Try again.');
      });
    });
  }
})();

(function() {
  var config = {};
  try {
    var cfgEl = document.getElementById('report-config');
    if (cfgEl) config = JSON.parse(cfgEl.textContent || '{}') || {};
  } catch (err) { config = {}; }
  var form = document.getElementById('rewrite-form');
  if (!form) return;
  if (!config.rewriteUrl) {
    var holder = form.closest('[data-export-drop]');
    if (holder) holder.remove();
    return;
  }
  var status = document.getElementById('rewrite-status');
  var submit = form.querySelector('button[type="submit"]');
  form.addEventListener('submit', function(e) {
    e.preventDefault();
    var spec = {};
    ['format', 'style', 'length'].forEach(function(k) {
      var el = form.querySelector('select[name="' + k + '"]');
      if (el && el.value) spec[k] = el.value;
    });
    var body = { spec: spec, use_comments: true };
    if (config.fromDraftId) body.from_draft_id = config.fromDraftId;
    if (submit) submit.disabled = true;
    if (status) status.textContent = 'Starting…';
    apiJson(config.rewriteUrl, { body: body }).then(function() {
      if (status) status.textContent = 'Writing the new draft. Follow it in the research; it opens as the latest draft when done.';
    }).catch(function(err) {
      if (submit) submit.disabled = false;
      if (status) status.textContent = 'Not started: ' + err.message;
    });
  });
})();

if (document.body.classList.contains('category-comparison')) {
  const pos = /^(yes|excellent|best|great|strong|fast|high|superior|winner|free|unlimited|native|full|advanced|built[- ]in|✓|✅|⭐)/i;
  const neg = /^(no|none|poor|weak|slow|low|limited|lacking|missing|basic|minimal|✗|❌|N\/A$)/i;
  const mid = /^(moderate|average|fair|partial|some|decent|okay|mixed|varies|depends)/i;
  document.querySelectorAll('.content table td').forEach(td => {
    if (td.cellIndex === 0) return;
    const t = td.textContent.trim();
    if (pos.test(t)) td.classList.add('cmp-pos');
    else if (neg.test(t)) td.classList.add('cmp-neg');
    else if (mid.test(t)) td.classList.add('cmp-mid');
  });
}
