import unittest

from backend.app import app


class TestAuthRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()

    def test_sessions_requires_login(self):
        resp = self.client.get('/api/auth/sessions')
        self.assertEqual(resp.status_code, 401)

    def test_password_reset_unknown_user_generic(self):
        resp = self.client.post(
            '/api/auth/password-reset/request',
            json={'identifier': 'no-such-user-xyz'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('message', resp.get_json())

    def test_password_reset_requires_identifier(self):
        resp = self.client.post('/api/auth/password-reset/request', json={})
        self.assertEqual(resp.status_code, 400)

    def test_password_reset_confirm_invalid_token(self):
        resp = self.client.post(
            '/api/auth/password-reset/confirm',
            json={'token': 'invalid-token', 'new_password': 'abcd'},
        )
        self.assertEqual(resp.status_code, 404)

    def test_self_register_disabled_by_default(self):
        from unittest.mock import patch
        from backend.routes import auth as auth_routes
        with patch.object(auth_routes, 'SELF_REGISTRATION_KEY', ''):
            resp = self.client.post(
                '/api/auth/register',
                json={'username': 'x', 'password': '1234'},
            )
            self.assertEqual(resp.status_code, 403)

    def test_invite_page_served(self):
        resp = self.client.get('/invite?token=abc')
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'inviteSection', resp.data)

    def test_invitation_accept_requires_token(self):
        resp = self.client.post('/api/invitations/accept', json={})
        self.assertEqual(resp.status_code, 400)

    def test_invitation_accept_invalid_token(self):
        resp = self.client.post(
            '/api/invitations/accept',
            json={'token': 'no-such-token-xyz'},
        )
        self.assertEqual(resp.status_code, 404)


if __name__ == '__main__':
    unittest.main()
