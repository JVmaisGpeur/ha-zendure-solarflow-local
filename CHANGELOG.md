# Changelog

## v1.10.0

Moins de bascules entre charge, repos et décharge, donc moins de claquements du relais. Mêmes règles et mêmes valeurs que l'intégration officielle Zendure-HA. Actif dès la mise à jour, rien à régler.

### Nouveautés
- **Seuil de départ de 50 W** : au repos, ou pour changer de sens, un besoin ou un surplus de 50 W ou moins laisse la batterie au repos (état `below_minimum`). Une batterie en marche suit même un petit besoin. / From idle, or to change direction, more than 50 W is needed.
- **Attente avant de charger** : 2 s de surplus, ou 60 s si la dernière attente a moins de 5 minutes. La décharge part toujours tout de suite. / Waits 2 s before charging, 60 s if it already waited less than 5 minutes ago; discharging starts at once.

### Changements
- **Une seule batterie à faible puissance** (toujours désactivé par défaut) : la batterie choisie est la plus pleine pour décharger et la plus vide pour charger, selon le niveau en % et non plus selon l'énergie en kWh. L'autre prend la place au-delà de 3 points d'écart. Les seuils suivent la puissance des batteries : pour deux batteries de 2 400 W, une seule sous 720 W (300 W avant), les deux à partir de 1 200 W (500 W avant). / Single battery at low power: picks the fullest to discharge, the emptiest to charge; thresholds now follow the batteries' power.

### À savoir
- Dans une simulation où la production suit de près la consommation (deux batteries, 96 minutes), les changements d'état passent de 481 à 153, et à 67 avec « Une seule batterie à faible puissance ». Les échanges avec le réseau changent très peu. / Simulated: 481 state changes down to 153, or 67 with a single battery.
- « Stocker le solaire » n'attend pas. La charge réseau, la consigne manuelle et l'écrêtage ne sont pas concernés. / Store solar does not wait; grid charging, manual setpoint and peak shaving are unchanged.
- Aucune entité ni donnée ajoutée ou retirée : rien à nettoyer. / Nothing to clean up.

## v1.9.1

Nettoyage à la suppression. Aucun changement de régulation.

- **Suppression d'une batterie ou d'un groupe** : les mesures enregistrées (provenance de l'énergie, réglage automatique de la régulation) et les messages dans Réparations sont effacés avec les entités. Une mise à jour ou un redémarrage garde tout. / Deleting a battery or a group also erases its stored measurements and Repairs messages; updates and restarts keep everything.

## v1.9.0

Puissances minimales de charge et de décharge. Sans effet par défaut : rien ne change à la mise à jour.

### Nouveautés
- **Puissance de charge minimale** (`charge_power_min`) et **puissance de décharge minimale** (`discharge_power_min`), 0 W = sans effet. Dans les modes automatiques (couplage, charge et décharge intelligentes, stocker le solaire), un surplus ou un besoin plus petit laisse la batterie au repos, où l'onduleur ne perd presque rien. Elle repart 50 W au-dessus du minimum (10 % si c'est plus) et s'arrête après 10 s en dessous. / Minimum charge and discharge power: in automatic modes, a smaller surplus or need leaves the battery idle.
- **Réglables à la main ou par un pilote externe**, comme les plafonds : un minimum posé par un pilote disparaît avec lui. Sur un groupe, il vaut pour le total. / Set by hand or by an external controller; on a group it applies to the total.
- **Carte** : les minimums réglés sont affichés, et l'état dit quand la batterie est au repos pour cette raison. / The card shows the minimums and tells when they keep the battery idle.

### À savoir
- La charge réseau, la consigne manuelle et l'écrêtage ne sont pas concernés. Un plafond plus bas que le minimum passe avant. / Grid charging, manual setpoint and peak shaving are not concerned.
- Nouvelles clés d'interface, facultatives pour un pilote : `charge_power_min`, `discharge_power_min`, état `below_minimum`. Aucune clé existante ne change. / New optional interface keys; nothing existing changes.

## v1.8.0

Écrêtage : quel que soit le mode, les batteries fournissent ce qui dépasse une puissance maximale au compteur. La maison peut souscrire une puissance plus petite sans coupure. Tout est désactivé par défaut : rien ne change à la mise à jour.

### Nouveautés
- **Puissance maximale au compteur** (`peak_limit`, 0 à 12 000 W, 0 = désactivé). Au-delà de cette puissance − 100 W, la consigne monte de l'excédent, dans tous les modes (arrêt et manuel compris) ; en charge réseau, la charge baisse d'abord. Retour à la consigne normale après 30 s sous la puissance maximale − 300 W. L'état de la régulation passe à `peak_shaving`. / Maximum power at the meter: the batteries supply the excess whatever the mode.
- **Réserve d'écrêtage** (`peak_reserve`, 0 à 30 %) : les modes automatiques ne déchargent pas sous le minimum + la réserve ; seul l'écrêtage peut s'en servir. Attribut `peak_reserve_kwh`. / Peak shaving reserve.
- **Énergie d'écrêtage** (`peak_shaving_energy`, kWh, total croissant, attribut `this_month`). / Peak shaving energy counter.
- **Triphasé** : champ facultatif « Capteur de la phase de raccordement » (Configurer) ; l'écrêtage compare alors cette phase. Dans un groupe, chaque batterie écrête sa phase. / Optional connection phase sensor for three-phase homes.
- **Limite de soutirage** ramenée à la puissance maximale si elle la dépasse, avec un message dans le journal ; la charge réseau vise 150 W sous le seuil. / The import limit is capped to the maximum power.
- **Groupe : une seule batterie à faible puissance** (interrupteur, désactivé par défaut) : sous 300 W une seule batterie, toutes à partir de 500 W, au moins 150 s entre deux changements. / Group switch: single battery at low power.
- **Chauffage des modules** : l'énergie prise pendant le chauffage n'est plus comptée comme charge ni dans les stocks ; elle reste dans l'énergie prise au réseau. / Module heating is no longer counted as charge.
- **Carte** : bloc « Compteur » (puissance max., réserve d'écrêtage, énergie du mois) avec leurs boutons « i » ; « i » de la stratégie (usure en « Simultanée ») ; avertissement quand l'écrêtage suit le total du compteur. Les boutons « i » ont un libellé lisible par les lecteurs d'écran, un seul texte s'ouvre à la fois et se ferme d'un second appui ou d'un clic ailleurs. / Card: “Meter” block, strategy help, accessible single help bubble.

### À savoir
- Nouvelles clés d'interface, facultatives pour un pilote : `peak_limit`, `peak_reserve`, `peak_shaving_energy`, état `peak_shaving`. Aucune clé existante ne change. / New optional interface keys; nothing existing changes.
- L'écrêtage passe avant le plafond de décharge et la puissance à ne pas couvrir : il protège le compteur. Les limites de la batterie restent respectées. / Peak shaving comes before the discharge cap and the power not to cover.

## v1.7.2

### Corrections
- **Une même mesure du compteur n'est plus corrigée deux fois.** Avec un compteur qui publie toutes les 5 s ou plus, un second calcul pouvait partir avant la mesure suivante et corriger une deuxième fois un écart déjà traité : la maison injectait puis soutirait à tour de rôle. La régulation attend maintenant une mesure prise après la réponse de la batterie ; un changement de sens contraire reste corrigé tout de suite. Chaque nouvelle mesure est aussi prise en compte dès son arrivée. En simulation, énergie échangée avec le réseau quand un appareil de 2 000 W s'allume et s'éteint souvent : environ −35 % avec un compteur à 5 s. / A meter reading is no longer corrected twice: with slow meters (5 s or more) this caused alternating export and import.
- **Compteur bloqué** sur une valeur : la consigne n'augmente plus jusqu'à la limite. / Frozen meter: the setpoint no longer climbs to the limit.
- **Groupe : reste d'arrondi redonné.** 210 W demandés à deux batteries donnent 210 W (110 + 100), et non plus 200 W. Le petit soutirage permanent de quelques watts disparaît. Limites et circuits partagés toujours respectés. / Groups: the rounding remainder is no longer lost.
- **Arrêt de Home Assistant** : dans un mode automatique, la batterie est mise au repos au lieu de garder sa dernière consigne sans surveillance. Le mode est gardé et la régulation reprend au démarrage. Une consigne manuelle reste en place. Sans effet en cas de coupure brutale. / On Home Assistant stop, batteries in an automatic mode are set to 0 W; manual setpoints are kept.

### À savoir
- Le gain appris par les versions précédentes, qui compensait ce défaut, est remis une fois à sa valeur de départ. Le rythme du compteur, son bruit et le temps de réponse appris sont gardés : rien à faire. / The previously learned gain is reset once; nothing to do.
- Aucun changement d'entité, d'option ni de contrat d'interface. / No entity, option or interface change.

## v1.7.1

### Correction
- **Compatibilité Home Assistant 2026.12** : plus d'avertissement « Detected that custom integration 'zendure_local' accesses `DeviceEntry.config_entries` » dans le journal. L'action `set_external_control` retrouve la batterie ou le groupe par l'entrée unique de l'appareil (`config_entry_id`). Sans ce correctif, l'action aurait cessé de fonctionner avec Home Assistant 2027.10. Aucun changement de comportement ni de contrat d'interface. / Home Assistant 2026.12 compatibility: no more deprecation warning; no behaviour or interface change.
- Un test vérifie qu'aucun usage obsolète ne revient. / A test guards against deprecated uses.

## v1.7.0

D'où vient l'énergie qui charge la batterie, réseau ou solaire, et ce que contient la batterie selon son origine. L'intégration ne fait que compter : aucune consigne ne change, aucune requête ni écriture n'est ajoutée vers la batterie.

### Nouveautés
- **Énergie chargée depuis le réseau** (`energy_charged_grid`) et **depuis le solaire** (`energy_charged_solar`), côté prise, en kWh, acceptées par le tableau Énergie. Une charge pendant que la maison prend au réseau est comptée réseau, à hauteur de ce qui est pris ; les entrées PV en courant continu sont toujours solaires. Réseau + solaire = énergie entrée côté prise.
- **Stock d'origine réseau / solaire** (`stored_energy_grid`, `stored_energy_solar`) et **part solaire du stock** (`stored_solar_share`). La somme suit le niveau × la capacité utile : un changement de SOC min (réserve de nuit) ne les fait pas bouger. Énergie présente à l'installation ou apportée par un module ajouté plus tard : comptée moitié-moitié, suivie par l'attribut `initial_share`.
- Sur chaque batterie et sur chaque groupe (somme des batteries ; le soutirage du groupe est partagé au prorata de la puissance de charge). Valeurs gardées au redémarrage.
- **Carte** : une ligne « Stock : 62 % solaire » (« estimé » tant que le stock de départ pèse plus de 10 %) et la répartition réseau / solaire de l'énergie chargée sur 24 h.
- **Carte, boutons « i »** : chaque bloc (batterie, courbe, groupe, statistiques, état, stock, flux, pilotage, puissance manuelle, charge réseau, niveaux de charge) a son explication, en français et en anglais. Un test vérifie que chaque bloc a la sienne dans les deux langues.
- Contrat d'interface : cinq clés ajoutées (ajout compatible), README français et anglais, section « Provenance de l'énergie de charge ».

## v1.6.0

Trois commandes de puissance et un capteur de calibration. Sans réglage, la batterie fonctionne exactement comme en v1.5.0.

### Nouveautés
- **Plafond de charge** (`charge_power_limit`) et **plafond de décharge** (`discharge_power_limit`) : limitent la puissance que la régulation peut demander, sans changer de mode. 0 W = aucune charge / aucune décharge ; valeur maximale = aucun plafond. Sur un groupe, le plafond vaut pour le total, réparti selon la stratégie. Ils s'appliquent dans tous les modes qui commandent une puissance, manuel compris.
- **Puissance à ne pas couvrir** (`excluded_power`) : en décharge, la batterie ne fournit jamais plus que la consommation de la maison moins cette puissance (ex. chauffe-eau en marche). Consommation = soutirage + décharge + solaire (0 sans capteur solaire). Ne touche ni à la charge sur le surplus, ni à la charge réseau.
- Ces trois valeurs restent dans Home Assistant et ne sont **jamais écrites dans la batterie**. Valeur manuelle gardée au redémarrage ; valeur posée par un pilote externe qui déclare la clé remise à « sans effet » à l'expiration ou au retrait de sa déclaration, même pendant un arrêt de Home Assistant.
- **État de la régulation** : nouvelles valeurs `charge_capped`, `discharge_capped`, `load_excluded`.
- **Calibration en cours** (`calibrating`, capteur binaire, d'après `socStatus`) sur chaque batterie qui le fournit, et sur le groupe (liste des batteries en attribut). **Durée de calibration** (`calibration_time`, `batCalTime`, diagnostic, désactivé par défaut, lu seulement). Alerte dans Réparations si une calibration dure plus de 72 h.
- **Carte** :
  - état détaillé (« Charge plafonnée à 600 W », « Décharge bloquée », « 2 400 W non couverts par la batterie »), avec le nom du pilote s'il y en a un ;
  - les trois commandes n'apparaissent que lorsqu'elles ont un effet (pastilles, un appui ouvre l'entité) ;
  - badge « Calibration en cours » avec une aide « i », sur la batterie et dans les lignes du groupe.
- Contrat d'interface : clés `charge_power_limit`, `discharge_power_limit`, `excluded_power` acceptées dans `controlled_keys` ; README, section « Pilotage externe » complétée.

## v1.5.0

### Nouveautés
- **Carte, groupe de batteries** : chaque batterie affiche ses niveaux de charge **minimum et maximum**, en texte et en zones hachurées sur sa barre.
- **Pilotage externe déclaré** (contrat d'interface v1, ajout compatible) :
  - action `zendure_local.set_external_control` (`device_id`, `active`, `controller`, `controlled_keys`) : un pilote externe, comme le Chef d'orchestre énergie, déclare qu'il commande une batterie ou un groupe, et quels réglages ;
  - la déclaration **expire après 30 minutes** sans renouvellement, et reste en place après un redémarrage tant qu'elle n'a pas expiré ;
  - nouveau capteur `external_control` (`active` / `inactive`) avec les attributs `controller` et `controlled_keys`, sur chaque batterie et chaque groupe ;
  - l'action ne change rien au fonctionnement de la batterie.

### Corrections
- **Groupe : consignes contradictoires** (injection ou soutirage pendant 20 à 30 s). Quand une batterie répondait plus vite que l'autre, le contrôle de répartition du groupe voyait encore l'ancienne consigne totale et renvoyait aussitôt l'ancienne part. Exemple : 950 W demandés, puis 1 020 W renvoyés 40 ms plus tard. Les batteries restaient donc sur l'ancienne valeur. La nouvelle consigne est maintenant connue avant l'envoi, et aucune nouvelle répartition n'est faite pendant une commande en cours.
- **Commande perdue** : si une batterie relue au moins 4 s après l'envoi n'a pas la consigne demandée, la commande est renvoyée, au plus 3 fois de suite.
- **Zone morte trop large avec un compteur lent** : le bruit du compteur est maintenant estimé de façon robuste (écart absolu médian), sans compter les vrais changements de consommation de la maison. La zone morte vaut 2 × bruit, plafonnée à 80 W (au lieu de 2,5 × bruit, plafonnée à 150 W). Les petits écarts sont aussi affinés plus vite avec un compteur lent : délai de 2 mesures + 2 s, entre 6 et 12 s.

### À faire après la mise à jour
- Sur le groupe, appuyer sur **Réinitialiser l'apprentissage** : l'ancien bruit mesuré, trop élevé, serait sinon oublié lentement.

## v1.4.0

### Installation simplifiée
- **Capteurs repris du tableau de bord Énergie** : à l'ajout, le capteur au compteur (avec son sens) et le capteur de production solaire sont pré-remplis avec ceux du tableau de bord Énergie de Home Assistant. Il suffit de valider.
- **Limites de puissance lues sur la batterie** : par défaut, la charge et la décharge maximales sont celles réglées dans l'app Zendure (`chargeMaxLimit`, `inverseMaxPower`). Les options ne servent plus qu'à les réduire ; vide = app Zendure. L'ancienne valeur par défaut (3000 W) est traitée comme « non renseignée ».
- **Options regroupées** : l'essentiel (niveaux de charge, capteurs) en premier ; limites, réglages avancés de la régulation, ordre de priorité et circuits partagés dans des sections repliées.
- Le capteur au compteur est facultatif dans les options (inutile sur une batterie membre d'un groupe).

### Explications
- **Chaque réglage a son explication** sous le champ, à l'ajout comme dans « Configurer » (sections repliées comprises), en français et en anglais.
- README : nouvelle section **Réglages expliqués**, écran par écran, avec les valeurs par défaut et quand les changer.

### Circuit commun d'un groupe
- À la création d'un groupe, l'assistant demande si les batteries sont **sur le même circuit électrique**. Si oui : limite choisie dans une liste inspirée des « groupes de fusible » de l'intégration officielle Zendure-HA (600 ou 800 W en sortie avec 1 200 ou 2 400 W en charge, 1 200 à 5 000 W, calibres 10 / 16 / 20 A) ou saisie libre.
- La puissance est partagée entre les batteries selon la stratégie du groupe, sans jamais dépasser le circuit, en charge comme en décharge.
- Les circuits partagés A / B ont maintenant une **limite en charge** distincte de la limite en sortie (vide = même valeur ; les circuits déjà réglés ne changent pas).

## v1.3.2

### Nouveautés
- **Capteurs demandés dès l'ajout** : l'assistant demande le capteur de puissance au compteur (obligatoire, avec l'option « Inverser le signe ») et le capteur de production solaire (facultatif). Pour un groupe, ils sont réglés sur le groupe. Plus besoin de passer par « Configurer » ni par la carte avant de choisir un mode.
- **Groupe créé en même temps que les batteries** : dans « Ajouter les batteries trouvées », la case « Créer un groupe avec ces batteries » (cochée par défaut dès que deux batteries sont trouvées) crée les batteries et leur groupe en une seule fois.
- Carte : le capteur solaire n'est plus proposé dans l'éditeur, il vient de l'intégration. `solar_entity` reste accepté en YAML pour le remplacer.

## v1.3.1

### Nouveautés
- **Recherche automatique des batteries** : à l'ajout de l'intégration, les batteries Zendure du réseau local sont cherchées (mDNS, puis balayage du sous-réseau si besoin). On coche celles à ajouter : elles sont toutes créées d'un coup.
- L'assistant affiche **toujours un menu** : ajouter les batteries trouvées, ajouter une batterie par son adresse IP, créer un groupe (dès que deux batteries sont ajoutées). Avant, sans batterie déjà ajoutée, il ouvrait directement la saisie de l'IP.

### Corrections
- **SolarFlow 3000 / 4000 Mix AC+** : le pack intégré (packType 70) est reconnu, 8 kWh. Plus d'alerte « Capacité inconnue ». Sur une SolarFlow 800, ce même packType reste un AB1000S (0,96 kWh).
- Pack de type inconnu : la capacité est déduite du numéro de série du pack quand c'est possible (même règle que l'intégration Zendure officielle) ; l'alerte n'apparaît plus que si rien ne permet de la trouver.
- L'alerte de capacité affiche le nom lisible du modèle.
- Nom des appareils : le « + » du modèle s'écrit « Plus » (« SolarFlow 2400 AC Plus »). Une 2400 AC+ et une 2400 AC n'obtiennent plus les mêmes identifiants d'entités (plus de suffixe `_2`). Les identifiants déjà créés ne changent pas.

## v1.3.0

### Nouveautés
- **Groupe de batteries** : 2 à 4 batteries (modèles différents acceptés) sous un seul régulateur qui lit le compteur une fois et répartit la consigne. Stratégies `simultaneous`, `soc_balance` (par défaut) et `priority`. Jamais une batterie en charge pendant qu'une autre décharge ; limites de chaque batterie respectées ; batterie injoignable ou en défaut retirée de la répartition (état `degraded`, alerte Réparations) puis reprise à son retour.
- Nouveau mode **Pilotée par le groupe** (`group`) sur une batterie membre ; changer son mode la sort du pilotage (alerte), retirer une batterie ou supprimer le groupe lui rend son mode d'avant.
- **Limite de soutirage** (`import_limit`) et **SOC cible de charge** (`charge_target_soc`) : entités réglables à chaud, conservées au redémarrage, aussi dans la carte. Arrêt de la Charge réseau au SOC cible, reprise 3 points en dessous.
- **Capacité réelle** calculée d'après le type de chaque pack (AB3000, AB2000S, AB3000L, I2400) : `usable_capacity`, `available_energy`, `missing_energy`. Alerte et saisie manuelle si un pack est inconnu.
- **Limites de puissance** : options distinctes de charge et de décharge (reprennent l'ancienne « puissance max »), **limite du circuit** par batterie, **circuits partagés** dans un groupe, et limites annoncées par la batterie. Capteurs `max_charge_power` / `max_discharge_power`.
- Capteur **`regulation_state`** : ce que fait la régulation, avec des clés stables et traduites.
- Intégration et carte **entièrement bilingues** français / anglais (messages d'erreur et alertes compris) ; README en français et en anglais (`README.en.md`).
- Carte : vue Groupe (SOC global, une ligne par batterie, stratégie), bloc Charge réseau, batterie membre « Pilotée par le groupe », capacité réelle, état de la régulation traduit.

### Corrections
- La capacité affichée par la carte n'est plus déduite du nom du modèle (une 2400 AC+ à 5 packs affichait 8 kWh au lieu de 12,0 kWh).
- Charge réseau : au-dessus de la limite de soutirage, la correction se fait en une fois (retour sous la limite en environ 4 s au lieu de 7 s en simulation).
- Régulation : plus de recalcul en boucle quand le délai restant avant le prochain calcul est quasi nul.

### Changements visibles
- **L'attribut texte `statut` du sélecteur de mode est supprimé**, remplacé par le capteur **`regulation_state`** (clés stables, traduites à l'affichage). Une automatisation qui lisait `statut` doit lire `regulation_state` à la place :

| Ancien `statut` | Nouveau `regulation_state` |
|---|---|
| `arrêt` | `off` |
| `manuel` | `manual` |
| `démarrage`, `stable`, `charge`, `décharge`, `repos`, `affinage`, `ajustement en cours` | `regulating` (ou `grid_charging` en Charge réseau) |
| `batterie pleine` | `soc_max_reached` |
| `batterie vide` | `soc_min_reached` |
| `capteur indisponible → repos` | `sensor_unavailable` |
| `erreur : …` | `error` |
| — (nouveau) | `target_reached`, `import_limited`, `group`, `degraded` |

- L'option « Puissance max » est remplacée par « Puissance de charge maximale » et « Puissance de décharge maximale », qui reprennent automatiquement sa valeur.
- L'ajout d'une batterie passe par un menu « Ajouter une batterie / Créer un groupe de batteries » dès qu'au moins deux batteries sont disponibles.

### Interface
- Première **version d'interface (1)** pour les autres intégrations : voir la section « Interface pour les autres intégrations » du README. Toutes les clés sont en anglais. Aucun élément existant n'est renommé ni supprimé : les `entity_id` et `unique_id` de la v1.2.0 sont conservés (vérifié par test).

### Après la mise à jour
1. Mets à jour dans HACS, puis redémarre Home Assistant.
2. Si tu utilisais l'attribut `statut` dans une automatisation, passe au capteur `regulation_state` (tableau ci-dessus).
3. Si la carte ne change pas, vide le cache du navigateur ou de l'app.


## v1.2.0

- **Mode manuel dans la carte** : cases **Charge manuelle** / **Décharge manuelle** et saisie de la puissance en W (plus de curseur), bouton **Mettre au repos**
- **Affinage fin de la régulation** : un petit écart qui dure au compteur est corrigé même s'il est dans la zone morte, pour viser vraiment 0 W
- **Régulation plus stable** : la batterie n'est considérée comme « arrivée » à sa consigne qu'après une lecture faite après la commande, avec une tolérance serrée. En simulation, 4 commandes au lieu de 36 à consommation stable, et plus d'oscillation
- Carte : tuiles Maison et Réseau retirées (en double avec le schéma des flux), sauf si le schéma est désactivé
- Nom du modèle mis en forme (« solarFlow3000MixAC+ » → « SolarFlow 3000 Mix AC+ ») dans la carte et dans le nom de l'appareil

**Après la mise à jour** : appuie une fois sur **Réinitialiser l'apprentissage**, puis sur **Mesurer la réponse de la batterie**. Ce qui a été appris avec l'ancienne logique de régulation pourrait fausser le démarrage.

## v1.1.0

- **Réglage automatique de la régulation** : l'intégration apprend le rythme du compteur, son bruit, le délai et le temps de réponse de la batterie, et ajuste le gain, la zone morte, le délai entre deux calculs et le temps d'attente anti-oscillation
- Interrupteur **Réglage automatique de la régulation** (activé par défaut)
- Boutons **Mesurer la réponse de la batterie** (échelon de 300 W pendant environ 12 s) et **Réinitialiser l'apprentissage**
- Capteurs de diagnostic : rythme du compteur, bruit, délai de réaction, temps de réponse, gain, zone morte appliquée, nombre de mesures
- Les valeurs apprises sont conservées après un redémarrage

## v1.0.1

- **Charge intelligente** stocke désormais uniquement le surplus solaire (avant, elle chargeait aussi sur le réseau)
- **Stocker le solaire** charge toute la production solaire grâce au nouveau réglage « Capteur de production solaire »
- Nouveau mode **Charge réseau** pour charger sur le réseau sans dépasser une puissance maximale au compteur
- **Régulation beaucoup plus réactive** : recalcul à chaque mesure du compteur, lecture rapide de la batterie pendant la régulation, protection contre les dépassements et les oscillations
- Niveaux de charge **minimum / maximum** réglables dans **Configurer** ; les entités SOC apparaissent maintenant dans les contrôles de l'appareil
- Carte : cases **Minimum** et **Maximum** pour régler les niveaux de charge de la batterie
- Carte : affiche automatiquement le capteur solaire de l'intégration ; valeurs compactes dans les cercles des flux pour qu'elles ne débordent plus ; mise en page adaptée aux cartes étroites

## v1.0.0 — première version

- Pilotage 100 % local de la batterie Zendure SolarFlow via l'API zenSDK : pas de cloud, pas de MQTT
- Ajout de la batterie depuis l'interface, avec détection automatique sur le réseau (mDNS)
- Capteurs : niveau, puissances, autonomie, températures, détail par pack, compteurs d'énergie (kWh)
- Réglages : consigne de puissance, limites de charge/sortie, SOC min/max, mode AC, mode hors-réseau
- 6 modes de fonctionnement : Arrêt, Puissance manuelle, Couplage intelligent, Décharge intelligente, Charge intelligente, Stocker le solaire
- Régulation basée sur le capteur de puissance réseau de ton choix (Shelly Pro 3EM, P1…)
- Carte Lovelace incluse et chargée automatiquement : batterie animée, courbe 24 h, flux d'énergie, pilotage
- Traductions en français et en anglais
