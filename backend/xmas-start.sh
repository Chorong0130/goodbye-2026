#!/usr/bin/env bash
# 우리들의 크리스마스 트리 — 프로세스 보장 스크립트 (sudo 불필요)
#  1) xmas_server.py  (127.0.0.1:8788) 이 없으면 띄운다
#  2) 이 포트(8788) 전용 cloudflared quick tunnel 이 없으면 띄운다
# crontab(@reboot + 매분 가드)에서 호출된다.
set -u

ROOT="/home/pi/pickle-home-server"
cd "$ROOT" || exit 1
mkdir -p "$ROOT/data" "$ROOT/xmas"

if ! pgrep -f "[p]ython3 -u xmas_server.py" >/dev/null 2>&1; then
    setsid nohup /usr/bin/python3 -u xmas_server.py >> "$ROOT/xmas-server.log" 2>&1 < /dev/null &
fi

if ! pgrep -f "[c]loudflared tunnel --url http://127.0.0.1:8788" >/dev/null 2>&1; then
    setsid nohup /usr/local/bin/cloudflared tunnel --url http://127.0.0.1:8788 \
        --logfile "$ROOT/xmas-tunnel.log" --loglevel info --metrics 127.0.0.1:20242 \
        >> "$ROOT/xmas-cloudflared.log" 2>&1 < /dev/null &
fi
