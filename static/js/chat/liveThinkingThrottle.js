// Trailing-edge coalescer for live thinking block (chat/index.js). One commit per `delay` ms, latest value. Timers
// injected for tests. update(value) queue; schedule commit if none pending flush() commit now; returns whether a
// commit happened cancel() drop timer and pending value; nothing lands later

export function stripLiveThinkingTags(text) {
  return String(text ?? '').replace(
    /<\/?(?:think(?:ing)?|thought)(?:\s+[^>]*)?>/gi,
    '',
  );
}

const THINKING_BOUNDARY_RE = /<\/?(?:(?:mm:)?think(?:ing)?|thought)(?:\s+[^>]*)?>|<\|channel>(?:thought|response)|<channel\|>/gi;
const DISPLAY_FILTER_BOUNDARY_RE = /\[\/?TOOL_CALL\]|```(?:create_document|documen(?:t)?)(?:\s|$)|```[\w-]+[ \t]*[\[{]|<(?:[\w]+:)?(?:tool_call|function_call)>|<invoke\b|<\s*\/?\s*[｜|]+\s*DSML\s*[｜|]+|(?:\[\s*)?\{\s*"function"\s*:|<\/?\|(?:assistant|assistan|user|system|tool|end)\|?>|(?:^|[\r\n])\s*(?:stdout|stderr|exit_code):/i;

function hasFreshMatch(text, regex, cursor) {
  regex.lastIndex = 0;
  for (const match of text.matchAll(regex)) {
    if (match.index + match[0].length > cursor) return true;
  }
  return false;
}

export function createThinkingAnalysisGate({ overlap = 512 } = {}) {
  let cursor = 0;

  return {
    shouldAnalyze(text) {
      const fullText = String(text ?? '');
      if (fullText.length < cursor) cursor = 0;
      const scanStart = Math.max(0, cursor - overlap);
      const hasBoundary = hasFreshMatch(fullText.slice(scanStart), THINKING_BOUNDARY_RE, cursor - scanStart);
      cursor = fullText.length;
      return hasBoundary;
    },
    reset() {
      cursor = 0;
    },
  };
}

export function createIncrementalDisplayProjector(filter, { overlap = 512 } = {}) {
  let projected = '';
  let boundaryTail = '';
  let rawLength = 0;
  let structuredTailHidden = false;

  return {
    append(delta, fullText) {
      const chunk = String(delta ?? '');
      const raw = String(fullText ?? '');
      if (raw.length < rawLength) this.reset();
      const boundaryProbe = boundaryTail + chunk;
      const boundaryMatch = !structuredTailHidden
        ? DISPLAY_FILTER_BOUNDARY_RE.exec(boundaryProbe)
        : null;
      if (boundaryMatch) {
        const boundaryStart = Math.max(0, raw.length - boundaryProbe.length + boundaryMatch.index);
        structuredTailHidden = true;
        projected = String(filter(raw.slice(0, boundaryStart)) ?? '');
      } else if (!structuredTailHidden) {
        projected += chunk;
      }
      boundaryTail = (boundaryTail + chunk).slice(-overlap);
      rawLength = raw.length;
      return projected;
    },
    current() {
      return projected;
    },
    reset() {
      projected = '';
      boundaryTail = '';
      rawLength = 0;
      structuredTailHidden = false;
    },
  };
}

export function createLiveThinkingThrottle(commit, {
  delay = 100,
  prepare = (value) => String(value ?? ''),
  schedule = (callback, ms) => setTimeout(callback, ms),
  cancel = (timer) => clearTimeout(timer),
} = {}) {
  let timer = null;
  let latest = null;
  let dirty = false;

  const commitLatest = () => {
    timer = null;
    if (!dirty) return false;
    dirty = false;
    commit(prepare(latest));
    return true;
  };

  return {
    update(value) {
      latest = value;
      dirty = true;
      if (timer === null) timer = schedule(commitLatest, delay);
    },
    flush() {
      if (timer !== null) {
        cancel(timer);
        timer = null;
      }
      return commitLatest();
    },
    cancel() {
      if (timer !== null) cancel(timer);
      timer = null;
      dirty = false;
    },
  };
}

export default createLiveThinkingThrottle;
