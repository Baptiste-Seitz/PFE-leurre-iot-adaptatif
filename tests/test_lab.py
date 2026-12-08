import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lab.brain import Decision
from lab.contract import BAIT, CHECK, CONTROL, SYNC, TELEMETRY
from lab.mqtt_wire import ProtocolError, connect_fields, packet, read_packet, subscriptions, text
from lab.plant import Boiler, Sample, parse_command
from lab.replay import replay
from lab.session import Session, catalog
from lab.store import Store


class BoundaryTests(unittest.TestCase):
    def test_an_incorrect_normal_prediction_cannot_authorize_a_real_write(self):
        received, session = [], Session()
        with patch("lab.session.brain.decide", return_value=Decision("normal", "real", "test")):
            command = session.observe("publish", CONTROL, b'{"action":"SHUTDOWN"}',
                                      send_clone=lambda c: not received.append(c))
            follow = session.observe("subscribe", TELEMETRY)
        self.assertEqual((command.route, command.effect, command.switched),
                         ("clone", "clone_command", True))
        self.assertEqual(received, [{"action": "SHUTDOWN"}])
        self.assertEqual((follow.route, follow.switched), ("clone", False))

    def test_explicit_intent_survives_a_long_lived_connection(self):
        session = Session()
        session.observe("subscribe", BAIT)
        for _ in range(140):
            session.observe("subscribe", TELEMETRY)
        self.assertEqual(len(session.history), 128)
        last = session.observe("disconnect")
        self.assertEqual((last.profile, last.route), ("credentials", "clone"))

    def test_private_channels_and_invalid_commands_never_reach_the_clone_sink(self):
        def unexpected(_):
            self.fail("unexpected broker publication")

        session = Session()
        for topic, payload in ((SYNC, b"{}"), (TELEMETRY, b"99"), (CONTROL, b"shutdown"),
                               (CONTROL, b'{"action":"SET_VALVE","value":"false"}')):
            self.assertEqual(session.observe("publish", topic, payload,
                                             send_clone=unexpected).effect, "denied")

    def test_marker_is_scoped_to_its_session_not_a_password(self):
        a, b = Session(), Session()
        marker = json.loads(a.observe("subscribe", BAIT).reply)["marker"].encode()
        self.assertEqual(b.observe("publish", CHECK, marker).effect, "denied")
        self.assertEqual(a.observe("publish", CHECK, marker).effect, "marker_matched")
        self.assertNotIn(marker.decode(), str(a.history))

    def test_clone_offers_different_resources_for_different_evidence(self):
        self.assertNotIn("document", json.loads(catalog("normal", "real")))
        self.assertEqual(json.loads(catalog("credentials", "clone"))["document"], BAIT)
        self.assertEqual(json.loads(catalog("control", "clone"))["control"], CONTROL)


class ProcessTests(unittest.TestCase):
    def test_two_independent_states_after_snapshot(self):
        real, clone = Boiler(), Boiler(2)
        for _ in range(50):
            real.step()
        clone.state = Sample.parse(real.state.wire(0))
        before = clone.state.temperature
        clone.apply(parse_command(b'{"action":"SHUTDOWN"}'))
        for _ in range(15):
            clone.step()
            real.step()
        self.assertLess(clone.state.temperature, before - 8)
        self.assertLess(clone.state.pressure, real.state.pressure)
        self.assertFalse(clone.state.valve_open)
        self.assertEqual(real.state.status, "RUNNING")

    def test_replays_append_instead_of_overwriting_prior_results(self):
        with tempfile.TemporaryDirectory() as d:
            store = Store(Path(d) / "journal.db")
            try:
                a, b = replay(store, 1), replay(store, 101)
                self.assertNotEqual(a, b)
                self.assertEqual(store.db.execute("select count(*) from runs where ended is not null")
                                 .fetchone()[0], 2)
                for run in (a, b):
                    rows = store.db.execute(
                        "select session,route,effect,switched from events where run_id=?", (run,)).fetchall()
                    self.assertEqual(sum(r[3] for r in rows), 1)
                    self.assertTrue(all(r[1] == "real" for r in rows if r[0] == "Historien"))
                    self.assertTrue({"marker_matched", "clone_command"} <= {r[2] for r in rows})
                    self.assertEqual(set(store.db.execute(
                        "select distinct zone from samples where run_id=? and status='SHUTDOWN'", (run,)
                    )), {("clone",)})
            finally:
                store.close()


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_tcp_reads_and_multibyte_length(self):
        body = b"x" * 250
        raw = packet(0x30, body)
        reader = asyncio.StreamReader()
        reader.feed_data(raw[:2])
        asyncio.get_running_loop().call_soon(reader.feed_data, raw[2:])
        self.assertEqual(await read_packet(reader), (0x30, body))

    async def test_laboratory_bounds_are_applied_before_waiting_for_payload(self):
        reader = asyncio.StreamReader()
        reader.feed_data(bytes([0x30, 0xff, 0x7f]))
        with self.assertRaises(ProtocolError):
            await read_packet(reader)

    def test_clean_session_handshake_and_multiple_subscriptions(self):
        connect = text("MQTT") + b"\x04\x02\x00\x14" + text("Visite")
        self.assertEqual(connect_fields(connect), ("Visite", 20))
        with self.assertRaises(ProtocolError):
            connect_fields(connect[:-1])
        self.assertEqual(subscriptions(b"\0\1" + text("factory/#") + b"\0" + text(BAIT) + b"\0"),
                         (b"\0\1", [("factory/#", 0), (BAIT, 0)]))


if __name__ == "__main__":
    unittest.main()
