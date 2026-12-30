# Application 1-Click pour DigitalOcean

Ce dossier fabrique l'image demandée par la place de marché de DigitalOcean. Elle contient les programmes, mais ni mot de passe, ni clé, ni certificat : chaque serveur crée les siens à son premier démarrage.

**État : prêt à proposer, pas encore publié.** Le fichier est valide pour Packer ; l'image n'a pas encore été fabriquée sur un vrai compte.

## Fabriquer l'image

Il faut [Packer](https://developer.hashicorp.com/packer/install) et un jeton DigitalOcean, donné par la variable `DIGITALOCEAN_TOKEN` et jamais écrit dans un fichier. Un serveur est facturé le temps de la fabrication, puis le stockage de l'image.

```bash
git clone https://github.com/digitalocean/marketplace-partners ../../../marketplace-partners
```

```bash
packer init . && packer build -var outils=../../../marketplace-partners .
```

Le script de contrôle officiel tourne à la fin ; il ne doit rester aucun `[FAIL]`.

## Proposer l'application

1. Demander un compte vendeur sur la [place de marché](https://marketplace.digitalocean.com/vendors). DigitalOcean décide de l'accepter ou non.
2. Dans le portail vendeur, créer l'application, choisir l'image fabriquée et coller la fiche ci-dessous.
3. Après acceptation, ajouter le bouton « Create Droplet » au README.

## Fiche

- **Name**: Ma conso
- **Category**: Monitoring
- **Summary**: See what each appliance costs, from a French Linky meter and a WifiTIC module.
- **Description**: Ma conso receives the readings of a WifiTIC module over encrypted MQTT, recognises appliances by their start and stop signature, and shows what each one costs. Password-protected web interface in 10 languages, daily backups, invoice and history import, optional access for Claude. Independent open source project, not affiliated with Enedis or the makers of WifiTIC.
- **Software included**: Ma conso (MIT), Caddy 2 (Apache 2.0), Eclipse Mosquitto 2 (EPL 2.0 / EDL 1.0), Docker (Apache 2.0)
- **Minimum size**: 1 GB RAM, 1 vCPU
- **Getting started**: Wait two minutes, open the Droplet console and run `ma-conso`. It prints, once, the address and password of the interface and the settings to copy into the WifiTIC page (Configuration > MQTT).
- **Support**: https://github.com/chris-chargekeeper/wifitic-ui/issues
