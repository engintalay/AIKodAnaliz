from flask import Blueprint, request, jsonify, session
from backend.database import db
from backend.permission_manager import (
    check_permission, login_required, get_user_from_session,
    grant_project_permission, revoke_project_permission,
    get_user_projects, get_project_users
)
from backend.logger import log_audit
from backend.password_utils import hash_password, verify_password, is_password_hash
import json

bp = Blueprint('user', __name__, url_prefix='/api/users')

@bp.route('/login', methods=['POST'])
def login():
    """User login"""
    data = request.json
    username = (data.get('username') or '').strip()
    password = data.get('password')
    
    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400
    
    try:
        rows = db.execute_query(
            'SELECT id, username, role, is_active, password, org_id, is_superadmin FROM users WHERE username = ?',
            (username,)
        )

        if not rows or not verify_password(rows[0]['password'], password):
            return jsonify({'error': 'Invalid credentials'}), 401

        user = dict(rows[0])

        if not user['is_active']:
            return jsonify({'error': 'User account is disabled'}), 403

        # Eski düz metin kaydı başarılı girişte hash'e yükselt
        if not is_password_hash(user['password']):
            db.execute_update(
                'UPDATE users SET password = ? WHERE id = ?',
                (hash_password(password), user['id'])
            )
        
        # Store in session
        session['user_id'] = user['id']
        session['username'] = user['username']
        session['role'] = user['role']
        session['org_id'] = user.get('org_id')
        session['is_superadmin'] = bool(user.get('is_superadmin'))
        # Süper admin için varsayılan aktif org
        if user.get('is_superadmin') and user.get('org_id'):
            session['active_org_id'] = user['org_id']

        # GELIS41: oturum kaydı (listeleme/iptal için)
        import secrets as _secrets
        _sess_token = _secrets.token_urlsafe(24)
        _sess_id = db.execute_insert(
            '''INSERT INTO user_sessions (user_id, session_token, ip_address, user_agent)
               VALUES (?, ?, ?, ?)''',
            (user['id'], _sess_token,
             request.headers.get('X-Forwarded-For', request.remote_addr),
             (request.headers.get('User-Agent') or '')[:255])
        )
        session['session_id'] = _sess_id
        session['session_token'] = _sess_token

        log_audit(user, 'login', request=request)
        
        return jsonify({
            'user': {
                'id': user['id'],
                'username': user['username'],
                'role': user['role'],
                'org_id': user.get('org_id'),
                'is_superadmin': bool(user.get('is_superadmin'))
            },
            'message': 'Login successful'
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/register', methods=['POST'])
def register():
    """Register new user (Admin only)"""
    # Check authentication
    user = get_user_from_session()
    if not user or user['role'] != 'admin':
        return jsonify({'error': 'Only admins can create users'}), 403
    
    data = request.json
    username = (data.get('username') or '').strip()
    password = data.get('password')
    role = data.get('role', 'analyzer')
    email = (data.get('email') or '').strip() or None
    # GELIS41: yeni kullanıcı, oluşturan admin'in organizasyonuna bağlanır.
    org_id = data.get('org_id') or user.get('org_id')
    
    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400
    
    if role not in ['admin', 'developer', 'analyzer']:
        return jsonify({'error': 'Invalid role'}), 400
    
    try:
        user_id = db.execute_insert(
            'INSERT INTO users (username, password, role, email, org_id) VALUES (?, ?, ?, ?, ?)',
            (username, hash_password(password), role, email, org_id)
        )
        if org_id:
            db.execute_insert(
                'INSERT OR IGNORE INTO user_organizations (user_id, org_id, org_role) VALUES (?, ?, ?)',
                (user_id, org_id, 'member')
            )
        
        # Create default settings
        db.execute_insert(
            'INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page) VALUES (?, ?, ?, ?)',
            (user_id, 'light', 1, 20)
        )
        
        return jsonify({'user_id': user_id, 'message': 'User registered'}), 201
    except Exception as e:
        if 'UNIQUE constraint failed' in str(e):
            return jsonify({'error': 'Username already exists'}), 409
        return jsonify({'error': str(e)}), 500

@bp.route('/logout', methods=['POST'])
def logout():
    """User logout"""
    user = get_user_from_session()
    # GELIS41: oturum kaydını iptal et
    _sid = session.get('session_id')
    if _sid:
        try:
            db.execute_update(
                'UPDATE user_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE id = ?', [_sid]
            )
        except Exception:
            pass
    log_audit(user, 'logout', request=request)
    session.clear()
    return jsonify({'message': 'Logout successful'}), 200

@bp.route('/current', methods=['GET'])
def get_current_user():
    """Get current user info"""
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Not logged in'}), 401
    
    return jsonify({
        'id': user['id'],
        'username': user['username'],
        'role': user['role'],
        'full_name': user.get('full_name', ''),
        'email': user.get('email', ''),
        'org_id': user.get('org_id'),
        'is_superadmin': bool(user.get('is_superadmin'))
    }), 200

@bp.route('/marks', methods=['POST'])
@login_required
def add_mark():
    """Add mark/comment to function"""
    data = request.json or {}
    project_id = data.get('project_id')
    function_id = data.get('function_id')
    mark_type = data.get('mark_type')  # 'question', 'unclear', 'incomplete'
    comment = data.get('comment')

    # DZT-18: user_id must come from the session, never from the client.
    user = get_user_from_session()
    if not user:
        return jsonify({'error': 'Unauthorized'}), 401
    user_id = user['id']

    if not project_id:
        return jsonify({'error': 'project_id zorunlu'}), 400
    if not function_id:
        return jsonify({'error': 'function_id zorunlu'}), 400
    if not comment:
        return jsonify({'error': 'comment zorunlu'}), 400

    try:
        mark_id = db.execute_insert(
            '''INSERT INTO user_marks 
            (project_id, function_id, user_id, mark_type, comment, status)
            VALUES (?, ?, ?, ?, ?, ?)''',
            (project_id, function_id, user_id, mark_type, comment, 'open')
        )
        return jsonify({'mark_id': mark_id, 'message': 'Mark added'}), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/marks/<int:project_id>', methods=['GET'])
@login_required
def get_marks(project_id):
    """Get all marks in project"""
    try:
        rows = db.execute_query(
            '''SELECT m.*, u.username, f.function_name 
            FROM user_marks m
            JOIN users u ON m.user_id = u.id
            LEFT JOIN functions f ON m.function_id = f.id
            WHERE m.project_id = ?''',
            (project_id,)
        )
        marks = [dict(row) for row in rows]
        return jsonify(marks), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/marks/<int:mark_id>/resolve', methods=['PUT'])
@login_required
def resolve_mark(mark_id):
    """Resolve mark (admin)"""
    data = request.json
    
    try:
        db.execute_update(
            'UPDATE user_marks SET status = ? WHERE id = ?',
            ('resolved', mark_id)
        )
        return jsonify({'message': 'Mark resolved'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ========== ADMIN USER MANAGEMENT ==========

@bp.route('/list', methods=['GET'])
@login_required
def get_users_for_assignment():
    """Get all active users for assignment (Developer/Admin)"""
    try:
        user = get_user_from_session()
        if not user or user['role'] == 'analyzer':
            return jsonify({'error': 'Unauthorized'}), 403
            
        rows = db.execute_query(
            '''SELECT id, username, role, full_name, email 
               FROM users WHERE is_active = 1 ORDER BY username'''
        )
        return jsonify([dict(row) for row in rows]), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/all', methods=['GET'])
@check_permission('manage_users')
def get_all_users():
    """Admin: Get all users"""
    try:
        rows = db.execute_query(
            '''SELECT id, username, role, full_name, email, is_active, created_at 
               FROM users ORDER BY created_at DESC'''
        )
        users = [dict(row) for row in rows]
        return jsonify(users), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/create', methods=['POST'])
@check_permission('manage_users')
def admin_create_user():
    """Admin: Create new user"""
    data = request.json
    username = (data.get('username') or '').strip()
    password = data.get('password')
    role = data.get('role', 'analyzer')
    full_name = (data.get('full_name') or '').strip()
    email = (data.get('email') or '').strip()
    
    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400
    
    if role not in ['admin', 'developer', 'analyzer']:
        return jsonify({'error': 'Invalid role'}), 400
    
    try:
        user_id = db.execute_insert(
            '''INSERT INTO users (username, password, role, full_name, email, is_active)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (username, hash_password(password), role, full_name, email, 1)
        )
        
        # Create default user settings
        db.execute_insert(
            '''INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page)
               VALUES (?, ?, ?, ?)''',
            (user_id, 'light', 1, 20)
        )
        
        return jsonify({'user_id': user_id, 'message': 'User created'}), 201
    except Exception as e:
        if 'UNIQUE constraint failed' in str(e):
            return jsonify({'error': 'Username already exists'}), 409
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/<int:user_id>', methods=['GET'])
@check_permission('manage_users')
def admin_get_user(user_id):
    """Admin: Get user details"""
    try:
        rows = db.execute_query(
            '''SELECT u.id, u.username, u.role, u.full_name, u.email, u.is_active, u.created_at,
                      s.theme, s.notifications_enabled, s.items_per_page
               FROM users u
               LEFT JOIN user_settings s ON u.id = s.user_id
               WHERE u.id = ?''',
            [user_id]
        )
        if not rows:
            return jsonify({'error': 'User not found'}), 404
        
        user = dict(rows[0])
        return jsonify(user), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/<int:user_id>', methods=['PUT'])
@check_permission('manage_users')
def admin_update_user(user_id):
    """Admin: Update user"""
    data = request.json
    
    try:
        updates = []
        params = []
        
        if 'full_name' in data:
            updates.append('full_name = ?')
            params.append(data['full_name'])
        
        if 'email' in data:
            updates.append('email = ?')
            params.append(data['email'])
        
        if 'role' in data and data['role'] in ['admin', 'developer', 'analyzer']:
            updates.append('role = ?')
            params.append(data['role'])
        
        if 'is_active' in data:
            updates.append('is_active = ?')
            params.append(data['is_active'])
        
        if 'password' in data and data['password']:
            updates.append('password = ?')
            params.append(hash_password(data['password']))
        
        if updates:
            params.append(user_id)
            query = f"UPDATE users SET {', '.join(updates)} WHERE id = ?"
            db.execute_update(query, params)
        
        return jsonify({'message': 'User updated'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/admin/<int:user_id>/delete', methods=['DELETE'])
@check_permission('manage_users')
def admin_delete_user(user_id):
    """Admin: Delete user"""
    try:
        # Don't allow deleting the last admin
        admin_count = db.execute_query(
            'SELECT COUNT(*) as cnt FROM users WHERE role = ?',
            ['admin']
        )[0]['cnt']
        
        current_role = db.execute_query(
            'SELECT role FROM users WHERE id = ?',
            [user_id]
        )
        
        if current_role and current_role[0]['role'] == 'admin' and admin_count <= 1:
            return jsonify({'error': 'Cannot delete the last admin user'}), 400
        
        # Delete user and related data
        db.execute_update('DELETE FROM user_marks WHERE user_id = ?', [user_id])
        db.execute_update('DELETE FROM project_permissions WHERE user_id = ?', [user_id])
        db.execute_update('DELETE FROM user_settings WHERE user_id = ?', [user_id])
        db.execute_update('DELETE FROM users WHERE id = ?', [user_id])
        
        return jsonify({'message': 'User deleted'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ========== USER SETTINGS ==========

@bp.route('/settings', methods=['GET'])
@login_required
def get_user_settings():
    """Get current user settings"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        rows = db.execute_query(
            '''SELECT u.id, u.username, u.role, u.full_name, u.email,
                      s.theme, s.notifications_enabled, s.items_per_page, s.default_filter, s.ai_api_url, s.ai_api_key, s.ai_model, s.preferences
               FROM users u
               LEFT JOIN user_settings s ON u.id = s.user_id
               WHERE u.id = ?''',
            [user['id']]
        )
        
        if not rows:
            return jsonify({'error': 'User not found'}), 404
        
        settings = dict(rows[0])
        # Mask the per-user AI API key; expose only a set-flag (GELIS23)
        raw_key = (settings.get('ai_api_key') or '')
        settings['ai_api_key_set'] = bool(raw_key)
        settings['ai_api_key'] = ('••••' + raw_key[-4:]) if raw_key else ''
        return jsonify(settings), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/settings', methods=['PUT'])
@login_required
def update_user_settings():
    """Update user settings"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        user_id = user['id']
        
        # Update user profile
        if 'full_name' in data or 'email' in data:
            updates = []
            params = []
            if 'full_name' in data:
                updates.append('full_name = ?')
                params.append(data['full_name'])
            if 'email' in data:
                updates.append('email = ?')
                params.append(data['email'])
            params.append(user_id)
            
            query = f"UPDATE users SET {', '.join(updates)} WHERE id = ?"
            db.execute_update(query, params)
        
        # Update settings
        settings_updates = []
        settings_params = []
        
        if 'theme' in data:
            settings_updates.append('theme = ?')
            settings_params.append(data['theme'])
        
        if 'notifications_enabled' in data:
            settings_updates.append('notifications_enabled = ?')
            settings_params.append(data['notifications_enabled'])
        
        if 'items_per_page' in data:
            settings_updates.append('items_per_page = ?')
            settings_params.append(data['items_per_page'])
        
        if 'default_filter' in data:
            settings_updates.append('default_filter = ?')
            settings_params.append(data['default_filter'])

        if 'ai_api_url' in data:
            settings_updates.append('ai_api_url = ?')
            settings_params.append((data['ai_api_url'] or '').strip() or None)

        # Per-user AI API key (GELIS23). '' clears, masked echo/None keeps unchanged.
        if 'ai_api_key' in data:
            raw_key = data['ai_api_key']
            if raw_key is not None and not str(raw_key).startswith('••••'):
                settings_updates.append('ai_api_key = ?')
                settings_params.append(str(raw_key).strip() or None)

        # Per-user model selection (GELIS24). '' falls back to the global model.
        if 'ai_model' in data:
            settings_updates.append('ai_model = ?')
            settings_params.append(str(data['ai_model'] or '').strip() or None)

        if 'preferences' in data:
            settings_updates.append('preferences = ?')
            settings_params.append(data['preferences'])
        
        if settings_updates:
            existing = db.execute_query('SELECT id FROM user_settings WHERE user_id = ?', [user_id])
            if not existing:
                db.execute_insert(
                    '''INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page, default_filter, ai_api_url, ai_api_key, ai_model, preferences)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    [
                        user_id,
                        data.get('theme', 'light'),
                        data.get('notifications_enabled', 1),
                        data.get('items_per_page', 20),
                        data.get('default_filter'),
                        (data.get('ai_api_url') or '').strip() or None,
                        str(data.get('ai_api_key') or '').strip() or None,
                        str(data.get('ai_model') or '').strip() or None,
                        data.get('preferences')
                    ]
                )
            else:
                settings_params.append(user_id)
                query = f"UPDATE user_settings SET {', '.join(settings_updates)} WHERE user_id = ?"
                db.execute_update(query, settings_params)
        
        return jsonify({'message': 'Settings updated'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@bp.route('/profile', methods=['PUT'])
@login_required
def update_profile():
    """GELIS41: Kullanıcı kendi profilini (ad, e-posta) günceller."""
    user = get_user_from_session()
    data = request.json or {}
    fields, params = [], []
    if 'full_name' in data:
        fields.append('full_name = ?'); params.append((data.get('full_name') or '').strip())
    if 'email' in data:
        email = (data.get('email') or '').strip() or None
        if email:
            dup = db.execute_query('SELECT id FROM users WHERE email = ? AND id != ?', [email, user['id']])
            if dup:
                return jsonify({'error': 'E-posta başka kullanıcıda kayıtlı'}), 409
        fields.append('email = ?'); params.append(email)
    if not fields:
        return jsonify({'error': 'Güncellenecek alan yok'}), 400
    params.append(user['id'])
    db.execute_update(f'UPDATE users SET {", ".join(fields)} WHERE id = ?', params)
    log_audit(user, 'profile_update', resource_type='user', resource_id=user['id'], request=request)
    return jsonify({'message': 'Profil güncellendi'}), 200


@bp.route('/change-password', methods=['PUT'])
@login_required
def change_password():
    """Change password for current logged-in user"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.json or {}
        current_password = data.get('current_password')
        new_password = data.get('new_password')

        if not current_password or not new_password:
            return jsonify({'error': 'Current password and new password are required'}), 400

        if len(new_password) < 4:
            return jsonify({'error': 'New password must be at least 4 characters'}), 400

        if current_password == new_password:
            return jsonify({'error': 'New password must be different from current password'}), 400

        verify_rows = db.execute_query(
            'SELECT id, password FROM users WHERE id = ?',
            [user['id']]
        )

        if not verify_rows or not verify_password(verify_rows[0]['password'], current_password):
            return jsonify({'error': 'Current password is incorrect'}), 401

        db.execute_update(
            'UPDATE users SET password = ? WHERE id = ?',
            [hash_password(new_password), user['id']]
        )

        return jsonify({'message': 'Password updated successfully'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ========== PROJECT PERMISSIONS ==========

@bp.route('/projects/<int:project_id>/permissions', methods=['GET'])
@check_permission('manage_project_permissions')
def get_project_permissions(project_id):
    """Get all users with access to project"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        # Check if user can manage permissions
        user_role = user['role']
        is_owner = False
        
        if user_role in ['admin']:
            is_owner = True
        elif user_role == 'developer':
            proj = db.execute_query(
                'SELECT admin_id FROM projects WHERE id = ?',
                [project_id]
            )
            if proj and proj[0]['admin_id'] == user['id']:
                is_owner = True
        
        if not is_owner and user_role != 'admin':
            return jsonify({'error': 'Permission denied'}), 403
        
        users = get_project_users(project_id)
        return jsonify(users), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/projects/<int:project_id>/permissions/grant', methods=['POST'])
@check_permission('manage_project_permissions')
def grant_permission(project_id):
    """Grant project permission to user"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        target_user_id = data.get('user_id')
        permission_level = data.get('permission_level', 'read')
        read_only = data.get('read_only', True)
        
        success, message = grant_project_permission(
            project_id, target_user_id, user['id'], permission_level, read_only
        )
        
        if not success:
            return jsonify({'error': message}), 400
        
        return jsonify({'message': message}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bp.route('/projects/<int:project_id>/permissions/revoke', methods=['POST'])
@check_permission('manage_project_permissions')
def revoke_permission(project_id):
    """Revoke project permission from user"""
    try:
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        target_user_id = data.get('user_id')
        
        success, message = revoke_project_permission(
            project_id, target_user_id, user['id']
        )
        
        if not success:
            return jsonify({'error': message}), 400
        
        return jsonify({'message': message}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
