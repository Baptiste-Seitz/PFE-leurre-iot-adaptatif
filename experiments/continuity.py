"""Forecast benchmark on a software process; no claim about physical equipment."""

import argparse
import json
import math
import random
import statistics
import time
from pathlib import Path

from lab.forecast import load_forecaster
from lab.plant import Boiler, Sample


def cases(n=32, context=120, horizon=12):
    for i in range(n):
        boiler = Boiler(170 + i)
        for _ in range(i * 3):
            boiler.step()
        past = [boiler.step() for _ in range(context)]
        future = [boiler.step() for _ in range(horizon)]
        yield past, future


def score(past, future, predicted):
    if len(predicted) != len(future):
        raise ValueError("Prévision incomplète.")
    return {
        "junction_delta_c": abs(predicted[0].temperature - past[-1].temperature),
        "temperature_mae_c": statistics.mean(abs(p.temperature - t.temperature)
                                             for p, t in zip(predicted, future)),
        "pressure_mae_bar": statistics.mean(abs(p.pressure - t.pressure)
                                            for p, t in zip(predicted, future)),
    }


def simple(past, horizon, i):
    anchor = past[-1]
    twin = Boiler(830 + i)
    twin.state = anchor
    rng = random.Random(1200 + i)
    return {
        "independent_noise": [Sample(rng.uniform(68, 78), rng.uniform(3.8, 4.6))
                              for _ in range(horizon)],
        "persistence": [anchor] * horizon,
        "reactive_twin": [twin.step() for _ in range(horizon)],
    }


def evaluate(n=32, chronos=None):
    rows = {}
    for i, (past, future) in enumerate(cases(n)):
        predictions = simple(past, len(future), i)
        duration = None
        if chronos:
            before = time.perf_counter()
            predictions["chronos2_cpu"] = chronos(past, len(future))
            duration = (time.perf_counter() - before) * 1000
        for name, values in predictions.items():
            row = score(past, future, values)
            if name == "chronos2_cpu":
                row["inference_ms"] = duration
            if not all(math.isfinite(v) for v in row.values()):
                raise ValueError("Prévision non finie.")
            rows.setdefault(name, []).append(row)
    return {"cases": n, "context_seconds": 120, "horizon_seconds": 12,
            "series": "synthetic_boiler_running", "mean": {
                name: {k: round(statistics.mean(r[k] for r in series), 5) for k in series[0]}
                for name, series in rows.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chronos-dir", type=Path, help="Répertoire local des poids Amazon Chronos-2.")
    parser.add_argument("--cases", type=int, default=32)
    args = parser.parse_args()
    if not 1 <= args.cases <= 128:
        parser.error("--cases doit être compris entre 1 et 128.")
    if args.chronos_dir and not args.chronos_dir.is_dir():
        parser.error("Les poids Chronos-2 doivent déjà être présents en local.")
    predictor = load_forecaster(args.chronos_dir) if args.chronos_dir else None
    print(json.dumps(evaluate(args.cases, predictor), indent=2))
