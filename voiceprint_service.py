"""
DGX 声纹录入 / 验证服务（sherpa-onnx + CAM++）
端口 8910
端点:
  GET  /health                  健康检查
  GET  /list                    已录入说话人
  POST /enroll?name=xxx         body=WAV 字节，录入/覆盖声纹
  POST /verify?name=xxx         body=WAV 字节，返回相似度与阈值判定
  POST /identify                body=WAV 字节，返回最匹配说话人
模型:
  3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx
  28,281,165 B, sha256 53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import wave
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import sherpa_onnx

MODEL = os.path.expanduser("~/voiceprint-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx")
DB_PATH = os.path.expanduser("~/voiceprint-models/speakers.json")
PORT = 8910
THRESHOLD = 0.50

cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
    model=MODEL,
    num_threads=1,
    debug=False,
    provider="cpu",
)
if not cfg.validate():
    raise RuntimeError("invalid speaker embedding config: " + str(cfg))
extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
manager = sherpa_onnx.SpeakerEmbeddingManager(extractor.dim)
EMBEDDINGS = {}


def load_db():
    if not os.path.isfile(DB_PATH):
        return
    with open(DB_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    for name, emb in data.items():
        vec = np.asarray(emb, dtype=np.float32)
        manager.add(name, vec)
        EMBEDDINGS[name] = vec.tolist()


def save_db():
    tmp = DB_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(EMBEDDINGS, f, ensure_ascii=False)
    os.replace(tmp, DB_PATH)


def parse_wav(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getnchannels() != 1:
            raise ValueError("需要单声道 WAV")
        if w.getsampwidth() != 2:
            raise ValueError("需要 16-bit WAV")
        sr = w.getframerate()
        raw = w.readframes(w.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return np.ascontiguousarray(samples), sr


def read_wav(data):
    """优先直读 WAV；非 WAV/压缩音频走 ffmpeg 转 16k 单声道 PCM。"""
    try:
        return parse_wav(data)
    except Exception as first:
        ff = shutil.which("ffmpeg")
        if not ff:
            raise ValueError("不是可解析的 WAV，且服务器没有 ffmpeg: " + repr(first))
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


def embedding(data):
    samples, sr = read_wav(data)
    if len(samples) < sr * 0.5:
        raise ValueError("音频太短，至少需要 0.5 秒")
    stream = extractor.create_stream()
    stream.accept_waveform(sample_rate=sr, waveform=samples)
    stream.input_finished()
    if not extractor.is_ready(stream):
        raise ValueError("提取器未就绪")
    return np.asarray(extractor.compute(stream), dtype=np.float32)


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

    def _body(self):
        n = int(self.headers.get("Content-Length", 0))
        return self.rfile.read(n)

    def _query(self):
        return urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            self._json({
                "ok": True,
                "service": "voiceprint",
                "model": os.path.basename(MODEL),
                "dim": extractor.dim,
                "threshold": THRESHOLD,
                "ffmpeg": shutil.which("ffmpeg"),
                "speakers": manager.all_speakers,
            })
        elif path == "/list":
            self._json({"ok": True, "speakers": manager.all_speakers})
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        q = self._query()
        name = (q.get("name") or [""])[0]
        try:
            if path in ("/enroll", "/verify", "/identify"):
                if path == "/enroll" and not name:
                    self._json({"ok": False, "error": "缺少 name"}, 400)
                    return
                emb = embedding(self._body())
                if path == "/enroll":
                    if name in manager.all_speakers:
                        manager.remove(name)
                    added = manager.add(name, emb)
                    if added:
                        EMBEDDINGS[name] = emb.tolist()
                        save_db()
                    self._json({"ok": added, "name": name, "dim": len(emb)})
                elif path == "/verify":
                    if name not in manager.all_speakers:
                        self._json({"ok": False, "error": "说话人未录入", "name": name}, 404)
                        return
                    score = float(manager.score(name, emb))
                    self._json({"ok": True, "name": name, "score": round(score, 4),
                                "threshold": THRESHOLD, "matched": score >= THRESHOLD})
                else:
                    found = manager.search(emb, THRESHOLD)
                    scores = {n: round(float(manager.score(n, emb)), 4)
                              for n in manager.all_speakers}
                    self._json({"ok": True, "name": found, "scores": scores,
                                "threshold": THRESHOLD})
            else:
                self._json({"ok": False, "error": "not found"}, 404)
        except Exception as e:
            self._json({"ok": False, "error": repr(e)[:300]}, 500)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def main():
    load_db()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print("[RUN] voiceprint on 0.0.0.0:%d dim=%d" % (PORT, extractor.dim), flush=True)
    print("[DB ] %s" % DB_PATH, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
