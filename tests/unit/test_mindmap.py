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
        self.file_ids = [
            db.execute_insert(
                '''INSERT INTO source_files
                   (project_id, file_path, file_name, language, content)
                   VALUES (?, ?, ?, ?, ?)''',
                (self.project_id, 'app/auth/login.py', 'login.py', 'python',
                 'from flask import Flask\nimport postgresql\n'),
            ),
            db.execute_insert(
                '''INSERT INTO source_files
                   (project_id, file_path, file_name, language, content)
                   VALUES (?, ?, ?, ?, ?)''',
                (self.project_id, 'app/project/service.py', 'service.py', 'python',
                 'from app.auth.login import login\nimport org.hibernate.Session\n'),
            ),
        ]
        self.function_ids = []
        summaries = [
            ('login', 'AuthService', 'Kullanıcı kimlik doğrulama ve oturum açma işlemi yapar.'),
            ('logout', 'AuthService', 'Kullanıcı oturumunu kapatır ve token temizler.'),
            ('validate_token', 'AuthService', 'Kimlik doğrulama token değerini doğrular.'),
            ('create_project', 'ProjectService', 'Yeni proje kaydı oluşturur.'),
            ('update_project', 'ProjectService', 'Proje bilgilerini günceller.'),
        ]
        for index, (name, class_name, summary) in enumerate(summaries):
            fid = db.execute_insert(
                '''INSERT INTO functions
                   (project_id, file_id, function_name, function_type, class_name,
                    package_name, ai_summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (self.project_id, self.file_ids[index % 2], name, 'method', class_name,
                 'app.auth', summary),
            )
            self.function_ids.append(fid)

        db.execute_insert(
            '''INSERT INTO entry_points
               (project_id, function_id, entry_type, description)
               VALUES (?, ?, ?, ?)''',
            (self.project_id, self.function_ids[0], 'service', 'test entry'),
        )
        for caller_index, callee_index in ((0, 2), (1, 2), (3, 4)):
            db.execute_insert(
                '''INSERT INTO function_calls
                   (project_id, caller_function_id, callee_function_id, call_type)
                   VALUES (?, ?, ?, ?)''',
                (self.project_id, self.function_ids[caller_index],
                 self.function_ids[callee_index], 'unqualified_call'),
            )

    def tearDown(self):
        db.execute_update('DELETE FROM function_calls WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM entry_points WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM functions WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM source_files WHERE project_id = ?', (self.project_id,))
        db.execute_update('DELETE FROM projects WHERE id = ?', (self.project_id,))

    def test_services_mode(self):
        resp = self.client.get(
            f'/api/mindmap/project/{self.project_id}/?mode=services'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'services')
        service_nodes = [n for n in data['nodes'] if n['type'] == 'service']
        self.assertGreaterEqual(len(service_nodes), 2)
        labels = {n['label'] for n in service_nodes}
        self.assertTrue(labels & {'AuthService', 'ProjectService'})
        root_id = f'project:{self.project_id}'
        linked = {e['target'] for e in data['edges'] if e['source'] == root_id}
        for node in service_nodes:
            self.assertEqual(node['parent'], root_id)
            self.assertIn(node['id'], linked)
        self.assertTrue(any(n['type'] in ('function', 'entry')
                            for n in data['nodes']))

    def test_flow_mode(self):
        resp = self.client.get(
            f'/api/mindmap/project/{self.project_id}/?mode=flow'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'flow')
        self.assertEqual(data['stats']['calls'], 3)
        self.assertGreater(data['stats']['edges'], 0)
        # Akış: tek kök, en fazla 20 adım, ana yol en az 2 adım.
        self.assertEqual(len(data['stats']['roots']), 1)
        self.assertLessEqual(data['stats']['shown_functions'], 20)
        self.assertGreaterEqual(data['stats']['main_path_length'], 2)
        self.assertTrue(any(node['meta'].get('is_root') for node in data['nodes']))
        self.assertTrue(any(node['meta'].get('is_main_path') for node in data['nodes']))
        self.assertTrue(any(edge.get('main') for edge in data['edges']))
        depth = {node['id']: node['meta']['depth'] for node in data['nodes']}
        node_ids = set(depth)
        for edge in data['edges']:
            self.assertIn(edge['source'], node_ids)
            self.assertIn(edge['target'], node_ids)
            # Akış kenarları yalnızca bir sonraki katmana gider.
            self.assertEqual(depth[edge['target']], depth[edge['source']] + 1)
            self.assertEqual(edge['type'], 'unqualified_call')

    def test_flow_alias_and_focus(self):
        resp = self.client.get(
            f'/api/mindmap/project/{self.project_id}/?mode=dependencies'
            f'&focus={self.function_ids[3]}&depth=1'
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'flow')
        self.assertEqual(data['stats']['roots'], [self.function_ids[3]])
        self.assertIn(f'fn:{self.function_ids[3]}', {n['id'] for n in data['nodes']})

    def test_technology_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=technology')
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'technology')
        labels = {node['label'] for node in data['nodes']}
        self.assertIn('Framework', labels)
        self.assertTrue(labels & {'Flask', 'Hibernate', 'PostgreSQL'})
        self.assertTrue(any(node['type'] == 'technology' for node in data['nodes']))
        # Kanıt dosyaları düğüm yapılmaz; kalabalık engellenir.
        self.assertFalse(any(node['type'] == 'file' for node in data['nodes']))

    def test_modules_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=modules')
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'modules')
        self.assertGreater(data['stats']['imports'], 0)
        self.assertTrue(any(edge['type'] == 'import' for edge in data['edges']))
        self.assertTrue(any(node['type'] == 'module' for node in data['nodes']))
        self.assertLessEqual(data['stats']['shown_files'], 12)
        self.assertFalse(any(node['type'] == 'package' for node in data['nodes']))

    def test_concepts_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=concepts')
        self.assertEqual(resp.status_code, 200, resp.data)
        data = resp.get_json()
        self.assertEqual(data['mode'], 'concepts')
        self.assertGreaterEqual(data['stats']['functions_with_summary'], 5)
        concept_nodes = [n for n in data['nodes'] if n['type'] == 'concept']
        self.assertGreater(len(concept_nodes), 0)
        # Sade tavanlar: en fazla 12 kavram, kavram başına en fazla 3 fonksiyon.
        self.assertLessEqual(len(concept_nodes), 12)
        fn_nodes = [n for n in data['nodes'] if n['type'] == 'function']
        self.assertLessEqual(len(fn_nodes), 12 * 3)
        # Tanıtıcı görünümlü yüzeyler kavram etiketi olmamalı.
        for node in concept_nodes:
            self.assertNotIn('_', node['label'])
        root_id = f'project:{self.project_id}'
        concept_ids = {n['id'] for n in concept_nodes}
        linked = {e['target'] for e in data['edges'] if e['source'] == root_id}
        self.assertTrue(concept_ids.issubset(linked))

    def test_invalid_mode(self):
        resp = self.client.get(f'/api/mindmap/project/{self.project_id}/?mode=structure')
        self.assertEqual(resp.status_code, 400)

    def test_missing_project(self):
        resp = self.client.get('/api/mindmap/project/99999999/?mode=dependencies')
        # Erişim denetimi proje varlığından önce çalışır; 403 de kabul edilir.
        self.assertIn(resp.status_code, (403, 404))

    def test_requires_login(self):
        anon = app.test_client()
        resp = anon.get(f'/api/mindmap/project/{self.project_id}/?mode=dependencies')
        self.assertIn(resp.status_code, (401, 403))


if __name__ == '__main__':
    unittest.main()
