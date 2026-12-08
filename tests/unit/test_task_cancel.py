"""GELIS21: cooperative görev iptali testleri.

Worker thread'ler iptal bayrağını kontrol noktalarında okur; bu testler
tracker davranışını ve ``/api/analysis/task/<id>/cancel`` ucunu doğrular.
"""
import unittest
import uuid

from backend.progress_tracker import ProgressTracker, TaskCancelled, progress_tracker


class ProgressTrackerCancelTests(unittest.TestCase):
    def setUp(self):
        self.tracker = ProgressTracker()
        self.task_id = f"cancel-{uuid.uuid4().hex[:8]}"
        self.tracker.start_task(self.task_id)

    def tearDown(self):
        self.tracker.cleanup(self.task_id)

    def test_request_cancel_sets_flag_and_status(self):
        self.assertFalse(self.tracker.is_cancelled(self.task_id))
        self.assertTrue(self.tracker.request_cancel(self.task_id))

        task = self.tracker.get_progress(self.task_id)
        self.assertTrue(task["cancel_requested"])
        self.assertEqual(task["status"], "cancelling")
        self.assertTrue(self.tracker.is_cancelled(self.task_id))

    def test_raise_if_cancelled_raises(self):
        self.tracker.request_cancel(self.task_id)
        with self.assertRaises(TaskCancelled):
            self.tracker.raise_if_cancelled(self.task_id)

    def test_raise_if_cancelled_noop_when_not_cancelled(self):
        self.tracker.raise_if_cancelled(self.task_id)  # should not raise

    def test_complete_after_cancel_marks_cancelled(self):
        self.tracker.request_cancel(self.task_id)
        self.tracker.complete(self.task_id, success=False, message="İptal edildi")

        task = self.tracker.get_progress(self.task_id)
        self.assertEqual(task["status"], "cancelled")
        self.assertEqual(task["current_step"], "İptal edildi")

    def test_complete_success_after_cancel_keeps_completed(self):
        # Worker iptal bayrağını görmeden işi bitirdiyse sonuç başarılı kalır.
        self.tracker.request_cancel(self.task_id)
        self.tracker.complete(self.task_id, success=True, message="Bitti")

        task = self.tracker.get_progress(self.task_id)
        self.assertEqual(task["status"], "completed")

    def test_request_cancel_unknown_task_returns_false(self):
        self.assertFalse(self.tracker.request_cancel("does-not-exist"))

    def test_request_cancel_finished_task_returns_false(self):
        self.tracker.complete(self.task_id, success=True)
        self.assertFalse(self.tracker.request_cancel(self.task_id))


class CancelRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from backend.app import app

        app.config["TESTING"] = True
        cls.client = app.test_client()
        login = cls.client.post(
            "/api/users/login",
            json={"username": "admin", "password": "admin123"},
        )
        assert login.status_code == 200, login.get_data(as_text=True)

    def setUp(self):
        self.task_id = f"route-cancel-{uuid.uuid4().hex[:8]}"
        progress_tracker.start_task(self.task_id)

    def tearDown(self):
        progress_tracker.cleanup(self.task_id)

    def test_cancel_running_task_returns_cancelling(self):
        response = self.client.post(f"/api/analysis/task/{self.task_id}/cancel")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "cancelling")
        self.assertTrue(progress_tracker.is_cancelled(self.task_id))

    def test_cancel_unknown_task_returns_404(self):
        response = self.client.post("/api/analysis/task/unknown-task-id/cancel")
        self.assertEqual(response.status_code, 404)

    def test_cancel_finished_task_returns_400(self):
        progress_tracker.complete(self.task_id, success=True)
        response = self.client.post(f"/api/analysis/task/{self.task_id}/cancel")
        self.assertEqual(response.status_code, 400)


class BulkWorkerCancelTests(unittest.TestCase):
    def setUp(self):
        self.task_id = f"bulk-cancel-{uuid.uuid4().hex[:8]}"
        progress_tracker.start_task(self.task_id)

    def tearDown(self):
        progress_tracker.cleanup(self.task_id)

    def test_bulk_worker_stops_after_cancel(self):
        from unittest.mock import patch

        import backend.routes.analysis as analysis

        funcs = [
            {'id': i, 'function_name': f'fn{i}', 'class_name': None}
            for i in range(1, 6)
        ]
        calls = []

        def fake_generate(function_id, client, **kwargs):
            calls.append(function_id)
            # İlk çağrıda iptal talebi gelir; kalan worker'lar bayrağı görüp durmalı.
            progress_tracker.request_cancel(self.task_id)
            return 'özet', 0

        with patch.object(analysis, '_fetch_missing_summary_functions', return_value=funcs), \
             patch.object(analysis, '_generate_ai_summary_recursive', side_effect=fake_generate):
            analysis._bulk_generate_worker(
                project_id=1,
                task_id=self.task_id,
                user_id=None,
                temperature=0.2,
                top_p=0.9,
                max_tokens=100,
            )

        task = progress_tracker.get_progress(self.task_id)
        self.assertEqual(task['status'], 'cancelled')
        # 5 fonksiyonun tamamı işlenmemeli (paralel in-flight olanlar hariç).
        self.assertLess(len(calls), len(funcs))


if __name__ == "__main__":
    unittest.main()
