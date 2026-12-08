"""Contrat autonome du lecteur et de l'export ; aucun broker ni paquet UI requis."""

import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from lab import report


SCHEMA = """
CREATE TABLE runs(id TEXT PRIMARY KEY, mode TEXT, started REAL, ended REAL);
CREATE TABLE events(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, session TEXT, action TEXT,
  topic TEXT, profile TEXT, route TEXT, reason TEXT, switched INTEGER, latency_ms REAL, effect TEXT);
CREATE TABLE samples(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, zone TEXT,
  temperature REAL, pressure REAL, valve_open INTEGER, status TEXT);
"""


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "journal #100%.sqlite3"
        self.writer = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.writer.close)
        self.writer.executescript(SCHEMA)
        self.run_id = "archive' OR '1'='1"
        self.writer.execute("INSERT INTO runs VALUES (?, 'replay', 1000, NULL)", (self.run_id,))

    def event(self, *, ts=1001, run=None, session="A", reason="Motif", effect="",
              latency=0.25, switched=0, profile="normal", topic="sujet"):
        return self.writer.execute(
            "INSERT INTO events VALUES (NULL, ?, ?, ?, 'subscribe', ?, ?, 'clone', ?, ?, ?, ?)",
            (self.run_id if run is None else run, ts, session, topic, profile,
             reason, switched, latency, effect),
        ).lastrowid

    def sample(self, zone, ts=1001):
        self.writer.execute("INSERT INTO samples VALUES (NULL, ?, ?, ?, 72.25, 4.12, 1, 'RUNNING')",
                            (self.run_id, ts, zone))

    def test_missing_empty_and_unknown_run_do_not_create_a_database(self):
        target = self.path.with_name("autre.sqlite3")
        with self.assertRaisesRegex(report.JournalError, "absent"):
            report.recent_runs(target)
        self.assertFalse(target.exists())
        target.touch()
        with self.assertRaisesRegex(report.JournalError, "schéma"):
            report.read_snapshot(target)
        with self.assertRaisesRegex(report.JournalError, "introuvable"):
            report.read_snapshot(self.path, "inexistant")
        self.writer.execute("DELETE FROM runs")
        self.assertEqual(report.recent_runs(self.path), ())
        with self.assertRaisesRegex(report.JournalError, "Aucune exécution"):
            report.generate_report(self.path)

    def test_read_only_wal_sees_commits_but_not_a_torn_snapshot(self):
        self.assertEqual(self.writer.execute("PRAGMA journal_mode=WAL").fetchone()[0], "wal")
        self.writer.execute("PRAGMA wal_autocheckpoint=0")
        self.event(reason="visible dans le WAL")
        with report.open_journal(self.path) as reader:
            self.assertEqual(reader.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            self.event(reason="validation suivante")
            self.assertEqual(reader.execute("SELECT count(*) FROM events").fetchone()[0], 1)
            with self.assertRaises(sqlite3.OperationalError):
                reader.execute("DELETE FROM events")
        reasons = [e.reason for e in report.read_snapshot(self.path, self.run_id).events]
        self.assertEqual(reasons, ["visible dans le WAL", "validation suivante"])
        with self.assertRaisesRegex(report.JournalError, "non isolée"):
            report.generate_report(self.path, self.run_id, frozen_copy=True)

    def test_explicit_checkpointed_frozen_archive_needs_no_sidecars(self):
        self.writer.execute("PRAGMA journal_mode=WAL")
        self.event(reason="Copie isolée")
        self.writer.close()  # Dernière connexion ; données checkpointées dans la base.
        files = [Path(str(self.path) + s) for s in ("-shm", "-wal", "-journal")]
        self.assertFalse(any(p.exists() for p in files))
        if os.name == "posix":
            self.path.chmod(0o444)
            self.path.parent.chmod(0o555)
        try:
            self.assertIn("Copie isolée", report.generate_report(self.path, frozen_copy=True))
            self.assertFalse(any(p.exists() for p in files))
        finally:
            if os.name == "posix":
                self.path.parent.chmod(0o700)
                self.path.chmod(0o600)

    @unittest.skipUnless(os.name == "posix" and getattr(os, "getuid", lambda: 0)() != 0,
                         "Les droits POSIX sont nécessaires pour simuler le volume en lecture seule.")
    def test_wal_is_visible_to_a_separate_process_with_read_only_files_and_directory(self):
        self.writer.execute("PRAGMA journal_mode=WAL")
        self.writer.execute("PRAGMA wal_autocheckpoint=0")
        self.event(reason="Validation WAL sans checkpoint")
        files = [self.path, Path(str(self.path) + "-wal"), Path(str(self.path) + "-shm")]
        self.assertTrue(all(p.is_file() for p in files))
        try:
            for p in files:
                p.chmod(0o444)
            self.path.parent.chmod(0o555)
            cli = subprocess.run([sys.executable, "-B", "-m", "lab.report", "--db", str(self.path)],
                                 cwd=Path(__file__).resolve().parents[1], capture_output=True, check=True)
            self.assertIn(b"Validation WAL sans checkpoint", cli.stdout)
        finally:
            self.path.parent.chmod(0o700)
            for p in files:
                if p.exists():
                    p.chmod(0o600)

    def test_chronology_cutoff_same_timestamp_and_run_isolation(self):
        self.writer.execute("INSERT INTO runs VALUES ('elsewhere', 'live', 950, 1040)")
        self.event(run="elsewhere", reason="Jamais dans le rapport")
        self.event(ts=1004, effect="clone_command")
        first = self.event(ts=1001, effect="marker_delivered", switched=1)
        second = self.event(ts=1001, effect="marker_matched")
        self.sample("real", 1001)
        self.sample("clone", 1004)
        s = report.read_snapshot(self.path, self.run_id, until=1001)
        self.assertEqual([e.id for e in s.events], [first, second])
        self.assertEqual((len(s.real), len(s.clone)), (1, 0))
        self.assertEqual(report.replay_bounds(self.path, self.run_id), (1000, 1004))
        text = report.render_report(s)
        self.assertNotIn("Jamais dans le rapport", text)
        self.assertNotIn("Commande côté clone :", text)
        self.assertIn("Correspondance consignée :", text)
        self.assertIn("Bascule consignée :", text)
        with self.assertRaises(report.JournalError):
            report.read_snapshot(self.path, until=float("nan"))

    def test_recent_event_and_sample_limits_are_real_and_separate(self):
        for i in range(report.EVENT_LIMIT + 3):
            self.event(ts=1001 + i)
        self.sample("clone")
        for i in range(report.SAMPLE_LIMIT + 2):
            self.sample("real", ts=1001 + i)
        s = report.read_snapshot(self.path)
        self.assertEqual((len(s.events), len(s.real), len(s.clone)),
                         (report.EVENT_LIMIT, report.SAMPLE_LIMIT, 1))
        self.assertEqual((s.more_events, s.more_real, s.more_clone), (True, True, False))
        self.assertEqual(s.events[0].ts, 1004)
        self.assertIn(f"| Événements | {report.EVENT_LIMIT} | Oui |", report.render_report(s))

    def test_empty_window_no_latency_or_false_evidence(self):
        text = report.generate_report(self.path)
        for phrase in ("Fin non consignée", "P95 : Non disponible (0/0", "Aucune décision",
                       "Aucun événement", "Rejeu hors réseau"):
            self.assertIn(phrase, text)
        self.assertNotIn("Bascule consignée :", text)
        self.assertNotIn("Commande côté clone :", text)
        self.assertNotIn("0 ms", text)
        self.assertEqual(report.utc(float("inf")), report.MISSING)
        self.assertEqual(report.utc(1e200), report.MISSING)
        self.assertEqual(report.number("NaN"), report.MISSING)

    def test_latency_zero_is_not_missing_and_recommendations_follow_effects(self):
        for x in (None, -5, float("inf"), 0):
            self.event(latency=x)
        self.event(latency=0.125, effect="clone_command")
        self.event(latency=0.022, effect="denied", profile="autre")
        text = report.generate_report(self.path)
        self.assertIn("P95 : 0,125 ms (3/6", text)
        self.assertIn("Commande côté clone :", text)
        self.assertIn("Refus consigné :", text)
        self.assertIn("Non répertorié", text)
        self.assertNotIn("Correspondance consignée :", text)
        self.assertIn("temps de transit réseau", text)
        self.assertNotIn("ATT&CK", text)

    def test_command_cites_actual_bracketing_samples_only(self):
        cmd_id = self.event(ts=1002.5, effect="clone_command")
        self.sample("real", 1000)
        self.sample("real", 1002.4)
        self.sample("real", 1002.7)
        self.sample("clone", 1006)
        text = report.generate_report(self.path)
        self.assertIn(f"Év. #{cmd_id} — Commande côté clone", text)
        self.assertIn("| `clone_command` |", text)
        self.assertIn("| Référence simulée | Avant ou au même instant | 2 | " + report.utc(1002.4), text)
        self.assertIn("| Référence simulée | Après | 3 | " + report.utc(1002.7), text)
        self.assertIn("| Clone | Avant ou au même instant | — | Aucun relevé", text)

    def test_hostile_cells_are_single_line_and_inert(self):
        reason = "\x1b[31m\u202e</script>\n# Injection ![p](https://invalid)|`x`"
        self.event(reason=reason, session="**gras**", topic="A\\|B")
        text = report.generate_report(self.path)
        for bad in ("\x1b", "\u202e", "</script>", "\n# Injection", "![p](", "**gras**", "|`x`"):
            self.assertNotIn(bad, text)
        self.assertIn("&lt;/script&gt;", text)
        self.assertIn("\\|\\`x\\`", text)
        self.assertRegex(report.report_filename("../A:x\x1b.md"), r"^rapport-chaudiere-[a-f0-9]{12}\.md$")

    def test_cli_and_download_are_byte_identical_independent_of_locale_and_clock(self):
        self.event(effect="marker_delivered", reason="raison à vérifier")
        s = report.read_snapshot(self.path, self.run_id)
        expected = report.render_report(s).encode("utf-8")
        env = dict(os.environ, LAB_DB=str(self.path), TZ="Pacific/Auckland")
        cli = subprocess.run([sys.executable, "-B", "-m", "lab.report", "--run", self.run_id],
                             cwd=Path(__file__).resolve().parents[1], env=env,
                             capture_output=True, check=True)
        self.assertEqual(cli.stdout, expected)
        self.event(ts=1012)
        self.assertEqual(report.render_report(s).encode("utf-8"), expected)
        self.assertNotEqual(report.generate_report(self.path).encode("utf-8"), expected)

    def test_output_option_preserves_bytes_and_refuses_overwriting_existing_files(self):
        from contextlib import redirect_stderr
        from io import StringIO

        target = self.path.with_name("rapport.md")
        self.assertEqual(report.main(["--db", str(self.path), "--output", str(target)]), 0)
        self.assertEqual(target.read_bytes(), report.generate_report(self.path).encode("utf-8"))
        with redirect_stderr(StringIO()):
            self.assertEqual(report.main(["--db", str(self.path), "--output", str(self.path)]), 2)
        self.assertEqual(report.read_snapshot(self.path).run.id, self.run_id)

    def test_run_selector_is_bounded_but_old_ids_remain_accessible(self):
        self.writer.executemany("INSERT INTO runs VALUES (?, 'live', ?, NULL)",
                                [(f"nouveau-{i}", 2000 + i) for i in range(report.RUN_LIMIT + 4)])
        recent = report.recent_runs(self.path)
        self.assertEqual(len(recent), report.RUN_LIMIT)
        self.assertGreater(recent[0].started, recent[-1].started)
        self.assertNotIn(self.run_id, [r.id for r in recent])
        self.assertEqual(report.read_snapshot(self.path, self.run_id).run.id, self.run_id)


if __name__ == "__main__":
    unittest.main()
