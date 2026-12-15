"""
DGX 本地 ASR 服务（sherpa-onnx SenseVoice int8）
端口 8911
端点:
  GET  /health
  POST /asr        body = WAV/任意音频，返回 {"ok":true,"text":"..."}
模型:
  sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/model.int8.onnx
  tokens.txt
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import sherpa_onnx

BASE = os.path.expanduser("~/voiceprint-models/sensevoice")
MODEL = os.path.join(BASE, "model.int8.onnx")
TOKENS = os.path.join(BASE, "tokens.txt")
PORT = 8911


def parse_wav(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        channels = w.getnchannels()
        width = w.getsampwidth()
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("需要 16-bit PCM")
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        samples = samples.reshape(-1, channels).mean(axis=1)
    return np.ascontiguousarray(samples), sr


def read_audio(data):
    try:
        return parse_wav(data)
    except Exception as first:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise ValueError("不是 WAV，且服务器没有 ffmpeg: " + repr(first))
        src = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=".audio") as f:
                f.write(data)
                src = f.name
            proc = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-i", src,
                 "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            )
            if proc.returncode != 0:
                raise ValueError("ffmpeg 转码失败: " + proc.stderr.decode("utf-8", "replace")[:200])
            return parse_wav(proc.stdout)
        finally:
            if src and os.path.isfile(src):
                try:
                    os.remove(src)
                except OSError:
                    pass


print("[INIT] loading SenseVoice ...", flush=True)
recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
    model=MODEL,
    tokens=TOKENS,
    num_threads=2,
    use_itn=True,
    debug=False,
)
print("[INIT] ASR ready", flush=True)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json({"ok": True, "service": "asr", "model": os.path.basename(MODEL)})
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        if not self.path.startswith("/asr"):
            self._json({"ok": False, "error": "not found"}, 404)
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            data = self.rfile.read(n)
            if not data:
                self._json({"ok": False, "error": "empty audio"}, 400)
                return
            samples, sr = read_audio(data)
            if len(samples) < sr * 0.3:
                self._json({"ok": False, "error": "audio too short"}, 400)
                return
            stream = recognizer.create_stream()
            stream.accept_waveform(sr, samples)
            recognizer.decode_stream(stream)
            text = stream.result.text
            self._json({"ok": True, "text": text, "duration": round(len(samples) / sr, 2)})
        except Exception as e:
            self._json({"ok": False, "error": repr(e)[:300]}, 500)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print("[RUN] ASR on 0.0.0.0:%d" % PORT, flush=True)
    srv.serve_forever()
