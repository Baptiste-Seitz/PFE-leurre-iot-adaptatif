"""Parcours jury dans le moteur de test local de Streamlit, sans serveur ni socket MQTT."""

import importlib.util
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from lab import report


UI_AVAILABLE = all(importlib.util.find_spec(pkg) is not None for pkg in ("streamlit", "plotly"))
APP = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"


@unittest.skipUnless(UI_AVAILABLE, "Dépendances UI facultatives.")
class DashboardTests(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "projection.sqlite3"
        self.env = patch.dict(os.environ, {"LAB_DB": str(self.path), "STREAMLIT_BROWSER_GATHER_USAGE_STATS": "false"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.app = AppTest.from_file(str(APP), default_timeout=20)

    def seed(self):
        con = sqlite3.connect(self.path)
        self.addCleanup(con.close)
        con.executescript("""
            CREATE TABLE runs(id TEXT PRIMARY KEY, mode TEXT, started REAL, ended REAL);
            CREATE TABLE events(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, session TEXT,
              action TEXT, topic TEXT, profile TEXT, route TEXT, reason TEXT, switched INTEGER,
              latency_ms REAL, effect TEXT);
            CREATE TABLE samples(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, zone TEXT,
              temperature REAL, pressure REAL, valve_open INTEGER, status TEXT);
            INSERT INTO runs VALUES ('archive', 'replay', 100, 120);
            INSERT INTO runs VALUES ('<direct>', 'live', 500, NULL);
            INSERT INTO events VALUES (1,'archive',101,'Visite','connect','','normal','real',
              'Connexion',0,0.5,'');
            INSERT INTO events VALUES (2,'archive',110,'Visite','subscribe','sujet','credentials',
              'clone','Un motif',1,0.125,'marker_delivered');
            INSERT INTO events VALUES (3,'archive',114,'Visite','publish','sujet','control',
              'clone','Autre motif',0,0.12,'clone_command');
            INSERT INTO events VALUES (4,'<direct>',501,'<session>','subscribe','<sujet>','normal',
              'real','<img src=x onerror=alert(1)>',0,NULL,'');
            INSERT INTO samples VALUES (1,'archive',100,'real',72,4.2,1,'RUNNING');
            INSERT INTO samples VALUES (2,'archive',100,'clone',72,4.2,1,'RUNNING');
            INSERT INTO samples VALUES (3,'archive',118,'clone',65,3.7,0,'SHUTDOWN');
        """)
        con.commit()
        return con

    def text(self):
        return "\n".join(m.value for m in self.app.markdown)

    def test_absent_then_created_journal_no_writes_and_manual_mode_no_clock(self):
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertIn("Journal absent", self.text())
        self.assertFalse(self.path.exists())
        self.assertTrue(self.app.get("component_instance"))
        self.seed()
        self.app.run()
        self.assertIn("Direct MQTT local", self.text())
        self.assertIn("&lt;session&gt;", self.text())
        self.assertNotIn("<img src=x", self.text())
        self.assertIn("Pas de courbe", self.text())
        self.app.radio(key="read_mode").set_value("Historique / rejeu").run()
        self.assertFalse(self.app.get("component_instance"))
        self.assertFalse(self.app.exception)

    def test_historical_cursor_filters_curves_evidence_and_export_together(self):
        self.seed()
        self.app.run()
        self.app.radio(key="read_mode").set_value("Historique / rejeu").run()
        select = self.app.selectbox(key="run_select")
        select.select(next(opt for opt in select.options if opt.endswith("archive"))).run()
        self.assertFalse(self.app.exception)
        self.assertIn("Rejeu hors réseau", self.text())
        self.assertIn("Commande consignée côté clone", self.text())
        self.assertTrue(self.app.get("plotly_chart"))
        self.app.slider[0].set_value(25).run()  # ts <= 105
        self.assertFalse(self.app.exception)
        self.assertNotIn("Commande consignée côté clone", self.text())
        self.assertNotIn("Autre motif", self.text())
        self.app.button(key="prepare_report").click().run()
        self.assertTrue(self.app.get("download_button"))
        self.assertEqual(self.app.session_state["_export"][0],
                         report.generate_report(self.path, "archive", until=105).encode("utf-8"))
        self.app.slider[0].set_value(100).run()
        self.assertFalse(self.app.get("download_button"))
        self.assertIn("Commande consignée côté clone", self.text())

    def test_prepared_live_download_does_not_change_when_an_event_arrives(self):
        writer = self.seed()
        self.app.run()
        self.app.button(key="prepare_report").click().run()
        frozen = self.app.session_state["_export"][0]
        writer.execute("INSERT INTO events VALUES (5,'<direct>',505,'Autre','disconnect','','normal',"
                       "'real','Nouvelle action',0,1,'')")
        writer.commit()
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.session_state["_export"][0], frozen)
        self.assertNotEqual(frozen, report.generate_report(self.path, "<direct>").encode("utf-8"))

    def test_selected_archive_stays_pinned_when_a_new_run_is_recorded(self):
        writer = self.seed()
        self.app.run()
        self.app.radio(key="read_mode").set_value("Historique / rejeu").run()
        choose = self.app.selectbox(key="run_select")
        choose.select(next(opt for opt in choose.options if opt.endswith("archive"))).run()
        writer.execute("INSERT INTO runs VALUES ('Nouveau', 'live', 600, NULL)")
        writer.commit()
        self.app.run()
        self.assertFalse(self.app.exception)
        self.assertTrue(self.app.selectbox(key="run_select").value.endswith("archive"))
        self.assertIn("Commande consignée côté clone", self.text())

    def test_chart_uses_distinct_styles_dual_axes_and_real_samples(self):
        from dashboard.views import telemetry_chart

        self.seed()
        s = report.read_snapshot(self.path, "archive")
        fig = telemetry_chart(s, s.events)
        self.assertEqual({t.yaxis for t in fig.data}, {"y", "y2"})
        self.assertEqual({t.line.dash for t in fig.data}, {"solid", "dash"})
        self.assertIn("°C", fig.layout.yaxis.title.text)
        self.assertIn("bar", fig.layout.yaxis2.title.text)
        self.assertIn("(s)", fig.layout.xaxis2.title.text)
        self.assertTrue(any("Bascule" in a.text for a in fig.layout.annotations))
        self.assertTrue(any("Effet" in a.text for a in fig.layout.annotations))
        early = report.read_snapshot(self.path, "archive", until=105)
        fig = telemetry_chart(early, early.events)
        self.assertFalse(fig.layout.annotations)
        self.assertTrue(all(list(t.x) == [0] for t in fig.data))
