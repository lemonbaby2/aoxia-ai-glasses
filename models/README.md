# 模型权重清单（Git LFS）

> Gitee 免费版不支持 Git LFS，权重仅托管在 GitHub 仓库。
> Gitee 仓库只含源码；请用 `python scripts/fetch_weights.py` 从 GitHub 拉取权重。

本目录的 `.onnx` 权重通过 Git LFS 管理。克隆后执行 `git lfs pull` 才会下载真实文件；
未安装 LFS 时看到的是约 130 字节的指针文件。

| 文件 | 大小 | 模型 | 用途 | 运行位置 |
|---|---|---|---|---|
| `sensevoice/model.int8.onnx` | 229 MB | SenseVoice small int8 | 国语 ASR（普通话） | DGX `8911` |
| `sensevoice/model.fp32.onnx` | 895 MB | SenseVoice small fp32 | 精度对照 / 重导出基准 | DGX（备用） |
| `campplus/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx` | 28 MB | CAM++ 192d | 声纹注册 / 校验 | DGX `8910` |

## 不在本仓库的权重

以下模型通过服务镜像直接加载，**不重复打包权重**（避免把生产盘塞满）：

| 模型 | 服务 | 说明 |
|---|---|---|
| YOLOv8n (`yolov8n.pt`) | DGX `8899` | COCO 80 类目标检测 |
| Qwen3-VL-2B-Instruct | DGX `18001` | 视觉语言问答，`cuda:0` |
| faster-whisper-small CT2 | DGX `8912` | 粤语 / 英语 ASR |
| DeepSeek | 云端 | 开放问答兜底，key 在 `.env`（已排除出仓库） |

## 复现

```bash
# 1. 拉权重（GitHub 支持 LFS；Gitee 请用脚本）
git lfs install
git clone https://github.com/lemonbaby2/aoxia-ai-glasses.git
cd aoxia-ai-glasses && git lfs pull
# 或从 Gitee 克隆后：python scripts/fetch_weights.py

# 2. 装运行时依赖（本机只跑网关，不吃 GPU）
pip install pillow

# 3. 一键启动 + 自检
python start_all.py

# 4. 打开三语导航门户
# 本机 http://127.0.0.1:19097/
# 手机 http://100.90.136.43:19097/  （Tailscale）
```

## 权重来源与许可

- SenseVoice：FunASR / Alibaba，见 `sensevoice/LICENSE`
- CAM++：3D-Speaker / Alibaba，模型 `speech_campplus_sv_zh_en_16k-common_advanced`

仅用于本项目的离线语音能力验证，原模型许可随目录附带。
