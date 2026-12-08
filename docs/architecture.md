# Une chaudière, deux destins

**Question de recherche.** Peut-on adapter ce qu'une session voit à ses
premières lectures MQTT, sans interrompre sa télémétrie ni lui donner une
voie d'écriture vers la référence ? Le critère de succès combine utilité de
la détection, continuité pour le client et isolation du procédé.

```text
 Pupitre visiteur :8502 ─ WebSocket ─ workshop ─ MQTT ─┐
                                                     ↓
 Historien et visiteur ── MQTT localhost:1883 ──> Passerelle Python
                                                  │
                      observations du préfixe ────┤──> règles + XGBoost
                                                  │        │ route, motif
  Réseau privé référence       lecture seule      ├────────┘
  chaudière ──> Mosquitto ───────────────────────>│
                                                  │──> SQLite ──> écran + rapport
  Réseau privé clone                              │
  chaudière <─> Mosquitto <───────────────────────┘
                 snapshot filtré, séparation, commandes de simulation
```

## Parcours d'une observation

1. La passerelle **termine** la connexion MQTT du client. Elle conserve ses
   abonnements, fait traiter l'action par la session, puis enregistre
   l'observation et l'effet demandé. Elle ne relaie pas de
   paquets arbitraires entre les réseaux.
2. Le cerveau analyse le préfixe de la session, sans identifiant de scénario
   ni action future. Une lecture large isolée ne suffit pas. Le modèle peut
   anticiper sur des lectures croisées ; certaines ressources fictives sont
   de toute façon réservées au clone.
3. À la première bascule, la source de télémétrie de **ce client** change.
   Les mesures de référence ne sont plus copiées vers le jumeau pendant la
   scène. Le clone part de la dernière mesure synchronisée et évolue par
   lui-même. Le client normal, lui, continue à lire la référence.
4. Le catalogue peut maintenant annoncer une archive de maintenance, un
   inventaire ou une console. Le marqueur de l'archive n'est pas un mot de
   passe : sa correspondance n'est reconnue que dans la même session de labo.
5. Une commande autorisée par le simulateur ne peut être publiée que sur
   le broker du clone. `clone_command` désigne l'envoi local demandé ; les
   mesures suivantes et le second client vérifient séparément son effet.

## Ce qui change depuis le prototype

| Prototype initial | Dans ce laboratoire |
|---|---|
| Corrélation de logs proxy/broker, réécriture Nginx par IP | Observation structurée au point d'entrée, décision par connexion |
| Bascule des connexions suivantes | Changement de source sur une connexion QoS 0 déjà établie |
| Fausses mesures aléatoires | État synchronisé puis procédé indépendant et réactif |
| Sujets appâts | Catalogue contextuel, marqueur local vérifiable et non réutilisable comme accès |
| Empilement de services | Journaux rejouables, client témoin simultané, protocole d'évaluation |

Le raccordement n'est **pas** une migration de session persistante entre
brokers. MQTT 5, les messages QoS 1/2 en publication, les dernières volontés,
TLS et l'authentification multi-utilisateur ne font pas partie de cette façade.
Un abonnement peut demander un QoS plus élevé, mais seul le niveau 0 est accordé.

## Frontières de confiance

- Deux réseaux Docker `internal`, pas de port hôte pour les brokers ni les
  chaudières. Le seul chemin d'échange prévu est la passerelle de confiance.
  Le visualiseur Nginx facultatif n'expose que deux pages GET en lecture seule.
- Une ACL Mosquitto limite le listener « lecture référence » à la télémétrie.
  Le listener du capteur n'autorise que la publication de cette télémétrie.
  **Aucun des deux n'autorise le sujet de commande.** Le processus de
  référence ne s'y abonne jamais non plus.
- Les conteneurs applicatifs ont un système de fichiers racine en lecture
  seule, pas de capacités Linux supplémentaires et pas de socket Docker.
  Le tableau de bord monte uniquement le journal en lecture seule.
- Les ports hôte sont liés à `127.0.0.1`. Les clients de démonstration ne
  reçoivent pas de destination configurable. Pas de moteur d'intrusion ni
  d'émission de trafic vers des équipements tiers.
- Limites : brokers anonymes **à l'intérieur** de réseaux de laboratoire ;
  confiance dans l'hôte Docker et la passerelle ; un seul clone mutable par
  scène, pas un jumeau privé par visiteur. Le pupitre libre garde son WebSocket
  et sa session MQTT : on change sa **source de mesures**, pas la destination
  d'un site HTTP arbitraire. Aucune garantie d'indétectabilité.

## Modèle de procédé et Chronos

La référence suit une consigne avec régulation, cycle de charge lent et
petit bruit. La pression dépend de la température et de la vanne. Le clone
normal suit la référence avant la bascule. Après séparation, une commande
d'arrêt coupe la chauffe et provoque un refroidissement asymptotique.

L'image facultative embarque [Chronos-2 Small](https://huggingface.co/autogluon/chronos-2-small),
préentraîné, sur CPU. Elle prolonge la température et la pression **sans
commande** à partir des mesures déjà vues (jusqu'à 600 points). La médiane
prévue est raccordée au dernier point et ses variations sont bornées. Toute
commande annule les prévisions restantes. Si le contexte est insuffisant ou
la prévision inutilisable, le simulateur prend le relais. Le modèle de procédé
par défaut ne dépend pas de PyTorch ni du service Hugging Face.

## Rapport et clé

Le rapport principal est déterministe et traçable. **Aucune clé n'est
nécessaire.** Pour demander en plus quelques phrases à Gemini :

1. Créer soi-même un fichier `.env` à la racine, à côté de `.env.example`.
   Y définir `GEMINI_API_KEY` localement. Ne jamais partager ce fichier, ni
   la sortie complète d'un `docker compose config` contenant ses valeurs.
2. Exécuter volontairement, sur une séance synthétique :
   `docker compose --profile narration run --rm narration --send-aggregates`.
   C'est cette commande qui autorise l'appel externe, pas la présence de la clé.
3. Seuls des **compteurs et booléens** sont envoyés : pas de journal, de sujet,
   de marqueur, d'identifiant de session ni de contenu MQTT. La narration ne
   participe jamais à la décision de sûreté. Sans clé ou API disponible, le
   rapport Markdown local reste utilisable. Quotas et conditions dépendent du
   compte du fournisseur ; `GEMINI_MODEL` permet de choisir un modèle accessible.
