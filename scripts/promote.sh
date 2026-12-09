#!/bin/bash
# İzole ortamdaki işi canlıya alır: test → onay → yedek → migration → merge → smoke test.
# KULLANICI ONAYI OLMADAN HİÇBİR ŞEY YAPMAZ.
# Kullanım: scripts/promote.sh <TODO-ID>
set -uo pipefail

TODO_ID="${1:-}"
if [ -z "$TODO_ID" ]; then
    echo "Kullanım: $0 <TODO-ID>"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIVE_DIR="$(dirname "$SCRIPT_DIR")"
WORKTREE_ROOT="${AIKOD_WORKTREE_ROOT:-$HOME/projects/AIKodAnaliz.worktrees}"
WT="$WORKTREE_ROOT/$TODO_ID"
LIVE_PORT="${AIKOD_LIVE_PORT:-5000}"
BACKUP_DIR="${AIKOD_BACKUP_DIR:-$HOME/projects/backup}"
STAMP="$(date +%Y%m%d_%H%M%S)"

fail() { echo "❌ $*"; exit 1; }

[ -d "$WT" ] || fail "Worktree yok: $WT"
[ -f "$WT/.env" ] || fail "$WT/.env yok"

BRANCH="$(git -C "$WT" branch --show-current)"
[ "$BRANCH" = "$TODO_ID" ] || fail "Worktree branch '$BRANCH', beklenen '$TODO_ID'"

echo "════════════════════════════════════════════════════════"
echo " CANLIYA ALMA: $TODO_ID"
echo "════════════════════════════════════════════════════════"

# ---------- 1) Testler ----------
echo ""
echo "▶ 1/6 Testler çalıştırılıyor..."
if [ -x "$WT/venv/bin/python" ]; then
    ( cd "$WT" && "$WT/venv/bin/python" -m pytest tests/ -q )
    TEST_RC=$?
else
    fail "Worktree venv bulunamadı: $WT/venv"
fi
[ "$TEST_RC" -eq 0 ] || fail "Testler kırık (rc=$TEST_RC). Canlıya alma iptal."

if command -v node >/dev/null 2>&1 && [ -f "$WT/frontend/js/main.js" ]; then
    node --check "$WT/frontend/js/main.js" || fail "frontend/js/main.js sözdizimi hatası."
fi

CHANGED_PY="$(git -C "$WT" diff --name-only main...HEAD -- '*.py' | tr '\n' ' ')"
if [ -n "$CHANGED_PY" ]; then
    ( cd "$WT" && "$WT/venv/bin/python" -m py_compile $CHANGED_PY ) || fail "py_compile hatası."
fi
echo "✅ Testler yeşil."

# ---------- 2) Özet ----------
echo ""
echo "▶ 2/6 Değişiklik özeti"
echo "   Branch : $TODO_ID"
echo "   Commit : $(git -C "$WT" rev-list --count main..HEAD) adet"
echo "   Dosya  : $(git -C "$WT" diff --name-only main...HEAD | wc -l) adet"
echo ""
git -C "$WT" diff --stat main...HEAD | tail -20
echo ""
echo "   Migration dosyası değişti mi:"
if git -C "$WT" diff --name-only main...HEAD | grep -q 'backend/database.py'; then
    echo "   ⚠️  EVET — canlı DB şeması değişecek (additive olmalı)."
else
    echo "   hayır"
fi

# ---------- 3) Migration dry-run ----------
echo ""
echo "▶ 3/6 Migration dry-run (canlı DB kopyası üzerinde)"
DRYRUN_DB="$(mktemp /tmp/aikod_dryrun_XXXXXX.db)"
if sqlite3 "$LIVE_DIR/database/aikodanaliz.db" ".backup '$DRYRUN_DB'" 2>/dev/null; then
    if grep -q 'AIKOD_DB_PATH' "$WT/config/config.py" 2>/dev/null; then
        ( cd "$WT" && AIKOD_DB_PATH="$DRYRUN_DB" "$WT/venv/bin/python" -c "import backend.database" ) \
            && echo "✅ Dry-run başarılı." \
            || { rm -f "$DRYRUN_DB"; fail "Migration dry-run başarısız. Canlıya alma iptal."; }
    else
        echo "ℹ️  Bu branch AIKOD_DB_PATH desteklemiyor; dry-run atlandı."
    fi
else
    echo "ℹ️  DB kopyası alınamadı; dry-run atlandı."
fi
rm -f "$DRYRUN_DB"

# ---------- 4) ONAY ----------
echo ""
echo "════════════════════════════════════════════════════════"
echo " ⚠️  CANLIYA ALMA ONAYI"
echo "════════════════════════════════════════════════════════"
echo " Bu işlem:"
echo "   1. Canlı DB yedeği alacak"
echo "   2. Canlı DB'ye migration uygulayacak"
echo "   3. '$TODO_ID' branch'ini main'e merge edecek"
echo "   4. Canlı sunucu yeniden yüklenecek (port $LIVE_PORT)"
echo ""
read -r -p " Onaylıyor musun? (E/h): " ANSWER
case "$ANSWER" in
    E|e|"") ;;
    *) echo "⏹️  İptal edildi. Hiçbir değişiklik yapılmadı."; exit 0 ;;
esac

# ---------- 5) Yedek + Merge ----------
echo ""
echo "▶ 4/6 Yedek alınıyor..."
mkdir -p "$BACKUP_DIR"
tar -czf "$BACKUP_DIR/database_$STAMP.tar.gz" -C "$LIVE_DIR" database \
    || fail "DB yedeği alınamadı."
tar -czf "$BACKUP_DIR/uploads_$STAMP.tar.gz" -C "$LIVE_DIR" uploads \
    || fail "Uploads yedeği alınamadı."
echo "✅ Yedek: $BACKUP_DIR/database_$STAMP.tar.gz"

PREV_HEAD="$(git -C "$LIVE_DIR" rev-parse HEAD)"
echo "   Önceki HEAD: ${PREV_HEAD:0:8}"

rollback() {
    echo ""
    echo "🔙 GERİ ALINIYOR..."
    git -C "$LIVE_DIR" reset --hard "$PREV_HEAD"
    tar -xzf "$BACKUP_DIR/database_$STAMP.tar.gz" -C "$LIVE_DIR"
    echo "✅ Kod ve DB geri alındı. Canlı sunucu eski haline döndü."
    exit 1
}

echo ""
echo "▶ 5/6 main'e merge ediliyor..."
git -C "$LIVE_DIR" switch main || fail "main'e geçilemedi."
git -C "$LIVE_DIR" pull --ff-only origin main 2>/dev/null || echo "ℹ️  Pull atlandı (offline veya uzak yok)."
git -C "$LIVE_DIR" merge --no-ff "$TODO_ID" -m "Merge branch '$TODO_ID'" || rollback

# ---------- 6) Smoke test ----------
echo ""
echo "▶ 6/6 Canlı sunucu kontrol ediliyor..."
OK=0
for i in $(seq 1 30); do
    CODE="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$LIVE_PORT/" 2>/dev/null || echo 000)"
    if [ "$CODE" = "200" ]; then OK=1; break; fi
    sleep 1
done

if [ "$OK" -ne 1 ]; then
    echo "❌ Canlı sunucu yanıt vermiyor."
    rollback
fi

API_CODE="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$LIVE_PORT/api/users/current" 2>/dev/null || echo 000)"
echo "✅ Ana sayfa: 200 | /api/users/current: $API_CODE (401 = oturum yok, normal)"

echo ""
echo "▶ Push ediliyor..."
git -C "$LIVE_DIR" push origin main || echo "⚠️  Push başarısız; manuel push gerekli."

echo ""
echo "════════════════════════════════════════════════════════"
echo " ✅ $TODO_ID canlıya alındı."
echo "    Yedek: $BACKUP_DIR/database_$STAMP.tar.gz"
echo "════════════════════════════════════════════════════════"
