import unittest
import uuid

from backend.app import app
from backend.database import db
from backend.password_utils import hash_password


class TestInvitations(unittest.TestCase):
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
        self.username = 'invite-' + uuid.uuid4().hex[:8]
        self.invitation_id = None

    def tearDown(self):
        db.execute_update('DELETE FROM invitations WHERE username = ?', (self.username,))

    def test_create_list_delete_invitation(self):
        resp = self.client.post(
            '/api/invitations',
            json={'username': self.username, 'role': 'analyzer', 'team_id': 1},
        )
        self.assertEqual(resp.status_code, 201)
        body = resp.get_json()
        self.invitation_id = body['id']
        self.assertTrue(body.get('token'))

        resp = self.client.get('/api/invitations')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(any(i['id'] == self.invitation_id for i in resp.get_json()))

        resp = self.client.delete(f'/api/invitations/{self.invitation_id}')
        self.assertEqual(resp.status_code, 200)
        self.invitation_id = None

    def test_create_requires_email_or_username(self):
        resp = self.client.post('/api/invitations', json={'role': 'analyzer'})
        self.assertEqual(resp.status_code, 400)

    def test_invalid_role_rejected(self):
        resp = self.client.post(
            '/api/invitations',
            json={'username': self.username, 'role': 'root'},
        )
        self.assertEqual(resp.status_code, 400)

    def test_accept_requires_token(self):
        resp = self.client.post('/api/invitations/accept', json={})
        self.assertEqual(resp.status_code, 400)

    def test_accept_invalid_token(self):
        resp = self.client.post(
            '/api/invitations/accept',
            json={'token': 'invalid-token-xyz'},
        )
        self.assertEqual(resp.status_code, 404)

    def test_accept_existing_user(self):
        # Mevcut bir hesap için davet kabulunde hesap oluşturulmaz.
        username = 'invitee-' + uuid.uuid4().hex[:8]
        user_id = db.execute_insert(
            'INSERT INTO users (username, password, role, org_id, is_superadmin) VALUES (?, ?, ?, 1, 0)',
            (username, hash_password('test1234'), 'analyzer'),
        )
        try:
            resp = self.client.post(
                '/api/invitations',
                json={'username': username, 'role': 'analyzer', 'team_id': 1},
            )
            self.assertEqual(resp.status_code, 201)
            token = resp.get_json()['token']
            resp = self.client.post('/api/invitations/accept', json={'token': token})
            self.assertEqual(resp.status_code, 200)
            self.assertIn('org_id', resp.get_json())
        finally:
            db.execute_update('DELETE FROM invitations WHERE username = ?', (username,))
            for table in ('user_sessions', 'user_settings', 'audit_logs', 'user_marks',
                          'project_permissions', 'user_organizations', 'team_members',
                          'password_resets', 'project_locks'):
                db.execute_update(f'DELETE FROM {table} WHERE user_id = ?', (user_id,))
            db.execute_update('DELETE FROM users WHERE id = ?', (user_id,))


if __name__ == '__main__':
    unittest.main()
