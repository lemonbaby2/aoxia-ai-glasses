package com.aoxia.glasses;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.media.AudioDeviceInfo;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioRecord;
import android.media.MediaPlayer;
import android.media.MediaRecorder;
import android.net.Uri;
import android.os.Bundle;
import android.os.Build;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import android.speech.tts.TextToSpeech;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLEncoder;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.Locale;

public class MainActivity extends Activity implements TextToSpeech.OnInitListener {

    private static final String PREFS = "glasses";
    private static final String TS_HUB = "http://100.90.136.43:19097";
    // 三语 ASR：国语 SenseVoice / 粤语 Whisper / 英语 Whisper
    private volatile String asrLang = "zh";
    private static final int REQ_AUDIO = 41;
    private static final int REQ_LOCATION = 43;
    private static final int REQ_BG_LOCATION = 44;
    private static final int REQ_NOTIFICATION = 45;
    private static final int BG = Color.rgb(8, 11, 16);
    private static final int PANEL = Color.rgb(18, 24, 33);
    private static final int PANEL2 = Color.rgb(27, 35, 47);
    private static final int FG = Color.rgb(232, 238, 247);
    private static final int MUT = Color.rgb(150, 164, 184);
    private static final int ACCENT = Color.rgb(98, 182, 255);
    private static final int OK = Color.rgb(63, 214, 139);
    private static final int WARN = Color.rgb(255, 200, 87);
    private static final int ERR = Color.rgb(255, 107, 107);

    private TextView statusView;
    private TextView transcriptView;
    private TextView answerView;
    private TextView logView;
    private TextView wakeView;
    private TextView micView;
    private TextView locationView;
    private TextView remoteView;
    private ImageView previewView;
    private EditText espInput;
    private EditText hubInput;
    private EditText speakerInput;

    private TextToSpeech tts;
    private SpeechRecognizer speech;
    private MediaPlayer player;

    private volatile boolean running = true;
    private volatile boolean listening = false;
    private volatile boolean recording = false;
    private volatile boolean ttsReady = false;

    private String espBase = "http://192.168.4.1";
    private String hubBase = "http://192.168.4.2:19097";
    private volatile String activeHub = "http://192.168.4.2:19097";
    private int lastPress = -1;
    private boolean lastRec = false;

    private final Handler ui = new Handler(Looper.getMainLooper());
    private Thread pollThread;
    private Thread previewThread;
    private Thread routeThread;
    private Thread remoteThread;
    private volatile boolean probingHub = false;
    private volatile long lastHubProbeAt = 0L;
    private volatile int previewFailCount = 0;
    private volatile boolean routeOn = false;
    private volatile String lastRouteSpeak = "";
    private volatile long lastRemoteSeq = 0;
    private volatile String lastRemoteText = "";
    private AudioDeviceInfo btMic = null;
    private String micLabel = "手机麦克风";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        SharedPreferences p = getSharedPreferences(PREFS, MODE_PRIVATE);
        espBase = p.getString("esp", espBase);
        hubBase = p.getString("hub", hubBase);
        activeHub = hubBase;
        lastRemoteSeq = p.getLong("remote_seq", 0L);
        buildUi();
        tts = new TextToSpeech(this, this);
        ensureAudioPermission();
        ensureBtPermission();
        refreshMicDevice();
        startHubProbe();
        startPolling();
        startPreview();
        ensureLocationPermission();
        startRemoteListener();
    }

    @Override
    public void onInit(int status) {
        if (status == TextToSpeech.SUCCESS) {
            int r = tts.setLanguage(Locale.CHINA);
            ttsReady = r != TextToSpeech.LANG_MISSING_DATA && r != TextToSpeech.LANG_NOT_SUPPORTED;
            log(ttsReady ? "TTS 中文就绪" : "TTS 中文不可用，仍尝试系统默认语音");
        } else {
            log("TTS 初始化失败");
        }
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private TextView text(String s, int sp, int color) {
        TextView v = new TextView(this);
        v.setText(s);
        v.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        v.setTextColor(color);
        v.setLineSpacing(dp(2), 1.15f);
        return v;
    }

    private Button button(String s, boolean primary) {
        Button b = new Button(this);
        b.setText(s);
        b.setAllCaps(false);
        b.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        b.setTextColor(primary ? Color.WHITE : FG);
        b.setBackgroundColor(primary ? Color.rgb(21, 94, 170) : PANEL2);
        b.setMinHeight(dp(46));
        b.setPadding(dp(10), 0, dp(10), 0);
        return b;
    }

    private EditText edit(String hint, String value) {
        EditText e = new EditText(this);
        e.setHint(hint);
        e.setText(value);
        e.setSingleLine(true);
        e.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        e.setTextColor(FG);
        e.setHintTextColor(MUT);
        e.setBackgroundColor(Color.rgb(14, 20, 29));
        e.setPadding(dp(10), dp(6), dp(10), dp(6));
        return e;
    }

    private void add(LinearLayout root, View v, int top) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = dp(top);
        root.addView(v, lp);
    }

    private LinearLayout row() {
        LinearLayout r = new LinearLayout(this);
        r.setOrientation(LinearLayout.HORIZONTAL);
        r.setGravity(Gravity.CENTER_VERTICAL);
        return r;
    }

    private void addRowButton(LinearLayout row, Button b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        lp.setMargins(dp(3), 0, dp(3), 0);
        row.addView(b, lp);
    }

    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(18), dp(16), dp(28));
        scroll.addView(root, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        TextView title = text("鳌虾眼镜助手", 24, FG);
        root.addView(title);
        TextView sub = text("ESP32 按键触发 · 语音识别 · 声纹验证 · 空间音频导盲 · 70 条对答", 12, MUT);
        add(root, sub, 3);

        statusView = text("正在连接眼镜...", 12, ACCENT);
        statusView.setBackgroundColor(PANEL);
        statusView.setPadding(dp(12), dp(10), dp(12), dp(10));
        add(root, statusView, 14);

        previewView = new ImageView(this);
        previewView.setBackgroundColor(Color.BLACK);
        previewView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        previewView.setAdjustViewBounds(true);
        LinearLayout.LayoutParams previewLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(190));
        previewLp.topMargin = dp(12);
        root.addView(previewView, previewLp);

        LinearLayout row1 = row();
        Button talk = button("立即交互", true);
        talk.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { onEspTrigger("手机按钮"); }
        });
        Button test = button("测试声音", false);
        test.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { speakNow("我在呢，语音助手已经就绪"); }
        });
        addRowButton(row1, talk);
        addRowButton(row1, test);
        add(root, row1, 12);

        // 三语识别语言切换
        LinearLayout langRow = row();
        Button langZh = button("国语", true);
        langZh.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { setAsrLang("zh"); }
        });
        Button langYue = button("粤语", false);
        langYue.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { setAsrLang("yue"); }
        });
        Button langEn = button("English", false);
        langEn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { setAsrLang("en"); }
        });
        addRowButton(langRow, langZh);
        addRowButton(langRow, langYue);
        addRowButton(langRow, langEn);
        add(root, langRow, 4);

        LinearLayout row2 = row();
        Button wall = button("打开视频墙", false);
        wall.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                try {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(activeHub + "/")));
                } catch (Exception e) {
                    log("打开视频墙失败: " + e);
                }
            }
        });
        Button reconnect = button("重新连接", false);
        reconnect.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                lastPress = -1;
                lastRec = false;
                startPolling();
                startPreview();
                refreshMicDevice();
                startHubProbe();
                toast("已重置连接状态");
            }
        });
        addRowButton(row2, wall);
        addRowButton(row2, reconnect);
        add(root, row2, 6);

        LinearLayout row2b = row();
        Button panel = button("导盲完整面板（空间音频 / 无障碍设施）", true);
        panel.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                new Thread(new Runnable() {
                    public void run() {
                        final String hub = electHubNow();
                        ui.post(new Runnable() {
                            public void run() {
                                try {
                                    Intent i = new Intent(MainActivity.this, GuideWebActivity.class);
                                    i.putExtra("hub", hub);
                                    startActivity(i);
                                } catch (Exception e) {
                                    log("打开导盲面板失败: " + e);
                                }
                            }
                        });
                    }
                }, "guide-elect").start();
            }
        });
        addRowButton(row2b, panel);
        add(root, row2b, 6);

        add(root, text("语音记录", 13, MUT), 16);
        transcriptView = text("等待 ESP32 按键或手机按钮...", 13, FG);
        transcriptView.setBackgroundColor(PANEL);
        transcriptView.setPadding(dp(12), dp(10), dp(12), dp(10));
        add(root, transcriptView, 5);

        add(root, text("助手回答", 13, MUT), 10);
        answerView = text("我会把识别结果、声纹结果和云端回答显示在这里。", 12, MUT);
        answerView.setBackgroundColor(PANEL);
        answerView.setPadding(dp(12), dp(10), dp(12), dp(10));
        add(root, answerView, 5);

        wakeView = text("唤醒状态：未开始", 11, WARN);
        add(root, wakeView, 8);

        micView = text("麦克风：检测中…", 11, MUT);
        add(root, micView, 4);

        add(root, text("网关与眼镜地址", 13, MUT), 18);
        espInput = edit("ESP32 地址", espBase);
        hubInput = edit("局域网网关地址", hubBase);
        add(root, espInput, 5);
        add(root, hubInput, 5);
        Button save = button("保存并重连", true);
        save.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { saveSettings(); }
        });
        add(root, save, 6);

        add(root, text("声纹录入 / 验证", 13, MUT), 16);
        speakerInput = edit("说话人名字，例如：老师", "老师");
        speakerInput.setInputType(InputType.TYPE_CLASS_TEXT);
        add(root, speakerInput, 5);
        LinearLayout row3 = row();
        Button enroll = button("录入声纹 3 秒", false);
        enroll.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { recordVoiceprint(true); }
        });
        Button verify = button("验证声纹 3 秒", false);
        verify.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { recordVoiceprint(false); }
        });
        addRowButton(row3, enroll);
        addRowButton(row3, verify);
        add(root, row3, 6);
        add(root, text("声纹走 DGX CAM++，不是手机本地模型；音频为 16 kHz 单声道 WAV。", 11, MUT), 5);

        add(root, text("路线导航与走错纠正（震动 + 语音）", 13, MUT), 16);
        Button routeBtn = button("开始路线导航", true);
        routeBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                routeOn = !routeOn;
                if (routeOn) {
                    startRouteCorrection();
                    ((Button) v).setText("停止路线导航");
                    toast("路线导航已开启：走错会震动纠正");
                } else {
                    ((Button) v).setText("开始路线导航");
                    toast("路线导航已停止");
                }
            }
        });
        add(root, routeBtn, 6);

        add(root, text("远程定位与隔空对话（Tailscale 全流程）", 13, MUT), 16);
        locationView = text("定位：未开启，点下方按钮授权后持续上报", 11, MUT);
        locationView.setBackgroundColor(PANEL);
        locationView.setPadding(dp(12), dp(8), dp(12), dp(8));
        add(root, locationView, 5);
        remoteView = text("远程消息：等待 Tailscale 网关下发...", 11, MUT);
        remoteView.setBackgroundColor(PANEL);
        remoteView.setPadding(dp(12), dp(8), dp(12), dp(8));
        add(root, remoteView, 5);
        LinearLayout row4 = row();
        Button locate = button("开启定位上报", false);
        locate.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { ensureLocationPermission(); }
        });
        Button remoteTest = button("发送远程测试回话", false);
        remoteTest.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                reportRemote("远程链路测试：手机在线", "test");
                toast("已向网关发送测试回话");
            }
        });
        addRowButton(row4, locate);
        addRowButton(row4, remoteTest);
        add(root, row4, 6);
        add(root, text("远程控制台：Tailscale 网关 /remote.html；远程消息由本机 TTS 与 ESP32 /say 同时播报。", 11, MUT), 4);

        add(root, text("运行日志", 13, MUT), 16);
        logView = text("", 11, MUT);
        logView.setBackgroundColor(PANEL);
        logView.setPadding(dp(12), dp(10), dp(12), dp(10));
        add(root, logView, 5);

        setContentView(scroll);
        log("应用启动，目标 ESP32=" + espBase + "，网关=" + hubBase);
    }

    private void saveSettings() {
        String e = espInput.getText().toString().trim();
        String h = hubInput.getText().toString().trim();
        if (e.endsWith("/")) e = e.substring(0, e.length() - 1);
        if (h.endsWith("/")) h = h.substring(0, h.length() - 1);
        if (!e.startsWith("http://") && !e.startsWith("https://")) e = "http://" + e;
        if (!h.startsWith("http://") && !h.startsWith("https://")) h = "http://" + h;
        espBase = e;
        hubBase = h;
        activeHub = h;
        getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                .putString("esp", e).putString("hub", h).apply();
        lastPress = -1;
        lastRec = false;
        log("设置已保存: ESP32=" + e + " 网关=" + h);
        startHubProbe();
        toast("设置已保存");
    }

    private void startHubProbe() {
        if (probingHub) return;
        probingHub = true;
        new Thread(new Runnable() {
            public void run() {
                try {
                    electHubNow();
                } finally {
                    probingHub = false;
                }
            }
        }, "hub-probe").start();
    }

    /** 依次探测保存地址 / Tailscale / 局域网 / 热点，自动选当前可达网关。 */
    private synchronized String electHubNow() {
        lastHubProbeAt = System.currentTimeMillis();
        String[] candidates = new String[]{
                hubBase,
                TS_HUB,
                "http://192.168.1.71:19097",
                "http://192.168.4.2:19097",
                "http://127.0.0.1:19097"
        };
        for (String c : candidates) {
            if (c == null || c.length() == 0) continue;
            if (c.endsWith("/")) c = c.substring(0, c.length() - 1);
            try {
                String body = getText(c + "/health", 1100, 1700);
                if (body.indexOf("\"ok\"") >= 0) {
                    if (!c.equals(activeHub)) {
                        log("网关切换: " + activeHub + " -> " + c);
                    }
                    activeHub = c;
                    return c;
                }
            } catch (Exception ignored) {
            }
        }
        String fallback = activeHub != null && activeHub.length() > 0 ? activeHub : hubBase;
        log("网关探测失败，保留: " + fallback);
        return fallback;
    }

    private void maybeReprobeHub() {
        long now = System.currentTimeMillis();
        if (now - lastHubProbeAt > 5000L) startHubProbe();
    }

    private void toast(final String s) {
        ui.post(new Runnable() {
            public void run() { Toast.makeText(MainActivity.this, s, Toast.LENGTH_SHORT).show(); }
        });
    }

    private void setAsrLang(String lang) {
        asrLang = lang;
        String label = "zh".equals(lang) ? "国语 SenseVoice" :
                ("yue".equals(lang) ? "粤语 Whisper" : "英语 Whisper");
        transcriptView.setText("识别语言：" + label);
        log("ASR 语言切换: " + label);
        toast("识别语言：" + label);
    }

    private void log(final String s) {
        final String line = new SimpleDateFormat("HH:mm:ss", Locale.US).format(new Date()) + "  " + s;
        ui.post(new Runnable() {
            public void run() {
                String old = logView.getText().toString();
                String out = line + (old.length() == 0 ? "" : "\n" + old);
                if (out.length() > 6000) out = out.substring(0, 6000);
                logView.setText(out);
            }
        });
    }

    private boolean hasAudioPermission() {
        return checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasBtPermission() {
        if (Build.VERSION.SDK_INT < 31) return true;
        return checkSelfPermission("android.permission.BLUETOOTH_CONNECT")
                == PackageManager.PERMISSION_GRANTED;
    }

    private void ensureBtPermission() {
        if (!hasBtPermission()) {
            requestPermissions(new String[]{"android.permission.BLUETOOTH_CONNECT"}, 42);
        }
    }

    /** 优先用蓝牙麦克风（SCO / BLE 耳机）；没有就用手机内置麦克风。 */
    private void refreshMicDevice() {
        btMic = null;
        micLabel = "手机麦克风";
        try {
            AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
            AudioDeviceInfo[] ins = am.getDevices(AudioManager.GET_DEVICES_INPUTS);
            StringBuilder seen = new StringBuilder();
            for (AudioDeviceInfo d : ins) {
                int t = d.getType();
                seen.append(t).append(' ');
                boolean isSco = t == AudioDeviceInfo.TYPE_BLUETOOTH_SCO;
                boolean isLe = Build.VERSION.SDK_INT >= 31
                        && t == AudioDeviceInfo.TYPE_BLE_HEADSET;
                if ((isSco || isLe) && btMic == null) {
                    btMic = d;
                    micLabel = (isSco ? "蓝牙SCO麦克风" : "BLE麦克风")
                            + "·" + String.valueOf(d.getProductName());
                }
            }
            log("输入设备类型: " + seen.toString().trim());
            if (btMic != null) {
                log("蓝牙麦克风已选中: " + micLabel);
            } else if (hasBtPermission()) {
                log("未发现蓝牙麦克风，使用手机麦克风（已配对耳机需在系统里连接通话音频）");
            } else {
                log("缺少 BLUETOOTH_CONNECT 权限，暂用手机麦克风");
            }
        } catch (Exception e) {
            log("枚举输入设备失败: " + e);
        }
        final String label = micLabel;
        ui.post(new Runnable() {
            public void run() {
                if (micView != null) {
                    micView.setText("麦克风：" + label
                            + (label.startsWith("手机") ? "（连上蓝牙耳机后点「重新连接」切换）" : ""));
                    micView.setTextColor(label.startsWith("手机") ? MUT : OK);
                }
            }
        });
    }

    private void ensureAudioPermission() {
        if (!hasAudioPermission()) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_AUDIO);
        }
    }

    private boolean hasLocationPermission() {
        return checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION)
                == PackageManager.PERMISSION_GRANTED
                || checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION)
                == PackageManager.PERMISSION_GRANTED;
    }

    private boolean hasNotificationPermission() {
        if (Build.VERSION.SDK_INT < 33) return true;
        return checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                == PackageManager.PERMISSION_GRANTED;
    }

    private void ensureLocationPermission() {
        ArrayList<String> req = new ArrayList<String>();
        if (!hasLocationPermission()) {
            req.add(Manifest.permission.ACCESS_FINE_LOCATION);
            req.add(Manifest.permission.ACCESS_COARSE_LOCATION);
        }
        if (!hasNotificationPermission()) {
            req.add("android.permission.POST_NOTIFICATIONS");
        }
        if (req.size() > 0) {
            requestPermissions(req.toArray(new String[0]), REQ_LOCATION);
            return;
        }
        startLocationService();
        maybeAskBackgroundLocation();
        refreshLocationView();
    }

    private void maybeAskBackgroundLocation() {
        if (Build.VERSION.SDK_INT < 29) return;
        SharedPreferences p = getSharedPreferences(PREFS, MODE_PRIVATE);
        if (p.getBoolean("bg_loc_asked", false)) return;
        if (checkSelfPermission(Manifest.permission.ACCESS_BACKGROUND_LOCATION)
                == PackageManager.PERMISSION_GRANTED) return;
        p.edit().putBoolean("bg_loc_asked", true).apply();
        requestPermissions(new String[]{Manifest.permission.ACCESS_BACKGROUND_LOCATION},
                REQ_BG_LOCATION);
    }

    private void startLocationService() {
        try {
            Intent i = new Intent(this, LocationService.class);
            if (Build.VERSION.SDK_INT >= 26) startForegroundService(i);
            else startService(i);
            log("定位上报服务已启动，Tailscale 远程可查询 /api/location/current");
        } catch (Exception e) {
            log("启动定位服务失败: " + e.getMessage());
        }
    }

    private void refreshLocationView() {
        SharedPreferences p = getSharedPreferences(PREFS, MODE_PRIVATE);
        String last = p.getString("last_loc_report", "");
        long ts = p.getLong("last_loc_ts", 0L);
        if (locationView == null) return;
        if (last.length() == 0) {
            locationView.setText("定位：等待首次上报");
            locationView.setTextColor(MUT);
            return;
        }
        String age = ts > 0 ? ((System.currentTimeMillis() - ts) / 1000L) + " 秒前" : "";
        boolean ok = last.startsWith("{") && last.indexOf("\"ok\":true") >= 0;
        locationView.setText("定位：" + (ok ? "已上报 " + age : last)
                + "\n网关返回：" + (last.length() > 130 ? last.substring(0, 130) : last));
        locationView.setTextColor(ok ? OK : WARN);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == REQ_AUDIO) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                log("麦克风权限已授予");
            } else {
                log("麦克风权限被拒绝，无法语音交互或录声纹");
                speakNow("麦克风权限没有开启");
            }
        } else if (requestCode == 42) {
            if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
                log("蓝牙权限已授予，重新检测麦克风");
                refreshMicDevice();
            } else {
                log("蓝牙权限被拒绝，无法使用蓝牙麦克风");
            }
        } else if (requestCode == REQ_LOCATION) {
            boolean granted = hasLocationPermission();
            log(granted ? "定位权限已授予" : "定位权限被拒绝，远程定位不可用");
            if (granted) {
                startLocationService();
                maybeAskBackgroundLocation();
                refreshLocationView();
            }
        } else if (requestCode == REQ_BG_LOCATION) {
            boolean granted = grantResults.length > 0
                    && grantResults[0] == PackageManager.PERMISSION_GRANTED;
            log(granted ? "后台定位已授予" : "后台定位未授予，App 前台时仍会上报");
        } else if (requestCode == REQ_NOTIFICATION) {
            log(hasNotificationPermission() ? "通知权限已授予" : "通知权限未授予，定位服务仍可运行");
            startLocationService();
        }
    }

    private void startPolling() {
        if (pollThread != null) pollThread.interrupt();
        running = true;
        pollThread = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    pollOnce();
                    try { Thread.sleep(700); } catch (InterruptedException e) { return; }
                }
            }
        }, "esp-poll");
        pollThread.start();
    }

    /** 远程隔空对话：轮询 Tailscale 网关下发的消息并由手机 + ESP32 播报。 */
    private void startRemoteListener() {
        if (remoteThread != null && remoteThread.isAlive()) return;
        remoteThread = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    pollRemoteOnce();
                    try { Thread.sleep(2000); } catch (InterruptedException e) { return; }
                }
            }
        }, "remote-listener");
        remoteThread.start();
        log("远程消息监听已启动 lastSeq=" + lastRemoteSeq);
    }

    private void pollRemoteOnce() {
        try {
            String body = getText(activeHub + "/api/remote/inbox?after=" + lastRemoteSeq,
                    1200, 1800);
            JSONObject o = new JSONObject(body);
            JSONArray msgs = o.optJSONArray("messages");
            if (msgs != null) {
                for (int i = 0; i < msgs.length(); i++) {
                    JSONObject m = msgs.optJSONObject(i);
                    if (m == null) continue;
                    final long seq = m.optLong("seq", 0);
                    if (seq <= lastRemoteSeq) continue;
                    lastRemoteSeq = seq;
                    getSharedPreferences(PREFS, MODE_PRIVATE).edit()
                            .putLong("remote_seq", seq).apply();
                    final String text = m.optString("text", "").trim();
                    if (text.length() == 0 || text.equals(lastRemoteText)) continue;
                    lastRemoteText = text;
                    ui.post(new Runnable() {
                        public void run() {
                            remoteView.setText("远程消息（seq " + seq + "）：" + text);
                            remoteView.setTextColor(OK);
                            transcriptView.setText("远程：" + text);
                            log("远程消息 seq=" + seq + "：" + text);
                        }
                    });
                    speakNow(text);
                    reportRemote("已播报：" + text, "ack", seq);
                }
            }
            refreshLocationView();
        } catch (Exception ignored) {
            // 网关切换或短时不可达时自动重新选路
            maybeReprobeHub();
        }
    }

    private void reportRemote(final String text, final String kind) {
        reportRemote(text, kind, 0L);
    }

    /** 把眼镜端识别/回答送到网关，远程控制台可见。 */
    private void reportRemote(final String text, final String kind, final long ackSeq) {
        if (text == null || text.trim().length() == 0) return;
        new Thread(new Runnable() {
            public void run() {
                try {
                    JSONObject o = new JSONObject();
                    o.put("text", text.length() > 480 ? text.substring(0, 480) : text);
                    o.put("kind", kind);
                    if (ackSeq > 0) o.put("ack_seq", ackSeq);
                    String resp = postJson(activeHub + "/api/remote/reply", o.toString());
                    if (resp.length() > 100) resp = resp.substring(0, 100);
                    log("远程回话已上报: " + resp);
                } catch (Exception e) {
                    log("远程回话上报失败: " + e.getMessage());
                }
            }
        }, "remote-reply").start();
    }

    private void pollOnce() {
        try {
            // 优先经网关代理读眼镜状态：手机在校园网/热点外也能收到按键事件
            String raw;
            String via;
            try {
                raw = getText(activeHub + "/api/esp_stat", 900, 1500);
                via = "网关代理";
            } catch (Exception hubErr) {
                raw = getText(espBase + "/stat", 900, 1200);
                via = "直连眼镜";
            }
            JSONObject st = new JSONObject(raw);
            final int press = st.optInt("press", 0);
            final boolean rec = st.optBoolean("rec", false);
            final int frames = st.optInt("frames", 0);
            final int vol = st.optInt("vol", 0);
            final String gw = st.optString("gw", "");
            final String viaText = via;
            ui.post(new Runnable() {
                public void run() {
                    statusView.setText("眼镜在线（" + viaText + "）· 帧 " + frames + " · 音量 " + vol
                            + " · 网关 " + (gw.length() == 0 ? "未连接" : gw)
                            + " · press " + press);
                    statusView.setTextColor(OK);
                }
            });
            if (lastPress < 0) {
                lastPress = press;
                lastRec = rec;
                return;
            }
            if (press > lastPress) {
                lastPress = press;
                lastRec = rec;
                onEspTrigger("ESP32 按键 press=" + press);
                return;
            }
            if (lastRec && !rec) {
                lastRec = rec;
                lastPress = press;
                onEspTrigger("ESP32 录音结束");
                return;
            }
            lastPress = press;
            lastRec = rec;
        } catch (Exception e) {
            maybeReprobeHub();
            ui.post(new Runnable() {
                public void run() {
                    statusView.setText("网关切换中 · 自动尝试 Tailscale / 局域网 / 热点");
                    statusView.setTextColor(WARN);
                }
            });
        }
    }

    private void onEspTrigger(final String reason) {
        ui.post(new Runnable() {
            public void run() {
                if (listening || recording) {
                    log("忽略触发，当前正在听或录音: " + reason);
                    return;
                }
                log("触发交互: " + reason);
                wakeView.setText("正在响应：" + reason);
                transcriptView.setText("正在听，请说话...");
                speakNow("我在呢");
                ui.postDelayed(new Runnable() {
                    public void run() { startLocalAsr(); }
                }, 3000);
            }
        });
    }

    private void startLocalAsr() {
        if (listening || recording) return;
        if (!hasAudioPermission()) {
            ensureAudioPermission();
            return;
        }
        recording = true;
        wakeView.setText("录音识别 3 秒...");
        transcriptView.setText("正在录音，随后发送 DGX SenseVoice 识别...");
        log("本地 ASR: 开始录音 3 秒");
        new Thread(new Runnable() {
            public void run() {
                try {
                    File wav = recordWav(3);
                    String resp = postBytes(activeHub + "/api/asr?lang=" + asrLang, readFile(wav), "audio/wav");
                    JSONObject o = new JSONObject(resp);
                    if (!o.optBoolean("ok", false)) {
                        throw new IOException(o.optString("error", "ASR 失败"));
                    }
                    final String text = o.optString("text", "").trim();
                    ui.post(new Runnable() {
                        public void run() {
                            transcriptView.setText("识别：" + text);
                            log("ASR 结果: " + text);
                        }
                    });
                    if (text.length() == 0) {
                        speakNow("没有听清，请再按一次");
                    } else {
                        handleUtterance(text);
                    }
                } catch (Exception e) {
                    final String msg = "本地 ASR 失败: " + e.getMessage();
                    ui.post(new Runnable() {
                        public void run() {
                            transcriptView.setText(msg);
                            log(msg);
                        }
                    });
                    speakNow("本地识别服务不可用");
                } finally {
                    recording = false;
                }
            }
        }, "local-asr").start();
    }

    private void startListening() {
        if (listening || recording) return;
        if (!hasAudioPermission()) {
            ensureAudioPermission();
            return;
        }
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            log("系统没有可用的语音识别服务");
            speakNow("手机没有语音识别服务");
            return;
        }
        try {
            if (speech == null) {
                speech = SpeechRecognizer.createSpeechRecognizer(this);
                speech.setRecognitionListener(new VoiceListener());
            }
            Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                    RecognizerIntent.LANGUAGE_MODEL_FREE_FORM);
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "zh-CN");
            intent.putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
            intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1);
            speech.startListening(intent);
            listening = true;
            wakeView.setText("正在听...");
            log("SpeechRecognizer 已启动");
        } catch (Exception e) {
            listening = false;
            log("启动识别失败: " + e);
            speakNow("语音识别启动失败");
        }
    }

    private class VoiceListener implements RecognitionListener {
        public void onReadyForSpeech(Bundle params) { wakeView.setText("准备好了，请说话"); }
        public void onBeginningOfSpeech() { wakeView.setText("听到声音了..."); }
        public void onRmsChanged(float rmsdB) { }
        public void onBufferReceived(byte[] buffer) { }
        public void onEndOfSpeech() { wakeView.setText("正在识别..."); }
        public void onError(int error) {
            listening = false;
            wakeView.setText("识别失败: " + error);
            log("识别错误码 " + error);
            if (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT) {
                speakNow("没听清，请再按一次");
            }
        }
        public void onResults(Bundle results) {
            listening = false;
            ArrayList<String> list = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            String text = (list != null && list.size() > 0) ? list.get(0) : "";
            transcriptView.setText("识别：" + text);
            log("识别结果: " + text);
            handleUtterance(text);
        }
        public void onPartialResults(Bundle partialResults) {
            ArrayList<String> list = partialResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
            if (list != null && list.size() > 0) {
                transcriptView.setText("识听中：" + list.get(0));
            }
        }
        public void onEvent(int eventType, Bundle params) { }
    }

    private void handleUtterance(String text) {
        String clean = text == null ? "" : text.replace("小度小度", "").replace("小度", "").trim();
        if (clean.length() > 0) reportRemote(clean, "speech");
        if (clean.length() == 0 || clean.contains("在吗") || clean.contains("你在哪")) {
            reportRemote("我在呢", "answer");
            speakNow("我在呢");
            answerView.setText("我在呢");
            return;
        }
        if (clean.contains("播放") || clean.contains("唱歌") || clean.contains("听歌") || clean.contains("音乐")) {
            playSong();
            speakNow("好的，给你播放一首短曲");
            answerView.setText("已触发短曲播放，声音走手机默认输出。");
            return;
        }
        if (clean.contains("声纹") && (clean.contains("录入") || clean.contains("注册"))) {
            recordVoiceprint(true);
            return;
        }
        String localAnswer = GuideKb.match(clean);
        if (localAnswer != null) {
            answerView.setText(localAnswer + "\n[本地导盲知识库 " + GuideKb.VERSION + " · " + GuideKb.size() + " 条]");
            log("本地导盲知识库命中: " + localAnswer);
            reportRemote(localAnswer, "answer");
            speakNow(localAnswer);
            return;
        }
        askHub(clean);
    }

    private void askHub(final String q) {
        answerView.setText("正在请求网关 / DeepSeek...");
        new Thread(new Runnable() {
            public void run() {
                try {
                    JSONObject body = new JSONObject();
                    body.put("q", q);
                    String resp = postJson(activeHub + "/api/chat", body.toString());
                    JSONObject o = new JSONObject(resp);
                    if (!o.optBoolean("ok", false)) {
                        throw new IOException(o.optString("error", "网关返回失败"));
                    }
                    final String answer = o.optString("answer", "没有回答");
                    ui.post(new Runnable() {
                        public void run() {
                            answerView.setText(answer);
                            log("助手回答: " + answer);
                        }
                    });
                    reportRemote(answer, "answer");
                    speakNow(answer);
                } catch (Exception e) {
                    final String msg = "网关不可达: " + e.getMessage();
                    ui.post(new Runnable() {
                        public void run() {
                            answerView.setText(msg);
                            log(msg);
                        }
                    });
                    speakNow("网关不可达，请检查手机和电脑是否在同一网络");
                }
            }
        }, "ask-hub").start();
    }

    /** 开启路线纠正轮询：从网关拉震动模式 + 纠正语音，偏离时震动并播报。 */
    private void startRouteCorrection() {
        if (routeThread != null && routeThread.isAlive()) return;
        routeThread = new Thread(new Runnable() {
            public void run() {
                // 先在网关启用一条默认过马路路线
                try {
                    postJson(activeHub + "/api/route/set",
                            "{\"preset\":\"crosswalk\",\"auto\":true}");
                } catch (Exception ignored) { }
                while (routeOn) {
                    try {
                        String body = getText(activeHub + "/api/route/vibrate", 1200, 1500);
                        JSONObject o = new JSONObject(body);
                        final JSONArray arr = o.optJSONArray("pattern");
                        final String speak = o.optString("speak", "");
                        if (arr != null && arr.length() > 0 && !speak.isEmpty()) {
                            // 播放震动
                            final long[] pat = new long[arr.length()];
                            for (int i = 0; i < arr.length(); i++) pat[i] = arr.optLong(i);
                            ui.post(new Runnable() {
                                public void run() {
                                    try {
                                        Vibrator vib = (Vibrator) getSystemService(VIBRATOR_SERVICE);
                                        if (vib != null && vib.hasVibrator()) {
                                            if (Build.VERSION.SDK_INT >= 26) {
                                                vib.vibrate(VibrationEffect.createWaveform(pat, -1));
                                            } else {
                                                vib.vibrate(pat, -1);
                                            }
                                        }
                                        log("路线纠正震动: " + pat.length + " 段");
                                    } catch (Exception e) {
                                        log("震动失败: " + e.getMessage());
                                    }
                                }
                            });
                            // 纠正语音去重，避免每轮重复播
                            if (!speak.equals(lastRouteSpeak)) {
                                lastRouteSpeak = speak;
                                speakNow(speak);
                                final String s2 = speak;
                                ui.post(new Runnable() {
                                    public void run() { log("路线纠正: " + s2); }
                                });
                            }
                        }
                    } catch (Exception e) {
                        // 静默重试
                    }
                    try { Thread.sleep(2500); } catch (InterruptedException ie) { break; }
                }
            }
        }, "route-correct");
        routeThread.start();
        log("路线纠正线程已启动");
    }

    private void speakNow(final String s) {
        ui.post(new Runnable() {
            public void run() {
                if (tts != null && ttsReady) {
                    tts.speak(s, TextToSpeech.QUEUE_FLUSH, null, "aoxia");
                } else if (tts != null) {
                    tts.speak(s, TextToSpeech.QUEUE_FLUSH, null, "aoxia");
                }
                log("播报: " + s);
            }
        });
        espSay(s);
    }

    /** 同时让眼镜端 /say 播报（ESP32-S3 的功放 [AMP] 故障时仍返回 ok 但听不到）。 */
    private void espSay(final String text) {
        final String t = text == null ? "" : text.trim();
        if (t.length() == 0) return;
        new Thread(new Runnable() {
            public void run() {
                try {
                    String u = activeHub + "/api/esp_say?text="
                            + URLEncoder.encode(t.length() > 120 ? t.substring(0, 120) : t, "UTF-8");
                    String r = getText(u, 1500, 12000);
                    log("ESP32 播报: " + (r.length() > 120 ? r.substring(0, 120) : r));
                } catch (Exception e) {
                    log("ESP32 播报失败: " + e.getMessage());
                }
            }
        }, "esp-say").start();
    }

    private void playSong() {
        try {
            if (player != null) {
                player.release();
                player = null;
            }
            File f = new File(getCacheDir(), "short_song.wav");
            if (!f.exists() || f.length() < 1000) {
                InputStream in = getAssets().open("short_song.wav");
                FileOutputStream out = new FileOutputStream(f);
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
                in.close();
                out.close();
            }
            player = MediaPlayer.create(this, Uri.fromFile(f));
            if (player != null) {
                player.setOnCompletionListener(new MediaPlayer.OnCompletionListener() {
                    public void onCompletion(MediaPlayer mp) {
                        mp.release();
                        if (player == mp) player = null;
                    }
                });
                player.start();
                log("短曲开始播放，时长约 7.7 秒");
            }
        } catch (Exception e) {
            log("播放短曲失败: " + e);
            speakNow("短曲播放失败");
        }
    }

    private void recordVoiceprint(final boolean enroll) {
        if (listening || recording) {
            toast("当前正在听或录音");
            return;
        }
        if (!hasAudioPermission()) {
            ensureAudioPermission();
            return;
        }
        final String name = speakerInput.getText().toString().trim().length() == 0
                ? "老师" : speakerInput.getText().toString().trim();
        recording = true;
        answerView.setText(enroll ? "录音 3 秒录入声纹..." : "录音 3 秒验证声纹...");
        log((enroll ? "开始录入声纹: " : "开始验证声纹: ") + name);
        new Thread(new Runnable() {
            public void run() {
                try {
                    File wav = recordWav(3);
                    String action = enroll ? "/api/voiceprint/enroll" : "/api/voiceprint/verify";
                    String url = activeHub + action + "?name=" + URLEncoder.encode(name, "UTF-8");
                    String resp = postBytes(url, readFile(wav), "audio/wav");
                    JSONObject o = new JSONObject(resp);
                    if (!o.optBoolean("ok", false)) {
                        throw new IOException(o.optString("error", "声纹服务失败"));
                    }
                    if (enroll) {
                        final String msg = "声纹录入成功，维度 " + o.optInt("dim", 0);
                        ui.post(new Runnable() {
                            public void run() {
                                answerView.setText(msg);
                                log(msg);
                            }
                        });
                        speakNow("声纹录入成功");
                    } else {
                        double score = o.optDouble("score", 0);
                        boolean matched = o.optBoolean("matched", false);
                        final String msg = "声纹相似度 " + String.format(Locale.US, "%.4f", score)
                                + (matched ? "，匹配" : "，不匹配");
                        ui.post(new Runnable() {
                            public void run() {
                                answerView.setText(msg);
                                log(msg);
                            }
                        });
                        speakNow(matched ? "声纹匹配" : "声纹不匹配");
                    }
                } catch (Exception e) {
                    final String msg = "声纹请求失败: " + e.getMessage();
                    ui.post(new Runnable() {
                        public void run() {
                            answerView.setText(msg);
                            log(msg);
                        }
                    });
                    speakNow("声纹请求失败");
                } finally {
                    recording = false;
                }
            }
        }, "voiceprint").start();
    }

    private File recordWav(int seconds) throws Exception {
        int sampleRate = 16000;
        int min = AudioRecord.getMinBufferSize(sampleRate,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        int bufSize = Math.max(min, sampleRate * 2);
        AudioRecord ar = new AudioRecord(MediaRecorder.AudioSource.MIC, sampleRate,
                AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bufSize);
        if (ar.getState() != AudioRecord.STATE_INITIALIZED) {
            ar.release();
            throw new IOException("AudioRecord 初始化失败");
        }
        AudioManager am = (AudioManager) getSystemService(AUDIO_SERVICE);
        boolean scoOn = false;
        if (btMic != null) {
            boolean okDev = false;
            try {
                okDev = ar.setPreferredDevice(btMic);
            } catch (Exception e) {
                log("指定蓝牙麦克风失败: " + e);
            }
            log("录音设备: " + micLabel + " (preferred=" + okDev + ")");
            if (btMic.getType() == AudioDeviceInfo.TYPE_BLUETOOTH_SCO) {
                try {
                    am.setBluetoothScoOn(true);
                    am.startBluetoothSco();
                    scoOn = true;
                    Thread.sleep(400);
                } catch (Exception e) {
                    log("SCO 启动失败: " + e);
                }
            }
        } else {
            log("录音设备: 手机麦克风");
        }
        ByteArrayOutputStream pcm = new ByteArrayOutputStream();
        byte[] buf = new byte[4096];
        long end = System.currentTimeMillis() + seconds * 1000L;
        try {
            ar.startRecording();
            while (System.currentTimeMillis() < end) {
                int n = ar.read(buf, 0, buf.length);
                if (n > 0) pcm.write(buf, 0, n);
            }
        } finally {
            try { ar.stop(); } catch (Exception ignored) { }
            ar.release();
            if (scoOn) {
                try {
                    am.stopBluetoothSco();
                    am.setBluetoothScoOn(false);
                } catch (Exception ignored) { }
            }
        }
        File f = new File(getCacheDir(), "voiceprint_" + System.currentTimeMillis() + ".wav");
        writeWav(f, pcm.toByteArray(), sampleRate);
        log("录音完成: " + f.getName() + " " + f.length() + " B");
        return f;
    }

    private void writeWav(File f, byte[] pcm, int sampleRate) throws IOException {
        DataOutputStream out = new DataOutputStream(new BufferedOutputStream(new FileOutputStream(f)));
        int byteRate = sampleRate * 2;
        out.writeBytes("RIFF");
        writeIntLE(out, 36 + pcm.length);
        out.writeBytes("WAVE");
        out.writeBytes("fmt ");
        writeIntLE(out, 16);
        writeShortLE(out, 1);
        writeShortLE(out, 1);
        writeIntLE(out, sampleRate);
        writeIntLE(out, byteRate);
        writeShortLE(out, 2);
        writeShortLE(out, 16);
        out.writeBytes("data");
        writeIntLE(out, pcm.length);
        out.write(pcm);
        out.flush();
        out.close();
    }

    private void writeIntLE(DataOutputStream out, int v) throws IOException {
        out.write(v & 0xff);
        out.write((v >>> 8) & 0xff);
        out.write((v >>> 16) & 0xff);
        out.write((v >>> 24) & 0xff);
    }

    private void writeShortLE(DataOutputStream out, int v) throws IOException {
        out.write(v & 0xff);
        out.write((v >>> 8) & 0xff);
    }

    private byte[] readFile(File f) throws IOException {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        InputStream in = new java.io.FileInputStream(f);
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
        return out.toByteArray();
    }

    private String getText(String url, int connectMs, int readMs) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setUseCaches(false);
        c.setConnectTimeout(connectMs);
        c.setReadTimeout(readMs);
        c.setRequestMethod("GET");
        c.setRequestProperty("Cache-Control", "no-cache");
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        String body = readString(in);
        c.disconnect();
        if (code >= 400) throw new IOException("HTTP " + code + " " + body);
        return body;
    }

    private String postJson(String url, String json) throws IOException {
        return postBytes(url, json.getBytes("UTF-8"), "application/json");
    }

    private String postBytes(String url, byte[] body, String contentType) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(4000);
        c.setReadTimeout(30000);
        c.setRequestMethod("POST");
        c.setDoOutput(true);
        c.setFixedLengthStreamingMode(body.length);
        c.setRequestProperty("Content-Type", contentType);
        c.setRequestProperty("Accept", "application/json");
        OutputStream out = c.getOutputStream();
        out.write(body);
        out.flush();
        out.close();
        int code = c.getResponseCode();
        InputStream in = code >= 400 ? c.getErrorStream() : c.getInputStream();
        String resp = readString(in);
        c.disconnect();
        if (code >= 400) throw new IOException("HTTP " + code + " " + resp);
        return resp;
    }

    private String readString(InputStream in) throws IOException {
        if (in == null) return "";
        BufferedReader r = new BufferedReader(new InputStreamReader(in, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = r.readLine()) != null) sb.append(line);
        r.close();
        return sb.toString();
    }

    private Bitmap fetchBitmap(String url) {
        HttpURLConnection c = null;
        try {
            c = (HttpURLConnection) new URL(url).openConnection();
            c.setUseCaches(false);
            c.setConnectTimeout(1800);
            c.setReadTimeout(3500);
            c.setRequestMethod("GET");
            c.setRequestProperty("Cache-Control", "no-cache");
            c.setRequestProperty("Pragma", "no-cache");
            if (c.getResponseCode() != 200) return null;
            byte[] data = readBytes(c.getInputStream());
            if (data == null || data.length < 100) return null;
            return BitmapFactory.decodeByteArray(data, 0, data.length);
        } catch (Exception e) {
            return null;
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private byte[] readBytes(InputStream in) throws IOException {
        if (in == null) return null;
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int n;
        while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
        in.close();
        return out.toByteArray();
    }

    /** 取最新帧优先走网关内存帧（无缓存），失败自动尝试 YOLO 帧 + 重新选路。 */
    private Bitmap fetchPreviewFrame() {
        String hub = activeHub;
        String[] paths = new String[]{"/api/frame/raw.jpg", "/api/frame/yolo.jpg"};
        for (String p : paths) {
            Bitmap b = fetchBitmap(hub + p + "?t=" + System.currentTimeMillis());
            if (b != null) return b;
        }
        return null;
    }

    private void startPreview() {
        if (previewThread != null) previewThread.interrupt();
        previewThread = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    final Bitmap b = fetchPreviewFrame();
                    if (b != null) {
                        previewFailCount = 0;
                        ui.post(new Runnable() {
                            public void run() { previewView.setImageBitmap(b); }
                        });
                    } else {
                        previewFailCount++;
                        if (previewFailCount >= 2) {
                            maybeReprobeHub();
                        }
                    }
                    try { Thread.sleep(900); } catch (InterruptedException e) { return; }
                }
            }
        }, "preview");
        previewThread.start();
    }

    @Override
    protected void onDestroy() {
        running = false;
        if (pollThread != null) pollThread.interrupt();
        if (previewThread != null) previewThread.interrupt();
        if (remoteThread != null) remoteThread.interrupt();
        if (speech != null) {
            try { speech.stopListening(); } catch (Exception ignored) { }
            speech.destroy();
            speech = null;
        }
        if (tts != null) {
            tts.stop();
            tts.shutdown();
        }
        if (player != null) {
            player.release();
            player = null;
        }
        super.onDestroy();
    }
}
