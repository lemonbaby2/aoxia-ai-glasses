#!/usr/bin/env python3
"""从 GitHub 仓库拉取模型权重（Gitee 免费版不支持 Git LFS 时的替代方案）。

用法:
    python scripts/fetch_weights.py
    python scripts/fetch_weights.py --repo https://github.com/lemonbaby2/aoxia-ai-glasses.git
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

DEFAULT_REPO = "https://github.com/lemonbaby2/aoxia-ai-glasses.git"
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run(cmd, cwd=None):
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd, check=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=DEFAULT_REPO)
    args = ap.parse_args()

    print("Gitee 免费版不支持 Git LFS；权重托管在 GitHub：", args.repo)
    print("若 GitHub 直连慢，先设置代理：set HTTPS_PROXY=http://127.0.0.1:7891\n")

    tmp = tempfile.mkdtemp(prefix="aoxia-weights-")
    try:
        run(["git", "lfs", "install"])
        run(["git", "clone", "--depth", "1", args.repo, tmp])
        src = os.path.join(tmp, "models")
        if not os.path.isdir(src):
            raise SystemExit("GitHub 仓库中没有 models/ 目录")
        for name in os.listdir(src):
            s = os.path.join(src, name)
            d = os.path.join(BASE, "models", name)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)
        print("\n权重已复制到 models/：")
        for root, _, files in os.walk(os.path.join(BASE, "models")):
            for f in files:
                if f.endswith(".onnx"):
                    p = os.path.join(root, f)
                    print("  %10.1f MB  %s" % (
                        os.path.getsize(p) / 1048576, os.path.relpath(p, BASE)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
