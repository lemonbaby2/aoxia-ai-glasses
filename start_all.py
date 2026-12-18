#!/usr/bin/env python3
"""AI-Glasses 全链路一键启动 + 自检（本机控制平面）。

架构：模型全部留在 DGX / 云端，本机只跑网关，眼镜端零推理。
用法:
  python start_all.py            # 启动网关 + 全链路自检（含 DGX 状态）
  python start_all.py --check    # 只自检，不启动
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
HUB = os.path.join(HERE, "glasses_lan_hub.py")
PID_FILE = os.path.join(HERE, "hub.pid")
LOCAL = "http://127.0.0.1:19097"
TAILSCALE = "http://100.90.136.43:19097"
DGXCTL = "E:/.dgx/dgxctl.py"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def http_get(url, timeout=8):
    with OPENER.open(url, timeout=timeout) as r:
        return r.status, r.read()


def http_post(url, payload, timeout=45):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with OPENER.open(req, timeout=timeout) as r:
        return r.status, r.read()


def hub_alive():
    try:
        c, b = http_get(LOCAL + "/health", 3)
        return c == 200
    except Exception:
        return False


def ensure_hub():
    if hub_alive():
        print("[HUB] already online")
        return True
    print("[HUB] starting...")
    log = open(os.path.join(HERE, "evidence", "hub_autostart.log"), "a", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if os.name == "nt" else 0
    subprocess.Popen([PY, "-u", HUB], cwd=HERE, stdout=log, stderr=subprocess.STDOUT,
                     creationflags=flags)
    log.close()
    for _ in range(20):
        time.sleep(1)
        if hub_alive():
            print("[HUB] started")
            return True
    print("[HUB] FAILED to start")
    return False


def dgx_status():
    """调用已有 dgxctl 查询 DGX 状态；失败不算致命。"""
    try:
        r = subprocess.run(
            [PY, DGXCTL, "run", "-H", "old",
             "bash ~/dgx_aoxia_services.sh status 2>/dev/null || "
             "for p in 8899 18001 8911 8910; do curl -s --max-time 2 -o /dev/null -w \"$p=%{http_code} \" http://127.0.0.1:$p/health; done"],
            capture_output=True, text=True, timeout=60,
        )
        return (r.stdout or r.stderr).strip()
    except Exception as e:
        return "DGX check unavailable: " + repr(e)[:120]


def check(include_dgx=True):
    results = {}
    endpoints = [
        ("gateway", LOCAL + "/health"),
        ("tailscale", TAILSCALE + "/health"),
        ("vlm_health", LOCAL + "/api/vlm/health"),
        ("asr_health", LOCAL + "/api/asr_health"),
        ("voiceprint", LOCAL + "/api/voiceprint/list"),
        ("route_api", LOCAL + "/api/route/status"),
        ("esp32", LOCAL + "/api/esp_stat"),
        ("portal", LOCAL + "/portal.html"),
        ("i18n_js", LOCAL + "/i18n.js"),
        ("guide_page", LOCAL + "/guide.html"),
        ("remote_console", LOCAL + "/remote.html"),
    ]
    for name, url in endpoints:
        try:
            c, b = http_get(url, 12)
            results[name] = (c == 200, "http=%d bytes=%d" % (c, len(b)))
        except Exception as e:
            results[name] = (False, repr(e)[:110])

    for name, payload, extract in [
        ("yolo_detect", {}, lambda d: "count=%s ms=%s" % (d.get("count"), d.get("ms"))),
        ("vlm_infer", {"q": "前方安全吗", "use_vlm": True},
         lambda d: "source=%s answer=%s" % (d.get("source"), str(d.get("answer"))[:60])),
    ]:
        try:
            c, b = http_post(LOCAL + ("/api/detect_now" if name == "yolo_detect" else "/api/chat"), payload)
            d = json.loads(b)
            results[name] = (c == 200, extract(d))
        except Exception as e:
            results[name] = (False, repr(e)[:110])

    if include_dgx:
        try:
            out = dgx_status()
            ok = out.count("ONLINE") >= 4 or "8899=200" in out
            results["dgx_services"] = (ok, out[:600].replace("\n", " | "))
        except Exception as e:
            results["dgx_services"] = (False, repr(e)[:110])

    print("\n== AI-Glasses 全链路状态 ==")
    for k, (ok, detail) in results.items():
        print("%-16s %-4s %s" % (k, "OK" if ok else "FAIL", detail))
    passed = sum(1 for ok, _ in results.values() if ok)
    print("\n%d/%d passed" % (passed, len(results)))
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只检查不启动")
    args = ap.parse_args()
    if not args.check and not ensure_hub():
        return 1
    check(include_dgx=not args.check)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
