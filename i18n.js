/*
 * Aoxia Glasses · shared trilingual layer
 * ---------------------------------------------------------------
 * 挂在 guide.html / remote.html / dashboard.html 末尾。
 * 只替换精确命中的静态文本节点，不碰脚本、样式、用户输入和动态数据，
 * 因此不会影响原有录音、识别、定位、对话等逻辑。
 * 语言选择保存在 localStorage.aoxia_ui_lang，和门户页共用。
 */
(function () {
  var D = {
    /* 通用 */
    "国语": { yue: "普通話", en: "Mandarin" },
    "粤语": { yue: "粵語", en: "Cantonese" },
    "英语": { yue: "英文", en: "English" },
    "English": { yue: "英文", en: "English" },
    "状态": { yue: "狀態", en: "Status" },
    "位置": { yue: "位置", en: "Location" },
    "模型": { yue: "模型", en: "Model" },
    "能力": { yue: "能力", en: "Capability" },
    "用途": { yue: "用途", en: "Purpose" },
    "当前状态": { yue: "目前狀態", en: "Current status" },
    "接口": { yue: "接口", en: "Endpoint" },
    "端点": { yue: "端點", en: "Endpoint" },
    "保存": { yue: "儲存", en: "Save" },
    "清空": { yue: "清空", en: "Clear" },
    "停止": { yue: "停止", en: "Stop" },
    "刷新状态": { yue: "重新整理狀態", en: "Refresh status" },
    "加载中": { yue: "載入中", en: "Loading" },
    "加载中...": { yue: "載入中...", en: "Loading..." },
    "读取中...": { yue: "讀取中...", en: "Reading..." },
    "等待回话...": { yue: "等候回覆...", en: "Waiting for reply..." },
    "等待提问": { yue: "等候提問", en: "Waiting for a question" },
    "待检测": { yue: "待檢測", en: "Pending detection" },
    "正在读取状态...": { yue: "正在讀取狀態...", en: "Reading status..." },
    "正在读取眼镜状态...": { yue: "正在讀取眼鏡狀態...", en: "Reading glasses telemetry..." },
    "等待 DGX 首帧...": { yue: "等候 DGX 首幀...", en: "Waiting for first DGX frame..." },

    /* guide.html */
    "鳌虾导盲助手 · AI 眼镜内测台": { yue: "鰲蝦導盲助手 · AI 眼鏡內測台", en: "Aoxia Guide Assistant · AI Glasses Test Bench" },
    "AI 眼镜 · 视觉 · 语音 · 声纹 · 导航 内测台": { yue: "AI 眼鏡 · 視覺 · 語音 · 聲紋 · 導航 內測台", en: "AI Glasses · Vision · Voice · Voiceprint · Navigation Test Bench" },
    "网关": { yue: "網關", en: "Gateway" },
    "眼镜": { yue: "眼鏡", en: "Glasses" },
    "声纹": { yue: "聲紋", en: "Voiceprint" },
    "实时导盲": { yue: "實時導盲", en: "Live Guide" },
    "导航地图": { yue: "導航地圖", en: "Navigation Map" },
    "对答知识库": { yue: "對答知識庫", en: "Q&A Knowledge" },
    "模型清单": { yue: "模型清單", en: "Model Inventory" },
    "使用说明": { yue: "使用說明", en: "How to Use" },
    "眼镜实时画面": { yue: "眼鏡實時畫面", en: "Live Glasses View" },
    "原始 · OV3660": { yue: "原始 · OV3660", en: "Raw · OV3660" },
    "旋转画面 180°": { yue: "旋轉畫面 180°", en: "Rotate 180°" },
    "立即检测一帧": { yue: "立即檢測一幀", en: "Detect one frame now" },
    "AI 视觉详述": { yue: "AI 視覺詳述", en: "AI visual detail" },
    "眼镜录音": { yue: "眼鏡錄音", en: "Glasses recording" },
    "帧数 -- · 检测 --": { yue: "幀數 -- · 檢測 --", en: "Frames -- · Detections --" },
    "行走风险播报": { yue: "行走風險播報", en: "Walking risk alerts" },
    "正在读取前方风险…": { yue: "正在讀取前方風險…", en: "Reading hazards ahead…" },
    "风险由 YOLO 检测结果实时生成；过街、台阶、车辆请务必二次确认。": { yue: "風險由 YOLO 檢測結果實時生成；過馬路、樓梯、車輛請務必二次確認。", en: "Risks are generated live from YOLO detections. Always double-check crossings, steps and vehicles." },
    "语音助手 · 说出指令": { yue: "語音助手 · 說出指令", en: "Voice assistant · say a command" },
    "● 开始说话": { yue: "● 開始說話", en: "● Start speaking" },
    "播放唤醒应答": { yue: "播放喚醒應答", en: "Play wake-up reply" },
    "识别语言": { yue: "識別語言", en: "Recognition language" },
    "当前：国语 SenseVoice": { yue: "目前：普通話 SenseVoice", en: "Current: Mandarin SenseVoice" },
    "发送问题": { yue: "發送問題", en: "Send question" },
    "停止播报": { yue: "停止播報", en: "Stop playback" },
    "我在呢，请说需要什么帮助。": { yue: "我喺度，請講需要咩幫手。", en: "I'm here. What do you need?" },
    "快捷指令": { yue: "快捷指令", en: "Quick commands" },
    "浏览器语音需 HTTPS 或本机 localhost。局域网 HTTP 下若无法录音，请用文字输入或手机 APK。": { yue: "瀏覽器語音需要 HTTPS 或本機 localhost。區網 HTTP 下若錄唔到音，请用文字輸入或手機 APK。", en: "Browser speech needs HTTPS or localhost. On plain LAN HTTP, use text input or the phone APK." },
    "导盲导航地图（示意）": { yue: "導盲導航地圖（示意）", en: "Guide navigation map (illustration)" },
    "教学楼 A": { yue: "教學樓 A", en: "Teaching Building A" },
    "目标入口": { yue: "目標入口", en: "Target entrance" },
    "当前位置": { yue: "目前位置", en: "Current position" },
    "眼镜已联网": { yue: "眼鏡已連網", en: "Glasses online" },
    "盲道 / 台阶提示": { yue: "盲道 / 樓梯提示", en: "Tactile path / step alert" },
    "直行 约 30 步": { yue: "直行 約 30 步", en: "Straight ahead, about 30 steps" },
    "听车流后过斑马线": { yue: "聽車流後過斑馬線", en: "Listen for traffic, then cross" },
    "左转 到达入口": { yue: "左轉 到達入口", en: "Turn left to reach the entrance" },
    "导航控制": { yue: "導航控制", en: "Navigation control" },
    "当前指令": { yue: "目前指令", en: "Current instruction" },
    "直行": { yue: "直行", en: "Straight" },
    "已行走": { yue: "已行走", en: "Walked" },
    "0 步": { yue: "0 步", en: "0 steps" },
    "左转": { yue: "左轉", en: "Turn left" },
    "右转": { yue: "右轉", en: "Turn right" },
    "停下": { yue: "停下", en: "Stop" },
    "请告诉我目的地，我来引导。": { yue: "請話我知目的地，我帶你行。", en: "Tell me your destination and I'll guide you." },
    "导航助手": { yue: "導航助手", en: "Navigation assistant" },
    "空间音频导引 · Harvard Mobilio": { yue: "空間音頻導引 · Harvard Mobilio", en: "Spatial audio guidance · Harvard Mobilio" },
    "播放当前障碍提示音": { yue: "播放目前障礙提示音", en: "Play current obstacle cue" },
    "开启连续导引": { yue: "開啟連續導引", en: "Enable continuous guidance" },
    "尚未播放。点「播放当前障碍提示音」试听。": { yue: "尚未播放。撳「播放目前障礙提示音」試聽。", en: "Nothing yet. Tap \"Play current obstacle cue\" to preview." },
    "无障碍设施识别 · UMass NavAble": { yue: "無障礙設施識別 · UMass NavAble", en: "Accessibility detection · UMass NavAble" },
    "加载 11 类无障碍设施标签…": { yue: "載入 11 類無障礙設施標籤…", en: "Loading 11 accessibility labels…" },
    "场景贴图": { yue: "場景貼圖", en: "Scene tags" },
    "红绿灯": { yue: "紅綠燈", en: "Traffic light" },
    "斑马线": { yue: "斑馬線", en: "Crosswalk" },
    "施工路障": { yue: "施工路障", en: "Road works" },
    "行人": { yue: "行人", en: "Pedestrian" },
    "示意地图仅用于交互演示，不作为真实定位依据。": { yue: "示意地圖只用來交互示範，唔作真實定位依據。", en: "Illustration only — not a real positioning source." },
    "导盲关键词与对答库": { yue: "導盲關鍵詞同對答庫", en: "Guide keywords & response library" },
    "已部署模型 · 本地与云端": { yue: "已部署模型 · 本機同雲端", en: "Deployed models · local and cloud" },
    "状态每 15 秒刷新。": { yue: "狀態每 15 秒更新。", en: "Status refreshes every 15 seconds." },
    "本地 / 云端路由规则": { yue: "本機 / 雲端路由規則", en: "Local / cloud routing rules" },
    "请求类型": { yue: "請求類型", en: "Request type" },
    "优先路由": { yue: "優先路由", en: "Primary route" },
    "兜底": { yue: "後備", en: "Fallback" },
    "唤醒、求助、导航指令": { yue: "喚醒、求助、導航指令", en: "Wake, help, navigation commands" },
    "本地关键词库": { yue: "本機關鍵詞庫", en: "Local keyword library" },
    "无网也能应答": { yue: "無網都能應答", en: "Works offline" },
    "前方障碍、人数": { yue: "前方障礙、人數", en: "Hazards ahead, crowd count" },
    "本地 YOLO + 模板": { yue: "本機 YOLO + 模板", en: "Local YOLO + templates" },
    "VLM 画面描述": { yue: "VLM 畫面描述", en: "VLM frame description" },
    "视觉描述、能不能走": { yue: "視覺描述、能唔能行", en: "Visual description, can I pass" },
    "本地 Qwen3-VL-2B": { yue: "本機 Qwen3-VL-2B", en: "Local Qwen3-VL-2B" },
    "检测结果模板": { yue: "檢測結果模板", en: "Detection template" },
    "语音识别": { yue: "語音識別", en: "Speech recognition" },
    "手机系统识别": { yue: "手機系統識別", en: "Phone system recognition" },
    "声纹确认": { yue: "聲紋確認", en: "Voiceprint verification" },
    "DGX CAM++ 192维": { yue: "DGX CAM++ 192維", en: "DGX CAM++ 192-d" },
    "网页录入": { yue: "網頁錄入", en: "Web enrollment" },
    "开放问答": { yue: "開放問答", en: "Open Q&A" },
    "云端 DeepSeek": { yue: "雲端 DeepSeek", en: "Cloud DeepSeek" },
    "本地知识库": { yue: "本機知識庫", en: "Local knowledge base" },
    "怎么用": { yue: "點用", en: "How to use" },
    "1. 手机或电脑连接眼镜热点": { yue: "1. 手機或電腦連接眼鏡熱點", en: "1. Connect phone or PC to the glasses hotspot" },
    "（密码 12345678），或接入同一局域网。": { yue: "（密碼 12345678），或者接入同一區網。", en: "(password 12345678), or join the same LAN." },
    "2. 打开本页，顶部六个状态点全绿即可使用。": { yue: "2. 開啟本頁，頂部六個狀態點全綠即可使用。", en: "2. Open this page; all six status dots green means ready." },
    "3. 点「开始说话」说「小度小度」，会听到「我在呢」；再说「前面有什么」「能过吗」「怎么走」。": { yue: "3. 撳「開始說話」講「小度小度」，會聽到「我喺度」；再講「前面有咩」「能唔能過」「點行」。", en: "3. Tap \"Start speaking\", say \"Xiao Du Xiao Du\" and hear \"I'm here\"; then ask what's ahead." },
    "4. 手机端请安装鳌虾眼镜助手 APK，按眼镜上的按钮触发语音交互。": { yue: "4. 手機請安裝鰲蝦眼鏡助手 APK，撳眼鏡上嘅制觸發語音交互。", en: "4. Install the Aoxia Glasses APK on the phone; use the glasses button for voice." },
    "5. 对答库中点击任意条目即可直接朗读。": { yue: "5. 對答庫中撳任意條目即可直接朗讀。", en: "5. Tap any entry in the response library to speak it." },
    "iPhone / iPad 使用（无需装 App）": { yue: "iPhone / iPad 使用（唔使裝 App）", en: "iPhone / iPad (no app needed)" },
    "语音走 Web Audio 录音→网关 SenseVoice 识别，点「开始说话」后": { yue: "語音經 Web Audio 錄音→網關 SenseVoice 識別，撳「開始說話」後", en: "Audio goes Web Audio → gateway SenseVoice. After tapping \"Start speaking\"," },
    "再点一次结束": { yue: "再撳一次結束", en: "tap once more to stop" },
    "即可。": { yue: "即可。", en: "and you're done." },
    "安卓安装包（v8）": { yue: "安卓安裝包（v8）", en: "Android APK (v8)" },
    "安卓手机停在「传输文件 / MTP」时无法用数据线自动装，直接在本机浏览器下载后点安装即可。": { yue: "安卓手機停喺「傳輸檔案 / MTP」時無法用數據線自動裝，直接喺本機瀏覽器下載後撳安裝即可。", en: "If the phone is in MTP mode, sideloading fails; download the APK on the PC and install from the phone." },

    /* remote.html */
    "鳌虾眼镜 · 远程定位与隔空对话": { yue: "鰲蝦眼鏡 · 遠程定位同隔空對話", en: "Aoxia Glasses · Remote Location & Messaging" },
    "鳌虾眼镜 · 远程控制台": { yue: "鰲蝦眼鏡 · 遠程控制台", en: "Aoxia Glasses · Remote Console" },
    "通过 Tailscale 访问：": { yue: "透過 Tailscale 訪問：", en: "Access over Tailscale:" },
    "远程消息由手机 APK 轮询后播报（TTS + ESP32 /say）。": { yue: "遠程訊息由手機 APK 輪詢後播報（TTS + ESP32 /say）。", en: "Messages are polled by the phone APK and spoken (TTS + ESP32 /say)." },
    "远程口令（可选）": { yue: "遠程口令（可選）", en: "Remote token (optional)" },
    "如果网关设置了 REMOTE_TOKEN，在这里填写": { yue: "如果網關設定咗 REMOTE_TOKEN，喺度填入", en: "Fill in if the gateway sets REMOTE_TOKEN" },
    "默认留空即可，入口本身只在 Tailscale 私网内开放。": { yue: "預設留空即可，入口本身只在 Tailscale 私網內開放。", en: "Leave blank by default; this console is only open on the Tailscale network." },
    "眼镜定位": { yue: "眼鏡定位", en: "Glasses location" },
    "坐标": { yue: "座標", en: "Coordinates" },
    "精度 / 来源": { yue: "精度 / 來源", en: "Accuracy / source" },
    "更新时间": { yue: "更新時間", en: "Updated" },
    "地图": { yue: "地圖", en: "Map" },
    "隔空对话 · 发给眼镜": { yue: "隔空對話 · 發給眼鏡", en: "Remote message · send to glasses" },
    "输入要让眼镜/手机播报的话": { yue: "輸入要眼鏡 / 手機播報嘅說話", en: "Text for the glasses / phone to speak" },
    "发送并播报": { yue: "發送並播報", en: "Send & speak" },
    "眼镜回话 / 播报回执": { yue: "眼鏡回話 / 播報回執", en: "Glasses replies / delivery receipts" },
    "等待眼镜回话…": { yue: "等候眼鏡回話…", en: "Waiting for glasses reply…" },

    /* dashboard.html */
    "AI 眼镜桌面视频墙 · YOLO / 语音 / LLM": { yue: "AI 眼鏡桌面視頻牆 · YOLO / 語音 / LLM", en: "AI Glasses Video Wall · YOLO / Voice / LLM" },
    "AI 眼镜桌面视频墙": { yue: "AI 眼鏡桌面視頻牆", en: "AI Glasses Video Wall" },
    "ESP32-S3-CAM → 本机双网段代理 → DGX YOLO → 浏览器 / 蓝牙耳机输出": { yue: "ESP32-S3-CAM → 本機雙網段代理 → DGX YOLO → 瀏覽器 / 藍牙耳機輸出", en: "ESP32-S3-CAM → local dual-LAN proxy → DGX YOLO → browser / headset output" },
    "局域网 1 段 http://192.168.1.71:19097/": { yue: "區網 1 段 http://192.168.1.71:19097/", en: "LAN 192.168.1.x http://192.168.1.71:19097/" },
    "眼镜 AP http://192.168.4.2:19097/": { yue: "眼鏡 AP http://192.168.4.2:19097/", en: "Glasses AP http://192.168.4.2:19097/" },
    "桌面新窗口打开": { yue: "桌面新視窗開啟", en: "Open in new window" },
    "导盲助手 / 导航页": { yue: "導盲助手 / 導航頁", en: "Guide assistant / navigation" },
    "部署报告": { yue: "部署報告", en: "Deployment report" },
    "实时视频流": { yue: "實時視頻流", en: "Live video streams" },
    "左侧原始画面 / 右侧 DGX 检测画面": { yue: "左邊原始畫面 / 右邊 DGX 檢測畫面", en: "Raw feed left / DGX detection right" },
    "原始 MJPEG，经本机代理": { yue: "原始 MJPEG，經本機代理", en: "Raw MJPEG via local proxy" },
    "帧 --": { yue: "幀 --", en: "Frames --" },
    "检测每 3 秒推进一帧": { yue: "檢測每 3 秒推進一幀", en: "Detection advances one frame every 3 s" },
    "检测 --": { yue: "檢測 --", en: "Detections --" },
    "触发眼镜 /see": { yue: "觸發眼鏡 /see", en: "Trigger glasses /see" },
    "切换眼镜录音 /rec": { yue: "切換眼鏡錄音 /rec", en: "Toggle glasses /rec" },
    "声音播报与音乐": { yue: "聲音播報同音樂", en: "Audio playback & music" },
    "浏览器输出设备": { yue: "瀏覽器輸出裝置", en: "Browser output device" },
    "播放短曲": { yue: "播放短曲", en: "Play short tune" },
    "停止音乐": { yue: "停止音樂", en: "Stop music" },
    "朗读检测结果": { yue: "朗讀檢測結果", en: "Read detections aloud" },
    "开启语音唤醒": { yue: "開啟語音喚醒", en: "Enable voice wake-up" },
    "说“小度小度”，页面会回答“我在呢”": { yue: "講「小度小度」，頁面會答「我喺度」", en: "Say \"Xiao Du Xiao Du\" and the page replies \"I'm here\"" },
    "唤醒后可以说：播放歌曲 / 前面有什么 / 你在吗": { yue: "喚醒後可以講：播放歌曲 / 前面有咩 / 你喺度嗎", en: "Then say: play a song / what's ahead / are you there" },
    "识别由浏览器处理，反馈由本地语音合成播放": { yue: "識別由瀏覽器處理，反饋由本機語音合成播放", en: "Recognition runs in the browser; replies use local speech synthesis" },
    "声音走当前设备默认输出": { yue: "聲音行目前裝置預設輸出", en: "Audio uses the current device's default output" },
    "发送并朗读": { yue: "發送並朗讀", en: "Send & speak" },
    "云端对话结果会显示在这里，并自动朗读。": { yue: "雲端對話結果會顯示喺度，並自動朗讀。", en: "Cloud responses appear here and are spoken automatically." },
    "硬件结论：": { yue: "硬件結論：", en: "Hardware verdict:" },
    "为什么不能让 ESP32-S3 直接连普通蓝牙耳机放歌": { yue: "點解唔可以讓 ESP32-S3 直接連普通藍牙耳機放歌", en: "Why the ESP32-S3 can't stream to a regular Bluetooth headset" },
    "[AMP] 失败": { yue: "[AMP] 失敗", en: "[AMP] failed" },
    "模型部署清单": { yue: "模型部署清單", en: "Model deployment inventory" },
    "2026-12-14 21:50 实测": { yue: "2026-12-14 21:50 實測", en: "Measured 2026-12-14 21:50" },
    "模型 / 服务": { yue: "模型 / 服務", en: "Model / service" },
    "80 类目标检测": { yue: "80 類目標檢測", en: "80-class object detection" },
    "在用，YOLO 流": { yue: "在用，YOLO 流", en: "In use, YOLO stream" },
    "12 类产线小目标": { yue: "12 類產線小目標", en: "12-class production small objects" },
    "可用，未切换": { yue: "可用，未切換", en: "Available, not switched" },
    "中文 ASR": { yue: "中文 ASR", en: "Chinese ASR" },
    "已落盘，未接入本页": { yue: "已落盤，未接入本頁", en: "Deployed, not wired to this page" },
    "多语 ASR": { yue: "多語 ASR", en: "Multilingual ASR" },
    "轻量 LLM": { yue: "輕量 LLM", en: "Small LLM" },
    "本地 VLM": { yue: "本機 VLM", en: "Local VLM" },
    "已装，生产只读": { yue: "已裝，生產只讀", en: "Installed, production read-only" },
    "云端 API": { yue: "雲端 API", en: "Cloud API" },
    "对话与播报文本": { yue: "對話同播報文字", en: "Chat and speech text" },
    "在用，/api/chat": { yue: "在用，/api/chat", en: "In use, /api/chat" },
    "浏览器 SpeechRecognition": { yue: "瀏覽器 SpeechRecognition", en: "Browser SpeechRecognition" },
    "浏览器 / 系统": { yue: "瀏覽器 / 系統", en: "Browser / OS" },
    "页面点击后启用": { yue: "頁面撳後啟用", en: "Enabled after a page click" },
    "本机系统 TTS": { yue: "本機系統 TTS", en: "Local system TTS" },
    "在用": { yue: "在用", en: "In use" },
    "多声纹录入与识别": { yue: "多聲紋錄入同識別", en: "Multi-speaker enroll & verify" },
    "待部署": { yue: "待部署", en: "Pending deployment" },
    "离线 TTS 模型": { yue: "離線 TTS 模型", en: "Offline TTS model" },
    "端侧语音合成": { yue: "端側語音合成", en: "On-device speech synthesis" },
    "待部署，espeak-ng 未装": { yue: "待部署，espeak-ng 未裝", en: "Pending; espeak-ng not installed" },
    "系统状态": { yue: "系統狀態", en: "System status" },
    "眼镜接收帧": { yue: "眼鏡接收幀", en: "Frames received" },
    "DGX 检测次数": { yue: "DGX 檢測次數", en: "DGX detections" },
    "最近推理耗时": { yue: "最近推理耗時", en: "Last inference time" },
    "最近检出目标": { yue: "最近檢出目標", en: "Last detected objects" },
    "最近检测": { yue: "最近檢測", en: "Latest detection" },
    "眼镜实时遥测": { yue: "眼鏡實時遙測", en: "Live glasses telemetry" },
    "接口清单": { yue: "接口清單", en: "Endpoint list" },
    "眼镜原始 MJPEG": { yue: "眼鏡原始 MJPEG", en: "Raw glasses MJPEG" },
    "YOLO 标注 MJPEG": { yue: "YOLO 標註 MJPEG", en: "YOLO-annotated MJPEG" },
    "立即检测最新帧": { yue: "立即檢測最新幀", en: "Detect latest frame now" },
    "眼镜状态": { yue: "眼鏡狀態", en: "Glasses status" },
    "DeepSeek 对话": { yue: "DeepSeek 對話", en: "DeepSeek chat" },
    "原始部署报告": { yue: "原始部署報告", en: "Raw deployment report" }
  };

  var SKIP = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TEXTAREA: 1, OPTION: 1 };
  var ATTRS = ['placeholder', 'title', 'aria-label'];
  var lang = localStorage.getItem('aoxia_ui_lang') || 'zh';
  if (lang !== 'zh' && lang !== 'yue' && lang !== 'en') lang = 'zh';

  function lookup(s) {
    var row = D[s];
    if (!row) return null;
    return row[lang] || null;
  }

  function apply(root) {
    root = root || document.body;
    if (!root) return;
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null, false);
    var n;
    while ((n = walker.nextNode())) {
      if (!n.nodeValue || !n.parentElement) continue;
      if (SKIP[n.parentElement.tagName] || n.parentElement.closest('#aoxiaLangBar')) continue;
      if (n._aoxiaSrc === undefined) n._aoxiaSrc = n.nodeValue;
      var raw = n._aoxiaSrc, trimmed = raw.trim();
      if (!trimmed) continue;
      var translated = lookup(trimmed);
      if (translated === null) translated = trimmed;
      var next = raw.replace(trimmed, translated);
      if (n.nodeValue !== next) n.nodeValue = next;
    }
    var els = root.querySelectorAll ? root.querySelectorAll('[placeholder],[title],[aria-label]') : [];
    Array.prototype.forEach.call(els, function (el) {
      if (el.closest && el.closest('#aoxiaLangBar')) return;
      ATTRS.forEach(function (a) {
        if (!el.hasAttribute(a)) return;
        if (el['_aoxia_' + a] === undefined) el['_aoxia_' + a] = el.getAttribute(a);
        var orig = el['_aoxia_' + a], hit = lookup(orig);
        if (hit !== null && el.getAttribute(a) !== hit) el.setAttribute(a, hit);
      });
    });
  }

  function bar() {
    if (document.getElementById('aoxiaLangBar')) return;
    var el = document.createElement('div');
    el.id = 'aoxiaLangBar';
    el.style.cssText = 'position:fixed;right:12px;bottom:12px;z-index:9999;display:flex;gap:2px;padding:3px;background:#0b1320;border:1px solid #2a3c54;border-radius:10px;box-shadow:0 4px 18px #0008';
    [['zh', '国语'], ['yue', '粵語'], ['en', 'EN']].forEach(function (p) {
      var b = document.createElement('button');
      b.textContent = p[1];
      b.title = p[1];
      b.dataset.lang = p[0];
      b.style.cssText = 'border:0;background:' + (p[0] === lang ? '#1b3c5f;color:#fff' : 'transparent;color:#9bb0c9') + ';border-radius:7px;padding:6px 9px;font:600 11px/1 inherit;cursor:pointer';
      b.onclick = function () { setLang(p[0]); };
      el.appendChild(b);
    });
    document.body.appendChild(el);
  }

  function setLang(l) {
    if (!D && l !== 'zh') return;
    lang = l;
    localStorage.setItem('aoxia_ui_lang', l);
    document.documentElement.lang = l === 'en' ? 'en' : (l === 'yue' ? 'zh-HK' : 'zh-CN');
    apply(document.body);
    bar();
    Array.prototype.forEach.call(document.querySelectorAll('#aoxiaLangBar button'), function (b) {
      var on = b.dataset.lang === l;
      b.style.background = on ? '#1b3c5f' : 'transparent';
      b.style.color = on ? '#fff' : '#9bb0c9';
    });
  }

  window.AOXIA_I18N = { set: setLang, get: function () { return lang; }, apply: apply };
  function boot() { setLang(lang); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
  var timer = null;
  try {
    new MutationObserver(function () {
      clearTimeout(timer);
      timer = setTimeout(function () { apply(document.body); }, 250);
    }).observe(document.documentElement, { childList: true, subtree: true });
  } catch (e) { /* old browsers */ }
})();
