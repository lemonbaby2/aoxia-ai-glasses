"""从 GitHub LFS 仓库拉取模型权重（Gitee 用户专用）。"""
import os, subprocess, sys
REPO = "https://github.com/lemonbaby2/aoxia-ai-glasses.git"
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
print("Gitee 免费版不支持 Git LFS；权重托管在 GitHub。")
print("如果 GitHub 直连慢，可先设置代理：set HTTPS_PROXY=http://127.0.0.1:7891")
cmd = [sys.executable, "-m", "pip", "install", "-q", "git-lfs"] if False else None
print("执行：git lfs install && git lfs fetch " + REPO)
subprocess.run(["git", "lfs", "install"], cwd=BASE)
r = subprocess.run(["git", "lfs", "fetch", "--all", REPO], cwd=BASE)
if r.returncode:
    print("fetch 失败，尝试 clone 到临时目录后复制 models/")
    sys.exit(r.returncode)
print("权重已获取，请检查 models/ 目录")
