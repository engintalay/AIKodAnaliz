"""GELIS10: Güvenlik taraması testleri.

Kapsam:
  - Statik kural motoru (SQL injection, sabit gizli bilgi, eval, zayıf kripto)
  - AI yanıtı ayrıştırma / normalizasyon / tekilleştirme
  - Fonksiyon ve proje tarama uçları (AI olmadan)
  - Bulgu listeleme ve temizleme uçları
"""
import unittest

from backend import security_scanner as ss
from backend.app import app
from backend.database import db


class TestStaticScanner(unittest.TestCase):
    def test_detects_sql_injection(self):
        src = 'cursor.execute("SELECT * FROM t WHERE id = " + user_id)'
        findings = ss.scan_source_static(src)
        self.assertTrue(any(f['rule_id'] == 'sql-injection' for f in findings))

    def test_detects_hardcoded_secret(self):
        src = 'password = "SuperSecret123"'
        findings = ss.scan_source_static(src)
        self.assertTrue(any(f['rule_id'] == 'hardcoded-secret' for f in findings))

    def test_detects_eval_and_weak_crypto(self):
        src = 'eval(user_input)\nh = md5(data)'
        ids = {f['rule_id'] for f in ss.scan_source_static(src)}
        self.assertIn('code-execution', ids)
        self.assertIn('weak-crypto', ids)

    def test_clean_source_has_no_findings(self):
        src = 'def add(a, b):\n    return a + b\n'
        self.assertEqual(ss.scan_source_static(src), [])

    def test_line_numbers_are_reported(self):
        src = 'x = 1\ny = 2\neval(payload)\n'
        findings = ss.scan_source_static(src)
        eval_finding = next(f for f in findings if f['rule_id'] == 'code-execution')
        self.assertEqual(eval_finding['line_hint'], '3')


class TestAiParsing(unittest.TestCase):
    def test_extract_json_array_from_fenced_block(self):
        text = '```json\n[{"severity": "high", "title": "X"}]\n```'
        data = ss._extract_json_array(text)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]['title'], 'X')

    def test_extract_returns_empty_on_garbage(self):
        self.assertEqual(ss._extract_json_array('no json here'), [])

    def test_normalize_clamps_unknown_severity(self):
        raw = [{'severity': 'bogus', 'title': 'Issue', 'category': 'x'}]
        out = ss._normalize_ai_findings(raw)
        self.assertEqual(out[0]['severity'], 'medium')
        self.assertEqual(out[0]['source'], 'ai')

    def test_dedupe_keeps_one_and_sorts(self):
        findings = [
            {'severity': 'low', 'title': 'A', 'line_hint': '1', 'category': 'c'},
            {'severity': 'critical', 'title': 'B', 'line_hint': '2', 'category': 'c'},
            {'severity': 'low', 'title': 'A', 'line_hint': '1', 'category': 'c'},
        ]
        out = ss._dedupe(findings)
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]['severity'], 'critical')


class TestSecurityRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config['TESTING'] = True
        cls.client = app.test_client()
        login = cls.client.post(
            '/api/users/login',
            json={'username': 'admin', 'password': 'admin123'},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

        rows = db.execute_query(
            'SELECT id, project_id FROM functions WHERE project_id = 10 LIMIT 1'
        )
        assert rows, 'test fixture requires a function in project 10'
        cls.function_id = dict(rows[0])['id']
        cls.project_id = dict(rows[0])['project_id']

    def test_requires_login(self):
        anon = app.test_client()
        response = anon.post(f'/api/analysis/function/{self.function_id}/security-scan', json={})
        self.assertEqual(response.status_code, 401)

    def test_function_scan_without_ai(self):
        response = self.client.post(
            f'/api/analysis/function/{self.function_id}/security-scan',
            json={'use_ai': False},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertEqual(payload['function_id'], self.function_id)
        self.assertIn('findings', payload)
        self.assertIn('by_severity', payload)

    def test_project_scan_with_limit(self):
        response = self.client.post(
            f'/api/analysis/project/{self.project_id}/security-scan',
            json={'use_ai': False, 'limit': 3},
        )
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        payload = response.get_json()
        self.assertLessEqual(payload['scanned_functions'], 3)
        self.assertIn('by_severity', payload)

    def test_findings_listing_and_clear(self):
        self.client.post(
            f'/api/analysis/function/{self.function_id}/security-scan',
            json={'use_ai': False},
        )
        response = self.client.get(
            f'/api/analysis/project/{self.project_id}/security-findings'
            f'?function_id={self.function_id}'
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('findings', response.get_json())

        cleared = self.client.delete(
            f'/api/analysis/project/{self.project_id}/security-findings'
            f'?function_id={self.function_id}'
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIn('deleted', cleared.get_json())


if __name__ == '__main__':
    unittest.main()
