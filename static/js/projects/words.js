import { relTime } from '../ui/widgets/relTime.js';

export const STATE_WORDS = {
  todo: 'to do', running: 'in progress', checking: 'being checked', queued: 'waiting to start',
  needs_you: 'needs you', stuck: 'stuck', done: 'done', failed: 'failed', stopped: 'stopped',
};

/** Look key of a worker status: blocked = its turn ended on a card for the user. */
export function workerLook(status) { return status === 'blocked' ? 'needs_you' : (status || 'todo'); }

/** Word of a look key (the server's `state_words` win when given). */
export function stateWord(look, words = null) { return (words && words[look]) || STATE_WORDS[look] || look || ''; }

/** Word of a worker status. */
export function workerWord(status, words = null) { return stateWord(workerLook(status), words); }

/** "just now" / "4 min ago" / "2 h ago" / "3 d ago" of `iso`, against the server's `now` (+ time since it). */
export function ago(iso, now = null, fetched = 0) {
  const base = (now ? Date.parse(now) : Date.now()) + (fetched ? Date.now() - fetched : 0);
  return relTime(iso, base);
}

export default { STATE_WORDS, workerLook, stateWord, workerWord, ago };
