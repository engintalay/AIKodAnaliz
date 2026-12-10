import unittest

from backend.app import app
from backend.database import db
from backend import permission_manager


class TestBackwardCompatibility(unittest.TestCase):
    """GELIS44: mevcut tek-org kurulumunun bozulmadigini dogrular."""

    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        resp = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert resp.status_code == 200, resp.data

    def test_default_org_seeded(self):
        rows = db.execute_query('SELECT * FROM organizations ORDER BY id')
        self.assertTrue(rows)
        self.assertEqual(rows[0]['id'], 1)
        self.assertTrue(rows[0]['slug'])

    def test_existing_projects_have_org(self):
        rows = db.execute_query('SELECT COUNT(*) AS c FROM projects WHERE org_id IS NULL')
        self.assertEqual(rows[0]['c'], 0)

    def test_schema_migrations_recorded(self):
        rows = db.execute_query('SELECT * FROM schema_migrations')
        self.assertTrue(rows)

    def test_admin_sees_all_projects(self):
        total = db.execute_query('SELECT COUNT(*) AS c FROM projects')[0]['c']
        visible = permission_manager.get_user_projects(1)
        self.assertEqual(len(visible), total)

    def test_legacy_project_permission_still_grants_access(self):
        project_id = db.execute_insert(
            '''INSERT INTO projects (name, description, admin_id, org_id, team_id, version)
               VALUES (?, ?, 1, 1, NULL, 1)''',
            ('__compat_project__', 'compat'),
        )
        try:
            # developer (id=2) baslangicta erisemez
            has_access, _ = permission_manager.check_user_project_access(2, project_id)
            self.assertFalse(has_access)

            db.execute_insert(
                '''INSERT INTO project_permissions (project_id, user_id, permission_level, read_only, granted_by)
                   VALUES (?, 2, 'read', 0, 1)''',
                (project_id,),
            )
            has_access, is_readonly = permission_manager.check_user_project_access(2, project_id)
            self.assertTrue(has_access)
            self.assertFalse(is_readonly)
        finally:
            db.execute_update('DELETE FROM project_permissions WHERE project_id = ?', (project_id,))
            db.execute_update('DELETE FROM projects WHERE id = ?', (project_id,))

    def test_legacy_project_without_org_visible_to_admin(self):
        project_id = db.execute_insert(
            '''INSERT INTO projects (name, description, admin_id, org_id, team_id, version)
               VALUES (?, ?, 1, NULL, NULL, 1)''',
            ('__compat_legacy_project__', 'legacy'),
        )
        try:
            has_access, is_readonly = permission_manager.check_user_project_access(1, project_id)
            self.assertTrue(has_access)
            self.assertFalse(is_readonly)
        finally:
            db.execute_update('DELETE FROM projects WHERE id = ?', (project_id,))


if __name__ == '__main__':
    unittest.main()
