# -*- coding: utf-8 -*-
"""导盲专用视觉问答服务（DGX / Qwen3-VL-2B）

与 ai-server/tools/vlm 的机器人控制规划器不同，这里只输出供 TTS 朗读的
中文短句，不做任何控制指令。供本机网关 /api/vlm 调用。

端口: 18001
POST /describe  {"image_base64": "...", "image_path": "...", "question": "前面有什么"}
GET  /health
"""
from __future__ import annotations

import base64
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModelForImageTextToText, AutoProcessor

try:
    from qwen_vl_utils import process_vision_info
except Exception:
    process_vision_info = None

MODEL_DIR = os.environ.get(
    "GUIDE_VLM_MODEL",
    "/home/nvidia/ai-server/models/vlm/models/Qwen--Qwen3-VL-2B-Instruct/snapshots/master",
)
PORT = int(os.environ.get("GUIDE_VLM_PORT", "18001"))
MAX_NEW_TOKENS = int(os.environ.get("GUIDE_VLM_MAX_NEW_TOKENS", "128"))

app = FastAPI(title="AoXia Guide VLM", version="1.0")
processor: Any = None
model: Any = None
load_error: str | None = None
loaded_at: float | None = None

SYSTEM_PROMPT = (
    "你是视障人士佩戴的 AI 眼镜的视觉助手。只看画面事实，用中文回答，1 到 2 句，"
    "口语化、简短，便于朗读。优先说前方有什么障碍、能否通行、需要采取什么动作。"
    "涉及过街、车辆、台阶时先说保守动作（停下、等待、确认），再说原因。"
    "看不清或不确定时必须说'看不清楚，请用盲杖确认'，绝不能编造。"
    "不要输出 JSON、列表、Markdown 或任何控制指令。\n问题："
)


class DescribeRequest(BaseModel):
    image_base64: str | None = None
    image_path: str | None = None
    question: str = Field(default="描述前方画面", max_length=300)
    mime_type: str | None = None


def load_model() -> None:
    global processor, model, load_error, loaded_at
    if model is not None and processor is not None:
        return
    started = time.perf_counter()
    try:
        processor = AutoProcessor.from_pretrained(
            MODEL_DIR, local_files_only=True, trust_remote_code=True
        )
        kwargs = dict(
            dtype="auto", device_map="auto",
            local_files_only=True, trust_remote_code=True,
        )
        try:
            obj = AutoModelForImageTextToText.from_pretrained(MODEL_DIR, **kwargs)
        except TypeError:
            kwargs["dtype"] = None
            kwargs["torch_dtype"] = "auto"
            obj = AutoModelForImageTextToText.from_pretrained(MODEL_DIR, **kwargs)
        obj.eval()
        model = obj
        loaded_at = time.perf_counter() - started
        load_error = None
    except Exception as exc:
        load_error = "%s: %s" % (type(exc).__name__, exc)
        raise


@app.on_event("startup")
def startup() -> None:
    if os.environ.get("GUIDE_VLM_LAZY_LOAD", "0") != "1":
        load_model()


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": model is not None and processor is not None and load_error is None,
        "service": "aoxia-guide-vlm",
        "model": "Qwen3-VL-2B-Instruct",
        "model_dir": MODEL_DIR,
        "loaded": model is not None,
        "load_error": load_error,
        "device": str(next(model.parameters()).device) if model is not None else None,
    }


def _image_path(req: DescribeRequest) -> str | None:
    if req.image_path:
        p = Path(req.image_path)
        if not p.is_file():
            raise HTTPException(status_code=400, detail="image_path does not exist")
        return str(p)
    if req.image_base64:
        raw = base64.b64decode(req.image_base64)
        suffix = ".png" if req.mime_type == "image/png" else ".jpg"
        with tempfile.NamedTemporaryFile(prefix="guide_vlm_", suffix=suffix, delete=False) as fh:
            fh.write(raw)
            return fh.name
    return None


@app.post("/describe")
def describe(req: DescribeRequest) -> dict[str, Any]:
    started = time.perf_counter()
    load_model()
    path = _image_path(req)
    content: list[dict[str, Any]] = []
    if path:
        content.append({"type": "image", "image": path})
    content.append({"type": "text", "text": SYSTEM_PROMPT + req.question})
    messages = [{"role": "user", "content": content}]
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    if path and process_vision_info is None:
        raise HTTPException(status_code=500, detail="qwen_vl_utils unavailable")
    image_inputs = video_inputs = None
    if path:
        image_inputs, video_inputs = process_vision_info(messages)
    inputs = processor(
        text=[text], images=image_inputs, videos=video_inputs,
        padding=True, return_tensors="pt",
    )
    device = next(model.parameters()).device
    inputs = inputs.to(device)
    with torch.inference_mode():
        out = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS)
    trimmed = [
        o[len(i):] for i, o in zip(inputs.input_ids, out)
    ]
    answer = processor.batch_decode(
        trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
    )[0].strip()
    if not answer:
        answer = "看不清楚，请用盲杖确认。"
    return {
        "ok": True,
        "service": "aoxia-guide-vlm",
        "answer": answer,
        "tts": answer,
        "question": req.question,
        "latency_ms": round((time.perf_counter() - started) * 1000, 1),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)
