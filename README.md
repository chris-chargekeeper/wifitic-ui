# Ma conso : ce que coûte chaque appareil, avec un Linky et un WifiTIC

![Accueil, avec les données fictives de la démo](docs/accueil.jpg)

Lit un compteur Linky avec un WifiTIC, repère les démarrages et les arrêts phase par phase, puis classe les postes par coût et explique ce qui fait varier la consommation.

Projet indépendant, sans lien avec Enedis, TotalEnergies ni le fabricant du WifiTIC. Python 3.9 ou plus, sans dépendance (sauf `paho-mqtt` pour `recevoir`). Pour l'essayer sans matériel : `python3 demo.py`.

Deux installations possibles :

- **Chez toi** : une machine allumée en permanence interroge le WifiTIC (`servir` fait tout : lecture, analyse et interface).
- **Sur un serveur** (DigitalOcean, Scaleway, OVHcloud) : un seul collage à la création, puis HTTPS et mot de passe automatiques. Rien à laisser allumé chez toi, à part la box et le module. Voir [Installer sur un serveur](droplet/LISEZMOI.md).

## Premier essai, sur le réseau de la maison

Sur un Mac, double-clique sur **Ma conso.command**. Sinon :

```bash
python3 conso.py servir --ouvrir
```

Clique ensuite sur le voyant en haut de la page : un guide pas à pas connecte le WifiTIC au Wi-Fi, le cherche sur le réseau, teste la liaison et lance l'enregistrement. L'adresse et l'identifiant du boîtier sont écrits dans `config.json`, jamais dans la base ni dans les sauvegardes.

Pour un démarrage automatique sur Mac, ajoute **Ma conso.command** dans Réglages Système > Général > Ouverture. Si la recherche échoue, autorise Terminal ou Python dans Confidentialité et sécurité > Réseau local.

## Utilisation

| Commande | Effet |
|---|---|
| `python3 conso.py analyser` | Classe les postes par coût, explique les variations et liste les points à vérifier |
| `python3 conso.py nommer G1 "Forage"` | Nomme un groupe, reconnu ensuite automatiquement |
| `python3 conso.py servir` | Lit le WifiTIC et ouvre l'interface web sur http://127.0.0.1:8080 |
| `python3 conso.py collecter` | Lit le WifiTIC sans interface |
| `python3 conso.py verifier` | Teste la liaison et chaque capteur |
| `python3 demo.py` | Même interface avec une maison fictive à quatre tableaux, sans matériel, sur http://127.0.0.1:8791 |
| `python3 demo.py --solaire --port 8793` | La même avec panneaux et batterie |
| `python3 demo.py --injection --port 8795` | Des panneaux sans aucun capteur : le Linky compte seul le surplus |
| `python3 demo.py --tempo --port 8794` | Un forfait Tempo, couleur du jour lue sur le Linky |
| `python3 conso.py importer-releves f1 f2` | Importe l'historique du fournisseur ou d'Enedis |
| `python3 conso.py rattraper` | Comble les interruptions tout de suite (sinon fait en arrière-plan) |
| `python3 conso.py importer-zaptec f.csv --debut "Col A" --fin "Col B" --kwh "Col C"` | Importe les charges ; indique les noms de colonnes du fichier |

Les numéros G1, G2... peuvent changer d'une analyse à l'autre : nomme un groupe juste après `analyser`.

## Connecter le WifiTIC au Wi-Fi

D'après la notice du fabricant (révision 1.2 du 24/03/2025). Le module ne capte que le **2,4 GHz**.

1. Au premier démarrage, le voyant clignote en rouge et le module crée un Wi-Fi `wifiTIC_XXXXXX`.
2. Connecte un téléphone ou un ordinateur à ce Wi-Fi, et reste dessus même s'il annonce « pas d'accès Internet ». Sur un téléphone, coupe la 4G/5G : sinon la page du module ne s'affiche pas.
3. Ouvre `http://192.168.123.1` (ou `http://192.168.1.1` si son logiciel est antérieur à la version 1.5.0).
4. Configuration > Réseau (les anciens modules affichent directement la liste des Wi-Fi) : choisis le réseau 2,4 GHz, saisis sa clé, puis Appliquer.
5. Rouge fixe : connecté au Wi-Fi. Vert fixe : le compteur est lu. Vert clignotant : pas de données du compteur.
6. Cherche l'adresse du module dans la box ou la borne Wi-Fi, réserve-la, et mets-la dans `hote`.

Pour le relier au Linky, le guide de l'interface donne le schéma et les étapes : les deux fils TIC vont sur **I1 et I2**, dans n'importe quel sens, jamais sur A, C1 ou C2. Une borne n'accepte qu'un fil : si un appareil y est déjà branché, le WifiTIC se relie en parallèle sur les bornes TIC de cet appareil ([fiche SéQuélec n° 17](https://enedis.fr/media/3005/download), [note Enedis](https://enedis.fr/media/2035/download)).

Pour recommencer : appuie entre 5 et 10 secondes sur le bouton. L'historique est conservé.

## Coûts, tableaux et météo

Tout se règle dans `config.json` :

```json
"prix": {"hp": 0.21, "hc": 0.16, "heures_creuses": ["22:00-06:00"]},
"meteo": {"latitude": 48.9, "longitude": 2.4},
"tableaux": [
  {"nom": "PAC chauffage", "hote": "192.168.1.51"},
  {"nom": "Piscine", "hote": "192.168.1.52", "phases": [1, 2, 3]}
]
```

- **`prix`** : un nombre pour un prix unique, ou la forme ci-dessus avec les valeurs de ton contrat. L'abonnement n'est pas compté. Le plus simple est de le régler dans la page, qui connaît tous les forfaits.
- **`tableaux`** : les capteurs, sur un tableau, un disjoncteur ou une prise. Voir « Brancher d'autres appareils de mesure ». Mets « PAC » dans le nom du tableau de la pompe à chaleur : c'est ce qui active la recherche de la résistance d'appoint.
- **`meteo`** : facultatif, se choisit plutôt dans Réglages. Envoie la position, arrondie à environ 10 km, à Open-Meteo. Chaque jour et chaque mois affichent alors leur température, une phrase dit ce que le froid ou la chaleur explique, et le programme dit si la météo peut expliquer une hausse.

## Brancher d'autres appareils de mesure

Le Linky seul suffit dans la plupart des cas. Le reste est facultatif et se mélange librement : chaque modèle a son connecteur dans `connecteurs.py`.

**Capteurs** : ajoute-les depuis la page, Réglages > Capteurs > « Ajouter un capteur ». Le guide donne les valeurs à recopier, attend la première mesure, et rien n'est à relancer. Il couvre Shelly, Tasmota, Zigbee, Home Assistant et les appareils qui parlent JSON ; les autres cas se règlent à la main dans `tableaux` :

| `type` | Appareils | Lecture sur place (`hote`) | MQTT (`sujet`) |
|---|---|---|---|
| `shelly` (par défaut) | Shelly Gen2 et suivants : compteurs triphasés, pinces, prises et modules qui mesurent | oui | oui |
| `shelly1` | Shelly de première génération : Plug S, 1PM, 2.5, EM, 3EM. Leur MQTT n'est pas chiffré : avec un serveur, passe par Home Assistant | oui | non |
| `tasmota` | prises et modules sous Tasmota | oui | oui |
| `zigbee2mqtt` | prises et modules Zigbee, par Zigbee2MQTT | non | oui |
| `homeassistant` | toute prise que [Home Assistant](https://www.home-assistant.io) sait lire, par une automatisation que la page prépare | non | oui |
| `json` | tout appareil qui publie ses mesures en JSON | non | oui |

```json
"tableaux": [
  {"nom": "PAC chauffage", "sujet": "tableaux/pac", "phases": [1, 2, 3]},
  {"nom": "Lave-linge", "sujet": "tableaux/lave-linge", "phase": 2},
  {"nom": "Clim", "sujet": "tableaux/pinces", "phase": 3, "voie": 2},
  {"nom": "Ballon", "type": "json", "sujet": "tableaux/ballon", "phase": 1, "champs": {"w": "mesure.puissance", "kwh": "total"}}
]
```

- **`phase`** : obligatoire pour un appareil monophasé, c'est sa phase sur le Linky (1 si la maison est en monophasé). En triphasé, `phases` relie les voies A, B et C à celles du Linky.
- **`voie`** : le circuit mesuré, quand un même boîtier en a plusieurs. La première est 1.
- **`champs`** : pour `json`, où lire `w`, `va`, `u`, `i` et `kwh`. Un point entre dans un objet.
- **`origine`**, **`energie`** : le nom de la prise dans Zigbee2MQTT, ou ses entités dans Home Assistant. La page s'en sert pour préparer les réglages à copier.
- **Relais à la maison** : si Zigbee2MQTT ou Home Assistant utilise déjà Mosquitto, la page donne le fichier qui le relie à ton serveur en chiffré. Seules les prises ajoutées sont transmises.
- **MQTT** : le serveur n'accepte que les sujets qui commencent par `tableaux/`. Shelly : ce sujet en préfixe, et l'envoi des changements d'état activé. Tasmota : FullTopic `tableaux/%topic%/%prefix%/` et un envoi au moins chaque minute (`TelePeriod 60`). Tasmota ne chiffre pas ses envois sur la plupart des prises : ne l'utilise pas à travers Internet.
- Ne mesure pas deux fois la même chose : une prise derrière un tableau déjà mesuré serait déduite deux fois de la maison.
- Débrancher un capteur interrompt la reconnaissance des appareils du reste de la maison tant qu'il figure dans la période analysée.

**Boîtier branché sur le Linky**, avec `recevoir` seulement : `"mqtt": {"type": "…"}`.

| `type` | Boîtier | Ce que le programme écoute |
|---|---|---|
| `wifitic` (par défaut) | WifiTIC | `sujet`/teleinfo |
| `tasmota-teleinfo` | firmware Tasmota Teleinfo, données « Consommation & Production » | `sujet`/tele/SENSOR |
| `zlinky` | ZLinky TIC, par Zigbee2MQTT | `sujet` |

Si le Linky triphasé est en mode standard, ajoute `"mode": "standard"` pour `tasmota-teleinfo` : sans cela, ses phases sont traitées comme approchées. L'assistant et le rattrapage des coupures restent propres au WifiTIC.

Seul le WifiTIC a été essayé en vrai. Les autres suivent la documentation des fabricants et n'ont été testés qu'avec des réponses simulées. La liaison avec Home Assistant a été essayée avec un vrai Home Assistant 2026.12 et deux relais Mosquitto, mais avec une prise simulée.

## Panneaux solaires et batterie

Sans rien ajouter, le Linky d'un producteur compte déjà ce qui part au réseau : le surplus et sa vente apparaissent tout seuls. Il ne voit pas ce que tu utilises directement sous tes panneaux.

Pour connaître aussi cette part, un capteur Shelly Pro 3EM peut mesurer ce qui produit. Ajoute `genre` à son entrée dans `tableaux` :

```json
{"nom": "Réseau", "hote": "192.168.1.60", "genre": "reseau"},
{"nom": "Panneaux", "hote": "192.168.1.61", "genre": "production"},
{"nom": "Batterie", "hote": "192.168.1.62", "genre": "batterie", "inverse": true}
```

- Convention : positif quand l'énergie entre dans la maison (achat, production, décharge). `inverse` retourne une pince posée dans l'autre sens.
- Le capteur `reseau` est facultatif si le Linky compte l'injection. Sans l'un ni l'autre, rien n'est inventé.
- Testé seulement avec des données simulées.

## L'interface

- **Accueil** : ce que coûte un mois, les appareils les plus gourmands, où agir et combien d'euros sont en jeu.
- **Appareils** : chaque appareil reconnu, avec son picto (choisi d'après son nom), ses horaires, ses dernières utilisations, et le détail d'une journée.
- **En marche maintenant**, sur l'accueil : les gros appareils qui tournent, depuis quand et à quelle puissance. Si l'application se trompe, « Ce n'est pas lui », dans la fiche de l'appareil, corrige cette utilisation, sur le moment ou après coup : son coût change d'appareil, les suivantes en tiennent compte, et la correction s'annule d'un geste. Deux appareils trop proches s'affichent « l'un ou l'autre ? » au lieu d'être tranchés au hasard.
- **Un appareil, une seule fiche.** Une pompe à chaleur triphasée qui change de puissance en marche compte pour une seule utilisation. Et si un appareil apparaît quand même en double, « C'est le même appareil que… » réunit les deux fiches ; « Séparer » les rend comme avant. Au même endroit, un bouton lance l'identification pour vérifier que c'est bien lui.
- **Une seule fiche, le même geste partout** : toucher un appareil, un tableau, une pièce ou un poste ouvre sa fiche, depuis l'accueil, Appareils, la journée ou Maison. On y voit ce qu'il a fait, ce qu'il coûte, où il est rangé, et on le corrige sans perdre sa place
- **Détail d'un appareil** : heure de début et de fin à la seconde affichée (le Linky envoie une mesure toutes les quelques secondes), durée, consommation, coût, et la courbe de chaque utilisation par phase. Quand un autre appareil tourne sur la même phase, la courbe les mélange en partie.
- **Diagnostic.** Une page rassemble où agir pour baisser la facture, du plus gros montant au plus petit. La chasse à la consommation permanente te guide : tu coupes un disjoncteur deux minutes, tu le rallumes, et l'index du Linky dit ce que ce circuit coûte par an, à 70 W près. Remesure après avoir débranché, et le gain s'affiche.
- **Tes économies, prouvées.** Dans Diagnostic, note un changement (chauffage baissé, filtration raccourcie, appareil débranché) et sa date. L'application compare jusqu'à 28 jours avant et après, à température égale, et n'annonce un gain que s'il dépasse nettement les variations habituelles. Il faut au moins cinq journées complètes de chaque côté.
- **Est-ce normal ?** La consommation permanente, le chauffage et la piscine sont comparés à des valeurs publiées, rapportées à ta surface et au volume du bassin, avec leur source. Un forage se compare à ses propres habitudes.
- **Données de référence.** Elles sont listées en bas de Diagnostic avec leur lien : [Panel usages électrodomestiques](https://librairie.ademe.fr/changement-climatique/4473-panel-usages-electrodomestiques.html) (ADEME, RTE, Enertech) et [Performances de 100 pompes à chaleur](https://librairie.ademe.fr/batiment/8617-mesure-des-performances-de-100-pac-air-eau-et-eau-eau-installees-en-maisons-individuelles.html) (ADEME) pour les études publiques, Selectra et ENGIE pour les chiffres repris ou calculés par des sites privés.
- **Les petits appareils restent ensemble.** Bouilloire, café, fer ou sèche-cheveux ont presque la même trace : plutôt que de deviner, l'application les compte dans « Petits appareils ». Chacun garde sa fiche et reprend sa place dès que tu lui donnes un nom.
- **L'application apprend de ta maison.** Sous une suggestion, « Ce n'est pas ça ? » permet de répondre « chez moi, c'est du triphasé », « je n'en ai pas » ou « ce n'est pas celui-ci ». La réponse vaut pour tous les inconnus, et s'oublie d'un geste. Un appareil nommé apprend aussi : un forage triphasé n'est plus proposé pour un signal monophasé. Sans réponse, un appareil qu'on n'a normalement qu'en un exemplaire n'est jamais proposé en monophasé et en triphasé à la fois.
- **L'heure compte aussi.** Au départ, l'application s'appuie sur des horaires typiques : café et grille-pain le matin, micro-ondes, four et plaque autour des repas. Quand un appareil nommé a servi au moins 8 fois sur 5 jours, ses vrais horaires prennent peu à peu le relais, semaine et week-end à part. L'heure départage deux appareils que le signal ne sépare pas. Elle ne passe jamais devant une puissance nettement différente, ni devant une de tes corrections.
- **Filtrer la journée** : touche un nom sous la courbe pour voir cet appareil seul, encore une fois pour tout revoir ; l'œil cache ou affiche une ligne. « Seulement les appareils » retire tout le reste. La part de chaque appareil est une estimation.
- **Historique** : années, mois, prix, pics. **Réglages** : tarifs, factures, relevés, sauvegarde, thème clair ou sombre.

Elle s'adapte au téléphone, à la tablette et à l'ordinateur, et s'installe comme une application : iPhone, Safari > Partager > « Sur l'écran d'accueil » ; Android, Chrome > « Installer l'application ». Hors de `localhost`, l'installation complète demande une adresse HTTPS. Lancée chez toi, **l'interface n'a pas de mot de passe : ne l'expose jamais telle quelle sur Internet.** L'installation sur un serveur, elle, est protégée. Voir [SECURITY.md](SECURITY.md).

**Ma maison.** Décris ton logement en arbre : tableaux, secteurs, pièces et appareils, dans n'importe quelle configuration, du studio à la maison avec piscine. Les kWh et les euros s'affichent à chaque niveau, avec la mention « mesuré » ou « estimé », et la somme retombe toujours sur le compteur.

**Notifications.** Installée sur un serveur, « Ma conso » prévient ton téléphone quand un gros appareil démarre, avec sa puissance et son nom si tu l'as identifié : Réglages > Notifications. Sur iPhone, ajoute d'abord l'application à l'écran d'accueil. Le message est chiffré de bout en bout ; Apple, Google ou Mozilla ne font que le transporter.

## Voyant du WifiTIC

En haut de la page : vert, tout va bien ; orange, courte coupure ou capteur de tableau muet ; rouge, panne ; gris, pas encore branché.
Un clic donne la cause, quoi faire, le dernier contact et la part de mesures reçues sur 24 h.

## Sauvegarde

Chaque jour, `servir`, `collecter` et `recevoir` font une copie vérifiée et compressée de la base, et gardent les 30 dernières.
Par défaut elles vont dans `sauvegardes/`, à côté de la base : cela protège d'une erreur, pas d'une panne du disque.
Pour les mettre ailleurs, indique un dossier dans `config.json` (son dossier parent doit exister) :

```json
"sauvegarde": {"dossier": "/Volumes/MonDisque/conso", "garder": 30}
```

Pour changer de serveur, utilise **Réglages > Base de données** : télécharge la base sur l'ancien, puis envoie le fichier sur le nouveau. `config.json` (adresses et mots de passe) est à refaire à part.

Pour restaurer en ligne de commande, sans arrêter la collecte :

```bash
python3 conso.py restaurer sauvegardes/conso-2026-12-30.db.gz
```

La base remplacée est gardée à côté, sous le nom `conso-avant-restauration-…`, et ses mesures plus récentes que la copie sont conservées.

## Piloter l'outil avec Claude

L'interface expose aussi un accès MCP sur `/mcp`, fermé tant qu'aucune clé n'existe. Le plus simple : **Réglages > Connecter Claude** crée la clé et donne la commande à copier. En ligne de commande (ne colle jamais la clé dans une conversation) :

```bash
python3 conso.py cle lecture
```

`lecture` consulte. `ecriture` peut aussi sauvegarder, ajouter un relevé ou un montant et nommer un appareil. Aucune des deux ne supprime ni ne remplace quoi que ce soit. Recréer une clé annule l'ancienne ; `--revoquer` la retire.

Puis déclare l'outil dans Claude Code, en remplaçant `MA_CLE` :

```bash
claude mcp add --transport http conso http://localhost:8080/mcp --header "Authorization: Bearer MA_CLE"
```

Sur un serveur, remplace `http://localhost:8080` par son adresse HTTPS. Les données que Claude consulte sont envoyées à Anthropic.

**Le skill** [`claude/ma-conso`](claude/ma-conso/SKILL.md) apprend à Claude à enquêter sur une hausse, faire le bilan du mois, comparer une offre, saisir une facture depuis une photo et identifier un appareil. Il ne contient aucune clé. Pour l'installer, depuis ce dossier :

```bash
mkdir -p ~/.claude/skills && cp -R claude/ma-conso ~/.claude/skills/
```

## Historique, tarifs et factures

Dans **Réglages > Importer ton historique**, le format est reconnu à son contenu :

| Source | Fichiers | Vérifié avec |
|---|---|---|
| Enedis, tous fournisseurs | Excel quotidien et courbe de charge, anciens CSV | formats publiés, données fictives |
| EDF | ZIP ou CSV du suivi conso | formats publiés, données fictives |
| TotalEnergies | CSV « Mes relèves » | vrais fichiers |
| Engie, Plenitude, Octopus et autres | passe par le fichier Enedis | aucun export propre trouvé |
| Autre CSV ou Excel | tu désignes les colonnes | données fictives |

Seules les dates et les valeurs sont gardées, pas le numéro de compteur.

La page **Historique** marche sans WifiTIC, à partir des relevés du fournisseur :

```bash
python3 conso.py importer-releves ~/Downloads/Releve-*.csv
```

- **Relevés** : fichiers « Mes relèves » de TotalEnergies, ou saisie à la main. Seuls la date et l'index sont enregistrés.
- **Montants** : recopie le détail d'un mois du site (énergie, abonnement, total) ; « Utiliser comme tarif » en déduit le prix du kWh.
- **Forfaits** : prix unique, heures creuses et super creuses, week-end, Tempo, jours de pointe (Zen Flex). La période annoncée par le Linky passe avant les horaires saisis, et la couleur du jour vient de lui. Un jour rouge, le téléphone prévient quand le prix monte.
- **Changer d'offre** : ajoute celles qui t'intéressent, le coût annuel de chacune est calculé avec tes propres heures. Pour Tempo et les jours de pointe, il faut aussi un an de relevés : ces jours tombent en hiver.
- **Tarifs** : saisis dans la page, ils remplacent le `prix` de `config.json`. Les montants passés sont calculés au tarif actuel ; seules les factures donnent les montants réellement payés.
- **Première année incomplète** : estimée d'après la part que les mêmes dates pèsent les années pleines, avec sa fourchette.
- **Pics, journée type et comparaison chiffrée des heures creuses** : ils demandent les mesures du WifiTIC (7 jours au moins pour les deux derniers).

## Identifier un appareil et choisir son tableau

- **Identifier un appareil** (dans l'interface) : le programme te demande de l'éteindre, de l'allumer puis de l'éteindre encore, montre la courbe en direct, trouve le saut de puissance et l'associe à son nom. L'assistant se lance aussi depuis la fiche d'un appareil dans « Maison ». Coche « Met du temps à démarrer » pour une clim, une pompe à chaleur ou un lave-linge, et « Lumière ou petit appareil » pour l'allumer trois fois : on voit alors dès 30 à 40 VA environ. Sous 300 VA, il donne la puissance mais ne peut pas suivre l'appareil.
- **Changer de tableau** : modifie le tableau dans la liste des appareils. Les coûts sont recalculés sur toute la période. Si le tableau a un capteur, c'est lui qui fait foi, et le programme signale un appareil rattaché au mauvais endroit.

## Comment les coûts sont répartis

1. Le total de chaque jour vient de l'index du Linky.
2. On en retire les tableaux mesurés, puis les charges de la voiture.
3. Dans ce qui reste, on reconnaît les appareils à leurs démarrages et arrêts, et on isole la consommation permanente de la nuit.
4. La puissance réelle de chaque appareil est lue sur l'index du Linky, juste avant et pendant sa marche : le signal est en VA, la facture en kWh, et le rapport change d'un appareil à l'autre.
5. Le solde est affiché comme « Non identifié ». La somme des postes est toujours le total du compteur.

## Installation sur un serveur

À la création du serveur (Ubuntu 24.04), colle ces deux lignes dans le champ « Cloud-init », « Initialization scripts » ou « script de post-installation » :

```
#include
https://raw.githubusercontent.com/chris-chargekeeper/wifitic-ui/main/droplet/installer.sh
```

Quelques minutes plus tard, tape `ma-conso` dans la console du serveur : elle donne l'adresse, le mot de passe et les réglages du WifiTIC. Détails, hébergeurs et protections : [droplet/LISEZMOI.md](droplet/LISEZMOI.md).

## Après une coupure

Pendant la collecte, le programme cherche les trous toutes les 10 minutes et les comble :

1. **Total** : l'index du Linky avant et après la coupure donne les kWh exacts. Cela marche partout, même sans accès à l'historique.
2. **Répartition** : si le WifiTIC est joignable (`hote` renseigné), son historique répartit ces kWh par tranches de 10 minutes. Sinon ils sont répartis uniformément et le jour reste marqué incomplet, puis le programme réessaie toutes les 6 heures.

Sur un serveur, `hote` ne peut être renseigné que si un VPN relie le serveur à la maison. N'expose jamais l'API du WifiTIC sur Internet.
Les données reconstituées n'ont pas de détail par phase et ne servent pas à la détection des appareils.

## Limites

- Deux appareils de même puissance sur la même phase sont confondus.
- Sous 300 VA, un appareil reste dans la consommation de fond.
- Deux appareils qui changent d'état à la même seconde peuvent être mal séparés.
- Un appareil à puissance variable (pompe à chaleur) est mal reconnu par le Linky seul : mesure son tableau.
- En mode TIC historique, la puissance par phase est approchée (ampères entiers).
- Les kWh par appareil sont des estimations en VA ; les totaux par jour viennent de l'index du compteur quand il est disponible.
- Le programme ne détecte pas un courant de fuite à la terre.

- La résistance d'appoint est déduite d'un palier de 4 kVA ou plus sur le tableau de la PAC : à confirmer sur la machine.
- Le Wi-Fi, la recherche et la connexion ont été essayés avec un vrai WifiTIC, mais pas encore câblé au Linky : la lecture du compteur n'a été testée qu'avec des trames d'exemple.
- Les capteurs Shelly et l'envoi MQTT n'ont été testés qu'avec des réponses simulées.

## Langues

L'interface existe en français, anglais, espagnol, italien, allemand, portugais, russe, chinois, hindi et arabe. Elle suit la langue du navigateur ; le choix se change dans Réglages.

Le français est la langue source : chaque phrase du code sert de clé dans `web/langues/xx.json`. Les traductions ont été faites par une IA et attendent la relecture de personnes dont c'est la langue : corriger une phrase dans le fichier suffit. `python3 langues.py` liste ce qui manque après un ajout.

## Voir aussi

[AuroreVgn/wifiTIC](https://github.com/AuroreVgn/wifiTIC) relie le WifiTIC à Home Assistant. La marge avant coupure par phase et les watts tirés de l'index s'en inspirent. Ses trames d'exemple ont servi à vérifier notre lecture du triphasé.

## Données personnelles

Ta base, tes sauvegardes, tes clés, tes relevés, tes factures et `config.json` sont exclus du dépôt par `.gitignore`. Ne les ajoute jamais de force : une courbe de consommation montre quand un logement est vide.

## Tests

```bash
python3 -m unittest
```

## Licence

[MIT](LICENSE). Une partie des pictos vient de Phosphor Icons, sous licence MIT : voir [LICENCES.md](LICENCES.md).
