import { maskCodeThinkTags, unmaskCodeThinkTags } from '../ui/widgets/markdown.js';

const AUXILIARY = '.thinking-section, .sources-section, .msg-footer, .code-copy-btn';
const STRUCTURE = 'ul, ol, li, table, tr, th, td, pre, code, h1, h2, h3, h4, h5, h6, blockquote, strong, em';
const EMPTY = '["",[],[]]';
const normalize = text => text.replace(/\s+/g, ' ').trim();

/** What a step opens: 'now' = next bubble; 'text' = next bubble once it writes (answer gates may stay silent);
    '' = same bubble (round 1, status steps, a cut answer going on). */
export function continuationRound(event) {
  if (!event || event.type !== 'agent_step') return '';
  const round = Number(event.round);
  if (!Number.isInteger(round) || round <= 1 || event.stage === 'length_continue') return '';
  return event.stage ? 'text' : 'now';
}

function signature(root, live) {
  const doc = root.ownerDocument;
  const view = doc.defaultView;
  function included(el) {
    if (el.closest(AUXILIARY)) return false;
    for (let parent = el; parent; parent = parent.parentElement) {
      if (parent.hidden || parent.getAttribute('aria-hidden') === 'true') return false;
      if (parent.tagName === 'DETAILS' && !parent.open && !parent.querySelector('summary')?.contains(el)) return false;
      if (live) {
        const style = view.getComputedStyle(parent);
        if (style.display === 'none' || style.visibility === 'hidden' || style.visibility === 'collapse' || style.opacity === '0') return false;
      }
    }
    return !live || (el.isConnected && el.getClientRects().length > 0);
  }
  let text = '';
  const walker = doc.createTreeWalker(root, 4);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!included(node.parentElement)) continue;
    if (live && node.textContent.trim()) {
      const range = doc.createRange();
      range.selectNodeContents(node);
      if (!range.getClientRects().length) continue;
    }
    text += node.textContent;
  }
  const targets = [...root.querySelectorAll('a[href], img[src]')]
    .filter(included)
    .map(el => [el.tagName, el.getAttribute('href') || el.getAttribute('src'), normalize(el.textContent), el.getAttribute('alt') || '']);
  const structure = [...root.querySelectorAll(STRUCTURE)].filter(included).map(el => el.tagName);
  return JSON.stringify([normalize(text), targets, structure]);
}

export function createTurnRendering({ root, start }) {
  let renderOwner = 'streamed';
  let structuredBody = null;

  // Unscoped prose never overrides structured answer.
  function accepts(event) {
    if (start.parentNode !== root) return false;
    if (event.render_owner === 'streamed' && event.replacement_scope === 'turn'
        && (event.type === 'final_response' || (event.delta && !event.thinking))) {
      renderOwner = 'streamed';
      structuredBody = null;
    }
    if (event.type === 'final_response') {
      const incoming = event.render_owner || 'streamed';
      if (!['streamed', 'structured'].includes(incoming)) return false;
      if (renderOwner === 'structured' && incoming !== 'structured') return false;
      renderOwner = incoming;
      return true;
    }
    return renderOwner === 'streamed' && (!event.render_owner || event.render_owner === 'streamed');
  }

  function elements() {
    if (start.parentNode !== root) return [];
    const result = [];
    for (let node = start.nextSibling; node; node = node.nextSibling) {
      if (node.nodeType === 8 && /^(live|canonical)-stream-turn$/.test(node.data)) break;
      if (node.nodeType !== 1) continue;
      if (node.matches('.msg-user-steer, .chat-queued-bubble-host')) continue;
      if (node.matches('.msg-user')) break;
      result.push(node);
    }
    return result;
  }

  function bodies() {
    return elements().filter(node => node.matches('.msg-ai')).map(node => node.querySelector('.body')).filter(Boolean);
  }

  function removeAnswer(body) {
    const retained = [...body.querySelectorAll('.thinking-section, .sources-section')]
      .filter(el => !el.parentElement.closest(AUXILIARY));
    const holder = body.closest('.msg-ai');
    if (retained.length) {
      body.replaceChildren(...retained);
      holder.dataset.raw = '';
      holder.querySelector('.msg-footer')?.remove();
    } else {
      holder.remove();
    }
  }

  function settle() {
    const candidates = bodies();
    if (renderOwner === 'structured' && candidates.includes(structuredBody)) {
      candidates.filter(body => body !== structuredBody).forEach(removeAnswer);
    }
    for (const element of elements()) {
      element.classList.remove('streaming');
      element.querySelectorAll('.streaming').forEach(node => node.classList.remove('streaming'));
    }
  }

  function expected(html) {
    const fragment = root.ownerDocument.createElement('div');
    fragment.innerHTML = html;
    return signature(fragment, false);
  }

  function isVisible(body, html) {
    const wanted = expected(html);
    return wanted !== EMPTY && bodies().includes(body) && signature(body, true) === wanted;
  }

  /** Bubble that shows the saved row's last part; null = not on screen yet, or the row replaces the turn. */
  function savedAnswerBody(saved) {
    const meta = saved?.metadata || {};
    if (renderOwner === 'structured' || meta.replacement_scope === 'turn') return null;
    const parts = (Array.isArray(meta.round_texts) ? meta.round_texts : [])
      .filter(text => proseKey(text) || /\S/.test(String(text || '').replace(THINK_BLOCK, ''))).length || 1;
    const shown = bodies().filter(hasAnswer);
    return shown.length >= parts ? shown[shown.length - 1] : null;
  }

  function hasAnswer(body) {
    if (body.closest('.msg-ai').style.display === 'none') return false;
    return !!visibleProse(body).trim()
      || [...body.querySelectorAll('img, iframe, video, audio')].some(el => !el.closest(AUXILIARY));
  }

  function thinkingBoxes(body) {
    return [...body.querySelectorAll('.thinking-section')].filter(el => !el.parentElement.closest(AUXILIARY));
  }

  function joinedThinking(body) {
    const boxes = thinkingBoxes(body);
    const inner = boxes[0]?.querySelector('.thinking-content-inner');
    if (!inner) return boxes;
    boxes.splice(1).forEach(box => {
      inner.append(...(box.querySelector('.thinking-content-inner')?.childNodes || []));
      box.remove();
    });
    return boxes;
  }

  function placeThinking(body, boxes) {
    const sources = body.querySelector(':scope > .sources-section');
    if (sources) sources.after(...boxes); else body.prepend(...boxes);
  }

  function newThinking(body, html) {
    if (!html.includes('thinking-section')) return false;
    const next = root.ownerDocument.createElement('div');
    next.innerHTML = html;
    const words = el => normalize(thinkingBoxes(el).map(box => box.querySelector('.thinking-content-inner')?.textContent || '').join(' '));
    return words(next) !== words(body);
  }

  function render({ body, html, raw, messageId, render_owner = renderOwner, replacement_scope, dedupe = true }) {
    const candidates = bodies();
    if (!candidates.includes(body)) return { changed: false, accepted: false };
    if (!accepts({ type: 'final_response', render_owner, replacement_scope })) return { changed: false, accepted: false };
    const wanted = expected(html);
    const changed = !isVisible(body, html) || newThinking(body, html);
    if (changed) {
      const thinking = joinedThinking(body);
      body.innerHTML = html;
      if (!body.querySelector('.thinking-section')) placeThinking(body, thinking);
    } else if (messageId && thinkingBoxes(body).length > 1) {
      placeThinking(body, joinedThinking(body));
    }
    const holder = body.closest('.msg-ai');
    holder.dataset.raw = raw;
    if (messageId) holder.dataset.dbId = messageId;
    if (wanted !== EMPTY || replacement_scope === 'turn') {
      for (const other of candidates) {
        if (other === body || (renderOwner !== 'structured' && replacement_scope !== 'turn'
            && (!dedupe || signature(other, true) !== wanted))) continue;
        removeAnswer(other);
      }
    }
    const accepted = isVisible(body, html);
    if (accepted && renderOwner === 'structured') {
      structuredBody = body;
      settle();
    }
    return { changed, accepted };
  }

  function findRound(text, current) {
    const key = proseKey(text);
    const marked = pendingHolders().find(holder => holder._retractKey === key);
    if (marked) return marked;
    for (const body of bodies()) {
      const holder = body.closest('.msg-ai');
      if (holder._retracted && !holder.dataset.retractPending) continue;
      if (holder === current) continue;
      if (proseMatches(body, text)) return holder;
    }
    return null;
  }

  function collapse(holder) {
    if (holder._retracted) return;
    const body = holder.querySelector('.body');
    if (!body) return;
    const retained = [...body.querySelectorAll('.thinking-section, .sources-section')]
      .filter(el => !el.parentElement.closest(AUXILIARY));
    holder._retracted = { nodes: [...body.childNodes], display: holder.style.display };
    body.replaceChildren(...retained.map(el => el.cloneNode(true)));
    holder.classList.add('msg-retracted');
    if (!retained.length) {
      holder.style.display = 'none';
      const above = holder.previousElementSibling;
      if (above && above.classList.contains('agent-thread')) above.classList.remove('has-bottom');
    }
  }

  function restore(holder) {
    const saved = holder._retracted;
    if (!saved) return;
    holder.querySelector('.body')?.replaceChildren(...saved.nodes);
    holder.style.display = saved.display;
    holder.classList.remove('msg-retracted');
    holder._retracted = null;
  }

  function retract(text, { pending = false, current = null } = {}) {
    const holder = findRound(text, pending ? null : current);
    if (!holder) return null;
    if (pending) {
      holder.dataset.retractPending = '1';
      holder._retractKey = proseKey(text);
      return holder;
    }
    delete holder.dataset.retractPending;
    collapse(holder);
    if (holder._retracted) holder._retracted.nodes = [];
    return holder;
  }

  function pendingHolders() {
    return elements().filter(node => node.matches('.msg-ai') && node.dataset.retractPending);
  }

  function collapsePending(current) {
    pendingHolders().filter(holder => holder !== current).forEach(collapse);
  }

  function restorePending() {
    pendingHolders().forEach(holder => {
      delete holder.dataset.retractPending;
      restore(holder);
    });
  }

  return {
    isVisible, render, accepts, settle, savedAnswerBody, hasAnswer,
    retract, collapsePending, restorePending,
    hasPendingRetract: () => pendingHolders().length > 0,
  };
}

const THINK_BLOCK = /<\s*(think(?:ing)?|thought)\b[^>]*>[\s\S]*?(?:<\/\s*\1\s*>|$)/gi;

function proseKey(text) {
  return lettersOf(unmaskCodeThinkTags(maskCodeThinkTags(text).replace(THINK_BLOCK, ' ')));
}

function lettersOf(text) {
  return String(text || '')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '');
}

function visibleProse(body) {
  let text = '';
  const walker = body.ownerDocument.createTreeWalker(body, 4);
  while (walker.nextNode()) {
    const parent = walker.currentNode.parentElement;
    if (parent && parent.closest(AUXILIARY)) continue;
    text += ' ' + walker.currentNode.textContent;
  }
  return text;
}

export function proseMatches(body, text) {
  return sameKey(lettersOf(visibleProse(body)), proseKey(text));
}

export function sameProse(shown, text) {
  return sameKey(proseKey(shown), proseKey(text));
}

function sameKey(got, want) {
  if (!want || !got) return false;
  if (want === got) return true;
  const [shorter, longer] = want.length <= got.length ? [want, got] : [got, want];
  return shorter.length >= 24 && shorter.length >= longer.length * 0.8 && longer.startsWith(shorter);
}
