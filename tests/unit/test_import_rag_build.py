"""GELIS22: import sonrası otomatik RAG indeks kurulumu testleri."""
import io
import json
import unittest
import uuid
import zipfile
from unittest.mock import patch

from backend.app import app
from backend.database import db


def _build_export_zip(name):
    metadata = {
        'project_id': 999,
        'project_name': name,
        'project_description': 'import rag test',
        'export_version': '1.0',
    }
    source_files = [{
        'id': 1,
        'file_path': 'src/app.py',
        'file_name': 'app.py',
        'language': 'python',
        'content': 'def hello():\n    return "ok"\n',
        'hash': 'abc',
    }]
    functions = [{
        'id': 10,
        'file_id': 1,
        'function_name': 'hello',
        'class_name': None,
        'package_name': None,
        'ai_summary': 'greets',
        'signature': 'def hello()',
    }]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode='w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('metadata.json', json.dumps(metadata))
        zf.writestr('source_files.json', json.dumps(source_files))
        zf.writestr('functions.json', json.dumps(functions))
    buf.seek(0)
    return buf


class TestImportRagBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        login = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

    def setUp(self):
        self.created_ids = []

    def tearDown(self):
        for pid in self.created_ids:
            db.execute_update('DELETE FROM function_calls WHERE project_id = ?', (pid,))
            db.execute_update('DELETE FROM function_embeddings WHERE project_id = ?', (pid,))
            db.execute_update('DELETE FROM functions WHERE project_id = ?', (pid,))
            db.execute_update('DELETE FROM source_files WHERE project_id = ?', (pid,))
            db.execute_update('DELETE FROM projects WHERE id = ?', (pid,))

    def _import(self, name):
        data = {
            'file': (_build_export_zip(name), 'export.aikodanaliz'),
        }
        response = self.client.post(
            '/api/projects/import', data=data, content_type='multipart/form-data'
        )
        if response.status_code == 201:
            self.created_ids.append(response.get_json()['project_id'])
        return response

    def test_import_triggers_fts_and_embeddings(self):
        name = f'rag-import-{uuid.uuid4().hex[:8]}'
        with patch('backend.routes.export_import.RagIndex.build_fts', return_value=42) as fts, \
             patch('backend.routes.export_import.RagIndex.build_embeddings_async') as emb:
            response = self._import(name)

        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['rag']['fts_indexed'], 42)
        self.assertTrue(payload['rag']['embeddings_started'])
        self.assertIsNone(payload['rag']['error'])

        new_id = payload['project_id']
        fts.assert_called_once_with(new_id)
        emb.assert_called_once()
        self.assertEqual(emb.call_args.args[0], new_id)
        self.assertIn('user_id', emb.call_args.kwargs)

    def test_import_succeeds_when_fts_build_fails(self):
        name = f'rag-import-fail-{uuid.uuid4().hex[:8]}'
        with patch('backend.routes.export_import.RagIndex.build_fts',
                   side_effect=RuntimeError('boom')), \
             patch('backend.routes.export_import.RagIndex.build_embeddings_async'):
            response = self._import(name)

        self.assertEqual(response.status_code, 201, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['rag']['fts_indexed'], 0)
        self.assertIn('FTS', payload['rag']['error'])


if __name__ == '__main__':
    unittest.main()
