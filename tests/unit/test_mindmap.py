import unittest

from backend.app import app
from backend.database import db


class TestMindMap(unittest.TestCase):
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
            ('__mindmap_test_project__', 'mindmap test'),
        )
        self.file_id = db.execute_insert(
            '''INSERT INTO source_files (project_id, file_path, file_name, language)
               VALUES (?, ?, ?, ?)''',
            (self.project_id, 'app/auth/login.py', 'login.py', 'python'),
        )
        self.function_ids = []
        summaries = [
            ('login', 'AuthService', 'Kullanıcı kimlik doğrulama ve oturum açma işlemi yapar.'),
            ('logout', 'AuthService', 'Kullanıcı oturumunu kapatır ve token temizler.'),
            ('validate_token', 'AuthService', 'Kimlik doğrulama token değerini doğrular.'),
            ('create_project', 'ProjectService', 'Yeni proje kaydı oluşturur.'),
            ('update_project', 'ProjectService', 'Proje bilgilerini günceller.'),
        ]
        for name, class_name, summary in summaries:
            fid = db.execute_insert(
                '''INSERT INTO functions
                   (project_id, file_id, function_name, function_type, class_name,
                    package_name, ai_summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (self.project_id, self.file_id, name, 'method', class_name,
                 'app.auth', summary),
            )
            self.function_ids.append(fid)

    def tearDown(self):
        db.execute_update('DELETE FROM functions WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM source_files WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM projects WHERE id = ?', (self.project_id,))

    def test_structure_mode(self):
        resp = self.client.get(
            f'/api/mindmap/project/{self.project_id}/?mode=structure&include_functions=1'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'structure')
        self.assertTrue(data['include_functions'])
        types = {node['type'] for node in data['nodes']}
        self.assertIn('project', types)
        self.assertIn('package', types)
        self.assertIn('file', types)
        self.assertIn('class', types)
        self.assertIn('function', types)
        self.assertEqual(data['stats']['functions'], 5)
        # Her kenarın iki ucu da düğüm kümesinde olmalı.
        node_ids = {node['id'] for node in data['nodes']}
        for edge in data['edges']:
            self.assertIn(edge['source'], node_ids)
            self.assertIn(edge['target'], node_ids)

    def test_concepts_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=concepts')
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'concepts')
        self.assertGreaterEqual(data['stats']['functions_with_summary'], 5)
        concept_nodes = [n for n in data['nodes'] if n['type'] == 'concept']
        self.assertGreater(len(concept_nodes), 0)
        # Kavram düğümleri proje köküne bağlı olmalı.
        root_id = f'project:{self.project_id}'
        concept_ids = {n['id'] for n in concept_nodes}
        linked = {e['target'] for e in data['edges'] if e['source'] == root_id}
        self.assertTrue(concept_ids.issubset(linked))

    def test_structure_mode_hides_functions_by_default(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=structure')
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertFalse(data['include_functions'])
        types = {node['type'] for node in data['nodes']}
        self.assertNotIn('function', types)
        self.assertEqual(data['stats']['shown_functions'], 0)
        self.assertEqual(data['stats']['functions'], 5)

    def test_invalid_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=bad')
        self.assertEqual(resp.status_code, 400)

    def test_missing_project(self):
        resp = self.client.get('/api/mindmap/project/99999999/?mode=structure')
        # Erişim denetimi proje varlığından önce çalışır; 403 de kabul edilir.
        self.assertIn(resp.status_code, (403, 404))

    def test_requires_login(self):
        anon = app.test_client()
        resp = anon.get(f'/api/mindmap/project/{self.project_id}/?mode=structure')
        self.assertIn(resp.status_code, (401, 403))


if __name__ == '__main__':
    unittest.main()
