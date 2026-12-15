#!/usr/bin/env bash
# AI 眼镜后端服务守护（DGX old / spark-a8d2）
# 只管理这四个端口，不碰 CVAT / Ollama / 任何生产容器。
# 用法:
#   bash dgx_aoxia_services.sh start     # 启动缺失服务（已运行则跳过）
#   bash dgx_aoxia_services.sh status    # 查看状态
#   bash dgx_aoxia_services.sh stop      # 只停这四个服务
#   bash dgx_aoxia_services.sh watch     # 前台守护：每 30s 检查并拉起

set -u
PY=/home/nvidia/vision3d-env/bin/python
VLM_PY=/home/nvidia/ai-server/venvs/vlm/bin/python

services="
yolo|8899|/home/nvidia/vision3d-work|yolo_service.py|$PY|-u
guidevlm|18001|/home/nvidia/ai-server/tools/vlm|guide_vlm_service.py|$VLM_PY|-u
asr|8911|/home/nvidia/voiceprint-models|asr_service.py|$PY|-u
voiceprint|8910|/home/nvidia/voiceprint-models|voiceprint_service.py|$PY|-u
"

alive() { curl -sS --max-time 3 -o /dev/null "http://127.0.0.1:$1/health"; }

status_one() {
  local name="$1" port="$2"
  if alive "$port"; then
    printf '%-12s port=%-6s ONLINE  ' "$name" "$port"
    curl -sS --max-time 3 "http://127.0.0.1:$port/health" | head -c 130
    echo
  else
    printf '%-12s port=%-6s OFFLINE\n' "$name" "$port"
  fi
}

status_all() {
  echo "== DGX AI-Glasses 后端服务 =="
  echo "$services" | while IFS='|' read -r name port cwd script py flag; do
    [ -z "$name" ] && continue
    status_one "$name" "$port"
  done
}

start_one() {
  local name="$1" port="$2" cwd="$3" script="$4" py="$5" flag="$6"
  if alive "$port"; then
    echo "[$name] already online, skip"
    return 0
  fi
  if [ ! -f "$cwd/$script" ]; then
    echo "[$name] MISSING $cwd/$script"
    return 1
  fi
  # 同名 screen 若残留（进程死了 shell 还在），先清掉
  screen -S "$name" -X quit >/dev/null 2>&1 || true
  (cd "$cwd" && screen -dmS "$name" "$py" $flag "$script")
  for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
    sleep 2
    if alive "$port"; then
      echo "[$name] started on $port (screen=$name)"
      return 0
    fi
  done
  echo "[$name] FAILED to start on $port"
  return 1
}

start_all() {
  echo "$services" | while IFS='|' read -r name port cwd script py flag; do
    [ -z "$name" ] && continue
    start_one "$name" "$port" "$cwd" "$script" "$py" "$flag"
  done
  echo
  status_all
}

stop_all() {
  echo "$services" | while IFS='|' read -r name port cwd script py flag; do
    [ -z "$name" ] && continue
    echo "[$name] stop screen"
    screen -S "$name" -X quit >/dev/null 2>&1 || true
  done
}

watch() {
  echo "[WATCH] AI-Glasses 后端守护启动，每 30s 检查一次"
  while true; do
    echo "$services" | while IFS='|' read -r name port cwd script py flag; do
      [ -z "$name" ] && continue
      if ! alive "$port"; then
        echo "[$(date '+%F %T')] $name down, restarting..."
        start_one "$name" "$port" "$cwd" "$script" "$py" "$flag"
      fi
    done
    sleep 30
  done
}

case "${1:-status}" in
  start)  start_all ;;
  status) status_all ;;
  stop)   stop_all ;;
  watch)  watch ;;
  *) echo "Usage: $0 {start|status|stop|watch}"; exit 2 ;;
esac
