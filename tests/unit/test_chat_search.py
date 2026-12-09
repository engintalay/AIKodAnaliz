"""DZT-9: sohbet fonksiyon arama ucu regresyon testleri.

`GET /api/chat/project/<id>/search` daha önce tanımsız `_search_functions`
nedeniyle 500 veriyordu. Uç artık `RagIndex.search` üzerinden çalışmalı.
"""
import unittest

from backend.app import app


class TestChatSearchRoute(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        login = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

    def test_empty_query_returns_empty_list(self):
        response = self.client.get('/api/chat/project/10/search?q=')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), [])

    def test_query_returns_200_and_schema(self):
        response = self.client.get('/api/chat/project/10/search?q=cache')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertIsInstance(payload, list)
        if payload:
            item = payload[0]
            for key in ('name', 'file', 'project_id', 'project_name'):
                self.assertIn(key, item)

    def test_cross_project_query_returns_200(self):
        response = self.client.get('/api/chat/project/10/search?q=cache&cross_project=1')
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        self.assertIsInstance(response.get_json(), list)

    def test_requires_login(self):
        anon = app.test_client()
        response = anon.get('/api/chat/project/10/search?q=cache')
        self.assertIn(response.status_code, (401, 403))


if __name__ == '__main__':
    unittest.main()
