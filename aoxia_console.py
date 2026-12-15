#!/usr/bin/env python3
"""鳌虾 AI 眼镜控制台 - Windows 桌面启动器。

双击运行后：
1. 启动本机网关（如未运行）
2. 打开浏览器显示导盲控制台 / 远程控制台
3. 系统托盘常驻（可选，最小化到托盘）

这是 exe 打包的入口。模型仍在 DGX / 云端，本机只做控制平面。
"""
import os
import subprocess
import sys
import threading
import time
import webbrowser

import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
HUB = os.path.join(HERE, "glasses_lan_hub.py")
LOCAL = "http://127.0.0.1:19097"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def hub_alive():
    try:
        with OPENER.open(LOCAL + "/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def start_hub():
    if hub_alive():
        return
    log = open(os.path.join(HERE, "hub_console.log"), "a", encoding="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS if os.name == "nt" else 0
    subprocess.Popen([PY, "-u", HUB], cwd=HERE, stdout=log,
                     stderr=subprocess.STDOUT, creationflags=flags)
    log.close()
    for _ in range(20):
        time.sleep(1)
        if hub_alive():
            return
    raise RuntimeError("网关启动失败，查看 hub_console.log")


def open_console():
    urls = [
        LOCAL + "/guide.html?poll=1",
        LOCAL + "/remote.html",
    ]
    for u in urls:
        webbrowser.open(u)
        time.sleep(0.5)


def main():
    print("=" * 50)
    print("  鳌虾 AI 眼镜控制台")
    print("  模型: DGX + 云端 | 本机: 网关 19097")
    print("=" * 50)
    try:
        start_hub()
        print("[OK] 网关在线:", LOCAL)
    except Exception as e:
        print("[FAIL]", e)
        input("按回车退出...")
        return 1
    threading.Thread(target=open_console, daemon=True).start()
    print("[OK] 已打开导盲控制台与远程控制台")
    print("\n窗口保持打开可维持服务；关闭窗口不会停止后台网关。")
    # 保持进程存活，用户可关窗口
    try:
        while True:
            time.sleep(60)
            if not hub_alive():
                print("[WARN] 网关掉线，尝试重启...")
                start_hub()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
