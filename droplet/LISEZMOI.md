# Installer « Ma conso » sur un serveur

Un serveur loué reçoit les mesures du WifiTIC et affiche l'interface en HTTPS, protégée par un mot de passe. Il faut un compte chez l'hébergeur : le serveur est payant, au tarif de celui-ci.

## La méthode : un seul collage

En créant le serveur, choisis **Ubuntu 24.04** et une petite taille (1 Go de mémoire suffit au départ, 2 Go est plus confortable), avec une adresse **IPv4 publique**. Colle ces deux lignes dans le champ indiqué :

```
#include
https://raw.githubusercontent.com/chris-chargekeeper/wifitic-ui/main/droplet/installer.sh
```

| Hébergeur | Où coller | État |
|---|---|---|
| [DigitalOcean](https://cloud.digitalocean.com/droplets/new) | Advanced Options > Add Initialization scripts | essayé, prêt en trois minutes |
| [Scaleway](https://console.scaleway.com/instance/servers/create) (français) | Cloud-init | non essayé sur un vrai compte |
| [OVHcloud](https://www.ovh.com/manager/) Public Cloud (français) | Paramètres avancés > script de post-installation. Pas dans l'offre VPS, qui n'a pas ce champ. | non essayé sur un vrai compte |

Attends quelques minutes, ouvre la console du serveur chez l'hébergeur (ou SSH), et tape :

```bash
ma-conso
```

Elle affiche une seule fois l'adresse de l'interface, son mot de passe, et ce qu'il faut recopier dans la page du WifiTIC. Si elle n'existe pas encore, l'installation n'est pas finie : `cloud-init status --wait`.

### Scaleway en une commande

Avec l'outil `scw` déjà connecté à ton compte :

```bash
curl -fsSLo installer.sh https://raw.githubusercontent.com/chris-chargekeeper/wifitic-ui/main/droplet/installer.sh && scw instance server create type=PLAY2-PICO image=ubuntu_noble name=ma-conso ip=new cloud-init=@installer.sh
```

Cette commande crée un serveur payant.

## Ensuite

| Commande | Effet |
|---|---|
| `ma-conso` | adresse de l'interface et rappel des commandes |
| `ma-conso mot-de-passe` | nouveau mot de passe ; déconnecte tout et retire les clés de Claude |
| `ma-conso wifitic` | nouvel accès pour le boîtier |
| `ma-conso shelly` | accès pour les capteurs de tableau Shelly (non essayé avec un vrai capteur) |
| `ma-conso domaine conso.exemple.fr` | remplace l'adresse IP par un nom de domaine, qui doit déjà pointer vers le serveur. Si `www.` y pointe aussi, il y est redirigé |
| `ma-conso mise-a-jour` | dernière version |
| `ma-conso etat` | services et derniers messages |

**Envoi chiffré `mqtts://` : essayé avec un vrai WifiTIC en version 1.6.0**, sur une simple adresse IP. Le boîtier accepte le certificat Let's Encrypt et envoie une mesure toutes les 5 à 10 secondes. Avec une version plus ancienne, fais d'abord sa mise à jour (Configuration > Mise à jour). N'ouvre jamais le port 1883 à la place : le mot de passe et les mesures circuleraient en clair.

## Ce qui protège le serveur

Tout est actif d'office, sans réglage.

- **Trois ports publics, plus SSH** : 80 (certificat et renvoi vers HTTPS), 443 (interface) et 8883 (mesures). Le reste est fermé par le pare-feu.
- **HTTPS** par Caddy et Let's Encrypt, même sans nom de domaine. Le certificat d'une adresse IP dure six jours et se renouvelle seul.
- **Aucune donnée sans mot de passe.** Il est créé sur le serveur, au hasard, et seule son empreinte est gardée. Cinq erreurs bloquent l'adresse un quart d'heure.
- **Le compte du WifiTIC ne peut qu'envoyer des mesures**, rien lire.
- **Programme isolé** : conteneur sans privilège, mémoire et journaux limités.
- **Correctifs** : chaque jour pour Ubuntu, chaque semaine pour Caddy, Mosquitto et Python. « Ma conso » elle-même ne change qu'avec `ma-conso mise-a-jour`.

Ce qui reste à ta charge : un compte d'hébergeur protégé par une double authentification, SSH par clé plutôt que par mot de passe, et de temps en temps une copie de la base sur ton ordinateur (Réglages > Base de données). Voir aussi [SECURITY.md](../SECURITY.md).
