(function () {
  'use strict';

  var ROW_SELECTOR = '#chats-window .list-item';

  var NESTED_INTERACTIVE =
    'a[href],button,input,select,textarea,[contenteditable="true"],[tabindex]:not([tabindex="-1"])';

  function enhanceRow(el) {
    if (!el || el.nodeType !== 1 || el.dataset.a11yEnhanced === '1') return;
    var tag = el.tagName;
    if (tag === 'BUTTON' || tag === 'A' || tag === 'INPUT' ||
        tag === 'SELECT' || tag === 'TEXTAREA') return;

    el.dataset.a11yEnhanced = '1';
    if (!el.hasAttribute('tabindex')) el.setAttribute('tabindex', '0');
    el.setAttribute('data-a11y-activatable', '1');

    if (!el.querySelector(NESTED_INTERACTIVE) && !el.hasAttribute('role')) {
      el.setAttribute('role', 'button');
    }

    if (!el.getAttribute('aria-label') &&
        !(el.textContent || '').trim() &&
        el.getAttribute('title')) {
      el.setAttribute('aria-label', el.getAttribute('title'));
    }
  }

  function enhanceAll(root) {
    (root || document).querySelectorAll(ROW_SELECTOR).forEach(enhanceRow);
  }

  // ── Modal dialogs ───────────────────────────────────────────────
  var titleSeq = 0;
  var MODAL_KINDS = [
    {
      sel: '.modal-content',
      heading: '.modal-header h1, .modal-header h2, .modal-header h3, ' +
               '.modal-header h4, .modal-header h5, .modal-header h6'
    }
  ];
  var MODAL_SEL = MODAL_KINDS.map(function (k) { return k.sel; }).join(',');

  function enhanceModal(mc, headingSel) {
    if (!mc || mc.nodeType !== 1 || mc.dataset.a11yDialog === '1') return;
    mc.dataset.a11yDialog = '1';
    if (!mc.hasAttribute('role')) mc.setAttribute('role', 'dialog');
    if (!mc.hasAttribute('aria-modal')) mc.setAttribute('aria-modal', 'true');

    var heading = headingSel && mc.querySelector(headingSel);
    if (heading) {
      if (!heading.id) heading.id = 'a11y-modal-title-' + (++titleSeq);
      if (!mc.hasAttribute('aria-labelledby')) {
        mc.setAttribute('aria-labelledby', heading.id);
      }
      if (!heading.hasAttribute('aria-level')) heading.setAttribute('aria-level', '2');
    }
  }

  function enhanceModals(root) {
    var scope = root || document;
    MODAL_KINDS.forEach(function (k) {
      scope.querySelectorAll(k.sel).forEach(function (mc) { enhanceModal(mc, k.heading); });
    });
  }

  function headingSelFor(el) {
    for (var i = 0; i < MODAL_KINDS.length; i++) {
      if (el.matches(MODAL_KINDS[i].sel)) return MODAL_KINDS[i].heading;
    }
    return null;
  }

  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Enter' && e.key !== ' ' && e.key !== 'Spacebar') return;
    if (e.defaultPrevented) return;
    var el = e.target;
    if (!el || !el.matches || !el.matches('[data-a11y-activatable]')) return;
    e.preventDefault();
    el.click();
  });

  // ── Page Tab order follows the screen: top bar, dock stripes, chat, composer ───
  var REGIONS = [['#top-bar'], ['#dock-stripe-left'], ['#chat-container'], ['#dock-stripe-right']];
  var TABBABLE = 'a[href], button, input, select, textarea, summary, [contenteditable="true"], [tabindex]';
  var firstTab = true;

  function tabbable(el) {
    if (el.disabled || el.tabIndex < 0 || el.closest('[inert], [aria-hidden="true"]')) return false;
    if (el.checkVisibility) return el.checkVisibility({ checkVisibilityCSS: true });
    return !!el.offsetParent;
  }

  function pageOrder() {
    var groups = [];
    REGIONS.forEach(function (sels) {
      var roots = sels.map(function (s) { return document.querySelector(s); }).filter(Boolean);
      var left = Infinity;
      var items = [];
      roots.forEach(function (r) {
        var b = r.getBoundingClientRect();
        if (!b.width || !b.height) return;
        left = Math.min(left, b.left);
        if (r.matches(TABBABLE) && tabbable(r)) items.push(r);
        r.querySelectorAll(TABBABLE).forEach(function (el) { if (tabbable(el)) items.push(el); });
      });
      if (items.length) groups.push({ left: left, items: items });
    });
    groups.sort(function (a, b) { return a.left - b.left; });
    return groups.reduce(function (all, g) { return all.concat(g.items); }, []);
  }

  document.addEventListener('pointerdown', function () { firstTab = false; }, true);
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Tab') { firstTab = false; return; }
    if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.isComposing) return;
    var active = document.activeElement;
    var list = pageOrder();
    var next = null;
    if (firstTab && !e.shiftKey && active && active.id === 'message') {
      next = list[0];
    } else {
      var i = list.indexOf(active);
      if (i === -1) return;
      next = list[e.shiftKey ? i - 1 : i + 1];
    }
    firstTab = false;
    if (!next || next === active) return;
    e.preventDefault();
    try { next.focus(); } catch (_) { /* detached */ }
  });

  function init() {
    enhanceAll(document);
    enhanceModals(document);

    var chatsWin = document.getElementById('chats-window');
    if (chatsWin && 'MutationObserver' in window) {
      new MutationObserver(function (muts) {
        for (var i = 0; i < muts.length; i++) {
          var added = muts[i].addedNodes;
          for (var j = 0; j < added.length; j++) {
            var n = added[j];
            if (n.nodeType !== 1) continue;
            if (n.matches && n.matches(ROW_SELECTOR)) enhanceRow(n);
            if (n.querySelectorAll) enhanceAll(n);
          }
        }
      }).observe(chatsWin, { childList: true, subtree: true });
    }

    // Runtime-injected modals (body children); no deep observer.
    if ('MutationObserver' in window) {
      new MutationObserver(function (muts) {
        for (var i = 0; i < muts.length; i++) {
          var added = muts[i].addedNodes;
          for (var j = 0; j < added.length; j++) {
            var n = added[j];
            if (n.nodeType !== 1) continue;
            if (n.matches && n.matches(MODAL_SEL)) enhanceModal(n, headingSelFor(n));
            if (n.querySelector && n.querySelector(MODAL_SEL)) enhanceModals(n);
          }
        }
      }).observe(document.body, { childList: true });
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
