"""Décision locale sur le seul préfixe observable d'une connexion."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Mapping, NamedTuple, Sequence

from .contract import BAIT, CATALOG, CONTROL, TELEMETRY


PROFILES = ("normal", "recon", "credentials", "control")  # ordre du modèle
MODEL_SCHEMA = "public-read-prefix-v1"
ML_THRESHOLD = 0.60  # fixé avant l'évaluation ; pas une probabilité calibrée


@dataclass(frozen=True)
class Decision:
    profile: str
    route: str
    reason: str


class Features(NamedTuple):
    catalog_read: int
    telemetry_read: int
    wide_filter: int
    machinery_filter: int
    admin_read: int
    control_read: int
    catalog_then_target: int


FEATURE_NAMES = Features._fields
_TARGETED = {"machinery_filter", "admin_read", "control_read"}
_INTERPRETATION = {
    "recon": "lecture exploratoire",
    "credentials": "intérêt pour les accès",
    "control": "intérêt pour la commande",
}


@dataclass(frozen=True)
class Observation:
    features: Features
    explicit: str | None = None

    @property
    def can_score(self) -> bool:
        f = self.features
        # Ni un joker, ni sa répétition, ni de simples lectures d'exploitation
        # ne peuvent justifier à eux seuls une bascule par le modèle.
        return bool(
            not self.explicit
            and (f.catalog_read or f.telemetry_read or f.control_read)
            and (f.machinery_filter or f.admin_read or f.control_read)
            and sum(f[:6]) >= 2
        )


def observe(history: Iterable[Mapping]) -> Observation:
    """Aucun ID, temps, contenu, effet, score précédent ou événement futur."""
    seen: set[str] = set()
    explicit = None
    for event in history:
        action, topic = event.get("action"), event.get("topic")
        if action == "publish" and topic == CONTROL:
            explicit = "control"
            continue
        if action != "subscribe" or not isinstance(topic, str):
            continue
        if topic == BAIT:
            explicit = "credentials"
            continue
        if topic == CATALOG:
            name = "catalog_read"
        elif topic == TELEMETRY:
            name = "telemetry_read"
        elif topic == CONTROL:  # lire n'est pas écrire
            name = "control_read"
        elif topic in {"#", "+", "factory/#", "factory/+"}:
            name = "wide_filter"
        elif topic.startswith("factory/machinery/") and any(
            level in {"+", "#"} for level in topic.split("/")
        ):
            name = "machinery_filter"
        elif topic.startswith("factory/admin/"):
            name = "admin_read"
        else:
            continue
        if name in _TARGETED and "catalog_read" in seen:
            seen.add("catalog_then_target")
        seen.add(name)
    return Observation(Features(*(int(k in seen) for k in FEATURE_NAMES)), explicit)


def policy(
    obs: Observation, previous_route: str, scores: Sequence[float] | None = None
) -> Decision:
    """Même politique pure pour la passerelle et les comparaisons hors ligne."""
    f = obs.features
    if obs.explicit == "control":
        profile, reason = "control", "Publication observée sur le sujet de commande."
    elif obs.explicit == "credentials":
        profile, reason = "credentials", "Abonnement explicite au sujet leurre des accès."
    else:
        profile = "normal"
        reason = "Pas d’indice concordant dans les lectures observées."
        if f.wide_filter:
            reason = "Le filtre large, même répété, ne suffit pas à établir une intention."
        if (
            f.catalog_then_target
            and (f.wide_filter or f.machinery_filter + f.admin_read + f.control_read >= 2)
        ):
            profile = "recon"
            reason = "Catalogue suivi d’une lecture ciblée, avec un autre périmètre consulté."
        if obs.can_score and scores is not None and len(scores) == len(PROFILES):
            if all(math.isfinite(p) and 0 <= p <= 1 for p in scores):
                i = max(range(len(PROFILES)), key=lambda k: scores[k])
                if i != 0 and scores[i] >= ML_THRESHOLD:
                    profile = PROFILES[i]
                    cues = ", ".join(
                        name for flag, name in (
                            (f.catalog_read, "catalogue"), (f.telemetry_read, "télémétrie"),
                            (f.wide_filter, "filtre large"), (f.machinery_filter, "filtre machines"),
                            (f.admin_read, "zone administration"), (f.control_read, "sujet de commande"),
                        ) if flag
                    )
                    reason = (
                        f"Lectures observées : {cues}. Préfixe compatible avec « {_INTERPRETATION[profile]} » "
                        f"(score du modèle synthétique : {scores[i]:.2f})."
                    )
    route = "clone" if previous_route == "clone" or profile != "normal" else "real"
    if previous_route == "clone" and profile == "normal":
        reason += " Le clone reste affecté à cette connexion."
    return Decision(profile, route, reason)


@lru_cache(maxsize=1)
def _load_model(path: str):
    """Un seul chargement par chemin actif, y compris en cas d'échec."""
    try:
        if "://" in path or path.startswith(("//", "\\\\")) or not Path(path).is_file():
            return None
        import xgboost as xgb

        booster = xgb.Booster(params={"nthread": 1})
        booster.load_model(path)
        booster.set_param({"nthread": 1, "device": "cpu"})
        if (
            booster.attr("lab_schema") != MODEL_SCHEMA
            or booster.attr("lab_profiles") != ",".join(PROFILES)
            or booster.feature_names != list(FEATURE_NAMES)
        ):
            return None
        return booster
    except Exception:
        # Selon la distribution, un binaire natif manquant peut aussi lever
        # XGBoostLibraryNotFound (qui n'est pas toujours une ImportError).
        return None


def prepare_model() -> bool:
    path = os.environ.get("LAB_MODEL")
    return bool(path and _load_model(path) is not None)


@lru_cache(maxsize=128)
def _margin_reason(path: str, features: Features, best: int, second: int) -> str:
    """Signed contribution to best vs runner-up, not probability points."""
    import numpy as np
    import xgboost as xgb

    model = _load_model(path)
    matrix = xgb.DMatrix(np.asarray([features], dtype=np.float32),
                         feature_names=list(FEATURE_NAMES), nthread=1)
    phi = model.predict(matrix, pred_contribs=True, strict_shape=True)[0]
    gap = phi[best, :-1] - phi[second, :-1]
    k = int(np.argmax(np.abs(gap)))
    names = ("catalogue", "télémétrie", "filtre large", "filtre machines",
             "lecture administrative", "lecture de commande", "ciblage après catalogue")
    return (f" TreeSHAP : {names[k]} ({'présent' if features[k] else 'absent'}), "
            f"{float(gap[k]):+.2f} sur l'écart de marge face à « {PROFILES[second]} ».")


def decide(history: Iterable[Mapping], previous_route: str = "real") -> Decision:
    """Renvoie l'intention de la trace et la route, jamais une autorisation d'écrire."""
    obs = observe(history)
    path = os.environ.get("LAB_MODEL")
    if not path or not obs.can_score:
        return policy(obs, previous_route)
    model = _load_model(path)
    if model is not None:
        try:
            import numpy as np

            scores = model.inplace_predict(
                np.asarray([obs.features], dtype=np.float32), strict_shape=True,
                validate_features=False,  # ordre contrôlé au chargement, tuple de schéma fixe
            )
            if scores.shape == (1, len(PROFILES)):
                result = policy(obs, previous_route, scores[0])
                best, second = sorted(range(len(PROFILES)), key=lambda i: -scores[0, i])[:2]
                if best != 0 and scores[0, best] >= ML_THRESHOLD:
                    try:
                        reason = _margin_reason(path, obs.features, best, second)
                    except (OSError, ValueError, ImportError):
                        reason = " Explication de marge indisponible."
                    result = replace(result, reason=result.reason + reason)
                return result
        except Exception:
            # Le composant facultatif ne doit jamais interrompre la politique.
            pass
    fallback = policy(obs, previous_route)
    return replace(fallback, reason=fallback.reason + " Modèle indisponible ; règles locales.")
