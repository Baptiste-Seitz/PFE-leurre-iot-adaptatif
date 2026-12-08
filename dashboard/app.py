"""Entrée : streamlit run dashboard/app.py"""

from pathlib import Path
import sys

import streamlit as st
import streamlit.components.v1 as components

HERE = Path(__file__).resolve().parent
# Le lanceur Streamlit peut ajouter dashboard/, mais pas son parent, à sys.path.
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

from dashboard import views
from lab.report import (EVENT_LIMIT, MISSING, MODES, RUN_LIMIT, SAMPLE_LIMIT, Event,
                        JournalError, Snapshot, db_path, finite, label, read_snapshot,
                        recent_runs, render_report, replay_bounds, report_filename, utc)


st.set_page_config(page_title="Salle de conduite · Chaudière B–01", layout="wide",
                   initial_sidebar_state="collapsed",
                   menu_items={"Get help": None, "Report a Bug": None,
                               "About": "Console locale d’observation du banc chaudière."})
clock = components.declare_component("journal_clock", path=str(HERE / "clock"))
FOLLOW = "Suivre la dernière séance"
HISTORY = "Revoir une séance"
PAGE = 12


@st.cache_data(show_spinner=False)
def stylesheet() -> str:
    return (HERE / "console.css").read_text(encoding="utf-8")


def markup(content: str) -> None:
    # Balises de views.py ou gabarits statiques ; valeurs du journal échappées en contexte.
    st.markdown(content, unsafe_allow_html=True)


def archive(path: str, frozen: bool = False) -> tuple[str, float | None]:
    runs = recent_runs(path, frozen_copy=frozen)
    if not runs:
        raise JournalError("Aucune exécution enregistrée.")
    options = {f"{i:02d} · {utc(r.started)}  /  {views.h(label(MODES, r.mode))}  /  {views.h(r.id)}": r.id
               for i, r in enumerate(runs, start=1)}
    default = 0
    saved = st.session_state.get("_archive_choice")
    if saved and saved[0] == path:
        if saved[1] not in options.values():
            options["Archive épinglée · " + views.h(saved[1])] = saved[1]
        default = list(options.values()).index(saved[1])
    pick, by_id = st.columns([2, 1])
    chosen = pick.selectbox("Exécution à relire · plus récente en tête", tuple(options),
                            index=default, key="run_select")
    exact = by_id.text_input("Identifiant exact (facultatif)", key="run_id",
                             help=f"Pour ouvrir notamment une archive hors des {RUN_LIMIT} proposées.")
    st.session_state["_archive_choice"] = (path, options[chosen])
    chosen = exact or options[chosen]
    identity = (path, chosen, frozen)
    cursor, refresh = st.columns([3, 1])
    reload = refresh.button("Relire les bornes", key="archive_reload",
                            help="Inclure les nouvelles lignes d’une exécution non clôturée.")
    if reload or st.session_state.get("_anchor_for") != identity:
        bounds = replay_bounds(path, chosen, frozen_copy=frozen)
        st.session_state["_anchor"] = bounds
        st.session_state["_anchor_for"] = identity
    bounds = st.session_state["_anchor"]
    until = None
    if bounds is not None:
        first, last = bounds
        until = last
        if first != last:
            pct = cursor.slider("Curseur de relecture · événements et relevés jusqu’à",
                                0, 100, 100, step=1, format="%d %%",
                                key="cursor_" + report_filename(chosen))
            until = last if pct == 100 else first + (last - first) * pct / 100
    st.caption("Lecture manuelle, sans actualisation automatique. "
               + (f"Borne inclusive : {utc(until)} ({float(until)!r} s Unix)." if until is not None
                  else "Aucune borne temporelle exploitable."))
    return chosen, until


def session_focus(s: Snapshot, control) -> tuple[Event, ...]:
    if not s.events:
        control.caption("Session au premier plan : aucune action à cette borne.")
        return ()
    # La session la plus pertinente pour voir la transition, sans présumer d'une intention.
    auto = next((e for e in reversed(s.events) if e.switched == 1 or e.effect), s.events[-1]).session
    sessions = sorted({e.session for e in s.events}, key=lambda v: (v is not None, str(v)))
    auto_name = "Automatique · dernière bascule / effet, sinon dernière action"
    values = {f"{i:02d} · {views.h(sid, MISSING)}": sid for i, sid in enumerate(sessions, start=1)}
    pin = st.session_state.get("_session_pin")
    default = 1 + sessions.index(pin[1]) if pin and pin[0] == s.run.id and pin[1] in sessions else 0
    selected = control.selectbox("Session au premier plan", [auto_name, *values], index=default,
                                 key="focus_" + report_filename(s.run.id),
                                 help="Le choix porte sur les sessions des événements retenus. "
                                      "Les relevés de procédé restent communs à l’exécution.")
    sid = auto if selected == auto_name else values[selected]
    st.session_state["_session_pin"] = None if selected == auto_name else (s.run.id, sid)
    return tuple(e for e in s.events if e.session == sid)


def process(s: Snapshot, focus: tuple[Event, ...]) -> None:
    markup(views.section("01", "Comparaison du procédé",
                         "Même échelle temporelle, deux instruments. La référence dite « réelle » est simulée."))
    markup(views.instruments(s))
    chart_key = (s.run.id, s.run.started, s.real, s.clone, views.focus_marks(focus))
    if st.session_state.get("_chart_for") != chart_key:
        st.session_state["_chart"] = views.telemetry_chart(s, focus)
        st.session_state["_chart_for"] = chart_key
    fig = st.session_state["_chart"]
    if fig is not None:
        st.plotly_chart(fig, use_container_width=True, theme=None,
                        config={"displaylogo": False, "displayModeBar": False, "scrollZoom": False})
        st.caption("Trait continu turquoise : référence simulée. Tirets ambre : clone. "
                   "Les instruments arrondissent à 0,1 °C et 0,01 bar. "
                   "Les repères situent la dernière bascule et le dernier effet de la session choisie, "
                   "si leur temps se trouve sur l’axe. Les traits relient des relevés ; "
                   "la proximité avec un événement n’établit pas sa causalité.")
    else:
        markup(views.empty_panel("Pas de courbe à cette borne.",
                                 "Il faut au moins une mesure finie et horodatée. Aucune valeur n’est remplacée par zéro."))


def decisions(s: Snapshot, focus: tuple[Event, ...]) -> None:
    if not focus:
        markup(views.section("02", "Décision et chronologie",
                             "Aucune action de session dans la fenêtre ; aucun classement à interpréter."))
        return
    sid = focus[-1].session
    markup(views.section("02", "Décision et chronologie",
                         "Session au premier plan : " + str(sid if sid is not None else MISSING)))
    markup(views.decision_strip(focus))
    markup(views.delay_strip(focus, s.run.mode == "replay"))
    st.caption("Le profil et le motif sont des interprétations consignées, pas une identité. "
               "La ligne B reprend le motif au moment de la bascule, pas celui de la dernière action.")
    pages = (len(focus) + PAGE - 1) // PAGE
    page = 0
    if pages > 1:
        options = ["Les plus récentes"] + [f"Tranche antérieure {p}" for p in range(1, pages)]
        page = options.index(st.selectbox("Tranche de chronologie", options,
                                          key="events_" + report_filename(s.run.id) + report_filename(sid)))
    end = len(focus) - page * PAGE
    chunk = focus[max(0, end - PAGE):end]
    st.caption(f"Ordre chronologique ↓ · {len(chunk)} sur {len(focus)} actions retenues de cette session.")
    markup(views.event_table(chunk))


def export(s: Snapshot, path: str) -> None:
    markup(views.section("03", "Rapport d’incident",
                         "Une copie Markdown des faits, interprétations et vérifications proposées. "
                         "L’export inclut toutes les sessions de cette fenêtre."))
    trimmed = [name for name, more in (("événements", s.more_events), ("référence", s.more_real),
                                      ("clone", s.more_clone)) if more]
    st.caption(f"Lecture bornée : {len(s.events)}/{EVENT_LIMIT} événements ; "
               f"relevés référence {len(s.real)}/{SAMPLE_LIMIT}, clone {len(s.clone)}/{SAMPLE_LIMIT}. "
               + ("Des lignes antérieures sont omises : " + ", ".join(trimmed) + "." if trimmed
                  else "Aucune ligne antérieure omise pour ces trois séries à cette borne."))
    scope = (path, s.run.id, s.until)
    if st.session_state.get("_export_for") != scope:
        st.session_state.pop("_export", None)
        st.session_state["_export_for"] = scope
    make, get = st.columns([1, 2])
    if make.button("Figer le rapport", type="primary", key="prepare_report", use_container_width=True):
        times = [ts for row in (*s.events, *s.real, *s.clone) if (ts := finite(row.ts)) is not None]
        last = utc(max(times)) if times else MISSING
        st.session_state["_export"] = (render_report(s).encode("utf-8"), len(s.events), last)
    prepared = st.session_state.get("_export")
    if prepared:
        data, count, last = prepared
        get.download_button("Télécharger le rapport (.md)", data=data, file_name=report_filename(s.run.id),
                            mime="text/markdown; charset=utf-8", key="download_report")
        st.caption(f"Copie figée · événements retenus : {count}. Dernière ligne horodatée : {last}. "
                   "Le téléchargement ne change pas tant que vous ne figez pas de nouvelle copie.")
    else:
        get.caption("Figer la fenêtre rend le fichier téléchargeable, même si la veille se poursuit.")


def main() -> None:
    markup("<style>" + stylesheet() + "</style>")
    markup(views.MAST)
    st.markdown("**Pour participer :** [ouvrir le pupitre visiteur](http://127.0.0.1:8502). "
                "Cet écran-ci observe les séances ; il ne pilote pas la chaudière.")
    mode = st.radio("Quelle séance observer ?", (FOLLOW, HISTORY), horizontal=True, key="read_mode")
    following = mode == FOLLOW
    path = db_path()
    frozen = False
    if following:
        clock(key="journal_pulse", interval_ms=views.WATCH_SECONDS * 1000, default=0)
        st.session_state.pop("_anchor_for", None)
    else:
        with st.expander("Option de lecture pour une copie d’archive isolée"):
            frozen = st.checkbox("Je confirme que ce fichier est une copie figée, indépendante de tout producteur.",
                                 key="frozen_copy", help="Uniquement pour une sauvegarde cohérente et non modifiable "
                                 "sans -wal, -shm ni -journal. Ne jamais cocher pour le volume partagé du direct.")
    try:
        run_id, until = (None, None) if following else archive(path, frozen)
        s = read_snapshot(path, run_id, until, frozen_copy=frozen)
    except JournalError as exc:
        markup(views.empty_panel(str(exc), "La console n’initialise pas la base. "
                                 "Choisissez un autre journal existant ou attendez sa publication."))
        if following:
            st.caption(f"Veille automatique : nouvelle lecture toutes les {views.WATCH_SECONDS} s quand l’onglet est visible.")
        st.button("Relire le journal", key="retry")
        return
    with st.expander("Choisir une autre session de cette séance"):
        focus = session_focus(s, st)
    markup(views.run_band(s, following))
    markup(views.visit_story(s, focus))
    if following:
        st.caption(f"Veille : lecture toutes les {views.WATCH_SECONDS} s du dernier journal commencé. "
                   "Cette cadence de consultation n’est ni une cadence MQTT ni une mesure de latence.")
    if s.more_events or s.more_real or s.more_clone:
        st.info("Fenêtre partielle : des lignes antérieures ont été écartées par la limite de lecture. "
                "Pour les examiner, remonter le curseur dans Historique / rejeu.")
    process(s, focus)
    with st.expander("Pourquoi la bascule ? Voir les indices et la chronologie"):
        decisions(s, focus)
    export(s, path)


main()
