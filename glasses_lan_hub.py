"""
AI Glasses LAN Hub
==================
把 ESP32-S3-CAM 的 MJPEG 视频流、DGX 的 YOLO 检测结果、DeepSeek 对话和音频播报
汇聚到一个局域网网页。

端口: 19097
端点:
  GET  /                       桌面视频墙
  GET  /stream                 眼镜原始 MJPEG 流（经本机代理，跨网段可看）
  GET  /yolo_stream            YOLO 标注后的 MJPEG 流（DGX 推理，本机画框）
  GET  /api/status             运行状态
  GET  /remote.html            远程控制台（定位 / 隔空对话）
  GET  /api/location/current   最近一次眼镜定位（手机上报）
  POST /api/location/report    手机上报定位
  GET  /api/remote/inbox       手机拉取远程消息
  GET  /api/remote/history     远程查看手机回话记录
  POST /api/remote/send        远程向眼镜/手机发送话术
  POST /api/remote/reply       手机回话 / 播报回执
  GET  /api/esp_stat           眼镜 /stat 实时状态
  GET  /api/esp?endpoint=see|rec|stat   眼镜控制代理
  GET  /api/detect_now         立即用最新帧跑一次检测
  POST /api/chat               {"q":"...", "context":"..."} 云端对话
  GET  /evidence/yolo_stream_latest.jpg 最近一帧标注图

说明:
  - 推理在 DGX 192.168.1.217:8899，本机只做转发和画框。
  - 眼镜在 192.168.4.1，本机 WLAN 192.168.4.2、有线 192.168.1.71，故需要本机代理才能让 1 段设备观看。
  - ESP32-S3 仅支持 BLE，无经典蓝牙 A2DP；普通蓝牙耳机不能由眼镜直接推音乐。
    页面中的音乐/语音走浏览器所在设备的默认音频输出。
"""
import base64
import io
import json
import os
import sys
import time
import threading
import traceback
import urllib.parse
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw

import guide_kb
import route_correction

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
EVIDENCE_DIR = os.path.join(BASE_DIR, "evidence")
DASHBOARD = os.path.join(BASE_DIR, "dashboard.html")
GUIDE_PAGE = os.path.join(BASE_DIR, "guide.html")
PORTAL_PAGE = os.path.join(BASE_DIR, "portal.html")
I18N_JS = os.path.join(BASE_DIR, "i18n.js")
ENV_PATH = os.path.join(BASE_DIR, ".env")
PID_FILE = os.path.join(BASE_DIR, "hub.pid")
YOLO_LATEST = os.path.join(EVIDENCE_DIR, "yolo_stream_latest.jpg")

ESP_BASE = os.environ.get("ESP_BASE", "http://192.168.4.1")
ESP_STREAM = os.environ.get("ESP_STREAM", ESP_BASE + ":81/stream")
DGX_DETECT = os.environ.get("DGX_DETECT", "http://192.168.1.217:8899/detect")
DGX_HEALTH = os.environ.get("DGX_HEALTH", "http://192.168.1.217:8899/health")
VOICEPRINT_BASE = os.environ.get("VOICEPRINT_BASE", "http://192.168.1.217:8910")
ASR_BASE = os.environ.get("ASR_BASE", "http://192.168.1.217:8911")
# 三语 ASR：国语走 8911 SenseVoice，粤语/英语走 8912 Whisper
ASR_MULTI = os.environ.get("ASR_MULTI", "http://192.168.1.217:8912")
VLM_BASE = os.environ.get("VLM_BASE", "http://192.168.1.217:18001")
PORT = int(os.environ.get("HUB_PORT", "19097"))
DETECT_INTERVAL = float(os.environ.get("DETECT_INTERVAL", "1.2"))
LAN_IP = os.environ.get("LAN_IP", "192.168.1.71")
AP_IP = os.environ.get("AP_IP", "192.168.4.2")

os.makedirs(EVIDENCE_DIR, exist_ok=True)


def load_dotenv():
    if not os.path.isfile(ENV_PATH):
        return
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            os.environ.setdefault(k.strip(), v)


load_dotenv()

REMOTE_TOKEN = os.environ.get("REMOTE_TOKEN", "")  # 留空则仅靠 Tailscale 私网隔离
REMOTE_PAGE = os.path.join(BASE_DIR, "remote.html")
MAX_REMOTE_ITEMS = 200


def remote_authorized(handler, parsed):
    """远程接口鉴权：默认靠 Tailscale；.env 里设置 REMOTE_TOKEN 后必须带令牌。"""
    if not REMOTE_TOKEN:
        return True
    supplied = handler.headers.get("X-Aoxia-Token") or ""
    if not supplied:
        q = urllib.parse.parse_qs(parsed.query or "")
        supplied = (q.get("token") or [""])[0]
    return supplied == REMOTE_TOKEN


def remote_push(store, item):
    store.append(item)
    if len(store) > MAX_REMOTE_ITEMS:
        del store[:len(store) - MAX_REMOTE_ITEMS]


state = {
    "raw_frame": None,
    "raw_id": 0,
    "yolo_frame": None,
    "yolo_id": 0,
    "frames_rx": 0,
    "raw_frame_at": 0,
    "yolo_frame_at": 0,
    "detect_count": 0,
    "last_detect": None,
    "last_detect_at": 0,
    "reader_error": None,
    "detect_error": None,
    "dgx_health": None,
    "last_esp_say": None,
    "route": None,            # 当前目标路标序列
    "route_idx": 0,           # 当前路标索引
    "route_missed": 0,        # 连续未命中帧数
    "route_result": None,     # 最近一次纠正结果
    "route_auto": False,      # 是否随检测循环自动纠正
    "location": None,         # 最近一次手机上报的眼镜定位
    "remote_seq": 0,          # 远程消息序号
    "remote_inbox": [],       # 远程 -> 眼镜 待播报队列
    "remote_history": [],     # 眼镜 -> 远程 回话记录
    "started_at": time.time(),
}

raw_cv = threading.Condition()
yolo_cv = threading.Condition()
detect_lock = threading.Lock()

# ESP32 的 HTTP 服务是单线程的：/stream 长期占用时再去 /say 会卡住。
# 播报前短暂释放视频流，播报完立刻恢复（实测 /say 响应 "ok" 并让 said 计数 +1）。
stream_pause = threading.Event()
stream_active = threading.Event()
esp_say_lock = threading.Lock()

# MJPEG 是长连接：每个观看端会长期占用一个线程。提交内存吃紧时线程耗尽会直接
# 抛 RuntimeError: can't start new thread（实测 2026-12-14 旧实例崩溃根因）。
# 限制并发观看数 + 缩短线程栈，避免把系统 commit 吃光。
MAX_STREAMS = int(os.environ.get("MAX_STREAMS", "4"))
stream_sema = threading.BoundedSemaphore(MAX_STREAMS)


def pid_alive(pid):
    """查进程是否还活着（Windows 不能用 os.kill(pid,0)，会误杀）。"""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong(0)
        ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
        k32.CloseHandle(h)
        return bool(ok) and code.value == 259  # STILL_ACTIVE
    except Exception:
        return True  # 查不准时保守判定为存活，避免双实例抢端口


def placeholder(text):
    img = Image.new("RGB", (640, 360), (12, 15, 20))
    d = ImageDraw.Draw(img)
    d.rectangle((8, 8, 631, 351), outline=(45, 55, 70), width=2)
    d.text((22, 166), text, fill=(150, 175, 200))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def make_icon(size):
    """PWA 主屏图标：深底 + 青色圆环 + 中心导盲点。"""
    img = Image.new("RGB", (size, size), (8, 12, 18))
    d = ImageDraw.Draw(img)
    m = int(size * 0.12)
    d.ellipse((m, m, size - m, size - m), outline=(40, 224, 168), width=max(3, size // 32))
    r = int(size * 0.16)
    c = size // 2
    d.ellipse((c - r, c - r, c + r, c + r), fill=(90, 169, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


with yolo_cv:
    state["yolo_frame"] = placeholder("等待 DGX YOLO 首帧...")


def http_get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def dgx_health_check():
    try:
        state["dgx_health"] = json.loads(http_get(DGX_HEALTH, timeout=5).decode())
    except Exception as e:
        state["dgx_health"] = {"ok": False, "error": repr(e)[:200]}
    try:
        state["vlm_health"] = json.loads(http_get(VLM_BASE + "/health", timeout=8).decode())
    except Exception as e:
        state["vlm_health"] = {"ok": False, "error": repr(e)[:200]}


def mjpeg_reader():
    """从 ESP32 的 multipart MJPEG 中持续拆出完整 JPEG 帧。"""
    while True:
        if stream_pause.is_set():
            time.sleep(0.15)
            continue
        try:
            req = urllib.request.Request(ESP_STREAM, headers={"User-Agent": "aoxia-lan-hub/1.0"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                stream_active.set()
                buf = b""
                while True:
                    if stream_pause.is_set():
                        raise ConnectionError("stream paused for esp /say")
                    chunk = resp.read(4096)
                    if not chunk:
                        raise ConnectionError("ESP32 stream closed")
                    buf += chunk
                    while True:
                        start = buf.find(b"\xff\xd8")
                        if start < 0:
                            if len(buf) > 4096:
                                buf = buf[-1024:]
                            break
                        if start > 0:
                            buf = buf[start:]
                            start = 0
                        end = buf.find(b"\xff\xd9", start + 2)
                        if end < 0:
                            break
                        frame = buf[start:end + 2]
                        buf = buf[end + 2:]
                        if len(frame) < 1000:
                            continue
                        with raw_cv:
                            state["raw_frame"] = frame
                            state["raw_id"] += 1
                            state["frames_rx"] += 1
                            state["raw_frame_at"] = time.time()
                            state["reader_error"] = None
                            raw_cv.notify_all()
        except Exception as e:
            state["reader_error"] = repr(e)[:240]
            time.sleep(0.8)
        finally:
            stream_active.clear()


def esp_say(text, timeout=8):
    """让眼镜喇叭播报；ESP32-S3 的 [AMP] 故障时仍会返回 ok，但听不到声音。"""
    text = (text or "").strip()
    if not text:
        raise RuntimeError("empty text")
    with esp_say_lock:
        stream_pause.set()
        for _ in range(30):
            if not stream_active.is_set():
                break
            time.sleep(0.1)
        try:
            body = http_get(ESP_BASE + "/say?text=" + urllib.parse.quote(text), timeout=timeout)
            return body.decode("utf-8", "replace").strip()
        finally:
            stream_pause.clear()


def draw_dets(frame, dets):
    img = Image.open(io.BytesIO(frame)).convert("RGB")
    d = ImageDraw.Draw(img)
    color = (0, 230, 190)
    for det in dets:
        box = det.get("box") or []
        if len(box) != 4:
            continue
        try:
            x1, y1, x2, y2 = [float(v) for v in box]
        except Exception:
            continue
        d.rectangle((x1, y1, x2, y2), outline=color, width=3)
        label = "%s %.2f" % (det.get("label", "?"), float(det.get("conf", 0)))
        ty = max(0, int(y1) - 16)
        d.text((int(x1), ty), label, fill=color)
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=82)
    return out.getvalue()


def detect_once(frame=None, timeout=35):
    with detect_lock:
        if frame is None:
            with raw_cv:
                frame = state["raw_frame"]
        if not frame:
            raise RuntimeError("眼镜还没有可用帧")
        req = urllib.request.Request(
            DGX_DETECT,
            data=frame,
            headers={"Content-Type": "image/jpeg"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as r:
            result = json.loads(r.read().decode("utf-8", "replace"))
        annotated = draw_dets(frame, result.get("detections", []))
        with yolo_cv:
            state["yolo_frame"] = annotated
            state["yolo_id"] += 1
            state["yolo_frame_at"] = time.time()
            state["detect_error"] = None
            yolo_cv.notify_all()
        state["last_detect"] = result
        state["last_detect_at"] = time.time()
        state["detect_count"] += 1
        try:
            with open(YOLO_LATEST, "wb") as f:
                f.write(annotated)
        except Exception:
            pass
        # 路线偏离自动纠正：把 box 中心归一化 x 交给算法
        try:
            if state.get("route") and state.get("route_auto"):
                dets = []
                for d in result.get("detections", []):
                    item = dict(d)
                    box = d.get("box") or []
                    if len(box) == 4:
                        try:
                            x1, y1, x2, y2 = [float(v) for v in box]
                            item["x"] = (x1 + x2) / 2.0 / 640.0
                        except Exception:
                            pass
                    dets.append(item)
                rr = route_correction.check_route(
                    dets, state["route"], state["route_idx"], state["route_missed"])
                if rr.get("reason") == "hit":
                    state["route_missed"] = 0
                elif rr.get("reason") in ("deviated", "danger"):
                    state["route_missed"] += 1
                state["route_idx"] = rr.get("idx", state["route_idx"])
                state["route_result"] = rr
        except Exception as e:
            state["route_result"] = {"error": repr(e)[:200]}
        return result


def detector_loop():
    while True:
        time.sleep(DETECT_INTERVAL)
        try:
            detect_once()
        except Exception as e:
            state["detect_error"] = repr(e)[:240]


def deepseek_chat(question, context=None, max_tokens=200):
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key:
        raise RuntimeError("DEEPSEEK_API_KEY 未设置")
    proxy = os.environ.get("DS_PROXY", "http://127.0.0.1:7891")
    if proxy.strip().lower() in ("", "none", "direct"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    else:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    if not context and state.get("last_detect"):
        dets = state["last_detect"].get("detections", [])
        context = json.dumps(dets, ensure_ascii=False)
    messages = [
        {
            "role": "system",
            "content": (
                "你是鳌虾 AI 眼镜的导盲语音助手。用户是视障或弱视者，戴着眼镜，靠耳朵听。"
                "规则：1) 只说一句到两句，口语化，便于 TTS 朗读，不用 Markdown 和列表；"
                "2) 涉及过街、台阶、车辆、用药、求助时，先给明确的保守动作指令（停/等/确认），再说明原因；"
                "3) 看不清、不确定或没有证据时，必须直说不确定，建议用盲杖、听觉或向人二次确认，绝不编造；"
                "4) 绝不替代专业导盲犬、盲杖和医疗建议；5) 回答用中文。"
            ),
        }
    ]
    if context:
        messages.append({"role": "user", "content": "我看到的画面检测：" + str(context)})
        messages.append({"role": "assistant", "content": "好的，我记住了画面内容。"})
    messages.append({"role": "user", "content": question})
    body = json.dumps(
        {
            "model": os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=body,
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST",
    )
    with opener.open(req, timeout=60) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    return data["choices"][0]["message"]["content"], data.get("usage", {})


def vlm_describe(question, frame=None, timeout=90):
    """用 DGX Qwen3-VL 对眼镜当前帧做导盲视觉描述。"""
    if frame is None:
        with raw_cv:
            frame = state["raw_frame"]
    if not frame:
        raise RuntimeError("眼镜还没有可用帧")
    body = json.dumps({
        "image_base64": base64.b64encode(frame).decode("ascii"),
        "question": question or "描述前方画面，并说明是否安全通行",
    }).encode("utf-8")
    req = urllib.request.Request(
        VLM_BASE + "/describe",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    if not data.get("ok"):
        raise RuntimeError(str(data.get("error") or "vlm failed")[:200])
    return data.get("answer", ""), data.get("latency_ms", 0)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        # 客户端异常断连时不要永久挂住线程（实测 WinError 10054 刷屏）
        try:
            self.connection.settimeout(60)
        except Exception:
            pass

    def _raw(self, data, content_type, status=200, cache=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, obj, status=200):
        self._raw(
            json.dumps(obj, ensure_ascii=False).encode("utf-8"),
            "application/json; charset=utf-8",
            status,
        )

    def _text(self, text, status=200):
        self._raw(text.encode("utf-8"), "text/plain; charset=utf-8", status)

    def _placeholder_jpeg(self):
        self._raw(placeholder("等待眼镜画面..."), "image/jpeg", cache=False)

    def _mjpeg(self, cv, id_key, frame_key):
        # 观看端太多时直接拒绝，不无限开线程
        if not stream_sema.acquire(blocking=False):
            self._json({"ok": False, "error": "too many stream viewers",
                        "max_streams": MAX_STREAMS}, 503)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            last = -1
            while True:
                with cv:
                    cv.wait_for(lambda: state[id_key] != last, timeout=10)
                    frame = state[frame_key]
                    last = state[id_key]
                if not frame:
                    continue
                payload = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(frame)).encode("ascii") + b"\r\n\r\n"
                    + frame + b"\r\n"
                )
                try:
                    self.wfile.write(payload)
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
        finally:
            stream_sema.release()

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        if path in ("/", "/index.html", "/portal", "/portal.html"):
            # 统一入口：三语功能导航门户；旧视频墙保留在 /dashboard.html
            try:
                with open(PORTAL_PAGE, "rb") as f:
                    self._raw(f.read(), "text/html; charset=utf-8", cache=True)
            except Exception as e:
                self._text("portal missing: " + repr(e), 500)
        elif path == "/dashboard.html":
            try:
                with open(DASHBOARD, "rb") as f:
                    self._raw(f.read(), "text/html; charset=utf-8", cache=True)
            except Exception as e:
                self._text("dashboard missing: " + repr(e), 500)
        elif path == "/i18n.js":
            try:
                with open(I18N_JS, "rb") as f:
                    self._raw(f.read(), "application/javascript; charset=utf-8", cache=True)
            except Exception as e:
                self._text("i18n missing: " + repr(e), 500)
        elif path in ("/guide", "/guide.html"):
            try:
                with open(GUIDE_PAGE, "rb") as f:
                    self._raw(f.read(), "text/html; charset=utf-8", cache=True)
            except Exception as e:
                self._text("guide page missing: " + repr(e), 500)
        elif path == "/manifest.webmanifest":
            manifest = {
                "name": "鳌虾导盲助手 · AI 眼镜",
                "short_name": "鳌虾导盲",
                "start_url": "/",
                "display": "standalone",
                "background_color": "#080c12",
                "theme_color": "#080c12",
                "orientation": "portrait",
                "icons": [
                    {"src": "/api/icon/192.png", "sizes": "192x192", "type": "image/png"},
                    {"src": "/api/icon/512.png", "sizes": "512x512", "type": "image/png"},
                ],
            }
            self._raw(json.dumps(manifest, ensure_ascii=False).encode("utf-8"),
                      "application/manifest+json; charset=utf-8", cache=True)
        elif path.startswith("/api/icon/"):
            try:
                size = int(path.rsplit("/", 1)[-1].split(".", 1)[0])
            except Exception:
                size = 192
            self._raw(make_icon(size), "image/png", cache=True)
        elif path == "/stream":
            self._mjpeg(raw_cv, "raw_id", "raw_frame")
        elif path == "/yolo_stream":
            self._mjpeg(yolo_cv, "yolo_id", "yolo_frame")
        elif path in ("/api/frame/raw.jpg", "/api/frame/raw"):
            # iOS Safari 不支持 multipart MJPEG，用静态帧轮询代替
            with raw_cv:
                frame = state.get("raw_frame")
            if frame:
                self._raw(frame, "image/jpeg", cache=False)
            else:
                self._placeholder_jpeg()
        elif path in ("/api/frame/yolo.jpg", "/api/frame/yolo"):
            with yolo_cv:
                frame = state.get("yolo_frame")
            if not frame:
                try:
                    with open(YOLO_LATEST, "rb") as f:
                        frame = f.read()
                except Exception:
                    frame = None
            if frame:
                self._raw(frame, "image/jpeg", cache=False)
            else:
                self._placeholder_jpeg()
        elif path == "/api/voiceprint/list":
            try:
                with urllib.request.urlopen(VOICEPRINT_BASE + "/list", timeout=8) as r:
                    self._raw(r.read(), "application/json; charset=utf-8")
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:240]}, 502)
        elif path == "/api/asr_health":
            try:
                with urllib.request.urlopen(ASR_BASE + "/health", timeout=5) as r:
                    base = json.loads(r.read().decode("utf-8", "replace"))
            except Exception as e:
                base = {"ok": False, "error": repr(e)[:200]}
            try:
                with urllib.request.urlopen(ASR_MULTI + "/health", timeout=5) as r:
                    multi = json.loads(r.read().decode("utf-8", "replace"))
            except Exception as e:
                multi = {"ok": False, "error": repr(e)[:200]}
            self._json({"ok": bool(base.get("ok")), "zh": base,
                        "multilang": multi,
                        "languages": ["zh", "yue", "en"]})
        elif path == "/api/guide/kb":
            self._json({"ok": True, "stats": guide_kb.stats(), "rules": guide_kb.all_rules()})
        elif path == "/api/guide/stats":
            self._json({"ok": True, **guide_kb.stats()})
        elif path == "/api/guide/risk":
            dets = (state.get("last_detect") or {}).get("detections", [])
            alert = guide_kb.risk_alert(dets)
            self._json({"ok": True, "alert": alert, "detections": dets})
        elif path == "/api/guide/audio":
            # Harvard Mobilio 风格空间音频导引：把最新检测换算成 rate/pan/pitch
            dets = (state.get("last_detect") or {}).get("detections", [])
            if query.get("dets"):
                try:
                    dets = json.loads(query.get("dets")[0])
                except Exception:
                    pass
            self._json({"ok": True, "audio": guide_kb.mobilio_audio(dets),
                        "config": guide_kb.MOBILIO_AUDIO, "detections": dets})
        elif path == "/api/route/status":
            self._json({
                "ok": True,
                "active": bool(state.get("route")),
                "auto": state.get("route_auto"),
                "route": state.get("route"),
                "idx": state.get("route_idx"),
                "missed": state.get("route_missed"),
                "result": state.get("route_result"),
                "presets": route_correction.PRESET_ROUTES,
            })
        elif path == "/api/route/check":
            # 用最近一次检测结果手动跑一次纠正
            rr = route_correction.check_route(
                ((state.get("last_detect") or {}).get("detections") or []),
                state.get("route") or [], state.get("route_idx", 0),
                state.get("route_missed", 0))
            self._json(rr)
        elif path == "/api/guide/accessibility":
            # UMass NavAble 11 类无障碍设施标签与中文映射
            self._json({"ok": True, "classes": list(guide_kb.NAVABLE_CLASSES),
                        "labels_zh": guide_kb.NAVABLE_ZH,
                        "source": "NavAble NeurIPS 2026 (MIT), UMass/DGIST/BU"})
        elif path == "/api/guide/ask":
            q = (query.get("q") or [""])[0]
            dets = (state.get("last_detect") or {}).get("detections", [])
            r = guide_kb.match(q, dets)
            self._json({"ok": True, **r, "detections": dets})
        elif path == "/remote.html" or path == "/remote":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                with open(REMOTE_PAGE, "rb") as f:
                    self._raw(f.read(), "text/html; charset=utf-8", cache=False)
            except Exception as e:
                self._text("remote page missing: " + repr(e), 500)
        elif path == "/api/location/current":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            loc = state.get("location")
            age = None
            stale = True
            if loc:
                age = max(0, int(time.time() - float(loc.get("server_ts", 0))))
                stale = age > 120
            self._json({"ok": True, "location": loc, "age_s": age,
                        "stale": stale, "tailscale": "100.90.136.43:19097"})
        elif path == "/api/remote/inbox":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                after = int((query.get("after") or ["0"])[0])
            except Exception:
                after = 0
            msgs = [m for m in state["remote_inbox"] if int(m.get("seq", 0)) > after]
            self._json({"ok": True, "messages": msgs[-20:],
                        "last_seq": state["remote_seq"], "server_ts": time.time()})
        elif path == "/api/remote/history":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                after = int((query.get("after") or ["0"])[0])
            except Exception:
                after = 0
            items = [m for m in state["remote_history"] if int(m.get("seq", 0)) > after]
            self._json({"ok": True, "items": items[-50:],
                        "last_seq": state["remote_history"][-1]["seq"] if state["remote_history"] else 0,
                        "server_ts": time.time()})
        elif path == "/api/vlm/health":
            try:
                with urllib.request.urlopen(VLM_BASE + "/health", timeout=6) as r:
                    self._raw(r.read(), "application/json; charset=utf-8")
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:240]}, 502)
        elif path == "/api/vlm/describe":
            q = (query.get("q") or ["描述前方画面，并说明是否安全通行"])[0]
            try:
                ans, ms = vlm_describe(q)
                self._json({"ok": True, "answer": ans, "tts": ans,
                            "source": "local_vlm_qwen3vl2b", "latency_ms": ms})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 502)
        elif path == "/api/status":
            self._json(
                {
                    "ok": True,
                    "service": "aoxia-glasses-lan-hub",
                    "version": "1.0",
                    "port": PORT,
                    "lan_url": "http://%s:%d/" % (LAN_IP, PORT),
                    "ap_url": "http://%s:%d/" % (AP_IP, PORT),
                    "esp_base": ESP_BASE,
                    "esp_stream": ESP_STREAM,
                    "dgx_detect": DGX_DETECT,
                    "dgx_health": state["dgx_health"],
                    "frames_rx": state["frames_rx"],
                    "raw_id": state["raw_id"],
                    "yolo_id": state["yolo_id"],
                    "raw_frame_at": state["raw_frame_at"],
                    "yolo_frame_at": state["yolo_frame_at"],
                    "detect_count": state["detect_count"],
                    "last_detect_at": state["last_detect_at"],
                    "last_detect": state["last_detect"],
                    "reader_error": state["reader_error"],
                    "detect_error": state["detect_error"],
                    "uptime_s": int(time.time() - state["started_at"]),
                    "detect_interval_s": DETECT_INTERVAL,
                    "audio_note": "ESP32-S3 无经典蓝牙 A2DP，音乐由浏览器输出设备播放",
                    "guide_kb": guide_kb.stats(),
                    "route": {
                        "active": bool(state.get("route")),
                        "idx": state.get("route_idx"),
                        "result": state.get("route_result"),
                    },
                    "vlm_health": state.get("vlm_health"),
                    "apk_url": "http://%s:%d/apk/aoxia-glasses.apk" % (LAN_IP, PORT),
                    "apk_note": "手机 MTP 模式无法 adb 安装，用手机浏览器下载后手动点装",
                    "last_esp_say": state.get("last_esp_say"),
                    "remote": {
                        "console": "http://%s:%d/remote.html" % (LAN_IP, PORT),
                        "tailscale_console": "http://100.90.136.43:%d/remote.html" % PORT,
                        "location": state.get("location"),
                        "remote_seq": state.get("remote_seq"),
                        "history_count": len(state.get("remote_history") or []),
                        "token_required": bool(REMOTE_TOKEN),
                    },
                    "models": {
                        "yolo": "yolov8n.pt (DGX 8899)",
                        "vlm": "Qwen3-VL-2B-Instruct (DGX 18001)",
                        "asr": "SenseVoice small int8 (DGX 8911)",
                        "voiceprint": "CAM++ 192d (DGX 8910)",
                        "llm": "DeepSeek cloud (key in .env)",
                    },
                }
            )
        elif path == "/api/esp_say":
            text = (query.get("text") or query.get("q") or [""])[0]
            try:
                reply = esp_say(text)
                state["last_esp_say"] = {"at": time.time(), "text": text[:120], "reply": reply}
                self._json({
                    "ok": True, "reply": reply, "text": text,
                    "amp_note": "ESP32-S3 实测 [AMP] 初始化失败，喇叭无声；本接口协议正常",
                })
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:240]}, 502)
        elif path == "/api/esp_stat":
            try:
                self._raw(http_get(ESP_BASE + "/stat", timeout=4), "application/json; charset=utf-8")
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:200]}, 502)
        elif path == "/api/esp":
            ep = (query.get("endpoint") or ["stat"])[0]
            if ep not in ("stat", "see", "rec"):
                self._json({"ok": False, "error": "endpoint not allowed"}, 400)
                return
            try:
                body = http_get(ESP_BASE + "/" + ep, timeout=5)
                ctype = "application/json; charset=utf-8" if body.lstrip().startswith(b"{") else "text/plain; charset=utf-8"
                self._raw(body, ctype)
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:200]}, 502)
        elif path == "/api/detect_now":
            try:
                self._json({"ok": True, **detect_once()})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        elif path == "/audio/short_song.wav":
            song = os.path.join(BASE_DIR, "audio", "short_song.wav")
            try:
                with open(song, "rb") as f:
                    self._raw(f.read(), "audio/wav", cache=True)
            except Exception as e:
                self._text("song missing: " + repr(e), 404)
        elif urllib.parse.unquote(path) in (
            "/完整交付说明-最终.md",
            "/完整启动说明-2026-12-16.md",
            "/evidence/AI视觉模型部署与内测覆盖审计-2026-12-16.md",
        ):
            # 交付文档直接可读；只允许白名单文件，不开放目录遍历
            relative = urllib.parse.unquote(path).lstrip("/")
            doc = os.path.abspath(os.path.join(BASE_DIR, relative))
            try:
                if os.path.commonpath([BASE_DIR, doc]) != BASE_DIR:
                    raise ValueError("outside base dir")
                with open(doc, "rb") as f:
                    self._raw(f.read(), "text/plain; charset=utf-8", cache=True)
            except Exception as e:
                self._text("doc missing: " + repr(e), 404)
        elif path == "/report.html":
            report = os.path.join(BASE_DIR, "report.html")
            try:
                with open(report, "rb") as f:
                    self._raw(f.read(), "text/html; charset=utf-8", cache=True)
            except Exception as e:
                self._text("report missing: " + repr(e), 404)
        elif path == "/evidence/yolo_stream_latest.jpg":
            try:
                with open(YOLO_LATEST, "rb") as f:
                    self._raw(f.read(), "image/jpeg", cache=True)
            except Exception as e:
                self._text("no frame: " + repr(e), 404)
        elif path in ("/apk", "/apk/aoxia-glasses.apk", "/download/apk"):
            # 手机在 MTP 模式下无法 adb install，走浏览器下载后手动点装
            apk = os.environ.get("APK_PATH", "E:/ai-glasses-apk/build/aoxia-glasses-v13.apk")
            try:
                with open(apk, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Content-Disposition",
                                 'attachment; filename="%s"' % os.path.basename(apk))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
            except Exception as e:
                self._json({"ok": False, "error": "apk missing: " + repr(e)[:200],
                            "path": apk}, 404)
        elif path == "/health":
            self._json({"ok": True, "service": "lan-hub", "port": PORT})
        else:
            self._json({"ok": False, "error": "not found", "path": path}, 404)

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        if parsed.path == "/api/asr":
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(n)
                if not body:
                    self._json({"ok": False, "error": "empty audio"}, 400)
                    return
                lang = "zh"
                for kv in (parsed.query or "").split("&"):
                    if kv.startswith("lang="):
                        lang = kv.split("=", 1)[1]
                # 三语统一走 8912（内部国语转发到 8911），失败回退直连 8911
                target = ASR_MULTI + "/asr?lang=" + urllib.parse.quote(lang or "zh")
                try:
                    req = urllib.request.Request(
                        target, data=body,
                        headers={"Content-Type": "audio/wav"}, method="POST")
                    with urllib.request.urlopen(req, timeout=90) as r:
                        self._raw(r.read(), "application/json; charset=utf-8")
                except Exception:
                    req = urllib.request.Request(
                        ASR_BASE + "/asr", data=body,
                        headers={"Content-Type": "audio/wav"}, method="POST")
                    with urllib.request.urlopen(req, timeout=60) as r:
                        self._raw(r.read(), "application/json; charset=utf-8")
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 502)
        elif parsed.path in ("/api/voiceprint/enroll", "/api/voiceprint/verify"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(n)
                if not body:
                    self._json({"ok": False, "error": "empty wav"}, 400)
                    return
                target = "/enroll" if parsed.path.endswith("/enroll") else "/verify"
                url = VOICEPRINT_BASE + target
                if parsed.query:
                    url += "?" + parsed.query
                req = urllib.request.Request(
                    url,
                    data=body,
                    headers={"Content-Type": "audio/wav"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=30) as r:
                    self._raw(r.read(), "application/json; charset=utf-8")
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 502)
        elif parsed.path in ("/api/chat", "/api/guide/chat"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(n) or b"{}")
                q = str(payload.get("q") or "前面有什么")
                dets = (state.get("last_detect") or {}).get("detections", [])
                # 本地导盲知识库优先：无网、隐私、低延迟都能回答
                local = guide_kb.match(q, dets)
                if local["matched"] and not payload.get("force_cloud"):
                    # 视觉类问题优先用本地 VLM 看真实画面，失败回退到检测结果模板
                    wants_vlm = local["cat"] == "视觉" or payload.get("use_vlm")
                    if wants_vlm:
                        try:
                            ans, ms = vlm_describe(q)
                            self._json({
                                "ok": True, "answer": ans, "tts": ans,
                                "source": "local_vlm_qwen3vl2b", "id": local["id"],
                                "cat": local["cat"], "latency_ms": ms, "usage": {},
                            })
                            return
                        except Exception:
                            pass
                    self._json({
                        "ok": True, "answer": local["answer"], "tts": local["tts"],
                        "source": "local_kb", "id": local["id"], "cat": local["cat"],
                        "score": local["score"], "usage": {},
                    })
                    return
                # 云端对话：欠费/无网/超时全部回退本地，绝不把 402/401 暴露给眼镜
                ans = None
                source = None
                usage = {}
                try:
                    ans, usage = deepseek_chat(
                        q,
                        payload.get("context"),
                        int(payload.get("max_tokens") or 200),
                    )
                    source = "cloud_deepseek"
                except Exception as cloud_err:
                    cloud_msg = repr(cloud_err)
                    print("[CHAT] cloud fallback: %s" % cloud_msg[:160], flush=True)
                    # 1) 本地 VLM 看真实画面
                    try:
                        ans, ms = vlm_describe(q)
                        if ans:
                            source = "local_vlm_qwen3vl2b"
                            usage = {"latency_ms": ms, "fallback": cloud_msg[:80]}
                    except Exception:
                        pass
                    # 2) 模糊本地知识库兜底
                    if not ans:
                        fuzzy = guide_kb.match(q, dets)
                        if fuzzy.get("matched"):
                            ans = fuzzy.get("tts") or fuzzy.get("answer")
                            source = "local_kb_fallback"
                        else:
                            ans = "我这边网络暂时不通，没法确认。请先停下，用盲杖探一探，或者问身边的人。"
                            source = "offline_safe"
                        usage = {"fallback": cloud_msg[:80]}
                self._json({
                    "ok": True, "answer": ans, "tts": ans,
                    "source": source, "usage": usage,
                })
            except Exception as e:
                # 最外层兜底：任何异常都要给眼镜一句可播报的安全话术
                self._json({
                    "ok": True,
                    "answer": "我暂时没法确认，请先停下，用盲杖确认周围再走。",
                    "tts": "我暂时没法确认，请先停下，用盲杖确认周围再走。",
                    "source": "emergency_safe", "error": repr(e)[:200],
                })
        elif parsed.path == "/api/location/report":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
                lat = float(body.get("lat"))
                lon = float(body.get("lon"))
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError("lat/lon out of range")
                loc = {
                    "lat": lat,
                    "lon": lon,
                    "accuracy": body.get("accuracy"),
                    "altitude": body.get("altitude"),
                    "speed": body.get("speed"),
                    "bearing": body.get("bearing"),
                    "provider": str(body.get("provider") or "unknown")[:40],
                    "device": str(body.get("device") or "aoxia-glasses")[:60],
                    "app": str(body.get("app") or "v11")[:20],
                    "phone_ts": body.get("ts"),
                    "server_ts": time.time(),
                }
                state["location"] = loc
                self._json({"ok": True, "location": loc,
                            "map_url": "https://uri.amap.com/marker?position=%s,%s"
                                       % (lon, lat)})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 400)
        elif parsed.path == "/api/remote/send":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
                text = str(body.get("text") or "").strip()
                if not text:
                    self._json({"ok": False, "error": "text required"}, 400)
                    return
                state["remote_seq"] += 1
                msg = {"seq": state["remote_seq"], "text": text[:500],
                       "from": str(body.get("from") or "remote")[:40],
                       "ts": time.time(), "ack": False}
                remote_push(state["remote_inbox"], msg)
                self._json({"ok": True, "seq": msg["seq"], "text": msg["text"],
                            "delivery": "手机 APK 轮询后播报（TTS + ESP32 /say）"})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 400)
        elif parsed.path == "/api/remote/reply":
            if not remote_authorized(self, parsed):
                self._json({"ok": False, "error": "unauthorized"}, 401)
                return
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
                text = str(body.get("text") or "").strip()
                if not text:
                    self._json({"ok": False, "error": "text required"}, 400)
                    return
                seq = state["remote_history"][-1]["seq"] + 1 if state["remote_history"] else 1
                item = {"seq": seq, "text": text[:500],
                        "kind": str(body.get("kind") or "reply")[:30],
                        "ts": time.time()}
                remote_push(state["remote_history"], item)
                if body.get("ack_seq"):
                    try:
                        ack = int(body.get("ack_seq"))
                        for m in state["remote_inbox"]:
                            if int(m.get("seq", 0)) == ack:
                                m["ack"] = True
                    except Exception:
                        pass
                self._json({"ok": True, "seq": seq})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 400)
        elif parsed.path == "/api/detect_now":
            try:
                self._json({"ok": True, **detect_once()})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 500)
        elif parsed.path == "/api/route/set":
            try:
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n).decode("utf-8", "replace") or "{}")
                preset = body.get("preset")
                route = body.get("route")
                if preset and preset in route_correction.PRESET_ROUTES:
                    route = route_correction.PRESET_ROUTES[preset]
                if not isinstance(route, list):
                    self._json({"ok": False, "error": "route must be a list"}, 400)
                    return
                state["route"] = route
                state["route_idx"] = int(body.get("idx", 0))
                state["route_missed"] = 0
                state["route_auto"] = bool(body.get("auto", True))
                state["route_result"] = None
                self._json({"ok": True, "route": route, "auto": state["route_auto"]})
            except Exception as e:
                self._json({"ok": False, "error": repr(e)[:300]}, 400)
        elif parsed.path == "/api/route/reset":
            state["route"] = None
            state["route_idx"] = 0
            state["route_missed"] = 0
            state["route_result"] = None
            self._json({"ok": True, "reset": True})
        elif parsed.path == "/api/route/vibrate":
            # 返回震动模式给 App/Web 播放（不在网关侧执行）
            pat = (state.get("route_result") or {}).get("vibration") or []
            self._json({"ok": True, "pattern": pat,
                        "speak": (state.get("route_result") or {}).get("speak", "")})
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Aoxia-Token")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


class HubServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def handle_error(self, request, client_address):
        # 客户端断开造成的 ConnectionResetError 是常态，别刷整页 traceback
        etype, _, _ = sys.exc_info()
        if etype in (ConnectionResetError, BrokenPipeError, ConnectionAbortedError,
                     TimeoutError):
            return
        traceback.print_exc()


def main():
    if os.path.isfile(PID_FILE):
        try:
            with open(PID_FILE, "r", encoding="ascii") as f:
                old_pid = int(f.read().strip())
            if old_pid != os.getpid() and pid_alive(old_pid):
                print("[ABORT] hub already running, pid=%d" % old_pid, flush=True)
                return
        except (ValueError, OSError):
            pass
    with open(PID_FILE, "w", encoding="ascii") as f:
        f.write(str(os.getpid()))
    # 默认线程栈在 Windows 上会预留较大 commit；512KB 对这个服务足够
    try:
        threading.stack_size(512 * 1024)
    except (ValueError, RuntimeError):
        pass
    dgx_health_check()
    threading.Thread(target=mjpeg_reader, daemon=True, name="esp-mjpeg-reader").start()
    threading.Thread(target=detector_loop, daemon=True, name="dgx-yolo-detector").start()
    srv = HubServer(("0.0.0.0", PORT), H)
    print("[RUN] AI Glasses LAN Hub on 0.0.0.0:%d" % PORT, flush=True)
    print("[LAN] http://%s:%d/" % (LAN_IP, PORT), flush=True)
    print("[AP ] http://%s:%d/" % (AP_IP, PORT), flush=True)
    print("[DGX] %s" % DGX_HEALTH, flush=True)
    print("[ESP] %s" % ESP_STREAM, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass


if __name__ == "__main__":
    main()
