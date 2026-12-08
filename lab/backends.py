"""MQTT backend clients. A reference plant never subscribes to controls."""

import argparse
import json
import logging
import os
import queue
import threading
import time
from collections import deque

import paho.mqtt.client as mqtt

from lab.contract import CONTROL, FORK, READY, RESET, SYNC, TELEMETRY
from lab.forecast import anchored, load_forecaster
from lab.plant import Boiler, Sample, parse_command


def client(name):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name,
                    protocol=mqtt.MQTTv311, clean_session=True)
    c.reconnect_delay_set(1, 4)
    c.max_queued_messages_set(12)
    return c


def plant_service(zone):
    clone = zone == "clone"
    plant = Boiler(17 if not clone else 29)
    c = client("plant-" + zone)
    online = threading.Event()
    inbox = queue.Queue(maxsize=32)
    snapshot, detached = None, False
    past, future = deque(maxlen=600), deque()
    last_sync = None
    forecast = None
    if clone and (folder := os.getenv("LAB_CHRONOS_DIR")):
        try:
            forecast = load_forecaster(folder)
            logging.info("Chronos-2 Small charge sur CPU")
        except (ImportError, RuntimeError, OSError, ValueError):
            logging.warning("Chronos indisponible ; simulation locale active")

    def connected(conn, userdata, flags, result, properties):
        if not result.is_failure:
            if clone:
                conn.subscribe([(SYNC, 0), (CONTROL, 0), (FORK, 0), (RESET, 0)])
            online.set()

    def message(conn, userdata, msg):
        try:
            inbox.put_nowait((msg.topic, msg.payload))
        except queue.Full:
            logging.warning("Plant inbox full; discarded one message")

    c.on_connect, c.on_message = connected, message
    c.on_disconnect = lambda *_: online.clear()
    c.connect_async(os.environ["BROKER_HOST"], 1884, 20)
    c.loop_start()
    next_tick = time.monotonic()
    try:
        while True:
            if not online.wait(1):
                continue
            try:
                topic, body = inbox.get(timeout=max(0, next_tick - time.monotonic()))
            except queue.Empty:
                if not clone or detached:
                    if future:
                        plant.state = future.popleft()
                    else:
                        plant.step()
                    c.publish(TELEMETRY, plant.state.wire(), retain=True)
                next_tick = time.monotonic() + 1
                continue
            if topic == SYNC:
                try:
                    snapshot = Sample.parse(body)
                except (ValueError, KeyError, TypeError):
                    continue
                now = time.monotonic()
                if last_sync is not None and now - last_sync > 2.5:
                    past.clear()
                if last_sync is not None and past and now - last_sync < .5:
                    past[-1] = snapshot
                else:
                    past.append(snapshot)
                last_sync = now
                if not detached:
                    plant.state = snapshot
                    c.publish(TELEMETRY, snapshot.wire(), retain=True)
            elif topic == RESET:
                if snapshot is not None:
                    detached = False
                    future.clear()
                    plant.state = snapshot
                    c.publish(TELEMETRY, snapshot.wire(), retain=True)
                    c.publish(READY, body)
            elif topic == FORK and snapshot is not None:
                detached = True
                if forecast and len(past) >= 4:
                    try:
                        future.extend(anchored(plant.state, forecast(list(past), 24)))
                        logging.info("Clone : continuation Chronos-2, contexte=%d points", len(past))
                    except (RuntimeError, ValueError, OSError):
                        logging.warning("Prevision inutilisable ; simulation locale active")
            elif topic == CONTROL:
                command = parse_command(body)
                if snapshot is not None and command:
                    detached = True
                    future.clear()
                    plant.apply(command)
                    c.publish(TELEMETRY, plant.state.wire(), retain=True)
    finally:
        c.disconnect()
        c.loop_stop()


class BackendFeeds:
    """Only this adapter crosses networks; public packets are never forwarded raw."""

    def __init__(self, loop, on_sample):
        self.loop, self.on_sample = loop, on_sample
        self.clients = {}
        self.connected = set()
        self.latest = {}
        self.reset_token = None
        self.reset_waiter = None
        self.mirroring = True
        for zone in ("real", "clone"):
            c = client("gateway-feed-" + zone)
            self.clients[zone] = c
            c.user_data_set(zone)
            c.on_connect = self._connect
            c.on_subscribe = self._subscribed
            c.on_disconnect = self._disconnect
            c.on_message = self._message
            c.connect_async(os.getenv(zone.upper() + "_BROKER", zone + "-broker"), 1883, 20)
            c.loop_start()

    def _connect(self, c, zone, flags, rc, props):
        if not rc.is_failure:
            c.subscribe([(TELEMETRY, 0), (READY, 0)] if zone == "clone" else [(TELEMETRY, 0)])

    def _subscribed(self, c, zone, mid, reasons, props):
        if all(not reason.is_failure for reason in reasons):
            self.loop.call_soon_threadsafe(self.connected.add, zone)

    def _disconnect(self, c, zone, flags, rc, props):
        self.loop.call_soon_threadsafe(self.connected.discard, zone)
        self.loop.call_soon_threadsafe(self.latest.pop, zone, None)

    def _message(self, c, zone, msg):
        self.loop.call_soon_threadsafe(self._receive, zone, msg.topic, msg.payload)

    def _receive(self, zone, topic, payload):
        if topic == READY:
            if self.reset_token == payload and self.reset_waiter and not self.reset_waiter.done():
                self.reset_waiter.set_result(True)
            return
        try:
            sample = Sample.parse(payload)
        except (ValueError, TypeError, KeyError):
            return
        self.latest[zone] = (time.monotonic(), sample)
        if zone == "real" and self.mirroring and "clone" in self.connected:
            self.clients["clone"].publish(SYNC, sample.wire())
        self.on_sample(zone, sample)

    def available(self):
        return all(z in self.connected and z in self.latest
                   and time.monotonic() - self.latest[z][0] < 6 for z in ("real", "clone"))

    def clone_command(self, command):
        return self.available() and self.clients["clone"].publish(
            CONTROL, json.dumps(command)).rc == mqtt.MQTT_ERR_SUCCESS

    def reset_clone(self, token):
        self.mirroring = True
        self.reset_token = token
        self.reset_waiter = self.loop.create_future()
        self.clients["clone"].publish(SYNC, self.latest["real"][1].wire())
        self.clients["clone"].publish(RESET, token)
        return self.reset_waiter

    def fork_clone(self):
        if self.mirroring:
            self.mirroring = False
            self.clients["clone"].publish(FORK, b"1")

    def close(self):
        for c in self.clients.values():
            c.disconnect()
            c.loop_stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("zone", choices=("real", "clone"))
    plant_service(parser.parse_args().zone)
