"""Comparer, sur des sessions réservées, les décisions à horizon identique."""

from __future__ import annotations

import argparse
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from lab.brain import FEATURE_NAMES, ML_THRESHOLD, PROFILES, observe, policy
from lab.contract import BAIT

from .brain_data import EARLY, FINAL, Session, generate


class MissingML(RuntimeError):
    """Les extras ne sont pas nécessaires pour --rules-only."""


def exact_triggers(prefix) -> str:
    """Témoin historique : abonnement au sujet EXACT « # » ou au leurre."""
    profile = "normal"
    for event in prefix:
        if event.get("action") == "subscribe":
            if event.get("topic") == "#":
                profile = "recon"
            elif event.get("topic") == BAIT:
                profile = "credentials"
    return profile


def training_rows(sessions: list[Session]) -> tuple[list, list[int]]:
    rows, y = [], []
    for session in sessions:
        for h in EARLY:  # jamais le dernier enregistrement, même pour une session normale
            rows.append(observe(session.prefix(h)).features)
            y.append(PROFILES.index(session.label))
    return rows, y


def metrics(truth, predicted) -> dict:
    """Lignes de la matrice = classes latentes, colonnes = classes prédites."""
    cm = [[0] * len(PROFILES) for _ in PROFILES]
    for actual, guess in zip(truth, predicted, strict=True):
        cm[PROFILES.index(actual)][PROFILES.index(guess)] += 1
    n = sum(map(sum, cm))
    tp = [row[i] for i, row in enumerate(cm)]
    supports = list(map(sum, cm))
    counts = [sum(c) for c in zip(*cm)]
    f1 = [2 * t / (s + p) if s + p else 0.0 for t, s, p in zip(tp, supports, counts)]
    return {
        "sessions": n, "confusion": cm,
        "accuracy": sum(tp) / n, "macro_f1": sum(f1) / len(PROFILES),
        "alarm_on_normal": (supports[0] - tp[0]) / supports[0],
        "alarm_on_non_normal": 1 - (counts[0] - tp[0]) / (n - supports[0]),
    }


def ambiguity(keys, truth) -> dict:
    """Plafond empirique optimiste pour une prédiction déterministe par clé."""
    groups = defaultdict(Counter)
    for key, label in zip(keys, truth, strict=True):
        groups[key][label] += 1
    n = len(truth)
    return {
        "distinct_keys": len(groups),
        "fraction_in_multilabel_groups": sum(
            sum(group.values()) for group in groups.values() if len(group) > 1
        ) / n,
        "empirical_accuracy_ceiling": sum(max(group.values()) for group in groups.values()) / n,
    }


def first_events(by_horizon, n: int) -> list[int | None]:
    return [
        next((h for h in range(1, FINAL + 1) if by_horizon[h][i] != "normal"), None)
        for i in range(n)
    ]


def first_switch(truth, first_events_seen, exact_events) -> dict:
    """Première alarme seulement : après la bascule, plus aucune observation nécessaire."""
    bins = [str(h) for h in range(1, FINAL + 1)] + ["never"]
    by_label = {label: dict.fromkeys(bins, 0) for label in PROFILES}
    leads, paired_leads = [], []
    paired = dict.fromkeys(("earlier", "same", "later", "missed", "no_exact", "early_without_exact"), 0)
    for label, first, reference in zip(truth, first_events_seen, exact_events, strict=True):
        by_label[label][str(first) if first else "never"] += 1
        if label == "normal":
            continue
        if first is not None and first < FINAL:
            leads.append(FINAL - first)
        if reference is None:
            paired["no_exact"] += 1
            paired["early_without_exact"] += int(first is not None and first < FINAL)
        elif first is None:
            paired["missed"] += 1
        elif first < reference:
            paired["earlier"] += 1
            paired_leads.append(reference - first)
        else:
            paired["same" if first == reference else "later"] += 1
    return {
        "by_class_and_first_event": by_label,
        "non_normal_early": len(leads),
        "non_normal_total": sum(label != "normal" for label in truth),
        "median_lead_events_among_early": median(leads) if leads else None,
        "paired_non_normal_vs_exact": {
            **paired, "median_lead_when_earlier": median(paired_leads) if paired_leads else None,
        },
    }


def run(
    *, seed: int = 2026, train_per_class: int = 160, test_per_class: int = 80,
    rules_only: bool = False, save_model: Path | None = None,
) -> dict:
    if not 0 <= seed < 2**31:
        raise ValueError("La graine doit être un entier entre 0 et 2147483647.")
    if save_model and (rules_only or save_model.suffix.lower() != ".ubj"):
        raise ValueError("--save-model demande les extras ML et un fichier .ubj.")
    train = generate("train", train_per_class, seed)
    test = generate("test", test_per_class, seed)
    if {s.key for s in train} & {s.key for s in test} or (
        {s.template for s in train} & {s.template for s in test}
    ):
        raise ValueError("Les sessions et les gabarits doivent être disjoints.")
    truth = [s.label for s in test]
    report = {
        "seed": seed, "python": platform.python_version(),
        "class_order": list(PROFILES), "features": list(FEATURE_NAMES),
        "train_sessions": len(train), "test_sessions": len(test),
        "train_templates_observed": sorted({s.template for s in train}),
        "test_templates_observed": sorted({s.template for s in test}),
        "training_rows_fitted": 0, "model": None, "horizons": {},
    }
    ml = booster = None
    if not rules_only:
        try:
            from . import brain_xgb as ml
        except Exception as exc:  # y compris les exceptions du chargeur natif
            raise MissingML(
                f"Extras ML indisponibles ({exc}). Voir requirements-ml.txt "
                "et docs/evaluation.md, ou utiliser --rules-only."
            ) from exc
        rows, y = training_rows(train)
        booster = ml.train(rows, y, seed)
        report["training_rows_fitted"] = len(rows)
        report["model"] = {
            "xgboost": ml.xgb.__version__, "numpy": ml.np.__version__,
            "params": {**ml.PARAMS, "seed": seed}, "rounds": ml.ROUNDS,
            "decision_threshold": ML_THRESHOLD,
        }

    paths = defaultdict(dict)
    for h in (*EARLY, FINAL):
        prefixes = [s.prefix(h) for s in test]
        observations = [observe(p) for p in prefixes]
        rows = [obs.features for obs in observations]
        guesses = {
            "exact": [exact_triggers(p) for p in prefixes],
            "rules": [policy(obs, "real").profile for obs in observations],
        }
        if ml is not None:
            scores = ml.predict(booster, rows)
            guesses["xgb_raw"] = [PROFILES[int(s.argmax())] for s in scores]
            guesses["xgb_guarded"] = [
                policy(obs, "real", s).profile for obs, s in zip(observations, scores, strict=True)
            ]
        result = {"methods": {name: metrics(truth, values) for name, values in guesses.items()}}
        if h in EARLY:
            record_keys = [tuple((e["action"], e["topic"]) for e in p) for p in prefixes]
            result["ambiguity"] = {
                "records": ambiguity(record_keys, truth), "features": ambiguity(rows, truth),
            }
        report["horizons"][str(h)] = result
        for name, values in guesses.items():
            if name != "xgb_raw":  # score scientifique, pas une politique de routage
                paths[name][h] = values

    first = {name: first_events(path, len(test)) for name, path in paths.items()}
    report["first_clone"] = {
        name: first_switch(truth, events, first["exact"]) for name, events in first.items()
    }
    if ml is not None:
        # Première session du test dans chaque classe, indépendamment du succès.
        chosen = [next(s for s in test if s.label == label) for label in PROFILES]
        prefixes = [s.prefix(EARLY[-1]) for s in chosen]
        explanation = ml.explain(booster, [observe(p).features for p in prefixes])
        for s, prefix, ex in zip(chosen, prefixes, explanation["examples"], strict=True):
            ex.update(label=s.label, read_topics=[e["topic"] for e in prefix[1:]])
        report["treeshap_at_3"] = explanation
        if save_model:
            booster.save_model(str(save_model))
    return report


def print_summary(report: dict) -> None:
    print(f"Test : {report['test_sessions']} sessions ; graine {report['seed']}.")
    print("Lectures*  Méthode        Exactitude  Macro-F1  Alarme/normal  Alarme/non-normal")
    for h, item in report["horizons"].items():
        for name, m in item["methods"].items():
            print(f"{h:9}  {name:12}  {m['accuracy']:10.3f}  {m['macro_f1']:8.3f}"
                  f"  {m['alarm_on_normal']:13.3f}  {m['alarm_on_non_normal']:17.3f}")
        if "ambiguity" in item:
            a = item["ambiguity"]["records"]
            print(f"  Traces partagées entre étiquettes : {a['fraction_in_multilabel_groups']:.1%}"
                  f" ; plafond empirique sur ces traces : {a['empirical_accuracy_ceiling']:.1%}.")
    print(f"* {FINAL} inclut l'observation finale, jamais utilisée pour ajuster le modèle.")
    for name, item in report["first_clone"].items():
        print(f"{name} : bascule précoce pour {item['non_normal_early']}"
              f"/{item['non_normal_total']} sessions non normales.")
    if "treeshap_at_3" in report:
        for ex in report["treeshap_at_3"]["examples"]:
            top = ex["features"][0]
            print(f"TreeSHAP ({ex['predicted']} vs {ex['runner_up']}, étiquette {ex['label']}) :"
                  f" {top['name']}={top['value']}, contribution à l'écart {top['delta_gap']:+.3f}.")
    else:
        print("Règles seules : ni modèle entraîné, ni mesure ML, ni TreeSHAP.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=2026, help="graine des deux lots et du modèle")
    parser.add_argument("--train-per-class", type=int, default=160)
    parser.add_argument("--test-per-class", type=int, default=80)
    parser.add_argument("--rules-only", action="store_true", help="bibliothèque standard seule")
    parser.add_argument("--save-model", type=Path, help="modèle local .ubj pour LAB_MODEL")
    parser.add_argument("--json", type=Path, help="rapport détaillé UTF-8 (dossier existant)")
    args = parser.parse_args()
    try:
        report = run(
            seed=args.seed, train_per_class=args.train_per_class,
            test_per_class=args.test_per_class, rules_only=args.rules_only,
            save_model=args.save_model,
        )
        if args.json:
            args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (MissingML, ValueError, OSError) as exc:
        parser.exit(2, f"Évaluation interrompue : {exc}\n")
    print_summary(report)


if __name__ == "__main__":
    main()
