import json
import tempfile
import unittest
from pathlib import Path

from lab.contract import ARCHIVES, BAIT, CATALOG, CHECK, CONTROL, SHEETS, TELEMETRY
from lab.plant import Sample
from lab.report import after_switch, read_snapshot, render_report
from lab.session import Session
from lab.store import Store


class WorkshopTests(unittest.TestCase):
    def test_open_exploration_need_not_trigger_a_switch(self):
        visit = Session()
        for topic in (TELEMETRY, CATALOG, SHEETS["P-01"], SHEETS["V-01"], TELEMETRY):
            result = visit.observe("subscribe", topic)
            self.assertEqual((result.route, result.switched), ("real", False))
        catalogue = json.loads(visit.observe("subscribe", CATALOG).reply)
        self.assertEqual({a["tag"] for a in catalogue["assets"]}, set(SHEETS))
        self.assertEqual(json.loads(visit.observe("subscribe", SHEETS["P-01"]).reply)["area"], "Boucle de retour")

    def test_physical_indications_come_from_the_selected_sample(self):
        def readings(**kw):
            return json.loads(Sample(**kw).wire())["metrics"]
        self.assertGreater(readings()["flow_l_min"], 0)
        self.assertTrue(readings(valve_open=False)["pump_running"])
        self.assertEqual(readings(valve_open=False)["flow_l_min"], 0)
        stopped = readings(status="SHUTDOWN")
        self.assertFalse(stopped["pump_running"])
        self.assertEqual(stopped["flow_l_min"], 0)

    def test_only_later_requests_from_the_switched_session_count(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory) / "trial.db")
            try:
                run = store.begin("interactive", 1)
                a, b = Session(), Session()
                for time, who, client, action, topic, payload in (
                    (1, "A", a, "connect", "", b""), (2, "A", a, "subscribe", ARCHIVES, b""),
                    (3, "A", a, "subscribe", BAIT, b""), (3, "B", b, "subscribe", CATALOG, b""),
                    (3, "A", a, "publish", CHECK, b"not-a-marker"),
                    (4, "A", a, "publish", CONTROL, b'{"action":"SHUTDOWN"}'),
                    (5, "A", a, "disconnect", "", b""),
                ):
                    store.event(run, who, client.observe(action, topic, payload, ts=time, send_clone=lambda c: True))
                snapshot = read_snapshot(Path(directory) / "trial.db", run)
                trigger, after = after_switch(snapshot.events)
                self.assertEqual(trigger.topic, BAIT)
                self.assertEqual([e.topic for e in after], [CHECK, CONTROL])
                self.assertIn("après** cette bascule : 2", render_report(snapshot))
                self.assertEqual(after_switch(snapshot.events[:2]), (None, ()))
            finally:
                store.close()
