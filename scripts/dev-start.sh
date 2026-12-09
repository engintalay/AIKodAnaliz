#!/bin/bash
# İzole dev sunucusunu başlatır (arka planda).
# Kullanım: scripts/dev-start.sh <TODO-ID>
set -euo pipefail

TODO_ID="${1:-}"
if [ -z "$TODO_ID" ]; then
    echo "Kullanım: $0 <TODO-ID>"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKTREE_ROOT="${AIKOD_WORKTREE_ROOT:-$HOME/projects/AIKodAnaliz.worktrees}"
WT="$WORKTREE_ROOT/$TODO_ID"
LIVE_PORT="${AIKOD_LIVE_PORT:-5000}"

if [ ! -d "$WT" ]; then
    echo "HATA: Worktree yok: $WT"
    echo "Önce: scripts/dev-env.sh $TODO_ID <PORT>"
    exit 1
fi

if [ ! -f "$WT/.env" ]; then
    echo "HATA: $WT/.env yok. Önce dev-env.sh çalıştırın."
    exit 1
fi

PORT="$(grep -E '^FLASK_PORT=' "$WT/.env" | head -1 | cut -d= -f2 | tr -d '[:space:]')"
if [ -z "$PORT" ]; then
    echo "HATA: .env içinde FLASK_PORT bulunamadı."
    exit 1
fi

if [ "$PORT" = "$LIVE_PORT" ]; then
    echo "HATA: Dev portu canlı portla ($LIVE_PORT) aynı olamaz."
    exit 1
fi

mkdir -p "$WT/logs"

# Sadece dev portunu temizle; canlı porta asla dokunma.
fuser -k "$PORT/tcp" 2>/dev/null || true
sleep 1

cd "$WT/backend"
nohup "$WT/venv/bin/python" app.py > "$WT/logs/dev.log" 2>&1 &
PID=$!
echo "$PID" > "$WT/.dev.pid"

sleep 3
if kill -0 "$PID" 2>/dev/null; then
    echo "✅ Dev sunucu çalışıyor: http://localhost:$PORT"
    echo "   PID  : $PID"
    echo "   Log  : $WT/logs/dev.log"
    echo "   Durdur: scripts/dev-stop.sh $TODO_ID"
else
    echo "❌ Dev sunucu başlatılamadı. Log:"
    tail -30 "$WT/logs/dev.log" || true
    exit 1
fi
