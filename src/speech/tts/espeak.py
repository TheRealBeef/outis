"""espeak-ng text -> IPA phonemes over ctypes.

The library and its data come from the espeakng-loader wheel. espeak-ng keeps global state: one instance per
process, voice set per call, callers serialise (KokoroEngine holds its lock). Punctuation is not passed here:
espeak drops it and ends a clause there, so the caller strips it from each word and puts it back.
"""

from __future__ import annotations

import ctypes
import re
import threading
from typing import Dict, List, Optional

_AUDIO_OUTPUT_SYNCHRONOUS = 0x02
_CHARS_UTF8 = 1
_PHONEMES_IPA = 0x02
_LANG_FLAG = re.compile(r"\([a-z-]+\)")

_lock = threading.Lock()
_instance: Optional["Espeak"] = None


class _Voice(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("languages", ctypes.c_char_p), ("identifier", ctypes.c_char_p),
                ("gender", ctypes.c_ubyte), ("age", ctypes.c_ubyte), ("variant", ctypes.c_ubyte),
                ("xx1", ctypes.c_ubyte), ("score", ctypes.c_int), ("spare", ctypes.c_void_p)]


class Espeak:
    def __init__(self):
        import espeakng_loader
        lib = ctypes.cdll.LoadLibrary(espeakng_loader.get_library_path())
        lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
        lib.espeak_ListVoices.restype = ctypes.POINTER(ctypes.POINTER(_Voice))
        lib.espeak_ListVoices.argtypes = [ctypes.c_void_p]
        lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
        lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
        if lib.espeak_Initialize(_AUDIO_OUTPUT_SYNCHRONOUS, 0, espeakng_loader.get_data_path().encode(), 0) <= 0:
            raise RuntimeError("espeak-ng did not initialise")
        self._lib = lib
        self._names: Dict[str, bytes] = {}
        voices = lib.espeak_ListVoices(None)
        i = 0
        while voices[i]:
            v = voices[i].contents
            lang = (v.languages or b"")[1:].split(b"\x00")[0].decode(errors="replace")
            if lang and lang not in self._names:
                self._names[lang] = v.name
            i += 1
        self._voice: Optional[str] = None

    def _set(self, lang: str) -> None:
        if lang == self._voice:
            return
        name = self._names.get(lang)
        if name is None or self._lib.espeak_SetVoiceByName(name) != 0:
            raise RuntimeError(f"espeak-ng has no voice for {lang!r}")
        self._voice = lang

    def phonemes(self, text: str, lang: str) -> str:
        """IPA with stress marks, words separated by single spaces ("" for no speakable text)."""
        self._set(lang)
        ptr = ctypes.pointer(ctypes.c_char_p(text.encode("utf-8")))
        out: List[str] = []
        while ptr.contents.value is not None:
            got = self._lib.espeak_TextToPhonemes(ptr, _CHARS_UTF8, _PHONEMES_IPA)
            if got:
                out.append(got.decode("utf-8", errors="replace"))
        return " ".join(_LANG_FLAG.sub("", " ".join(out)).split())


def espeak() -> Espeak:
    """The process's espeak-ng (loaded on first use)."""
    global _instance
    with _lock:
        if _instance is None:
            _instance = Espeak()
        return _instance


class LangG2P:
    """espeak-ng bound to one language: ``phonemize(texts) -> [phonemes]`` (one string per text)."""

    def __init__(self, lang: str):
        self.lang = lang

    def phonemize(self, texts: List[str], strip: bool = True) -> List[str]:
        e = espeak()
        return [e.phonemes(t, self.lang) if t.strip() else "" for t in texts]
