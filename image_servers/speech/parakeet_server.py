#!/usr/bin/env python3
"""OpenAI-compatible speech-to-text server for Parakeet (and other onnx-asr models).

Optional: runs outside Outis. Add it in Settings > Hosts as an OpenAI-compatible host, then pick it in
Settings > Voice > Speech to text.

    pip install "onnx-asr[cpu,hub]" fastapi uvicorn python-multipart   # ffmpeg on PATH
    python3 image_servers/speech/parakeet_server.py --host 0.0.0.0 --port 8200

Weights download from Hugging Face on first start.
"""
import argparse
import logging
import os
import subprocess
import tempfile
import threading

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

os.environ["ORT_DISABLE_TELEMETRY"] = "1"

logger = logging.getLogger("parakeet_server")
DEFAULT_MODEL = os.environ.get("PARAKEET_MODEL", "nemo-parakeet-tdt-0.6b-v3")
MAX_AUDIO_BYTES = 50 * 1024 * 1024
SAMPLE_RATE = 16000


def to_wav16k(data: bytes) -> str:
    """Any ffmpeg-readable audio -> 16 kHz mono WAV file path (caller deletes)."""
    fd, out = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    proc = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", "pipe:0", "-ac", "1", "-ar", str(SAMPLE_RATE), out],
                          input=data, capture_output=True, timeout=120)
    if proc.returncode != 0:
        os.unlink(out)
        raise ValueError(proc.stderr.decode(errors="replace")[:300] or "ffmpeg failed")
    return out


def create_app(model_name: str = DEFAULT_MODEL, loader=None) -> FastAPI:
    app = FastAPI(title="Parakeet STT")
    lock = threading.Lock()
    state = {"model": None}

    def model():
        with lock:
            if state["model"] is None:
                if loader is not None:
                    state["model"] = loader(model_name)
                else:
                    import onnx_asr
                    state["model"] = onnx_asr.load_model(model_name)
            return state["model"]

    @app.get("/v1/models")
    def models():
        return {"object": "list", "data": [{"id": model_name, "object": "model", "owned_by": "local"}]}

    @app.post("/v1/audio/transcriptions")
    def transcribe(file: UploadFile = File(...), model_id: str = Form("", alias="model"),
                   language: str = Form(""), response_format: str = Form("json")):
        data = file.file.read(MAX_AUDIO_BYTES + 1)
        if not data:
            raise HTTPException(400, "Empty audio file")
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio file too large")
        try:
            wav = to_wav16k(data)
        except ValueError as exc:
            raise HTTPException(400, f"Could not decode audio: {exc}")
        try:
            text = model().recognize(wav)
        finally:
            os.unlink(wav)
        text = text if isinstance(text, str) else getattr(text, "text", str(text))
        if response_format == "text":
            from fastapi.responses import PlainTextResponse
            return PlainTextResponse(text)
        return {"text": text.strip()}

    return app


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=os.environ.get("PARAKEET_HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PARAKEET_PORT", "8200")))
    ap.add_argument("--model", default=DEFAULT_MODEL)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    import uvicorn
    uvicorn.run(create_app(args.model), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
