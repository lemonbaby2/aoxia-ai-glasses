#!/usr/bin/env python3
"""AI-Glasses 视觉模型部署与内测覆盖实时审计。

用法: python model_audit.py [--base http://127.0.0.1:19097]
输出: evidence/model_audit_<YYYY-MM-DD>.json
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
EVIDENCE = os.path.join(HERE, "evidence")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:19097")
    args = ap.parse_args()
    base = args.base.rstrip("/")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path, timeout=10):
        with opener.open(base + path, timeout=timeout) as r:
            return r.status, r.read()

    def post(path, payload, timeout=45):
        req = urllib.request.Request(
            base + path,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        t0 = time.time()
        with opener.open(req, timeout=timeout) as r:
            return r.status, time.time() - t0, r.read()

    report = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "base": base, "checks": {}}

    for name, path in [
        ("gateway_health", "/health"),
        ("status", "/api/status"),
        ("vlm_health", "/api/vlm/health"),
        ("asr_health", "/api/asr_health"),
        ("voiceprint_list", "/api/voiceprint/list"),
        ("esp_stat", "/api/esp_stat"),
        ("route_status", "/api/route/status"),
        ("guide_stats", "/api/guide/stats"),
    ]:
        try:
            code, raw = get(path)
            data = json.loads(raw)
            if name == "status":
                data = {
                    k: data.get(k)
                    for k in (
                        "models", "dgx_health", "vlm_health", "frames_rx",
                        "raw_id", "detect_count", "reader_error", "detect_error",
                    )
                }
            report["checks"][name] = {"ok": True, "http": code, "data": data}
        except Exception as e:
            report["checks"][name] = {"ok": False, "error": repr(e)[:200]}

    for name, path in [
        ("frame_raw", "/api/frame/raw.jpg?t=%d" % int(time.time() * 1000)),
        ("frame_yolo", "/api/frame/yolo.jpg?t=%d" % int(time.time() * 1000)),
    ]:
        try:
            code, raw = get(path, 12)
            report["checks"][name] = {
                "ok": code == 200 and raw[:2] == b"\xff\xd8",
                "bytes": len(raw),
                "jpeg": raw[:2] == b"\xff\xd8",
            }
        except Exception as e:
            report["checks"][name] = {"ok": False, "error": repr(e)[:200]}

    for name, path, payload in [
        ("yolo_detect", "/api/detect_now", {}),
        ("vlm_infer", "/api/chat", {"q": "前方有什么，安全吗？", "use_vlm": True}),
    ]:
        try:
            code, elapsed, raw = post(path, payload)
            data = json.loads(raw)
            item = {"ok": True, "http": code, "seconds": round(elapsed, 2)}
            if name == "yolo_detect":
                item.update({"count": data.get("count"), "ms": data.get("ms"), "size": data.get("size")})
            else:
                item.update({"source": data.get("source"), "answer": str(data.get("answer") or "")[:200]})
            report["checks"][name] = item
        except Exception as e:
            report["checks"][name] = {"ok": False, "error": repr(e)[:200]}

    # 未部署能力探测：这些路径若存在才算部署，404 即确认缺口
    for name, path in [
        ("sam_segment", "/api/sam/segment"),
        ("segment_anything", "/api/segment"),
        ("openvocab_detect", "/api/openvocab/detect"),
        ("grounding_dino", "/api/grounding/detect"),
    ]:
        try:
            code, _ = get(path, 4)
            report["checks"][name] = {"ok": True, "http": code, "note": "接口存在"}
        except urllib.error.HTTPError as e:
            report["checks"][name] = {"ok": False, "http": e.code, "note": "接口不存在（未部署）"}
        except Exception as e:
            report["checks"][name] = {"ok": False, "note": "不可达 " + repr(e)[:100]}

    os.makedirs(EVIDENCE, exist_ok=True)
    out = os.path.join(EVIDENCE, "model_audit_%s.json" % time.strftime("%Y-%m-%d"))
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    for k, v in report["checks"].items():
        detail = v.get("data") or v.get("note") or v.get("answer") or v.get("count") or v.get("error") or ""
        print("%-18s %-5s %s" % (k, v.get("ok"), str(detail)[:150]))
    print("\nSaved:", out)


if __name__ == "__main__":
    main()
