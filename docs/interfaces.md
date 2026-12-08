# Contrat du laboratoire

Le mot « réel » désigne la chaudière **de référence**, elle aussi simulée.
Les quatre intentions sont `normal`, `recon`, `credentials`, `control` :
ce sont des interprétations de la trace, pas une identification d'une personne.

## Observation et routage

`lab.brain.decide(history, previous_route)` reçoit la liste chronologique
d'une session, y compris l'action en cours :
`[{"action": "connect|subscribe|unsubscribe|publish|disconnect", "topic": "...", "ts": 1.2}]`.
`ts` est en secondes. Aucun identifiant de client ni de scénario dans les indicateurs.
L'objet retourné expose `.profile`, `.route` (`real` ou `clone`) et `.reason` (texte).
Le passage au clone est irréversible pour la connexion. Indépendamment du
score, la passerelle ne transmet **aucune écriture** vers la référence.

## Journal SQLite v1

`LAB_DB` indique le chemin (par défaut `data/lab.sqlite3`). Les temps sont des
secondes UTC Unix, les durées de décision sont en millisecondes.

```sql
runs(id TEXT PRIMARY KEY, mode TEXT, started REAL, ended REAL)
events(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, session TEXT, action TEXT,
       topic TEXT, profile TEXT, route TEXT, reason TEXT, switched INTEGER,
       latency_ms REAL, effect TEXT)
samples(id INTEGER PRIMARY KEY, run_id TEXT, ts REAL, zone TEXT,
        temperature REAL, pressure REAL, valve_open INTEGER, status TEXT)
```

`mode` vaut `interactive` (pupitre à parcours libre), `live` (autres échanges
MQTT locaux, dont la démonstration scriptée) ou `replay` (hors réseau).
`zone` vaut `real` ou `clone`. `ended` reste NULL pendant une démonstration.
`switched` ne vaut 1 que lors de la transition d'une session.
`effect` vaut notamment `marker_delivered`, `marker_matched`, `clone_command`,
`denied` ou la chaîne vide. Le journal ne contient ni contenu de paquet ni secret.
La sonde de temps couvre la décision locale, **pas** le temps de transit réseau.

## Protocole présenté

Même point d'entrée et mêmes sujets avant et après la bascule. La passerelle
termine la connexion MQTT et choisit la source à chaque publication de
télémétrie. Elle ne transfère pas de session persistante entre les brokers.
Le périmètre est MQTT 3.1.1, session propre, QoS 0. Les sujets de la
démonstration sont dans `lab/contract.py`. Les canaux `internal/` ne sont
jamais exposés aux clients de la passerelle.
