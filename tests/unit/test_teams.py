import unittest
import uuid

from backend.app import app
from backend.database import db


class TestTeams(unittest.TestCase):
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
        self.name = 'Test Team ' + uuid.uuid4().hex[:8]
        self.team_id = None

    def tearDown(self):
        if self.team_id:
            db.execute_update('DELETE FROM team_members WHERE team_id = ?', (self.team_id,))
            db.execute_update('DELETE FROM teams WHERE id = ?', (self.team_id,))

    def test_create_list_get_delete_team(self):
        resp = self.client.post('/api/teams', json={'name': self.name, 'description': 'd'})
        self.assertEqual(resp.status_code, 201)
        self.team_id = resp.get_json()['id']

        resp = self.client.get('/api/teams')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(any(t['id'] == self.team_id for t in resp.get_json()))

        resp = self.client.get(f'/api/teams/{self.team_id}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()['name'], self.name)

        resp = self.client.delete(f'/api/teams/{self.team_id}')
        self.assertEqual(resp.status_code, 200)
        self.team_id = None

    def test_create_team_requires_name(self):
        resp = self.client.post('/api/teams', json={})
        self.assertEqual(resp.status_code, 400)

    def test_duplicate_team_name_conflict(self):
        resp = self.client.post('/api/teams', json={'name': self.name})
        self.assertEqual(resp.status_code, 201)
        self.team_id = resp.get_json()['id']
        resp = self.client.post('/api/teams', json={'name': self.name})
        self.assertEqual(resp.status_code, 409)

    def test_member_add_update_remove(self):
        resp = self.client.post('/api/teams', json={'name': self.name})
        self.team_id = resp.get_json()['id']

        resp = self.client.post(
            f'/api/teams/{self.team_id}/members',
            json={'user_id': 2, 'team_role': 'member'},
        )
        self.assertEqual(resp.status_code, 201)

        resp = self.client.get(f'/api/teams/{self.team_id}/members')
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(any(m['user_id'] == 2 for m in resp.get_json()))

        resp = self.client.put(
            f'/api/teams/{self.team_id}/members/2',
            json={'team_role': 'admin'},
        )
        self.assertEqual(resp.status_code, 200)

        resp = self.client.delete(f'/api/teams/{self.team_id}/members/2')
        self.assertEqual(resp.status_code, 200)

    def test_invalid_team_role_rejected(self):
        resp = self.client.post('/api/teams', json={'name': self.name})
        self.team_id = resp.get_json()['id']
        resp = self.client.post(
            f'/api/teams/{self.team_id}/members',
            json={'user_id': 2, 'team_role': 'superuser'},
        )
        self.assertEqual(resp.status_code, 400)


if __name__ == '__main__':
    unittest.main()
