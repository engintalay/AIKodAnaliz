"""Role and Permission Management"""
from functools import wraps
from flask import request, jsonify, session
from backend.database import db
from backend.logger import logger

# Role Hierarchy and Permissions
ROLE_HIERARCHY = {
    'admin': 100,      # Full access to everything
    'developer': 50,   # Can create/manage projects, give permissions
    'analyzer': 10     # Read-only access to assigned projects
}

ROLE_PERMISSIONS = {
    'admin': {
        'manage_users': True,
        'manage_roles': True,
        'create_project': True,
        'delete_project': True,
        'manage_project_permissions': True,
        'edit_project': True,
        'upload_files': True,
        'access_all_projects': True,
        'view_analytics': True,
        'modify_summaries': True,
        'manage_ai_settings': True,
        'export_data': True
    },
    'developer': {
        'manage_users': False,
        'manage_roles': False,
        'create_project': True,
        'delete_project': True,      # Only own projects
        'manage_project_permissions': True,  # For own projects
        'edit_project': True,               # Only own projects
        'upload_files': True,               # To own projects
        'access_all_projects': False,
        'view_analytics': True,             # Own projects
        'modify_summaries': True,           # Own projects
        'manage_ai_settings': False,
        'export_data': True                 # Own projects
    },
    'analyzer': {
        'manage_users': False,
        'manage_roles': False,
        'create_project': False,
        'delete_project': False,
        'manage_project_permissions': False,
        'edit_project': False,
        'upload_files': False,
        'access_all_projects': False,
        'view_analytics': True,      # Assigned projects
        'modify_summaries': False,   # Always read-only
        'manage_ai_settings': False,
        'export_data': True          # Assigned projects
    }
}

# GELIS40: Organizasyon/ekip rolleri için ek yetki kümeleri.
# superadmin: tüm organizasyonlar; org_admin: kendi organizasyonu.
ROLE_PERMISSIONS['superadmin'] = {
    'manage_users': True,
    'manage_roles': True,
    'manage_orgs': True,
    'manage_teams': True,
    'create_project': True,
    'delete_project': True,
    'manage_project_permissions': True,
    'edit_project': True,
    'upload_files': True,
    'access_all_projects': True,
    'view_analytics': True,
    'modify_summaries': True,
    'manage_ai_settings': True,
    'export_data': True
}
ROLE_PERMISSIONS['org_admin'] = {
    'manage_users': True,
    'manage_roles': True,
    'manage_orgs': False,
    'manage_teams': True,
    'create_project': True,
    'delete_project': True,
    'manage_project_permissions': True,
    'edit_project': True,
    'upload_files': True,
    'access_all_projects': True,   # Kendi organizasyonu içinde
    'view_analytics': True,
    'modify_summaries': True,
    'manage_ai_settings': True,
    'export_data': True
}

# Ekip rolleri: owner/admin yazabilir, member/viewer okur.
TEAM_ROLE_HIERARCHY = {
    'owner': 40,
    'admin': 30,
    'member': 20,
    'viewer': 10,
}


def get_user_by_id(user_id):
    """Kullanıcıyı id ile getirir (dict) veya None."""
    rows = db.execute_query('SELECT * FROM users WHERE id = ?', [user_id])
    return dict(rows[0]) if rows else None


def get_effective_role(user):
    """GELIS40: Kullanıcının etkin rolünü döndürür.

    superadmin > org_admin (role=admin) > developer > analyzer.
    """
    if not user:
        return None
    if user.get('is_superadmin'):
        return 'superadmin'
    role = user.get('role')
    if role == 'admin':
        return 'org_admin'
    return role


def get_user_org_role(user_id, org_id):
    """Kullanıcının belirli org'daki org_role değerini döndürür."""
    rows = db.execute_query(
        'SELECT org_role FROM user_organizations WHERE user_id = ? AND org_id = ?',
        [user_id, org_id]
    )
    return rows[0]['org_role'] if rows else None


def get_user_team_role(user_id, team_id):
    """Kullanıcının belirli ekipteki team_role değerini döndürür."""
    rows = db.execute_query(
        'SELECT team_role FROM team_members WHERE user_id = ? AND team_id = ?',
        [user_id, team_id]
    )
    return rows[0]['team_role'] if rows else None


def get_user_team_ids(user_id):
    """Kullanıcının üye olduğu ekip id'leri."""
    rows = db.execute_query('SELECT team_id FROM team_members WHERE user_id = ?', [user_id])
    return [r['team_id'] for r in rows]


def is_org_admin(user, org_id=None):
    """Kullanıcı süper admin veya ilgili org'un org_admin'i mi?"""
    if not user:
        return False
    if user.get('is_superadmin'):
        return True
    if user.get('role') == 'admin':
        if org_id is None:
            return True
        return user.get('org_id') == org_id
    if org_id is not None:
        return get_user_org_role(user['id'], org_id) == 'org_admin'
    return False

def get_user_from_session():
    """Get current user from session"""
    user_id = session.get('user_id')
    if not user_id:
        return None
    
    result = db.execute_query('SELECT * FROM users WHERE id = ?', [user_id])
    return dict(result[0]) if result else None


def get_current_org():
    """GELIS39: Oturumdaki kullanıcının aktif organizasyonunu döndürür.

    Süper admin için session'daki 'active_org_id' (org seçici) önceliklidir.
    Bulunamazsa kullanıcının org_id'si, o da yoksa None döner.
    """
    user = get_user_from_session()
    if not user:
        return None
    if user.get('is_superadmin'):
        active = session.get('active_org_id')
        if active:
            rows = db.execute_query(
                'SELECT * FROM organizations WHERE id = ? AND is_active = 1', [active]
            )
            if rows:
                return dict(rows[0])
    org_id = user.get('org_id')
    if not org_id:
        return None
    rows = db.execute_query(
        'SELECT * FROM organizations WHERE id = ? AND is_active = 1', [org_id]
    )
    return dict(rows[0]) if rows else None


def org_required(f):
    """Decorator: oturum + aktif organizasyon gerektirir."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        org = get_current_org()
        if not org:
            return jsonify({'error': 'No active organization'}), 403
        return f(*args, **kwargs)
    return decorated_function


def superadmin_required(f):
    """Decorator: yalnızca süper admin erişebilir."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        if not user.get('is_superadmin'):
            return jsonify({'error': 'Superadmin required'}), 403
        return f(*args, **kwargs)
    return decorated_function


def login_required(f):
    """Decorator: require an authenticated session (any role)."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        return f(*args, **kwargs)
    return decorated_function


def admin_required(f):
    """Decorator: require an authenticated admin session."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_user_from_session()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401
        if user.get('role') != 'admin':
            return jsonify({'error': 'Permission denied'}), 403
        return f(*args, **kwargs)
    return decorated_function


def check_permission(permission_key):
    """Decorator to check if user has specific permission"""
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_user_from_session()
            if not user:
                return jsonify({'error': 'Unauthorized'}), 401
            
            role = get_effective_role(user)
            permissions = ROLE_PERMISSIONS.get(role, {})
            
            if not permissions.get(permission_key, False):
                return jsonify({'error': 'Permission denied'}), 403
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def check_project_access(permission_type='read'):
    """Decorator to check project access based on user role and permissions
    
    Args:
        permission_type: 'read' or 'write'
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user = get_user_from_session()
            if not user:
                return jsonify({'error': 'Unauthorized'}), 401
            
            # Get project_id from route parameters
            project_id = kwargs.get('project_id') or request.view_args.get('project_id')
            
            if not project_id:
                return jsonify({'error': 'Project ID required'}), 400
            
            # Check access
            has_access, is_readonly = check_user_project_access(user['id'], project_id)
            
            if not has_access:
                return jsonify({'error': 'No access to this project'}), 403
            
            # For write operations, check if user is read-only
            if permission_type == 'write' and is_readonly:
                return jsonify({'error': 'Read-only access. Cannot modify this project'}), 403
            
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def check_user_project_access(user_id, project_id):
    """
    Check if user has access to project
    Returns: (has_access: bool, is_readonly: bool)

    GELIS40: org + ekip + team_role dikkate alınır.
    """
    user = get_user_by_id(user_id)
    if not user:
        return False, True

    proj_rows = db.execute_query(
        'SELECT id, admin_id, org_id, team_id FROM projects WHERE id = ?', [project_id]
    )
    if not proj_rows:
        return False, True
    project = dict(proj_rows[0])

    # Süper admin her şeye erişir
    if user.get('is_superadmin'):
        return True, False

    # Org admin yalnızca kendi organizasyonundaki projelere tam erişir
    if user.get('role') == 'admin':
        if project.get('org_id') in (None, user.get('org_id')):
            return True, False
        return False, True

    # Proje sahibi tam erişim
    if project.get('admin_id') == user_id:
        return True, False

    # Açık proje izni
    perm_result = db.execute_query(
        'SELECT read_only FROM project_permissions WHERE project_id = ? AND user_id = ?',
        [project_id, user_id]
    )
    if perm_result:
        is_readonly = bool(perm_result[0]['read_only']) or user.get('role') == 'analyzer'
        return True, is_readonly

    # Ekip üyeliği: projenin ekibine üyeyse erişir
    team_id = project.get('team_id')
    if team_id:
        team_role = get_user_team_role(user_id, team_id)
        if team_role:
            # owner/admin yazabilir; member/viewer okur
            is_readonly = team_role in ('member', 'viewer') or user.get('role') == 'analyzer'
            return True, is_readonly

    return False, True

def grant_project_permission(project_id, user_id, granted_by_id, permission_level='read', read_only=False):
    """Grant project permission to a user"""
    try:
        # Verify granter has permission to grant
        granter_result = db.execute_query('SELECT role FROM users WHERE id = ?', [granted_by_id])
        if not granter_result:
            return False, "Granter user not found"
        
        granter_role = granter_result[0]['role']
        
        # Only admin or project owner (developer) can grant permissions
        if granter_role not in ['admin', 'developer']:
            return False, "Only developers or admins can grant permissions"
        
        # Check if granter owns the project (if not admin)
        if granter_role == 'developer':
            proj_result = db.execute_query(
                'SELECT admin_id FROM projects WHERE id = ?',
                [project_id]
            )
            if not proj_result or proj_result[0]['admin_id'] != granted_by_id:
                return False, "You can only grant permissions for your own projects"
        
        # Check grantee role
        grantee_result = db.execute_query('SELECT role FROM users WHERE id = ?', [user_id])
        if not grantee_result:
            return False, "User not found"
        
        grantee_role = grantee_result[0]['role']
        
        # Analyzer always read_only (cannot override)
        if grantee_role == 'analyzer':
            read_only = True
        
        # Insert or update permission
        existing = db.execute_query(
            'SELECT id FROM project_permissions WHERE project_id = ? AND user_id = ?',
            [project_id, user_id]
        )
        
        if existing:
            db.execute_update(
                'UPDATE project_permissions SET permission_level = ?, read_only = ? WHERE project_id = ? AND user_id = ?',
                [permission_level, read_only, project_id, user_id]
            )
        else:
            db.execute_update(
                'INSERT INTO project_permissions (project_id, user_id, permission_level, read_only, granted_by) VALUES (?, ?, ?, ?, ?)',
                [project_id, user_id, permission_level, read_only, granted_by_id]
            )
        
        return True, "Permission granted successfully"
    
    except Exception as e:
        logger.error(f"Error granting permission: {str(e)}")
        return False, str(e)

def revoke_project_permission(project_id, user_id, revoked_by_id):
    """Revoke project permission from a user"""
    try:
        # Verify revoker has permission
        revoker_result = db.execute_query('SELECT role FROM users WHERE id = ?', [revoked_by_id])
        if not revoker_result:
            return False, "Revoker user not found"
        
        revoker_role = revoker_result[0]['role']
        
        if revoker_role not in ['admin', 'developer']:
            return False, "Only developers or admins can revoke permissions"
        
        # Check if revoker owns the project
        if revoker_role == 'developer':
            proj_result = db.execute_query(
                'SELECT admin_id FROM projects WHERE id = ?',
                [project_id]
            )
            if not proj_result or proj_result[0]['admin_id'] != revoked_by_id:
                return False, "You can only revoke permissions for your own projects"
        
        db.execute_update(
            'DELETE FROM project_permissions WHERE project_id = ? AND user_id = ?',
            [project_id, user_id]
        )
        
        return True, "Permission revoked successfully"
    
    except Exception as e:
        logger.error(f"Error revoking permission: {str(e)}")
        return False, str(e)

def get_user_projects(user_id, include_shared=True):
    """Get all projects user can access (GELIS40: org + ekip farkındalıklı)."""
    user = get_user_by_id(user_id)
    if not user:
        return []

    # Süper admin tüm projeleri görür
    if user.get('is_superadmin'):
        return db.execute_query('SELECT * FROM projects ORDER BY name')

    org_id = user.get('org_id')
    user_role = user.get('role')

    # Org admin kendi organizasyonundaki tüm projeleri görür
    if user_role == 'admin':
        return db.execute_query(
            'SELECT * FROM projects WHERE org_id = ? OR org_id IS NULL ORDER BY name',
            [org_id]
        )

    team_ids = get_user_team_ids(user_id)
    team_placeholders = ','.join('?' for _ in team_ids) if team_ids else 'NULL'

    if user_role == 'developer':
        # Sahip olduğu + paylaşılan + ekibine atanmış projeler
        query = f'''
            SELECT DISTINCT p.* FROM projects p
            LEFT JOIN project_permissions pp ON p.id = pp.project_id
            WHERE (p.admin_id = ? OR pp.user_id = ? OR p.team_id IN ({team_placeholders}))
              AND (p.org_id = ? OR p.org_id IS NULL)
            ORDER BY p.name
        '''
        params = [user_id, user_id] + team_ids + [org_id]
        return db.execute_query(query, params)

    if user_role == 'analyzer':
        # Paylaşılan + ekibine atanmış projeler
        query = f'''
            SELECT DISTINCT p.* FROM projects p
            LEFT JOIN project_permissions pp ON p.id = pp.project_id
            WHERE (pp.user_id = ? OR p.team_id IN ({team_placeholders}))
              AND (p.org_id = ? OR p.org_id IS NULL)
            ORDER BY p.name
        '''
        params = [user_id] + team_ids + [org_id]
        return db.execute_query(query, params)

    return []

def get_project_users(project_id):
    """Get all users with access to a project"""
    # Get owner
    owner_result = db.execute_query(
        'SELECT u.id, u.username, u.role FROM projects p JOIN users u ON p.admin_id = u.id WHERE p.id = ?',
        [project_id]
    )
    
    # Get users with shared access
    shared_result = db.execute_query(
        'SELECT u.id, u.username, u.role, pp.read_only FROM project_permissions pp JOIN users u ON pp.user_id = u.id WHERE pp.project_id = ?',
        [project_id]
    )
    
    users = []
    if owner_result:
        user_dict = dict(owner_result[0])
        user_dict['is_owner'] = True
        user_dict['read_only'] = False
        users.append(user_dict)
    
    for row in shared_result:
        user_dict = dict(row)
        user_dict['is_owner'] = False
        users.append(user_dict)
    
    return users
