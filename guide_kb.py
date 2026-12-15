# -*- coding: utf-8 -*-
"""导盲场景关键词与对答知识库（本地优先，云端兜底）

供 glasses_lan_hub.py 调用。所有条目都面向"戴上眼镜、用耳朵听"的场景：
回答短、口语化、可直接 TTS 朗读。

匹配顺序：精确命中 > 最长关键词 > 优先级。visual=True 的条目会结合
当前 YOLO 检测结果生成更具体的播报。
"""
import re
import time

VERSION = "guide-kb-2.0-navable-mobilio"

# 移植来源（均已克隆到 E:/ai-glasses-apk/repos/ 做适配核验）：
# - NavAble (UMass Amherst / DGIST / Boston Univ, NeurIPS 2026, MIT):
#   11 类无障碍设施标签 pedestrian_signal / aps_button / bus_stop /
#   bus_stop_sign / handrail / elevator / elevator_button / door_button /
#   crosswalk / escalator / revolving_door
# - Mobilio (Harvard Slade Lab, MIT): 个性化音频导引 —— 近距离碰撞音
#   rate=lerp(11.72, 2, (d-0.2)/(1.5-0.2))，方位 pitch=1-0.5*|Δheading|/180，
#   指令间隔 2s、定向间隔 12s。此处把其规则写入对答与风险播报。
NAVABLE_CLASSES = (
    "background", "elevator", "elevator_button", "door_button", "crosswalk",
    "pedestrian_signal", "aps_button", "bus_stop", "bus_stop_sign", "handrail",
    "escalator", "revolving_door",
)
NAVABLE_ZH = {
    "elevator": "电梯", "elevator_button": "电梯按钮", "door_button": "门按钮",
    "crosswalk": "斑马线", "pedestrian_signal": "行人红绿灯",
    "aps_button": "过街按钮", "bus_stop": "公交站", "bus_stop_sign": "公交站牌",
    "handrail": "扶手", "escalator": "扶梯", "revolving_door": "旋转门",
}
MOBILIO_AUDIO = {
    "collision_min_rate": 2.0, "collision_cap_m": 0.2, "alert_m": 1.5,
    "collision_max_rate": 11.72, "orient_rate": 3.0, "min_pitch": 0.5,
    "instruction_interval_s": 2.0, "orientation_interval_s": 12.0,
}

# 分类：唤醒 / 障碍 / 交通 / 导航 / 问路 / 求助 / 环境 / 视觉 / 声纹 / 设备 / 安全
RULES = [
    # ---------------- 唤醒与交互 ----------------
    dict(id="wake_xiaodu", cat="唤醒", keys=["小度小度", "小度", "你好小度", "小度唤醒"],
         answer="我在呢，请说需要什么帮助。", tts="我在呢", pri=100),
    dict(id="wake_aoxia", cat="唤醒", keys=["鳌虾", "小鳌", "你好鳌虾", "眼镜眼镜", "你好眼镜"],
         answer="我在呢，我在听。", tts="我在呢", pri=100),
    dict(id="wake_guide", cat="唤醒", keys=["导盲模式", "开始导盲", "打开导盲", "进入导盲", "带我走"],
         answer="导盲模式已开启。我会提醒前方的障碍和路口。", tts="导盲模式已开启", pri=95),
    dict(id="wake_stop", cat="唤醒", keys=["退出导盲", "关闭导盲", "停止导盲", "不用了", "取消"],
         answer="好的，已退出导盲模式。", tts="已退出导盲模式", pri=95),
    dict(id="wake_repeat", cat="唤醒", keys=["再说一遍", "重复一遍", "没听清", "你再说"],
         answer="好的，我再说一次。", tts="好的，我再说一次", pri=90),
    dict(id="wake_test", cat="唤醒", keys=["测试麦克风", "测试语音", "在吗", "醒醒"],
         answer="在，语音正常。", tts="在，语音正常", pri=80),

    # ---------------- 障碍物与行走安全 ----------------
    dict(id="obs_front", cat="障碍", keys=["前面有什么", "前方有什么", "前面有东西吗", "有没有障碍", "前面安全吗", "能走吗"],
         answer="", tts="", pri=95, visual=True,
         template="前方检测到{detail}，请放慢脚步。"),
    dict(id="obs_person", cat="障碍", keys=["有人吗", "前面有人", "有人挡路", "人多少", "人多吗"],
         answer="", tts="", pri=92, visual=True,
         template="检测到{count}个人，注意避让。"),
    dict(id="obs_car", cat="障碍", keys=["有车吗", "车来了吗", "车流", "马路安全吗"],
         answer="请先在路边停稳，听清车流方向再走。", tts="请在路边停稳，注意车辆", pri=90),
    dict(id="obs_stair", cat="障碍", keys=["台阶", "楼梯", "阶梯", "上楼", "下楼", "电梯"],
         answer="注意台阶，先探头确认高度，扶好扶手再迈步。", tts="注意台阶", pri=93),
    dict(id="obs_hole", cat="障碍", keys=["井盖", "坑", "地面不平", "水坑", "施工", "路障", "锥桶"],
         answer="前方地面可能有障碍，请绕开或停下确认。", tts="前方有障碍，请绕行", pri=92),
    dict(id="obs_door", cat="障碍", keys=["门", "推门", "关门", "门口", "玻璃门"],
         answer="前方是门，先用手背探一下是推还是拉。", tts="前方是门", pri=85),
    dict(id="obs_pole", cat="障碍", keys=["电线杆", "柱子", "路灯杆", "树", "栅栏"],
         answer="前方有柱状障碍，请侧身绕行。", tts="前方有障碍物，请侧身绕行", pri=85),
    dict(id="obs_bike", cat="障碍", keys=["自行车", "电动车", "共享单车", "滑板车"],
         answer="前方有车辆停放，注意避让。", tts="前方有车，注意避让", pri=85),
    dict(id="obs_dog", cat="障碍", keys=["狗", "宠物", "导盲犬", "动物"],
         answer="前方可能有动物，请放慢脚步，用盲杖轻探。", tts="前方有动物，请小心", pri=84),
    dict(id="obs_low", cat="障碍", keys=["头", "碰头", "低矮", "树枝", "招牌"],
         answer="注意上方，可能有低矮障碍，请低头或绕行。", tts="注意上方障碍", pri=84),
    dict(id="obs_wet", cat="障碍", keys=["滑", "地滑", "湿", "下雨", "积水"],
         answer="地面可能湿滑，请小步慢走。", tts="地面湿滑，请慢行", pri=82),

    # ---------------- 交通与过街 ----------------
    dict(id="traffic_light", cat="交通", keys=["红灯", "绿灯", "黄灯", "红绿灯", "信号灯", "灯变了吗", "能过吗"],
         answer="请以听觉和盲杖确认车流；我看不到可靠信号灯状态时，宁可等下一轮。", tts="请确认车流后再过", pri=93),
    dict(id="crosswalk", cat="交通", keys=["斑马线", "人行横道", "过街", "过马路", "人行道"],
         answer="准备过街：先停在路边，听车流间隙，确认后直线快速通过，不要中途停顿。", tts="准备过街，先听车流", pri=93),
    dict(id="curb", cat="交通", keys=["路沿", "马路牙子", "台阶边缘", "边缘"],
         answer="前方是路沿，注意脚下高低差。", tts="注意路沿", pri=88),
    dict(id="bus", cat="交通", keys=["公交车", "公交", "站台", "几路车", "到站了吗"],
         answer="请听报站和车身标识确认线路，我只能辅助识别画面文字。", tts="请听报站确认线路", pri=86),
    dict(id="subway", cat="交通", keys=["地铁", "换乘", "安检", "闸机", "进站", "出站"],
         answer="进站注意闸机和台阶，跟随地面盲道和语音指引。", tts="注意闸机，跟随盲道", pri=86),
    dict(id="taxi", cat="交通", keys=["打车", "出租车", "网约车", "叫车"],
         answer="请把目的地告诉司机，上车后确认车牌。", tts="请确认车牌", pri=82),
    dict(id="elevator", cat="交通", keys=["电梯", "扶梯", "自动扶梯", "上几楼"],
         answer="扶梯请扶紧扶手，站在黄线内。电梯请先确认轿厢到位。", tts="扶好扶手，注意脚下", pri=84),

    # ---------------- 导航与路线 ----------------
    dict(id="nav_start", cat="导航", keys=["带我去", "导航到", "怎么走", "路线", "去哪里", "开始导航"],
         answer="请告诉我目的地，例如：带我去食堂门口。", tts="请告诉我目的地", pri=94),
    dict(id="nav_left", cat="导航", keys=["向左", "左转", "往左", "左边"],
         answer="向左转，转身后先探一步确认方向。", tts="向左转", pri=92),
    dict(id="nav_right", cat="导航", keys=["向右", "右转", "往右", "右边"],
         answer="向右转，转身后先探一步确认方向。", tts="向右转", pri=92),
    dict(id="nav_straight", cat="导航", keys=["直行", "一直走", "往前走", "直走", "继续走"],
         answer="保持直行，我会提醒前方变化。", tts="保持直行", pri=92),
    dict(id="nav_stop", cat="导航", keys=["停下", "停一下", "到了吗", "到了没有", "目的地"],
         answer="请停下确认周围环境。到达与否以地标或报站为准。", tts="请停下确认环境", pri=90),
    dict(id="nav_step", cat="导航", keys=["还有多远", "几步", "多远", "走多久"],
         answer="我无法精确测距，请按盲道和 landmark 判断，我会持续播报变化。", tts="请按盲道继续走", pri=82),
    dict(id="nav_blind", cat="导航", keys=["盲道", "盲道在哪", "找盲道"],
         answer="盲道通常在人行道内侧，请用脚底或盲杖感受条形纹路。", tts="请用脚底感受盲道", pri=87),
    dict(id="nav_floor", cat="导航", keys=["几楼", "楼层", "上楼", "下楼"],
         answer="请听电梯报层或数台阶，我会提醒平台位置。", tts="注意楼层变化", pri=82),

    # ---------------- 问路与地点 ----------------
    dict(id="ask_where", cat="问路", keys=["我在哪", "现在在哪里", "这是哪里", "位置"],
         answer="我无法定位你的精确位置，请查看手机地图或询问路人。", tts="请查看手机地图", pri=85),
    dict(id="ask_toilet", cat="问路", keys=["厕所", "卫生间", "洗手间", "方便一下"],
         answer="请先停在安全位置，用手机导航查找最近卫生间。", tts="请用手机查找卫生间", pri=84),
    dict(id="ask_exit", cat="问路", keys=["出口", "门在哪", "怎么出去", "安全出口"],
         answer="请沿墙面或盲道寻找出口标识，注意听广播指引。", tts="请沿墙寻找出口", pri=84),
    dict(id="ask_room", cat="问路", keys=["教室", "办公室", "会议室", "房间号", "几号房间"],
         answer="请听门牌或询问工作人员，我可以辅助识别门牌文字。", tts="请确认门牌号", pri=82),

    # ---------------- 求助与紧急 ----------------
    dict(id="help_sos", cat="求助", keys=["救命", "SOS", "求助", "帮帮我", "我摔倒了", "需要帮助"],
         answer="请保持冷静。我会提示你用手机呼叫紧急联系人；现在请说出要联系的人。", tts="请保持冷静，我来帮你", pri=100),
    dict(id="help_call", cat="求助", keys=["打电话", "联系家人", "打给", "呼叫", "拨号"],
         answer="请用语音助手拨号，说出联系人姓名即可。", tts="请说出联系人姓名", pri=92),
    dict(id="help_lost", cat="求助", keys=["我迷路了", "迷路", "找不到路", "走丢了"],
         answer="请先停在安全处，打开手机地图或联系家人，不要继续盲走。", tts="请先停下，联系家人", pri=96),
    dict(id="help_med", cat="求助", keys=["吃药", "药在哪", "不舒服", "身体不适"],
         answer="请坐下休息并联系家人；用药请以药盒标签和医嘱为准。", tts="请先休息并联系家人", pri=92),
    dict(id="help_bag", cat="求助", keys=["包在哪", "东西掉了", "找东西", "手机在哪"],
         answer="请原地摸索周围地面，我也可以帮你识别画面中的物品。", tts="请摸索周围地面", pri=80),

    # ---------------- 环境感知 ----------------
    dict(id="env_light", cat="环境", keys=["亮吗", "暗吗", "天黑了吗", "光线", "开灯"],
         answer="请用手遮挡眼部感受明暗；我无法可靠测量照度。", tts="请用手感受光线", pri=78),
    dict(id="env_weather", cat="环境", keys=["天气", "下雨了吗", "冷不冷", "热不热"],
         answer="请听天气播报或问路人；我只能依据画面做有限判断。", tts="请听天气播报", pri=78),
    dict(id="env_time", cat="环境", keys=["几点", "现在时间", "几点了"],
         answer="请让手机读出当前时间。", tts="请让手机报时", pri=76),
    dict(id="env_crowd", cat="环境", keys=["人多不多", "拥挤吗", "周围有人吗"],
         answer="", tts="", pri=85, visual=True,
         template="画面中检测到{count}个人，请留意周边动线。"),
    dict(id="env_quiet", cat="环境", keys=["吵吗", "安静吗", "太吵了"],
         answer="环境嘈杂时请靠近声源，或把手放在耳边辅助定位。", tts="请靠近声源", pri=76),

    # ---------------- 视觉问答（VLM 辅助） ----------------
    dict(id="vlm_what", cat="视觉", keys=["看到什么", "我面前是什么", "这是什么", "描述一下", "画面里有什么"],
         answer="", tts="", pri=90, visual=True,
         template="前方检测到{detail}。"),
    dict(id="vlm_read", cat="视觉", keys=["读一下", "念出来", "写的什么", "看字", "识别文字"],
         answer="请把镜头对准文字，我会尽力识别；重要信息请再向人确认。", tts="请对准文字", pri=86),
    dict(id="vlm_color", cat="视觉", keys=["什么颜色", "颜色", "红灯还是绿灯"],
         answer="颜色判断容易受光线影响，请以信号灯位置和声音提示为准。", tts="请以声音提示为准", pri=80),
    dict(id="vlm_count", cat="视觉", keys=["几个", "多少个人", "数一数", "有几个"],
         answer="", tts="", pri=84, visual=True,
         template="画面中检测到{count}个目标。"),
    dict(id="vlm_danger", cat="视觉", keys=["危险吗", "安全吗", "能过吗", "有没有危险"],
         answer="", tts="", pri=94, visual=True,
         template="当前检测到{detail}，请以盲杖和听觉确认后再行动。"),

    # ---------------- 声纹与身份 ----------------
    dict(id="voice_enroll", cat="声纹", keys=["录入声纹", "注册声音", "记住我的声音", "录入我的声音"],
         answer="请对着眼镜说一段话，我来录入你的声纹。", tts="请开始说话", pri=92),
    dict(id="voice_verify", cat="声纹", keys=["我是谁", "认识我吗", "验证声纹", "是谁在说话"],
         answer="请说一句话，我用声纹确认你的身份。", tts="请说一句话", pri=88),
    dict(id="voice_list", cat="声纹", keys=["有哪些声纹", "声纹列表", "录过谁"],
         answer="已录入的声纹可在网页声纹面板查看。", tts="请在网页查看声纹列表", pri=80),

    # ---------------- 设备与控制 ----------------
    dict(id="dev_cam", cat="设备", keys=["拍照", "按快门", "录一段", "开始录音", "停止录音"],
         answer="按眼镜上的按钮即可拍照或录音，我会在网页显示结果。", tts="请按眼镜按钮", pri=84),
    dict(id="dev_battery", cat="设备", keys=["电量", "还有电吗", "没电了"],
         answer="请在眼镜状态面板查看电量；低电时请及时充电。", tts="请查看眼镜状态", pri=80),
    dict(id="dev_net", cat="设备", keys=["联网了吗", "网络", "连不上", "离线"],
         answer="请确认手机或电脑已连接眼镜热点 AI-Glasses。", tts="请检查热点连接", pri=84),
    dict(id="dev_volume", cat="设备", keys=["声音太小", "大声点", "调音量", "静音"],
         answer="请在手机或浏览器调高媒体音量。", tts="请调高媒体音量", pri=82),

    # ---------------- 安全与边界 ----------------
    dict(id="safe_limit", cat="安全", keys=["你能做什么", "你是什么", "介绍自己", "你是导盲犬吗"],
         answer="我是鳌虾眼镜助手，用摄像头和语音辅助你出行，不能替代盲杖和导盲犬。", tts="我是鳌虾眼镜助手", pri=90),
    dict(id="safe_trust", cat="安全", keys=["相信你吗", "准不准", "可靠吗"],
         answer="我的识别仅供参考，过街和用药请务必二次确认。", tts="请务必二次确认", pri=88),
    dict(id="safe_privacy", cat="安全", keys=["隐私", "录像吗", "上传吗", "保存吗"],
         answer="画面只在本地网关处理，声纹只用于身份确认。", tts="画面只在本地处理", pri=86),

    # ------------ 移植自 Harvard Mobilio / UMass NavAble（无障碍设施） ------------
    dict(id="nav_crosswalk", cat="无障碍设施", keys=["斑马线", "过街线", "人行横道", "哪里过街"],
         answer="正在找斑马线。找到后我会提示你先听车流再走。", tts="正在找斑马线", pri=92),
    dict(id="nav_signal", cat="无障碍设施", keys=["红绿灯", "行人灯", "信号灯", "能不能过", "现在过街"],
         answer="我会优先确认行人红绿灯和过街按钮，绿灯亮再走。", tts="确认行人灯后再走", pri=92),
    dict(id="nav_aps", cat="无障碍设施", keys=["过街按钮", "按键", "按钮在哪", "过街按铃"],
         answer="过街按钮通常在灯柱下方，我会提示它在你哪一侧。", tts="按钮在灯柱下方", pri=90),
    dict(id="nav_handrail", cat="无障碍设施", keys=["扶手", "栏杆", "抓哪里", "楼梯扶手"],
         answer="我在找扶手和台阶边缘，会告诉你扶手在左还是右。", tts="正在找扶手", pri=90),
    dict(id="nav_elevator", cat="无障碍设施", keys=["电梯", "升降机", "电梯按钮"],
         answer="我在识别电梯和按钮位置，找到后播报楼层按键。", tts="正在找电梯", pri=88),
    dict(id="nav_bus", cat="无障碍设施", keys=["公交站", "站牌", "车站", "站台"],
         answer="我在看公交站牌，识别到会读出站名。", tts="正在看公交站牌", pri=88),
    dict(id="nav_door", cat="无障碍设施", keys=["门在哪", "门按钮", "入口", "旋转门", "出口"],
         answer="我在找门和开门按钮，会提示方向和距离。", tts="正在找门", pri=88),
    dict(id="nav_escalator", cat="无障碍设施", keys=["扶梯", "自动扶梯", "电梯口"],
         answer="扶梯入口要小心，我会提示你踏步和扶手位置。", tts="扶梯入口小心", pri=86),
    dict(id="audio_how", cat="音频导引", keys=["声音提示", "怎么提示", "滴滴声", "音频导盲", "空间音频"],
         answer="障碍越近提示音越快，左侧障碍左耳响，右侧障碍右耳响。", tts="越近越急，左右分耳", pri=90),
]

LABEL_ZH = {
    "person": "人", "bicycle": "自行车", "car": "汽车", "motorcycle": "摩托车",
    "bus": "公交车", "truck": "卡车", "traffic light": "红绿灯", "stop sign": "停车标志",
    "bench": "长椅", "chair": "椅子", "table": "桌子", "dog": "狗", "cat": "猫",
    "stairs": "台阶", "door": "门", "cell phone": "手机", "backpack": "背包",
    "handbag": "手提包", "umbrella": "雨伞", "bottle": "瓶子", "cup": "杯子",
}

RISK_LABELS = {"person", "bicycle", "car", "motorcycle", "bus", "truck", "dog", "cat"}


def _norm(text):
    return re.sub(r"[\s，。！？、,.!?~～:：;；'\"《》()（）]+", "", str(text or "")).lower()


def _detail_from_detections(dets, limit=3):
    if not dets:
        return "暂未发现明显障碍"
    items = []
    for d in dets[:12]:
        label = str(d.get("label") or d.get("class") or "目标")
        conf = float(d.get("conf") or d.get("confidence") or 0)
        if conf < 0.25:
            continue
        zh = LABEL_ZH.get(label, label)
        items.append((conf, zh, label))
    if not items:
        return "暂未发现明显障碍"
    items.sort(reverse=True)
    return "、".join("%s(%.2f)" % (zh, conf) for conf, zh, _ in items[:limit])


def _count_people(dets):
    return sum(1 for d in (dets or []) if str(d.get("label") or "").lower() == "person")


def format_visual(rule, dets):
    tpl = rule.get("template") or rule.get("answer") or ""
    people = _count_people(dets)
    detail = _detail_from_detections(dets)
    try:
        return tpl.format(detail=detail, count=people, n=people)
    except Exception:
        return detail


def match(text, detections=None, default_threshold=1):
    """返回 dict: matched / id / cat / answer / tts / source / score"""
    q = _norm(text)
    if not q:
        return dict(matched=False, id="", cat="", answer="请说出你的问题。",
                    tts="请说出你的问题", source="local", score=0)
    best = None
    best_score = 0
    for r in RULES:
        score = 0
        for k in r["keys"]:
            kk = _norm(k)
            if kk and kk in q:
                score = max(score, len(kk) * 10 + int(r.get("pri", 0)))
        if score > best_score:
            best_score = score
            best = r
    if best is None or best_score < default_threshold:
        return dict(matched=False, id="", cat="", answer="", tts="", source="none", score=0)
    if best.get("visual"):
        answer = format_visual(best, detections or [])
        tts = answer
    else:
        answer = best["answer"]
        tts = best.get("tts") or answer
    return dict(matched=True, id=best["id"], cat=best["cat"],
                answer=answer, tts=tts, source="local_kb", score=best_score)


def risk_alert(dets):
    """根据检测结果生成主动安全提示，供导盲模式循环播报。"""
    if not dets:
        return ""
    hits = []
    for d in dets:
        label = str(d.get("label") or "").lower()
        conf = float(d.get("conf") or 0)
        if label in RISK_LABELS and conf >= 0.45:
            zh = LABEL_ZH.get(label, label)
            hits.append((conf, zh))
    if not hits:
        return ""
    hits.sort(reverse=True)
    conf, zh = hits[0]
    if zh in ("汽车", "公交车", "卡车", "摩托车"):
        return "前方有%s，请停下等待。" % zh
    if zh == "人":
        return "前方有人，请减速绕行。"
    return "前方有%s，请小心。" % zh


def mobilio_audio(dets):
    """把 Harvard Mobilio 的个性化音频导引规则移植为可播放参数。

    输入 YOLO 检测（含可选的 x/中心点归一化 0..1 与 dist 米），
    输出：rate 提示音频率、pan 左右声像(-1左..+1右)、pitch 音调、text 中文提示。
    公式严格对齐 Mobilio DepthImage.cs / Navigation.cs。
    """
    cfg = MOBILIO_AUDIO
    hits = []
    for d in (dets or []):
        conf = float(d.get("conf") or d.get("confidence") or 0)
        if conf < 0.30:
            continue
        label = str(d.get("label") or "").lower()
        dist = d.get("dist")
        try:
            dist = float(dist)
        except (TypeError, ValueError):
            dist = cfg["alert_m"]  # 无测距时按告警阈值处理
        if dist > cfg["alert_m"]:
            continue
        cx = d.get("x") or d.get("cx") or d.get("center_x") or 0.5
        try:
            cx = float(cx)
        except (TypeError, ValueError):
            cx = 0.5
        pan = max(-1.0, min(1.0, (cx - 0.5) * 2.0))
        zh = LABEL_ZH.get(label, NAVABLE_ZH.get(label, label))
        hits.append((dist, conf, pan, zh, label))
    if not hits:
        return dict(active=False, rate=0, pan=0, pitch=1.0, text="前方通畅")
    hits.sort(key=lambda h: (h[0], -h[1]))
    dist, conf, pan, zh, label = hits[0]
    d = max(cfg["collision_cap_m"], min(cfg["alert_m"], dist))
    t = (d - cfg["collision_cap_m"]) / (cfg["alert_m"] - cfg["collision_cap_m"])
    rate = cfg["collision_max_rate"] + (cfg["collision_min_rate"] - cfg["collision_max_rate"]) * t
    pitch = 1.0 - (1.0 - cfg["min_pitch"]) * min(1.0, abs(pan))
    side = "左侧" if pan < -0.15 else ("右侧" if pan > 0.15 else "正前方")
    return dict(active=True, rate=round(rate, 2), pan=round(pan, 2),
                pitch=round(pitch, 2), dist=round(d, 2), conf=round(conf, 2),
                label=label, text="%s有%s，距离约%.1f米" % (side, zh, d))


def all_rules():
    return [dict(r) for r in RULES]


def stats():
    cats = {}
    for r in RULES:
        cats[r["cat"]] = cats.get(r["cat"], 0) + 1
    return dict(version=VERSION, total=len(RULES), categories=cats,
                updated_at=time.strftime("%Y-%m-%d %H:%M:%S"))
