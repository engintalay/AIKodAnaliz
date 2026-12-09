"""GELIS36: genel sohbet ucu (`POST /api/chat/general`) testleri.

Uç, kullanıcının erişebildiği tüm projeleri kapsayan SSE akışı döndürür.
LLM çağrısı ve bağlam üretimi mock'lanır; testler yalnızca uç davranışını
(kimlik doğrulama, doğrulama, akış biçimi) doğrular.
"""
import unittest
from unittest.mock import patch

from backend.app import app


class FakeAIClient:
    """Minimal LocalAIClient yerine geçen sahte istemci."""

    provider_display = 'FakeProvider'

    def __init__(self, user_id=None):
        self.user_id = user_id

    def rate_limit_remaining(self):
        return 0

    def wait_for_rate_limit(self):
        return 0

    def chat_stream(self, messages, system_prompt=None, max_tokens=None,
                    disable_thinking=False):
        yield 'Merhaba '
        yield 'dünya'


class TestGeneralChatRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        login = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

    def test_requires_login(self):
        anon = app.test_client()
        response = anon.post('/api/chat/general', json={'message': 'selam'})
        self.assertEqual(response.status_code, 401)

    def test_empty_message_returns_400(self):
        response = self.client.post('/api/chat/general', json={'message': '   '})
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_no_accessible_projects_returns_400(self):
        with patch('backend.routes.chat.get_user_projects', return_value=[]):
            response = self.client.post(
                '/api/chat/general', json={'message': 'selam'}
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_success_streams_tokens_and_done(self):
        with patch('backend.routes.chat.get_user_projects',
                   return_value=[{'id': 10, 'name': 'Test'}]):
            with patch('backend.routes.chat._build_context',
                       return_value=('sys', 'ctx', [])):
                with patch('backend.routes.chat.LocalAIClient', FakeAIClient):
                    response = self.client.post(
                        '/api/chat/general',
                        json={'message': 'selam', 'history': []},
                    )
                    body = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('text/event-stream', response.content_type)
        self.assertIn('data:[DONE]', body)
        self.assertIn('Merhaba ', body)
        self.assertIn('dünya', body)


if __name__ == '__main__':
    unittest.main()
