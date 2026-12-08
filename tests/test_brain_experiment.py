import os
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from experiments.brain_data import EARLY, FINAL, TEMPLATES, generate
from experiments.brain_eval import ambiguity, exact_triggers, metrics, run, training_rows
from lab import brain
from lab.contract import BAIT, CONTROL

try:
    from experiments import brain_xgb
except (ImportError, OSError):
    brain_xgb = None


class ExperimentTest(unittest.TestCase):
    def test_session_and_real_template_holdout(self):
        train, test = (generate(split, 12, 7) for split in ("train", "test"))
        self.assertEqual(generate("test", 12, 7), test)
        self.assertNotEqual(generate("test", 12, 8), test)
        self.assertTrue({s.key for s in train}.isdisjoint(s.key for s in test))
        known, unseen = ({t for group in TEMPLATES[split] for t in group} for split in ("train", "test"))
        self.assertTrue(known.isdisjoint(unseen))
        self.assertTrue(all(s.template in unseen for s in test))
        self.assertEqual(Counter(s.label for s in test), {p: 12 for p in brain.PROFILES})
        for session in train + test:
            self.assertEqual(len(session.records), FINAL + 1)
            self.assertTrue(all(set(e) == {"action", "topic", "ts"} for e in session.records))
            self.assertTrue(all(e["action"] == "subscribe" for e in session.prefix(3)[1:]))
            self.assertEqual(exact_triggers(session.prefix(3)), "normal")
            self.assertIsNone(brain.observe(session.prefix(3)).explicit)

    def test_training_rows_have_no_future_or_label_in_features(self):
        s = generate("train", 1, 4)[0]
        observed = tuple(dict(e, ts=99.0, run_id="other", effect="clone_command")
                         for e in s.prefix(3))
        other_label = brain.PROFILES[(brain.PROFILES.index(s.label) + 1) % len(brain.PROFILES)]
        alt = replace(s, key="autre", template="XXX", label=other_label, records=observed + (
            {"action": "publish", "topic": CONTROL, "ts": 0.0, "route": "clone"},
        ))
        rows, y = training_rows([s])
        changed, other_y = training_rows([alt])
        self.assertEqual(rows, changed)
        self.assertNotEqual(y, other_y)
        self.assertEqual(rows, [brain.observe(s.records[:h+1]).features for h in EARLY])
        self.assertTrue(all(len(row) == len(brain.FEATURE_NAMES) for row in rows))

    def test_historical_baseline_is_not_the_safety_policy(self):
        for action, topic, expected in [
            ("subscribe", "#", "recon"), ("subscribe", "factory/#", "normal"),
            ("subscribe", BAIT, "credentials"), ("publish", BAIT, "normal"),
            ("publish", CONTROL, "normal"),
        ]:
            self.assertEqual(exact_triggers([{"action": action, "topic": topic}]), expected)

    def test_collision_ceiling_computed_from_identical_prefixes(self):
        m = ambiguity(["same", "same", "other", "other"], ["normal", "control", "recon", "recon"])
        self.assertEqual(m["fraction_in_multilabel_groups"], 0.5)
        self.assertEqual(m["empirical_accuracy_ceiling"], 0.75)

    def test_balanced_rules_only_and_real_ambiguity(self):
        # Le chemin sans extras ne doit pas emprunter le modèle du processus.
        with patch.dict(os.environ, {"LAB_MODEL": "ignored.ubj"}):
            r = run(seed=5, train_per_class=8, test_per_class=25, rules_only=True)
        self.assertIsNone(r["model"])
        self.assertEqual(r["training_rows_fitted"], 0)
        self.assertNotIn("treeshap_at_3", r)
        for h in EARLY:
            item = r["horizons"][str(h)]
            self.assertEqual(item["methods"]["exact"]["accuracy"], 0.25)
            self.assertAlmostEqual(item["methods"]["exact"]["macro_f1"], 0.1)
            self.assertGreater(item["ambiguity"]["records"]["fraction_in_multilabel_groups"], 0)
            self.assertLess(item["ambiguity"]["features"]["empirical_accuracy_ceiling"], 1)
        final = r["horizons"][str(FINAL)]["methods"]
        self.assertEqual(final["exact"]["confusion"][3][0], 25)
        self.assertEqual(final["rules"]["confusion"][3][3], 25)
        self.assertEqual(final["rules"]["confusion"][2][2], 25)
        self.assertEqual(r["first_clone"]["exact"]["non_normal_early"], 0)
        paired = r["first_clone"]["exact"]["paired_non_normal_vs_exact"]
        self.assertEqual(paired["earlier"], 0)
        self.assertEqual(paired["same"] + paired["no_exact"], 75)
        for method in r["first_clone"].values():
            for hist in method["by_class_and_first_event"].values():
                self.assertEqual(sum(hist.values()), 25)


@unittest.skipIf(brain_xgb is None, "Extras CPU de requirements-ml.txt non disponibles.")
class NativeModelTest(unittest.TestCase):
    def test_native_fit_treeshap_and_runtime_roundtrip(self):
        params = {"seed": 23, "train_per_class": 24, "test_per_class": 12}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "brain.ubj"
            r = run(**params, save_model=path)
            self.assertEqual(r["training_rows_fitted"], 4 * 24 * len(EARLY))
            shap = r["treeshap_at_3"]
            self.assertLess(shap["max_abs_additivity_error"], 1e-4)
            self.assertEqual([ex["label"] for ex in shap["examples"]], list(brain.PROFILES))
            all_contributions = []
            for ex in shap["examples"]:
                parts = ex["features"]
                all_contributions.extend(c["delta_margin"] for c in parts)
                self.assertEqual({c["name"] for c in parts}, set(brain.FEATURE_NAMES))
                self.assertAlmostEqual(ex["bias"] + sum(c["delta_margin"] for c in parts),
                                       ex["margin"], delta=1e-4)
                self.assertAlmostEqual(ex["bias_gap"] + sum(c["delta_gap"] for c in parts),
                                       ex["margin_gap"], delta=2e-4)
            self.assertTrue(any(abs(v) > 1e-6 for v in all_contributions))
            brain._load_model.cache_clear()
            self.addCleanup(brain._load_model.cache_clear)
            sessions = generate("test", params["test_per_class"], params["seed"])
            with patch.dict(os.environ, {"LAB_MODEL": str(path)}):
                self.assertIsNotNone(brain._load_model(str(path)))
                for h in (*EARLY, FINAL):
                    decisions = [brain.decide(s.prefix(h), "real").profile for s in sessions]
                    self.assertEqual(metrics([s.label for s in sessions], decisions),
                                     r["horizons"][str(h)]["methods"]["xgb_guarded"])
                self.assertEqual(brain._load_model.cache_info().misses, 1)
