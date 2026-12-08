import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.forecast import anchored
from lab.narration import narrate, summary_counts
from lab.plant import Sample
from lab.replay import replay
from lab.report import read_snapshot, render_report
from lab.store import Store


class OptionalComponentsTests(unittest.TestCase):
    def test_external_summary_is_numbers_only_and_key_not_in_url_or_body(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "journal.db"
            store = Store(path)
            try:
                run = replay(store)
                snapshot = read_snapshot(path, run)
                counts = summary_counts(snapshot)
                self.assertIn("T1692.001", render_report(snapshot))
            finally:
                store.close()
        self.assertTrue(all(type(v) in (int, bool) for v in counts.values()))
        self.assertEqual(counts["correspondances_marqueur"], 1)
        answer = {"candidates": [{"content": {"parts": [{"text": "Résumé local de test."}]}}]}
        with patch("lab.narration.urllib.request.urlopen",
                   return_value=io.BytesIO(json.dumps(answer).encode())) as fake:
            self.assertIn("test", narrate(counts, "gemini-modele-test", "inert-test-key"))
        request = fake.call_args.args[0]
        self.assertNotIn("inert-test-key", request.full_url)
        for value in (b"inert-test-key", run.encode(), b"factory/"):
            self.assertNotIn(value, request.data)

    def test_forecast_starts_at_anchor_and_never_uses_an_outlier(self):
        anchor = Sample(72, 4.2, True, "RUNNING")
        values = anchored(anchor, [Sample(70, 4), Sample(74, 5)])
        self.assertEqual(values[0], anchor)
        self.assertAlmostEqual(values[1].temperature, 72.35)
        self.assertAlmostEqual(values[1].pressure, 4.32)
        with self.assertRaises(ValueError):
            anchored(anchor, [Sample(), Sample(float("nan"), 3)])
