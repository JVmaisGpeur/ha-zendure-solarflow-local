# Zendure SolarFlow Local

🇫🇷 Français · [🇬🇧 English](README.en.md)

Intégration Home Assistant pour piloter des batteries **Zendure SolarFlow** **100 % en local**, via l'API HTTP zenSDK de la batterie : pas de cloud, pas de MQTT, pas de YAML. Une batterie seule ou un **groupe de 2 à 4 batteries** qui travaillent ensemble.

Modèles compatibles avec l'API zenSDK : SolarFlow 800 / 800 Plus / 800 Pro (2), 1600 AC+, 2400 AC / AC+ / Pro, 3000 Mix AC+, 4000 Mix AC+ / Pro.
Ne fonctionne **pas** avec : Hyper 2000, Hub 1200/2000, AIO 2400, Ace 1500 (pas d'API locale).

## Prérequis

1. Une IP fixe pour chaque batterie (réservation DHCP sur la box), conseillé.
2. **Activer l'API locale** dans l'app Zendure : réglages de l'appareil → API locale / **HEMS**. Elle est désactivée par défaut depuis la norme EN 18031.
3. Test rapide depuis un navigateur : `http://IP_DE_LA_BATTERIE/properties/report` doit renvoyer du JSON.

> ⚠️ **Une batterie, un seul pilote.** Si une autre intégration pilote déjà la batterie (par exemple le « Zendure Manager » de Zendure-HA, ou un mode compteur intelligent dans l'app Zendure), les deux se contredisent. Mets l'autre pilote sur `off` pour les batteries gérées ici.

## Installation (HACS)

1. HACS → ⋮ → **Dépôts personnalisés** → `https://github.com/JVmaisGpeur/ha-zendure-solarflow-local`, catégorie **Intégration**.
2. Installer **Zendure SolarFlow Local**, puis redémarrer Home Assistant.
3. **Paramètres → Appareils et services → Ajouter une intégration** → *Zendure SolarFlow Local*. L'intégration cherche les batteries sur le réseau (quelques secondes), puis propose :
   - **Ajouter les batteries trouvées** : coche-les, elles sont toutes ajoutées d'un coup. Avec deux batteries ou plus, la case **Créer un groupe** (cochée par défaut) crée aussi leur groupe ;
   - **Ajouter une batterie par son adresse IP**, si elle n'a pas été trouvée ;
   - **Créer un groupe de batteries**, dès que deux batteries sont ajoutées.

   L'assistant demande ensuite le **capteur de puissance au compteur** (obligatoire : positif quand la maison soutire, négatif quand elle injecte) et, en facultatif, le **capteur de production solaire**. Si le **tableau de bord Énergie** de Home Assistant est configuré, ces deux champs sont déjà remplis avec ses capteurs : il suffit de valider. La carte n'a plus rien à demander.

   Le reste vient de la batterie : niveaux de charge, limites de puissance réglées dans l'app Zendure, capacité calculée d'après les packs. Dans **Configurer**, seul l'essentiel est affiché ; les réglages fins sont dans des sections repliées.

Installation manuelle : copier `custom_components/zendure_local` dans `config/custom_components/` puis redémarrer.

L'interface (entités, options, alertes, carte) est en **français** et en **anglais**, selon la langue de Home Assistant.

**Suppression** : quand vous supprimez une batterie ou un groupe de Home Assistant, ses entités, ses mesures enregistrées et ses messages dans Réparations sont effacés aussi ; les batteries d'un groupe retrouvent leur mode d'avant. Retirez ensuite la carte de vos tableaux de bord.

## Réglages expliqués

La plupart des réglages ont une valeur par défaut qui convient. Chaque champ a aussi une explication courte, affichée sous le champ dans Home Assistant.

### À l'ajout

| Écran | Réglage | À quoi ça sert |
|---|---|---|
| Batteries trouvées | **Batteries** | Les batteries trouvées sur ton réseau. Décoche celles à ne pas gérer. |
| | **Créer un groupe** | Réunit les batteries sous un seul mode, avec la charge et la décharge réparties entre elles. **Indispensable si elles sont sur le même compteur**, sinon elles se contredisent. |
| Adresse IP | **Adresse IP** | Seulement si la batterie n'a pas été trouvée. Réserve-lui une IP fixe dans ta box. |
| Circuit électrique | **Chacune sur son propre circuit / Toutes sur le même circuit** | Groupe uniquement. Si les batteries partagent un disjoncteur, leur puissance totale est limitée pour ne jamais le dépasser. |
| Circuit commun | **Limite du circuit** | Choisis le calibre du disjoncteur (16 A ≈ 3 600 W). Les valeurs « en sortie / en charge » sont les limites de prise de certains pays. Les champs en W servent si ta valeur n'est pas dans la liste. |
| Capteurs | **Capteur de puissance au compteur** | Ce qui entre dans la maison depuis le réseau (positif) ou en sort (négatif), par exemple la phase du Shelly Pro 3EM sur l'arrivée. La régulation essaie de le ramener à 0. Pré-rempli depuis le tableau de bord Énergie. |
| | **Inverser le signe** | Seulement si ton capteur est positif quand la maison **renvoie** du courant. |
| | **Capteur de production solaire** | Facultatif. Sert au mode « Stocker le solaire » et à la carte. |

### Configurer (batterie ou groupe)

**En haut, l'essentiel :**

| Réglage | À quoi ça sert |
|---|---|
| **Niveau de charge minimum / maximum** | Batterie seule. La batterie ne descend jamais sous le minimum et ne monte jamais au-dessus du maximum. Écrit dans la batterie, comme dans l'app Zendure. |
| **Batteries du groupe** | Groupe seul. Retirer une batterie lui rend son mode d'avant. |
| **Capteurs** | Les mêmes qu'à l'ajout. Inutiles sur une batterie membre d'un groupe : c'est le groupe qui régule. |
| **Capteur de la phase de raccordement** | Batterie, triphasé seulement, facultatif. La puissance de la phase où la batterie est branchée : l'écrêtage compare alors cette phase à la puissance maximale. Voir [Écrêtage](#écrêtage-puissance-maximale-au-compteur). |

**Section « Limites de puissance et capacité »** (batterie). Laisser vide = suivre la batterie.

| Réglage | Vide = | Quand le remplir |
|---|---|---|
| **Puissance de charge maximale** | limite de l'app Zendure | pour charger moins fort |
| **Puissance de décharge maximale** | limite de sortie de l'app Zendure | pour fournir moins à la maison |
| **Limite du circuit** | aucune | batterie seule sur un petit disjoncteur (10 A ≈ 2 300 W) |
| **Capacité** | calculée d'après les packs | capacité affichée fausse ou alerte « Capacité inconnue » |

**Section « Réglages avancés de la régulation »** : les valeurs par défaut conviennent presque toujours.

| Réglage | Défaut | Effet |
|---|---|---|
| **Cible au compteur** | 0 W | Valeur visée au compteur. 20 W par exemple garde une petite marge pour ne jamais injecter. |
| **Limite de soutirage** | 6 000 W | En « Charge réseau », puissance maximale prise au réseau, maison comprise. Garde **au moins 10 %** de marge sur ton abonnement. |
| **Zone morte** | 25 W | Écart toléré avant de corriger. Plus grand = moins de corrections. |
| **Délai minimum entre deux calculs** | 1 s | Adapté automatiquement par l'auto-réglage. |
| **Lecture pendant la régulation** | 2 s | Fréquence de lecture de la batterie quand elle régule. |
| **Intervalle de lecture** | 10 s | Fréquence de lecture au repos. |
| **Écrire en RAM** | oui | Évite d'user la mémoire permanente de la batterie. À laisser coché. |

**Sections propres au groupe :**

| Réglage | À quoi ça sert |
|---|---|
| **Ordre de priorité** | Seulement avec la stratégie « Priorité » : la n°1 travaille seule tant qu'elle suffit, puis les suivantes prennent le relais. |
| **Circuits partagés A / B** | Quand **seulement certaines** batteries partagent un circuit (groupe de 3 ou 4). Pour chaque circuit : ses batteries, sa limite en sortie et sa limite en charge (vide = même valeur). |

### Dans la carte ou les entités (réglables à tout moment)

| Entité | À quoi ça sert |
|---|---|
| **Mode de fonctionnement** | Voir [Modes de fonctionnement](#modes-de-fonctionnement). Sur un groupe, un seul choix pour toutes les batteries. |
| **Stratégie** (groupe) | Répartition entre les batteries : **Équilibrage des SOC** (par défaut, les niveaux convergent), **Simultanée** (au prorata de la puissance de chacune), **Priorité** (dans l'ordre choisi). |
| **Consigne de puissance** | Mode manuel : + fournit à la maison, − charge. La régler passe en mode manuel. |
| **Limite de soutirage / SOC cible de charge** | Mode « Charge réseau ». Voir ci-dessous. |
| **Plafond de charge / de décharge, Puissance à ne pas couvrir** | Sans effet tant qu'on ne les règle pas. Limitent la consigne sans changer de mode. Voir [Pilotage externe](#pilotage-externe). Dans la carte, ils n'apparaissent que lorsqu'ils ont un effet. |
| **Puissance maximale au compteur / Réserve d'écrêtage** | 0 = désactivé (par défaut). Voir [Écrêtage](#écrêtage-puissance-maximale-au-compteur). Bloc « Compteur » de la carte. |
| **Une seule batterie à faible puissance** (groupe) | Désactivé par défaut. Voir [Groupe de batteries](#groupe-de-batteries). |

## Modes de fonctionnement

| Mode (clé) | Ce que fait la batterie |
|---|---|
| **Arrêt** (`off`) | Ne charge ni ne décharge (consigne 0) |
| **Puissance manuelle** (`manual`) | Suit la **Consigne de puissance** |
| **Couplage intelligent** (`smart`) | Stocke le surplus solaire au lieu de l'injecter, et fournit à la maison ce qui manque |
| **Décharge intelligente** (`smart_discharge`) | Fournit seulement ce qui manque à la maison, ne se charge jamais |
| **Charge intelligente** (`smart_charge`) | Stocke seulement le surplus solaire, ne se décharge jamais |
| **Stocker le solaire** (`solar`) | Charge toute la production solaire (capteur de production solaire requis ; sinon comme « Charge intelligente ») |
| **Charge réseau** (`grid_charge`) | Charge sur le réseau sans dépasser la **limite de soutirage**, jusqu'au **SOC cible de charge** |
| **Pilotée par le groupe** (`group`) | Batterie membre d'un groupe : c'est le groupe qui la commande |

Les modes automatiques ont besoin du **capteur de puissance au compteur** (demandé à l'ajout, modifiable dans Configurer), par exemple la phase A d'un Shelly Pro 3EM : **positif quand on soutire, négatif quand on injecte** (sinon cocher « Inverser le signe »).

L'intégration ne gère **aucun tarif** (heures pleines / creuses, Tempo…) : ce sont tes automatisations qui changent le mode.

### Charge réseau : limite de soutirage et SOC cible

- **Limite de soutirage** (`import_limit`, W) : la batterie charge aussi vite que possible sans que le compteur dépasse cette valeur. Réglable à chaud, depuis la carte ou une automatisation.
- **SOC cible de charge** (`charge_target_soc`, %) : la charge s'arrête à ce niveau et la batterie reste au repos, sans décharger. Elle ne reprend que si le SOC redescend de **3 points** sous la cible.

> ⚠️ La limite de soutirage n'est **pas une garantie stricte** : la régulation réagit à la mesure du compteur. Quand un gros appareil démarre, le soutirage peut dépasser la limite pendant 2 à 5 s avant correction (environ 4 s en simulation). Garde une marge d'**au moins 10 %** de ta puissance souscrite : `import_limit` = puissance souscrite − gros consommateurs prévus − marge.

Exemple : charge partielle à 80 % sans dépasser 6 kVA avec 10 % de marge.

```yaml
- action: number.set_value
  target: { entity_id: number.zendure_solarflow_2400_ac_limite_de_soutirage }
  data: { value: 5400 }
- action: number.set_value
  target: { entity_id: number.zendure_solarflow_2400_ac_soc_cible_de_charge }
  data: { value: 80 }
- action: select.select_option
  target: { entity_id: select.zendure_solarflow_2400_ac_mode_de_fonctionnement }
  data: { option: grid_charge }
```

> Les `entity_id` dépendent du nom de l'appareil : vérifie-les dans **Paramètres → Entités**.

## Écrêtage (puissance maximale au compteur)

Avec une **puissance maximale au compteur** (`peak_limit`, W, 0 = désactivé), les batteries fournissent tout ce qui dépasse, **quel que soit le mode** : arrêt, manuel, modes intelligents, stocker le solaire, charge réseau. La maison peut ainsi souscrire une puissance plus petite sans coupure.

- **Déclenchement** : dès que le soutirage dépasse la puissance maximale − 100 W, la consigne monte de l'excédent, dans la limite de la puissance de sortie et de l'énergie disponible. En charge réseau, la charge baisse d'abord, puis la batterie décharge si la maison seule dépasse encore.
- **Retour** : après 30 s sous la puissance maximale − 300 W, le mode reprend sa consigne normale.
- **Priorité** : l'écrêtage protège le compteur ; il passe avant le plafond de décharge et la puissance à ne pas couvrir. Les limites de la batterie (puissance, niveau minimum, circuit) restent respectées.
- **Charge réseau** : la limite de soutirage ne peut pas dépasser la puissance maximale ; une valeur plus haute y est ramenée, avec un message dans le journal. La charge vise un peu en dessous (− 150 W) pour ne pas déclencher l'écrêtage.
- **Réserve d'écrêtage** (`peak_reserve`, 0 à 30 %) : les modes automatiques ne déchargent pas sous le niveau minimum + la réserve ; seul l'écrêtage peut la vider, jusqu'au niveau minimum de la batterie. Exemple : minimum 5 %, réserve 8 % → la maison utilise la batterie jusqu'à 13 %, une pointe est encore couverte jusqu'à 5 %. L'attribut `peak_reserve_kwh` donne l'énergie réservée. `available_energy` ne change pas. Le mode manuel n'est pas concerné par la réserve.
- **Triphasé** : une batterie ne fournit que sur sa phase. Avec le **capteur de la phase de raccordement** (Configurer), l'écrêtage compare cette phase à la puissance maximale, qui vaut alors la limite d'une phase. Sans lui, il compare le total du compteur, et la carte prévient que les autres phases ne sont pas protégées. Dans un groupe, chaque batterie écrête sa propre phase.
- **Groupe** : le groupe répartit l'écrêtage selon sa stratégie ; une batterie membre suit le groupe.
- **Suivi** : l'état de la régulation passe à `peak_shaving` ; le compteur `peak_shaving_energy` (kWh, total croissant, attribut `this_month`) cumule l'énergie fournie par l'écrêtage.

> ⚠️ Comme la limite de soutirage, l'écrêtage réagit à la mesure du compteur : quelques secondes de dépassement restent possibles au démarrage d'un gros appareil. Le compteur tolère en général un court dépassement, mais garde de la marge.

## Groupe de batteries

Plusieurs batteries sur le même compteur ne doivent pas réguler chacune de leur côté : elles se contrediraient. Un **groupe** réunit 2 à 4 batteries déjà ajoutées sous **un seul régulateur**, qui lit le compteur une fois et répartit la consigne. Les modèles peuvent être différents (par exemple 2400 AC et 2400 AC+).

**Créer un groupe** : une fois les batteries ajoutées, Ajouter une intégration (ou « Ajouter une entrée » sur la page de l'intégration) → *Zendure SolarFlow Local* → **Créer un groupe de batteries** → nom + batteries. Les batteries passent en mode **« Pilotée par le groupe »**.

- Le groupe est un appareil à part, piloté exactement comme une batterie seule : mêmes modes, consigne, limite de soutirage, SOC cible.
- Chaque batterie garde son appareil, ses capteurs et ses compteurs d'énergie.
- Les réglages de régulation (capteur réseau, cible, zone morte, capteur solaire…) se font sur le groupe. Ceux d'une batterie membre sont conservés mais **ignorés** tant qu'elle est membre ; la carte l'indique.
- Changer le mode d'une batterie membre la **sort du pilotage** (alerte dans Réparations), sans défaire le groupe. Remettre « Pilotée par le groupe » la réintègre.
- Retirer une batterie du groupe (options du groupe) ou **supprimer le groupe** rend à chaque batterie son mode d'avant.

**Stratégie de répartition** (`strategy`) :

| Clé | Comportement |
|---|---|
| `simultaneous` (Simultanée) | Consigne répartie au prorata de la puissance max de chaque batterie |
| `soc_balance` (Équilibrage des SOC, par défaut) | La plus pleine décharge davantage, la plus vide charge davantage : les SOC convergent |
| `priority` (Priorité) | Ordre fixé dans les options : la première travaille seule jusqu'à sa limite (puissance ou SOC), puis la suivante prend le relais |

En « Simultanée », deux batteries de même puissance reçoivent la même part : la plus petite fait plus de cycles et s'use un peu plus vite. L'écart reste faible face aux milliers de cycles d'une batterie LFP ; « Équilibrage des SOC » répartit selon la capacité.

**Une seule batterie à faible puissance** (interrupteur du groupe, désactivé par défaut) : une batterie allumée consomme un peu même à très faible puissance. Une seule batterie travaille tant que chacune resterait sous 15 % de sa puissance maximale ; toutes à partir de 50 % de la puissance maximale d'une batterie (deux batteries de 2 400 W : une seule sous 720 W, les deux à partir de 1 200 W). Au moins 150 s entre deux changements, sauf si la puissance dépasse ce que la batterie seule peut faire. La batterie choisie est la plus pleine pour décharger, la plus vide pour charger (niveau en %) ; l'autre prend la place si elle arrive à sa limite, ou si l'écart de niveau dépasse 3 points. Sans effet avec la stratégie « Priorité » et pendant un écrêtage par phase. Le gain est faible (quelques watts évités pendant les heures de faible puissance).

**Sécurité du répartiteur**
- Jamais une batterie en charge pendant qu'une autre décharge.
- Chaque batterie reste dans ses limites (puissance, SOC min / max, SOC cible) ; ce qu'elle ne peut pas prendre est reporté sur les autres.
- Une batterie injoignable, en défaut ou sortie du pilotage quitte la répartition : le groupe continue avec les autres (état **Dégradé**, alerte dans Réparations) et la reprend à son retour.

<p align="center"><img src="docs/apercu-groupe.png" alt="Carte d'un groupe" width="450"></p>

## Limites de puissance et circuits

- **Puissance de charge / décharge maximale** : par défaut, celles réglées dans l'**app Zendure** (lues sur la batterie). Les options (section « Limites de puissance et capacité ») ne servent qu'à les réduire.
- **Limite du circuit** (W) : si la batterie est branchée sur un circuit limité (équivalent des « groupes de fusible » de Zendure-HA, par exemple 1200 W), elle ne le dépassera jamais.
- **Circuit commun d'un groupe** : à la création du groupe, l'assistant demande si les batteries sont sur le même circuit électrique. Si oui, on choisit la limite dans une liste (reprise des « groupes de fusible » de l'intégration officielle : 800 W en sortie / 1 200 W en charge, 1 200 W, 2 400 W, 3 600 W pour un disjoncteur 16 A…) ou on saisit ses valeurs. La puissance est alors partagée entre les batteries, selon la stratégie du groupe, pour que leur total ne dépasse jamais le circuit ; ce qu'une batterie ne peut pas prendre est reporté sur les autres.
- **Circuits partagés** (options du groupe, section repliée) : jusqu'à deux circuits A et B, chacun avec ses batteries, sa limite en sortie et sa limite en charge (vide = même valeur). Utile quand seulement certaines batteries partagent un circuit.
- Les limites annoncées par la batterie elle-même (puissance max, réduction en cas de chaleur) sont aussi respectées.

Les capteurs **Puissance de charge max** et **Puissance de décharge max** affichent la limite réellement appliquée.

## Capacité et énergie

La **capacité utile** est calculée d'après le type de chaque pack détecté :

| Pack | Capacité |
|---|---|
| AB3000 | 2,88 kWh |
| AB2000S | 1,92 kWh |
| AB3000L | 2,88 kWh |
| I2400 (intégré à la 2400 AC+) | 2,40 kWh |
| Pack intégré des 3000 / 4000 Mix AC+ (packType 70) | 8,0 kWh |

Un pack inconnu déclenche une alerte : saisis alors la capacité dans les options de la batterie. **Énergie disponible** = capacité × (SOC − SOC min) ; **Énergie manquante** = capacité × (SOC max − SOC).

## Carte Lovelace incluse

L'intégration installe et charge sa propre carte : **rien à ajouter dans les ressources ni dans HACS**.

![Aperçu de la carte](docs/apercu-carte.png)

Tableau de bord → **Modifier** → **Ajouter une carte** → **Zendure SolarFlow**, ou en YAML :

```yaml
type: custom:zendure-solarflow-card
device_id: ...                     # facultatif : batterie ou groupe (sinon le premier trouvé)
name: Ma batterie                  # facultatif
solar_entity: sensor.production_solaire_puissance   # facultatif : remplace le capteur solaire réglé dans l'intégration
consumers:                         # facultatif, 5 appareils max
  - sensor.refrigerateur_puissance
show_history: true
show_flow: true
```

Elle affiche la batterie animée (ou le SOC global d'un groupe), la courbe 24 h, la capacité, les flux d'énergie, l'état de la régulation et le pilotage : mode, stratégie (groupe), Charge réseau (limite de soutirage, SOC cible), niveaux de charge min / max, puissance manuelle. Pour un groupe, une ligne par batterie : SOC, niveaux de charge minimum et maximum (zones hachurées sur la barre), puissance, état.

## Régulation

- Recalcul à **chaque mesure du compteur** (environ 1 s avec un Shelly), batterie relue toutes les 2 s pendant la régulation.
- Après une commande, la régulation attend une mesure du compteur prise **une fois la batterie en place** : un même écart n'est jamais corrigé deux fois, même avec un compteur lent.
- À l'**arrêt de Home Assistant**, une batterie en mode automatique est mise au repos (0 W) et la régulation reprend au démarrage ; une consigne manuelle reste en place.
- Protection contre les dépassements et oscillations ; **affinage fin** des petits écarts qui durent.
- **Réglage automatique** (activé par défaut) : apprend le rythme du compteur, son bruit et le temps de réponse des batteries ; boutons **Mesurer la réponse de la batterie** et **Réinitialiser l'apprentissage**.

## Conventions de signe

| Grandeur | + | − |
|---|---|---|
| `battery_power` (capteur Puissance batterie) | charge | décharge |
| `power_setpoint` (Consigne de puissance) | décharge vers la maison | charge |
| Capteur réseau | soutirage | injection |

Ces conventions ne changeront pas (les harmoniser casserait les automatisations existantes).

## Interface pour les autres intégrations

Une batterie seule et un groupe exposent les mêmes entités de pilotage (**version d'interface 1**). Retrouve-les par le registre de Home Assistant (appareil + `translation_key`), jamais par leur `entity_id`.

| `translation_key` | Type | Unité / valeurs | Batterie | Groupe |
|---|---|---|---|---|
| `operating_mode` | select | `off`, `manual`, `smart`, `smart_discharge`, `smart_charge`, `solar`, `grid_charge` (+ `group` sur une batterie membre) | ✓ | ✓ |
| `power_setpoint` | number | W, + décharge, − charge | ✓ | ✓ (total réparti) |
| `import_limit` | number | W | ✓ | ✓ |
| `charge_target_soc` | number | % | ✓ | ✓ |
| `electric_level` | sensor | % | ✓ | ✓ (pondéré par la capacité) |
| `usable_capacity` | sensor | kWh | ✓ | ✓ |
| `available_energy` / `missing_energy` | sensor | kWh | ✓ | ✓ |
| `battery_power` | sensor | W, + charge, − décharge | ✓ | ✓ |
| `max_charge_power` / `max_discharge_power` | sensor | W | ✓ | ✓ |
| `regulation_state` | sensor (enum) | `off`, `manual`, `regulating`, `grid_charging`, `target_reached`, `import_limited`, `soc_max_reached`, `soc_min_reached`, `sensor_unavailable`, `error`, `charge_capped`, `discharge_capped`, `load_excluded`, `below_minimum`, `peak_shaving` (+ `group` sur un membre, `degraded` sur un groupe) | ✓ | ✓ |
| `external_control` | sensor (enum) | `active`, `inactive` ; attributs `controller`, `controlled_keys` | ✓ | ✓ |
| `charge_power_limit` / `discharge_power_limit` | number | W, valeur maximale = sans plafond | ✓ | ✓ (total) |
| `charge_power_min` / `discharge_power_min` | number | W, 0 = sans effet (v1.9.0) | ✓ | ✓ (total) |
| `excluded_power` | number | W, 0 = sans effet | ✓ | ✓ |
| `peak_limit` | number | W, 0 = écrêtage désactivé ; attribut `measured_on` (`phase` / `total`) | ✓ | ✓ |
| `peak_reserve` | number | % ; attribut `peak_reserve_kwh` | ✓ | ✓ |
| `peak_shaving_energy` | sensor | kWh, total croissant ; attribut `this_month` | ✓ | ✓ |
| `calibrating` | binary_sensor | attribut `batteries` sur un groupe | ✓ (si `socStatus`) | ✓ |
| `energy_charged_grid` / `energy_charged_solar` | sensor | kWh, total croissant ; attribut `last_24h` | ✓ | ✓ (somme) |
| `stored_energy_grid` / `stored_energy_solar` | sensor | kWh dans la batterie ; attribut `initial_share` (%) sur `stored_energy_grid` | ✓ | ✓ (somme) |
| `stored_solar_share` | sensor | % | ✓ | ✓ |
| `strategy` | select | `simultaneous`, `soc_balance`, `priority` | — | ✓ |
| `active_batteries` | sensor | nombre | — | ✓ |

Règles :
- Une valeur d'enum inconnue doit être traitée comme « non gérée ».
- Renommer ou supprimer un élément de ce tableau, changer une unité ou un signe impose une version majeure (2.0.0), annoncée une version à l'avance dans le CHANGELOG.
- Les capteurs de diagnostic, les options et les attributs ne font pas partie de l'interface.
- **Langue des clés** : les clés de cette interface sont en anglais, celles de l'intégration ha-tarifs-electricite restent en français (déjà publiées). C'est un choix volontaire, qui ne doit pas être « corrigé » sans version majeure.

Exemple d'usage : un pilote externe (une intégration ou une automatisation qui tient compte des tarifs et de la prévision solaire) programme une charge en heures creuses avec `import_limit`, `charge_target_soc` et `operating_mode` = `grid_charge`. L'intégration applique simplement la dernière commande reçue, d'où qu'elle vienne.


### Pilotage externe

Les commandes ci-dessous se règlent à la main, par une automatisation ou par n'importe quel pilote externe. **Tant que personne ne les règle, elles sont sans effet.** Leur valeur reste dans Home Assistant et n'est **jamais écrite dans la mémoire de la batterie** : seules les consignes qui en découlent sont envoyées, en RAM, comme d'habitude. Elles se règlent avec le service standard `number.set_value` et sont prises en compte au cycle de régulation suivant.

| Commande (`translation_key`) | Plage | Sans effet | Effet |
|---|---|---|---|
| **Plafond de charge** (`charge_power_limit`) | 0 W à la charge maximale | la charge maximale | La batterie ne charge jamais au-delà, solaire ou réseau. 0 W = aucune charge. |
| **Plafond de décharge** (`discharge_power_limit`) | 0 W à la décharge maximale | la décharge maximale | La batterie ne fournit jamais plus à la maison. 0 W = aucune décharge. |
| **Charge minimale** (`charge_power_min`, v1.9.0) | 0 W à la charge maximale | 0 W | Dans les modes automatiques, un surplus sous cette puissance n'est pas stocké : la batterie reste au repos. |
| **Décharge minimale** (`discharge_power_min`, v1.9.0) | 0 W à la décharge maximale | 0 W | Dans les modes automatiques, un besoin sous cette puissance est laissé au réseau. |
| **Puissance à ne pas couvrir** (`excluded_power`) | 0 à 10 000 W | 0 W | En décharge seulement : la batterie ne fournit jamais plus que la consommation de la maison moins cette puissance (ex. chauffe-eau en marche). |

- **Où** : sur chaque groupe et chaque batterie hors groupe. Sur un groupe, le plafond vaut pour le total, réparti selon la stratégie. Sur une batterie membre, la valeur est gardée mais ignorée.
- **Modes concernés** : tous ceux où la régulation commande une puissance, y compris le mode manuel. La consigne finale est le minimum des limites de l'app Zendure, des options, du circuit et du plafond ; en Charge réseau, la limite de soutirage s'applique en plus.
- **Consommation de la maison** = soutirage au compteur + décharge de la batterie + production solaire. Sans capteur solaire, la production compte pour 0 : la batterie couvre alors un peu moins, jamais plus. Une petite marge (la moitié de la zone morte, 50 W au plus) évite qu'un pic de bruit du compteur fasse couvrir les appareils exclus.
- **Moins de bascules** (v1.10.0, toujours actif dans les modes automatiques) : chaque passage entre charge, repos et décharge peut faire claquer le relais de la batterie. Au repos, ou pour changer de sens, il faut plus de 50 W à prendre ou à fournir ; une batterie en marche suit ensuite même un petit besoin. Avant de charger, l'intégration attend 2 s de surplus, ou 60 s si elle a déjà attendu il y a moins de 5 minutes. La décharge part toujours tout de suite. Ces règles et ces valeurs sont celles de l'intégration officielle Zendure-HA. « Stocker le solaire » n'attend pas ; la charge réseau, la consigne manuelle et l'écrêtage ne sont pas concernés.
- **Puissances minimales** (v1.9.0) : utiles pour ne pas faire travailler l'onduleur à très faible puissance, où son rendement est mauvais. La batterie repart 50 W au-dessus du minimum (10 % si c'est plus) et s'arrête après 10 s sous le minimum : pas de va-et-vient. Ni la charge réseau, ni la consigne manuelle, ni l'écrêtage ne sont concernés ; un plafond plus bas que le minimum passe avant.
- **État de la régulation** : `charge_capped`, `discharge_capped`, `below_minimum` ou `load_excluded` quand l'une de ces commandes limite la consigne.
- **Persistance** : une valeur réglée à la main est gardée au redémarrage. Une valeur posée par un pilote qui déclare cette clé (voir ci-dessous) revient à « sans effet » quand sa déclaration expire ou est retirée, même si cela arrive pendant un arrêt de Home Assistant : une batterie ne reste jamais bloquée par un pilote disparu. L'attribut `set_by` indique le pilote.

#### Déclarer un pilotage externe : `zendure_local.set_external_control`

Un pilote externe indique qu'il commande la batterie (ou le groupe), et quels réglages. Le service **ne change rien au fonctionnement de la batterie** : il le déclare dans le capteur `external_control`.

| Champ | Rôle |
|---|---|
| `device_id` | Batterie ou groupe concerné |
| `active` | `true` : prise de main ou renouvellement ; `false` : fin |
| `controller` | Nom du pilote (attribut `controller`) |
| `controlled_keys` | Clés commandées : `operating_mode`, `import_limit`, `charge_target_soc`, `min_soc`, `soc_set`, `charge_power_limit`, `discharge_power_limit`, `charge_power_min`, `discharge_power_min`, `excluded_power` |

Sans nouvel appel avec `active: true`, la déclaration **expire après 30 minutes**. Elle est conservée au redémarrage de Home Assistant tant qu'elle n'a pas expiré. À l'expiration ou au retrait, `charge_power_limit`, `discharge_power_limit`, `charge_power_min`, `discharge_power_min` et `excluded_power` posés par ce pilote reviennent à « sans effet » ; les autres clés gardent leur valeur.

```yaml
action: zendure_local.set_external_control
data:
  device_id: 0123456789abcdef
  active: true
  controller: Mon pilote
  controlled_keys: [discharge_power_limit, excluded_power]
```

#### Calibration du niveau de charge

- **Calibration en cours** (`calibrating`, capteur binaire) : suit la propriété `socStatus` de la batterie (1 = calibration en cours). Créé seulement si la batterie fournit `socStatus`. Sur un groupe : vrai si au moins une batterie calibre, avec leur liste dans l'attribut `batteries`.
- **Durée de calibration** (`calibration_time`, diagnostic, désactivé par défaut) : propriété `batCalTime`, en minutes, **lue seulement** (Zendure déconseille de la modifier).
- L'intégration ne touche pas à une calibration : l'appareil la mène seul. Selon le support Zendure, elle a lieu après environ 30 jours sans charge complète ; pour qu'elle aboutisse, laisser la batterie sous tension, sa limite de charge à 100 %, et ne pas bloquer sa puissance à 0 W.
- Une calibration qui dure plus de **72 h** déclenche une alerte dans **Réparations**, avec les informations à donner au support Zendure.

#### Provenance de l'énergie de charge (v1.7.0)

Chaque kWh qui entre dans la batterie est attribué au réseau ou au solaire, à chaque lecture de la batterie. L'intégration ne fait que compter : aucune consigne ne change, aucune requête ni écriture n'est ajoutée.

- **Règle** : réseau = min(entrée AC de la batterie, soutirage au compteur) ; solaire = le reste. Le solaire sert d'abord la maison : une charge de 1 500 W avec 400 W de soutirage compte 400 W réseau et 1 100 W solaire. Les entrées PV en courant continu (modèles qui en ont) sont toujours solaires. Sans capteur de compteur, toute la charge AC est comptée réseau.
- **Énergies chargées** (`energy_charged_grid`, `energy_charged_solar`) : côté prise, en kWh, total croissant, acceptées par le tableau Énergie. Réseau + solaire = `energy_grid_input` + PV en continu. Attribut `last_24h` : les kWh des 24 dernières heures.
- **Stocks** (`stored_energy_grid`, `stored_energy_solar`, `stored_solar_share`) : l'énergie dans la batterie selon son origine, après les pertes de charge. Leur somme suit le niveau × la capacité utile (et non `available_energy`) : changer le SOC min ne les fait pas bouger. En décharge, les deux baissent dans la même proportion.
- **Stock de départ** : l'énergie déjà présente à l'installation, ou apportée par un module ajouté plus tard, est d'origine inconnue et comptée moitié réseau, moitié solaire. L'attribut `initial_share` (%) de `stored_energy_grid` dit quelle part de ce stock en vient encore.
- **Groupe** : le soutirage du groupe est partagé entre ses batteries au prorata de leur puissance de charge ; les valeurs du groupe sont la somme de ses batteries.
- **Usage par un pilote** : multiplier l'énergie réseau chargée par le prix du moment donne le coût de la charge ; faire suivre ce coût aux variations de `stored_energy_grid` donne un prix moyen du kWh stocké. Tout prix et toute décision restent chez le pilote. Pas de temps conseillé : le fil de l'eau ou les statistiques à 5 minutes (les statistiques horaires mélangent heures pleines et creuses quand les heures creuses commencent à la demi-heure).
- **Chauffage des modules** (v1.8.0) : quand la batterie chauffe ses modules (`heatState`), l'énergie prise n'est comptée ni comme énergie chargée ni dans les stocks ; elle reste dans l'énergie prise au réseau (`energy_grid_input`).
- Les valeurs sont gardées au redémarrage de Home Assistant.

**Détection par un pilote** : par la présence des entités (appareil + `translation_key`), pas par le numéro de version. Les clés `charge_power_limit`, `discharge_power_limit`, `excluded_power`, `calibrating`, `calibration_time`, `energy_charged_grid`, `energy_charged_solar`, `stored_energy_grid`, `stored_energy_solar` et `stored_solar_share` ne changeront plus. Les clés `peak_limit`, `peak_reserve`, `peak_shaving_energy` et l'état `peak_shaving` (v1.8.0) sont absentes avant la 1.8.0, les clés `charge_power_min`, `discharge_power_min` et l'état `below_minimum` avant la 1.9.0 : un pilote doit s'en passer si elles manquent. Il les règle par `number.set_value`, comme `import_limit`.

## Fonctionnement technique

- Lecture : `GET http://IP/properties/report` ; écriture : `POST http://IP/properties/write`.
- Décharge : `acMode: 2` + `outputLimit` ; charge : `acMode: 1` + `inputLimit` ; commandes fréquentes écrites en RAM (`smartMode: 1`).
- `socSet` / `minSoc` en dixièmes de % ; températures en dixièmes de kelvin.
- Découverte automatique via mDNS `_zendure._tcp`.

## Tests

`tests/` contient les tests du répartiteur, des traductions, du contrat d'interface et des scénarios de régulation (batterie seule, charge réseau, groupe sur 30 minutes, stratégies, batterie débranchée, membres), joués avec le vrai code en temps simulé :

```bash
python3 tests/run_all.py
```

## Licence

MIT © JVmaisGpeur
