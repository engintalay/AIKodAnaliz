"""GELIS40: Organizasyon, ekip ve davet API'leri.

- /api/orgs
- /api/teams, /api/teams/<id>/members
- /api/invitations

Yetkilendirme: superadmin tüm organizasyonlar; org_admin kendi organizasyonu.
"""
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, request, jsonify, session

from backend.database import db
from backend.permission_manager import (
    login_required, get_user_from_session, get_current_org,
    get_effective_role, is_org_admin, get_user_org_role,
    get_user_team_role, get_user_team_ids,
)
from backend.logger import log_audit
from backend.password_utils import hash_password

org_bp = Blueprint('org', __name__, url_prefix='/api/orgs')
team_bp = Blueprint('team', __name__, url_prefix='/api/teams')
invitation_bp = Blueprint('invitation', __name__, url_prefix='/api/invitations')

VALID_TEAM_ROLES = ('owner', 'admin', 'member', 'viewer')
VALID_ORG_ROLES = ('org_admin', 'member')


def _require_superadmin(user):
    return bool(user and user.get('is_superadmin'))


def _require_org_admin(user, org_id):
    return is_org_admin(user, org_id)


# ---------------------------------------------------------------------------
# Organizations
# ---------------------------------------------------------------------------
@org_bp.route('', methods=['GET'])
@login_required
def list_orgs():
    user = get_user_from_session()
    if _require_superadmin(user):
        rows = db.execute_query('SELECT * FROM organizations ORDER BY name')
    else:
        rows = db.execute_query(
            'SELECT * FROM organizations WHERE id = ? ORDER BY name', [user.get('org_id')]
        )
    return jsonify([dict(r) for r in rows]), 200


@org_bp.route('', methods=['POST'])
@login_required
def create_org():
    user = get_user_from_session()
    if not _require_superadmin(user):
        return jsonify({'error': 'Superadmin required'}), 403
    data = request.json or {}
    name = (data.get('name') or '').strip()
    slug = (data.get('slug') or '').strip().lower()
    if not name or not slug:
        return jsonify({'error': 'name ve slug zorunlu'}), 400
    if db.execute_query('SELECT id FROM organizations WHERE slug = ?', [slug]):
        return jsonify({'error': 'Bu slug zaten kullanılıyor'}), 409
    org_id = db.execute_insert(
        'INSERT INTO organizations (name, slug, is_active, allow_self_registration) VALUES (?, ?, 1, ?)',
        (name, slug, 1 if data.get('allow_self_registration') else 0)
    )
    log_audit(user, 'org_create', resource_type='organization', resource_id=org_id, request=request)
    return jsonify({'id': org_id, 'name': name, 'slug': slug}), 201


@org_bp.route('/<int:org_id>', methods=['GET'])
@login_required
def get_org(org_id):
    user = get_user_from_session()
    if not _require_superadmin(user) and user.get('org_id') != org_id:
        return jsonify({'error': 'Permission denied'}), 403
    rows = db.execute_query('SELECT * FROM organizations WHERE id = ?', [org_id])
    if not rows:
        return jsonify({'error': 'Organizasyon bulunamadı'}), 404
    return jsonify(dict(rows[0])), 200


@org_bp.route('/<int:org_id>', methods=['PUT'])
@login_required
def update_org(org_id):
    user = get_user_from_session()
    if not _require_org_admin(user, org_id):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    fields, params = [], []
    if 'name' in data:
        fields.append('name = ?'); params.append((data.get('name') or '').strip())
    if 'is_active' in data:
        fields.append('is_active = ?'); params.append(1 if data.get('is_active') else 0)
    if 'allow_self_registration' in data:
        fields.append('allow_self_registration = ?'); params.append(1 if data.get('allow_self_registration') else 0)
    if not fields:
        return jsonify({'error': 'Güncellenecek alan yok'}), 400
    fields.append('updated_at = CURRENT_TIMESTAMP')
    params.append(org_id)
    db.execute_update(f'UPDATE organizations SET {", ".join(fields)} WHERE id = ?', params)
    log_audit(user, 'org_update', resource_type='organization', resource_id=org_id, request=request)
    return jsonify({'message': 'Organizasyon güncellendi'}), 200


@org_bp.route('/<int:org_id>/select', methods=['POST'])
@login_required
def select_org(org_id):
    """Süper admin için aktif organizasyon seçimi."""
    user = get_user_from_session()
    if not _require_superadmin(user):
        return jsonify({'error': 'Superadmin required'}), 403
    rows = db.execute_query('SELECT id FROM organizations WHERE id = ? AND is_active = 1', [org_id])
    if not rows:
        return jsonify({'error': 'Organizasyon bulunamadı'}), 404
    session['active_org_id'] = org_id
    return jsonify({'message': 'Aktif organizasyon değiştirildi', 'active_org_id': org_id}), 200


@org_bp.route('/<int:org_id>/members', methods=['GET'])
@login_required
def list_org_members(org_id):
    user = get_user_from_session()
    if not _require_superadmin(user) and user.get('org_id') != org_id:
        return jsonify({'error': 'Permission denied'}), 403
    rows = db.execute_query(
        '''SELECT u.id, u.username, u.full_name, u.email, u.role, u.is_active,
                  uo.org_role, uo.joined_at
           FROM users u
           LEFT JOIN user_organizations uo ON uo.user_id = u.id AND uo.org_id = ?
           WHERE u.org_id = ?
           ORDER BY u.username''',
        [org_id, org_id]
    )
    return jsonify([dict(r) for r in rows]), 200


# ---------------------------------------------------------------------------
# Teams
# ---------------------------------------------------------------------------
@team_bp.route('', methods=['GET'])
@login_required
def list_teams():
    user = get_user_from_session()
    org = get_current_org()
    if not org:
        return jsonify({'error': 'No active organization'}), 403
    rows = db.execute_query(
        'SELECT * FROM teams WHERE org_id = ? ORDER BY name', [org['id']]
    )
    return jsonify([dict(r) for r in rows]), 200


@team_bp.route('', methods=['POST'])
@login_required
def create_team():
    user = get_user_from_session()
    org = get_current_org()
    if not org:
        return jsonify({'error': 'No active organization'}), 403
    if not _require_org_admin(user, org['id']):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': 'name zorunlu'}), 400
    if db.execute_query('SELECT id FROM teams WHERE org_id = ? AND name = ?', [org['id'], name]):
        return jsonify({'error': 'Bu isimde ekip zaten var'}), 409
    team_id = db.execute_insert(
        'INSERT INTO teams (org_id, name, description, created_by) VALUES (?, ?, ?, ?)',
        (org['id'], name, data.get('description'), user['id'])
    )
    # Oluşturan owner olur
    db.execute_insert(
        'INSERT OR IGNORE INTO team_members (team_id, user_id, team_role) VALUES (?, ?, ?)',
        (team_id, user['id'], 'owner')
    )
    log_audit(user, 'team_create', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'id': team_id, 'name': name}), 201


@team_bp.route('/<int:team_id>', methods=['GET'])
@login_required
def get_team(team_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    if not _require_superadmin(user) and user.get('org_id') != team['org_id']:
        return jsonify({'error': 'Permission denied'}), 403
    return jsonify(team), 200


@team_bp.route('/<int:team_id>', methods=['PUT'])
@login_required
def update_team(team_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    team_role = get_user_team_role(user['id'], team_id)
    if not _require_org_admin(user, team['org_id']) and team_role not in ('owner', 'admin'):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    fields, params = [], []
    if 'name' in data:
        fields.append('name = ?'); params.append((data.get('name') or '').strip())
    if 'description' in data:
        fields.append('description = ?'); params.append(data.get('description'))
    if not fields:
        return jsonify({'error': 'Güncellenecek alan yok'}), 400
    fields.append('updated_at = CURRENT_TIMESTAMP')
    params.append(team_id)
    db.execute_update(f'UPDATE teams SET {", ".join(fields)} WHERE id = ?', params)
    log_audit(user, 'team_update', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'message': 'Ekip güncellendi'}), 200


@team_bp.route('/<int:team_id>', methods=['DELETE'])
@login_required
def delete_team(team_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    if not _require_org_admin(user, team['org_id']):
        return jsonify({'error': 'Permission denied'}), 403
    db.execute_update('DELETE FROM teams WHERE id = ?', [team_id])
    log_audit(user, 'team_delete', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'message': 'Ekip silindi'}), 200


@team_bp.route('/<int:team_id>/members', methods=['GET'])
@login_required
def list_team_members(team_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    if not _require_superadmin(user) and user.get('org_id') != team['org_id']:
        return jsonify({'error': 'Permission denied'}), 403
    members = db.execute_query(
        '''SELECT tm.id, tm.user_id, tm.team_role, tm.joined_at,
                  u.username, u.full_name, u.email, u.role
           FROM team_members tm JOIN users u ON u.id = tm.user_id
           WHERE tm.team_id = ? ORDER BY u.username''',
        [team_id]
    )
    return jsonify([dict(r) for r in members]), 200


@team_bp.route('/<int:team_id>/members', methods=['POST'])
@login_required
def add_team_member(team_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    team_role = get_user_team_role(user['id'], team_id)
    if not _require_org_admin(user, team['org_id']) and team_role not in ('owner', 'admin'):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    target_user_id = data.get('user_id')
    role = data.get('team_role', 'member')
    if not target_user_id:
        return jsonify({'error': 'user_id zorunlu'}), 400
    if role not in VALID_TEAM_ROLES:
        return jsonify({'error': f'Geçersiz team_role: {role}'}), 400
    target = db.execute_query('SELECT id, org_id FROM users WHERE id = ?', [target_user_id])
    if not target:
        return jsonify({'error': 'Kullanıcı bulunamadı'}), 404
    if target[0]['org_id'] != team['org_id']:
        return jsonify({'error': 'Kullanıcı bu organizasyonda değil'}), 400
    db.execute_insert(
        'INSERT OR REPLACE INTO team_members (team_id, user_id, team_role) VALUES (?, ?, ?)',
        (team_id, target_user_id, role)
    )
    log_audit(user, 'team_member_add', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'message': 'Üye eklendi'}), 201


@team_bp.route('/<int:team_id>/members/<int:member_user_id>', methods=['PUT'])
@login_required
def update_team_member(team_id, member_user_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    team_role = get_user_team_role(user['id'], team_id)
    if not _require_org_admin(user, team['org_id']) and team_role not in ('owner', 'admin'):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    role = data.get('team_role')
    if role not in VALID_TEAM_ROLES:
        return jsonify({'error': f'Geçersiz team_role: {role}'}), 400
    db.execute_update(
        'UPDATE team_members SET team_role = ? WHERE team_id = ? AND user_id = ?',
        [role, team_id, member_user_id]
    )
    log_audit(user, 'team_member_update', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'message': 'Üye rolü güncellendi'}), 200


@team_bp.route('/<int:team_id>/members/<int:member_user_id>', methods=['DELETE'])
@login_required
def remove_team_member(team_id, member_user_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM teams WHERE id = ?', [team_id])
    if not rows:
        return jsonify({'error': 'Ekip bulunamadı'}), 404
    team = dict(rows[0])
    team_role = get_user_team_role(user['id'], team_id)
    if not _require_org_admin(user, team['org_id']) and team_role not in ('owner', 'admin'):
        return jsonify({'error': 'Permission denied'}), 403
    db.execute_update(
        'DELETE FROM team_members WHERE team_id = ? AND user_id = ?',
        [team_id, member_user_id]
    )
    log_audit(user, 'team_member_remove', resource_type='team', resource_id=team_id, request=request)
    return jsonify({'message': 'Üye çıkarıldı'}), 200


# ---------------------------------------------------------------------------
# Invitations
# ---------------------------------------------------------------------------
@invitation_bp.route('', methods=['GET'])
@login_required
def list_invitations():
    user = get_user_from_session()
    org = get_current_org()
    if not org:
        return jsonify({'error': 'No active organization'}), 403
    if not _require_org_admin(user, org['id']):
        return jsonify({'error': 'Permission denied'}), 403
    rows = db.execute_query(
        'SELECT * FROM invitations WHERE org_id = ? ORDER BY created_at DESC', [org['id']]
    )
    return jsonify([dict(r) for r in rows]), 200


@invitation_bp.route('', methods=['POST'])
@login_required
def create_invitation():
    user = get_user_from_session()
    org = get_current_org()
    if not org:
        return jsonify({'error': 'No active organization'}), 403
    if not _require_org_admin(user, org['id']):
        return jsonify({'error': 'Permission denied'}), 403
    data = request.json or {}
    email = (data.get('email') or '').strip() or None
    username = (data.get('username') or '').strip() or None
    role = data.get('role', 'analyzer')
    team_id = data.get('team_id')
    if not email and not username:
        return jsonify({'error': 'email veya username zorunlu'}), 400
    if role not in ('admin', 'developer', 'analyzer'):
        return jsonify({'error': f'Geçersiz rol: {role}'}), 400
    if team_id:
        team = db.execute_query('SELECT org_id FROM teams WHERE id = ?', [team_id])
        if not team or team[0]['org_id'] != org['id']:
            return jsonify({'error': 'Geçersiz ekip'}), 400
    token = secrets.token_urlsafe(32)
    expires_at = (datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=7)).strftime('%Y-%m-%d %H:%M:%S')
    inv_id = db.execute_insert(
        '''INSERT INTO invitations (org_id, email, username, role, team_id, token, invited_by, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (org['id'], email, username, role, team_id, token, user['id'], expires_at)
    )
    log_audit(user, 'invitation_create', resource_type='invitation', resource_id=inv_id, request=request)
    # GELIS41: Mattermost DM ile gönder; yapılandırma yoksa link yanıtta döner.
    from config.config import APP_BASE_URL
    from backend.notifications import mattermost
    invite_link = f"{APP_BASE_URL}/invite?token={token}"
    sent = False
    send_detail = 'Mattermost yapılandırılmamış'
    if email and mattermost.is_enabled():
        msg = (
            f"AIKodAnaliz daveti: {org['name']} organizasyonuna katılmanız istendi.\n"
            f"Rol: {role}\nDavet linki: {invite_link}\n"
            f"Son geçerlilik: {expires_at}"
        )
        sent, send_detail = mattermost.send_dm(email, msg)
    return jsonify({
        'id': inv_id,
        'token': token,
        'invite_link': invite_link,
        'expires_at': expires_at,
        'mattermost_sent': sent,
        'mattermost_detail': send_detail,
        'message': 'Davet oluşturuldu'
    }), 201


@invitation_bp.route('/<int:invitation_id>', methods=['DELETE'])
@login_required
def revoke_invitation(invitation_id):
    user = get_user_from_session()
    rows = db.execute_query('SELECT * FROM invitations WHERE id = ?', [invitation_id])
    if not rows:
        return jsonify({'error': 'Davet bulunamadı'}), 404
    inv = dict(rows[0])
    if not _require_org_admin(user, inv['org_id']):
        return jsonify({'error': 'Permission denied'}), 403
    db.execute_update('DELETE FROM invitations WHERE id = ?', [invitation_id])
    log_audit(user, 'invitation_revoke', resource_type='invitation', resource_id=invitation_id, request=request)
    return jsonify({'message': 'Davet iptal edildi'}), 200


@invitation_bp.route('/accept', methods=['POST'])
def accept_invitation():
    """Token ile daveti kabul et (public)."""
    data = request.json or {}
    token = (data.get('token') or '').strip()
    if not token:
        return jsonify({'error': 'token zorunlu'}), 400
    rows = db.execute_query('SELECT * FROM invitations WHERE token = ?', [token])
    if not rows:
        return jsonify({'error': 'Geçersiz davet'}), 404
    inv = dict(rows[0])
    if inv.get('accepted_at'):
        return jsonify({'error': 'Davet zaten kullanılmış'}), 409
    if inv.get('expires_at') and inv['expires_at'] < datetime.now(timezone.utc).replace(tzinfo=None).strftime('%Y-%m-%d %H:%M:%S'):
        return jsonify({'error': 'Davet süresi dolmuş'}), 410
    # Mevcut kullanıcıyı bul (email/username)
    target = None
    if inv.get('username'):
        r = db.execute_query('SELECT id FROM users WHERE username = ?', [inv['username']])
        target = r[0]['id'] if r else None
    if not target and inv.get('email'):
        r = db.execute_query('SELECT id FROM users WHERE email = ?', [inv['email']])
        target = r[0]['id'] if r else None

    # GELIS42: davetli kullanıcı yoksa hesabı davet üzerinden oluştur.
    if not target:
        username = (data.get('username') or inv.get('username') or '').strip()
        password = data.get('password') or ''
        if not username and inv.get('email'):
            username = inv['email'].split('@')[0]
        if not username or not password:
            return jsonify({
                'error': 'Hesap bulunamadı; kullanıcı adı ve parola gerekli',
                'needs_account': True,
                'suggested_username': username or None,
            }), 400
        if db.execute_query('SELECT id FROM users WHERE username = ?', [username]):
            return jsonify({'error': 'Bu kullanıcı adı zaten alınmış'}), 409
        role = inv.get('role') if inv.get('role') in ('admin', 'developer', 'analyzer') else 'analyzer'
        target = db.execute_insert(
            'INSERT INTO users (username, password, role, email, org_id) VALUES (?, ?, ?, ?, ?)',
            (username, hash_password(password), role, inv.get('email'), inv['org_id'])
        )
        db.execute_insert(
            'INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page) VALUES (?, ?, ?, ?)',
            (target, 'light', 1, 20)
        )

    db.execute_update('UPDATE users SET org_id = ? WHERE id = ?', [inv['org_id'], target])
    org_role = 'admin' if inv.get('role') == 'admin' else 'member'
    db.execute_insert(
        'INSERT OR IGNORE INTO user_organizations (user_id, org_id, org_role) VALUES (?, ?, ?)',
        (target, inv['org_id'], org_role)
    )
    if inv.get('team_id'):
        db.execute_insert(
            'INSERT OR IGNORE INTO team_members (team_id, user_id, team_role) VALUES (?, ?, ?)',
            (inv['team_id'], target, 'member')
        )
    db.execute_update(
        'UPDATE invitations SET accepted_at = CURRENT_TIMESTAMP WHERE id = ?', [inv['id']]
    )
    return jsonify({'message': 'Davet kabul edildi', 'org_id': inv['org_id']}), 200
