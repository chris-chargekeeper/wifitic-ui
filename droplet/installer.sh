#!/bin/bash
# Installe « Ma conso » sur un serveur Ubuntu neuf : colle ce fichier dans « User data » (DigitalOcean),
# « Cloud-init » (Scaleway) ou « Script de post-installation » (OVHcloud) en créant le serveur.
# Rien à remplir : aucun mot de passe ne passe par ce fichier, ils sont créés sur le serveur.
# Ensuite, dans la console du serveur, tape : ma-conso
set -euo pipefail
DEPOT=${DEPOT:-https://github.com/chris-chargekeeper/wifitic-ui.git}
DOSSIER=/opt/ma-conso

preparer() {        # programmes et images, sans rien de propre à ce serveur
    export DEBIAN_FRONTEND=noninteractive
    apt-get -o DPkg::Lock::Timeout=600 update -q
    apt-get -o DPkg::Lock::Timeout=600 install -yq docker.io docker-compose-v2 docker-buildx git openssl python3 ufw unattended-upgrades
    systemctl enable --now docker
    for p in 22 80 443 8883; do ufw allow "$p/tcp" >/dev/null; done     # le reste est fermé
    ufw --force enable >/dev/null
    [ -d "$DOSSIER/.git" ] || git clone -q --depth 1 "$DEPOT" "$DOSSIER"
    ln -sf "$DOSSIER/droplet/ma-conso" /usr/local/bin/ma-conso
    printf '#!/bin/sh\nexec /usr/local/bin/ma-conso correctifs >/dev/null\n' > /etc/cron.weekly/ma-conso
    chmod 755 /etc/cron.weekly/ma-conso
    cd "$DOSSIER/droplet"
    # Des valeurs d'attente suffisent pour construire ; les vraies sont écrites au démarrage.
    ADRESSE=attente GENRE=domaine docker compose pull -q https broker
    ADRESSE=attente GENRE=domaine docker compose build -q
}

case "${1:-tout}" in
    preparer) preparer ;;
    tout) preparer; ma-conso demarrer ;;
    *) echo "Usage : installer.sh [preparer]" >&2; exit 2 ;;
esac
