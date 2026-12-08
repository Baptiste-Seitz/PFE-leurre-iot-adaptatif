# Décider avant le signal explicite

Un abonnement large peut être celui d’un historien. **À lui seul, `factory/#` laisse la connexion sur `real`**, même répété. À l’inverse, après une lecture ordinaire, l’abonnement **exact** à `BAIT` donne `credentials/clone` ; publier sur `CONTROL` donne toujours `control/clone`. Ce sont des interprétations d’observations, pas des identités. Dans tous les cas, la passerelle interdit les écritures vers la chaudière de référence.

## Politique appliquée

`lab.brain.decide(history, previous_route)` inclut l’action courante et retourne `profile`, `route`, `reason`. Aucun paquet ML n’est nécessaire par défaut.

1. Le dernier signal explicite (`subscribe BAIT` ou `publish CONTROL`) du préfixe prime sur tout score. Une lecture ultérieure, un désabonnement ou une déconnexion ne l’effacent pas. Souscrire au sujet de commande n’est **pas** y publier.
2. Sans signal explicite, la règle `recon` demande une lecture du catalogue **suivie** d’un intérêt ciblé (filtre machines, administration ou lecture de commande), avec en plus un filtre large ou un deuxième type d’intérêt ciblé. Sinon : `normal`. Une consultation de maintenance peut satisfaire cette règle ; on mesure ces faux positifs.
3. Avec `LAB_MODEL`, le modèle peut préciser l’intention sur les lectures seules : il faut au moins deux familles observées, un intérêt ciblé, une lecture exacte du catalogue, de la télémétrie ou de la commande, et un score non normal d’au moins **0,60**. Sinon, décision par règles. Le score n’est pas une probabilité de malveillance calibrée.
4. Une fois `clone`, la connexion ne revient jamais à `real`. Le profil dépend des indices présents dans **l’historique fourni** ; le moteur ne conserve pas de mémoire de client.

L'image Compose par défaut entraîne le modèle lors du build et la passerelle le précharge au démarrage. La bibliothèque Python seule peut aussi fonctionner sans ces dépendances. En l'absence du modèle ou si son schéma est incompatible, les règles restent actives. Le journal conserve le motif de la règle ou, lors d'une décision ML, le score et la principale contribution TreeSHAP à l'écart de marge avec la deuxième classe. La fenêtre conserve 128 actions et le dernier signal explicite. Redémarrer la passerelle pour recharger un modèle remplacé au même chemin.

## Protocole hors réseau

`experiments/brain_data.py` génère des **enregistrements** `{action, topic, ts}` en mémoire. Pas de connexion, de charge utile, de marqueur ou d’exécution de commande. Une session comporte `connect`, trois abonnements publics, puis une observation finale. Chaque session représente une intention latente du scénario (`normal`, `recon`, `credentials`, `control`). Toutes les classes ont la même longueur et les mêmes instants d’observation.

- **Recouvrement natif.** Les quatre classes peuvent emprunter les mêmes gabarits. Par exemple, le style « administration » a un poids de 68 % dans `credentials`, mais aussi de 8 % dans `normal`. Ces poids, explicités dans `STYLE_WEIGHTS`, sont des hypothèses synthétiques, pas des fréquences mesurées sur des personnes ou des équipements.
- **Séparation avant découpage.** Avec la graine `2026` : 640 sessions d’apprentissage (160/classe) et 320 de test (80/classe), flux pseudo-aléatoires distincts. Les 16 triples ordonnés du lot d’apprentissage sont disjoints des 15 du test ; certains filtres machines/administration ont aussi des formes réservées au test. Les familles de sujets et les courts préfixes peuvent naturellement coïncider. Aucun préfixe d’une même connexion ne change de lot.
- **Entrées.** Sept indicateurs binaires du préfixe : catalogue, télémétrie, filtre large, filtre machines, intérêt pour l’administration hors leurre, abonnement de lecture au sujet de commande, et intérêt ciblé *après* le catalogue. Pas de classe, ID, nom de gabarit, heure, cadence, longueur finale, route, réponse de la passerelle ou effet du clone. Les deux signaux explicites sont traités à part, pas comme variables d’apprentissage.
- **Entraînement.** Une ligne par session d’apprentissage à chacun des horizons 1, 2 et 3 (1 920 lignes, 640 unités indépendantes). L’étiquette est la cible supervisée, **jamais une entrée**. L’observation 4 n’entre dans aucun ajustement. XGBoost `multi:softprob`, 40 tours, profondeur 3, `eta=0.10`, `hist` CPU, un fil, sans sous-échantillonnage. Paramètres et seuil fixes ; aucun réglage, calibrage ni arrêt anticipé sur le test.
- **Témoin `exact`.** Uniquement `subscribe "#"` → `recon` et `subscribe BAIT` → `credentials`. Ni `factory/#` ni une publication ne déclenchent ce témoin historique ; il ne sert **pas** d’autorisation de routage. Les trois premières lectures testent justement la période sans ces deux signatures. En position 4, le générateur produit `subscribe BAIT` pour `credentials`, `publish CONTROL` pour `control`, un `#` exact dans environ 60 % des cas `recon` et 10 % des cas `normal`. L’avantage d’une règle explicite à cet horizon n’est pas une anticipation.
- **Comparaison.** À chaque horizon, mêmes sessions et mêmes préfixes pour `exact`, `rules`, `xgb_raw` (classe de score maximal) et `xgb_guarded` (politique réellement utilisable). Il s’agit de décisions indépendantes à un horizon fixé, comme si l’on attendait cet horizon pour décider. Une seconde lecture du résultat, `first_clone`, s’arrête à la **première** bascule de chaque politique : histogramme par classe, couverture avant l’observation 4, avance en *observations* parmi les détections précoces. Les traces sont générées avant toute décision et ne contiennent aucun retour de la politique.

## Résultat vérifié sans extras

`python -B -S -m experiments.brain_eval --rules-only --seed 2026` :

| Horizon | Méthode | Exactitude 4 classes | Macro-F1 | Alarmes / 80 normales | Alarmes / 240 non normales |
|---|---|---:|---:|---:|---:|
| 1 ou 2 | `exact`, `rules` | 0,250 | 0,100 | 0 | 0 |
| 3 | `exact` | 0,250 | 0,100 | 0 | 0 |
| 3 | `rules` | 0,269 | 0,144 | 3 | 37 |
| 4 (signal inclus) | `exact` | 0,619 | 0,557 | 8 | 126 |
| 4 (signal inclus) | `rules` | 0,863 | 0,854 | 3 | 199 |

Une alarme est une prédiction autre que `normal`, **pas nécessairement la bonne classe**. Les règles basculent 37/240 sessions non normales avec une observation d’avance, mais n’identifient alors correctement que 9/80 sessions `recon` ; elles basculent aussi 3/80 normales. Au dernier horizon, les deux règles impératives expliquent notamment les 80/80 décisions `credentials` et 80/80 décisions `control`. Le JSON détaille les matrices (lignes = réalité synthétique ; colonnes = prédiction) et les premières bascules.

La comparaison **appariée** précise ce que signifie « avant le témoin ». Sur les 126 sessions non normales où `exact` aurait basculé, `rules` agit une observation plus tôt dans 20 cas, au même moment dans 75 et ne bascule pas dans 31. Parmi les 114 sans déclencheur historique, 17 basculent précocement avec `rules` ; on ne leur attribue pas d’avance fictive sur `exact`.

**Quelle part est seulement observable ?** On regroupe le test par séquence identique de couples `(action, topic)`. À trois lectures, **96,25 %** des sessions ont une séquence partagée avec une autre étiquette. En attribuant rétrospectivement sa classe majoritaire à chaque groupe, le plafond d’exactitude sur *cet échantillon* est **69,38 %** (40,94 % à une lecture ; 61,56 % à deux). Avec les sept indicateurs, le plafond à trois lectures est **68,44 %**. C’est une borne empirique optimiste, calculée après coup pour diagnostiquer l’ambiguïté, pas un classifieur validé ni une limite universelle.

**Mesure native Docker CPU :** après trois lectures, `xgb_guarded` atteint un macro-F1 de **0,628** (règles : **0,144**). Il signale 186/240 sessions non normales, contre 37/240, mais aussi **16/80 normales**, contre 3/80. Une fois le signal final inclus, le macro-F1 passe à 0,873, contre 0,854 pour les règles. La première bascule étant conservée, un score ultérieurement corrigé n'annule pas une fausse orientation précoce. Ces chiffres ne sont pas des taux de détection sur des personnes réelles.

## Reproduire avec XGBoost et lire les contributions

Depuis la racine, les tests des règles ne demandent que Python 3.10 ou supérieur :

```text
python -B -m unittest discover -s tests -p "test_brain*.py" -v
python -B -m experiments.brain_eval --rules-only
```

Le plus simple est `docker compose exec -T gateway python -m experiments.brain_eval`. Le JSON détaillé du build est aussi présent dans `/opt/model/evaluation.json`. Variante native : CPython **3.10 à 3.12, 64 bits** ; `pip install -r requirements-ml.txt` dans un environnement virtuel suffit. Pas de GPU, de `sklearn` ou de paquet `shap` requis. Exemple PowerShell si les roues ont déjà été téléchargées et que l'installation doit rester hors ligne :

```powershell
py -3.12 -m venv .venv-ml
$ml = ".\.venv-ml\Scripts\python.exe"
& $ml -m pip install --no-index --only-binary=:all: --find-links C:\roues -r requirements-ml.txt
New-Item -Type Directory -Force data | Out-Null
& $ml -B -m experiments.brain_eval --seed 2026 --save-model data/brain.ubj --json experiments/results_brain.json
& $ml -B -m unittest discover -s tests -p "test_brain*.py" -v
```

Sous WSL, utiliser `python3 -m venv .venv-ml-linux`, `.venv-ml-linux/bin/python` et les roues Linux correspondantes. Les options `--save-model` et `--json` sont facultatives. Sans extras, le mode ML signale le prérequis manquant au lieu de donner un score de substitution. Pour utiliser le modèle, définir `LAB_MODEL` dans **le processus qui exécute le moteur**, avec ces mêmes extras installés (ex. PowerShell : `$env:LAB_MODEL = (Resolve-Path data/brain.ubj).Path`).

Le rapport ML ajoute `treeshap_at_3` : première session réservée de chaque étiquette, **sans sélectionner les réussites**. XGBoost calcule `pred_contribs=True`, sans approximation, par classe. Pour la classe prédite, `bias + somme(delta_margin)` reconstitue sa **marge brute** ; un signe négatif diminue la marge, même si la caractéristique vaut zéro. Pour la classe arrivée seconde, `bias_gap + somme(delta_gap)` reconstitue **l’écart des deux marges** : un signe positif favorise la classe prédite relativement à cette alternative. Le test d’additivité porte sur toutes les classes des exemples, tolérance `1e-4`. Ces valeurs ne sont ni des pourcentages de probabilité ni des causes ; les probabilités proviennent du *softmax* des quatre marges.

L’essai ne mesure ni le trafic de production, ni l’identité humain/IA, ni une latence réseau. Les taux dépendent des gabarits, des mélanges et de la prévalence artificiellement équilibrée. Aucun bandit en direct : `experiments/bandit.py` est un exercice distinct sur des récompenses **supposées**, pas une validation de l'engagement du visiteur.
