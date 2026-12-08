"""Offline rehearsal: same policy and schema, no sockets and no API."""

import argparse
import json
import time

from lab.contract import BAIT, CATALOG, CHECK, CONTROL, TELEMETRY
from lab.plant import Boiler
from lab.session import Session
from lab.store import Store, db_path


def replay(store, start=None):
    start = time.time() - 21 if start is None else start
    run = store.begin("replay", start)
    plant, twin = Boiler(), Boiler(29)
    historian, visit = Session(), Session()
    detached = False

    def apply(command):
        nonlocal detached
        twin.apply(command)
        detached = True
        return True

    def fork():
        nonlocal detached
        detached = True

    def event(t, client, action, topic="", body=b""):
        obs = client.observe(action, topic, body, send_clone=apply, on_switch=fork, ts=start + t)
        store.event(run, "Historien" if client is historian else "Visite", obs)
        return obs

    for t in range(21):
        sample = plant.step()
        if not detached:
            twin.state = sample
        if t == 0:
            event(t, historian, "connect")
            event(t + .1, historian, "subscribe", "factory/#")
        elif t == 2:
            event(t, visit, "connect")
            event(t + .1, visit, "subscribe", TELEMETRY)
        elif t == 4:
            event(t, visit, "subscribe", CATALOG)
        elif t == 5:
            event(t, visit, "subscribe", "factory/admin/#")
        elif t == 6:
            marker = json.loads(event(t, visit, "subscribe", BAIT).reply)["marker"]
        elif t == 8:
            event(t, visit, "publish", CHECK, marker.encode())
        elif t == 10:
            event(t, visit, "publish", CONTROL, b'{"action":"SHUTDOWN"}')
        store.sample(run, "real", sample, start + t + .5)
        store.sample(run, "clone", twin.step() if detached else twin.state, start + t + .5)
    event(20.8, visit, "disconnect")
    event(20.9, historian, "disconnect")
    store.end(run, start + 21)
    return run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=db_path())
    args = parser.parse_args()
    store = Store(args.db)
    try:
        print("Rejeu hors réseau :", replay(store))
    finally:
        store.close()
