"""Produce a slide-ready, editable SVG from the measured evaluation JSON."""

import argparse
import json
from html import escape
from pathlib import Path

from experiments.continuity import evaluate


def figure(report):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1120" height="650" viewBox="0 0 1120 650">',
             '<rect width="1120" height="650" fill="#f4f2e9"/>',
             '<g font-family="Verdana,sans-serif" fill="#183733">']

    def text(x, y, value, size=16, weight=400):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}">'
                     f'{escape(str(value))}</text>')

    def bar(x, y, w, value, color):
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="14" fill="#dfdfd2"/>')
        parts.append(f'<rect x="{x}" y="{y}" width="{w * value:.2f}" height="14" fill="{color}"/>')

    text(48, 47, "LABORATOIRE IIoT     /     ÉVALUATION REPRODUCTIBLE", 14)
    text(48, 103, "Détecter tôt a un coût", 43, 700)
    text(48, 140, f"{report['test_sessions']} sessions synthétiques de test · gabarits distincts · "
         f"graine {report['seed']} · trois lectures par session")
    text(48, 209, "01   /   INTENTION ESTIMÉE", 18, 700)
    text(565, 209, "02   /   DÉCISION DE BASCULE", 18, 700)
    text(48, 244, "Macro-F1 après trois lectures (0 à 1)", 15)
    text(565, 244, "Part des sessions normales signalées à cet horizon", 15)
    methods = report["horizons"]["3"]["methods"]
    for i, (key, label, color) in enumerate((
            ("exact", "Déclencheurs du prototype", "#73827a"),
            ("rules", "Règles contextuelles", "#c3662c"),
            ("xgb_guarded", "XGBoost avec garde-fous", "#14665a"))):
        y = 283 + i * 55
        text(48, y, label, 15)
        bar(48, y + 8, 355, methods[key]["macro_f1"], color)
        text(417, y + 20, f"{methods[key]['macro_f1']:.3f}", 17, 700)
        text(565, y, label, 15)
        bar(565, y + 8, 355, methods[key]["alarm_on_normal"], color)
        text(936, y + 20, f"{methods[key]['alarm_on_normal']:.1%}", 17, 700)
    twin = evaluate()
    delta = twin["mean"]["reactive_twin"]["junction_delta_c"]
    noise = twin["mean"]["independent_noise"]["junction_delta_c"]
    text(48, 485, "03   /   RACCORDEMENT DES COURBES", 18, 700)
    text(48, 525, f"{delta:.2f} °C avec le modèle physique, contre {noise:.2f} °C de bruit indépendant.", 23)
    text(48, 557, "Écart absolu moyen au premier pas · 32 fenêtres d'un procédé logiciel en marche.", 15)
    text(48, 612, "Mesures de laboratoire : ni performance sur des intrusions réelles, ni preuve d'indétectabilité.", 15)
    parts.append("</g></svg>\n")
    return "\n".join(parts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.write_text(figure(json.loads(args.input.read_text(encoding="utf-8"))), encoding="utf-8")
