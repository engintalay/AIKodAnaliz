"""GELIS32: projeler arası (cross-project) RAG araması testleri.

Kapsam:
  - RagIndex._project_scope geriye uyumluluğu
  - search(): project_ids verildiğinde SQL kapsamının genişlemesi
  - search_source_files(): source_files.content üzerinde arama + proje etiketi
Sahte db ile çalışır; ağ ve gerçek veritabanı kullanılmaz.
"""
import unittest

import backend.rag_index as ri


class CrossProjectFakeDB:
    def __init__(self):
        self.captured = []

    def execute_query(self, sql, params=None):
        norm = ' '.join(sql.split())
        self.captured.append((norm, params))

        if 'COUNT(*) FROM function_embeddings' in norm:
            return [(0,)]
        if 'COUNT(*) FROM fts_functions' in norm:
            return [(0,)]
        if 'FROM source_files sf' in norm:
            return [
                (10, 'SabitCacheNesneleri.java', '/src/SabitCacheNesneleri.java',
                 'public class SabitCacheNesneleri { static final String X = "y"; }',
                 17, 'haciz'),
                (11, 'Other.java', '/src/Other.java',
                 'class Other { void run() {} }', 1, 'takip'),
            ]
        if 'FROM functions f' in norm:
            return [
                {'id': 1, 'function_name': 'foo', 'class_name': 'A',
                 'package_name': 'p', 'ai_summary': '', 'signature': '',
                 'file_name': 'A.java', 'project_id': 17, 'project_name': 'haciz'},
            ]
        return []


class TestProjectScope(unittest.TestCase):
    def test_none_returns_single_project(self):
        self.assertEqual(ri.RagIndex._project_scope(16, None), [16])

    def test_empty_list_returns_single_project(self):
        self.assertEqual(ri.RagIndex._project_scope(16, []), [16])

    def test_explicit_list_is_used(self):
        self.assertEqual(ri.RagIndex._project_scope(16, [1, 17, 16]), [1, 17, 16])


class TestCrossProjectSearch(unittest.TestCase):
    def setUp(self):
        self.original_db = ri.db
        self.fake_db = CrossProjectFakeDB()
        ri.db = self.fake_db
        self.addCleanup(lambda: setattr(ri, 'db', self.original_db))

    def test_search_uses_all_project_ids(self):
        ri.RagIndex.search(16, 'foo', limit=5, project_ids=[1, 17, 16])
        sqls = [c for c in self.fake_db.captured if 'FROM functions f' in c[0]]
        self.assertTrue(sqls)
        sql, params = sqls[0]
        self.assertIn('f.project_id IN (?,?,?)', sql)
        self.assertEqual(list(params[:3]), [1, 17, 16])

    def test_search_source_files_finds_class_and_labels_project(self):
        hits = ri.RagIndex.search_source_files(
            16, 'SabitCacheNesneleri', limit=5, project_ids=[1, 17, 16]
        )
        self.assertTrue(hits)
        top = hits[0]
        self.assertEqual(top['result_type'], 'source_file')
        self.assertEqual(top['project_id'], 17)
        self.assertEqual(top['project_name'], 'haciz')
        self.assertIn('SabitCacheNesneleri', top['ai_summary'])

    def test_search_source_files_empty_query(self):
        self.assertEqual(ri.RagIndex.search_source_files(16, '   '), [])


if __name__ == '__main__':
    unittest.main()
