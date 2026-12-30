# Sécurité

Une courbe de consommation montre quand un logement est vide. Ce projet est donc fermé par défaut, avec peu de code et peu de réglages.

## Signaler une faille

Utilise **Security > Report a vulnerability** sur la page GitHub du projet, pas un ticket public.

## Ce qui est fait

| Risque | Protection |
|---|---|
| Lecture des données par un inconnu | sur un serveur, tout exige un mot de passe ; chez toi, l'interface n'écoute que ta machine |
| Site malveillant ouvert dans ton navigateur | origine et nom de la machine vérifiés sur chaque requête, cookie strictement limité au site |
| Essais de mots de passe | blocage après cinq erreurs, empreinte lente (PBKDF2, 600 000 tours) |
| Saturation par des connexions lentes ou nombreuses | délais, nombre de requêtes et tailles limités |
| Fichier importé ou base piégés | taille dépliée limitée, base refusée si elle contient autre chose que des tables |
| Message MQTT malformé | écarté, la réception continue |
| Texte piégé dans un nom d'appareil | échappé à l'affichage, et annoncé à Claude comme une donnée |
| Clé Claude volée | deux niveaux, aucune ne peut supprimer ; retirées en changeant le mot de passe |

Chaque attaque trouvée lors de la relecture du 30 décembre 2026 a son test dans la classe `Attaques` de `test_conso.py`.

## Ce qui reste

- Aucune relecture par un cabinet spécialisé : la relecture et les essais ont été faits par une IA.
- Une faille encore inconnue dans Caddy, Mosquitto, Docker, Python ou Ubuntu. Les correctifs s'installent seuls, avec un délai.
- Une attaque massive par saturation du réseau : c'est à l'hébergeur de l'absorber.
- Un ordinateur, un compte d'hébergeur ou un compte GitHub du projet déjà compromis.
- La base n'est pas chiffrée sur le disque du serveur : l'hébergeur y a techniquement accès.
- Chez toi, un autre utilisateur ou programme de la même machine peut lire l'interface, qui n'a pas de mot de passe. Ne la lance pas avec `--adresse 0.0.0.0` sans `--protege` et un relais HTTPS.
