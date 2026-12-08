"""Rendu des instruments. Les champs du journal ne deviennent jamais du HTML actif."""

from __future__ import annotations

from html import escape

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from lab.report import (ACTIONS, MISSING, MODES, PROFILES, ZONES_FR, Event, Snapshot, activity, after_switch,
                        clean_text, effect_name, finite, label, latency_values,
                        number, p95, utc, valve)


MINT = "#75ead1"
AMBER = "#ffbd72"
PANEL = "#112630"
GRID = "#314550"
TEXT = "#e8f5f3"
SOFT = "#c0d2d7"
FONT = "Trebuchet MS, Candara, DejaVu Sans, sans-serif"
WATCH_SECONDS = 2


def h(value: object, fallback: str = "—") -> str:
    return escape(clean_text(value) or fallback, quote=True)


MAST = """
<header class="station-mast">
  <div>
    <div class="engrave">LABORATOIRE MQTT <i></i> POSTE D’OBSERVATION / B–01</div>
    <h1>Poste du défenseur</h1>
    <p>Deux procédés observés ici. Une seule ligne visible au pupitre visiteur.</p>
  </div>
  <div class="station-seal"><span class="seal-bars" aria-hidden="true">▏▌▏▎▏▌▏</span>
    <strong>LECTURE SEULE</strong><small>HORLOGE DU JOURNAL / UTC</small></div>
</header>
"""


def section(n: str, title: str, sub: str) -> str:
    return (f'<div class="station-section"><span>{h(n)}</span><div>'
            f'<h2>{h(title)}</h2><p>{h(sub)}</p></div></div>')


def run_band(s: Snapshot, following: bool) -> str:
    r = s.run
    origin_class = {"live": "origin-live", "interactive": "origin-live", "replay": "origin-replay"}.get(r.mode, "")
    end = "Fin non consignée" if r.ended is None else "Fin : " + utc(r.ended)
    read = f"Veille · {WATCH_SECONDS} s" if following else "Consultation manuelle"
    return (f'<div class="run-band"><div class="run-origin {origin_class}">'
            f'<small>ORIGINE DU JOURNAL</small><strong>{h(label(MODES, r.mode))}</strong></div>'
            f'<div><small>EXÉCUTION</small><strong class="station-code">{h(r.id)}</strong></div>'
            f'<div><small>DÉBUT</small><strong>{utc(r.started)}</strong></div>'
            f'<div><small>{h(read)}</small><strong>{h(end)}</strong></div></div>')


def empty_panel(title: str, note: str) -> str:
    return (f'<div class="idle-panel"><span>EN ATTENTE DE DONNÉES</span>'
            f'<h3>{h(title)}</h3><p>{h(note)}</p></div>')


def visit_story(s: Snapshot, focus: tuple[Event, ...]) -> str:
    switch, after = after_switch(focus)
    endpoint = {"real": "La référence", "clone": "Le clone"}.get(focus[-1].route if focus else None, "Non observé")
    truncated = bool(s.more_events and not switch)
    trigger = (activity(switch) if switch else
               "Hors fenêtre ou non survenue" if truncated else "Aucune bascule observée")
    if switch:
        count = f"{len(after)} action{'s' if len(after) != 1 else ''} après la bascule"
        last = "Dernière : " + activity(after[-1]) if after else "Le déclencheur ne compte pas comme une action suivante."
    else:
        count, last = "Pas de suite mesurable", "Aucune bascule visible dans les observations retenues."
    return ('<section class="decision-strip visit-story" aria-label="Parcours de la session">'
            f'<div><small>Ce que la session voit</small><strong>{h(endpoint)}</strong></div>'
            f'<div><small>Action déclenchante</small><strong>{h(trigger)}</strong></div>'
            f'<div><small>Ce qu’on observe ensuite</small><strong>{h(count)}</strong><p>{h(last)}</p></div></section>')


def _qty(value: object, unit: str) -> str:
    v = finite(value)
    if v is None:
        return '<span title="Mesure non disponible">—</span>'
    digits = 1 if unit == "°C" else 2
    shown = format(v, f".{digits}f").replace(".", ",") if abs(v) < 1e6 else number(v)
    return f'{h(shown)} <small>{h(unit)}</small>'


def instruments(s: Snapshot) -> str:
    html = ['<div class="instrument-deck">']
    for zone, data in (("real", s.real), ("clone", s.clone)):
        last = data[-1] if data else None
        prefix = "R / " if zone == "real" else "C / "
        html.append(f'<div class="instrument {zone}"><div class="instrument-id"><i></i>'
                    f'{prefix}{h(ZONES_FR[zone])}</div>')
        if not last:
            html.append('<div class="no-reading">Aucun relevé dans cette fenêtre.</div>')
        else:
            state = {"RUNNING": "En marche", "SHUTDOWN": "À l’arrêt"}.get(last.status, last.status)
            html.append(f'<div class="readings"><div><span>TEMPÉRATURE</span>'
                        f'<b>{_qty(last.temperature, "°C")}</b></div><div><span>PRESSION</span>'
                        f'<b>{_qty(last.pressure, "bar")}</b></div></div>'
                        f'<div class="instrument-foot">Vanne : {h(valve(last.valve_open))} · '
                        f'État : {h(state, MISSING)}<br>Relevé : {h(utc(last.ts))}</div>')
        html.append("</div>")
    return "".join(html) + "</div>"


def focus_marks(events: tuple[Event, ...]) -> tuple[Event | None, Event | None]:
    switch = next((e for e in reversed(events) if e.switched == 1), None)
    effect = next((e for e in reversed(events) if e.effect), None)
    return switch, effect


def telemetry_chart(s: Snapshot, focus: tuple[Event, ...]) -> go.Figure | None:
    series = (("real", s.real), ("clone", s.clone))
    stamps = [p.ts for _, points in series for p in points
              if utc(p.ts) != MISSING and (finite(p.temperature) is not None or finite(p.pressure) is not None)]
    if not stamps:
        return None
    origin = s.run.started if utc(s.run.started) != MISSING else min(stamps)
    axis = ("Temps depuis le début de l’exécution (s)" if utc(s.run.started) != MISSING
            else "Temps depuis le premier relevé affiché (s)")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.18)
    shown = set()
    for zone, points in series:
        points = [p for p in points if utc(p.ts) != MISSING]
        color = MINT if zone == "real" else AMBER
        for row, field, unit in ((1, "temperature", "°C"), (2, "pressure", "bar")):
            values = [finite(getattr(p, field)) for p in points]
            if not any(v is not None for v in values):
                continue
            name = ZONES_FR[zone]
            fig.add_trace(go.Scatter(
                x=[p.ts - origin for p in points], y=values, customdata=[utc(p.ts) for p in points],
                name=name, legendgroup=zone, showlegend=zone not in shown,
                mode="lines+markers", connectgaps=False,
                line=dict(color=color, width=4 if zone == "real" else 2.5,
                          dash="solid" if zone == "real" else "dash"),
                marker=dict(size=5 if zone == "real" else 4,
                            symbol="circle" if zone == "real" else "diamond", color=color),
                hovertemplate=("%{customdata}<br>t = %{x:.3f} s<br><b>%{y:.2f} "
                               + unit + "</b><extra>" + name + "</extra>"),
            ), row=row, col=1)
            shown.add(zone)
    switch, effect = focus_marks(focus)
    for mark, event, ypos in (("Bascule", switch, 0.58), ("Effet", effect, 0.42)):
        if event is None or finite(event.ts) is None or not min(stamps) <= event.ts <= max(stamps):
            continue
        x = event.ts - origin
        fig.add_shape(type="line", x0=x, x1=x, xref="x", yref="paper", y0=0, y1=1,
                      layer="below", line=dict(color=SOFT, width=1.3, dash="dot"))
        fig.add_annotation(x=x, xref="x", y=ypos, yref="paper", text=f"{mark} · #{int(event.id)}",
                           showarrow=False, bgcolor="#263f4a", borderpad=3,
                           font=dict(size=12, color=TEXT))
    fig.update_layout(
        height=405, margin=dict(t=54, b=54, l=76, r=24), font=dict(family=FONT, size=14, color=TEXT),
        paper_bgcolor=PANEL, plot_bgcolor=PANEL, separators=", ", hovermode="closest",
        hoverlabel=dict(bgcolor="#213944", font=dict(color=TEXT, family=FONT)),
        legend=dict(orientation="h", y=1.08, yanchor="bottom", x=0, font=dict(size=15)),
    )
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=False, nticks=8)
    fig.update_xaxes(title_text=axis, row=2, col=1)
    fig.update_yaxes(showgrid=True, gridcolor=GRID, zeroline=False, nticks=5, automargin=True)
    fig.update_yaxes(title_text="Temp. (°C)", row=1, col=1)
    fig.update_yaxes(title_text="Pression (bar)", row=2, col=1)
    return fig


def _citation(e: Event | None) -> str:
    if not e:
        return "Fenêtre de la session"
    stamp = utc(e.ts, short=True)
    return f"Év. #{int(e.id)} · " + (stamp + " UTC" if stamp != MISSING else "Horloge non renseignée")


def decision_strip(events: tuple[Event, ...]) -> str:
    current = events[-1]
    switch, effect = focus_marks(events)
    columns = (
        ("D / Dernier classement", label(PROFILES, current.profile),
         current.reason or "Motif non renseigné.", current),
        ("B / Dernière bascule", f"Vers {label(ZONES_FR, switch.route)}" if switch else "Non observée",
         switch.reason if switch else "Aucun indicateur de transition dans cette fenêtre.", switch),
        ("E / Dernier effet", effect_name(effect.effect) if effect else "Non consigné",
         ("Action : " + label(ACTIONS, effect.action) + " · " + (clean_text(effect.topic) or "Sans sujet"))
         if effect else "Aucun champ d’effet non vide dans cette fenêtre.", effect),
    )
    html = ['<div class="decision-strip">']
    for cap, title, note, event in columns:
        html.append(f'<div><small>{h(cap)}</small><strong>{h(title)}</strong>'
                    f'<p>{h(note, "Motif non renseigné.")}</p><span>{h(_citation(event))}</span></div>')
    return "".join(html) + "</div>"


def delay_strip(events: tuple[Event, ...], replay: bool) -> str:
    values = latency_values(events)
    measurement = f"{number(p95(values))} ms" if values else "Non disponible"
    scope = " Rejeu hors réseau." if replay else ""
    return (f'<div class="delay-strip"><div><small>DÉCISION LOCALE · P95</small>'
            f'<b>{h(measurement)}</b></div><p>Durées exploitables dans la fenêtre de cette session : '
            f'{len(values)} / {len(events)}. 95ᵉ centile au rang '
            f'supérieur ; pas le transit réseau.{scope}</p></div>')


def event_table(events: tuple[Event, ...]) -> str:
    parts = ['<div class="event-scroll" role="region" aria-label="Chronologie de session" tabindex="0">'
             '<table class="event-table"><thead><tr><th>Horloge UTC</th><th>Action / sujet</th>'
             '<th>Route / transition</th><th>Profil proposé / motif</th><th>Effet consigné</th>'
             '<th>Décision (ms)</th></tr></thead><tbody>']
    for e in events:
        cls = e.route if e.route in ("clone", "real") else "unknown"
        delay = finite(e.latency_ms)
        parts.append(f'<tr><td><b>#{int(e.id)}</b><span>{h(utc(e.ts))}</span></td>'
                     f'<td><b>{h(label(ACTIONS, e.action))}</b><span class="topic">{h(e.topic)}</span></td>'
                     f'<td><b class="route {cls}">{h(label(ZONES_FR, e.route))}</b>'
                     f'{"<span>Bascule déclarée</span>" if e.switched == 1 else ""}</td>'
                     f'<td><b>{h(label(PROFILES, e.profile))}</b><span>{h(e.reason)}</span></td>'
                     f'<td>{h(effect_name(e.effect))}</td>'
                     f'<td class="numeric">{number(delay) if delay is not None and delay >= 0 else "—"}</td></tr>')
    return "".join(parts) + "</tbody></table></div>"
