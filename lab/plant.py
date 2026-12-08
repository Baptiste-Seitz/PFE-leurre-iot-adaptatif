"""A one-second, software-only boiler model shared by the two plants."""

import json
import math
import random
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    temperature: float = 72.5
    pressure: float = 4.2
    valve_open: bool = True
    status: str = "RUNNING"

    def wire(self, ts=None):
        return json.dumps({
            "timestamp": int(time.time() if ts is None else ts),
            "device_id": "PLC_BOILER_01_SEC_B",
            "metrics": {"temperature_c": round(self.temperature, 2),
                        "pressure_bar": round(self.pressure, 2),
                        "pump_running": self.status == "RUNNING",
                        "flow_l_min": (round(6 * math.sqrt(max(0, self.pressure)), 1)
                                       if self.status == "RUNNING" and self.valve_open else 0.0),
                        "valve_open": self.valve_open, "system_status": self.status},
        }, separators=(",", ":"), allow_nan=False).encode()

    @classmethod
    def parse(cls, payload):
        metrics = json.loads(payload)["metrics"]
        temp, pressure = float(metrics["temperature_c"]), float(metrics["pressure_bar"])
        valve, status = metrics["valve_open"], metrics["system_status"]
        if not (0 <= temp <= 120 and 0 <= pressure <= 12 and
                type(valve) is bool and status in ("RUNNING", "SHUTDOWN")):
            raise ValueError("sample outside laboratory envelope")
        return cls(temp, pressure, valve, status)


def parse_command(payload):
    """Only the two documented, typed simulation controls are accepted."""
    try:
        data = json.loads(payload)
    except (ValueError, TypeError, UnicodeError):
        return None
    if not isinstance(data, dict):
        return None
    if data == {"action": "SHUTDOWN"}:
        return data
    if (set(data) == {"action", "value"} and data["action"] == "SET_VALVE"
            and type(data["value"]) is bool):
        return data
    return None


class Boiler:
    def __init__(self, seed=17):
        self.state = Sample()
        self.rng = random.Random(seed)
        self.tick = 0

    def apply(self, command):
        s = self.state
        if command["action"] == "SHUTDOWN":
            self.state = Sample(s.temperature, s.pressure, False, "SHUTDOWN")
        elif command["action"] == "SET_VALVE":
            self.state = Sample(s.temperature, s.pressure, command["value"], s.status)
        else:
            raise ValueError("unknown simulation control")

    def step(self):
        self.tick += 1
        s = self.state
        running = s.status == "RUNNING"
        target = (72.5 if s.valve_open else 75.5) + 0.65 * math.sin(self.tick / 13)
        temp = (s.temperature + 0.15 * (target - s.temperature) + self.rng.uniform(-0.08, 0.08)
                if running else 24 + (s.temperature - 24) * 0.979)
        pressure_target = (max(0.0, temp - 24) * 0.086 + (0 if s.valve_open else 0.20)
                           if running else 0.0)
        pressure = s.pressure + (0.18 if running else 0.065) * (pressure_target - s.pressure)
        self.state = Sample(temp, max(0, pressure), s.valve_open, s.status)
        return self.state
