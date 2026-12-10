"""GELIS41: Kimlik doğrulama yardımcı uçları.

- Parola sıfırlama (talep + onay) — link Mattermost DM ile gönderilir.
- Oturum listeleme / iptal.
- Self-registration (anahtar korumalı).
"""
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify, session

from config.config import (
    APP_BASE_URL, SELF_REGISTRATION_KEY, PASSWORD_RESET_TTL_MINUTES,
)
from backend.database import db
from backend.permission_manager import login_required, get_user_from_session
from backend.password_utils import hash_password
from backend.logger import log_audit

bp = Blueprint('auth', __name__, url_prefix='/api/auth')


def _now():
    return datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S')


def _find_user(identifier):
    """Kullanıcıyı username veya email ile bulur."""
    if not identifier:
        return None
    rows = db.execute_query(
        'SELECT id, username, email, is_active FROM users WHERE username = ? OR email = ?',
        [identifier, identifier]
    )
    return dict(rows[0]) if rows else None


# ---------------------------------------------------------------------------
# Parola sıfırlama
# ---------------------------------------------------------------------------
@bp.route('/password-reset/request', methods=['POST'])
def password_reset_request():
    """Parola sıfırlama talebi. Kullanıcı yoksa da aynı yanıt döner (enumeration önlemi)."""
    data = request.json or {}
    identifier = (data.get('identifier') or data.get('email') or data.get('username') or '').strip()
    if not identifier:
        return jsonify({'error': 'identifier zorunlu'}), 400

    user = _find_user(identifier)
    generic = {'message': 'Eğer hesap varsa sıfırlama bağlantısı gönderildi'}
    if not user or not user.get('is_active'):
        return jsonify(generic), 200

    token = secrets.token_urlsafe(32)
    expires_at = (datetime.utcnow() + timedelta(minutes=PASSWORD_RESET_TTL_MINUTES)).strftime('%Y-%m-%d %H:%M:%S')
    db.execute_insert(
        'INSERT INTO password_resets (user_id, token, expires_at) VALUES (?, ?, ?)',
        (user['id'], token, expires_at)
    )

    reset_link = f"{APP_BASE_URL}/reset-password?token={token}"
    sent = False
    detail = 'Mattermost yapılandırılmamış'
    email = user.get('email')
    from backend.notifications import mattermost
    if email and mattermost.is_enabled():
        msg = (
            f"AIKodAnaliz parola sıfırlama talebi.\n"
            f"Bağlantı: {reset_link}\nSon geçerlilik: {expires_at}"
        )
        sent, detail = mattermost.send_dm(email, msg)

    log_audit(user, 'password_reset_request', resource_type='user', resource_id=user['id'], request=request)
    # Yapılandırma yoksa linki yanıtta döndür (geliştirme/manuel iletim için).
    resp = dict(generic)
    resp['mattermost_sent'] = sent
    resp['mattermost_detail'] = detail
    if not sent:
        resp['reset_link'] = reset_link
    return jsonify(resp), 200


@bp.route('/password-reset/confirm', methods=['POST'])
def password_reset_confirm():
    """Token ile parola sıfırlama."""
    data = request.json or {}
    token = (data.get('token') or '').strip()
    new_password = data.get('new_password') or ''
    if not token or not new_password:
        return jsonify({'error': 'token ve new_password zorunlu'}), 400
    if len(new_password) < 4:
        return jsonify({'error': 'Parola en az 4 karakter olmalı'}), 400

    rows = db.execute_query('SELECT * FROM password_resets WHERE token = ?', [token])
    if not rows:
        return jsonify({'error': 'Geçersiz token'}), 404
    reset = dict(rows[0])
    if reset.get('used_at'):
        return jsonify({'error': 'Token zaten kullanılmış'}), 409
    if reset.get('expires_at') and reset['expires_at'] < _now():
        return jsonify({'error': 'Token süresi dolmuş'}), 410

    db.execute_update('UPDATE users SET password = ? WHERE id = ?', [hash_password(new_password), reset['user_id']])
    db.execute_update('UPDATE password_resets SET used_at = CURRENT_TIMESTAMP WHERE id = ?', [reset['id']])
    # Güvenlik: kullanıcının tüm oturumlarını iptal et
    db.execute_update(
        'UPDATE user_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE user_id = ? AND revoked_at IS NULL',
        [reset['user_id']]
    )
    log_audit({'id': reset['user_id'], 'username': 'reset'}, 'password_reset_confirm',
              resource_type='user', resource_id=reset['user_id'], request=request)
    return jsonify({'message': 'Parola güncellendi'}), 200


# ---------------------------------------------------------------------------
# Oturumlar
# ---------------------------------------------------------------------------
@bp.route('/sessions', methods=['GET'])
@login_required
def list_sessions():
    user = get_user_from_session()
    rows = db.execute_query(
        '''SELECT id, ip_address, user_agent, created_at, last_seen, revoked_at
           FROM user_sessions WHERE user_id = ? ORDER BY created_at DESC''',
        [user['id']]
    )
    current = session.get('session_token')
    result = []
    for r in rows:
        d = dict(r)
        d['is_current'] = (d.get('id') == session.get('session_id'))
        result.append(d)
    return jsonify(result), 200


@bp.route('/sessions/<int:session_id>', methods=['DELETE'])
@login_required
def revoke_session(session_id):
    user = get_user_from_session()
    rows = db.execute_query(
        'SELECT id FROM user_sessions WHERE id = ? AND user_id = ?', [session_id, user['id']]
    )
    if not rows:
        return jsonify({'error': 'Oturum bulunamadı'}), 404
    db.execute_update(
        'UPDATE user_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE id = ?', [session_id]
    )
    log_audit(user, 'session_revoke', resource_type='user_session', resource_id=session_id, request=request)
    return jsonify({'message': 'Oturum iptal edildi'}), 200


# ---------------------------------------------------------------------------
# Self-registration
# ---------------------------------------------------------------------------
@bp.route('/register', methods=['POST'])
def self_register():
    """Anahtar korumalı self-registration. SELF_REGISTRATION_KEY boşsa kapalı."""
    if not SELF_REGISTRATION_KEY:
        return jsonify({'error': 'Self-registration kapalı'}), 403
    data = request.json or {}
    if (data.get('registration_key') or '') != SELF_REGISTRATION_KEY:
        return jsonify({'error': 'Geçersiz kayıt anahtarı'}), 403
    username = (data.get('username') or '').strip()
    password = data.get('password') or ''
    email = (data.get('email') or '').strip() or None
    if not username or not password:
        return jsonify({'error': 'username ve password zorunlu'}), 400
    if len(password) < 4:
        return jsonify({'error': 'Parola en az 4 karakter olmalı'}), 400
    if db.execute_query('SELECT id FROM users WHERE username = ?', [username]):
        return jsonify({'error': 'Kullanıcı adı zaten var'}), 409
    if email and db.execute_query('SELECT id FROM users WHERE email = ?', [email]):
        return jsonify({'error': 'E-posta zaten kayıtlı'}), 409

    # Varsayılan organizasyona analyzer olarak ekle
    org_rows = db.execute_query('SELECT id FROM organizations ORDER BY id LIMIT 1')
    org_id = org_rows[0]['id'] if org_rows else None
    user_id = db.execute_insert(
        'INSERT INTO users (username, password, role, email, org_id) VALUES (?, ?, ?, ?, ?)',
        (username, hash_password(password), 'analyzer', email, org_id)
    )
    if org_id:
        db.execute_insert(
            'INSERT OR IGNORE INTO user_organizations (user_id, org_id, org_role) VALUES (?, ?, ?)',
            (user_id, org_id, 'member')
        )
    db.execute_insert(
        'INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page) VALUES (?, ?, ?, ?)',
        (user_id, 'light', 1, 20)
    )
    log_audit({'id': user_id, 'username': username}, 'self_register', resource_type='user', resource_id=user_id, request=request)
    return jsonify({'id': user_id, 'username': username, 'message': 'Kayıt oluşturuldu'}), 201
