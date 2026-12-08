"""Fixed local exhibit: the same MQTT socket sees the clone cool down."""

import argparse
import json
import threading
import time
from contextlib import ExitStack

from lab.backends import client
from lab.contract import BAIT, CATALOG, CHECK, CONTROL, TELEMETRY
from lab.gateway import admin_request
from lab.plant import Sample


class DisplayClient:
    def __init__(self, label):
        self.c = client(label)
        self.c.connect_timeout = 4
        self.cv = threading.Condition()
        self.messages = []
        self.connections = 0
        self.closed = False
        self.c.on_connect = self.connected
        self.c.on_disconnect = self.disconnected
        self.c.on_message = self.message

    def connected(self, c, userdata, flags, rc, props):
        with self.cv:
            self.connections += int(not rc.is_failure)
            self.cv.notify_all()

    def disconnected(self, *args):
        with self.cv:
            self.closed = True
            self.cv.notify_all()

    def message(self, c, userdata, msg):
        with self.cv:
            self.messages.append((time.monotonic(), msg.topic, msg.payload))
            self.cv.notify_all()

    def __enter__(self):
        self.c.connect("127.0.0.1", 1883, 20)
        self.c.loop_start()
        with self.cv:
            if not self.cv.wait_for(lambda: self.connections or self.closed, 5) or not self.connections:
                self.c.disconnect()
                raise RuntimeError("La passerelle n'a pas accepté le client local.")
        return self

    def __exit__(self, *args):
        self.c.disconnect()
        self.c.loop_stop()

    def receive(self, topic, *, since=0, count=1, status=None):
        def matches():
            values = [b for ts, t, b in self.messages if t == topic and ts >= since]
            if topic == TELEMETRY:
                values = [Sample.parse(b) for b in values]
                if status:
                    values = [s for s in values if s.status == status]
            return values

        with self.cv:
            if not self.cv.wait_for(lambda: len(matches()) >= count or self.closed, 7 + 2 * count):
                raise TimeoutError(f"Observation manquante : {topic}")
            if self.closed:
                raise RuntimeError("La connexion a été interrompue pendant la scène.")
            return matches()


def exhibit(steps, pause=0):
    with ExitStack() as stack:
        historian = stack.enter_context(DisplayClient("Historien"))
        historian.c.subscribe("factory/#")
        historian.receive(TELEMETRY, count=2, status="RUNNING")
        print("1. Historien : lecture normale sur factory/#.", flush=True)
        time.sleep(pause)

        visit = stack.enter_context(DisplayClient("Visite"))
        visit.c.subscribe(TELEMETRY)
        visit.receive(TELEMETRY, count=2, status="RUNNING")
        visit.c.subscribe(CATALOG)
        visit.receive(CATALOG)
        time.sleep(pause)
        before = visit.receive(TELEMETRY, since=time.monotonic(), status="RUNNING")[-1]
        visit.c.subscribe("factory/admin/#")
        visit.c.subscribe(BAIT)
        marker = json.loads(visit.receive(BAIT)[0])["marker"]
        # Wait for a new reading *after* the marker, on the original subscription.
        mirrored = visit.receive(TELEMETRY, since=time.monotonic(), status="RUNNING")[0]
        jump = round(abs(mirrored.temperature - before.temperature), 2)
        print(f"2. Fiche fictive reçue. Même abonnement ; écart observé : {jump} °C.", flush=True)

        visit.c.publish(CHECK, marker).wait_for_publish(3)
        time.sleep(pause)
        since = time.monotonic()
        visit.c.publish(CONTROL, '{"action":"SHUTDOWN"}').wait_for_publish(3)
        print("3. Arrêt de démonstration : observer les deux courbes.", flush=True)
        clone = visit.receive(TELEMETRY, since=since, count=steps, status="SHUTDOWN")
        real = historian.receive(TELEMETRY, since=since, count=max(2, steps - 1))
        if (any(s.status != "RUNNING" for s in real) or clone[-1].temperature >= clone[0].temperature
                or visit.connections != 1 or historian.connections != 1):
            raise RuntimeError("Le contrôle de continuité ou d'isolation a échoué.")
        return {"mqtt_connections_visitor": visit.connections,
                "observed_bracketing_delta_c": jump, "clone_first_c": round(clone[0].temperature, 2),
                "clone_last_c": round(clone[-1].temperature, 2), "clone_samples": len(clone),
                "reference_last_c": round(real[-1].temperature, 2), "reference_status": real[-1].status}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Scène courte pour contrôle d'intégration.")
    args = parser.parse_args()
    run = admin_request("START")
    if not run.startswith("live-"):
        raise SystemExit("Impossible de démarrer : attendre les deux chaudières et la fin du direct en cours.")
    print("Direct MQTT local :", run, flush=True)
    try:
        result = exhibit(5 if args.quick else 12, pause=0 if args.quick else 2)
    finally:
        for _ in range(12):
            if admin_request("FINISH " + run) == "OK":
                break
            time.sleep(0.15)
        else:
            raise RuntimeError("Le journal n'a pas confirmé la clôture de la séance.")
    print("4. Contrôles réussis :", json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
