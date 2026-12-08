# Leurre IIoT adaptatif

**Une commande, deux courbes.** Un historien lit une chaudière de référence.
Un second visiteur consulte un catalogue puis une fiche de maintenance fictive.
Sa connexion MQTT reste ouverte, mais la passerelle lui sert désormais un
clone. Quand le visiteur demande l'arrêt, **seul le clone refroidit**.
Les deux chaudières sont des programmes, jamais des équipements physiques.

## Lancer sur un ordinateur

Prérequis : Docker Desktop en mode conteneurs Linux, Docker Compose v2. Le
premier build télécharge les images et entraîne le petit modèle CPU. Ensuite
la démonstration fonctionne sans Internet, sans GPU et sans clé API.
Depuis la racine du dépôt :

```powershell
docker compose up -d --build
```

| Qui regarde ? | Écran local | Ce qu'on peut y faire |
|---|---|---|
| **Visiteur** | [Prendre le poste de l'atelier](http://127.0.0.1:8502) | Explorer librement le synoptique, les fiches, la maintenance ou la conduite. Une seule ligne visible ; aucun choix entre « réel » et « clone ». |
| **Défenseur** | [Observer la séance](http://127.0.0.1:8501) | Voir la source servie, la première bascule et les actions **qui la suivent**, comparer les courbes, consulter les indices ou exporter le rapport. |

Pour un essai humain, ouvrir les deux écrans séparément et ne montrer que le
premier au participant. Une visite de simple consultation peut se terminer
**sans aucune bascule**. Cliquer sur **Quitter le poste** libère l'atelier.
Voir le [protocole d'essai et ses limites](docs/essai-visiteur.md).

La première scène **scriptée** démarre automatiquement après l'installation et
se termine en une vingtaine de secondes. Attendre qu'elle ait libéré le poste
avant une visite libre. Pour la rejouer sans visiteur connecté :
`docker compose exec -T gateway python -m lab.demo`. **Revoir une séance**
permet de revenir à l'un ou l'autre mode sans produire de trafic MQTT.

`docker compose logs demo` montre les mesures de la première scène. Le
conteneur `demo` se termine normalement avec le code 0. `docker compose stop`
arrête les services du profil courant sans effacer le journal. Chaque nouvelle
séance s'ajoute ; le volume `journal` conserve l'historique.

## Ce qu'on peut expliquer et mesurer

| Brique | Choix | Ce que cela permet de vérifier |
|---|---|---|
| Passerelle | Façade Python MQTT 3.1.1, QoS 0 ; deux brokers Mosquitto privés | Même socket et même abonnement pendant le changement de source |
| Procédé | Température, pression et vanne liées ; état initial copié avant séparation | Pas de commande côté référence, refroidissement progressif côté clone |
| Cerveau | Indicateurs de lecture, XGBoost entraîné sur CPU, règles de sûreté indépendantes du score | Intentions estimées, faux positifs, comparaison à des règles statiques |
| Adaptation | Inventaire, archive fictive ou console de conduite selon les indices ; marqueur propre à la session | Ce qui a effectivement été présenté et reconnu dans le laboratoire |
| Observation | SQLite, Streamlit, Plotly, rapport Markdown | Même source pour le direct, la relecture et les graphiques |

La démo ne traite **pas** `factory/#` comme une preuve d'intrusion. Le modèle
est entraîné sur des scénarios synthétiques : il ne reconnaît ni une personne
ni une « IA attaquante ». Une décision erronée ne peut pas autoriser une
écriture sur la référence.

## Secours et options indépendantes

- **Rejeu sans réseau MQTT** : `docker compose exec -T gateway python -m lab.replay`.
  Il crée une séance libellée *rejeu*, sans faire passer les résultats pour du direct.
  Si Docker est indisponible : `py -3 -m lab.replay` puis `py -3 -m lab.report`
  (Python 3.10+). Avec les dépendances de `requirements-ui.txt` présentes,
  `py -3 -m streamlit run dashboard/app.py` affiche aussi cette base locale.
- **Pupitres Node-RED** : `docker compose --profile hmi up -d hmi-viewer`.
  Comparer [référence](http://127.0.0.1:1880/reference/) et
  [clone](http://127.0.0.1:1880/clone/). Lecture seule ; l'éditeur n'est pas exposé.
- **Chronos-2 Small**, en option sur le clone : `docker compose -f compose.yaml -f compose.chronos.yaml up -d --build`.
  Ce téléchargement initial est plus lourd. En direct les poids sont déjà
  locaux ; l'arrêt et la vanne restent gouvernés par le modèle de procédé.
- **Rapport français local** : `docker compose exec -T gateway python -m lab.report`.
  La variante Gemini est volontaire et séparée : voir [rapport et clé](docs/architecture.md#rapport-et-clé).
- **Mesures reproductibles** : `docker compose exec -T gateway python -m experiments.brain_eval`,
  `python -m experiments.continuity` et `python -m experiments.bandit`.
  Le dernier est une **expérience hors ligne sur des récompenses supposées**,
  pas un apprentissage sur des visiteurs réels.

## Pour la soutenance

- [Architecture et frontières de confiance](docs/architecture.md)
- [Protocole d'évaluation du cerveau](docs/evaluation.md)
- [Graphique vectoriel à projeter](docs/resultats.svg)
- [Rapport de la séance filmée](docs/exemple-incident.md)
- [Vidéo de secours (30 s)](docs/demo-jury.webm)
- [Guide de démonstration et limites](docs/jury.md)
- [Contrat des événements](docs/interfaces.md)

**Point de départ :** [prototype IIoT de Matéo](https://github.com/matderoubaix/iot-simulator).
Le projet conserve le principe des deux réseaux, Mosquitto/Node-RED, les sujets
et les champs de la chaudière. La passerelle, le procédé réactif, les règles,
le modèle, le journal, l'évaluation et l'écran sont implémentés dans ce dépôt.
Laboratoire local uniquement ; ne pas publier ses ports sur Internet.
