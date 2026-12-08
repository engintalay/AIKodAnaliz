"""GELIS35: Global arama testleri.

Kapsam:
  - RagIndex.search_global: FTS + LIKE birleşimi, sıralama, alan şeması
  - /api/search/global ucu: yetki, boş sorgu, sonuç şeması
"""
import unittest

import backend.rag_index as ri
from backend.app import app


class GlobalFakeDB:
    def __init__(self):
        self.captured = []

    def execute_query(self, sql, params=None):
        norm = ' '.join(sql.split())
        self.captured.append((norm, params))

        if 'bm25(fts_functions' in norm:
            return [(1, -9.0), (2, -3.0)]

        if 'LOWER(COALESCE(f.function_name' in norm:
            return [
                (2, 'SabitCacheNesneleri', 'Cache', 'p', 'cache summary', '', 'Cache.java'),
                (3, 'other', None, None, 'x', 'cache description', 'Other.java'),
            ]

        if 'FROM functions f' in norm and 'WHERE f.id IN' in norm:
            return [
                {'id': 1, 'function_name': 'getCache', 'class_name': 'A',
                 'package_name': 'p', 'ai_summary': 's', 'description': '',
                 'signature': '', 'file_name': 'A.java',
                 'project_id': 1, 'project_name': 'P1'},
                {'id': 2, 'function_name': 'SabitCacheNesneleri', 'class_name': 'Cache',
                 'package_name': 'p', 'ai_summary': 'cache summary', 'description': '',
                 'signature': '', 'file_name': 'Cache.java',
                 'project_id': 2, 'project_name': 'P2'},
                {'id': 3, 'function_name': 'other', 'class_name': None,
                 'package_name': None, 'ai_summary': 'x',
                 'description': 'cache description', 'signature': '',
                 'file_name': 'Other.java', 'project_id': 2, 'project_name': 'P2'},
            ]

        return []


class TestSearchGlobal(unittest.TestCase):
    def setUp(self):
        self.original_db = ri.db
        self.fake_db = GlobalFakeDB()
        ri.db = self.fake_db
        self.addCleanup(lambda: setattr(ri, 'db', self.original_db))

    def test_empty_query_returns_empty(self):
        self.assertEqual(ri.RagIndex.search_global('', [1, 2]), [])
        self.assertEqual(ri.RagIndex.search_global('   ', [1, 2]), [])

    def test_empty_projects_returns_empty(self):
        self.assertEqual(ri.RagIndex.search_global('cache', []), [])

    def test_results_are_ranked_and_enriched(self):
        results = ri.RagIndex.search_global('cache', [1, 2], limit=10)
        self.assertEqual([r['id'] for r in results], [1, 2, 3])
        self.assertEqual(results[0]['qualified_name'], 'A.getCache')
        self.assertEqual(results[1]['qualified_name'], 'Cache.SabitCacheNesneleri')
        self.assertGreaterEqual(results[0]['score'], results[1]['score'])
        self.assertGreaterEqual(results[1]['score'], results[2]['score'])
        for item in results:
            self.assertIn('project_name', item)
            self.assertIn('match_field', item)

    def test_like_pass_covers_description(self):
        results = ri.RagIndex.search_global('cache', [1, 2], limit=10)
        ids = {r['id'] for r in results}
        self.assertIn(3, ids)  # only matched via description

    def test_scope_is_passed_to_queries(self):
        ri.RagIndex.search_global('cache', [7, 8], limit=5)
        fts_calls = [c for c in self.fake_db.captured if 'bm25(fts_functions' in c[0]]
        self.assertTrue(fts_calls)
        self.assertIn(7, fts_calls[0][1])
        self.assertIn(8, fts_calls[0][1])


class TestGlobalSearchRoute(unittest.TestCase):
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
        response = anon.get('/api/search/global?q=cache')
        self.assertEqual(response.status_code, 401)

    def test_empty_query_returns_400(self):
        response = self.client.get('/api/search/global?q=')
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_search_returns_result_schema(self):
        response = self.client.get('/api/search/global?q=Cache&limit=5')
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['query'], 'Cache')
        self.assertIn('count', payload)
        self.assertIn('results', payload)
        self.assertIsInstance(payload['results'], list)
        if payload['results']:
            item = payload['results'][0]
            for key in ('id', 'function_name', 'qualified_name', 'project_id',
                        'project_name', 'score', 'match_field'):
                self.assertIn(key, item)


if __name__ == '__main__':
    unittest.main()
