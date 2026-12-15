@echo off
chcp 65001 >nul
title 鳌虾 AI 眼镜 - 公网访问启动器
echo ============================================================
echo   鳌虾 AI 眼镜 - 公网访问启动器
echo ============================================================
echo.
echo 前置：本机网关 19097 已启动（双击 AoxiaGlasses.exe）
echo.

set "CF=E:\ai-glasses-public\cloudflared.exe"
set "TS=D:\Tailscale\tailscale.exe"

rem 隧道已在运行时不重复启动（避免 Cloudflare 429 限流）
tasklist /FI "IMAGENAME eq cloudflared.exe" 2>nul | find /i "cloudflared.exe" >nul
if %errorlevel%==0 (
  echo [跳过] cloudflared 已在运行。公网地址见 E:\ai-glasses-public\tunnel.log
  echo.
  findstr /R "https://.*trycloudflare.com" "E:\ai-glasses-public\tunnel.log" 2>nul
  goto :tailscale
)

echo [方案1] cloudflared quick tunnel（无需账号，随机域名）
if exist "%CF%" (
  echo 启动中，15 秒后读取公网地址...
  start "aoxia-tunnel" /MIN "%CF%" tunnel --no-autoupdate --protocol http2 --edge-ip-version 4 --url http://127.0.0.1:19097
  timeout /t 18 >nul
  echo.
  echo ====== 公网入口（复制给手机/异地）======
  for /f "tokens=*" %%L in ('findstr /R "https://.*trycloudflare.com" "E:\ai-glasses-public\tunnel.log" 2^>nul') do echo %%L
  echo 例：https://xxxx.trycloudflare.com/guide.html?poll=1
  echo     https://xxxx.trycloudflare.com/remote.html
) else (
  echo [跳过] 未找到 %CF%
)

:tailscale
echo.
echo [方案2] Tailscale Funnel（固定域名，需 tailnet 后台允许 HTTPS）
echo 当前状态：
"%TS%" funnel status 2>nul
echo 手动启用：
echo   "%TS%" funnel 19097
echo 成功后：https://desktop-vtl78jc.tail83f79e.ts.net/remote.html

echo.
echo ============================================================
echo 注意：quick tunnel 域名每次启动会变；429 表示短时间内开太多次，
echo       等 1-2 分钟再运行本脚本即可。公网无鉴权，建议设 REMOTE_TOKEN。
echo ============================================================
pause
