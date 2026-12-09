import unittest
import uuid

from backend.app import app
from backend.database import db
from backend.password_utils import hash_password


class TestOrganizations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        resp = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert resp.status_code == 200, resp.data

    def setUp(self):
        self.slug = 'test-org-' + uuid.uuid4().hex[:8]
        self.org_id = None

    def tearDown(self):
        if self.org_id:
            db.execute_update('DELETE FROM user_organizations WHERE org_id = ?', (self.org_id,))
            db.execute_update('DELETE FROM organizations WHERE id = ?', (self.org_id,))

    def test_list_orgs(self):
        resp = self.client.get('/api/orgs')
        self.assertEqual(resp.status_code, 200)
        self.assertIsInstance(resp.get_json(), list)

    def test_create_get_update_select_org(self):
        resp = self.client.post('/api/orgs', json={'name': 'Test Org', 'slug': self.slug})
        self.assertEqual(resp.status_code, 201)
        self.org_id = resp.get_json()['id']

        resp = self.client.get(f'/api/orgs/{self.org_id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['slug'], self.slug)

        resp = self.client.put(f'/api/orgs/{self.org_id}', json={'name': 'Test Org 2'})
        self.assertEqual(resp.status_code, 200)

        resp = self.client.post(f'/api/orgs/{self.org_id}/select')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['active_org_id'], self.org_id)

    def test_create_org_requires_name_and_slug(self):
        resp = self.client.post('/api/orgs', json={'name': 'x'})
        self.assertEqual(resp.status_code, 400)

    def test_duplicate_slug_conflict(self):
        resp = self.client.post('/api/orgs', json={'name': 'A', 'slug': self.slug})
        self.assertEqual(resp.status_code, 201)
        self.org_id = resp.get_json()['id']
        resp = self.client.post('/api/orgs', json={'name': 'B', 'slug': self.slug})
        self.assertEqual(resp.status_code, 409)

    def test_non_superadmin_cannot_create_org(self):
        username = 'orguser-' + uuid.uuid4().hex[:8]
        user_id = db.execute_insert(
            'INSERT INTO users (username, password, role, org_id, is_superadmin) VALUES (?, ?, ?, 1, 0)',
            (username, hash_password('test1234'), 'developer'),
        )
        try:
            client = app.test_client()
            resp = client.post('/api/users/login', json={'username': username, 'password': 'test1234'})
            self.assertEqual(resp.status_code, 200)
            resp = client.post('/api/orgs', json={'name': 'X', 'slug': self.slug})
            self.assertEqual(resp.status_code, 403)
        finally:
            for table in ('user_sessions', 'user_settings', 'audit_logs', 'user_marks',
                          'project_permissions', 'user_organizations', 'team_members',
                          'password_resets', 'project_locks'):
                db.execute_update(f'DELETE FROM {table} WHERE user_id = ?', (user_id,))
            db.execute_update('DELETE FROM users WHERE id = ?', (user_id,))


if __name__ == '__main__':
    unittest.main()
