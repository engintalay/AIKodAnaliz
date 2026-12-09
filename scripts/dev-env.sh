#!/bin/bash
# İzole geliştirme ortamı hazırlar.
# Kullanım: scripts/dev-env.sh <TODO-ID> <PORT>
# Örnek:    scripts/dev-env.sh GELIS39 5001
#
# Canlı dizine (main worktree) ve canlı DB'ye DOKUNMAZ.
set -euo pipefail

TODO_ID="${1:-}"
PORT="${2:-}"

if [ -z "$TODO_ID" ] || [ -z "$PORT" ]; then
    echo "Kullanım: $0 <TODO-ID> <PORT>"
    echo "Örnek:    $0 GELIS39 5001"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(dirname "$SCRIPT_DIR")"
WORKTREE_ROOT="${AIKOD_WORKTREE_ROOT:-$HOME/projects/AIKodAnaliz.worktrees}"
WT="$WORKTREE_ROOT/$TODO_ID"
LIVE_PORT="${AIKOD_LIVE_PORT:-5000}"

if [ "$PORT" = "$LIVE_PORT" ]; then
    echo "HATA: $PORT canlı porta ait. Dev için farklı bir port seçin (örn. 5001)."
    exit 1
fi

if ss -ltn 2>/dev/null | grep -q ":$PORT "; then
    echo "HATA: $PORT portu zaten kullanımda."
    exit 1
fi

mkdir -p "$WORKTREE_ROOT"

# 1) Worktree
if [ -d "$WT" ]; then
    echo "ℹ️  Worktree zaten var: $WT"
else
    if git -C "$LIVE_DIR" show-ref --verify --quiet "refs/heads/$TODO_ID"; then
        echo "📂 Mevcut branch ile worktree açılıyor: $TODO_ID"
        git -C "$LIVE_DIR" worktree add "$WT" "$TODO_ID"
    else
        echo "📂 Yeni branch ile worktree açılıyor: $TODO_ID (main'den)"
        git -C "$LIVE_DIR" worktree add "$WT" -b "$TODO_ID" main
    fi
fi

# 2) Ayrı venv
if [ ! -x "$WT/venv/bin/python" ]; then
    echo "🐍 Ayrı venv oluşturuluyor..."
    python3 -m venv "$WT/venv"
    "$WT/venv/bin/pip" install -q --upgrade pip
    echo "📥 Bağımlılıklar kuruluyor (bu birkaç dakika sürebilir)..."
    "$WT/venv/bin/pip" install -q -r "$WT/requirements.txt"
else
    echo "ℹ️  Venv zaten var."
fi

# 3) DB kopyası (tutarlı anlık görüntü)
mkdir -p "$WT/database"
if [ ! -f "$WT/database/aikodanaliz.db" ]; then
    echo "🗄️  Canlı DB kopyalanıyor (sqlite backup)..."
    if command -v sqlite3 >/dev/null 2>&1; then
        sqlite3 "$LIVE_DIR/database/aikodanaliz.db" ".backup '$WT/database/aikodanaliz.db'"
    else
        cp "$LIVE_DIR/database/aikodanaliz.db" "$WT/database/aikodanaliz.db"
    fi
else
    echo "ℹ️  Dev DB zaten var."
fi

# 4) Uploads kopyası (.gitkeep nedeniyle marker dosyası kullanılır)
mkdir -p "$WT/uploads"
if [ ! -f "$WT/uploads/.dev_uploads_copied" ]; then
    echo "📁 Uploads kopyalanıyor..."
    rsync -a "$LIVE_DIR/uploads/" "$WT/uploads/"
    touch "$WT/uploads/.dev_uploads_copied"
else
    echo "ℹ️  Dev uploads zaten kopyalanmış."
fi

# 5) Ayrı .env (farklı SECRET_KEY)
if [ ! -f "$WT/.env" ]; then
    SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    cat > "$WT/.env" <<EOF
FLASK_HOST=0.0.0.0
FLASK_PORT=$PORT
FLASK_DEBUG=true
SECRET_KEY=$SECRET
EOF
    echo "🔐 Dev .env oluşturuldu (port $PORT, ayrı SECRET_KEY)."
else
    echo "ℹ️  Dev .env zaten var."
fi

echo ""
echo "✅ İzole ortam hazır: $WT"
echo "   Branch : $(git -C "$WT" branch --show-current)"
echo "   Port   : $PORT"
echo "   DB     : $WT/database/aikodanaliz.db"
echo "   Başlat : scripts/dev-start.sh $TODO_ID"
echo "   Canlı  : http://localhost:$LIVE_PORT (etkilenmedi)"
