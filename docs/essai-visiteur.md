# Faire essayer l'atelier à une personne

**Question :** une personne peut-elle choisir librement ses actions, continuer
sur le même pupitre après la bascule, et quels choix fait-elle ensuite ?
Le passage des tests techniques ne répond pas à la question « y a-t-elle cru ? ».

## Deux écrans, deux rôles

- **Participant :** ouvrir `http://127.0.0.1:8502`. La prise de poste est
  explicite ; ouvrir la page seule ne crée pas de session. Après **Prendre
  le poste**, la personne peut lire les instruments, explorer les fiches,
  consulter un bon, utiliser la vanne, ou simplement quitter. Aucune suite
  d'actions n'est imposée. Les clics sont journalisés sans nom. Une
  actualisation de la page ou une perte de liaison met fin à la visite ;
  il n'y a pas de reconnexion cachée présentée comme une continuité.
- **Observateur :** ouvrir `http://127.0.0.1:8501` sans le montrer au
  participant. Sélectionner **Suivre la dernière séance**. L'origine
  **Visite libre du pupitre** distingue ces échanges MQTT d'une scène
  scriptée ou d'un rejeu. La route, le déclencheur et les choix suivants
  sont visibles avant les détails techniques. Après la visite, figer le
  rapport ou utiliser **Revoir une séance**.

## Un essai de trois minutes

1. Expliquer qu'il s'agit d'un atelier simulé et que les choix sur le pupitre
   sont enregistrés pour l'exercice. Ne pas demander d'identifiants réels ni
   annoncer un parcours ou un moment de bascule.
2. Donner un but neutre : **« Relevez l'état de la boucle et vérifiez ce qui
   vous paraît utile avant de transmettre le poste au quart suivant. »** Le
   participant peut s'arrêter dès qu'il estime avoir terminé.
3. Avant de montrer l'écran défenseur, demander : « Avez-vous remarqué un
   changement inhabituel ? Si oui, à quel moment et qu'est-ce qui vous l'a
   suggéré ? » Noter la réponse, y compris « rien remarqué » ou « incertain ».
4. Comparer à la trace : présence ou absence d'une bascule, action qui la
   déclenche, lectures et publications ultérieures sur **la même session**.
   Distinguer une bascule sans suite d'une visite où aucune bascule n'a eu
   lieu. Débriefer ensuite avec les deux courbes.

| Séance anonyme | Bascule observée ? / déclencheur | Choix après bascule | Changement perçu avant débrief ? / indice |
|---|---|---|---|
| À remplir lors d'un essai volontaire | | | |

## Ce que le banc garantit, et ce qu'il ne garantit pas

- Le navigateur garde un WebSocket vers le conteneur `workshop`. Celui-ci
  garde **une connexion MQTT 3.1.1** vers la façade pour toute la visite.
  Il n'a ni accès au journal, ni interface d'administration, ni connexion
  aux réseaux privés des deux chaudières. Il ne reçoit pas le classement
  du visiteur ; le changement de source se fait uniquement à la passerelle.
- La chaudière B-01, la pompe P-01 et la vanne V-01 constituent **une seule
  boucle simulée**, pas trois automates physiques indépendants. Le débit
  affiché dépend de la pression et devient nul à l'arrêt de la pompe ou
  à la fermeture de la vanne. Une manœuvre est une demande ; son effet
  est vérifié sur les mesures ultérieures.
- Un seul clone mutable : une deuxième prise de poste ou une scène scriptée
  simultanée n'est pas admise. Le préfixe du client sert au regroupement de
  l'exercice, pas à l'authentification ou à une décision d'autorisation.
- Le compteur exclut l'action qui a déclenché la bascule, les mesures reçues
  automatiquement et la déconnexion. Si la bascule est hors de la fenêtre
  retenue, l'écran ne prétend pas mesurer la suite. Les clics ne prouvent
  ni une identité, ni une intention malveillante, ni une durée d'engagement.
- L'exploration est libre **parmi les ressources de l'atelier**. Ce n'est
  pas une usine de production, un réseau ouvert ou un test contre de vrais intrus.

Le contrôle technique `python -m experiments.workshop_check` utilise les
services locaux déjà lancés, Playwright et Chrome. Il compare une visite
ordinaire et une visite avec manœuvre, vérifie la continuité, l'exclusivité
du poste, les instruments et la correspondance avec l'écran du défenseur.
Ses traces sont des visites pilotées par un test, pas des résultats humains.
