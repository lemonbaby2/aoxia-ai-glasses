# 鳌虾导盲 · iPhone 原生 App 打包与安装手册

生成时间：2026-12-15
工程：`aoxia-guide-ios.zip`（Capacitor 8 / iOS 原生壳，WebView 加载内置导盲面板）

---

## 0. 先看清事实：为什么本机不能一键装进 iPhone

| 项 | 安卓 | iPhone |
|---|---|---|
| APK / IPA | APK 可 adb 直装 | **IPA 必须在 macOS 上用 Xcode 签名编译** |
| 本机（Windows） | 已装好 v9 | **无法编译、无法签名、无法侧载** |
| 现有工具 | adb / 构建脚本齐全 | 无 Xcode、无 Apple 签名证书、无 Sideloadly |

**APK 永远装不进 iPhone**（Java/Dalvik 与 iOS 运行时完全不同）。
要装"自己的 App"只有三条路，全部需要一台 Mac 和你的 Apple ID：

1. **Xcode 直接安装**（免费 Apple ID 即可，7 天有效，需每周重签）—— 个人最实用
2. **TestFlight**（需 Apple 开发者账号 $99/年，90 天有效）
3. **App Store 上架**（需开发者账号 + 审核，最麻烦）

下面按**路径 1**写完整步骤，这是零成本、当天能装进手机的方式。

---

## 1. 工程里有什么

```
aoxia-guide-ios.zip
└── ios/App/
    ├── App.xcodeproj/        ← Xcode 工程（双击打开）
    ├── App/
    │   ├── public/index.html ← 导盲面板（内置全部功能，API 指向网关）
    │   ├── Info.plist        ← 已配好 ATS(允许HTTP) + 麦克风 + 相机权限
    │   ├── AppDelegate.swift
    │   └── capacitor.config.json
    └── Pods/                  ← 由 CocoaPods 生成（Mac 上 pod install）
```

页面自带：两路视频、风险播报、SVG 导航、Mobilio 空间音频、NavAble 无障碍设施、
70 条对答知识库、Web Audio 录音→网关 ASR、PWA 图标。
**数据是瘦客户端模式**：界面在 App 内，识别/ASR/VLM 全走网关 `http://192.168.1.71:19097`。

---

## 2. Mac 上编译安装（路径 1：免费 Apple ID 直接装）

### 前提
- 一台 Mac（macOS 13+，Intel 或 Apple Silicon 都行）
- Xcode 15+（App Store 免费下载）
- 你的 Apple ID（`liz445299@gmail.com` 或其他）
- iPhone 用数据线连到 Mac，手机上点"信任此电脑"

### 步骤

**① 把 ZIP 拷到 Mac，解压，装 CocoaPods**

```bash
cd ~/Downloads/aoxia-guide-ios/ios/App
sudo gem install cocoapods        # 若已装跳过
pod install
```

**② 用 Xcode 打开工程**

```bash
open App.xcworkspace            # 注意是 .xcworkspace，不是 .xcodeproj
```

**③ 配置签名**

在 Xcode 左侧选中 `App` 工程 → `Signing & Capabilities`：
- Team：点下拉选 `Personal Team`（首次会提示用 Apple ID 登录，登录即可）
- Bundle Identifier：`com.aoxia.glasses` 若被占用改成 `com.aoxia.glasses.iphone`
- 勾选 `Automatically manage signing`

**④ 真机运行**

- 顶部设备下拉选你的 iPhone（连着数据线）
- 点 ▶ Run
- 首次会报 `Untrusted Developer`：手机 → 设置 → 通用 → VPN与设备管理 →
  找到你的 Apple ID → 信任

装好后就能用，有效期 **7 天**，到期重跑一次 ④ 即可（或换路径 2 用 TestFlight 免重签）。

---

## 3. 手机端网络配置（关键）

App 界面内置，但**数据要走网关**。iPhone 必须能访问 `192.168.1.71:19097`：

- 手机连**同一个 WiFi**（校园网），且电脑 `192.168.1.71` 在线、网关在跑
- 若换了网络，打开 App → 「使用说明」页 → 「网关地址设置」→ 改成新地址 → 保存

验证：手机 Safari 打开 `http://192.168.1.71:19097/health`，返回 `{"ok":true}` 即通。

> 如果 iPhone 连的是蜂窝数据或不同网段，够不到局域网网关。此时要么连同一 WiFi，
> 要么把网关用 Tailscale/公网隧道暴露后填对应地址。

---

## 4. 不编译也能用的替代方案（PWA，本机已完成）

如果暂时没有 Mac，**今天就能在 iPhone 上用**：

1. Safari 打开 `http://192.168.1.71:19097/guide.html`（二维码见 `evidence/iphone_guide_qr.png`）
2. 点底部「分享」→「添加到主屏幕」
3. 点桌面图标「鳌虾导盲」进入，全屏像 App

功能与原生壳一致（画面走静态帧轮询、语音走 Web Audio→网关 ASR）。
区别：PWA 依赖浏览器、原生壳可申请麦克风/后台音频等系统权限。

---

## 5. 常见问题

| 现象 | 原因 / 解决 |
|---|---|
| Xcode 报 `Signing requires a development team` | 没登录 Apple ID，去 Xcode → Settings → Accounts 加账号 |
| 报 `could not find a valid provisioning profile` | Bundle ID 冲突，改成唯一值 |
| 手机装好但打不开/闪退 | 检查 Info.plist ATS 是否已允许 HTTP（工程里已配好） |
| App 里状态点全灰 | 网关不可达，见第 3 节网络配置 |
| 7 天后 App 打不开 | 免费签名到期，数据线连 Mac 重跑 ▶ Run |
| `pod install` 慢/失败 | 换源：`pod repo update` 或用清华镜像 |

---

## 6. 本机已备好的资产

| 文件 | 用途 |
|---|---|
| `build/aoxia-guide-ios.zip` | 完整 Xcode 工程（拷到 Mac 直接编译） |
| `guide.html` | 导盲面板源码（本机网关正在服务） |
| `evidence/iphone_guide_qr.png` | PWA 访问二维码 |
| `E:/aoxia-ios/` | 本机 Capacitor 工程工作目录（改页面后 `npx cap sync ios` 再重打包） |

### 以后改了页面要重新出包

```bash
cd E:/aoxia-ios
# 改 www/index.html
npx cap sync ios
# 重新打 zip（见本文工程目录）
```

---

## 结论

- **今天就能用**：PWA（Safari 添加到主屏幕），本机已完成。
- **要真原生 App**：拿 `aoxia-guide-ios.zip` 到 Mac 上按第 2 节 4 步编译，免费 Apple ID 即可装进 iPhone。
- 本机 Windows 无法完成签名编译这一步——这是 iOS 平台限制，不是软件没做好。
