#!/usr/bin/env bash
# xmas 전용 터널의 공개 주소를 찾아 xmas-tunnel-url.txt 에 저장하고 표준출력으로 보여 준다.
set -u

ROOT="/home/pi/pickle-home-server"
host=""

for _ in $(seq 1 15); do
    host="$(curl -sS -m 3 http://127.0.0.1:20242/quicktunnel 2>/dev/null \
        | sed -n 's/.*"hostname"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
    [ -n "$host" ] && break
    sleep 2
done

if [ -z "$host" ] && [ -f "$ROOT/xmas-tunnel.log" ]; then
    host="$(grep -oE '[a-z0-9-]+\.trycloudflare\.com' "$ROOT/xmas-tunnel.log" 2>/dev/null | tail -n 1)"
fi

if [ -n "$host" ]; then
    echo "https://$host" > "$ROOT/xmas-tunnel-url.txt"
    echo "https://$host"
else
    exit 1
fi
