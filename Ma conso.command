#!/bin/sh
# Double-clique pour lancer « Ma conso ». Laisse cette fenêtre ouverte : la fermer arrête l'application.
cd "$(dirname "$0")" || exit 1
exec python3 conso.py servir --ouvrir
