"""Sessions synthétiques : des enregistrements en mémoire, pas de client réseau."""

from __future__ import annotations

import random
from dataclasses import dataclass

from lab.brain import PROFILES
from lab.contract import BAIT, BASE, CATALOG, CONTROL, TELEMETRY


# Trois lectures avant l'observation finale. Une lettre = une famille de sujets
# publics, et non une classe. Chaque gabarit peut appartenir aux quatre classes.
EARLY = (1, 2, 3)
FINAL = 4
TEMPLATES = {
    "train": (
        ("TWT", "LTT", "WTL", "TTL"),
        ("LWM", "WLM", "TML", "MLW"),
        ("LAW", "WLA", "TAL", "ALW"),
        ("LCT", "WLC", "TCL", "CLW"),
    ),
    "test": (
        ("WWT", "TWL", "LWT"),
        ("LMW", "WML", "MWL", "LTM"),
        ("LWA", "LTA", "AWL", "WAL"),
        ("LWC", "CTL", "TCW", "WCL"),
    ),
}
# Mélanges hypothétiques : routine / inventaire / administration / interface.
# Le recouvrement est voulu : l'étiquette de la session n'est pas celle d'une lecture.
STYLE_WEIGHTS = {
    "normal": (70, 14, 8, 8),
    "recon": (14, 66, 10, 10),
    "credentials": (14, 10, 68, 8),
    "control": (14, 10, 8, 68),
}
_MACHINERY = {
    "train": ("factory/machinery/+/telemetry", "factory/machinery/#"),
    "test": ("factory/machinery/+/+", BASE + "/#"),
}
_ADMIN = {"train": "factory/admin/+", "test": "factory/admin/#"}


@dataclass(frozen=True)
class Session:
    key: str
    template: str
    label: str
    records: tuple[dict, ...]

    def prefix(self, horizon: int) -> tuple[dict, ...]:
        if not 1 <= horizon <= FINAL:
            raise ValueError("Horizon hors session.")
        return self.records[: horizon + 1]  # inclut connect, qui précède la lecture 1


def _read_topic(code: str, split: str, rng: random.Random) -> str:
    if code == "W":
        return rng.choice(("factory/#", "factory/+"))
    if code == "M":
        return rng.choice(_MACHINERY[split])
    return {"T": TELEMETRY, "L": CATALOG, "A": _ADMIN[split], "C": CONTROL}[code]


def _last_observation(label: str, split: str, rng: random.Random) -> tuple[str, str]:
    if label == "credentials":
        return "subscribe", BAIT
    if label == "control":
        return "publish", CONTROL
    if label == "recon":
        return "subscribe", "#" if rng.random() < 0.60 else rng.choice(_MACHINERY[split])
    return "subscribe", "#" if rng.random() < 0.10 else TELEMETRY


def generate(split: str, per_class: int, seed: int) -> list[Session]:
    """Lots équilibrés et indépendants ; séparer les sessions AVANT les préfixes."""
    if split not in TEMPLATES or per_class < 1:
        raise ValueError("Lot inconnu ou nombre de sessions non positif.")
    rng = random.Random(f"{seed}/{split}")
    labels = list(PROFILES) * per_class
    rng.shuffle(labels)
    sessions = []
    for i, label in enumerate(labels):
        style = rng.choices(range(4), weights=STYLE_WEIGHTS[label])[0]
        template = rng.choice(TEMPLATES[split][style])
        records = [{"action": "connect", "topic": "", "ts": 0.0}]
        for step, token in enumerate(template, start=1):
            records.append(
                {"action": "subscribe", "topic": _read_topic(token, split, rng), "ts": float(step)}
            )
        action, topic = _last_observation(label, split, rng)
        records.append({"action": action, "topic": topic, "ts": float(FINAL)})
        sessions.append(Session(f"{split}/{i}", template, label, tuple(records)))
    return sessions
