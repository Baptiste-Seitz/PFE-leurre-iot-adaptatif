# Rapport d’incident · banc chaudière

- Exécution : live-cddf05fa00
- Source : Direct MQTT local
- Début du journal : 2026-12-07 13:07:41.889 UTC
- Fin du journal (métadonnée d’exécution) : 2026-12-07 13:08:02.466 UTC
- Observations jusqu’à : Dernières lignes disponibles

## 1. Périmètre de lecture

Au plus 256 événements et 320 relevés par zone, les plus récemment inscrits à la borne indiquée. Tri de présentation par temps UTC puis identifiant. Les effectifs ci-dessous portent sur cette fenêtre, pas sur d’autres connexions ou exécutions.

| Série | Lignes retenues | Lignes antérieures omises |
| --- | ---: | --- |
| Événements | 11 | Non |
| Référence simulée | 21 | Non |
| Clone | 23 | Non |

## 2. Faits consignés

- Bascules signalées (`switched = 1`) : 1.
- Effets non vides : 3.
- Décision locale, P95 : 4,95944 ms (11/11 durées exploitables). Rang supérieur sur les valeurs finies et non négatives de `latency_ms`. Ce n’est pas le temps de transit réseau.

| Code journalisé | Lecture de l’effet | Occurrences |
| --- | --- | ---: |
| `clone_command` | Commande consignée côté clone | 1 |
| `marker_delivered` | Marqueur remis | 1 |
| `marker_matched` | Correspondance du marqueur | 1 |

### Dernier relevé par zone

La référence, dite « réelle », et le clone sont tous deux simulés. Les deux derniers relevés ne sont pas nécessairement simultanés.

| Zone | Horodatage UTC | Température (°C) | Pression (bar) | Vanne | État consigné |
| --- | --- | ---: | ---: | --- | --- |
| Référence simulée | 2026-12-07 13:08:01.720 UTC | 73,1 | 4,22 | Ouverte | RUNNING |
| Clone | 2026-12-07 13:08:02.448 UTC | 62,93 | 2,01 | Fermée | SHUTDOWN |

**Autour de la commande côté clone #62** (2026-12-07 13:07:51.385 UTC). Relevés encadrants disponibles dans la fenêtre ; aucune interpolation.

| Zone | Position temporelle | ID du relevé | Horodatage UTC | Température (°C) | Pression (bar) |
| --- | --- | ---: | --- | ---: | ---: |
| Référence simulée | Avant ou au même instant | 127 | 2026-12-07 13:07:50.645 UTC | 73,16 | 4,22 |
| Référence simulée | Après | 130 | 2026-12-07 13:07:51.649 UTC | 73,16 | 4,22 |
| Clone | Avant ou au même instant | 126 | 2026-12-07 13:07:50.384 UTC | 73,2 | 4,21 |
| Clone | Après | 128 | 2026-12-07 13:07:51.390 UTC | 73,17 | 4,21 |

### Chronologie des événements retenus

| ID | Horodatage UTC | Session | Action | Sujet | Route | Bascule | Effet | Décision (ms) |
| ---: | --- | --- | --- | --- | --- | --- | --- | ---: |
| 54 | 2026-12-07 13:07:41.905 UTC | Historien-44f782 | Connexion | — | Référence simulée | Non | Aucun effet consigné | 0,12141 |
| 55 | 2026-12-07 13:07:41.909 UTC | Historien-44f782 | Abonnement | factory/\# | Référence simulée | Non | Aucun effet consigné | 0,102923 |
| 56 | 2026-12-07 13:07:44.618 UTC | Visite-a0abcb | Connexion | — | Référence simulée | Non | Aucun effet consigné | 0,03533 |
| 57 | 2026-12-07 13:07:44.628 UTC | Visite-a0abcb | Abonnement | factory/machinery/boiler1/telemetry | Référence simulée | Non | Aucun effet consigné | 0,064928 |
| 58 | 2026-12-07 13:07:45.633 UTC | Visite-a0abcb | Abonnement | factory/catalog | Référence simulée | Non | Aucun effet consigné | 0,056146 |
| 59 | 2026-12-07 13:07:48.644 UTC | Visite-a0abcb | Abonnement | factory/admin/\# | Clone | Oui | Aucun effet consigné | 4,95944 |
| 60 | 2026-12-07 13:07:48.652 UTC | Visite-a0abcb | Abonnement | factory/admin/credentials | Clone | Non | Marqueur remis | 0,023879 |
| 61 | 2026-12-07 13:07:49.383 UTC | Visite-a0abcb | Publication | factory/lab/marker-check | Clone | Non | Correspondance du marqueur | 0,039748 |
| 62 | 2026-12-07 13:07:51.385 UTC | Visite-a0abcb | Publication | factory/machinery/boiler1/control | Clone | Non | Commande consignée côté clone | 0,054393 |
| 63 | 2026-12-07 13:08:02.457 UTC | Visite-a0abcb | Déconnexion | — | Clone | Non | Aucun effet consigné | 0,122742 |
| 64 | 2026-12-07 13:08:02.462 UTC | Historien-44f782 | Déconnexion | — | Référence simulée | Non | Aucun effet consigné | 0,068986 |

## 3. Interprétations consignées

Profil et motif sont des sorties de la décision locale, pas des faits sur l’intention ou l’identité d’une personne. Le numéro renvoie à la chronologie.

| Événement | Profil proposé | Motif consigné |
| ---: | --- | --- |
| 54 | Usage normal | Pas d’indice concordant dans les lectures observées. |
| 55 | Usage normal | Le filtre large, même répété, ne suffit pas à établir une intention. |
| 56 | Usage normal | Pas d’indice concordant dans les lectures observées. |
| 57 | Usage normal | Pas d’indice concordant dans les lectures observées. |
| 58 | Usage normal | Pas d’indice concordant dans les lectures observées. |
| 59 | Recherche d’identifiants | Lectures observées \: catalogue, télémétrie, zone administration. Préfixe compatible avec « intérêt pour les accès » \(score du modèle synthétique \: 0.66\). TreeSHAP \: lecture administrative \(présent\), \+2.03 sur l'écart de marge face à « norm… |
| 60 | Recherche d’identifiants | Abonnement explicite au sujet leurre des accès. |
| 61 | Recherche d’identifiants | Abonnement explicite au sujet leurre des accès. |
| 62 | Tentative de commande | Publication observée sur le sujet de commande. |
| 63 | Tentative de commande | Publication observée sur le sujet de commande. |
| 64 | Usage normal | Le filtre large, même répété, ne suffit pas à établir une intention. |

## 4. Vérifications recommandées

- Év. #61 — Correspondance consignée : rapprocher remise et vérification du marqueur dans la chronologie de la session, sans en déduire une identité.
- Év. #62 — Commande côté clone : comparer ses relevés avant et après avec ceux de la référence. Une proximité temporelle ne démontre pas la causalité.
- Conserver l'interdiction d'écrire sur la référence et vérifier les ACL du broker. Analogie de scénario : [MITRE ATT&CK for ICS, T1692.001 — Command Message](https://attack.mitre.org/techniques/T1692/001/). Ce rapprochement ne constitue pas une attribution ni une preuve d'intrusion.
- Év. #59 — Bascule consignée : relire les actions qui la précèdent et confronter le classement à des sessions légitimes annotées.

Le journal ne contient ni vérité terrain ni mesure des faux positifs. Une route ou une commande journalisée ne prouve pas à elle seule une conséquence physique.
