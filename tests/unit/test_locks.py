import unittest

from backend.app import app
from backend.database import db


class TestProjectLocks(unittest.TestCase):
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
        self.project_id = db.execute_insert(
            '''INSERT INTO projects (name, description, admin_id, org_id, team_id, version)
               VALUES (?, ?, 1, 1, 1, 1)''',
            ('__lock_test_project__', 'lock test'),
        )
        db.execute_update('DELETE FROM project_locks WHERE project_id = ?', (self.project_id,))

    def tearDown(self):
        db.execute_update('DELETE FROM project_locks WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM projects WHERE id = ?', (self.project_id,))

    def test_acquire_and_release_lock(self):
        resp = self.client.post(f'/api/projects/{self.project_id}/lock')
        self.assertEqual(resp.status_code, 200)
        lock = resp.get_json()['lock']
        self.assertEqual(lock['project_id'], self.project_id)
        self.assertEqual(lock['user_id'], 1)

        resp = self.client.get(f'/api/projects/{self.project_id}/lock')
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(resp.get_json()['lock'])

        resp = self.client.delete(f'/api/projects/{self.project_id}/lock')
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(f'/api/projects/{self.project_id}/lock')
        self.assertIsNone(resp.get_json()['lock'])

    def test_lock_conflict_with_other_user(self):
        db.execute_update(
            '''INSERT INTO project_locks (project_id, user_id, expires_at)
               VALUES (?, 2, datetime('now', '+5 minutes'))''',
            (self.project_id,),
        )
        resp = self.client.post(f'/api/projects/{self.project_id}/lock')
        self.assertEqual(resp.status_code, 409)
        self.assertEqual(resp.get_json()['lock']['user_id'], 2)

        # Baska kullanicinin kilidi birakilamaz
        resp = self.client.delete(f'/api/projects/{self.project_id}/lock')
        self.assertEqual(resp.status_code, 409)

    def test_heartbeat_requires_ownership(self):
        db.execute_update(
            '''INSERT INTO project_locks (project_id, user_id, expires_at)
               VALUES (?, 2, datetime('now', '+5 minutes'))''',
            (self.project_id,),
        )
        resp = self.client.post(f'/api/projects/{self.project_id}/lock/heartbeat')
        self.assertEqual(resp.status_code, 409)

    def test_optimistic_version_conflict(self):
        resp = self.client.put(
            f'/api/projects/{self.project_id}',
            json={'description': 'first', 'version': 1},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['version'], 2)

        resp = self.client.put(
            f'/api/projects/{self.project_id}',
            json={'description': 'stale', 'version': 1},
        )
        self.assertEqual(resp.status_code, 409)
        body = resp.get_json()
        self.assertTrue(body['conflict'])
        self.assertEqual(body['current_version'], 2)

    def test_update_without_version_still_works(self):
        resp = self.client.put(
            f'/api/projects/{self.project_id}',
            json={'description': 'no version'},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['version'], 2)


if __name__ == '__main__':
    unittest.main()
