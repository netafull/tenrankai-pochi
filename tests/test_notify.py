"""通知(scripts/notify.py)の要約の組み立て。送信はしない。"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import notify  # noqa: E402


class NotifyTest(unittest.TestCase):
    def summary(self, museums):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "run_summary.json"
            p.write_text(json.dumps({"date": "2026-12-24", "museums": museums}), encoding="utf-8")
            return notify.read_run_summary(p)

    def test_nothing_to_send(self):
        s = self.summary({"nact": {"status": "ok", "new": [], "changed": [], "detail_failed": []}})
        self.assertIsNone(notify.build_message(s))

    def test_new_changed_and_failed(self):
        s = self.summary({
            "nact": {"status": "ok", "new": ["a", "b"], "changed": [{"id": "c"}], "detail_failed": ["x(404)"]},
            "mori": {"status": "blocked", "error": "HTTP 429: https://...", "fail_streak": 2},
        })
        title, body = notify.build_message(s)
        self.assertIn("新しい展覧会 2件", title)
        self.assertIn("公式の変更 1件", title)
        self.assertIn("止まった館 1", title)
        self.assertIn("mori(blocked・2日連続)", body)
        self.assertIn("個別ページの取得・読み取りに失敗 1件", body)

    def test_missing_file(self):
        s = notify.read_run_summary(Path("/nonexistent/run_summary.json"))
        self.assertIsNone(notify.build_message(s))


if __name__ == "__main__":
    unittest.main()
