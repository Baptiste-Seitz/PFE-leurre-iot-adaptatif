import os
import unittest
from pathlib import Path
from unittest.mock import patch

from lab import brain
from lab.contract import BAIT, CATALOG, CHECK, CONTROL, TELEMETRY


def event(action, topic=""):
    return {"action": action, "topic": topic, "ts": 1.0}


def reads(*topics):
    return [event("connect"), *(event("subscribe", t) for t in topics)]


class BrainTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"LAB_MODEL": ""})
        env.start()
        self.addCleanup(env.stop)

    def assert_decision(self, history, expected, previous="real"):
        d = brain.decide(history, previous)
        self.assertEqual((d.profile, d.route), expected)
        self.assertTrue(d.reason.strip())
        return d

    def test_wildcards_and_repeated_operational_reads_are_not_proof(self):
        for topics in [
            ("#",), ("factory/#",) * 10, ("factory/#", TELEMETRY, CATALOG, TELEMETRY),
            ("factory/#", "factory/machinery/#", "factory/admin/#"),
        ]:
            with self.subTest(topics=topics), patch.dict(os.environ, {"LAB_MODEL": "unused.ubj"}):
                with patch.object(brain, "_load_model", side_effect=AssertionError("modèle consulté")):
                    self.assert_decision(reads(*topics), ("normal", "real"))

    def test_explicit_signals_override_every_prior_or_model(self):
        with patch.dict(os.environ, {"LAB_MODEL": "unused.ubj"}), patch.object(
            brain, "_load_model", side_effect=AssertionError("modèle consulté")
        ):
            h = reads(TELEMETRY, BAIT)
            self.assert_decision(h, ("credentials", "clone"))
            h.append(event("publish", CONTROL))
            self.assert_decision(h, ("control", "clone"), "clone")
            self.assert_decision([event("publish", CONTROL)], ("control", "clone"))
            h.append(event("subscribe", BAIT))
            self.assert_decision(h, ("credentials", "clone"), "clone")

    def test_disconnect_preserves_latest_intent_not_packet_type(self):
        for before, intent in [
            (reads(TELEMETRY, BAIT) + [event("publish", CHECK)], "credentials"),
            (reads(BAIT) + [event("publish", CONTROL), event("subscribe", TELEMETRY)], "control"),
            (reads(CATALOG, "factory/#", "factory/machinery/#"), "recon"),
        ]:
            with self.subTest(intent=intent):
                d = self.assert_decision(before, (intent, "clone"), "clone")
                self.assertEqual(brain.decide(before + [event("disconnect")], "clone"), d)
                self.assertEqual(brain.decide(before + [event("unsubscribe", BAIT)], "clone"), d)

    def test_previous_clone_sticky_even_without_evidence(self):
        self.assert_decision([], ("normal", "real"))
        self.assert_decision(reads(TELEMETRY), ("normal", "clone"), "clone")
        self.assert_decision([event("disconnect")], ("normal", "clone"), "clone")

    def test_exact_action_and_case_matter(self):
        self.assert_decision(reads(CONTROL), ("normal", "real"))
        self.assert_decision([event("publish", BAIT)], ("normal", "real"))
        self.assert_decision(reads(BAIT.upper()), ("normal", "real"))
        self.assert_decision([event("publish", CONTROL + "/state")], ("normal", "real"))

    def test_policy_uses_observed_order_and_excludes_metadata(self):
        h = reads(CATALOG, "factory/machinery/#", "factory/#")
        self.assert_decision(h, ("recon", "clone"))
        self.assert_decision(reads("factory/machinery/#", "factory/#", CATALOG), ("normal", "real"))
        noisy = [
            dict(e, ts=-10000*i, session="s", profile="control", template="T", label="secret",
                 route="clone", switched=1, effect="marker_matched", payload="ignoré")
            for i, e in enumerate(h)
        ]
        self.assertEqual(brain.observe(noisy), brain.observe(h))
        self.assertEqual(brain.decide(noisy), brain.decide(h))

    def test_threshold_and_guards_independent_of_model(self):
        confident = (0.01, 0.01, 0.97, 0.01)
        h = reads(TELEMETRY, "factory/admin/#")
        d = brain.policy(brain.observe(h), "real", confident)
        self.assertEqual((d.profile, d.route), ("credentials", "clone"))
        for invalid_or_uncertain in [(0.1, 0.2, 0.59, 0.11), (1.0,), (float("nan"), 0, 1, 0)]:
            self.assertEqual(brain.policy(brain.observe(h), "real", invalid_or_uncertain).route, "real")
        self.assertEqual(brain.policy(brain.observe(reads("#")), "real", confident).route, "real")
        self.assertEqual(brain.policy(brain.observe(reads(BAIT)), "real", (1, 0, 0, 0)).profile,
                         "credentials")
        self.assertEqual(brain.policy(brain.observe([event("publish", CONTROL)]), "real",
                                      confident).profile, "control")

    def test_missing_model_falls_back_and_is_not_reopened(self):
        brain._load_model.cache_clear()
        self.addCleanup(brain._load_model.cache_clear)
        h = reads(TELEMETRY, "factory/admin/#")
        path = str(Path(__file__).with_name("absent-test-brain.ubj"))
        with patch.dict(os.environ, {"LAB_MODEL": path}):
            for _ in range(3):
                d = self.assert_decision(h, ("normal", "real"))
                self.assertIn("indisponible", d.reason)
            self.assertEqual(brain._load_model.cache_info().misses, 1)
            self.assertEqual(brain._load_model.cache_info().hits, 2)
