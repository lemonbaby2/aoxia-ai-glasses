@echo off
chcp 65001 >nul
title 放行 AI 眼镜网关端口 19097（Tailscale 公网访问用）
echo ============================================
echo  放行 19097 入站 - 让手机经 Tailscale 访问网关
echo  当前账户: %USERNAME%
echo ============================================
echo.

net session >nul 2>&1
if %errorlevel% neq 0 (
  echo [需要管理员] 请右键本文件 - 以管理员身份运行
  echo.
  pause
  exit /b 1
)

echo [1/3] 删除旧规则（若存在）
netsh advfirewall firewall delete rule name="Aoxia Glasses Hub 19097" >nul 2>&1

echo [2/3] 添加 19097 TCP 入站放行规则
netsh advfirewall firewall add rule name="Aoxia Glasses Hub 19097" dir=in action=allow protocol=TCP localport=19097 profile=any
if %errorlevel% neq 0 (
  echo [错误] 规则添加失败
  pause
  exit /b 1
)

echo [3/3] 验证规则
netsh advfirewall firewall show rule name="Aoxia Glasses Hub 19097" | findstr /i "启用 Enabled 操作 Action 本地端口 LocalPort"

echo.
echo 完成。现在手机可用 Tailscale 地址访问：
echo   http://100.90.136.43:19097/guide.html
echo.
pause
