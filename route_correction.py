# -*- coding: utf-8 -*-
"""路线偏离检测与震动纠正（自建算法，非 GitHub 现成模型）。

设计目标：
  给定一条"目标路标序列"（waypoints），根据当前 YOLO 检测结果，
  判断行走方向是否偏离目标；偏离时输出震动模式（供手机 Vibrator 播放）
  与纠正语音（供 TTS 播报）。

核心思路（可解释、不依赖黑盒 VLA）：
  1. 每个 waypoint 是一个期望看到的目标类别（斑马线/行人灯/门/电梯...）或方向指令。
  2. 当前帧检测到的目标按水平位置 x 分成 左/中/右 三区。
  3. 若期望目标出现在正确的侧边 -> 进度推进，返回"沿正确方向"。
  4. 若期望目标持续 N 帧未出现，且出现了"错误侧"的强目标（如该左转却看到右侧障碍）
     -> 判定偏离，返回震动方向（左/右）+ 纠正语音。
  5. 障碍阻挡（正前方近距离危险物）优先级最高，直接"停止 + 长震动"。

震动模式（手机 Vibrator，单位 ms，0=暂停）：
  [200,100,200] 左偏  |  [100,0,100,0,100] 右偏（不同节奏便于区分）
  [500,200,500] 停止危险 | [100] 正常推进（轻提示）

作者：鳌虾  日期：2026-12-15
"""
import time

# 方向分区阈值（归一化 x 0..1）
LEFT_MAX = 0.38
RIGHT_MIN = 0.62

# 危险类别（正前方近距离直接停）
DANGER_LABELS = {"car", "bus", "truck", "motorcycle", "bicycle", "person"}
DANGER_NEAR_M = 1.2

# 震动模式
VIB = {
    "left":   [200, 100, 200],
    "right":  [100, 80, 100, 80, 100],
    "stop":   [500, 200, 500],
    "ok":     [80],
    "arrive": [200, 80, 200, 80, 300],
}

WAYPOINT_ZH = {
    "crosswalk": "斑马线", "traffic_light": "行人灯", "cross_button": "过街按钮",
    "door": "门", "elevator": "电梯", "escalator": "扶梯", "stairs": "楼梯",
    "bus_stop": "公交站", "handrail": "扶手", "revolving_door": "旋转门",
    "left": "左转", "right": "右转", "forward": "直行",
    "car": "汽车", "bus": "公交车", "truck": "卡车", "motorcycle": "摩托车",
    "bicycle": "自行车", "person": "行人", "people": "行人",
}


def _side_of(x):
    try:
        x = float(x)
    except (TypeError, ValueError):
        x = 0.5
    if x < LEFT_MAX:
        return "left"
    if x > RIGHT_MIN:
        return "right"
    return "center"


def _norm_label(s):
    return str(s or "").lower().strip()


def _best_hit(dets, label_set):
    """在 dets 中找 label 属于 label_set 的最高置信度目标。"""
    best = None
    for d in (dets or []):
        lab = _norm_label(d.get("label") or d.get("name"))
        if lab not in label_set:
            continue
        conf = float(d.get("conf") or d.get("confidence") or 0)
        if best is None or conf > best[0]:
            best = (conf, d)
    return best


def check_route(dets, route, idx=0, missed_frames=0):
    """检查当前帧是否沿目标路线前进。

    参数：
      dets: YOLO 检测列表 [{label, conf, x, dist}, ...]
      route: 路标序列，元素为 dict {label: 'crosswalk', side: 'left|right|center'|None}
             或字符串（视为期望类别，方向任意）
      idx: 当前路标索引
      missed_frames: 已连续未命中当前路标的帧数（由调用方累计）

    返回 dict:
      ok, idx, deviated, progress, vibration, speak, reason
    """
    route = route or []
    if not route:
        return dict(ok=True, idx=0, deviated=False, progress=0.0,
                    vibration=VIB["ok"], speak="未设置路线，自由行走模式",
                    reason="no_route")

    if idx >= len(route):
        return dict(ok=True, idx=len(route), deviated=False, progress=1.0,
                    vibration=VIB["arrive"], speak="已到达目的地", reason="arrived")

    wp = route[idx]
    if isinstance(wp, str):
        wp = {"label": wp}
    want_label = _norm_label(wp.get("label") or wp.get("target"))
    want_side = wp.get("side")  # left/right/center/None

    # 1) 危险目标优先：正前方近距离
    for d in (dets or []):
        lab = _norm_label(d.get("label") or d.get("name"))
        side = _side_of(d.get("x") or d.get("cx") or 0.5)
        dist = d.get("dist")
        try:
            dist = float(dist) if dist is not None else 99.0
        except (TypeError, ValueError):
            dist = 99.0
        if lab in DANGER_LABELS and side == "center" and dist <= DANGER_NEAR_M:
            zh = WAYPOINT_ZH.get(lab, lab)
            return dict(ok=False, idx=idx, deviated=True, progress=idx / len(route),
                        vibration=VIB["stop"],
                        speak="前方近距离有%s，立即停止！" % zh,
                        reason="danger", label=lab, side=side, dist=dist)

    # 2) 命中目标路标
    hit = _best_hit(dets, {want_label}) if want_label else None
    if hit:
        conf, d = hit
        side = _side_of(d.get("x") or d.get("cx") or 0.5)
        if conf >= 0.35 and (not want_side or side == want_side or want_side == "any"):
            nxt = idx + 1
            if nxt >= len(route):
                return dict(ok=True, idx=nxt, deviated=False, progress=1.0,
                            vibration=VIB["arrive"], speak="已到达目的地",
                            reason="arrived", label=want_label, side=side)
            zh = WAYPOINT_ZH.get(want_label, want_label)
            return dict(ok=True, idx=nxt, deviated=False, progress=nxt / len(route),
                        vibration=VIB["ok"], speak="找到%s，继续前进" % zh,
                        reason="hit", label=want_label, side=side, conf=round(conf, 2))

    # 3) 未命中：根据历史帧数判定偏离
    if missed_frames >= 4:
        # 找一个"错误的侧边"强目标作为纠正方向提示
        wrong = None
        for d in (dets or []):
            conf = float(d.get("conf") or d.get("confidence") or 0)
            if conf < 0.45:
                continue
            side = _side_of(d.get("x") or d.get("cx") or 0.5)
            if want_side and side != want_side and side != "center":
                if wrong is None or conf > wrong[0]:
                    wrong = (conf, side, d)
        zh = WAYPOINT_ZH.get(want_label, want_label) or "目标"
        if wrong:
            _, wrong_side, wd = wrong
            # 目标该走左却看到右侧强目标 -> 往左纠正
            correct = "left" if wrong_side == "right" else "right"
            speak = ("偏离路线：应该向%s找%s，当前%s侧有障碍。"
                     % (want_side or correct, zh,
                        "左" if wrong_side == "left" else "右"))
            return dict(ok=False, idx=idx, deviated=True, progress=idx / len(route),
                        vibration=VIB[correct], speak=speak, reason="deviated",
                        correct=correct, label=want_label, wrong_side=wrong_side)
        return dict(ok=False, idx=idx, deviated=True, progress=idx / len(route),
                    vibration=VIB["right"],
                    speak="未看到%s，可能走错方向，请原地转向确认" % zh,
                    reason="deviated", correct="right", label=want_label)

    return dict(ok=True, idx=idx, deviated=False, progress=idx / len(route),
                vibration=[], speak="", reason="searching", label=want_label)


# 预置路线模板（可直接用）
PRESET_ROUTES = {
    "crosswalk": [
        {"label": "crosswalk", "side": "center"},
        {"label": "traffic_light", "side": "center"},
    ],
    "to_exit": [
        {"label": "door", "side": "center"},
        {"label": "elevator", "side": "right"},
    ],
    "to_bus": [
        {"label": "bus_stop", "side": "left"},
        {"label": "crosswalk", "side": "center"},
    ],
}


if __name__ == "__main__":
    # 自测
    print("== 命中路标 ==")
    print(check_route([{"label": "crosswalk", "conf": .9, "x": .5}],
                      PRESET_ROUTES["crosswalk"], 0))
    print("== 危险停止 ==")
    print(check_route([{"label": "car", "conf": .9, "x": .5, "dist": .8}],
                      PRESET_ROUTES["crosswalk"], 0))
    print("== 偏离纠正 ==")
    print(check_route([{"label": "person", "conf": .9, "x": .8}],
                      PRESET_ROUTES["crosswalk"], 0, missed_frames=5))
