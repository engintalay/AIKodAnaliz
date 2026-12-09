import sqlite3
import os
from datetime import datetime
from config.config import (
    DATABASE_PATH,
    AI_PROVIDER,
    LMSTUDIO_API_URL,
    AI_API_KEY,
    EMBEDDING_MODEL as DEFAULT_EMBEDDING_MODEL,
    EMBEDDING_API_URL,
    EMBEDDING_API_KEY,
    LMSTUDIO_DEFAULT_MODEL,
    CONTEXT_LIMIT_TOKENS,
    AI_SUMMARY_MAX_TOKENS,
    ADMIN_USERNAME,
    ADMIN_PASSWORD,
)
from backend.password_utils import hash_password, migrate_plaintext_passwords

class Database:
    def __init__(self):
        self.db_path = DATABASE_PATH
        self.connection_timeout = 30
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _connect(self):
        """Create a configured sqlite connection for better concurrency handling."""
        conn = sqlite3.connect(self.db_path, timeout=self.connection_timeout)
        self._apply_pragmas(conn)
        return conn

    def _apply_pragmas(self, conn):
        """Apply SQLite pragmas to reduce locking and improve write concurrency."""
        cursor = conn.cursor()
        cursor.execute('PRAGMA journal_mode = WAL')
        cursor.execute('PRAGMA busy_timeout = 30000')
        cursor.execute('PRAGMA synchronous = NORMAL')
        cursor.execute('PRAGMA foreign_keys = ON')
    
    def _init_db(self):
        """Initialize database schema"""
        with self._connect() as conn:
            cursor = conn.cursor()
            
            # Users table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    password TEXT NOT NULL,
                    role TEXT DEFAULT 'analyzer',
                    full_name TEXT,
                    email TEXT,
                    is_active BOOLEAN DEFAULT 1,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Projects table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    description TEXT,
                    upload_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    admin_id INTEGER,
                    external_analysis_enabled INTEGER DEFAULT 1,
                    external_max_functions INTEGER DEFAULT 2000,
                    FOREIGN KEY (admin_id) REFERENCES users(id)
                )
            ''')
            
            # Source files table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS source_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    language TEXT,
                    content TEXT,
                    hash TEXT,
                    is_external INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    UNIQUE(project_id, file_path)
                )
            ''')
            
            # Functions table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS functions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    file_id INTEGER NOT NULL,
                    function_name TEXT NOT NULL,
                    function_type TEXT,
                    start_line INTEGER,
                    end_line INTEGER,
                    signature TEXT,
                    parameters TEXT,
                    return_type TEXT,
                    description TEXT,
                    ai_summary TEXT,
                    class_name TEXT,
                    package_name TEXT,
                    is_external INTEGER DEFAULT 0,
                    external_source TEXT,
                    external_kind TEXT,
                    summary_pending INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    FOREIGN KEY (file_id) REFERENCES source_files(id)
                )
            ''')
            
            # Function calls/dependencies table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS function_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    caller_function_id INTEGER NOT NULL,
                    callee_function_id INTEGER NOT NULL,
                    call_type TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    FOREIGN KEY (caller_function_id) REFERENCES functions(id),
                    FOREIGN KEY (callee_function_id) REFERENCES functions(id)
                )
            ''')
            
            # Entry points table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS entry_points (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    function_id INTEGER NOT NULL,
                    entry_type TEXT,
                    description TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    FOREIGN KEY (function_id) REFERENCES functions(id)
                )
            ''')
            
            # User comments/marks table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_marks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    function_id INTEGER,
                    user_id INTEGER NOT NULL,
                    mark_type TEXT,
                    comment TEXT,
                    status TEXT DEFAULT 'open',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    FOREIGN KEY (function_id) REFERENCES functions(id),
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
            ''')
            
            # Version history table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS version_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_id INTEGER NOT NULL,
                    version INTEGER,
                    content TEXT,
                    changes_summary TEXT,
                    created_by INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (file_id) REFERENCES source_files(id),
                    FOREIGN KEY (created_by) REFERENCES users(id)
                )
            ''')
            
            # AI settings table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS ai_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    setting_name TEXT UNIQUE NOT NULL,
                    setting_value TEXT,
                    data_type TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Project Permissions table - Developer/Analyzer access to projects
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS project_permissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    permission_level TEXT DEFAULT 'read',
                    read_only BOOLEAN DEFAULT 1,
                    granted_by INTEGER,
                    granted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id),
                    FOREIGN KEY (user_id) REFERENCES users(id),
                    FOREIGN KEY (granted_by) REFERENCES users(id),
                    UNIQUE(project_id, user_id)
                )
            ''')
            
            # User Settings table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL UNIQUE,
                    theme TEXT DEFAULT 'light',
                    notifications_enabled BOOLEAN DEFAULT 1,
                    items_per_page INTEGER DEFAULT 20,
                    default_filter TEXT,
                    ai_api_url TEXT,
                    ai_api_key TEXT,
                    ai_model TEXT,
                    preferences TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
            ''')

            # Audit logs table - tracks all user actions
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    username TEXT,
                    action TEXT NOT NULL,
                    resource_type TEXT,
                    resource_id INTEGER,
                    details TEXT,
                    ip_address TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id)
                )
            ''')

            # FTS5 full-text search index for functions (GELIS4)
            cursor.execute('''
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_functions
                USING fts5(
                    function_id UNINDEXED,
                    function_name,
                    class_name,
                    package_name,
                    ai_summary,
                    file_name,
                    tokenize = "unicode61"
                )
            ''')

            # Embedding vectors table for semantic search (GELIS4)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS function_embeddings (
                    function_id  INTEGER PRIMARY KEY,
                    project_id   INTEGER NOT NULL,
                    embedding    TEXT NOT NULL,
                    model_name   TEXT,
                    indexed_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (function_id) REFERENCES functions(id) ON DELETE CASCADE,
                    FOREIGN KEY (project_id)  REFERENCES projects(id)  ON DELETE CASCADE
                )
            ''')

            # Project Documents table for RAG and external files (GELIS8)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS project_documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    document_type TEXT,
                    file_size INTEGER,
                    content TEXT,
                    extracted_text TEXT,
                    source_folder TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            ''')

            # DALMap files table (GELIS9)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS dalmap_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    file_name TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    raw_xml TEXT,
                    tables_json TEXT,
                    mappings_json TEXT,
                    sections_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS doc_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    file_name TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    embedding TEXT,
                    model_name TEXT,
                    page_start INTEGER,
                    page_end INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
                    UNIQUE(project_id, file_name, chunk_index)
                )
            ''')

            # GELIS10: security scan findings
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS security_findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    function_id INTEGER,
                    severity TEXT NOT NULL,
                    category TEXT,
                    title TEXT NOT NULL,
                    description TEXT,
                    line_hint TEXT,
                    recommendation TEXT,
                    source TEXT DEFAULT 'static',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
                    FOREIGN KEY (function_id) REFERENCES functions(id) ON DELETE CASCADE
                )
            ''')

            # GELIS39: Organizasyon / ekip / davet / kilit tabloları
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS organizations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    slug TEXT UNIQUE NOT NULL,
                    is_active BOOLEAN DEFAULT 1,
                    allow_self_registration BOOLEAN DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_organizations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    org_id INTEGER NOT NULL,
                    org_role TEXT DEFAULT 'member',
                    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                    FOREIGN KEY (org_id) REFERENCES organizations(id) ON DELETE CASCADE,
                    UNIQUE(user_id, org_id)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS teams (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    description TEXT,
                    created_by INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (org_id) REFERENCES organizations(id) ON DELETE CASCADE,
                    FOREIGN KEY (created_by) REFERENCES users(id),
                    UNIQUE(org_id, name)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS team_members (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    team_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    team_role TEXT DEFAULT 'member',
                    joined_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE CASCADE,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                    UNIQUE(team_id, user_id)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS invitations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id INTEGER NOT NULL,
                    email TEXT,
                    username TEXT,
                    role TEXT DEFAULT 'analyzer',
                    team_id INTEGER,
                    token TEXT UNIQUE NOT NULL,
                    invited_by INTEGER,
                    expires_at TIMESTAMP,
                    accepted_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (org_id) REFERENCES organizations(id) ON DELETE CASCADE,
                    FOREIGN KEY (team_id) REFERENCES teams(id) ON DELETE SET NULL,
                    FOREIGN KEY (invited_by) REFERENCES users(id)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS password_resets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token TEXT UNIQUE NOT NULL,
                    expires_at TIMESTAMP,
                    used_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS project_locks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL UNIQUE,
                    user_id INTEGER NOT NULL,
                    acquired_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS org_ai_settings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    org_id INTEGER NOT NULL,
                    setting_name TEXT NOT NULL,
                    setting_value TEXT,
                    data_type TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (org_id) REFERENCES organizations(id) ON DELETE CASCADE,
                    UNIQUE(org_id, setting_name)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            # GELIS41: oturum takibi (listeleme/iptal)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS user_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    session_token TEXT UNIQUE NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    revoked_at TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            ''')

            # FTS5 for document search (GELIS8)
            cursor.execute('''
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_documents
                USING fts5(
                    document_id UNINDEXED,
                    file_name,
                    document_type,
                    extracted_text,
                    tokenize = "unicode61"
                )
            ''')

            # Backward-compatible migration for existing databases
            cursor.execute("PRAGMA table_info(user_settings)")
            existing_columns = {row[1] for row in cursor.fetchall()}
            if 'ai_api_url' not in existing_columns:
                cursor.execute('ALTER TABLE user_settings ADD COLUMN ai_api_url TEXT')
            if 'ai_api_key' not in existing_columns:
                cursor.execute('ALTER TABLE user_settings ADD COLUMN ai_api_key TEXT')
            if 'ai_model' not in existing_columns:
                cursor.execute('ALTER TABLE user_settings ADD COLUMN ai_model TEXT')

            # Migration: Add updated_at column to functions table if not exists
            cursor.execute("PRAGMA table_info(functions)")
            func_columns = {row[1] for row in cursor.fetchall()}
            if 'updated_at' not in func_columns:
                cursor.execute('ALTER TABLE functions ADD COLUMN updated_at TIMESTAMP')

            # Migration (GELIS29): harici/bağımlılık fonksiyonları
            if 'is_external' not in func_columns:
                cursor.execute('ALTER TABLE functions ADD COLUMN is_external INTEGER DEFAULT 0')
            if 'external_source' not in func_columns:
                cursor.execute('ALTER TABLE functions ADD COLUMN external_source TEXT')
            if 'external_kind' not in func_columns:
                cursor.execute('ALTER TABLE functions ADD COLUMN external_kind TEXT')
            if 'summary_pending' not in func_columns:
                cursor.execute('ALTER TABLE functions ADD COLUMN summary_pending INTEGER DEFAULT 0')

            cursor.execute("PRAGMA table_info(source_files)")
            source_columns = {row[1] for row in cursor.fetchall()}
            if 'is_external' not in source_columns:
                cursor.execute('ALTER TABLE source_files ADD COLUMN is_external INTEGER DEFAULT 0')

            # Migration (GELIS29): proje bazlı harici analiz ayarları
            cursor.execute("PRAGMA table_info(projects)")
            project_columns = {row[1] for row in cursor.fetchall()}
            if 'external_analysis_enabled' not in project_columns:
                cursor.execute('ALTER TABLE projects ADD COLUMN external_analysis_enabled INTEGER DEFAULT 1')
            if 'external_max_functions' not in project_columns:
                cursor.execute('ALTER TABLE projects ADD COLUMN external_max_functions INTEGER DEFAULT 2000')

            cursor.execute("PRAGMA table_info(doc_chunks)")
            doc_chunk_columns = {row[1] for row in cursor.fetchall()}
            if 'page_start' not in doc_chunk_columns:
                cursor.execute('ALTER TABLE doc_chunks ADD COLUMN page_start INTEGER')
            if 'page_end' not in doc_chunk_columns:
                cursor.execute('ALTER TABLE doc_chunks ADD COLUMN page_end INTEGER')

            # Add sections_json to dalmap_files if missing (GELIS9)
            cursor.execute("PRAGMA table_info(dalmap_files)")
            dalmap_columns = {row[1] for row in cursor.fetchall()}
            if 'sections_json' not in dalmap_columns:
                cursor.execute('ALTER TABLE dalmap_files ADD COLUMN sections_json TEXT')

            # ---- GELIS39: additive kolonlar (DROP/RENAME yok) ----
            cursor.execute("PRAGMA table_info(users)")
            user_columns = {row[1] for row in cursor.fetchall()}
            if 'org_id' not in user_columns:
                cursor.execute('ALTER TABLE users ADD COLUMN org_id INTEGER')
            if 'is_superadmin' not in user_columns:
                cursor.execute('ALTER TABLE users ADD COLUMN is_superadmin INTEGER DEFAULT 0')

            cursor.execute("PRAGMA table_info(projects)")
            project_columns = {row[1] for row in cursor.fetchall()}
            if 'org_id' not in project_columns:
                cursor.execute('ALTER TABLE projects ADD COLUMN org_id INTEGER')
            if 'team_id' not in project_columns:
                cursor.execute('ALTER TABLE projects ADD COLUMN team_id INTEGER')
            if 'version' not in project_columns:
                cursor.execute('ALTER TABLE projects ADD COLUMN version INTEGER DEFAULT 1')

            cursor.execute("PRAGMA table_info(audit_logs)")
            audit_columns = {row[1] for row in cursor.fetchall()}
            if 'org_id' not in audit_columns:
                cursor.execute('ALTER TABLE audit_logs ADD COLUMN org_id INTEGER')

            # Create demo users if not exist
            cursor.execute("SELECT COUNT(*) FROM users WHERE username = ?", (ADMIN_USERNAME,))
            if cursor.fetchone()[0] == 0:
                # Admin user (kimlik bilgileri env'den: ADMIN_USERNAME / ADMIN_PASSWORD)
                cursor.execute('''
                    INSERT INTO users (username, password, role, full_name, email, is_active)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (ADMIN_USERNAME, hash_password(ADMIN_PASSWORD), "admin", "Admin Kullanıcı", "admin@aikodanaliz.local", 1))

                # Demo developer user
                cursor.execute('''
                    INSERT INTO users (username, password, role, full_name, email, is_active)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', ("developer", hash_password("dev123"), "developer", "Geliştirici Kullanıcı", "dev@aikodanaliz.local", 1))

                # Demo analyzer user
                cursor.execute('''
                    INSERT INTO users (username, password, role, full_name, email, is_active)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', ("analyzer", hash_password("analyzer123"), "analyzer", "Analizci Kullanıcı", "analyzer@aikodanaliz.local", 1))

                # Create default settings for demo users
                for username in [ADMIN_USERNAME, "developer", "analyzer"]:
                    cursor.execute("SELECT id FROM users WHERE username = ?", (username,))
                    user_id = cursor.fetchone()[0]
                    cursor.execute('''
                        INSERT INTO user_settings (user_id, theme, notifications_enabled, items_per_page)
                        VALUES (?, ?, ?, ?)
                    ''', (user_id, "light", 1, 20))
                
                # Initialize AI settings with default values
                default_settings = [
                    ('provider', AI_PROVIDER or 'lmstudio', 'string'),
                    ('api_url', LMSTUDIO_API_URL or 'http://localhost:1234/v1', 'string'),
                    ('api_key', AI_API_KEY or '', 'string'),
                    ('temperature', '0.7', 'float'),
                    ('top_p', '0.9', 'float'),
                    ('max_tokens', '1000', 'integer'),
                    ('timeout', '30', 'integer'),
                    ('frequency_penalty', '0', 'float'),
                    ('presence_penalty', '0', 'float'),
                    ('retry_count', '3', 'integer'),
                    ('model_name', LMSTUDIO_DEFAULT_MODEL or '', 'string'),
                    ('context_limit', str(CONTEXT_LIMIT_TOKENS), 'integer'),
                    ('embedding_model', DEFAULT_EMBEDDING_MODEL, 'string'),
                    ('embedding_api_url', EMBEDDING_API_URL or '', 'string'),
                    ('embedding_api_key', EMBEDDING_API_KEY or '', 'string'),
                    ('summary_max_tokens', str(AI_SUMMARY_MAX_TOKENS), 'integer'),
                ]
                for setting_name, setting_value, data_type in default_settings:
                    cursor.execute('''
                        INSERT OR IGNORE INTO ai_settings (setting_name, setting_value, data_type)
                        VALUES (?, ?, ?)
                    ''', (setting_name, setting_value, data_type))

            # Ensure provider setting exists for existing databases too.
            cursor.execute('''
                INSERT OR IGNORE INTO ai_settings (setting_name, setting_value, data_type)
                VALUES (?, ?, ?)
            ''', ('provider', AI_PROVIDER or 'lmstudio', 'string'))

            cursor.execute('''
                INSERT OR IGNORE INTO ai_settings (setting_name, setting_value, data_type)
                VALUES (?, ?, ?)
            ''', ('api_url', LMSTUDIO_API_URL or 'http://localhost:1234/v1', 'string'))

            # API key + embedding (GELIS23) defaults for existing databases too.
            for setting_name, setting_value, data_type in [
                ('api_key', AI_API_KEY or '', 'string'),
                ('model_name', LMSTUDIO_DEFAULT_MODEL or '', 'string'),
                ('context_limit', str(CONTEXT_LIMIT_TOKENS), 'integer'),
                ('embedding_model', DEFAULT_EMBEDDING_MODEL, 'string'),
                ('embedding_api_url', EMBEDDING_API_URL or '', 'string'),
                ('embedding_api_key', EMBEDDING_API_KEY or '', 'string'),
                ('summary_max_tokens', str(AI_SUMMARY_MAX_TOKENS), 'integer'),
            ]:
                cursor.execute('''
                    INSERT OR IGNORE INTO ai_settings (setting_name, setting_value, data_type)
                    VALUES (?, ?, ?)
                ''', (setting_name, setting_value, data_type))

            # DZT-12: eski düz metin parolaları hash'e çevir (idempotent)
            migrate_plaintext_passwords(cursor)

            # ---- GELIS39: varsayılan organizasyon + "Genel" ekibi seed ----
            self._seed_default_org(cursor)

            conn.commit()
    
    def _seed_default_org(self, cursor):
        """GELIS39: Varsayılan organizasyon ve 'Genel' ekibini oluşturur.

        Idempotenttir. Mevcut kullanıcıları ve projeleri varsayılan organizasyona
        bağlar. Satır sayıları migration öncesi/sonrası doğrulanır.
        """
        # Migration öncesi sayılar
        cursor.execute("SELECT COUNT(*) FROM users")
        users_before = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM projects")
        projects_before = cursor.fetchone()[0]

        # Varsayılan organizasyon
        cursor.execute("SELECT id FROM organizations WHERE slug = ?", ('default',))
        row = cursor.fetchone()
        if row:
            org_id = row[0]
        else:
            cursor.execute('''
                INSERT INTO organizations (name, slug, is_active, allow_self_registration)
                VALUES (?, ?, 1, 0)
            ''', ('Varsayılan Organizasyon', 'default'))
            org_id = cursor.lastrowid

        # Varsayılan "Genel" ekibi
        cursor.execute("SELECT id FROM teams WHERE org_id = ? AND name = ?", (org_id, 'Genel'))
        row = cursor.fetchone()
        if row:
            team_id = row[0]
        else:
            cursor.execute('''
                INSERT INTO teams (org_id, name, description)
                VALUES (?, ?, ?)
            ''', (org_id, 'Genel', 'Varsayılan ekip'))
            team_id = cursor.lastrowid

        # Org'suz kullanıcıları varsayılan org'a bağla
        cursor.execute("SELECT id, role FROM users WHERE org_id IS NULL")
        for user_id, role in cursor.fetchall():
            cursor.execute("UPDATE users SET org_id = ? WHERE id = ?", (org_id, user_id))
            cursor.execute('''
                INSERT OR IGNORE INTO user_organizations (user_id, org_id, org_role)
                VALUES (?, ?, ?)
            ''', (user_id, org_id, 'org_admin' if role == 'admin' else 'member'))
            # Admin kullanıcıyı süper admin yap (ilk kurulumda)
            if role == 'admin':
                cursor.execute("UPDATE users SET is_superadmin = 1 WHERE id = ?", (user_id,))

        # Org'suz projeleri varsayılan org + Genel ekibine bağla
        cursor.execute("SELECT id FROM projects WHERE org_id IS NULL")
        for (project_id,) in cursor.fetchall():
            cursor.execute(
                "UPDATE projects SET org_id = ?, team_id = ?, version = COALESCE(version, 1) WHERE id = ?",
                (org_id, team_id, project_id)
            )

        # Org'suz audit kayıtlarını varsayılan org'a bağla
        cursor.execute("UPDATE audit_logs SET org_id = ? WHERE org_id IS NULL", (org_id,))

        # Migration sonrası doğrulama (kayıp olmamalı)
        cursor.execute("SELECT COUNT(*) FROM users")
        users_after = cursor.fetchone()[0]
        cursor.execute("SELECT COUNT(*) FROM projects")
        projects_after = cursor.fetchone()[0]
        if users_after < users_before or projects_after < projects_before:
            raise RuntimeError(
                f"GELIS39 migration satır kaybı: users {users_before}->{users_after}, "
                f"projects {projects_before}->{projects_after}"
            )

        # Migration kaydı
        cursor.execute('''
            INSERT OR IGNORE INTO schema_migrations (version) VALUES (?)
        ''', ('GELIS39_default_org',))

    def get_connection(self):
        """Get database connection"""
        conn = self._connect()
        conn.row_factory = sqlite3.Row
        return conn
    
    def execute_query(self, query, params=None):
        """Execute SELECT query"""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            return cursor.fetchall()
    
    def execute_insert(self, query, params=None):
        """Execute INSERT query"""
        with self._connect() as conn:
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            conn.commit()
            return cursor.lastrowid
    
    def execute_update(self, query, params=None):
        """Execute UPDATE query"""
        with self._connect() as conn:
            cursor = conn.cursor()
            if params:
                cursor.execute(query, params)
            else:
                cursor.execute(query)
            conn.commit()
            return cursor.rowcount
    
    def execute_many(self, query, params_list):
        """Execute INSERT/UPDATE with multiple parameter sets (batch operation)"""
        with self._connect() as conn:
            cursor = conn.cursor()
            cursor.executemany(query, params_list)
            conn.commit()
            return cursor.rowcount

# Initialize database
db = Database()
# Initialize database
db = Database()


def reset_database():
    """Reset database to initial state - drop all tables and recreate"""
    import os
    
    # Close any existing connections
    if os.path.exists(Database().db_path):
        os.remove(Database().db_path)
    
    # Remove WAL files
    db_path = Database().db_path
    wal_path = db_path + "-wal"
    shm_path = db_path + "-shm"
    
    for path in [wal_path, shm_path]:
        if os.path.exists(path):
            os.remove(path)
    
    # Reinitialize database
    Database()
