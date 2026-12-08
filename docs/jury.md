# Démo jury : garder la connexion, protéger la référence

**À dire en ouverture.** « À gauche, un historien doit pouvoir continuer son
travail. À droite, un visiteur voit la même chaudière, puis un autre procédé
derrière le même abonnement. Regardez quelle courbe répond à sa commande. »

## En trois minutes

Pour une démonstration participative, utiliser plutôt les **deux écrans**
et le [protocole de visite libre](essai-visiteur.md). La séquence ci-dessous
est la démonstration scriptée reproductible, également disponible en vidéo.

1. **Une minute pour poser le problème.** Ouvrir la salle de conduite sur
   `http://127.0.0.1:8501`, en veille automatique. Lancer
   `docker compose exec -T gateway python -m lab.demo`. L'historien lit
   `factory/#`. Ce comportement légitime ne déclenche pas la bascule.
2. **Une minute pour la preuve.** Le visiteur lit la télémétrie, le catalogue,
   puis la zone administrative. Montrer le **motif de la première bascule**
   dans l'écran, le marqueur de la fiche fictive et sa correspondance.
   Montrer ensuite le décrochage de la courbe du clone et l'état **En marche**
   de la référence. Le terminal vérifie les messages reçus sur les abonnements
   d'origine, dont le nombre de connexions du visiteur.
3. **Une minute pour prendre du recul.** Figer le rapport de cette séance,
   puis montrer [le graphique de résultats](resultats.svg). Dire : « Le
   modèle gagne en détection précoce, mais il se trompe aussi sur des usages
   normaux. C'est pour cela que la sécurité du procédé ne dépend pas de son score. »

Pour reprendre un moment précis, passer en **Revoir une séance**, sélectionner
la séance et déplacer le curseur. Si le réseau MQTT est indisponible, le
rejeu Python utilise le même moteur et porte explicitement l'étiquette `replay`.

**Secours :** [vidéo de la séance](demo-jury.webm) (environ 30 s, uniquement
le navigateur) et [rapport correspondant](exemple-incident.md). La vidéo
peut être téléchargée avant la soutenance et lue sans Docker ni Internet.

## Chiffres à défendre

| Question | Mesure | Interprétation correcte |
|---|---|---|
| Peut-on basculer sans reconnecter le visiteur ? | Sur le passage filmé `live-cddf05fa00` : une connexion ; clone de 73,17 à 62,93 °C sur douze échantillons ; référence en marche à 73,10 °C. | Résultat vérifié par les clients MQTT du banc, pas une migration MQTT générale. |
| Le cerveau apporte-t-il quelque chose ? | Après trois lectures, 186/240 scénarios non normaux signalés avec XGBoost et ses gardes, contre 37/240 avec les règles contextuelles seules. | Ces alarmes ne sont pas toutes des classifications correctes ; macro-F1 quatre classes : 0,628 contre 0,144. |
| Quel en est le coût ? | À ce même horizon, 16/80 sessions normales signalées contre 3/80. | Il existe un compromis ; ne pas annoncer « zéro fausse alerte ». Le `#` exact et `factory/#` ne sont pas la même règle dans le prototype initial. |
| Les valeurs sont-elles plus continues que du bruit indépendant ? | Sur 32 historiques synthétiques, écart moyen à la jonction : 2,49 °C pour le bruit, 0,066 °C pour le clone physique. | La simple persistance fait 0 °C au raccord mais ne simule pas un refroidissement ; la continuité seule ne suffit pas. |
| Chronos apprend-il notre usine ? | Non : sur 120 mesures de contexte et 12 prédites, Chronos-2 Small préentraîné atteint une MAE température de 0,111 °C, contre 0,194 °C pour la persistance. Une exécution CPU du banc donnait environ 22 ms par prévision, hors chargement. | Médiane brute, test logiciel en régime normal ; pas une validation sur une chaudière physique ni sur des commandes. |

**Reproduire la mesure Chronos** après la construction de l'image facultative :

```text
docker run --rm --network none --read-only --tmpfs /tmp pfe-leurre-chronos:local python -m experiments.continuity --chronos-dir /opt/chronos
```

L'expérience de bandit est séparée : `python -m experiments.bandit`. Elle
compare inventaire, archive et console sous une matrice de récompenses
déclarée dans le code. Aucun gain d'engagement sur des personnes réelles
n'est inféré. Pour le budget machine, `docker stats --no-stream` donne un
instantané, pas un maximum : un relevé à faible charge avec Chronos et les
pupitres actifs donnait environ **521 Mio** pour les neuf conteneurs du projet
(hors moteur Docker, navigateur et build).

## Si le jury demande où s'arrête le résultat

- MQTT 3.1.1, clean session, publications QoS 0. Le changement de source
  évite une reconnexion **sur ce protocole pris en charge** ; des différences
  de temps ou de comportement peuvent trahir le leurre.
- Les sessions d'entraînement et de test sont distinctes mais **synthétiques**.
  Ni validation Internet, ni HAI, ni mesure sur des opérateurs industriels.
- Un marqueur fictif correspondant prouve une interaction dans le labo,
  pas une identité. Une commande côté clone illustre, par analogie, la
  sous-technique ICS [T1692.001 — Command Message](https://attack.mitre.org/techniques/T1692/001/) ;
  ce n'est pas une attaque détectée sur un réseau de production.
- L'isolation, les ACL, la lecture seule de la référence et le journal sont
  déjà actifs. Pas de durcissement automatique d'un vrai système, de test de
  saturation ni de preuve d'indétectabilité.
