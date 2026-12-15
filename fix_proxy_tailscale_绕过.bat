@echo off
chcp 65001 >nul
echo ============================================
echo  iKuuu 代理绕过 Tailscale 100.* 段 - 修复
echo ============================================
echo.
echo 当前代理绕过列表:
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyOverride 2>nul
echo.
echo 正在加入 100.* (Tailscale 网段) ...
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyOverride /t REG_SZ /d "*zhihu.com;*zhimg.com;*jd.com;100ime-iat-api.xfyun.cn;*360buyimg.com;localhost;*.local;127.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.2*;172.30.*;172.31.*;192.168.*;100.*" /f
if errorlevel 1 (
  echo [失败] 注册表写入失败
) else (
  echo [成功] 100.* 已加入绕过列表
)
echo.
echo 修改后列表:
reg query "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyOverride 2>nul
echo.
echo ============================================
echo  重要: 必须完全关闭 Chrome 再重新打开才生效
echo  因为 Chrome 会缓存代理配置
echo ============================================
echo.
echo 验证地址: http://100.90.136.43:19097/remote.html
echo           http://100.90.136.43:19097/guide.html?poll=1
echo.
pause
