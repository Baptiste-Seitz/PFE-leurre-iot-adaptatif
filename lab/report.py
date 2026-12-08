"""Lecture seule du journal v1 et rapport d'incident, sans dépendance tierce."""

from __future__ import annotations

import argparse
import hashlib
import html
import math
import os
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Sequence

from lab.contract import ARCHIVES, BAIT, CATALOG, CHECK, CONTROL, SHEETS, TELEMETRY

DEFAULT_DB = "data/lab.sqlite3"
RUN_LIMIT = 40
EVENT_LIMIT = 256
SAMPLE_LIMIT = 320  # Par zone : un clone très bavard ne masque pas la référence.
ZONES = ("real", "clone")
ZONES_FR = {"real": "Référence simulée", "clone": "Clone"}
MODES = {"live": "Direct MQTT local", "interactive": "Visite libre du pupitre · MQTT", "replay": "Rejeu hors réseau"}
PROFILES = {
    "normal": "Usage normal",
    "recon": "Reconnaissance",
    "credentials": "Recherche d’identifiants",
    "control": "Tentative de commande",
}
ACTIONS = {
    "connect": "Connexion",
    "subscribe": "Abonnement",
    "unsubscribe": "Désabonnement",
    "publish": "Publication",
    "disconnect": "Déconnexion",
}
EFFECTS = {
    "marker_delivered": "Marqueur remis",
    "marker_matched": "Correspondance du marqueur",
    "clone_command": "Commande consignée côté clone",
    "denied": "Refus consigné",
}
MISSING = "Non renseigné"


class JournalError(Exception):
    """Message fixe, présentable en français, sans donnée de la base."""


@dataclass(frozen=True)
class Run:
    id: str
    mode: str
    started: float
    ended: float | None


@dataclass(frozen=True)
class Event:
    id: int
    ts: float
    session: str | None
    action: str
    topic: str
    profile: str
    route: str
    reason: str
    switched: int
    latency_ms: float | None
    effect: str


@dataclass(frozen=True)
class Sample:
    id: int
    ts: float
    zone: str
    temperature: float | None
    pressure: float | None
    valve_open: int | None
    status: str


@dataclass(frozen=True)
class Snapshot:
    run: Run
    until: float | None
    events: tuple[Event, ...]  # Ordre (ts, id) croissant dans chaque série.
    real: tuple[Sample, ...]
    clone: tuple[Sample, ...]
    more_events: bool
    more_real: bool
    more_clone: bool


def db_path() -> str:
    return os.environ.get("LAB_DB") or DEFAULT_DB


def _frozen_stamp(db: Path) -> tuple[int, ...]:
    if any(Path(str(db) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise JournalError("Copie non isolée : fichiers auxiliaires présents. Utiliser la lecture WAL normale.")
    stat = db.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


@contextmanager
def open_journal(path: str | Path, *, frozen_copy: bool = False) -> Iterator[sqlite3.Connection]:
    """Transaction de lecture courte et cohérente, y compris avec un écrivain WAL."""
    try:
        db = Path(path).expanduser()
        if not db.is_file():
            raise JournalError("Journal absent ou inaccessible. En attente du fichier SQLite.")
        # as_uri protège notamment #, % et ?. Aucun repli automatique sur immutable :
        # il ignorerait les transactions validées présentes uniquement dans le WAL.
        db = db.resolve()
        stamp = _frozen_stamp(db) if frozen_copy else None
        uri = db.as_uri() + ("?mode=ro&immutable=1" if frozen_copy else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None, timeout=0.5)) as con:
            con.execute("PRAGMA query_only = ON")
            con.execute("PRAGMA trusted_schema = OFF")
            con.execute("BEGIN")
            yield con
        if frozen_copy and stamp != _frozen_stamp(db):
            raise JournalError("Le fichier a changé : lecture de la copie figée annulée.")
    except sqlite3.Error as exc:
        if "no such table" in str(exc) or "no such column" in str(exc):
            raise JournalError("Journal en préparation ou schéma différent du contrat v1.") from exc
        raise JournalError(
            "Journal momentanément illisible. Vérifier le fichier, les droits et, "
            "en mode WAL, la visibilité du répertoire contenant -wal et -shm."
        ) from exc
    except (OSError, ValueError) as exc:
        raise JournalError("Chemin du journal non accessible.") from exc


def recent_runs(path: str | Path, *, frozen_copy: bool = False) -> tuple[Run, ...]:
    """Liste bornée pour le sélecteur. Une archive plus ancienne reste ouvrable par ID."""
    with open_journal(path, frozen_copy=frozen_copy) as con:
        return tuple(Run(*r) for r in con.execute(
            "SELECT id, mode, started, ended FROM runs ORDER BY started DESC, id DESC LIMIT ?",
            (RUN_LIMIT,),
        ))


def _run(con: sqlite3.Connection, run_id: str | None) -> Run:
    sql = "SELECT id, mode, started, ended FROM runs"
    if run_id is None:
        row = con.execute(sql + " ORDER BY started DESC, id DESC LIMIT 1").fetchone()
    else:
        row = con.execute(sql + " WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise JournalError("Aucune exécution enregistrée." if run_id is None
                           else "Exécution introuvable dans ce journal.")
    return Run(*row)


def replay_bounds(path: str | Path, run_id: str, *, frozen_copy: bool = False) -> tuple[float, float] | None:
    """Bornes du curseur, sans charger l'historique complet en mémoire."""
    with open_journal(path, frozen_copy=frozen_copy) as con:
        run = _run(con, run_id)
        times = [finite(run.started), finite(run.ended)]
        if all(t is not None and utc(t) != MISSING for t in times) and times[0] <= times[1]:
            return times[0], times[1]
        for table in ("events", "samples"):
            for order in ("ASC", "DESC"):
                row = con.execute(
                    f"SELECT ts FROM {table} WHERE run_id = ? AND ts IS NOT NULL "
                    f"ORDER BY ts {order} LIMIT 1", (run_id,),
                ).fetchone()
                if row:
                    times.append(finite(row[0]))
    valid = [v for v in times if v is not None and utc(v) != MISSING]
    return (min(valid), max(valid)) if valid else None


def read_snapshot(path: str | Path, run_id: str | None = None,
                  until: float | None = None, *, frozen_copy: bool = False) -> Snapshot:
    """Fenêtre la plus récente de l'exécution, éventuellement arrêtée à ``ts <= until``."""
    if until is not None and finite(until) is None:
        raise JournalError("La borne de relecture doit être un temps Unix fini, en secondes.")
    with open_journal(path, frozen_copy=frozen_copy) as con:
        run = _run(con, run_id)
        where = " WHERE run_id = ?"
        params: tuple = (run.id,)
        if until is not None:
            where += " AND ts <= ?"
            params += (until,)
        # Le journal est append-only ; ces lectures suivent les index (run_id, id)
        # et (run_id, zone, id), sans retrier toute la télémétrie à chaque pulsation.
        tail = " ORDER BY id DESC LIMIT ?"
        rows = con.execute(
            "SELECT id, ts, session, action, topic, profile, route, reason, switched, "
            "latency_ms, effect FROM events" + where + tail, params + (EVENT_LIMIT + 1,),
        ).fetchall()
        def chronological(row):
            ts = finite(row[1])
            return (ts if ts is not None else -math.inf, row[0])

        events = tuple(Event(*r) for r in sorted(rows[:EVENT_LIMIT], key=chronological))
        samples, more = {}, {}
        for zone in ZONES:
            points = con.execute(
                "SELECT id, ts, zone, temperature, pressure, valve_open, status FROM samples"
                + where + " AND zone = ?" + tail, params + (zone, SAMPLE_LIMIT + 1),
            ).fetchall()
            samples[zone] = tuple(Sample(*r) for r in sorted(points[:SAMPLE_LIMIT], key=chronological))
            more[zone] = len(points) > SAMPLE_LIMIT
        return Snapshot(run, until, events, samples["real"], samples["clone"],
                        len(rows) > EVENT_LIMIT, more["real"], more["clone"])


def clean_text(value: object, limit: int = 240) -> str:
    """Une seule ligne, de taille bornée, sans contrôles terminal/bidi."""
    if value is None:
        return ""
    raw = str(value)
    excerpt = raw[:limit - 1] if len(raw) > limit else raw
    text = "".join(" " if c.isspace() or unicodedata.category(c) in
                   {"Cc", "Cf", "Cs", "Zl", "Zp"} else c for c in excerpt)
    return " ".join(text.split()) + ("…" if len(raw) > limit else "")


def md(value: object) -> str:
    # Cellules sans HTML actif, lignes injectées, liens, images ou séparateurs de tableau.
    text = html.escape(clean_text(value), quote=False)
    # Ces champs sont toujours inline. Conserver le tiret et le point des ID ordinaires.
    text = re.sub(r"([\\`*_{}\[\]()#+!|:$~=@])", r"\\\1", text)
    return re.sub(r"\bwww\.", lambda m: m[0][:-1] + r"\.", text, flags=re.IGNORECASE) or "—"


def finite(value: object) -> float | None:
    if not isinstance(value, (int, float)):
        return None
    try:
        n = float(value)
    except OverflowError:
        return None
    return n if math.isfinite(n) else None


def utc(ts: object, *, short: bool = False) -> str:
    seconds = finite(ts)
    if seconds is None:
        return MISSING
    try:
        dt = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=seconds)
    except (ValueError, OverflowError):
        return MISSING
    stamp = dt.isoformat(sep=" ", timespec="milliseconds")[:-6]
    return stamp[11:] if short else stamp + " UTC"


def number(value: object) -> str:
    n = finite(value)
    return MISSING if n is None else format(n, ".6g").replace(".", ",")


def label(mapping: dict[str, str], key: str | None) -> str:
    if not key:
        return MISSING
    return mapping.get(key, f"Non répertorié : {clean_text(key)}")


def effect_name(key: str | None) -> str:
    return label(EFFECTS, key) if key else "Aucun effet consigné"


def valve(value: object) -> str:
    return {0: "Fermée", 1: "Ouverte"}.get(value, MISSING)


def latency_values(events: Sequence[Event]) -> list[float]:
    return sorted(v for e in events if (v := finite(e.latency_ms)) is not None and v >= 0)


def p95(values: Sequence[float]) -> float | None:
    """Rang supérieur sur des durées déjà triées ; zéro est une valeur, pas une absence."""
    return values[(95 * len(values) + 99) // 100 - 1] if values else None


def activity(e: Event) -> str:
    if e.action == "subscribe":
        return {TELEMETRY: "Lire les instruments", CATALOG: "Ouvrir l’inventaire",
                ARCHIVES: "Consulter le classeur de maintenance", BAIT: "Lire le bon OT-214",
                CONTROL: "Ouvrir la console de conduite",
                **{t: "Lire la fiche " + tag for tag, t in SHEETS.items()}}.get(e.topic, "Consulter un sujet")
    if e.action == "publish" and e.topic == CONTROL:
        return "Demander une manœuvre"
    if e.action == "publish" and e.topic == CHECK:
        return "Pointer le bon OT-214"
    return label(ACTIONS, e.action)


def after_switch(events: Sequence[Event]) -> tuple[Event | None, tuple[Event, ...]]:
    """The triggering request is evidence of a switch, not a later visitor choice."""
    first = min((e for e in events if e.switched == 1), key=lambda e: e.id, default=None)
    if first is None:
        return None, ()
    later = sorted((e for e in events if e.session == first.session and e.id > first.id
                    and e.route == "clone" and e.action in ("subscribe", "publish")), key=lambda e: e.id)
    return first, tuple(later)


def _advice(s: Snapshot) -> list[str]:
    effects = {e.effect: e.id for e in s.events if e.effect}
    advice = []
    if "marker_matched" in effects:
        advice.append(f"Év. #{effects['marker_matched']} — Correspondance consignée : "
                      "rapprocher remise et vérification du "
                      "marqueur dans la chronologie de la session, sans en déduire une identité.")
    elif "marker_delivered" in effects:
        advice.append(f"Év. #{effects['marker_delivered']} — Remise consignée : "
                      "chercher une éventuelle vérification ultérieure ; "
                      "la remise seule ne démontre pas un réemploi.")
    if "clone_command" in effects:
        advice.append(f"Év. #{effects['clone_command']} — Commande côté clone : "
                      "comparer ses relevés avant et après avec ceux "
                      "de la référence. Une proximité temporelle ne démontre pas la causalité.")
    if any(e.effect == "clone_command" and e.route == "clone" and e.action == "publish"
           and e.topic == CONTROL for e in s.events):
        advice.append("Conserver l'interdiction d'écrire sur la référence et vérifier les ACL "
                      "du broker. Analogie de scénario : [MITRE ATT&CK for ICS, T1692.001 — "
                      "Command Message](https://attack.mitre.org/techniques/T1692/001/). "
                      "Ce rapprochement ne constitue pas une attribution ni une preuve d'intrusion.")
    if "denied" in effects:
        advice.append(f"Év. #{effects['denied']} — Refus consigné : vérifier le sujet et le motif puis comparer "
                      "la séquence à un usage autorisé documenté.")
    switch = next((e for e in reversed(s.events) if e.switched == 1), None)
    if switch:
        advice.append(f"Év. #{switch.id} — Bascule consignée : relire les actions qui la précèdent et confronter "
                      "le classement à des sessions légitimes annotées.")
    if not s.events:
        advice.append("Aucun événement dans la fenêtre : vérifier l’exécution, le curseur "
                      "et l’alimentation du journal avant de conclure.")
    if not s.real or not s.clone:
        advice.append("Série de procédé manquante : recueillir des relevés des deux zones "
                      "avant de comparer leur comportement.")
    if not advice:
        advice.append("Comparer les motifs consignés à une trace de référence annotée "
                      "avant de qualifier l’activité.")
    return advice


def render_report(s: Snapshot) -> str:
    """Sérialise exclusivement l'instantané fourni (aucune horloge, locale ou requête)."""
    r = s.run
    cutoff = (f"{utc(s.until)} ({float(s.until)!r} s Unix, inclus)"
              if s.until is not None else "Dernières lignes disponibles")
    finish = utc(r.ended) if r.ended is not None else "Fin non consignée"
    ev = s.events
    lat = latency_values(ev)
    measure = f"{number(p95(lat))} ms" if lat else "Non disponible"
    lines = [
        "# Rapport d’incident · banc chaudière",
        "",
        f"- Exécution : {md(r.id)}",
        f"- Source : {md(label(MODES, r.mode))}",
        f"- Début du journal : {utc(r.started)}",
        f"- Fin du journal (métadonnée d’exécution) : {finish}",
        f"- Observations jusqu’à : {cutoff}",
        "",
        "## 1. Périmètre de lecture",
        "",
        f"Au plus {EVENT_LIMIT} événements et {SAMPLE_LIMIT} relevés par zone, les plus "
        "récemment inscrits à la borne indiquée. Tri de présentation par temps UTC puis "
        "identifiant. Les effectifs "
        "ci-dessous portent sur cette fenêtre, pas sur d’autres connexions ou exécutions.",
        "",
        "| Série | Lignes retenues | Lignes antérieures omises |",
        "| --- | ---: | --- |",
    ]
    for name, data, more in (
        ("Événements", ev, s.more_events), (ZONES_FR["real"], s.real, s.more_real),
        (ZONES_FR["clone"], s.clone, s.more_clone),
    ):
        lines.append(f"| {name} | {len(data)} | {'Oui' if more else 'Non'} |")
    lines += [
        "",
        "## 2. Faits consignés",
        "",
        f"- Bascules signalées (`switched = 1`) : {sum(e.switched == 1 for e in ev)}.",
        f"- Effets non vides : {sum(bool(e.effect) for e in ev)}.",
        f"- Décision locale, P95 : {measure} ({len(lat)}/{len(ev)} durées exploitables). "
        "Rang supérieur sur les valeurs finies et non négatives de `latency_ms`. "
        "Ce n’est pas le temps de transit réseau.",
    ]
    if r.mode == "replay":
        lines.append("- Source hors réseau : les durées consignées ne constituent pas "
                     "un essai de performance MQTT en direct.")
    if r.mode == "interactive":
        lines += ["", "### Parcours du pupitre", ""]
        switch, later = after_switch(ev)
        if switch is None:
            lines.append("Aucune bascule visible dans cette fenêtre ; pas de parcours après bascule mesurable.")
        else:
            lines.append(f"- Action déclenchante : #{switch.id} — {activity(switch)}.")
            lines.append(f"- Actions distinctes dans le journal **après** cette bascule : {len(later)}. "
                         "Le déclencheur, les mesures automatiques et la déconnexion sont exclus.")
            lines.extend(f"  - #{e.id} · {utc(e.ts)} · {activity(e)}." for e in later)
        lines.append("La durée de connexion et les clics ne prouvent pas que la personne a cru au leurre.")
    effect_counts = Counter(e.effect for e in ev if e.effect)
    if effect_counts:
        lines += ["", "| Code journalisé | Lecture de l’effet | Occurrences |", "| --- | --- | ---: |"]
        for key, count in sorted(effect_counts.items(), key=lambda item: str(item[0])):
            code = f"`{key}`" if key in EFFECTS else md(key)
            lines.append(f"| {code} | {md(effect_name(key))} | {count} |")
    lines += [
        "",
        "### Dernier relevé par zone",
        "",
        "La référence, dite « réelle », et le clone sont tous deux simulés. Les deux "
        "derniers relevés ne sont pas nécessairement simultanés.",
        "",
        "| Zone | Horodatage UTC | Température (°C) | Pression (bar) | Vanne | État consigné |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for zone, data in (("real", s.real), ("clone", s.clone)):
        if data:
            p = data[-1]
            lines.append(f"| {ZONES_FR[zone]} | {utc(p.ts)} | {number(p.temperature)} | "
                         f"{number(p.pressure)} | {valve(p.valve_open)} | {md(p.status)} |")
        else:
            lines.append(f"| {ZONES_FR[zone]} | Aucun relevé | — | — | — | — |")
    command = next((e for e in reversed(ev) if e.effect == "clone_command" and utc(e.ts) != MISSING), None)
    if command:
        lines += [
            "", f"**Autour de la commande côté clone #{command.id}** ({utc(command.ts)}). "
            "Relevés encadrants disponibles dans la fenêtre ; aucune interpolation.",
            "", "| Zone | Position temporelle | ID du relevé | Horodatage UTC | Température (°C) | Pression (bar) |",
            "| --- | --- | ---: | --- | ---: | ---: |",
        ]
        for zone, data in (("real", s.real), ("clone", s.clone)):
            before = next((p for p in reversed(data) if utc(p.ts) != MISSING and p.ts <= command.ts), None)
            after = next((p for p in data if utc(p.ts) != MISSING and p.ts > command.ts), None)
            for position, p in (("Avant ou au même instant", before), ("Après", after)):
                cells = (f"{p.id} | {utc(p.ts)} | {number(p.temperature)} | {number(p.pressure)}"
                         if p is not None else "— | Aucun relevé | — | —")
                lines.append(f"| {ZONES_FR[zone]} | {position} | {cells} |")
    lines += ["", "### Chronologie des événements retenus", ""]
    if ev:
        lines += [
            "| ID | Horodatage UTC | Session | Action | Sujet | Route | Bascule | Effet | Décision (ms) |",
            "| ---: | --- | --- | --- | --- | --- | --- | --- | ---: |",
        ]
        for e in ev:
            delay = finite(e.latency_ms)
            lines.append(f"| {e.id} | {utc(e.ts)} | {md(e.session)} | "
                         f"{md(label(ACTIONS, e.action))} | {md(e.topic)} | "
                         f"{md(label(ZONES_FR, e.route))} | "
                         f"{ {0: 'Non', 1: 'Oui'}.get(e.switched, MISSING)} | "
                         f"{md(effect_name(e.effect))} | "
                         f"{number(delay) if delay is not None and delay >= 0 else '—'} |")
    else:
        lines.append("Aucun événement à cette borne. L’absence de ligne n’établit pas une absence d’activité.")
    lines += [
        "",
        "## 3. Interprétations consignées",
        "",
        "Profil et motif sont des sorties de la décision locale, pas des faits sur "
        "l’intention ou l’identité d’une personne. Le numéro renvoie à la chronologie.",
        "",
    ]
    if ev:
        lines += ["| Événement | Profil proposé | Motif consigné |", "| ---: | --- | --- |"]
        for e in ev:
            lines.append(f"| {e.id} | {md(label(PROFILES, e.profile))} | {md(e.reason)} |")
    else:
        lines.append("Aucune décision observable.")
    lines += ["", "## 4. Vérifications recommandées", ""]
    lines.extend("- " + advice for advice in _advice(s))
    lines += [
        "",
        "Le journal ne contient ni vérité terrain ni mesure des faux positifs. Une route "
        "ou une commande journalisée ne prouve pas à elle seule une conséquence physique.",
        "",
    ]
    return "\n".join(lines)


def report_filename(run_id: str) -> str:
    # Nom portable, sans traversée de répertoire ni utilisation de l'ID comme chemin.
    token = hashlib.sha256(str(run_id).encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"rapport-chaudiere-{token}.md"


def generate_report(path: str | Path, run_id: str | None = None,
                    until: float | None = None, *, frozen_copy: bool = False) -> str:
    return render_report(read_snapshot(path, run_id, until, frozen_copy=frozen_copy))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rapport Markdown du journal chaudière (lecture seule).")
    parser.add_argument("--db", default=db_path(), help="Chemin SQLite (défaut : LAB_DB ou data/lab.sqlite3)")
    parser.add_argument("--run", help="Identifiant exact (défaut : dernière exécution commencée)")
    parser.add_argument("--until", type=float, help="Borne inclusive en secondes Unix UTC")
    parser.add_argument("--frozen-copy", action="store_true",
                        help="Uniquement sur une copie indépendante, garantie immuable et sans fichiers auxiliaires")
    parser.add_argument("-o", "--output", help="Créer ce nouveau fichier UTF-8 au lieu d’écrire sur la sortie standard")
    args = parser.parse_args(argv)
    try:
        text = generate_report(args.db, args.run, args.until, frozen_copy=args.frozen_copy)
    except JournalError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    # LF et UTF-8 identiques à l'export navigateur, y compris en redirection Windows.
    data = text.encode("utf-8")
    if args.output:
        try:
            with Path(args.output).open("xb") as out:
                out.write(data)
        except (OSError, ValueError):
            print("Export non créé. Choisir un nouveau fichier dans un répertoire accessible.", file=sys.stderr)
            return 2
    else:
        sys.stdout.buffer.write(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
