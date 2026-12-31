"""Mot de passe de l'interface web, pour une installation accessible depuis Internet.

Seules les empreintes du mot de passe et des sessions sont enregistrées, dans un fichier
à côté de la base et hors des sauvegardes.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import threading
import time
from pathlib import Path

TOURS, MINIMUM = 600_000, 12
DUREE = 30 * 86400                  # une session dure 30 jours
ESSAIS, PAUSE = 5, 15 * 60          # cinq erreurs depuis une adresse : un quart d'heure d'attente


class Refus(ValueError):
    def __init__(self, message, code=401):
        super().__init__(message)
        self.code = code


def fichier(cfg):
    return Path(f"{cfg['base']}.acces")


def lire(cfg):
    f = fichier(cfg)
    return json.loads(f.read_text()) if f.exists() else {}


def ecrire(cfg, d):
    f = fichier(cfg)
    tmp = f.with_name(f".{f.name}.{os.getpid()}")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as g:
        json.dump(d, g)
    os.replace(tmp, f)


def deriver(mot, sel, tours):
    return hashlib.pbkdf2_hmac("sha256", mot.encode(), bytes.fromhex(sel), tours).hex()


def definir(cfg, mot):
    """Change le mot de passe, ferme toutes les sessions, retire les clés de Claude et les notifications : après un doute, plus rien d'ancien ne marche."""
    if not isinstance(mot, str) or not MINIMUM <= len(mot) <= 200:
        raise ValueError("choisis un mot de passe d'au moins 12 caractères")
    sel = secrets.token_hex(16)
    ecrire(cfg, {"sel": sel, "tours": TOURS, "empreinte": deriver(mot, sel, TOURS), "sessions": {}})
    for reste in ("cles", "alertes"):
        Path(f"{cfg['base']}.{reste}").unlink(missing_ok=True)


def generer(cfg):
    """Crée un mot de passe facile à recopier : cinq groupes de quatre signes sans ambiguïté."""
    mot = "-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4)) for _ in range(5))
    definir(cfg, mot)
    return mot


def trace(jeton):
    return hashlib.sha256(jeton.encode()).hexdigest()


def origine(adresse):
    """Un abonné IPv6 reçoit tout un bloc /64 : ses adresses comptent pour une seule."""
    try:
        ip = ipaddress.ip_address(adresse)
    except ValueError:
        return adresse
    if ip.version == 6 and ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return str(ip) if ip.version == 4 else str(ipaddress.ip_network((int(ip), 64), strict=False))


class Garde:
    """Ouvre, vérifie et ferme les sessions."""

    def __init__(self, cfg):
        self.cfg, self.verrou, self.erreurs = cfg, threading.Lock(), {}

    def valide(self, jeton):
        return bool(jeton) and lire(self.cfg).get("sessions", {}).get(trace(jeton), 0) > time.time()

    def controler(self, mot, adresse):
        """Vérifie un mot de passe ; un seul calcul à la fois, pour ne pas saturer un petit serveur."""
        adresse = origine(adresse)
        with self.verrou:
            t = time.monotonic()
            self.erreurs = {a: r for a, l in self.erreurs.items() if (r := [x for x in l if t - x < PAUSE])}
            if len(self.erreurs.get(adresse, ())) >= ESSAIS:
                raise Refus("trop d'essais, réessaie dans un quart d'heure", 429)
            d = lire(self.cfg)
            if "empreinte" not in d:
                raise Refus("aucun mot de passe n'est encore créé : tape ma-conso dans la console du serveur", 403)
            if not isinstance(mot, str) or len(mot) > 200 or not hmac.compare_digest(deriver(mot, d["sel"], d["tours"]), d["empreinte"]):
                self.erreurs.setdefault(adresse, []).append(t)
                raise Refus("mot de passe incorrect", 403)
            self.erreurs.pop(adresse, None)

    def ouvrir(self):
        jeton, t = secrets.token_urlsafe(32), time.time()
        with self.verrou:
            d = lire(self.cfg)
            d["sessions"] = {**{k: v for k, v in d.get("sessions", {}).items() if v > t}, trace(jeton): int(t + DUREE)}
            ecrire(self.cfg, d)
        return jeton

    def fermer(self, jeton):
        with self.verrou, contextlib.suppress(KeyError):
            d = lire(self.cfg)
            del d["sessions"][trace(jeton or "")]
            ecrire(self.cfg, d)

    def changer(self, ancien, nouveau, adresse):
        self.controler(ancien, adresse)
        with self.verrou:
            definir(self.cfg, nouveau)
        return self.ouvrir()
