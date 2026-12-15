#!/usr/bin/env python3
"""AI 眼镜三语 ASR 服务：国语 / 粤语 / 英语。

部署在 DGX old (spark-a8d2)。模型全部本地，不走云端。
- 国语 zh: sherpa-onnx SenseVoice int8（复用 8911 现成权重，CPU，快）
- 粤语 yue: Whisper small / large-v3（ transformers，CPU/GPU 可选）
- 英语 en:  Whisper small（ transformers，CPU/GPU 可选）

端点:
  GET  /health                          服务与三模型状态
  GET  /models                          模型清单
  POST /asr                             body=音频字节(WAV/MP3), query lang=zh|yue|en
  POST /asr_json                        body={"audio_b64": "...", "lang": "zh|yue|en"}
  GET  /test/<lang>                     用内置短音频样例跑一次（冒烟）

端口默认 8912。
"""
import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

PORT = int(os.environ.get("ASR_MULTILANG_PORT", "8912"))
USE_GPU = os.environ.get("ASR_GPU", "0") == "1"

# 国语：sherpa-onnx SenseVoice
ZH_BASE = os.path.expanduser("~/voiceprint-models/sensevoice")
ZH_MODEL = os.path.join(ZH_BASE, "model.int8.onnx")
ZH_TOKENS = os.path.join(ZH_BASE, "tokens.txt")

# 粤语 / 英语：Whisper
WHISPER_SMALL = os.path.expanduser("~/whisper_models/small.pt")
WHISPER_LARGE = os.path.expanduser("~/whisper_models/large-v3.pt")
SAMPLES = os.path.expanduser("~/ai-server/models/asr/sensevoice-small/example")

_lock = {"zh": threading.Lock(), "yue": threading.Lock(), "en": threading.Lock()}
_whisper = {"yue": None, "en": None}
_zh_recognizer = None
_status = {"zh": "loading", "yue": "lazy", "en": "lazy"}


ZH_SERVICE = os.environ.get("ZH_ASR_SERVICE", "http://127.0.0.1:8911/asr")


def _load_zh():
    # 国语直接复用已在 8911 跑的 sherpa-onnx SenseVoice 服务，不重复加载模型
    _status["zh"] = "ready (via 8911)"


def _read_wav(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        ch, width, sr = w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("need 16-bit PCM")
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return np.ascontiguousarray(x), sr


def _to_wav(data):
    try:
        _read_wav(data)
        return data
    except Exception:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise ValueError("not WAV and no ffmpeg")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".audio") as f:
            f.write(data); src = f.name
        try:
            p = subprocess.run([ff, "-hide_banner", "-loglevel", "error", "-i", src,
                                "-ar", "16000", "-ac", "1", "-f", "wav", "pipe:1"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            if p.returncode != 0:
                raise ValueError("ffmpeg: " + p.stderr.decode("utf-8", "replace")[:200])
            return p.stdout
        finally:
            try: os.remove(src)
            except OSError: pass


def _asr_zh(data):
    req = urllib.request.Request(ZH_SERVICE, data=data,
                                 headers={"Content-Type": "audio/wav"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.loads(r.read().decode("utf-8", "replace"))
    if not res.get("ok"):
        raise ValueError("zh ASR: " + str(res.get("error")))
    return res.get("text", "")


def _load_whisper(lang):
    """faster-whisper (CT2 int8) 本地缓存模型，CPU 即可，速度快且不依赖联网。"""
    from faster_whisper import WhisperModel
    model_name = "Systran/faster-whisper-small"
    model = WhisperModel(
        model_name,
        device="cuda" if USE_GPU else "cpu",
        compute_type="float16" if USE_GPU else "int8",
        local_files_only=True,
    )
    _whisper[lang] = (model, model_name)
    _status[lang] = "ready"


def _asr_whisper(lang, data):
    wav = _to_wav(data)
    samples, sr = _read_wav(wav)
    if sr != 16000:
        n = int(len(samples) * 16000 / sr)
        samples = np.interp(np.linspace(0, len(samples), n),
                            np.arange(len(samples)), samples).astype(np.float32)
    if _whisper[lang] is None:
        _load_whisper(lang)
    model, path = _whisper[lang]
    task_lang = "zh" if lang == "yue" else "en"
    segments, _info = model.transcribe(
        samples, language=task_lang, beam_size=1, vad_filter=False)
    return "".join(seg.text for seg in segments).strip()


def recognize(lang, data):
    lang = (lang or "zh").lower()
    if lang not in ("zh", "yue", "en"):
        raise ValueError("lang must be zh|yue|en")
    with _lock[lang]:
        t0 = time.time()
        if lang == "zh":
            text = _asr_zh(data)
            model = "sensevoice-int8 (8911)"
        else:
            text = _asr_whisper(lang, data)
            model = _whisper[lang][1] if _whisper[lang] else "faster-whisper"
        return {"ok": True, "lang": lang, "text": text, "model": model,
                "seconds": round(time.time() - t0, 2)}


class H(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json({"ok": True, "service": "asr-multilang", "port": PORT,
                        "status": _status, "gpu": USE_GPU})
        elif self.path.startswith("/models"):
            self._json({"zh": {"model": "sensevoice int8 @8911", "engine": "sherpa-onnx (forward)"},
                        "yue": {"model": "Systran/faster-whisper-small (CT2 int8)",
                                "engine": "faster-whisper", "lang_token": "zh"},
                        "en": {"model": "Systran/faster-whisper-small (CT2 int8)",
                               "engine": "faster-whisper", "lang_token": "en"}})
        elif self.path.startswith("/test/"):
            lang = self.path.rsplit("/", 1)[-1].split("?")[0]
            sample = {"zh": "zh.mp3", "yue": "yue.mp3", "en": "en.mp3"}.get(lang)
            if not sample:
                self._json({"ok": False, "error": "lang must be zh|yue|en"}, 400); return
            path = os.path.join(SAMPLES, sample)
            if not os.path.exists(path):
                self._json({"ok": False, "error": "sample missing: " + path}, 404); return
            try:
                self._json(recognize(lang, open(path, "rb").read()))
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        if self.path.startswith("/asr_json"):
            try:
                payload = json.loads(raw or b"{}")
                audio = base64.b64decode(payload.get("audio_b64", ""))
                self._json(recognize(payload.get("lang", "zh"), audio))
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        elif self.path.startswith("/asr"):
            lang = "zh"
            if "?" in self.path:
                for kv in self.path.split("?", 1)[1].split("&"):
                    if kv.startswith("lang="):
                        lang = kv.split("=", 1)[1]
            try:
                self._json(recognize(lang, raw))
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    print("[INIT] loading zh SenseVoice...", flush=True)
    _load_zh()
    print("[RUN] ASR multilang on 0.0.0.0:%d gpu=%s" % (PORT, USE_GPU), flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
