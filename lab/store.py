"""Single writer per run; dashboard readers can tail the WAL concurrently."""

import os
import sqlite3
import time
import uuid
from pathlib import Path


def db_path():
    return Path(os.getenv("LAB_DB", "data/lab.sqlite3"))


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS runs(
              id TEXT PRIMARY KEY, mode TEXT NOT NULL, started REAL NOT NULL, ended REAL);
            CREATE TABLE IF NOT EXISTS events(
              id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs, ts REAL NOT NULL,
              session TEXT NOT NULL, action TEXT NOT NULL, topic TEXT NOT NULL,
              profile TEXT NOT NULL, route TEXT NOT NULL, reason TEXT NOT NULL,
              switched INTEGER NOT NULL, latency_ms REAL NOT NULL, effect TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS samples(
              id INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs, ts REAL NOT NULL,
              zone TEXT NOT NULL, temperature REAL NOT NULL, pressure REAL NOT NULL,
              valve_open INTEGER NOT NULL, status TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS events_run ON events(run_id,id);
            CREATE INDEX IF NOT EXISTS samples_run ON samples(run_id,zone,id);
        """)

    def begin(self, mode, ts=None):
        ident = f"{mode}-{uuid.uuid4().hex[:10]}"
        self.db.execute("INSERT INTO runs VALUES (?,?,?,NULL)",
                        (ident, mode, time.time() if ts is None else ts))
        return ident

    def end(self, run, ts=None):
        self.db.execute("UPDATE runs SET ended=? WHERE id=? AND ended IS NULL",
                        (time.time() if ts is None else ts, run))

    def event(self, run, session, observation):
        o = observation
        self.db.execute(
            """INSERT INTO events(run_id,ts,session,action,topic,profile,route,reason,
               switched,latency_ms,effect) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (run, o.ts, session, o.action, o.topic, o.profile, o.route, o.reason,
             int(o.switched), o.latency_ms, o.effect))

    def sample(self, run, zone, sample, ts=None):
        self.db.execute(
            """INSERT INTO samples(run_id,ts,zone,temperature,pressure,valve_open,status)
               VALUES (?,?,?,?,?,?,?)""",
            (run, time.time() if ts is None else ts, zone, sample.temperature,
             sample.pressure, int(sample.valve_open), sample.status))

    def close(self):
        self.db.close()
