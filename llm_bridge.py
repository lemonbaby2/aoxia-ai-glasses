"""
DeepSeek 云端 LLM 桥接（供眼镜/DGX 调用）
- API key 从环境变量 DEEPSEEK_API_KEY 读取，绝不硬编码
- 提供两种模式：单次对话 CLI + 本地 HTTP 服务(/chat)
- 眼镜端 /see 识别结果可以作为 context 传入，生成语音播报文本

用法:
  set DEEPSEEK_API_KEY=...   (Windows)
  python llm_bridge.py --test                      # 单次连通测试
  python llm_bridge.py --serve --port 8901          # 启动 HTTP 服务
  python llm_bridge.py --ask "前面有什么" --context "检测到: person 0.9, bus 0.8"
"""
import os, sys, json, argparse, urllib.request, urllib.error

API_URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-chat"
PROXY = os.environ.get("DS_PROXY", "http://127.0.0.1:7891")

def get_key():
    k = os.environ.get("DEEPSEEK_API_KEY", "")
    if not k:
        raise RuntimeError("DEEPSEEK_API_KEY 环境变量未设置")
    return k

def chat(question, context=None, history=None, max_tokens=200):
    msgs = [{"role": "system", "content": "你是AI眼镜的语音助手。回答简短口语化，一句话，便于朗读。"
                                          "用户戴着眼镜，看不到屏幕，请把关键信息说清楚。"}]
    if context:
        msgs.append({"role": "user", "content": f"我看到的画面：{context}"})
        msgs.append({"role": "assistant", "content": "好的，我记住了画面内容。"})
    if history:
        msgs.extend(history)
    msgs.append({"role": "user", "content": question})
    body = json.dumps({"model": MODEL, "messages": msgs,
                       "max_tokens": max_tokens, "temperature": 0.3}).encode()
    req = urllib.request.Request(API_URL, data=body,
        headers={"Authorization": "Bearer " + get_key(), "Content-Type": "application/json"})
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    with op.open(req, timeout=60) as r:
        d = json.loads(r.read().decode())
    return d["choices"][0]["message"]["content"], d.get("usage", {})

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--port", type=int, default=8901)
    ap.add_argument("--ask")
    ap.add_argument("--context")
    a = ap.parse_args()

    if a.test:
        ans, usage = chat("只回复两个字：连通")
        print("REPLY:", ans, "| USAGE:", usage)
    elif a.ask:
        ans, usage = chat(a.ask, a.context)
        print(ans)
        print("[usage]", json.dumps(usage, ensure_ascii=False), file=sys.stderr)
    elif a.serve:
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        class H(BaseHTTPRequestHandler):
            def _j(self, o, c=200):
                d = json.dumps(o, ensure_ascii=False).encode()
                self.send_response(c); self.send_header("Content-Type","application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
            def do_GET(self):
                self._j({"ok": True, "service": "llm_bridge", "model": MODEL})
            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    b = json.loads(self.rfile.read(n) or b"{}")
                    ans, usage = chat(b.get("q","你好"), b.get("context"))
                    self._j({"ok": True, "answer": ans, "usage": usage})
                except Exception as e:
                    self._j({"ok": False, "error": repr(e)[:300]}, 500)
            def log_message(self, *x): pass
        srv = ThreadingHTTPServer(("0.0.0.0", a.port), H)
        print(f"[RUN] llm_bridge on 0.0.0.0:{a.port}", flush=True)
        srv.serve_forever()
    else:
        ap.print_help()
