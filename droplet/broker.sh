#!/bin/sh
# Donne au broker une copie du certificat obtenu par Caddy, et la renouvelle avec lui.
set -eu
T=/tmp/tls
mkdir -p "$T"

copier() {      # vrai si les fichiers ont changé
    crt=$(find /certificats/caddy/certificates -name "$ADRESSE.crt" 2>/dev/null | head -n 1)
    [ -n "$crt" ] && [ -f "${crt%.crt}.key" ] || return 1
    neuf=$(cat "$crt" "${crt%.crt}.key" /mosquitto/secrets/passwd /mosquitto/acl | sha256sum)
    [ "$neuf" != "${vu:-}" ] || return 1
    cp "$crt" "$T/fullchain.pem"
    cp "${crt%.crt}.key" "$T/privkey.pem"
    cp /mosquitto/secrets/passwd /mosquitto/acl "$T/"
    chown -R mosquitto:mosquitto "$T"
    chmod 700 "$T" && chmod 600 "$T"/*
    vu=$neuf
}

until copier; do echo "En attente du certificat de $ADRESSE"; sleep 5; done
mosquitto -c /mosquitto/config/mosquitto.conf &
pid=$!
trap 'kill $pid 2>/dev/null; wait $pid; exit 0' TERM INT
while kill -0 $pid 2>/dev/null; do
    sleep 10 & wait $! || true
    if copier; then kill -HUP $pid; echo "Certificat ou mots de passe rechargés"; fi
done
exit 1
