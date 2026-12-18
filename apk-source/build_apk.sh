#!/usr/bin/env bash
# 构建鳌虾眼镜助手 APK（无 Gradle，aapt2 + javac + d8 + apksigner）
# 用法: bash build_apk.sh 7
set -e

V=${1:-7}
ROOT=E:/ai-glasses-apk
SDK=$ROOT/toolchain/android-sdk
BT=$SDK/build-tools/34.0.0
AJ=$SDK/platforms/android-34/android.jar
JDK=$ROOT/toolchain/jdk-17.0.21.1+2/bin
OUT=$ROOT/build

rm -rf "$OUT/res$V" "$OUT/gen$V" "$OUT/classes$V" "$OUT/dex$V"
mkdir -p "$OUT/res$V" "$OUT/gen$V" "$OUT/classes$V" "$OUT/dex$V"

echo "[1/6] aapt2 compile"
"$BT/aapt2.exe" compile --dir "$ROOT/app/res" -o "$OUT/res$V/res.zip"

echo "[2/6] aapt2 link"
"$BT/aapt2.exe" link -o "$OUT/unsigned$V.apk" -I "$AJ" \
  --manifest "$ROOT/app/AndroidManifest.xml" -R "$OUT/res$V/res.zip" \
  --java "$OUT/gen$V" -A "$ROOT/app/assets" \
  --min-sdk-version 23 --target-sdk-version 34 --auto-add-overlay

echo "[3/6] javac"
"$JDK/javac.exe" -encoding UTF-8 -source 8 -target 8 -J-Xmx256m \
  -bootclasspath "$AJ" -d "$OUT/classes$V" \
  "$OUT/gen$V/com/aoxia/glasses/R.java" \
  "$ROOT/app/src/com/aoxia/glasses/"*.java

echo "[4/6] d8"
"$JDK/java.exe" -Xmx192m -XX:+UseSerialGC -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 \
  --min-api 23 --lib "$AJ" --output "$OUT/dex$V" \
  $(find "$OUT/classes$V" -name '*.class')

echo "[5/6] 合并 dex + zipalign"
cp "$OUT/unsigned$V.apk" "$OUT/withdex$V.apk"
(cd "$OUT/dex$V" && "$JDK/jar.exe" uf "$OUT/withdex$V.apk" classes.dex)
"$BT/zipalign.exe" -f -p 4 "$OUT/withdex$V.apk" "$OUT/aligned$V.apk"

echo "[6/6] 签名"
"$JDK/java.exe" -Xmx128m -XX:+UseSerialGC -jar "$BT/lib/apksigner.jar" sign \
  --ks "$OUT/keystore/aoxia.jks" --ks-pass pass:aoxia123 --ks-key-alias aoxia \
  --out "$OUT/aoxia-glasses-v$V.apk" "$OUT/aligned$V.apk"
"$JDK/java.exe" -Xmx128m -jar "$BT/lib/apksigner.jar" verify --print-certs \
  "$OUT/aoxia-glasses-v$V.apk"

echo "[OK] $OUT/aoxia-glasses-v$V.apk"
"$BT/aapt2.exe" dump badging "$OUT/aoxia-glasses-v$V.apk" | head -4
ls -l "$OUT/aoxia-glasses-v$V.apk"
