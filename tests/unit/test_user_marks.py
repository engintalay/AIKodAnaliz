"""DZT-18: İşaret (mark) ekleme ucu testleri.

Kapsam:
  - Oturumsuz istek 401 döner.
  - `user_id` istemciden değil oturumdan alınır (istemci başka bir id gönderse bile).
  - `function_id` istemciden gelen gerçek değerle kaydedilir (sabit 1 değil).
  - Eksik `function_id` / `comment` 400 döner.
  - GET /api/users/marks/<project_id> eklenen işareti doğru fonksiyon adıyla döner.
"""
import unittest

from backend.app import app
from backend.database import db


class TestUserMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        login = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

        admin = db.execute_query(
            "SELECT id FROM users WHERE username = 'admin' LIMIT 1"
        )
        assert admin, 'admin kullanıcısı bulunamadı'
        cls.admin_id = dict(admin[0])['id']

        rows = db.execute_query(
            'SELECT id, project_id, function_name FROM functions '
            'WHERE project_id = 10 ORDER BY id LIMIT 1'
        )
        assert rows, 'test fixture requires a function in project 10'
        row = dict(rows[0])
        cls.function_id = row['id']
        cls.project_id = row['project_id']
        cls.function_name = row['function_name']

    def tearDown(self):
        db.execute_update(
            'DELETE FROM user_marks WHERE project_id = ? AND comment LIKE ?',
            (self.project_id, 'DZT18-TEST-%'),
        )

    def test_requires_login(self):
        anon = app.test_client()
        response = anon.post('/api/users/marks', json={
            'project_id': self.project_id,
            'function_id': self.function_id,
            'comment': 'DZT18-TEST-anon',
        })
        self.assertEqual(response.status_code, 401)

    def test_user_id_comes_from_session(self):
        # İstemci kasten yanlış bir user_id gönderiyor; sunucu yok saymalı.
        response = self.client.post('/api/users/marks', json={
            'project_id': self.project_id,
            'function_id': self.function_id,
            'user_id': 999999,
            'mark_type': 'comment',
            'comment': 'DZT18-TEST-session-user',
        })
        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        mark_id = response.get_json()['mark_id']

        row = db.execute_query(
            'SELECT user_id, function_id FROM user_marks WHERE id = ?', (mark_id,)
        )
        stored = dict(row[0])
        self.assertEqual(stored['user_id'], self.admin_id)
        self.assertEqual(stored['function_id'], self.function_id)

    def test_function_id_is_not_hardcoded(self):
        response = self.client.post('/api/users/marks', json={
            'project_id': self.project_id,
            'function_id': self.function_id,
            'mark_type': 'comment',
            'comment': 'DZT18-TEST-function-id',
        })
        self.assertEqual(response.status_code, 201)
        mark_id = response.get_json()['mark_id']
        row = db.execute_query(
            'SELECT function_id FROM user_marks WHERE id = ?', (mark_id,)
        )
        self.assertEqual(dict(row[0])['function_id'], self.function_id)
        self.assertNotEqual(dict(row[0])['function_id'], 1)

    def test_missing_function_id_rejected(self):
        response = self.client.post('/api/users/marks', json={
            'project_id': self.project_id,
            'comment': 'DZT18-TEST-missing-fid',
        })
        self.assertEqual(response.status_code, 400)

    def test_missing_comment_rejected(self):
        response = self.client.post('/api/users/marks', json={
            'project_id': self.project_id,
            'function_id': self.function_id,
        })
        self.assertEqual(response.status_code, 400)

    def test_get_marks_returns_function_name(self):
        created = self.client.post('/api/users/marks', json={
            'project_id': self.project_id,
            'function_id': self.function_id,
            'mark_type': 'comment',
            'comment': 'DZT18-TEST-list',
        })
        self.assertEqual(created.status_code, 201)

        response = self.client.get(f'/api/users/marks/{self.project_id}')
        self.assertEqual(response.status_code, 200)
        marks = response.get_json()
        match = next(
            (m for m in marks if m.get('comment') == 'DZT18-TEST-list'), None
        )
        self.assertIsNotNone(match)
        self.assertEqual(match['function_id'], self.function_id)
        self.assertEqual(match['function_name'], self.function_name)
        self.assertEqual(match['user_id'], self.admin_id)


if __name__ == '__main__':
    unittest.main()
