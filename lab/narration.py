"""Optional prose, separate from routing. Only numeric aggregates may leave the lab."""

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter

from lab.report import JournalError, db_path, read_snapshot, render_report


def summary_counts(snapshot):
    counts = Counter(e.effect for e in snapshot.events)
    return {
        "evenements_dans_la_fenetre": len(snapshot.events),
        "bascules": sum(e.switched == 1 for e in snapshot.events),
        "commandes_clone_consignees": counts["clone_command"],
        "correspondances_marqueur": counts["marker_matched"],
        "echantillons_reference": len(snapshot.real), "echantillons_clone": len(snapshot.clone),
        "reference_en_arret_observee": any(r.status == "SHUTDOWN" for r in snapshot.real),
        "clone_en_arret_observe": any(r.status == "SHUTDOWN" for r in snapshot.clone),
        "fenetre_tronquee": any((snapshot.more_events, snapshot.more_real, snapshot.more_clone)),
    }


def narrate(counts, model, key):
    if not re.fullmatch(r"gemini-[a-zA-Z0-9.-]{1,64}", model):
        raise ValueError("Identifiant de modèle non valide.")
    prompt = ("Résume en trois phrases françaises ces seuls compteurs d'un exercice synthétique "
              "IIoT. Distingue mesure et hypothèse ; ne conclus pas sur un attaquant réel, un taux "
              "de réussite ou une intention. Compteurs : " + json.dumps(counts, ensure_ascii=True))
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                         "generationConfig": {"maxOutputTokens": 480}}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key}, method="POST")
    with urllib.request.urlopen(request, timeout=12) as response:
        body = json.loads(response.read(65536))
    parts = body["candidates"][0]["content"]["parts"]
    return "\n".join(p["text"] for p in parts if not p.get("thought") and isinstance(p.get("text"), str))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-aggregates", action="store_true",
                        help="Autoriser explicitement un appel Gemini avec les seuls compteurs.")
    parser.add_argument("--run", help="Séance choisie, par défaut la plus récente.")
    args = parser.parse_args()
    try:
        snapshot = read_snapshot(db_path(), args.run)
    except JournalError as exc:
        raise SystemExit(str(exc))
    text = render_report(snapshot)
    key = os.getenv("GEMINI_API_KEY")
    if args.send_aggregates and key:
        try:
            prose = narrate(summary_counts(snapshot), os.getenv("GEMINI_MODEL") or "gemini-2.5-flash", key)
            if prose.strip():
                text += "\n## Commentaire automatique à relire\n\n" + prose.strip() + "\n"
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            print("Service de rédaction indisponible ; rapport local conservé.", file=sys.stderr)
    else:
        print("Aucun appel externe : rapport local.", file=sys.stderr)
    sys.stdout.buffer.write(text.encode("utf-8"))


if __name__ == "__main__":
    main()
