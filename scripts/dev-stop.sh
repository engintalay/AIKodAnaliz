#!/bin/bash
# İzole dev sunucusunu durdurur. Canlı porta (5000) dokunmaz.
# Kullanım: scripts/dev-stop.sh <TODO-ID>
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
    exit 1
fi

PORT="$(grep -E '^FLASK_PORT=' "$WT/.env" 2>/dev/null | head -1 | cut -d= -f2 | tr -d '[:space:]')"
if [ -z "$PORT" ]; then
    echo "HATA: .env içinde FLASK_PORT bulunamadı."
    exit 1
fi

if [ "$PORT" = "$LIVE_PORT" ]; then
    echo "HATA: $PORT canlı port. Dev sunucu durdurma iptal edildi."
    exit 1
fi

if fuser -k "$PORT/tcp" 2>/dev/null; then
    echo "🛑 Dev sunucu durduruldu (port $PORT)."
else
    echo "ℹ️  Port $PORT üzerinde çalışan süreç yok."
fi

rm -f "$WT/.dev.pid"
