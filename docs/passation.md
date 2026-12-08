# Leurre IIoT adaptatif : comprendre et reprendre le projet

Dossier de passation · Banc chaudière B-01 · [Version du logiciel décrite : `290565c`](https://github.com/Baptiste-Seitz/PFE-leurre-iot-adaptatif/tree/290565c). Pour lancer le banc sans lire tout le dossier, commencer par le [README](../README.md).

## 1. Prendre le poste

**Pourquoi un leurre plutôt qu'un blocage ?** Bloquer une connexion empêche de voir ce que son utilisateur aurait demandé ensuite. Ici, la passerelle peut lui présenter une copie de l'atelier : il continue d'interagir, mais ses commandes ne peuvent pas atteindre le procédé de référence. La contribution à vérifier est triple : préserver la connexion, protéger la référence et conserver une trace interprétable. Il ne suffit pas d'afficher deux courbes différentes.

Depuis la racine du dépôt, lancer `docker compose up -d --build`. Attendre **« Contrôles réussis »** dans `docker compose logs -f demo`. Ouvrir [le visiteur sur 8502](http://127.0.0.1:8502) et [le défenseur sur 8501](http://127.0.0.1:8501) dans deux fenêtres. `localhost` signifie « cet ordinateur » : ces adresses n'ouvrent pas le laboratoire chez quelqu'un d'autre.

| Mot du projet | Ce qu'il désigne ici |
|---|---|
| Référence / `real` | Chaudière logicielle dont on veut préserver le fonctionnement. « Réelle » **ne signifie pas physique**. |
| Clone / `clone` | Deuxième instance du procédé. Elle peut partir de la même mesure, puis évoluer indépendamment. |
| MQTT, broker, sujet | Un programme **publie** un message sur un sujet nommé ; le **broker** le distribue aux **abonnés**. Un abonnement n'est pas une commande. |
| Historien, visiteur | L'historien de la démo enregistre les mesures légitimes. Le visiteur représente l'autre client : un script dans la démo, ou la personne qui utilise le pupitre. |
| Séance, session, profil, route | Une **séance** regroupe un essai ; une **session** est une connexion. Le **profil** interprète ses actions ; la **route** est la source effectivement servie. |

**Premier geste utile.** Prendre le poste, lire la fiche de la pompe, puis quitter. Une consultation ordinaire peut ne provoquer aucune bascule : c'est un résultat attendu. Pour voir le cas inverse, ouvrir une autre visite et demander la mise en veille depuis **Conduite**. Le visiteur voit son atelier s'arrêter. Seul l'écran défenseur peut vérifier si la référence est restée en marche.

**Parcours de lecture.** Les sections 2 à 4 expliquent l'origine et le trajet d'un clic ; 5 à 7 expliquent l'apprentissage et les résultats ; 8 à 10 servent à exploiter le banc, modifier le code et vérifier une reprise. Cette [source Markdown](passation.md) fait foi pour les versions Word et PDF.

## 2. D'où vient le projet ?

Le [prototype de Matéo, `iot-simulator`](https://github.com/matderoubaix/iot-simulator/tree/2bcecf1195850a3713f421f14e852457c7337819), est le **point de départ architectural**, pas une dépendance à installer. Le dépôt actuel possède son propre historique et son propre code d'exécution. Il faut distinguer la reprise d'une idée, celle d'une interface identifiable et la réécriture d'une implémentation.

| Dans le prototype | Dans ce dépôt : continuité ou changement |
|---|---|
| Le [Compose initial](https://github.com/matderoubaix/iot-simulator/blob/2bcecf1195850a3713f421f14e852457c7337819/docker-compose.yml) sépare `legit_net` et `shadow_net`, avec Mosquitto et Node-RED. | Même principe de deux zones. Le [nouveau Compose](../compose.yaml) introduit `reference`, `decoy` et le réseau d'entrée `edge`. Node-RED devient un outil de comparaison facultatif, pas le pupitre visiteur. |
| Le [simulateur initial](https://github.com/matderoubaix/iot-simulator/blob/2bcecf1195850a3713f421f14e852457c7337819/legit_net/simulator/simulator.py) publie la température, la pression, la vanne et l'état. La chaudière réagit déjà à des commandes. | Reprise des sujets `factory/machinery/boiler1/telemetry` et `…/control`, de l'identifiant `PLC_BOILER_01_SEC_B`, des champs et de la consigne voisine de 72,5 °C. La [physique actuelle](../lab/plant.py) est réécrite ; **la référence n'écoute plus les commandes**. |
| L'[observateur](https://github.com/matderoubaix/iot-simulator/blob/2bcecf1195850a3713f421f14e852457c7337819/observer/bruteforce_watcher.py) rapproche les logs Nginx/Mosquitto, repère des sujets appâts et met à jour le [routage par IP](https://github.com/matderoubaix/iot-simulator/blob/2bcecf1195850a3713f421f14e852457c7337819/proxy/nginx.conf). Cela oriente les **connexions suivantes**. | Le principe « observer puis orienter » demeure. La [passerelle Python](../lab/gateway.py) voit l'action MQTT directement et change la source pour **cette connexion en cours**. Elle ne recharge pas Nginx et ne manipule pas le socket Docker. |
| Le [générateur du leurre](https://github.com/matderoubaix/iot-simulator/blob/2bcecf1195850a3713f421f14e852457c7337819/shadow_net/decoy_generator/main.py) anime plusieurs sujets avec des valeurs tirées au hasard et des jetons fictifs. | Reprise de l'idée d'appât, pas des séries : le clone est synchronisé, puis répond aux manœuvres. Un bon de maintenance porte un marqueur de session vérifiable ; ce n'est pas un mot de passe. |

**Apports propres à cette version :** politique par session et garde d'écriture, XGBoost et TreeSHAP, procédé réactif synchronisé, visite libre sur une seule connexion, journal SQLite, rapport, tableau de bord et expériences comparatives. **Ni les 640 traces d'entraînement ni les 320 traces de test ne proviennent de Matéo**, de visiteurs, d'une usine ou d'un enregistrement réseau.

## 3. Architecture : qui parle à qui ?

Les conteneurs représentent des rôles, pas autant de machines industrielles. Le navigateur ne parle pas à SQLite et ne choisit pas un broker. La passerelle est l'endroit où convergent **la connexion du client**, **les deux flux de mesure** et **la décision**.

```text
Navigateur visiteur :8502 -- WebSocket --> workshop -- MQTT --> gateway
Historien et visiteur scriptés ----------------------- MQTT --> gateway

reference : real-plant  --> real-broker  --> gateway (lecture du procédé)
decoy     : clone-plant <-> clone-broker <-> gateway (copie, commandes)

gateway --> journal SQLite /data/lab.sqlite3 --> dashboard :8501
                                                 rapport et historique
```

| Brique | Rôle et raison du choix | Point d'entrée |
|---|---|---|
| `workshop` | Adapte des choix fixes du navigateur à MQTT. Un WebSocket conserve un client MQTT, même quand les données changent de source. Pas de volume journal ni de réseau privé de procédé. | [Serveur du pupitre](../workshop/server.py), [interface](../workshop/desk.js) |
| `gateway` | Termine MQTT 3.1.1, garde les abonnements de chaque client et lui envoie les mesures de sa route. Une façade applicative voit le sujet, contrairement à un simple relais TCP. | [Gateway](../lab/gateway.py), [lecteur de trames](../lab/mqtt_wire.py) |
| Deux `*-broker` et deux `*-plant` | Mosquitto distribue les messages de chaque zone. Le même modèle de chaudière s'exécute deux fois avec des états séparés ; pas besoin de matériel. | [Adaptateurs MQTT](../lab/backends.py), [procédé](../lab/plant.py), [ACL](../config) |
| Cerveau et session | Bibliothèques **dans** la passerelle, pas un serveur d'IA distant. Le cerveau propose ; la session impose les invariants et limite les effets. | [Décision](../lab/brain.py), [session](../lab/session.py) |
| `dashboard` et rapport | Streamlit/Plotly affichent un instantané SQLite, monté en lecture seule. Une base locale suffit au volume du banc et permet de relire exactement la séance. | [Écran](../dashboard/app.py), [écriture](../lab/store.py), [lecture et rapport](../lab/report.py) |

Les réseaux `reference` et `decoy` sont internes. Sur l'hôte, seuls les points d'entrée prévus sont publiés sur `127.0.0.1` : MQTT `1883`, défenseur `8501`, visiteur `8502` et, **si activé**, visualiseur Node-RED `1880`. Le petit service `demo` partage le réseau de la passerelle pour coordonner sa scène ; le pupitre libre ne dispose pas de ce canal. Ces frontières supposent un hôte et une passerelle de confiance.

## 4. Suivre un clic jusqu'à son effet

Prenons le bon de travail **OT-214**. Son ouverture illustre la différence entre ce que voit une personne et ce que le laboratoire enregistre.

1. **Prendre le poste.** Le serveur du pupitre ouvre une session MQTT propre et s'abonne aux instruments. La passerelle la place sur la référence. Une fois les flux prêts, le clone est réaligné sur le dernier échantillon de référence. Il suit ensuite les mesures tant qu'aucune séparation n'est demandée.
2. **Choisir une rubrique.** Ouvrir le classeur se traduit par une lecture du sujet de maintenance. Le serveur traduit ce choix ; il n'accepte ni adresse de destination ni sujet arbitraire provenant du navigateur. La passerelle associe l'action à cette session et appelle `Session.observe`, puis `brain.decide`.
3. **Décider.** Avec suffisamment d'indices, le modèle peut orienter la session dès le classeur. Sinon, ouvrir le bon (abonnement exact au sujet `BAIT`) provoque la bascule par règle. Un simple filtre large `factory/#`, même répété, ne suffit pas. **Lire** le sujet de commande et y **publier** sont deux actions différentes.
4. **Changer de source.** À la première bascule, la copie périodique cesse ; le clone évolue depuis son état synchronisé. La passerelle conserve le socket et les abonnements du visiteur et sélectionne désormais les mesures du clone. Elle ne migre pas une session persistante d'un broker à l'autre. La route ne revient pas à la référence au cours de cette connexion.
5. **Observer la suite.** Pointer le bon vérifie son marqueur dans la même session. Une demande de fermeture de vanne ou de mise en veille n'est transmise qu'au clone, dans un format reconnu. Le défenseur peut alors distinguer la décision, la commande journalisée et les relevés ultérieurs. L'action déclenchante n'est **pas** comptée comme une action « après bascule ».

**Pourquoi la référence reste protégée même si le classement est faux.** Une publication sur `CONTROL` impose le clone indépendamment du score. L'adaptateur `clone_command` ne publie que vers le broker du clone. Les ACL de référence ne donnent pas le droit d'écrire sur le sujet de commande, et son procédé ne s'y abonne pas. Ne pas remplacer ces protections par un seuil ML.

**Pourquoi le faux atelier reste cohérent.** B-01 chauffe, P-01 circule et V-01 distribue. En marche, la température est régulée et la pression dépend du procédé. À l'arrêt, température et pression baissent progressivement. Le débit affiché est **dérivé** de la pression et devient nul si la pompe s'arrête ou si la vanne se ferme. Ce sont les organes d'une boucle simulée, pas trois automates distincts. Un seul clone mutable est disponible : une seconde prise de poste libre est refusée pendant l'essai. Recharger la page termine la visite.

## 5. Comment XGBoost a été entraîné

**Où et quand ?** Pendant la construction de l'image Docker `core-ml`, un programme Python génère des listes de dictionnaires `{action, topic, ts}` **en mémoire**. Pas de connexion MQTT, de clé API ou de capture de personnes. XGBoost apprend à prédire l'étiquette du scénario générateur. En direct il réutilise le modèle construit ; visiter le pupitre ne déclenche pas d'entraînement.

1. **Étiqueter avant de simuler.** Quatre scénarios équiprobables : `normal` (exploitation), `recon` (exploration), `credentials` (intérêt pour les accès), `control` (intérêt pour les commandes). Une session contient `connect`, trois lectures puis une observation finale. Un même style peut provenir de plusieurs classes : le style « administration » a par exemple un poids de 68 % dans `credentials`, mais aussi de 8 % dans `normal`. Ce sont des **hypothèses écrites dans le générateur**.
2. **Réserver le test avant de découper.** Graine par défaut `2026` ; deux flux pseudo-aléatoires distincts. L'apprentissage contient **160 × 4 = 640 sessions** ; le test, **80 × 4 = 320 autres**. Les 16 gabarits ordonnés d'apprentissage et les 15 de test sont disjoints. Des débuts de session peuvent toutefois se ressembler ou être identiques : c'est intentionnel. La classe accompagne la session, jamais les entrées du modèle.
3. **Ne montrer que le passé.** Chaque session d'apprentissage fournit trois lignes : après la première, la deuxième et la troisième lecture. **640 sessions, donc 1 920 lignes corrélées, pas 1 920 visiteurs.** La quatrième observation est tenue à l'écart de l'ajustement. Ni identifiant, ni horodatage, ni contenu, ni route décidée, ni effet ultérieur ne servent d'indicateurs.
4. **Ajuster les arbres.** XGBoost convient à cette petite table et tourne sur CPU. Objectif multiclasse `multi:softprob`, 40 tours, profondeur maximale 3, pas `eta=0.10`, méthode `hist`, un fil. Paramètres et seuil fixés sans optimisation sur le test. Ce n'est pas un modèle industriel préentraîné.

**Exemple de ce que « voit » un arbre.** Après « catalogue → télémétrie → lecture administrative », le vecteur vaut `(1, 1, 0, 0, 1, 0, 1)`. Dans l'ordre : catalogue lu, télémétrie lue, filtre large, filtre machines, lecture administrative hors appât, lecture du sujet de commande, ciblage *après* catalogue. Un `1` indique une présence, pas le nombre de répétitions. Une lecture administrative **n'est pas** une preuve d'intrusion.

**Chaîne à lire dans cet ordre :** [générateur et mélanges](../experiments/brain_data.py) → [préfixes et évaluation](../experiments/brain_eval.py) → [entraînement natif](../experiments/brain_xgb.py) → [extraction et décision en ligne](../lab/brain.py). Le [Dockerfile](../Dockerfile) produit `/opt/model/brain.ubj` et `/opt/model/evaluation.json` ; ces fichiers sont **dans l'image**, pas des données à chercher sur GitHub.

## 6. Ce que décide chaque brique

**XGBoost note ; la politique décide.** Sans signal explicite, les règles reconnaissent certaines combinaisons ordonnées d'indices. Pour utiliser un score ML, il faut plusieurs familles de lectures, dont un intérêt ciblé, et un score de classe non normale d'au moins **0,60**. En dessous de ce seuil, on reste sur les règles, qui peuvent elles-mêmes basculer. Si le modèle manque ou si son schéma est incompatible, les règles restent actives. Le seuil n'est pas une probabilité de malveillance calibrée.

**TreeSHAP explique une décision du modèle, pas une personne.** XGBoost calcule les contributions sur les marges brutes. L'écran donne celle qui distingue le plus la classe choisie de la deuxième. Dans la [séance filmée](exemple-incident.md), la lecture administrative contribue à hauteur de **+2,03 à l'écart de marge** ; le score affiché est **0,66**. Cela ne veut dire ni « +203 % », ni « 66 % de risque réel ». Une règle explicite a son propre motif, sans SHAP. Aucun paquet `shap` séparé n'est nécessaire.

| Option | Pourquoi elle existe et comment l'utiliser |
|---|---|
| Règles sans XGBoost | Pour comparer sans modifier le service actif : `docker compose exec -T gateway python -m experiments.brain_eval --rules-only`. Pour construire le banc léger sous PowerShell, définir `$env:LAB_TARGET = "core"` **avant** `docker compose up -d --build`. Revenir à `"core-ml"` et reconstruire pour retrouver le modèle. |
| Chronos-2 Small | Modèle **préentraîné**, facultatif, qui prolonge température et pression. Activer avec `docker compose -f compose.yaml -f compose.chronos.yaml up -d --build`. Les poids sont téléchargés au build. En direct : jusqu'à 600 relevés de contexte, minimum 4 ; prévision médiane de 24 pas raccordée au dernier point. Une commande annule la prévision ; la physique reprend. [Implémentation](../lab/forecast.py) |
| Node-RED | `docker compose --profile hmi up -d hmi-viewer` ouvre deux pages de **comparaison**, `http://127.0.0.1:1880/reference/` et `/clone/` sur le même hôte. Ce ne sont pas les pages présentées au visiteur. |
| Bandit | `docker compose exec -T gateway python -m experiments.bandit` compare hors ligne quelles présentations seraient favorisées **si** les récompenses supposées étaient vraies. Les profils y sont connus. Ce bandit ne pilote ni les visiteurs ni leurs récompenses en direct. |
| Gemini | Ni détection, ni commande, ni génération du rapport de base. Facultativement, il reformule des **compteurs** sur demande explicite. Le secret local s'appelle `GEMINI_API_KEY`, dans `.env` à la racine, exclu de Git. [Procédure et données envoyées](architecture.md#rapport-et-clé). |

La fenêtre de décision garde les 128 dernières actions et préserve le dernier signal explicite. Le modèle est chargé au démarrage et mis en cache. Ne pas confondre `LAB_TARGET` (étage de construction), `LAB_MODEL_PATH` (chemin **dans le conteneur** injecté par Compose) et `LAB_MODEL` (variable lue par le processus Python). Un chemin Windows n'est pas un fichier Linux monté.

## 7. Quels résultats peut-on défendre ?

**Scène MQTT mesurée.** Dans `live-cddf05fa00`, le visiteur a conservé une connexion ; après la commande, sa température est passée de **73,17 à 62,93 °C** sur douze échantillons. L'historien est resté sur la référence, en marche à **73,10 °C** au dernier relevé. Il s'agit d'un passage du banc, pas d'une mesure universelle d'invisibilité. [Vidéo](demo-jury.webm) et [rapport de la même séance](exemple-incident.md).

**Classification hors réseau, test de 320 sessions.** Une alarme signifie « classe prédite autre que `normal` », pas « intention exacte trouvée ». Le macro-F1 donne autant de poids à chaque classe. Les chiffres ci-dessous comparent les mêmes sessions, en décidant à un horizon donné, et non pas un taux de réussite cumulé d'un système déployé.

| Horizon et méthode | Exactitude (4 classes) | Macro-F1 | Alarmes / 80 normales | Alarmes / 240 non normales |
|---|---:|---:|---:|---:|
| 3 lectures · témoin `exact` | 0,250 | 0,100 | 0 | 0 |
| 3 lectures · règles seules | 0,269 | 0,144 | 3 | 37 |
| 3 lectures · XGBoost brut | 0,684 | 0,683 | 17 | 207 |
| 3 lectures · XGBoost avec règles | 0,634 | 0,628 | 16 | 186 |
| 4 observations · règles seules | 0,863 | 0,854 | 3 | 199 |
| 4 observations · XGBoost avec règles | 0,878 | 0,873 | 12 | 220 |

Le témoin `exact` utilise seulement deux abonnements exacts (`#` et l'appât), **pas toutes les signatures de Matéo**. L'observation 4 peut être la commande ou l'appât explicite ; ce n'est plus une prédiction précoce. À trois lectures, **96,25 %** des sessions de test ont un préfixe également observé avec une autre étiquette. Le gain de détection précoce a donc un prix : davantage de visiteurs normaux orientés à tort. Reproduire : `docker compose exec -T gateway python -m experiments.brain_eval --seed 2026`. [Méthode complète](evaluation.md).

**Prévision du procédé.** Sur 32 historiques de chaudière logicielle en marche (120 points de contexte, 12 prédits), l'erreur absolue moyenne de température est de **2,431 °C** avec du bruit indépendant, **0,194 °C** avec la persistance, **0,298 °C** avec le jumeau réactif et **0,111 °C** avec la médiane brute de Chronos-2. La persistance gagne par construction au raccord instantané, mais ne réagit à aucune manœuvre. En service, Chronos est raccordé et borné : le benchmark ne mesure ni cet ajustement ni l'effet causal d'une commande.

**Crédibilité humaine : question ouverte.** Le contrôle navigateur a produit une visite ordinaire sans bascule et une autre avec une connexion, une bascule et six actions suivantes. Ce sont **deux parcours automatisés**, pas deux personnes convaincues. Le [protocole d'essai volontaire](essai-visiteur.md) demande au participant ce qu'il a remarqué **avant** de montrer les deux courbes. Aucun chiffre sur l'engagement humain ou l'indétectabilité n'est établi.

## 8. Exploiter le journal et diagnostiquer

**Avec ou sans trafic ?** La scène scriptée (`live`) utilise de vrais clients MQTT ; la visite libre (`interactive`) passe elle aussi par MQTT. `docker compose exec -T gateway python -m lab.replay` **ajoute** une séance `replay` en exécutant la politique et le procédé localement sans réseau. En revanche **Revoir une séance** à l'écran ne crée rien : c'est une lecture d'archive.

Le volume Docker `journal` contient `/data/lab.sqlite3`. Le chemin natif par défaut est `data/lab.sqlite3` : les deux ne sont pas le même fichier. SQLite en mode **WAL** permet d'écrire et de lire en parallèle ; le tableau monte tout le répertoire en lecture seule, fichiers auxiliaires compris. Ne pas copier seulement le fichier `.sqlite3` d'un journal actif pour en faire une archive. [Schéma](interfaces.md) et [règles de sauvegarde/lecture](demonstration-visuelle.md).

| Table | Question à laquelle elle répond |
|---|---|
| `runs` | Quel essai ? Origine, début et fin. Une séance terminée peut être la dernière affichée. |
| `events` | Quelle session a fait quoi ? Sujet et action ; profil proposé et motif ; route, bascule et effet consigné. Le contenu d'une commande n'y est pas stocké. |
| `samples` | Quel était l'état mesuré dans chaque **zone** ? Température, pression, vanne et état. Ce sont des séries par procédé, pas par visiteur. |

**Lire un rapport.** Le curseur borne courbes, événements et export ensemble. Les limites de lecture sont 256 événements et 320 relevés par zone ; une bascule antérieure à la fenêtre peut ne pas être mesurable. `after_switch` compte les lectures/publications ultérieures de la même session sur le clone, pas le déclencheur, les mesures automatiques ou la déconnexion. `clone_command` signifie envoi local accepté : comparer ensuite les mesures avant/après et le témoin. Le P95 de `latency_ms` concerne la **décision locale**, pas le délai MQTT aller-retour.

| Symptôme | Diagnostic qui préserve les données |
|---|---|
| Rien sur 8501/8502 | Vérifier que Docker tourne en mode Linux ; lancer `docker compose ps -a` à la racine. Regarder `docker compose logs --tail 40 gateway workshop dashboard`. Une interface web n'est pas fournie par GitHub. |
| « Poste occupé » ou clone indisponible | Attendre les deux flux et la fin de `demo`, ou **Quitter le poste** sur l'autre fenêtre. Recharger le pupitre termine la connexion ; ce n'est pas une bascule. |
| La courbe est immobile | Lire le bandeau : séance terminée ? historique à un instant donné ? En veille, la consultation suit la dernière séance commencée toutes les deux secondes quand l'onglet est visible. |
| Pas de motif TreeSHAP | Vérifier le mode dans `docker compose logs gateway`. Pour une lecture ordinaire, un déclencheur explicite ou un modèle absent, un motif de règle est normal. |

Pour arrêter les services sans perdre les séances : `docker compose --profile hmi stop`. Pour les reprendre : `docker compose up -d`. Ne pas supprimer le volume `journal` pour dépanner une vue vide.

## 9. Modifier le projet sans perdre ses garanties

Partir du changement voulu et suivre son chemin de données. Une fiche de texte ne justifie pas de réentraîner un modèle ; changer le sens d'une entrée du modèle, si.

| Je veux changer… | Où intervenir | Vérification utile |
|---|---|---|
| Les libellés ou la vue visiteur | [HTML](../workshop/index.html), [CSS](../workshop/desk.css), [navigation](../workshop/desk.js). Les choix autorisés et le client MQTT sont dans [le serveur](../workshop/server.py). | Reprendre un poste, naviguer sans ordre imposé, vérifier mobile/bureau et absence d'information de route côté visiteur. |
| Une fiche ou un équipement | [Contenu de l'atelier](../lab/workshop_content.py), [sujets](../lab/contract.py), [filtres et réponses](../lab/session.py). Ajouter le choix côté serveur et interface si nécessaire. | Un inventaire et une fiche d'exploitation ordinaire ne doivent pas, à eux seuls, déclencher une bascule. |
| La réponse du procédé | [Boiler, Sample et commandes](../lab/plant.py), puis [synchronisation et publications](../lab/backends.py). Adapter le rendu si de nouveaux champs sont publics. | Vérifier la réponse **sur la télémétrie**, le raccord et la référence en marche. |
| Un comportement ou un seuil | [Données synthétiques](../experiments/brain_data.py), [indicateurs/politique](../lab/brain.py), [apprentissage](../experiments/brain_xgb.py). | Garder les gabarits de test hors entraînement ; comparer les alarmes normales **et** non normales. Une nouvelle entrée implique un nouveau `MODEL_SCHEMA`, un réentraînement et un contrôle du repli. |
| Un événement ou un indicateur défenseur | [Écrivain SQLite](../lab/store.py), [instantané/rapport](../lab/report.py), [rendu](../dashboard/views.py), [interface](../dashboard/app.py). Les définitions communes sont dans [le contrat](interfaces.md). | Prévoir une migration si le schéma persistant change : `CREATE TABLE IF NOT EXISTS` ne met pas à niveau les anciennes bases. Vérifier direct, archives, curseur et export. |

**Exemple de petite reprise.** Pour préciser le rôle de P-01 sans changer les règles, modifier sa note dans `EQUIPMENT` de `lab/workshop_content.py`. Elle est envoyée par la **passerelle** à la lecture de la fiche, pas écrite en dur dans le navigateur. Reconstruire le banc à la fin d'une séance, ouvrir **Équipements → P-01** et vérifier le nouveau texte côté visiteur et la route ordinaire côté défenseur.

**Exemple de reprise ML.** Pour étudier un seuil différent, consigner le seuil initial et le résultat de référence, choisir une valeur sur un **lot de validation distinct** si on veut l'optimiser, reconstruire et comparer sur un test réservé. Pour une nouvelle version du modèle, [l'évaluation](../experiments/brain_eval.py) accepte `--save-model …ubj` et `--json …json` vers un dossier existant. Générer sous un nouveau nom ; un artefact d'essai ne remplace pas le modèle en service. Un fichier modèle modifié au même chemin nécessite le redémarrage de la passerelle pour quitter le cache.

**Reconstruction.** Le code applicatif est copié dans les images, pas monté en développement. Pour le banc standard, `docker compose up -d --build` prend en compte les modifications (et peut relancer la scène automatique). Si Chronos est activé, garder les deux fichiers `-f` lors de la reconstruction pour ne pas remplacer le clone par la version standard.

## 10. Vérifier et transmettre

1. **Tests locaux.** À la racine, avec Python 3.12 : `python -m unittest discover -s tests -v` (`py -3.12` convient sous Windows). [Tests](../tests) : règles et notation, absence de fuite entre train/test, isolation des commandes, MQTT, tableau de bord, rapport et pupitre. Les paquets ML et UI sont facultatifs pour cette commande : lire les `skipped` avant d'annoncer une couverture complète. Le test de droits de lecture WAL nécessite POSIX.
2. **Contrôle avec brokers.** Libérer le poste ; `docker compose exec -T gateway python -m lab.demo --quick`. Vérifier **une connexion visiteur**, un refroidissement du clone et `reference_status: RUNNING`. Une ligne `switched=1` ne remplace pas ces contrôles.
3. **Contrôle des deux écrans.** Le [test navigateur](../experiments/workshop_check.py) s'exécute depuis l'hôte avec Python, Playwright et Google Chrome : `python -m experiments.workshop_check`. Il nécessite les services locaux actifs et un poste libre. Il crée deux séances identifiées `interactive` et vérifie, entre autres, qu'un second onglet ne peut pas s'approprier l'atelier.
4. **Reproduire les résultats indépendamment.** Lancer les commandes ci-dessous dans le dépôt. La première réentraîne et évalue **en mémoire**, sans modifier le modèle chargé ni le volume du journal ; la seconde teste le bruit, la persistance et le jumeau sans Chronos.

```sh
docker compose exec -T gateway python -m experiments.brain_eval --seed 2026
docker compose exec -T gateway python -m experiments.continuity
```

Pour inclure les prévisions Chronos, après construction de l'image facultative :

```sh
docker run --rm --network none --read-only --tmpfs /tmp pfe-leurre-chronos:local python -m experiments.continuity --chronos-dir /opt/chronos
```

**Limites à transmettre avec les résultats.** MQTT 3.1.1 en session propre, publications QoS 0 ; souscriptions bornées aux ressources du laboratoire. Pas de migration MQTT générale, TLS de production, authentification multi-utilisateur, ni couverture de tous les protocoles industriels. Les brokers locaux ont des listeners anonymes à droits limités. Pas de validation sur données HAI ou sur trafic industriel réel, et pas de démonstration qu'une personne ne détectera pas le leurre.

**Priorité raisonnable pour la suite :** tester l'utilisabilité avec des volontaires, puis constituer des exemples légitimes plus variés du même atelier pour mesurer les faux positifs. Comparer ces données au générateur actuel avant d'accroître la complexité du modèle. Ne pas transformer des clics sans annotation en étiquettes d'attaque.

**Maintenir ce dossier.** Modifier `docs/passation.md` en premier. Pour recréer Word et PDF, installer les [dépendances documentaires](../requirements-docs.txt) dans un environnement Python séparé et disposer de Google Chrome, puis lancer `python -m experiments.export_passation`. Aucun de ces outils n'est requis pour la démo. Pour transmettre le projet, joindre le [README](../README.md), la [vidéo de secours](demo-jury.webm) et le [rapport correspondant](exemple-incident.md), pas la base de sessions ou un fichier `.env`.
