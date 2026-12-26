"""
One whitespace token of the text = one entry of ``words`` (captions count on that). Each token is normalised
(numbers, currency, times, abbreviations), phonemized by espeak-ng, and its phoneme ids' durations (the model's
second output) give its start and end.
"""

from __future__ import annotations

import importlib.util
import io
import logging
import os
import re
import threading
import wave
from typing import Any, Dict, List, Optional, Tuple

from src.constants import (
    KOKORO_DECIMAL_WORDS, KOKORO_DIR, KOKORO_DROPPED_LANGS, KOKORO_EN_ABBREVIATIONS, KOKORO_EN_CURRENCY,
    KOKORO_ESPEAK_LANGS, KOKORO_FETCH_COMMAND, KOKORO_FILES, KOKORO_FRAME_SAMPLES, KOKORO_MAX_TOKENS,
    KOKORO_MODEL_FILE, KOKORO_SAMPLE_RATE, KOKORO_THOUSANDS_SEPARATORS, KOKORO_THREADS, KOKORO_VOCAB, KOKORO_VOICES,
)
from src.speech.errors import SpeechError, reason

logger = logging.getLogger(__name__)

_DEPS = ("onnxruntime", "espeakng_loader", "numpy")
_SPACE_ID = KOKORO_VOCAB[" "]
_SENTENCE_END = re.compile(r"[.!?…]['\")\]]*$")


def wav_bytes(samples) -> bytes:
    """Float samples (-1..1) -> 16-bit mono 24 kHz WAV; clipped (peaks over 1 wrapped round to loud clicks)."""
    import numpy as np
    pcm = (np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(KOKORO_SAMPLE_RATE)
        wf.writeframes(pcm.tobytes())
    return buf.getvalue()


def kokoro_lang(voice: str) -> str:
    """Voice letter (bm_george -> b, British English); SpeechError for voices this server does not offer."""
    first = (voice or "")[:1].lower()
    if first in KOKORO_DROPPED_LANGS and voice[1:2] in ("f", "m"):
        raise SpeechError("failed", f"Kokoro voice {voice!r} is {KOKORO_DROPPED_LANGS[first]}: this server offers "
                                    "no Japanese or Chinese voices (espeak-ng cannot pronounce them for Kokoro).")
    if voice in KOKORO_VOICES and first in KOKORO_ESPEAK_LANGS:
        return first
    raise SpeechError("failed", f"{voice!r} is not a Kokoro voice on this server (af_heart, bf_emma, bm_george ...; "
                                "the first letter is the language).")


# ── text normalisation ────────────────────────────────────────────────────

def _digits(s: str) -> str:
    return " ".join(s)


def _en_money(sign: str, whole: str, cents: Optional[str]) -> str:
    one, many, small = KOKORO_EN_CURRENCY[sign]
    out = f"{whole} {one if whole == '1' else many}"
    if cents and int(cents):
        out += f" {int(cents)} {small}"
    return out


_TIME = re.compile(r"^(\d{1,2}):(\d{2})(?!\d)")
_MONEY = re.compile(r"^([£$€])(\d+)(?:\.(\d{2}))?(?!\d)")


def normalise_token(token: str, lang: str) -> str:
    """One whitespace token in speakable form for espeak-ng (``lang`` = voice letter). Numbers keep their
    digits (espeak reads them in the voice's language); separators espeak's punctuation split would break are
    removed or spelled out."""
    english = lang in ("a", "b")
    if english and token in KOKORO_EN_ABBREVIATIONS:
        return KOKORO_EN_ABBREVIATIONS[token]
    t = token
    seps = KOKORO_THOUSANDS_SEPARATORS[lang]
    sep_re = "[" + re.escape(seps) + "]"
    t = re.sub(rf"(?<=\d){sep_re}(?=\d{{3}}(?!\d))", "", t)
    while True:
        u = re.sub(rf"(?<=\d){sep_re}(?=\d{{3}}(?!\d))", "", t)
        if u == t:
            break
        t = u
    m = _TIME.match(t)
    if m:
        h, mm = m.group(1), m.group(2)
        spoken = (f"{h} o'clock" if english else h) if mm == "00" else (
            f"{h} oh {mm[1]}" if english and mm[0] == "0" else f"{h} {mm}")
        t = spoken + t[m.end():]
    if english:
        m = _MONEY.match(t)
        if m:
            t = _en_money(m.group(1), m.group(2), m.group(3)) + t[m.end():]
    dec = "." if lang in ("a", "b", "h") else ","
    word = KOKORO_DECIMAL_WORDS[lang]
    t = re.sub(rf"(\d){re.escape(dec)}(\d+)", lambda mt: f"{mt.group(1)} {word} {_digits(mt.group(2))}", t)
    return t


# ── engine ────────────────────────────────────────────────────────────────

def missing_reason() -> str:
    """Why Kokoro cannot run here ("" = it can); cheap (imports nothing heavy, stats the model file)."""
    absent = [m for m in _DEPS if importlib.util.find_spec(m) is None]
    if absent:
        return (f"Kokoro needs {', '.join(absent)} on this server (pip install -r requirements-optional.txt): "
                "use a speech host or this device's voices.")
    model = os.path.join(KOKORO_DIR, KOKORO_MODEL_FILE)
    size = KOKORO_FILES[KOKORO_MODEL_FILE][0]
    try:
        ok = os.path.getsize(model) == size
    except OSError:
        ok = False
    if not ok:
        return (f"Kokoro's model files are missing in {KOKORO_DIR} (the Docker image has them; elsewhere run "
                f"`{KOKORO_FETCH_COMMAND}`): use a speech host or this device's voices.")
    return ""


class KokoroEngine:
    """One onnxruntime session in KOKORO_MODELS (freed after idle); espeak-ng loaded once per process.
    One synthesis at a time (espeak-ng keeps global state; CPU-bound anyway)."""

    def __init__(self):
        self._lock = threading.Lock()

    @staticmethod
    def installed() -> bool:
        return not missing_reason()

    def loaded(self) -> bool:
        from src.models.cache import KOKORO_MODELS
        return "model" in KOKORO_MODELS

    def _model(self):
        from src.models.cache import KOKORO_MODELS

        def load():
            from src.models.onnx_runtime import cpu_session
            sess = cpu_session(os.path.join(KOKORO_DIR, KOKORO_MODEL_FILE), KOKORO_THREADS)
            logger.info("Kokoro-82M (onnx int8) loaded, %d threads", KOKORO_THREADS)
            return sess
        return KOKORO_MODELS.get_or_load("model", load)

    @staticmethod
    def _g2p(lang: str):
        from src.speech.tts.espeak import LangG2P
        return LangG2P(KOKORO_ESPEAK_LANGS[lang])

    @staticmethod
    def _voice_table(voice: str):
        import numpy as np
        path = os.path.join(KOKORO_DIR, "voices", f"{voice}.bin")
        if not os.path.isfile(path):
            raise SpeechError("failed", f"Kokoro voice file {voice}.bin is missing in {KOKORO_DIR} "
                                        f"(run `{KOKORO_FETCH_COMMAND}`).")
        return np.fromfile(path, dtype=np.float32).reshape(-1, 256)

    def speak(self, text: str, voice: str, speed: float = 1.0) -> Dict[str, Any]:
        """{"audio": WAV bytes, "words": [{word, start, end}] (one per whitespace token)}; SpeechError."""
        why = missing_reason()
        if why:
            raise SpeechError("no_engine", why)
        lang = kokoro_lang(voice)
        try:
            sess, g2p = self._model(), self._g2p(lang)
            table = self._voice_table(voice)
        except SpeechError:
            raise
        except Exception as e:
            logger.error(f"Kokoro init failed: {e}", exc_info=True)
            raise SpeechError("failed", f"Kokoro could not load: {reason(e)}") from e
        from src.models.cache import KOKORO_MODELS
        tokens = str(text).split()
        try:
            with self._lock, KOKORO_MODELS.hold_model(sess):
                ids = token_ids(g2p, tokens, lang)
                audio, words = self._run(sess, table, tokens, ids, speed)
        except SpeechError:
            raise
        except Exception as e:
            logger.error(f"Kokoro synthesis failed: {e}", exc_info=True)
            raise SpeechError("failed", f"Kokoro could not speak with voice {voice!r}: {reason(e)}") from e
        if audio is None:
            raise SpeechError("failed", "Kokoro made no audio for this text (nothing it could pronounce).")
        return {"audio": wav_bytes(audio), "words": words or None}

    @staticmethod
    def _run(sess, table, tokens: List[str], ids: List[List[int]], speed: float):
        import numpy as np
        chunks, words, offset = [], [], 0.0
        for lo, hi in chunk_spans(tokens, ids):
            seq, spans = [0], []
            for k in range(lo, hi):
                spans.append((len(seq), len(seq) + len(ids[k])))
                seq += ids[k] + [_SPACE_ID]
            seq[-1] = 0
            n = len(seq) - 2
            if not any(ids[lo:hi]):
                words += [_word(tokens[k], offset, offset) for k in range(lo, hi)]
                continue
            wav, dur = sess.run(None, {
                "input_ids": np.array([seq], dtype=np.int64),
                "style": table[min(n, len(table) - 1)].reshape(1, 256),
                "speed": np.array([float(speed)], dtype=np.float32)})
            wav = np.asarray(wav, dtype=np.float32).reshape(-1)
            secs = len(wav) / KOKORO_SAMPLE_RATE
            cum = np.concatenate([[0.0], np.cumsum(np.asarray(dur, dtype=np.float64).reshape(-1))])
            cum *= KOKORO_FRAME_SAMPLES / KOKORO_SAMPLE_RATE
            for k, (a, b) in zip(range(lo, hi), spans):
                s, e = (min(cum[a], secs), min(cum[b], secs)) if b > a else (min(cum[a], secs),) * 2
                words.append(_word(tokens[k], offset + s, offset + e))
            chunks.append(wav)
            offset += secs
        if not chunks:
            return None, words
        return np.concatenate(chunks), words


def _word(token: str, start: float, end: float) -> Dict[str, Any]:
    w = token.strip(".,;:!?\"'()[]{}«»“”‘’…")
    return {"word": w or token, "start": round(float(start), 3), "end": round(float(end), 3)}


def _ids(phonemes: str) -> List[int]:
    return [KOKORO_VOCAB[c] for c in phonemes if c in KOKORO_VOCAB]


_EDGE = "".join(sorted(set(".,;:!?¡¿—…\"«»“”()'‘’-–")))
_SPLIT = re.compile(rf"^([{re.escape(_EDGE)}]*)(.*?)([{re.escape(_EDGE)}]*)$", re.S)


def _split_punct(token: str) -> Tuple[str, str, str]:
    """(leading marks, word, trailing marks); espeak drops punctuation, Kokoro reads it as pauses."""
    m = _SPLIT.match(token)
    return m.group(1), m.group(2), m.group(3)


def token_ids(g2p, tokens: List[str], lang: str) -> List[List[int]]:
    """Phoneme ids per token. Each sentence's words are phonemized together (espeak's context: weak forms,
    liaison) and split back by word count; when the counts disagree, the word-by-word phonemes are used.
    Edge punctuation is kept as its own ids."""
    parts = [_split_punct(normalise_token(t, lang)) for t in tokens]
    cores = [c for _l, c, _t in parts]
    single = g2p.phonemize(cores, strip=True) if cores else []
    phon: List[str] = []
    start = 0
    for end in sentence_ends(tokens):
        group = [k for k in range(start, end)]
        spoken = [k for k in group if single[k].strip()]
        whole = g2p.phonemize([" ".join(cores[k] for k in spoken)], strip=True)[0].split() if spoken else []
        counts = {k: len(single[k].split()) for k in spoken}
        if len(whole) == sum(counts.values()):
            i, mine = 0, {}
            for k in spoken:
                mine[k] = " ".join(whole[i:i + counts[k]])
                i += counts[k]
            phon += [mine.get(k, "") for k in group]
        else:
            phon += [single[k] for k in group]
        start = end
    return [_ids(lead) + _ids(ph) + _ids(trail) for (lead, _c, trail), ph in zip(parts, phon)]


def sentence_ends(tokens: List[str]) -> List[int]:
    """Exclusive end index of each sentence (a token ending in . ! ? … closes one; the text's end closes the
    last)."""
    ends = [i + 1 for i, t in enumerate(tokens) if _SENTENCE_END.search(t)]
    if not ends or ends[-1] != len(tokens):
        ends.append(len(tokens))
    return [e for e in ends if e > 0]


def chunk_spans(tokens: List[str], ids: List[List[int]]) -> List[Tuple[int, int]]:
    """Token ranges for model runs: whole sentences packed while they fit KOKORO_MAX_TOKENS ids (a space
    between tokens); a sentence too long on its own is cut between tokens; a lone over-long token is cut."""
    def cost(lo, hi):
        return sum(len(ids[k]) for k in range(lo, hi)) + max(0, hi - lo - 1)
    spans: List[Tuple[int, int]] = []
    lo = prev = 0
    for end in sentence_ends(tokens):
        if cost(lo, end) > KOKORO_MAX_TOKENS:
            if prev > lo:
                spans.append((lo, prev))
                lo = prev
            while cost(lo, end) > KOKORO_MAX_TOKENS:
                if len(ids[lo]) > KOKORO_MAX_TOKENS:
                    ids[lo] = ids[lo][:KOKORO_MAX_TOKENS]
                hi = lo + 1
                while hi < end and cost(lo, hi + 1) <= KOKORO_MAX_TOKENS:
                    hi += 1
                spans.append((lo, hi))
                lo = hi
        prev = end
    if lo < len(tokens):
        spans.append((lo, len(tokens)))
    return spans
