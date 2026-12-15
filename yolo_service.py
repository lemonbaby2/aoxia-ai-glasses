"""
DGX 上运行的零依赖 YOLO 检测服务（Python 标准库 http.server + ultralytics）
端点:
  GET  /health          -> 健康检查
  POST /detect          -> body = 图片字节(jpg/png)，返回 JSON 检测结果
  GET  /detect_sample   -> 用内置 sample.jpg 跑检测（冒烟）
部署在 DGX ~/vision3d-env，不碰任何生产容器。
"""
import os, io, json, base64, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import Image
from ultralytics import YOLO

MODEL_PATH = os.path.expanduser("~/vision3d-work/yolov8n.pt")
SAMPLE = os.path.expanduser("~/vision3d-work/results/sample.jpg")
OUT_DIR = os.path.expanduser("~/vision3d-work/results")
PORT = 8899

print(f"[INIT] loading {MODEL_PATH}", flush=True)
model = YOLO(MODEL_PATH)
print("[INIT] model ready", flush=True)

NAMES = model.names

def infer(img_bytes):
    img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    t0 = time.time()
    res = model.predict(img, verbose=False)[0]
    ms = (time.time() - t0) * 1000
    dets = []
    for b in res.boxes:
        cls = int(b.cls[0]); conf = float(b.conf[0])
        x1, y1, x2, y2 = [float(v) for v in b.xyxy[0]]
        dets.append({"label": NAMES.get(cls, str(cls)), "conf": round(conf, 3),
                     "box": [round(x1,1), round(y1,1), round(x2,1), round(y2,1)]})
    # 画标注图
    annotated = res.plot()
    out_path = os.path.join(OUT_DIR, "yolo_service_latest.jpg")
    Image.fromarray(annotated[:, :, ::-1]).save(out_path)
    return {"count": len(dets), "ms": round(ms, 1), "detections": dets,
            "image": os.path.basename(out_path), "size": [img.width, img.height]}

class H(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        data = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.startswith("/health"):
            self._json({"ok": True, "model": os.path.basename(MODEL_PATH), "classes": len(NAMES)})
        elif self.path.startswith("/detect_sample"):
            try:
                data = open(SAMPLE, "rb").read()
                self._json({"ok": True, **infer(data)})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        else:
            self._json({"ok": True, "endpoints": ["/health", "/detect POST", "/detect_sample"]})

    def do_POST(self):
        if self.path.startswith("/detect"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = self.rfile.read(n)
                if not data:
                    self._json({"ok": False, "error": "empty body"}, 400); return
                self._json({"ok": True, **infer(data)})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def log_message(self, fmt, *args):
        pass  # 静默访问日志

if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print(f"[RUN] YOLO service on 0.0.0.0:{PORT}", flush=True)
    srv.serve_forever()
