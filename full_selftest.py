# -*- coding: utf-8 -*-
"""全链路内测：把本地模型 + 云端模型 + ESP32 + 导盲算法逐项跑一遍，落盘 JSON 报告。"""
import json, os, time, urllib.request, urllib.parse, base64

BASE = "http://127.0.0.1:19097"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "evidence", "full_selftest.json")


def call(path, method="GET", payload=None, timeout=30, raw=False):
    t = time.time()
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with OPENER.open(req, timeout=timeout) as r:
            body = r.read()
            code = r.status
        try:
            result = json.loads(body.decode("utf-8"))
        except Exception:
            result = body.decode("utf-8", "replace")[:400] if raw else {"bytes": len(body)}
        return {"ok": True, "http": code, "ms": round((time.time() - t) * 1000, 1), "data": result}
    except Exception as e:
        return {"ok": False, "error": repr(e)[:300], "ms": round((time.time() - t) * 1000, 1)}


def main():
    r = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "base": BASE, "tests": {}}
    T = r["tests"]

    T["hub_health"] = call("/health")
    T["guide_stats"] = call("/api/guide/stats")
    T["guide_kb"] = call("/api/guide/kb")
    T["guide_ask_wake"] = call("/api/guide/ask?q=" + urllib.parse.quote("小度小度"))
    T["guide_ask_access"] = call("/api/guide/ask?q=" + urllib.parse.quote("斑马线在哪"))
    T["accessibility"] = call("/api/guide/accessibility")
    T["audio_mobilio"] = call("/api/guide/audio?dets=" +
        urllib.parse.quote(json.dumps([{"label": "car", "conf": 0.85, "x": 0.18, "dist": 0.5}])))

    T["yolo_health"] = call("/api/status")
    T["yolo_detect"] = call("/api/detect_now", timeout=90)
    T["asr_health"] = call("/api/asr_health")
    T["voiceprint_list"] = call("/api/voiceprint/list")
    T["vlm_health"] = call("/api/vlm/health")
    T["esp_stat"] = call("/api/esp_stat")
    T["audio_file"] = call("/audio/short_song.wav", raw=True)
    T["guide_page"] = call("/guide.html", raw=True)
    T["dashboard_page"] = call("/dashboard.html", raw=True)

    T["chat_cloud"] = call("/api/chat", "POST",
        {"q": "一句话说明你是什么", "max_tokens": 60}, timeout=60)
    T["chat_vlm"] = call("/api/chat", "POST",
        {"q": "描述前方画面并用一句话给出通行建议", "use_vlm": True}, timeout=180)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)

    print("REPORT", OUT)
    for k, v in T.items():
        flag = "OK " if v.get("ok") and v.get("http", 200) < 400 else "FAIL"
        extra = ""
        d = v.get("data")
        if isinstance(d, dict):
            extra = " ".join("%s=%s" % (kk, str(vv)[:40]) for kk, vv in list(d.items())[:3])
        elif isinstance(d, str):
            extra = d[:60]
        print("%-4s %-18s %6sms  %s" % (flag, k, v.get("ms"), extra.replace("\n", " ")))
    ok = sum(1 for v in T.values() if v.get("ok") and v.get("http", 200) < 400)
    print("SUMMARY %d/%d passed" % (ok, len(T)))


if __name__ == "__main__":
    main()
