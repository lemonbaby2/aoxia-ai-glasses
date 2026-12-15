#!/usr/bin/env python3
"""Qwen3-VL shadow planner for Ginger.

This service performs scene/instruction understanding only. It never sends
robot commands and all outputs are explicitly marked as shadow proposals.
"""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModelForImageTextToText, AutoProcessor

try:
    from qwen_vl_utils import process_vision_info
except Exception:  # pragma: no cover
    process_vision_info = None


MODEL_DIR = os.environ.get(
    "GINGER_QWEN3VL_MODEL",
    "/home/nvidia/ai-server/models/vlm/models/Qwen--Qwen3-VL-2B-Instruct/snapshots/master",
)
ROBOT_ID = os.environ.get("GINGER_ROBOT_ID", "ginger")
PORT = int(os.environ.get("GINGER_VLM_PORT", "18000"))
MAX_NEW_TOKENS = int(os.environ.get("GINGER_VLM_MAX_NEW_TOKENS", "384"))

ALLOWED_INTENTS = {"observe", "interact", "pick", "place", "navigate", "stop", "unknown"}
ALLOWED_STEP_TYPES = {"detect", "confirm", "execute_template", "policy", "stop"}

app = FastAPI(title="Ginger Qwen3-VL Shadow Server", version="0.1")
processor: Any = None
model: Any = None
load_error: str | None = None
loaded_at: float | None = None


class InferRequest(BaseModel):
    instruction: str = Field(default="", max_length=512)
    image_path: str | None = None
    image_base64: str | None = None
    mime_type: str | None = None
    robot_state: dict[str, Any] = Field(default_factory=dict)
    detections: list[dict[str, Any]] = Field(default_factory=list)
    request_id: str | None = None


def load_model() -> None:
    global processor, model, load_error, loaded_at
    if model is not None and processor is not None:
        return
    started = time.perf_counter()
    try:
        processor = AutoProcessor.from_pretrained(MODEL_DIR, local_files_only=True, trust_remote_code=True)
        try:
            model_obj = AutoModelForImageTextToText.from_pretrained(
                MODEL_DIR,
                dtype="auto",
                device_map="auto",
                local_files_only=True,
                trust_remote_code=True,
            )
        except TypeError:
            model_obj = AutoModelForImageTextToText.from_pretrained(
                MODEL_DIR,
                torch_dtype="auto",
                device_map="auto",
                local_files_only=True,
                trust_remote_code=True,
            )
        model_obj.eval()
        model = model_obj
        loaded_at = time.perf_counter() - started
        load_error = None
    except Exception as exc:
        load_error = f"{type(exc).__name__}: {exc}"
        raise


def first_json_object(text: str) -> dict[str, Any] | None:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(cleaned[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def normalize_task(value: dict[str, Any] | None, request_id: str, instruction: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        value = {}
    intent = str(value.get("intent") or "unknown")
    if intent not in ALLOWED_INTENTS:
        intent = "unknown"
    target = value.get("target") if isinstance(value.get("target"), dict) else {}
    task = {
        "request_id": request_id,
        "robot_id": str(value.get("robot_id") or ROBOT_ID),
        "intent": intent,
        "target": {
            "object": str(target.get("object") or ""),
            "color": target.get("color") if target.get("color") is None or isinstance(target.get("color"), str) else None,
            "zone": target.get("zone") if target.get("zone") is None or isinstance(target.get("zone"), str) else None,
        },
        "confidence": max(0.0, min(1.0, float(value.get("confidence") or 0.0))),
        "requires_confirm": True,
        "risk_level": str(value.get("risk_level") or "medium") if str(value.get("risk_level") or "medium") in {"low", "medium", "high"} else "medium",
        "steps": [],
    }
    steps = value.get("steps") if isinstance(value.get("steps"), list) else []
    for idx, item in enumerate(steps[:6], 1):
        if not isinstance(item, dict):
            continue
        step_type = str(item.get("type") or "confirm")
        if step_type not in ALLOWED_STEP_TYPES:
            step_type = "confirm"
        task["steps"].append({
            "step": int(item.get("step") or idx),
            "type": step_type,
            "template": item.get("template") if item.get("template") is None or isinstance(item.get("template"), str) else None,
        })
    if not task["steps"]:
        task["steps"] = [{"step": 1, "type": "confirm", "template": None}]
    if intent in {"pick", "place", "navigate", "interact"}:
        task["requires_confirm"] = True
        task["risk_level"] = "high" if intent in {"pick", "place"} else "medium"
    if "停止" in instruction or "stop" in instruction.lower():
        task["intent"] = "stop"
        task["requires_confirm"] = False
        task["risk_level"] = "low"
        task["steps"] = [{"step": 1, "type": "stop", "template": None}]
        task["confidence"] = max(task["confidence"], 0.8)
    return task


def image_from_request(req: InferRequest) -> str | None:
    if req.image_path:
        path = Path(req.image_path)
        if not path.exists() or not path.is_file():
            raise HTTPException(status_code=400, detail="image_path does not exist")
        return str(path)
    if req.image_base64:
        suffix = ".jpg"
        if req.mime_type == "image/png":
            suffix = ".png"
        raw = base64.b64decode(req.image_base64)
        handle = tempfile.NamedTemporaryFile(prefix="ginger_vlm_", suffix=suffix, delete=False)
        handle.write(raw)
        handle.close()
        return handle.name
    return None


def build_messages(req: InferRequest, image_path: str | None) -> list[dict[str, Any]]:
    schema_hint = {
        "request_id": "string",
        "robot_id": ROBOT_ID,
        "intent": "observe|interact|pick|place|navigate|stop|unknown",
        "target": {"object": "string", "color": "string|null", "zone": "string|null"},
        "confidence": "0..1",
        "requires_confirm": True,
        "risk_level": "low|medium|high",
        "steps": [{"step": 1, "type": "detect|confirm|execute_template|policy|stop", "template": None}],
    }
    prompt = (
        "You are Ginger robot's VLM shadow planner. Return only one JSON object matching this schema. "
        "Never output direct robot control, shell, ROS, cmd_vel, or joint commands. "
        "Motion-related tasks must require confirmation. "
        f"Schema hint: {json.dumps(schema_hint, ensure_ascii=False)}\n"
        f"Instruction: {req.instruction}\n"
        f"Robot state summary: {json.dumps(req.robot_state, ensure_ascii=False)[:1200]}\n"
        f"Detections: {json.dumps(req.detections[:20], ensure_ascii=False)[:1600]}"
    )
    content: list[dict[str, Any]] = []
    if image_path:
        content.append({"type": "image", "image": image_path})
    content.append({"type": "text", "text": prompt})
    return [{"role": "user", "content": content}]


@app.on_event("startup")
def startup() -> None:
    if os.environ.get("GINGER_VLM_LAZY_LOAD", "0") != "1":
        load_model()


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "ok": model is not None and processor is not None and load_error is None,
        "mode": "shadow",
        "model": "Qwen3-VL-2B-Instruct",
        "model_dir": MODEL_DIR,
        "loaded": model is not None,
        "loaded_at_s": round(loaded_at, 3) if loaded_at is not None else None,
        "load_error": load_error,
        "executes_actions": False,
    }


@app.post("/infer")
def infer(req: InferRequest) -> dict[str, Any]:
    started = time.perf_counter()
    if not req.instruction.strip():
        raise HTTPException(status_code=400, detail="instruction is required")
    load_model()
    request_id = req.request_id or "vlm_" + uuid.uuid4().hex[:16]
    image_path = image_from_request(req)
    messages = build_messages(req, image_path)
    text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    image_inputs = video_inputs = None
    if image_path:
        if process_vision_info is None:
            raise HTTPException(status_code=500, detail="qwen_vl_utils is unavailable")
        image_inputs, video_inputs = process_vision_info(messages)
    inputs = processor(
        text=[text],
        images=image_inputs,
        videos=video_inputs,
        padding=True,
        return_tensors="pt",
    )
    device = next(model.parameters()).device
    inputs = inputs.to(device)
    with torch.inference_mode():
        generated_ids = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS)
    trimmed = [
        output_ids[len(input_ids):]
        for input_ids, output_ids in zip(inputs.input_ids, generated_ids)
    ]
    raw_text = processor.batch_decode(trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
    parsed = first_json_object(raw_text)
    task = normalize_task(parsed, request_id, req.instruction)
    return {
        "ok": True,
        "mode": "shadow",
        "backend": "qwen3_vl_2b",
        "task": task,
        "raw_model_text": raw_text,
        "control_boundary": {
            "publishes_ros": False,
            "publishes_cmd_vel": False,
            "executes_actions": False,
        },
        "latency_ms": round((time.perf_counter() - started) * 1000, 3),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=PORT)
