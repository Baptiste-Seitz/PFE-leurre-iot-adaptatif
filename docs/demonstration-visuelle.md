# Démonstration visuelle · poste B–01

La **Salle de conduite** lit le journal SQLite du banc. Elle ne se connecte pas à MQTT,
ne déclenche aucun scénario et ne commande aucune vanne. La chaudière dite « réelle »
est la **référence simulée**, pas une installation physique.

## Ouvrir le poste

À la racine du dépôt, dans l’environnement Python 3.12 disposant des dépendances de
[`requirements-ui.txt`](../requirements-ui.txt) :

```bash
export STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
export STREAMLIT_SERVER_ADDRESS=127.0.0.1
streamlit run dashboard/app.py
```

L’adresse locale habituelle est `http://127.0.0.1:8501`. Variante PowerShell lorsque
les paquets sont déjà présents dans le Python Windows :

```powershell
$env:STREAMLIT_BROWSER_GATHER_USAGE_STATS = "false"
$env:STREAMLIT_SERVER_ADDRESS = "127.0.0.1"
py -3 -m streamlit run dashboard/app.py
```

`LAB_DB` désigne le fichier à lire ; sans cette variable, c’est `data/lab.sqlite3`
relativement au répertoire de lancement. Le poste tolère une base absente, un schéma
en cours de création, une exécution vide ou une zone sans relevé. **Il ne crée pas
la base.** Pour une répétition sans réseau, le producteur distinct
`python -m lab.replay` alimente un journal de type `replay`. Le rapport terminal seul
ne demande ni Streamlit, ni Plotly, ni environnement graphique.

## Parcours de projection

| Question au jury | Où regarder | Ce qu’on peut conclure |
| --- | --- | --- |
| D’où viennent les données ? | Bandeau **Origine du journal**, identifiant et début UTC. | `Visite libre du pupitre`, `Direct MQTT local` et `Rejeu hors réseau` décrivent l’origine enregistrée. **Suivre la dernière séance** est un mode de lecture, pas une preuve de trafic actuel. « Fin non consignée » n’est pas un signal de vie. |
| Les deux procédés se comportent-ils de même ? | **01 · Comparaison du procédé**. Turquoise continu à points ronds : référence. Ambre en tirets à losanges : clone. | Deux pistes, température en **°C** puis pression en **bar**, sur le même axe temporel en **secondes**. Le bandeau d’instruments donne le dernier relevé de chaque zone avec sa propre heure, l’état et la vanne. Une mesure manquante n’est pas un zéro. |
| Quand la route a-t-elle changé ? | **Session au premier plan**, repère **Bascule** sur les courbes et ligne **B** de la section 02. | Le repère vient de `switched = 1`. La route, le numéro d’événement et le motif sont ceux de cette ligne du journal. La session choisie ne filtre pas les mesures globales des procédés. |
| Quel effet a réellement été consigné ? | Repère **Effet**, ligne **E**, puis chronologie lue de haut en bas. | Une remise de marqueur n’est pas une correspondance de marqueur ; un refus n’est pas une commande côté clone. Un rapprochement entre événement et courbe n’établit pas une causalité physique. |
| Comment justifier le classement ? | **Dernier classement** et colonne **Profil proposé / motif** pour chaque action. | Ce sont des interprétations de la trace, pas une identité, un taux de confiance ou une mesure des faux positifs. Le dernier motif peut différer de celui de la bascule. |
| Quel délai est mesuré ? | **Décision locale · P95**, effectif des valeurs exploitables et colonne **Décision (ms)**. | Durée locale consignée en **millisecondes**. Le P95 est la valeur au rang `ceil(0,95 × n)` des durées finies non négatives triées de la session dans la fenêtre. Zéro est gardé, une durée absente est écartée. Ni le transit MQTT ni le délai de la bascule de bout en bout ne sont mesurés. |

La veille suit la dernière exécution **commencée** et relit la base toutes les
**2 secondes** quand l’onglet est visible. Elle peut donc afficher un **rejeu** si
c’est l’exécution la plus récente. Par défaut, le focus choisit la session du dernier
événement avec bascule ou effet ; à défaut, celle de la dernière action. On peut
épingler une autre session présente dans la fenêtre.

Pour revenir sur une séquence, passer à **Revoir une séance**. L’horloge
d’actualisation s’arrête. Sélectionner une des 40 dernières exécutions ou saisir
l’identifiant exact d’une archive plus ancienne. Le curseur borne **ensemble** les
événements, les courbes et l’export (`ts <= borne`). Les repères hors de la plage
des relevés ne sont pas projetés sur les courbes. Pour une exécution encore ouverte,
**Relire les bornes** permet de prendre en compte de nouvelles lignes. Le début et
la fin du bandeau restent les métadonnées de l’exécution entière.

## Emporter les preuves, pas une capture d’écran

Dans **03 · Rapport d’incident**, **Figer le rapport** prépare le Markdown UTF-8.
**Télécharger le rapport (.md)** enregistre cette copie. Une pulsation de la veille
ne remplace pas les octets déjà préparés. Changer d’exécution ou de borne demande de
figer une nouvelle copie. L’export concerne **toutes** les sessions de la fenêtre,
pas uniquement celle au premier plan.

Le rapport distingue les faits consignés, les interprétations et les vérifications
proposées. Une recommandation liée à une commande, par exemple, cite l’événement et
le rapport montre les relevés disponibles qui l’encadrent, sans inventer les mesures
manquantes. Pas d’horloge de génération, d’appel à un modèle ou d’accès externe :
**même instantané, mêmes octets**. Les libellés libres sont raccourcis à 240 caractères
pour la présentation, ramenés à une ligne et échappés ; le journal source est inchangé.

En terminal (remplacer `ID_DU_JOURNAL` par l’identifiant exact) :

```bash
python -m lab.report --db data/lab.sqlite3 --run ID_DU_JOURNAL
python -m lab.report --db data/lab.sqlite3 --run ID_DU_JOURNAL --output rapport.md
```

Sans `--run`, la dernière exécution commencée est choisie. `--until SECONDES_UNIX`
fixe la même borne inclusive que le curseur. `--output` crée un **nouveau** fichier
UTF-8 à fins de ligne LF, sans écraser un fichier existant ; c’est aussi la forme
recommandée sous PowerShell (`py -3 -m lab.report … --output rapport.md`). En Python :
`lab.report.generate_report(chemin, run_id, until=None)` renvoie le texte.

## Lecture bornée et montage Docker

- Chaque instantané ouvre une courte transaction SQLite avec `mode=ro` et
  `query_only=ON`. Les requêtes d’événements et de relevés lisent respectivement les
  **256** et **320 par zone** dernières lignes inscrites à la borne. Elles sont
  ensuite ordonnées par temps puis ID ; une ligne supplémentaire permet de signaler
  explicitement une coupe. La chronologie à l’écran est paginée par 12. Le P95,
  les décomptes et les constats d’absence portent sur cette **fenêtre**.
- Monter **le répertoire** du journal en lecture seule dans le poste, pas le seul
  fichier `.sqlite3`. Tant que l’écrivain WAL est actif, ses fichiers `-wal` et
  `-shm` doivent être visibles et lisibles sur le même volume. Le lecteur n’utilise
  pas `immutable=1` sur une base vivante : il manquerait des transactions validées.
- Sur un volume strictement en lecture seule, une base encore au format WAL **sans**
  fichiers auxiliaires lisibles peut être refusée par SQLite. Garder le producteur du
  laboratoire ouvert pour le direct ; pour distribuer une archive seule, publier une
  copie cohérente par sauvegarde SQLite. La finaliser en mode de journal classique
  **sur la copie**, ou, si le fichier indépendant est garanti immuable et sans
  auxiliaires, confirmer **Option de lecture pour une copie d’archive isolée** dans
  l’historique (`--frozen-copy` en terminal). Ce mode explicite n’est jamais activé
  automatiquement ni par la veille ; les fichiers auxiliaires présents sont refusés.
  Ne pas copier isolément la base principale pendant une écriture WAL, ni rendre le
  montage du poste inscriptible pour contourner le diagnostic.
- Les tracés, la feuille de style et l’horloge de consultation sont locaux. Aucun
  CDN, police distante, service cartographique ni API n’est nécessaire au poste.

Vérification hors réseau depuis la racine :

```bash
python -B -m unittest discover -s tests -p 'test_report*.py' -v
```

Les contrôles du rapport n’utilisent que la bibliothèque standard. Ceux du parcours
graphique utilisent le moteur de test local de Streamlit quand les paquets UI sont
présents ; le contrôle des permissions du répertoire WAL nécessite un système POSIX
et un utilisateur non privilégié.
