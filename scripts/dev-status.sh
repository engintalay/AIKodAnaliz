#!/bin/bash
# Canlı ve tüm izole dev ortamlarının durumunu gösterir.
# Kullanım: scripts/dev-status.sh
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(dirname "$SCRIPT_DIR")"
WORKTREE_ROOT="${AIKOD_WORKTREE_ROOT:-$HOME/projects/AIKodAnaliz.worktrees}"
LIVE_PORT="${AIKOD_LIVE_PORT:-5000}"

port_state() {
    local port="$1"
    if ss -ltn 2>/dev/null | grep -q ":$port "; then
        echo "ÇALIŞIYOR"
    else
        echo "kapalı"
    fi
}

echo "=== CANLI ==="
printf "  %-10s %-12s %s\n" "PORT" "DURUM" "DİZİN"
printf "  %-10s %-12s %s\n" "$LIVE_PORT" "$(port_state "$LIVE_PORT")" "$LIVE_DIR"
echo "  Branch: $(git -C "$LIVE_DIR" branch --show-current 2>/dev/null || echo '?')"

echo ""
echo "=== DEV ORTAMLARI ==="
if [ ! -d "$WORKTREE_ROOT" ]; then
    echo "  (yok)"
    exit 0
fi

printf "  %-14s %-8s %-12s %-10s %s\n" "TODO" "PORT" "DURUM" "BRANCH" "DB"
found=0
for WT in "$WORKTREE_ROOT"/*/; do
    [ -d "$WT" ] || continue
    [ -f "$WT/.env" ] || continue
    found=1
    TODO_ID="$(basename "$WT")"
    PORT="$(grep -E '^FLASK_PORT=' "$WT/.env" | head -1 | cut -d= -f2 | tr -d '[:space:]')"
    BRANCH="$(git -C "$WT" branch --show-current 2>/dev/null || echo '?')"
    if [ -f "$WT/database/aikodanaliz.db" ]; then
        DB="var ($(du -h "$WT/database/aikodanaliz.db" | cut -f1))"
    else
        DB="yok"
    fi
    printf "  %-14s %-8s %-12s %-10s %s\n" "$TODO_ID" "$PORT" "$(port_state "$PORT")" "$BRANCH" "$DB"
done

if [ "$found" = "0" ]; then
    echo "  (yok)"
fi
