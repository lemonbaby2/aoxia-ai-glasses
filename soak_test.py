# -*- coding: utf-8 -*-
"""早间长稳定性内测：从启动跑到指定结束时间（默认 07:30）。

每轮探测：
  1. 本机网关 19097 /health + /api/status（帧数、检测数、错误）
  2. DGX YOLO 8899 /health
  3. DGX ASR 8911 /health
  4. DGX 声纹 8910 /health（经网关代理）
  5. DGX VLM 18001 /health（经网关代理）
  6. ESP32 眼镜 192.168.4.1 /stat（若可达）
  7. 手机 APK 进程 + Tailscale tun0（经 ADB）
  8. 路线纠正 API /api/route/status

输出：
  evidence/soak_log.jsonl   每轮一行 JSON
  evidence/soak_report.md   结束时汇总报告（成功率、掉线次数、首末对比）
"""
import json, os, time, subprocess, urllib.request, sys
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.join(BASE, "evidence")
os.makedirs(EVID, exist_ok=True)
LOG = os.path.join(EVID, "soak_log.jsonl")
REPORT = os.path.join(EVID, "soak_report.md")
ADB = "E:/ai-glasses-apk/toolchain/platform-tools/adb.exe"
GW = "http://192.168.1.71:19097"
INTERVAL = 60  # 秒

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def http_get(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": "aoxia-soak/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")

def probe_json(name, url, timeout=8):
    try:
        body = http_get(url, timeout)
        d = json.loads(body)
        return {"name": name, "ok": bool(d.get("ok", True)), "data": d}
    except Exception as e:
        return {"name": name, "ok": False, "error": repr(e)[:200]}

def adb_out(args, timeout=10):
    try:
        r = subprocess.run([ADB] + args, capture_output=True, text=True,
                           timeout=timeout, encoding="utf-8", errors="replace")
        return (r.stdout or "").strip()
    except Exception as e:
        return ""

def one_round():
    row = {"ts": now(), "epoch": int(time.time())}
    # 网关
    g = probe_json("gateway", GW + "/health", 6)
    row["gateway"] = g["ok"]
    st = probe_json("status", GW + "/api/status", 6)
    if st.get("ok") and isinstance(st.get("data"), dict):
        d = st["data"]
        row["uptime_s"] = d.get("uptime_s")
        row["frames_rx"] = d.get("frames_rx")
        row["detect_count"] = d.get("detect_count")
        row["reader_error"] = d.get("reader_error")
        row["detect_error"] = d.get("detect_error")
        row["route_active"] = (d.get("route") or {}).get("active")
    else:
        row["status_ok"] = False
    # DGX 各服务（直连）
    row["yolo"] = probe_json("yolo", "http://192.168.1.217:8899/health", 6)["ok"]
    row["asr"] = probe_json("asr", "http://192.168.1.217:8911/health", 6)["ok"]
    row["vlm"] = probe_json("vlm", GW + "/api/vlm/health", 8)["ok"]
    row["voiceprint"] = probe_json("vp", GW + "/api/voiceprint/list", 8)["ok"]
    # 路线纠正
    rt = probe_json("route", GW + "/api/route/status", 6)
    row["route_api"] = rt["ok"]
    row["route_presets"] = list((rt.get("data") or {}).get("presets", {}).keys())
    # ESP32
    try:
        esp = http_get("http://192.168.4.1/stat", 4)
        row["esp32"] = True
        row["esp_frames"] = None
    except Exception:
        row["esp32"] = False
    # 手机
    pid = adb_out(["shell", "pidof", "com.aoxia.glasses"])
    row["apk_pid"] = pid.split()[0] if pid else None
    # 不硬编码 tun0：Android Tailscale 接口可能变成 tun1/tun2
    tun = adb_out(["shell", "ip", "addr"]) or ""
    row["phone_tailnet"] = ("100." in tun) and ("tun" in tun.lower())
    return row

def write_row(row):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")

def make_report(rows, start, end):
    n = len(rows)
    def ok(k): return sum(1 for r in rows if r.get(k)) 
    dur = int((end - start).total_seconds() / 60)
    first = rows[0] if rows else {}
    last = rows[-1] if rows else {}
    lines = [
        "# 早间稳定性内测报告",
        "",
        "- 起止：%s → %s（约 %d 分钟）" % (start.strftime("%Y-%m-%d %H:%M"), end.strftime("%Y-%m-%d %H:%M"), dur),
        "- 采样轮数：%d" % n,
        "",
        "## 各子系统成功率",
        "",
        "| 子系统 | 成功轮 | 总轮 | 成功率 |",
        "|---|---|---|---|",
    ]
    keys = [("gateway","网关19097"),("yolo","YOLO DGX"),("asr","ASR DGX"),
            ("vlm","VLM DGX"),("voiceprint","声纹 DGX"),("route_api","路线纠正API"),
            ("esp32","ESP32眼镜"),("phone_tailnet","手机Tailscale")]
    for k, label in keys:
        c = ok(k)
        lines.append("| %s | %d | %d | %.1f%% |" % (label, c, n, 100.0*c/n if n else 0))
    lines += [
        "",
        "## 帧流与检测",
        "",
        "- 首轮收帧：%s，末轮收帧：%s，增量：%s" % (
            first.get("frames_rx"), last.get("frames_rx"),
            (last.get("frames_rx",0) - first.get("frames_rx",0)) if first.get("frames_rx") is not None and last.get("frames_rx") is not None else "N/A"),
        "- 首轮检测：%s，末轮检测：%s" % (first.get("detect_count"), last.get("detect_count")),
        "- reader 错误轮数：%d，detect 错误轮数：%d" % (
            sum(1 for r in rows if r.get("reader_error")),
            sum(1 for r in rows if r.get("detect_error"))),
        "- 路线导航激活轮数：%d" % ok("route_active"),
        "- APK 进程存活轮数：%d" % sum(1 for r in rows if r.get("apk_pid")),
        "",
        "## 结论",
        "",
    ]
    core = [r.get("gateway") for r in rows]
    if core and all(core):
        lines.append("网关全程在线，核心服务稳定。")
    else:
        lines.append("网关出现过 %d 轮不可用，需检查进程/内存/pagefile。" % (n - ok("gateway")))
    lines.append("详细逐轮数据见 `soak_log.jsonl`。")
    with open(REPORT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

def main():
    end_h, end_m = (7, 30)
    if len(sys.argv) >= 3:
        end_h, end_m = int(sys.argv[1]), int(sys.argv[2])
    start = datetime.now()
    end = start.replace(hour=end_h, minute=end_m, second=0, microsecond=0)
    if end <= start:
        end = end.replace(day=end.day + 1)
    print("SOAK START %s -> %s, interval=%ds" % (start, end, INTERVAL), flush=True)
    rows = []
    while datetime.now() < end:
        try:
            row = one_round()
            rows.append(row)
            write_row(row)
            print("[%s] gw=%s yolo=%s asr=%s vlm=%s vp=%s esp=%s apk=%s tn=%s frames=%s" % (
                row["ts"], row.get("gateway"), row.get("yolo"), row.get("asr"),
                row.get("vlm"), row.get("voiceprint"), row.get("esp32"),
                bool(row.get("apk_pid")), row.get("phone_tailnet"), row.get("frames_rx")), flush=True)
        except Exception as e:
            print("[%s] ROUND ERROR %s" % (now(), repr(e)[:200]), flush=True)
        time.sleep(INTERVAL)
    make_report(rows, start, end)
    print("SOAK DONE report=%s" % REPORT, flush=True)

if __name__ == "__main__":
    main()
