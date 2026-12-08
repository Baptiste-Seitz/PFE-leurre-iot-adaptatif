"""Synthetic counterfactual only: compare three single-choice exhibit policies."""

import argparse
import json
import random
import statistics


PROFILES = ("recon", "credentials", "control")
VIEWS = ("inventaire", "archives", "console")
# Hypotheses, NOT measurements: probability of one additional synthetic interaction.
REWARD = ((.66, .30, .27), (.31, .72, .26), (.28, .25, .76))


def trial(seed, n, epsilon=.12):
    world = random.Random(seed)
    explore = random.Random(seed + 100_003)
    uniform = random.Random(seed + 200_003)
    values = [[0.0] * 3 for _ in PROFILES]
    visits = [[0] * 3 for _ in PROFILES]
    totals = dict(fixed=0, uniform=0, bandit=0, oracle=0)
    for _ in range(n):
        i = world.randrange(3)
        outcomes = [int(world.random() < p) for p in REWARD[i]]
        unseen = [j for j in range(3) if visits[i][j] == 0]
        arm = (explore.choice(unseen) if unseen else explore.randrange(3)
               if explore.random() < epsilon else max(range(3), key=values[i].__getitem__))
        visits[i][arm] += 1
        values[i][arm] += (outcomes[arm] - values[i][arm]) / visits[i][arm]
        for name, j in (("fixed", 0), ("uniform", uniform.randrange(3)), ("bandit", arm),
                        ("oracle", max(range(3), key=REWARD[i].__getitem__))):
            totals[name] += outcomes[j]
    return {k: v / n for k, v in totals.items()}


def evaluate(n=200, seeds=50):
    rates = [trial(i, n) for i in range(seeds)]
    return {"sessions_per_seed": n, "seeds": seeds, "assumed_rewards": REWARD,
            "mean_reward": {k: round(statistics.mean(row[k] for row in rates), 4) for k in rates[0]},
            "scope": "Simulation uniquement. Profils connus et réactions supposées, pas des visiteurs mesurés."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=int, default=200)
    args = parser.parse_args()
    if not 10 <= args.sessions <= 10000:
        parser.error("--sessions doit être compris entre 10 et 10000.")
    print(json.dumps(evaluate(args.sessions), ensure_ascii=False, indent=2))
