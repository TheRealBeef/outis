import { getSettings } from '../ui/boot/appConfig.js';
import { icon } from '../ui/widgets/icons.js';
import { loadPrefs, probeCaps, localVoices, chooseTts, describe } from './engines.js';
import { throwIfNotOk } from '../ui/boot/http.js';
import markdownModule from '../ui/widgets/markdown.js';
import { stripToolBlocks } from '../chat/render/textClean.js';

const URL_CACHE_MAX = 24;
const MIN_STREAM_SENTENCE = 15;
const MAX_PIECE = 400;
// Never spoken: code, maths markup, diagrams, images, buttons (Copy / Run), tables' "Show all"
const UNSPOKEN = 'pre, code[data-lang], .mermaid-container, .katex-mathml, svg, img, button, script, style, details > summary';
const BLOCKS = new Set(['P', 'LI', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'BLOCKQUOTE', 'TR', 'DIV', 'BR', 'HR', 'UL', 'OL', 'TABLE']);

/** Markdown answer -> text to speak: rendered to HTML in an inert document (nothing runs or loads),
 *  unspoken parts dropped, each block its own line. */
export function speakableText(markdown) {
    const { content } = markdownModule.extractThinkingBlocks(stripToolBlocks(String(markdown || '')));
    const doc = new DOMParser().parseFromString(`<body>${markdownModule.mdToHtml(content)}</body>`, 'text/html');
    doc.body.querySelectorAll(UNSPOKEN).forEach(el => el.remove());
    let out = '';
    const walk = (node) => {
        for (const child of node.childNodes) {
            if (child.nodeType === 3) out += child.data;
            else if (child.nodeType === 1) {
                walk(child);
                if (BLOCKS.has(child.tagName)) out += '\n';
                else if (child.tagName === 'TD' || child.tagName === 'TH') out += ', ';
            }
        }
    };
    walk(doc.body);
    return out.replace(/[ \t]+/g, ' ').replace(/ *\n[\s]*/g, '\n').trim();
}

/** Split a piece longer than ``max`` at spaces (no word cut unless one word is longer). */
export function splitLong(text, max = MAX_PIECE) {
    const out = [];
    let rest = text.trim();
    while (rest.length > max) {
        let at = rest.lastIndexOf(' ', max);
        if (at < max / 2) at = max;
        out.push(rest.slice(0, at).trim());
        rest = rest.slice(at).trim();
    }
    if (rest) out.push(rest);
    return out;
}

/** Sentences of plain text (keeps "e.g." / "1." / initials together). */
export function splitSentences(text) {
    const out = [];
    let current = '';
    for (let i = 0; i < text.length; i++) {
        const ch = text[i];
        current += ch;
        const next = text[i + 1];
        if ((ch === '.' || ch === '!' || ch === '?' || ch === '\n') && (next === undefined || /\s/.test(next))) {
            const lastWord = current.trim().split(/\s/).pop() || '';
            if (ch === '.' && (/^\d+\.$/.test(lastWord) || /^[A-Z][a-z]?\.$/.test(lastWord) || /^(e\.g|i\.e|etc|vs)\.$/i.test(lastWord))) continue;
            if (current.trim()) out.push(current.trim());
            current = '';
        }
    }
    if (current.trim()) out.push(current.trim());
    return out.flatMap(piece => splitLong(piece));
}

class AITTSManager {
    constructor() {
        this.currentAudio = null;
        this.isPlaying = false;
        this.isPaused = false;
        this.available = false;
        this.useBrowserTTS = false;
        this.browserVoice = '';
        this.playbackSpeed = 1;
        this._provider = 'disabled';
        this.choice = null;
        this.autoPlay = false;
        this.cache = new Map();

        this._queue = [];
        this._processing = false;
        this._runId = 0;
        this._stats = null;
        this._pref = null;

        this._streamSentencesSent = 0;
        this._streamActive = false;
        this._streamButton = null;
        this._streamResetFn = null;
        this._streamDebounceTimer = null;

        if (globalThis.speechSynthesis && typeof speechSynthesis.addEventListener === 'function') {
            speechSynthesis.addEventListener('voiceschanged', () => this._choose());
        }
        this.checkAvailability();
    }

    async checkAvailability() {
        try {
            try {
                const settings = await getSettings();
                if (settings.tts_enabled !== true) {
                    this.available = false;
                    this._provider = 'disabled';
                    syncReadAloudButtons();
                    return;
                }
            } catch {}
            const response = await fetch('/api/tts/stats', { credentials: 'same-origin' });
            this._stats = await response.json();
            this.playbackSpeed = this._stats.speed || 1;
            this._pref = await loadPrefs();
            this._choose();
        } catch (error) {
            console.error('Failed to check TTS availability:', error);
            this.available = false;
        }
    }

    _choose() {
        if (!this._stats) return;
        const voices = localVoices();
        this.choice = chooseTts(this._pref, this._stats, voices, probeCaps());
        this.available = this.choice.engine !== 'none';
        this.useBrowserTTS = this.choice.engine === 'device';
        this._provider = this.available ? this.choice.engine : 'disabled';
        this.browserVoice = (this._pref && this._pref.tts_device_voice) || '';
        if (typeof document !== 'undefined' && window.aiTTSManager === this) syncReadAloudButtons();
    }

    describe() { return describe(this.choice); }

    extractPlainText(content) { return speakableText(content); }

    _remember(key, url) {
        this.cache.set(key, url);
        while (this.cache.size > URL_CACHE_MAX) {
            const [oldKey, oldUrl] = this.cache.entries().next().value;
            this.cache.delete(oldKey);
            URL.revokeObjectURL(oldUrl);
        }
    }

    /** Server audio for one plain-text piece (blob URL). */
    async synthesize(plainText) {
        if (this.cache.has(plainText)) return this.cache.get(plainText);
        let response;
        try {
            response = await fetch('/api/tts/synthesize', {
                method: 'POST', credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    text: plainText, format: 'audio', session: window.sessionModule?.getCurrentSessionId?.() || '',
                }),
            });
        } catch (_) {
            throw new Error('The server is unreachable.');
        }
        if (response.status === 409) {
            this._stats = { ...(this._stats || {}), server: false };
            this._choose();
            return '__device__';
        }
        await throwIfNotOk(response, 'Synthesis failed');
        const url = URL.createObjectURL(await response.blob());
        this._remember(plainText, url);
        return url;
    }

    _findBrowserVoice() {
        const voices = localVoices();
        if (!this.browserVoice) return voices.find(v => v.default) || voices[0] || null;
        const target = this.browserVoice.toLowerCase();
        return voices.find(v => v.name.toLowerCase() === target) || voices.find(v => v.name.toLowerCase().includes(target)) || voices[0] || null;
    }

    _speakDevice(sentence, runId) {
        return new Promise((resolve, reject) => {
            const utterance = new SpeechSynthesisUtterance(sentence);
            const voice = this._findBrowserVoice();
            if (voice) utterance.voice = voice;
            utterance.rate = this.playbackSpeed;
            utterance.onend = () => resolve();
            utterance.onerror = (e) => (e.error === 'interrupted' || e.error === 'canceled' || runId !== this._runId)
                ? resolve() : reject(new Error('Speech failed: ' + e.error));
            window.speechSynthesis.speak(utterance);
        });
    }

    _playUrl(url, runId) {
        return new Promise((resolve, reject) => {
            const audio = new Audio(url);
            this.currentAudio = audio;
            audio.onended = () => { if (this.currentAudio === audio) this.currentAudio = null; resolve(); };
            audio.onerror = () => { if (this.currentAudio === audio) this.currentAudio = null; reject(new Error('This browser could not play the audio the server made.')); };
            audio.onpause = () => { if (runId !== this._runId) resolve(); };
            audio.play().catch((err) => {
                if (this.currentAudio === audio) this.currentAudio = null;
                reject(err && err.name === 'NotAllowedError'
                    ? new Error('The browser blocked sound until you click on the page. Press Read aloud to hear it.')
                    : err);
            });
        });
    }

    _highlight(root, sentence) {
        try {
            if (!root || !globalThis.CSS || !CSS.highlights || typeof Highlight !== 'function') return;
            CSS.highlights.delete('tts-current');
            if (!sentence) return;
            const needle = sentence.replace(/\s+/g, ' ').slice(0, 60);
            const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
            let node;
            while ((node = walker.nextNode())) {
                if (node.parentElement && node.parentElement.closest('pre, code, .msg-actions')) continue;
                const hay = node.data.replace(/\s+/g, ' ');
                const at = hay.indexOf(needle.slice(0, Math.min(needle.length, hay.length)));
                if (at < 0 || hay.length < 8) continue;
                if (hay.length !== node.data.length) continue;  // whitespace differs: offsets unsafe
                const range = document.createRange();
                range.setStart(node, at);
                range.setEnd(node, Math.min(node.data.length, at + sentence.length));
                CSS.highlights.set('tts-current', new Highlight(range));
                return;
            }
        } catch (_) { /* highlight is optional */ }
    }

    stop() {
        this._runId++;
        this._streamActive = false;
        if (this._streamDebounceTimer) { clearTimeout(this._streamDebounceTimer); this._streamDebounceTimer = null; }
        this._streamSentencesSent = 0;
        const queued = this._queue;
        this._queue = [];
        this._processing = false;
        try { if (globalThis.speechSynthesis) speechSynthesis.cancel(); } catch (_) { /* none */ }
        if (this.currentAudio) {
            const a = this.currentAudio;
            this.currentAudio = null;
            a.pause();
        }
        this.isPlaying = false;
        this.isPaused = false;
        this._highlight(null, '');
        try { if (globalThis.CSS && CSS.highlights) CSS.highlights.delete('tts-current'); } catch (_) { /* none */ }
        for (const item of queued) if (item.resetFn) item.resetFn();
    }

    pause() {
        if (!this.isPlaying || this.isPaused) return;
        this.isPaused = true;
        if (this.currentAudio) this.currentAudio.pause();
        else if (globalThis.speechSynthesis) speechSynthesis.pause();
        this._syncButtons();
    }

    resume() {
        if (!this.isPaused) return;
        this.isPaused = false;
        if (this.currentAudio) this.currentAudio.play().catch(() => {});
        else if (globalThis.speechSynthesis) speechSynthesis.resume();
        this._syncButtons();
    }

    togglePause() { if (this.isPaused) this.resume(); else this.pause(); }

    _syncButtons() {
        const item = this._queue[0];
        if (item && item.button && item.button._ttsSync) item.button._ttsSync();
    }

    /** Enqueue for sequential play; stop clears the queue. */
    enqueue(text, button, resetFn, root = null) {
        this._queue.push({ text, button, resetFn, root: root || (button && button.closest ? button.closest('.msg-ai, .message, [data-raw]') : null) });
        if (!this._processing) this._processQueue();
    }

    async _processQueue() {
        if (this._processing) return;
        this._processing = true;
        const runId = this._runId;
        while (this._queue.length > 0 && runId === this._runId) {
            const item = this._queue[0];
            try {
                await this._playQueueItem(item, runId);
            } catch (err) {
                console.error('TTS error:', err);
                if (window.uiModule && window.uiModule.showError) window.uiModule.showError('Read aloud: ' + err.message);
            }
            if (runId !== this._runId) return;
            if (this._queue[0] === item) this._queue.shift();
        }
        if (runId === this._runId) this._processing = false;
    }

    async _playQueueItem(item, runId) {
        const { text, button, resetFn, root } = item;
        if (button) {
            button.innerHTML = icon('loader-circle', { size: 14 });
            button.classList.add('loading');
            button.title = 'Loading…';
        }
        try {
            const plain = this.extractPlainText(typeof text === 'function' ? text() : text);
            const sentences = splitSentences(plain);
            if (!sentences.length) throw new Error('Nothing to read aloud here (only code or pictures).');
            let nextUrl = null;
            for (let i = 0; i < sentences.length && runId === this._runId; i++) {
                const sentence = sentences[i];
                if (!this.useBrowserTTS) {
                    const url = nextUrl ? await nextUrl.then(r => { if (r.error) throw r.error; return r.url; }) : await this.synthesize(sentence);
                    nextUrl = i + 1 < sentences.length
                        ? this.synthesize(sentences[i + 1]).then(u => ({ url: u }), error => ({ error }))
                        : null;
                    if (runId !== this._runId) return;
                    this._markPlaying(button);
                    this._highlight(root, sentence);
                    this.isPlaying = true;
                    if (url === '__device__') await this._speakDevice(sentence, runId);
                    else if (url) await this._playUrl(url, runId);
                } else {
                    this._markPlaying(button);
                    this._highlight(root, sentence);
                    this.isPlaying = true;
                    await this._speakDevice(sentence, runId);
                }
            }
        } finally {
            if (runId === this._runId) {
                this.isPlaying = false;
                this.isPaused = false;
                this._highlight(null, '');
                try { if (globalThis.CSS && CSS.highlights) CSS.highlights.delete('tts-current'); } catch (_) { /* none */ }
            }
            if (resetFn) resetFn();
        }
    }

    _markPlaying(button) {
        if (!button || button.classList.contains('playing')) return;
        button.classList.remove('loading');
        button.classList.add('playing');
        if (button._ttsSync) button._ttsSync();
        else { button.innerHTML = icon('square-filled', { size: 14 }); button.title = 'Stop'; }
    }


    streamingStart() {
        if (this.isPlaying || this._processing) this.stop();
        this._streamSentencesSent = 0;
        this._streamActive = true;
        this._streamButton = null;
        this._streamResetFn = null;
    }

    streamingUpdate(accumulatedText) {
        if (!this._streamActive || !this.available || !this.autoPlay) return;
        if (this._streamDebounceTimer) return;
        this._streamDebounceTimer = setTimeout(() => {
            this._streamDebounceTimer = null;
            this._processStreamingSentences(accumulatedText);
        }, 150);
    }

    _processStreamingSentences(accumulatedText) {
        if (!this._streamActive) return;
        const text = accumulatedText.replace(/```[\s\S]*?```/g, '').replace(/```[\s\S]*$/g, '');
        const plainText = this.extractPlainText(text);
        if (!plainText || plainText.length <= this._streamSentencesSent) return;
        const sentences = splitSentences(plainText.substring(this._streamSentencesSent));
        if (!/[.!?\n]\s*$/.test(plainText)) sentences.pop();
        let advanced = 0;
        for (const sentence of sentences) {
            advanced += sentence.length + 1;
            if (sentence.length < MIN_STREAM_SENTENCE) continue;
            this.enqueue(sentence, this._streamButton || this._createPlaceholderButton(), this._streamResetFn || function () {});
        }
        this._streamSentencesSent += advanced;
    }

    _createPlaceholderButton() {
        const btn = document.createElement('button');
        btn.style.display = 'none';
        btn.className = 'ai-tts-button streaming-placeholder';
        return btn;
    }

    streamingAttachButton(button, resetFn) {
        this._streamButton = button;
        this._streamResetFn = resetFn;
        for (const item of this._queue) {
            if (item.button && item.button.classList.contains('streaming-placeholder')) {
                item.button = button;
                item.resetFn = resetFn;
                item.root = button.closest ? button.closest('.msg-ai, .message, [data-raw]') : null;
            }
        }
    }

    streamingEnd(finalText) {
        if (!this._streamActive) return;
        this._streamActive = false;
        if (this._streamDebounceTimer) { clearTimeout(this._streamDebounceTimer); this._streamDebounceTimer = null; }
        const text = finalText.replace(/```[\s\S]*?```/g, '').replace(/```[\s\S]*$/g, '');
        const plainText = this.extractPlainText(text);
        if (!plainText) return;
        const remaining = plainText.substring(this._streamSentencesSent).trim();
        if (remaining.length >= MIN_STREAM_SENTENCE) {
            this.enqueue(remaining, this._streamButton || this._createPlaceholderButton(), this._streamResetFn || function () {});
        }
        this._streamSentencesSent = 0;
    }

    clearCache() {
        for (const url of this.cache.values()) URL.revokeObjectURL(url);
        this.cache.clear();
    }
}

window.aiTTSManager = new AITTSManager();

/** Read aloud on every answer already shown (history, other chats) once TTS is known on; removed when it is off. */
export function syncReadAloudButtons(root = document) {
    const mgr = window.aiTTSManager;
    const on = !!(mgr && mgr.available && mgr._provider !== 'disabled');
    root.querySelectorAll('.msg-ai').forEach((msg) => {
        if (on) { if (msg.dataset.raw && msg.querySelector('.msg-actions')) addAITTSButton(msg); }
        else msg.querySelectorAll('.ai-tts-button, .ai-tts-stop').forEach(b => b.remove());
    });
}

/** Add Read aloud (play / pause) and Stop to a message's action bar. ``text`` omitted: the message's
 *  current raw text (``data-raw``), read at press time (edits and history messages too). */
export function addAITTSButton(messageElement, text) {
    const mgr = window.aiTTSManager;
    if (!mgr.available || mgr._provider === 'disabled') return;
    if (messageElement.querySelector('.ai-tts-button')) return;
    const actions = messageElement.querySelector('.msg-actions');
    if (!actions) return;

    const ICON_PLAY = icon('play-filled', { size: 14 });
    const ICON_PAUSE = icon('pause', { size: 14 });
    const playButton = document.createElement('button');
    playButton.className = 'ai-tts-button';
    playButton.type = 'button';
    const stopButton = document.createElement('button');
    stopButton.className = 'ai-tts-stop';
    stopButton.type = 'button';
    stopButton.title = 'Stop reading';
    stopButton.setAttribute('aria-label', 'Stop reading');
    stopButton.innerHTML = icon('square-filled', { size: 14 });
    stopButton.hidden = true;

    const idleTitle = () => `Read aloud: ${mgr.describe()}`;
    function resetButton() {
        playButton.innerHTML = ICON_PLAY;
        playButton.classList.remove('playing', 'loading', 'paused');
        playButton.title = idleTitle();
        playButton.setAttribute('aria-label', 'Read aloud');
        stopButton.hidden = true;
    }
    playButton._ttsSync = () => {
        const paused = mgr.isPaused;
        playButton.classList.toggle('paused', paused);
        playButton.innerHTML = paused ? ICON_PLAY : ICON_PAUSE;
        playButton.title = paused ? 'Resume' : 'Pause';
        playButton.setAttribute('aria-label', playButton.title);
        stopButton.hidden = false;
    };
    playButton._ttsReset = resetButton;
    resetButton();

    playButton.addEventListener('click', (e) => {
        e.stopPropagation();
        const mine = mgr._queue.length && mgr._queue[0].button === playButton;
        if (mine && mgr.isPlaying) { mgr.togglePause(); return; }
        if (mgr.isPlaying || mgr._processing) mgr.stop();
        const raw = text != null ? text : () => messageElement.dataset.raw || messageElement.querySelector('.msg-body, .body')?.textContent || '';
        mgr.enqueue(raw, playButton, resetButton, messageElement);
        stopButton.hidden = false;
    });
    stopButton.addEventListener('click', (e) => { e.stopPropagation(); mgr.stop(); resetButton(); });

    actions.appendChild(playButton);
    actions.appendChild(stopButton);
}

window.addEventListener('beforeunload', () => { if (window.aiTTSManager) window.aiTTSManager.stop(); });

export { AITTSManager };

const ttsModule = { AITTSManager, addAITTSButton, splitSentences, speakableText, splitLong, syncReadAloudButtons };
export default ttsModule;
