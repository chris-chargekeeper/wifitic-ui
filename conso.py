#!/usr/bin/env python3
"""Suivi local d'un Linky via un module WifiTIC : collecte, détection, rapport.

Python 3.9+. Deux façons de recevoir les mesures :
- « collecter » : interroge le WifiTIC sur le réseau local, sans dépendance ;
- « recevoir » : écoute un broker MQTT, par exemple sur un droplet (demande paho-mqtt).
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import csv
import errno
import fcntl
import gzip
import http.client
import ipaddress
import json
import os
import re
import shutil
import socket
import sqlite3
import statistics
import struct
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
import zlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from analyse import (FOND, MAISON, PARIS, PAS, PETITS, RESTE, TROU, VOLT, actives, analyser, anormal, caler, correction, decouper,
                     en_marche, grille, identifier, lire_signaux, local, minuit,
                     ressemble, resumer, soleil, texte, va)
from tarifs import tarif

import acces
import alertes
import appareils
import connecteurs
import circuits
import reperes
import corrections
import degres
import gains
import historique
import horaires
import imports
import langues
import maison
import outils
import savoir
import traces
from langues import T

ICI = Path(__file__).resolve().parent
DEFAUT = {
    "hote": "", "utilisateur": "", "mot_de_passe": "",
    "intervalle_s": 3, "base": "conso.db", "prix_kwh": None, "prix": None,
    "tableaux": [], "meteo": None,
    "sauvegarde": {"dossier": "", "garder": 30},
    "mqtt": {"hote": "127.0.0.1", "port": 1883, "utilisateur": "", "mot_de_passe": "", "sujet": "wifitic", "type": "wifitic", "mode": ""},
}

GENRES = ("tableau", "production", "batterie", "reseau")      # ce que mesure un capteur


# ---------------------------------------------------------------- WifiTIC

def lire_config(chemin, obligatoire=True):
    chemin = Path(chemin)
    if not chemin.exists() and obligatoire:
        sys.exit(f"Configuration absente : copie config.exemple.json vers {chemin} et renseigne « hote ».")
    cfg = {**DEFAUT, **(json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else {})}
    cfg["prix"] = cfg["prix"] or cfg["prix_kwh"]
    cfg["mqtt"] = {**DEFAUT["mqtt"], **cfg["mqtt"]}
    for t in cfg["tableaux"]:
        if t.get("genre", "tableau") not in GENRES:
            sys.exit(f"« {t.get('nom')} » : genre inconnu, choisis parmi {', '.join(GENRES)}.")
        if souci := connecteurs.controler(t):
            sys.exit(f"« {t.get('nom')} » : {souci}.")
    if cfg["mqtt"]["type"] not in connecteurs.COMPTEURS:
        sys.exit(f"« mqtt » : type inconnu, choisis parmi {', '.join(connecteurs.COMPTEURS)}.")
    cfg["sauvegarde"] = {**DEFAUT["sauvegarde"], **cfg["sauvegarde"]}
    base = Path(cfg["base"])
    cfg["base"] = str(base if base.is_absolute() else chemin.resolve().parent / base)
    cfg["chemin"] = str(chemin.resolve())
    return cfg


ACCES = ("hote", "utilisateur", "mot_de_passe")


def ecrire_acces(cfg, valeurs):
    """Enregistre l'adresse et l'identifiant du WifiTIC."""
    changer_config(cfg, lambda d: {k: valeurs[k] for k in ACCES})


CONFIG = threading.Lock()


def changer_config(cfg, changement):
    """Remplace dans config.json les réglages que rend `changement(contenu actuel)`, sans toucher au reste."""
    with CONFIG:
        f = Path(cfg["chemin"])
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        valeurs = changement(d)
        ecrire_config(f, {**d, **valeurs})
        cfg.update(valeurs)


def ecrire_config(f, d):
    tmp = f.with_name(f".{f.name}.{os.getpid()}")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as g:
        json.dump(d, g, ensure_ascii=False, indent=2)
    os.replace(tmp, f)


class Reglage:
    """Voit que l'adresse du boîtier, un identifiant ou la liste des capteurs a changé, pour suivre sans rien relancer."""

    def __init__(self, cfg):
        self.cfg, self.acces = cfg, [cfg[k] for k in ACCES]
        self.date = self.lire_date()

    def lire_date(self):
        try:
            return os.stat(self.cfg["chemin"]).st_mtime_ns
        except (KeyError, OSError):
            return None

    def change(self):
        date_ = self.lire_date()
        if date_ != self.date:
            self.date = date_
            try:
                d = json.loads(Path(self.cfg["chemin"]).read_text(encoding="utf-8"))
                self.cfg.update({k: d[k] for k in ACCES if k in d})
                tabs = d.get("tableaux", [])
                if tabs != self.cfg["tableaux"]:
                    if souci := next(filter(None, map(connecteurs.controler, tabs)), None):
                        print(f"Capteurs inchangés : {souci}", flush=True)
                    else:
                        self.cfg["tableaux"] = tabs
            except (OSError, ValueError) as e:
                print(f"config.json illisible : {e}", flush=True)
        acces, self.acces = self.acces, [self.cfg[k] for k in ACCES]
        return acces != self.acces

    def attendre(self, duree):
        fin = time.monotonic() + duree
        while not self.change() and (reste := fin - time.monotonic()) > 0:
            time.sleep(min(1, reste))


def adresse_locale(x):
    """Adresse d'un appareil de la maison. Tout le reste est refusé : ce programme ne doit pas servir à joindre Internet."""
    x = re.sub(r"^https?://", "", str(x).strip()).rstrip("/")
    try:
        ip = ipaddress.IPv4Address(x)
    except ValueError:
        raise ValueError("écris l'adresse sous la forme 192.168.1.25") from None
    if not any(ip in ipaddress.ip_network(r) for r in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("cette adresse n'est pas celle d'un appareil de la maison")
    return str(ip)


CLES_WIFITIC = ("consumption", "counter", "compteurs", "phases", "Etat", "etat")     # sans Linky, seul « counter » est présent


def voisins():
    """Les autres adresses du réseau de cette machine (256 au plus), si c'est bien un réseau privé."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(("192.0.2.1", 9))                 # n'envoie rien : sert à connaître notre propre adresse
        moi = adresse_locale(s.getsockname()[0])
    return [str(ip) for ip in ipaddress.ip_network(moi + "/24", strict=False).hosts() if str(ip) != moi]


def page_ouverte(ip):
    try:
        with socket.create_connection((ip, 80), timeout=1):
            return True
    except OSError:
        return False


def chercher_wifitic(attente=3):
    """Le WifiTIC peut s'annoncer en SSDP. S'il se tait, on demande à chaque appareil de la maison qui a une page web."""
    demande = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\nST: ssdp:all\r\n\r\n').encode()
    vus, fin = {}, time.monotonic() + attente
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        for _ in range(2):
            s.sendto(demande, ("239.255.255.250", 1900))
        while (reste := fin - time.monotonic()) > 0 and len(vus) < 64:
            s.settimeout(reste)
            try:
                rep, (ip, _) = s.recvfrom(4096)
                vus[adresse_locale(ip)] = vus.get(ip, b"") + rep
            except (OSError, ValueError):
                continue

    def est_lui(ip):
        try:
            with SANS_RENVOI.open(f"http://{ip}/rest/teleinfo", timeout=3) as rep:
                d = json.loads(rep.read(200000))
            return isinstance(d, dict) and any(k in d for k in CLES_WIFITIC)
        except (OSError, ValueError, http.client.HTTPException):
            return bool(re.search(rb"(?i)wifi.?tic", vus.get(ip, b"")))    # protégé par un mot de passe, mais il a dit son nom
    with ThreadPoolExecutor(64) as groupe:
        trouves = [ip for ip, oui in zip(vus, groupe.map(est_lui, vus)) if oui]
        if trouves:
            return trouves
        try:
            autres = voisins()
        except (OSError, ValueError):               # pas de réseau domestique
            return []
        autres = [ip for ip, oui in zip(autres, groupe.map(page_ouverte, autres)) if oui]
        return [ip for ip, oui in zip(autres, groupe.map(est_lui, autres)) if oui]


def lire_json(url):
    with urllib.request.urlopen(url, timeout=8) as rep:
        return json.loads(rep.read())


class SansRenvoi(urllib.request.HTTPRedirectHandler):
    """Un boîtier qui renvoie ailleurs recevrait sinon son mot de passe à cette autre adresse."""

    def redirect_request(self, *_):
        return None


SANS_RENVOI = urllib.request.build_opener(SansRenvoi)


def telecharger(cfg, chemin):
    if not cfg["hote"]:
        sys.exit("Renseigne « hote » (adresse IP du WifiTIC) dans config.json.")
    req = urllib.request.Request(f"http://{cfg['hote']}{chemin}")
    if cfg["utilisateur"]:
        jeton = f"{cfg['utilisateur']}:{cfg['mot_de_passe']}".encode()
        req.add_header("Authorization", "Basic " + base64.b64encode(jeton).decode())
    with SANS_RENVOI.open(req, timeout=8) as rep:
        return rep.read(20 << 20)


def interroger(cfg, chemin="/rest/teleinfo"):
    return json.loads(telecharger(cfg, chemin).decode("utf-8", "replace"))


def nombre(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if abs(x) < 1e12 else None             # écarte aussi « NaN » et l'infini, qui fausseraient tous les calculs


def souscrit(compteur, nb):
    """VA permis par phase : le Linky surveille chaque phase séparément.

    « Standard » : kVA de l'abonnement. « Historique » : ampères par phase, comptés sous 200 V (15 A = 9 kVA en triphasé).
    """
    kva, amp = nombre(compteur.get("psous")), nombre(compteur.get("isous"))
    v = kva * 1000 / nb if kva else (amp or 0) * 200
    return v if 900 <= v <= 40_000 else None


def injection(p):
    """(W envoyés au réseau, index en Wh) quand le Linky compte l'injection ; None sans panneaux."""
    if not isinstance(p, dict):
        return None
    w, index = nombre(p.get("pprod")) or 0, nombre(p.get("counter"))
    return (w, index) if index and index > 0 and 0 <= w <= 100_000 else None


def decoder(d):
    """Trame WifiTIC (ancien ou nouveau format) -> mesure normalisée.

    En triphasé « historique », le compteur ne donne que le total en VA et des
    ampères entiers par phase : la puissance par phase est alors approchée.
    Lève ValueError si la trame est incomplète plutôt que d'inventer un total.
    """
    if not isinstance(d, dict):
        raise ValueError("réponse inattendue")
    conso, compteur = d.get("consumption"), d.get("counter")
    compteur = compteur if isinstance(compteur, dict) else {}
    if isinstance(conso, dict):
        etat, modulation = compteur.get("state", "ok"), compteur.get("modulation")
        compteurs, total = conso.get("counters"), nombre(conso.get("papp_g"))
        periode = conso.get("runningPeriod")
    else:
        conso = d
        etat = d.get("Etat", d.get("etat", "ok"))
        modulation, compteurs, total = d.get("modulation"), d.get("compteurs"), None
        periode = d.get("customPeriod") or d.get("periode")
    if etat != "ok":
        raise ValueError(f"téléinformation en état « {etat} »")
    phases = conso.get("phases") or []
    if not phases or not all(isinstance(p, dict) for p in phases):
        raise ValueError("aucune phase dans la trame")
    va = [nombre(p.get("app")) for p in phases]
    amp = [nombre(p.get("iinst")) for p in phases]
    if modulation == 1 and len(va) > 1 and None not in va + amp:
        # Triphasé historique : seuls le total et les ampères entiers viennent du compteur. Le boîtier range le total
        # sur la phase 1 (avant sa version 1.6) ou calcule lui-même les phases à partir des ampères.
        total, va = sum(va) if total is None else total, [None]
    if None not in va:
        puissances, exact = va, True
        total = sum(va) if total is None else total
    elif None not in amp:
        puissances, exact = [a * VOLT for a in amp], False
        total = sum(puissances) if total is None else total
    elif total is not None and len(phases) == 1:
        puissances, exact = [total], True
    else:
        raise ValueError("puissance ou intensité manquante sur une phase")
    index = [nombre(c.get("value")) for c in compteurs or [] if isinstance(c, dict)]
    return {
        "total": total, "phases": (puissances + [0.0, 0.0])[:3], "nb": len(phases),
        "exact": exact, "index": sum(index) if index and None not in index else None,
        "periode": None if periode is None else str(periode)[:40],
        "mode": {1: "historique", 2: "standard"}.get(modulation, "inconnu"),
        "souscrit": souscrit(compteur, len(phases)), "injection": injection(d.get("production")),
    }


# ---------------------------------------------------------------- capteurs des tableaux

def decoder_shelly(em, emdata, phases=(1, 2, 3)):
    """Shelly Pro 3EM en triphasé -> mesure ; `phases` relie ses voies A, B, C aux phases du Linky."""
    va_phase, w = [0.0] * 3, nombre(em.get("total_act_power"))
    for voie, p in zip("abc", phases):
        x = nombre(em.get(f"{voie}_aprt_power"))
        if x is None:
            raise ValueError(f"voie {voie.upper()} sans mesure")
        va_phase[p - 1] = x
    if w is None:
        raise ValueError("puissance totale absente")
    return {"total": sum(va_phase), "phases": va_phase, "w": max(0.0, w), "sens": w >= 0,
            "index": nombre((emdata or {}).get("total_act")), "periode": None}


def decoder_flux(em, emdata, phases=(1, 2, 3), inverse=False):
    """Shelly sur des panneaux, une batterie ou l'arrivée du réseau : le signe compte.

    Positif = énergie qui entre dans la maison (production, décharge, achat) ; `inverse` retourne la pince.
    """
    s, w = -1 if inverse else 1, [0.0] * 3
    for voie, p in zip("abc", phases):
        x = nombre(em.get(f"{voie}_act_power"))
        if x is None:
            raise ValueError(f"voie {voie.upper()} sans mesure")
        w[p - 1] = s * x
    index = [nombre((emdata or {}).get(k)) for k in ("total_act", "total_act_ret")][::s]
    return {"total": sum(w), "phases": w, "w": sum(w), "sens": True, "plus": index[0], "moins": index[1], "periode": None}


def est_flux(tab):
    return tab.get("genre", "tableau") != "tableau"


def decoder_capteur(tab, em, emdata):
    phases = connecteurs.relier(tab, (em, emdata))
    return decoder_flux(em, emdata, phases, tab.get("inverse", False)) if est_flux(tab) else decoder_shelly(em, emdata, phases)


def lire_tableau(tab):
    c = connecteurs.capteur(tab)
    lu = c.reponse(tab, lire_json(f"http://{tab['hote']}{c.http}"))
    if lu is None:
        raise ValueError("réponse inattendue")
    return decoder_capteur(tab, *lu)


def suivre_tableau(cfg, tab, arret):
    """Relève un capteur en continu, dans son propre fil."""
    db = ouvrir(cfg["base"])
    journal, erreurs = Journal(db, tab), 0
    while not arret.is_set():
        debut = time.time()
        try:
            journal.ajouter(debut, lire_tableau(tab))
            erreurs = 0
        except Exception as e:                      # rien ne doit arrêter ce fil
            erreurs += 1
            if erreurs in (1, 10) or erreurs % 200 == 0:
                print(f"{tab['nom']} : lecture impossible ({erreurs}) : {e}", flush=True)
        arret.wait(max(0, min(60, cfg["intervalle_s"] * 2 ** min(erreurs, 5)) - (time.time() - debut)))


def actualiser_meteo(db, cfg):
    """Températures moyennes d'Open-Meteo. Désactivé tant que « meteo » n'est pas renseigné.

    La position est arrondie au dixième de degré (environ 10 km) avant l'envoi.
    """
    m = historique.position(db, cfg)
    if not m:
        return 0
    lieu = f"&timezone=Europe%2FParis&latitude={round(m['latitude'], 1)}&longitude={round(m['longitude'], 1)}"

    def demander(url):
        d = lire_json(url + lieu)["daily"]
        return [(j, t) for j, t in zip(d["time"], d["temperature_2m_mean"]) if t is not None]
    rangs = demander("https://api.open-meteo.com/v1/forecast?daily=temperature_2m_mean&past_days=92&forecast_days=1")
    # Les années passées viennent des archives, une seule fois : de quoi comparer les anciens relevés au froid.
    premier, = db.execute("SELECT min(jour) FROM releves").fetchone()
    connu = min([j for j, _ in rangs] + [j for j, in db.execute("SELECT min(jour) FROM temperatures") if j])
    if premier and premier < connu:
        veille = (datetime.strptime(connu, "%Y-%m-%d") - timedelta(1)).date().isoformat()
        rangs += demander(f"https://archive-api.open-meteo.com/v1/archive?daily=temperature_2m_mean&start_date={premier}&end_date={veille}")
    with db:
        db.executemany("INSERT OR REPLACE INTO temperatures VALUES(?,?)", rangs)
    return len(rangs)


# ---------------------------------------------------------------- stockage

def ouvrir(chemin):
    db = sqlite3.connect(chemin, timeout=30)
    for reste in range(100, -1, -1):                # SQLite n'attend pas son délai pour ce réglage-là
        try:
            db.execute("PRAGMA journal_mode=WAL").fetchone()
            break
        except sqlite3.OperationalError:
            if not reste:
                raise
            time.sleep(0.05)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS mesures(ts INTEGER PRIMARY KEY, total REAL, p1 REAL, p2 REAL,
            p3 REAL, exact INTEGER, idx REAL, periode TEXT);
        CREATE TABLE IF NOT EXISTS appareils(nom TEXT PRIMARY KEY, p1 REAL, p2 REAL, p3 REAL);
        DROP TABLE IF EXISTS groupes;
        CREATE TABLE IF NOT EXISTS tableaux(tableau TEXT, ts INTEGER, w REAL, p1 REAL, p2 REAL, p3 REAL, idx REAL,
            PRIMARY KEY(tableau, ts)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS flux(nom TEXT, genre TEXT, ts INTEGER, w REAL, p1 REAL, p2 REAL, p3 REAL, plus REAL, moins REAL,
            PRIMARY KEY(nom, ts)) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS retires(nom TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS temperatures(jour TEXT PRIMARY KEY, t REAL);
        CREATE TABLE IF NOT EXISTS sessions(debut INTEGER, fin INTEGER, kwh REAL, PRIMARY KEY(debut, fin));
        CREATE TABLE IF NOT EXISTS reconstitue(debut INTEGER PRIMARY KEY, fin INTEGER, wh REAL,
            trou INTEGER, source TEXT);
        CREATE TABLE IF NOT EXISTS liaison(id INTEGER PRIMARY KEY CHECK(id=1), essai INTEGER, vu INTEGER, erreur TEXT, mode TEXT);
    """)
    appareils.creer_colonnes(db, historique.ajouter_colonne)
    historique.ajouter_colonne(db, "liaison", "souscrit", "REAL")
    historique.creer_tables(db)
    corrections.creer_tables(db)
    savoir.creer_table(db)
    circuits.creer_table(db)
    gains.creer_table(db)
    return db


# ---------------------------------------------------------------- sauvegarde

COPIE = "conso-????-??-??.db.gz"


def dossier_copies(cfg):
    d = cfg["sauvegarde"]["dossier"]
    return Path(d).expanduser() if d else Path(cfg["base"]).parent / "sauvegardes"


def verifiee(chemin):
    """Base saine, qui est bien la nôtre et ne contient que des tables."""
    with contextlib.closing(sqlite3.connect(chemin)) as db:
        try:
            objets = set(db.execute("SELECT name,type FROM sqlite_master"))      # un déclencheur peut porter le nom d'une table
            return (("mesures", "table") in objets and not {"trigger", "view"} & {genre for _, genre in objets}
                    and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        except sqlite3.DatabaseError:
            return False


def recopier(source, cible):
    """Copie cohérente d'une base vers une autre, même si d'autres programmes les utilisent."""
    with contextlib.closing(sqlite3.connect(source, timeout=30)) as a, contextlib.closing(sqlite3.connect(cible, timeout=30)) as b:
        a.backup(b)


def exporter(cfg, cible):
    """Écrit une copie de la base, vérifiée et compressée."""
    with tempfile.TemporaryDirectory() as tmp:
        copie = Path(tmp) / "copie.db"
        recopier(cfg["base"], copie)
        if not verifiee(copie):
            raise ValueError("la base est abîmée : copie refusée, les anciennes sont gardées")
        with open(copie, "rb") as f, gzip.open(cible, "wb", 6) as g:
            shutil.copyfileobj(f, g)


def sauvegarder(cfg, jour=None):
    """Copie du jour ; ne touche aux anciennes qu'une fois la nouvelle en place."""
    d = dossier_copies(cfg)
    d.mkdir(exist_ok=True)                          # sans créer le parent : un disque débranché est une erreur
    cible = d / f"conso-{jour or local(time.time()).date().isoformat()}.db.gz"
    if cible.exists():
        return None
    partiel = d / f".{cible.name}.{os.urandom(6).hex()}"      # deux conteneurs ont le même numéro de processus
    try:
        exporter(cfg, partiel)
        os.replace(partiel, cible)
    finally:
        partiel.unlink(missing_ok=True)
    for vieux in sorted(d.glob(COPIE))[:-max(1, cfg["sauvegarde"]["garder"])]:
        vieux.unlink()
    return cible


def deballer(fichier, copie):
    with open(fichier, "rb") as f:
        compresse = f.read(2) == b"\x1f\x8b"
    with (gzip.open if compresse else open)(fichier, "rb") as f, open(copie, "wb") as g:
        while bloc := f.read(1 << 20):
            if g.tell() > 8 << 30 or shutil.disk_usage(Path(copie).parent).free < 500 << 20:
                raise ValueError("fichier trop gros")
            g.write(bloc)


def restaurer(cfg, fichier):
    """Remplace la base par une copie sans arrêter la collecte.

    L'ancienne est mise de côté, et ses mesures plus récentes que la copie sont conservées.
    """
    base, avant = Path(cfg["base"]), None
    with tempfile.TemporaryDirectory() as tmp:
        copie = Path(tmp) / "copie.db"
        try:
            deballer(fichier, copie)
        except (EOFError, gzip.BadGzipFile, zlib.error):
            raise ValueError("ce fichier est incomplet ou abîmé, rien n'a été changé") from None
        if not verifiee(copie):
            raise ValueError("ce fichier n'est pas une copie valable de la base, rien n'a été changé")
        ouvrir(copie).close()                       # ajoute ce qui manque à une copie plus ancienne
        if base.exists():
            avant = base.with_name(f"{base.stem}-avant-restauration-{datetime.now():%Y%m%d-%H%M%S}.db")
        if avant and verifiee(base):
            with contextlib.closing(ouvrir(base)) as db:
                vide = not any(db.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone() for t in ("mesures", "releves", "factures", "appareils"))
            recopier(base, avant)
            with verrou(base.resolve(), True):      # aucune mesure ne doit arriver entre la fusion et le remplacement
                with contextlib.closing(sqlite3.connect(copie)) as db:
                    db.execute("ATTACH ? AS ici", (str(base),))
                    with db:
                        for t in ("mesures", "tableaux", "flux"):
                            db.execute(f"INSERT OR IGNORE INTO {t} SELECT * FROM ici.{t} WHERE ts>(SELECT coalesce(max(ts),0) FROM main.{t})")
                        db.execute("DELETE FROM liaison")   # l'état du boîtier est celui d'ici, pas celui de l'ancienne machine
                        db.execute("INSERT INTO liaison(id,essai,vu,erreur,mode,souscrit) SELECT id,essai,vu,erreur,mode,souscrit FROM ici.liaison")
                recopier(copie, base)
            if vide:
                avant.unlink()
                avant = None
        else:
            for suffixe in ("", "-wal", "-shm"):    # base absente ou abîmée : on ne peut pas écrire dedans
                if Path(f"{base}{suffixe}").exists():
                    os.replace(f"{base}{suffixe}", f"{avant}{suffixe}")
            shutil.copyfile(copie, base)
    return avant


def sauver_chaque_jour(cfg):
    def boucle():
        dit = None
        while True:
            try:
                if (f := sauvegarder(cfg)):
                    print(f"Sauvegarde : {f}", flush=True)
                dit = None
            except Exception as e:                  # ne doit jamais arrêter la collecte
                if str(e) != dit:
                    print(f"Sauvegarde impossible : {e}", flush=True)
                dit = str(e)
            time.sleep(600)
    threading.Thread(target=boucle, daemon=True).start()


def etat_copies(cfg):
    d = dossier_copies(cfg)
    try:
        copies = sorted(d.glob(COPIE))
        ici = "Mobile Documents" not in str(d.resolve()) and d.exists() and d.stat().st_dev == os.stat(cfg["base"]).st_dev
        return {"date": copies[-1].name[6:16] if copies else None, "nb": len(copies), "meme_disque": ici}
    except OSError:
        return {"date": None, "nb": 0, "meme_disque": False}


# ---------------------------------------------------------------- état de la liaison

def battre(db, t, vu=None, erreur=None, mode=None, permis=None):
    """Note que la collecte tourne, son dernier contact réussi et sa panne éventuelle."""
    with db:
        db.execute("""INSERT INTO liaison(id,essai,vu,erreur,mode,souscrit) VALUES(1,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET essai=excluded.essai,
            vu=coalesce(excluded.vu,vu), erreur=excluded.erreur, mode=coalesce(excluded.mode,mode),
            souscrit=coalesce(excluded.souscrit,souscrit)""",
                   (int(t), vu and int(vu), erreur, mode, permis))


def noter(db, *a):
    """`battre` pour les boucles de fond : une base occupée ou un disque plein un instant ne doit pas les arrêter."""
    try:
        battre(db, *a)
    except Exception as e:
        print(f"État non enregistré : {e}", flush=True)


PANNES = {
    "injoignable": (T("WifiTIC injoignable"), T("Le boîtier ne répond pas sur le réseau."),
                    T("Vérifie qu'il est alimenté et que son voyant rouge est fixe (Wi-Fi connecté). Le guide ci-dessous retrouve sa nouvelle adresse si elle a changé.")),
    "tic": (T("Compteur non lu"), T("Le boîtier répond, mais il ne reçoit pas les données du Linky."),
            T("Le voyant vert du boîtier doit être fixe. S'il clignote, les deux fils venant du Linky sont à contrôler.")),
    "acces": (T("Accès refusé"), T("Le WifiTIC refuse l'identifiant ou le mot de passe."),
              T("Saisis-les à nouveau avec le guide ci-dessous.")),
    "broker": (T("Relais MQTT injoignable"), T("Le programme n'arrive pas à joindre le relais MQTT."),
               T("Le relais redémarre normalement tout seul. Si cela dure, redémarre le serveur.")),
    "base": (T("Enregistrement impossible"), T("Les mesures arrivent, mais la base de données ne peut pas être écrite."),
             T("Vérifie qu'il reste de la place sur le disque. L'enregistrement reprend tout seul dès que c'est possible.")),
    "silence": (T("WifiTIC muet"), T("Le relais MQTT fonctionne, mais le boîtier n'envoie rien."),
                T("Vérifie son alimentation, son Wi-Fi et l'envoi MQTT dans sa configuration.")),
}


def etat_liaison(l, maintenant, muets=()):
    """(niveau, titre, explication, conseil) ; `l` = (dernier essai, dernier contact, panne)."""
    if not l:
        return ("absent", T("WifiTIC non branché"), T("Aucune mesure n'a encore été reçue."),
                T("Suis le guide ci-dessous : il t'accompagne jusqu'à la première mesure."))
    essai, vu, erreur = l
    age = maintenant - vu if vu else None
    if erreur == "acces":
        return ("panne", *PANNES["acces"])
    if maintenant - essai > 150:
        return ("panne", T("Enregistrement arrêté"), T("Le programme qui lit le WifiTIC ne tourne plus."),
                T("Suis le guide ci-dessous : une fois l'adresse du boîtier vérifiée, l'enregistrement repart tout seul."))
    if erreur or age is None or age > 60:
        titre, texte_, conseil = PANNES[erreur or "silence"]
        if age is not None and age <= 120:
            return "attention", T("Reconnexion en cours"), texte_, T("Une coupure de quelques secondes est normale. {0}", conseil)
        return "panne", titre, texte_, conseil
    if muets:
        return ("attention", T("Capteur muet"), T("Le WifiTIC fonctionne, mais plus de mesure pour : {0}.", ", ".join(muets)),
                T("Vérifie l'alimentation et le Wi-Fi de ce capteur. Sa consommation est comptée avec le reste de la maison."))
    return "ok", T("WifiTIC connecté"), T("Le compteur est lu en direct et les mesures sont enregistrées."), ""


@contextlib.contextmanager
def verrou(base, seul=False):
    """Partagé par ceux qui écrivent une mesure, exclusif pendant un remplacement de la base."""
    if not base:                                    # base en mémoire
        yield
        return
    with open(f"{base}.verrou", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX if seul else fcntl.LOCK_SH)
        yield


def ecriture(db):
    return verrou(db.execute("PRAGMA database_list").fetchone()[2])


def enregistrer(db, ts, m):
    with ecriture(db), db:
        db.execute("INSERT OR REPLACE INTO mesures VALUES(?,?,?,?,?,?,?,?)",
                   (int(ts), m["total"], *m["phases"], int(m["exact"]), m["index"], m["periode"]))


def enregistrer_tableau(db, nom, ts, m):
    with ecriture(db), db:
        # Un capteur retiré peut envoyer une dernière mesure : elle ne doit pas le faire revenir.
        db.execute("INSERT OR REPLACE INTO tableaux SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM retires WHERE nom=?)",
                   (nom, int(ts), m["w"], *m["phases"], m["index"], nom))


def reprendre(db, nom):
    """Un capteur retiré puis remis compte de nouveau."""
    with ecriture(db), db:
        db.execute("DELETE FROM retires WHERE nom=?", (nom,))


def enregistrer_flux(db, nom, ts, m, genre):
    with ecriture(db), db:
        db.execute("INSERT OR REPLACE INTO flux VALUES(?,?,?,?,?,?,?,?,?)", (nom, genre, int(ts), m["w"], *m["phases"], m["plus"], m["moins"]))


def a_changer(ancien, nouveau):
    paires = zip([ancien["total"], *ancien["phases"]], [nouveau["total"], *nouveau["phases"]])
    return ancien["periode"] != nouveau["periode"] or any(abs(a - b) >= 20 for a, b in paires)


RESEAU = "Linky"


def par_linky(cfg):
    """Le Linky compte l'injection, sauf si un capteur le fait déjà."""
    return not any(t.get("genre") == "reseau" for t in cfg["tableaux"])


class Journal:
    """N'écrit que les changements, et au moins une mesure par minute."""

    def __init__(self, db, tableau=None, injection=False):
        # Sans capteur sur l'arrivée du réseau, le Linky d'un producteur en tient lieu.
        self.injection = Journal(db, {"nom": RESEAU, "genre": "reseau"}) if injection else None
        self.db, self.tableau, self.dernier, self.ecrit = db, tableau, None, 0
        self.genre = [tableau["genre"]] if tableau and est_flux(tableau) else []

    def ajouter(self, ts, m):
        if self.dernier is None or ts - self.ecrit >= 60 or a_changer(self.dernier, m):
            if self.tableau is None:
                enregistrer(self.db, ts, m)
            else:
                (enregistrer_flux if est_flux(self.tableau) else enregistrer_tableau)(self.db, self.tableau["nom"], ts, m, *self.genre)
            self.dernier, self.ecrit = m, ts
        if self.injection and m.get("injection"):
            w, index = m["injection"]
            self.injection.ajouter(ts, {"total": m["total"] - w, "w": m["total"] - w, "plus": m["index"], "moins": index, "periode": None,
                                        "phases": [p - w / m["nb"] if i < m["nb"] else 0.0 for i, p in enumerate(m["phases"])]})


class Recu:
    """Un capteur reçu en MQTT."""

    def __init__(self, db, tab):
        self.tab, self.type, self.journal = tab, connecteurs.capteur(tab), Journal(db, tab)
        self.mesures, self.presence = connecteurs.sujets(tab)
        self.vus, self.vu, self.present, self.dernier, self.erreur = {}, 0.0, False, None, 0.0

    def recevoir(self, t, sujet, contenu, garde, intervalle):
        if sujet == self.presence:
            self.present = contenu.decode("utf-8", "replace") == self.type.presence[1]
            return
        x = self.mesures[sujet]
        self.vus[x] = getattr(self.type, "decoder", connecteurs.objet)(contenu)
        if garde or t - self.vu < intervalle or (lu := self.type.lire(self.tab, x, self.vus)) is None:
            return
        self.dernier, self.vu = decoder_capteur(self.tab, *lu), t
        self.journal.ajouter(t, self.dernier)

    def maintenir(self, t):
        """Un capteur connecté peut se taire tant que rien ne change : sa dernière mesure reste vraie."""
        if self.present and self.dernier and t - max(self.vu, self.journal.ecrit) >= 60:
            self.journal.ajouter(t, self.dernier)

    def signaler(self, t, e):
        if t - self.erreur > 600:
            self.erreur = t
            print(f"{self.tab['nom']} : trame ignorée : {e}", flush=True)


def recevoir(cfg):
    """Enregistre les trames que le WifiTIC publie sur un broker MQTT."""
    try:
        import paho.mqtt.client as mqtt
    except ImportError:
        sys.exit("Installe d'abord paho-mqtt : pip install paho-mqtt")
    q, etat = cfg["mqtt"], {"vu": 0.0, "erreur": 0.0, "panne": "broker", "mode": None, "souscrit": None}
    boitier, racine = connecteurs.COMPTEURS[q["type"]], q["sujet"].strip("/")
    sujets = [f"{racine}/{x}".strip("/") for x in boitier.sujets]
    db = ouvrir(cfg["base"])
    journal = Journal(db, injection=par_linky(cfg))
    poses = {"tabs": None, "capteurs": [], "abonnes": {}}

    def installer():
        """La liste des capteurs peut changer en route ; ceux qui restent gardent leur mémoire."""
        poses["tabs"], avant = cfg["tableaux"], {json.dumps(c.tab, sort_keys=True): c for c in poses["capteurs"]}
        poses["capteurs"] = [avant.get(json.dumps(t, sort_keys=True)) or Recu(db, t) for t in poses["tabs"] if t.get("sujet")]
        for c in poses["capteurs"]:
            reprendre(db, c.tab["nom"])
        poses["abonnes"] = defaultdict(list)            # un même appareil peut mesurer plusieurs circuits
        for c in poses["capteurs"]:
            for x in {*c.mesures, c.presence} - {None}:
                poses["abonnes"][x].append(c)

    def sujets_capteurs(tabs):
        return {x for t in tabs if t.get("sujet") for m, p in [connecteurs.sujets(t)] for x in {*m, p} - {None}}

    def connecte(client, _u, _f, code, _p):
        if code.is_failure:
            print(f"Connexion MQTT refusée : {code}", flush=True)
            return
        etat["panne"] = None
        # Le module peut ajouter un / initial.
        client.subscribe([(y, 0) for x in sujets for y in (x, "/" + x)] + [(x, 0) for x in sorted(sujets_capteurs(cfg["tableaux"]))])
        print(f"À l'écoute de {', '.join(sujets)}", flush=True)

    def coupe(*_):
        etat["panne"] = "broker"

    def signaler():
        base, reglage = ouvrir(cfg["base"]), Reglage(cfg)   # une connexion SQLite par fil d'exécution
        while True:
            avant = sujets_capteurs(cfg["tableaux"])
            reglage.change()
            apres = sujets_capteurs(cfg["tableaux"])
            if apres - avant:
                client.subscribe([(x, 0) for x in sorted(apres - avant)])
            if avant - apres:
                client.unsubscribe(sorted(avant - apres))
            noter(base, time.time(), etat["vu"] or None, etat["panne"], etat["mode"], etat["souscrit"])
            time.sleep(10)

    def message(_c, _u, msg):
        t = time.time()
        if poses["tabs"] is not cfg["tableaux"]:
            installer()
        if msg.topic in poses["abonnes"]:
            for c in poses["abonnes"][msg.topic]:
                try:
                    c.recevoir(t, msg.topic, msg.payload, msg.retain, cfg["intervalle_s"])
                except Exception as e:              # une trame, même malveillante, ne doit pas arrêter la réception
                    c.signaler(t, e)
            return
        for c in poses["capteurs"]:
            try:
                c.maintenir(t)
            except Exception as e:
                c.signaler(t, e)
        if msg.retain or t - etat["vu"] < cfg["intervalle_s"]:
            return
        try:
            panne = "tic"
            d = boitier.traduire(json.loads(msg.payload), q["mode"])
            if d is None:                               # ce boîtier envoie aussi des messages sans mesure
                return
            m = decoder(d)
            panne = "base"
            journal.ajouter(t, m)
            etat.update(vu=t, panne=None, mode=m["mode"], souscrit=m["souscrit"])
        except Exception as e:
            etat["panne"] = panne
            if t - etat["erreur"] > 600:
                etat["erreur"] = t
                print(f"{'Mesure non enregistrée' if panne == 'base' else 'Trame ignorée'} : {e}", flush=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect, client.on_disconnect, client.on_message = connecte, coupe, message
    threading.Thread(target=signaler, daemon=True).start()
    if q["utilisateur"]:
        client.username_pw_set(q["utilisateur"], q["mot_de_passe"])
    client.connect_async(q["hote"], q["port"], keepalive=30)
    client.loop_forever(retry_first_connection=True)


def collecter(cfg, tours=None):
    """Interroge le module en continu sur le réseau local."""
    db = ouvrir(cfg["base"])
    journal, erreurs, battu, reglage = Journal(db, injection=par_linky(cfg)), 0, 0, Reglage(cfg)
    fils = {}

    def accorder():
        """Un fil par capteur lu sur place ; la liste peut changer en route."""
        voulus = {json.dumps(t, sort_keys=True): t for t in cfg["tableaux"] if t.get("hote")}
        for k in [k for k in fils if k not in voulus]:
            fils.pop(k).set()
        for k in voulus.keys() - fils.keys():
            fils[k] = threading.Event()
            reprendre(db, voulus[k]["nom"])
            threading.Thread(target=suivre_tableau, args=(cfg, voulus[k], fils[k]), daemon=True).start()
    print(f"Collecte vers {cfg['base']} (Ctrl+C pour arrêter)", flush=True)
    while tours is None or tours > 0:
        accorder()
        debut, lu = time.time(), False
        try:
            m = decoder(interroger(cfg))
            lu = True
            journal.ajouter(debut, m)
            if debut - battu >= 10:
                battre(db, debut, debut, None, m["mode"], m["souscrit"])
                battu = debut
            if erreurs:
                print("Lecture rétablie", flush=True)
            erreurs = 0
        except Exception as e:                      # URLError hérite d'OSError
            refus = isinstance(e, urllib.error.HTTPError) and e.code == 401
            noter(db, time.time(), None, "base" if lu else "acces" if refus else "injoignable" if isinstance(e, (OSError, http.client.HTTPException)) else "tic")
            battu = 0
            if refus:
                print("Le WifiTIC refuse l'identifiant ou le mot de passe : corrige-les dans l'interface.", flush=True)
                while tours is None and not reglage.change():       # insister ne servirait à rien
                    time.sleep(2)
            erreurs += 1
            if erreurs in (1, 10) or erreurs % 200 == 0:
                print(f"{datetime.now():%d/%m %H:%M:%S} {'enregistrement' if lu else 'lecture'} impossible ({erreurs}) : {e}", flush=True)
        if tours is not None:
            tours -= 1
        attente = min(60, cfg["intervalle_s"] * (2 ** min(erreurs, 5) if erreurs else 1))
        reglage.attendre(attente - (time.time() - debut))
    db.close()


@contextlib.contextmanager
def seul_a_collecter(cfg):
    """Vrai si aucun autre programme n'interroge déjà le boîtier pour cette base."""
    with open(f"{cfg['base']}.collecte", "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
        else:
            yield True


def tenir_collecte(cfg):
    """L'interface lit elle-même le boîtier dès que son adresse est connue, et repart après une erreur."""
    veille = False
    while True:
        if cfg["hote"] and not cfg["mqtt"]["utilisateur"]:
            with seul_a_collecter(cfg) as libre:
                if libre:
                    if not veille:
                        veiller(cfg, meteo=False)
                        veille = True
                    try:
                        collecter(cfg)
                    except (Exception, SystemExit) as e:
                        print(f"Collecte interrompue, nouvel essai : {e}", flush=True)
        time.sleep(3)


# ---------------------------------------------------------------- rattrapage

def tranches_historique(brut):
    """Fichier jour du WifiTIC -> {début de tranche de 10 min: Wh consommés}.

    Firmwares récents : JSON (puissances en W). Anciens : binaire décrit dans
    la documentation de l'API, où l'heure notée est la fin de la tranche.
    L'injection solaire est ignorée. Rend aussi True si les débuts sont
    relatifs à minuit (binaire).
    """
    out = defaultdict(float)
    if brut[:2] in (b"\x00\xfa", b"\xfa\x00"):
        ordre = ">" if brut[0] == 0 else "<"
        if len(brut) < 5 or brut[3] != 0:
            raise ValueError("ce n'est pas un fichier jour")
        for i in range(5, len(brut) - 20, 21):
            out[(brut[i] - 1) * 600] += sum(struct.unpack_from(ordre + "10H", brut, i + 1)[:9])
        return dict(out), True
    d = json.loads(brut.decode("utf-8", "replace"))
    if not isinstance(d, dict) or d.get("version", 2) not in (2, 3):
        raise ValueError("format d'historique inconnu")
    noms, series = d.get("headers") or [], d.get("data") or []
    if d.get("version", 2) == 2:
        series = [list(zip(series[0], x)) for x in series[1:]] if series else []
    for i, serie in enumerate(series):
        if i < len(noms) and any(m in str(noms[i]).lower() for m in ("production", "injection")):
            continue
        for point in serie:
            w = nombre(point[1])
            if w is not None and w >= 0:
                out[horodate(point[0])] += w / 6
    return dict(out), False


def horodate(v):
    if isinstance(v, (int, float)):
        return int(v)
    d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    return int((d if d.tzinfo else d.replace(tzinfo=PARIS)).timestamp())


def historique_jour(cfg, jour):
    n = jour.timetuple().tm_yday
    erreur = None
    for annee in (jour.year, jour.year - 1900):     # selon la version du firmware
        try:
            tranches, relatif = tranches_historique(telecharger(cfg, f"/rest/data/{annee}/{n}"))
        except (OSError, ValueError, TypeError, IndexError, struct.error) as e:
            erreur = e
            continue
        if tranches:
            base = int(datetime(jour.year, jour.month, jour.day, tzinfo=PARIS).timestamp()) if relatif else 0
            return {base + t: wh for t, wh in tranches.items()}
    if erreur:
        raise ValueError(str(erreur))
    return {}


def rattraper(db, cfg, jours=30, essais=None):
    """Comble l'énergie des interruptions ; rend (trous comblés, dont avec historique).

    Le total vient de l'index du compteur, qui continue de compter pendant la
    coupure. L'historique du WifiTIC, s'il est joignable, le répartit par
    tranches de 10 minutes ; sinon il est réparti uniformément.
    `essais` mémorise les demandes récentes, pour ne pas solliciter le module.
    """
    depuis, essais = minuit(time.time(), -jours) if jours else 0, {} if essais is None else essais
    trous, prec = [], None
    for ts, idx in db.execute("SELECT ts,idx FROM mesures WHERE ts>=? ORDER BY ts", (depuis,)):
        if prec and ts - prec[0] > TROU:
            trous.append((prec[0], ts, prec[1], idx))
        prec = (ts, idx)
    faits = dict(db.execute("SELECT DISTINCT trou, source FROM reconstitue"))
    fichiers, nb, nb_histo = {}, 0, 0
    for a, b, ia, ib in trous:
        if faits.get(a) == "historique" or (a in faits and (not cfg["hote"] or b - a < 1200)):
            continue
        debut = a + TROU                            # la grille prolonge déjà la mesure jusque-là
        wh = (ib - ia) * (b - debut) / (b - a) if ia is not None and ib is not None and ib >= ia else None
        parts = []
        if cfg["hote"] and b - a >= 1200 and time.time() - essais.get(a, 0) > 6 * 3600:
            essais[a] = time.time()
            parts = depuis_historique(cfg, debut, b, wh, fichiers)
        source = "historique" if parts else "index"
        if not parts:
            if wh is None or a in faits:
                continue
            parts = [(t, t + s, wh * s / (b - debut)) for t, s in decouper(debut, b, heure=True)]
        with db:
            db.execute("DELETE FROM reconstitue WHERE trou=?", (a,))
            db.executemany("INSERT OR REPLACE INTO reconstitue VALUES(?,?,?,?,?)", [(*p, a, source) for p in parts])
        nb += 1
        nb_histo += source == "historique"
    return nb, nb_histo


def depuis_historique(cfg, debut, fin, wh, fichiers):
    """Tranches de l'historique couvrant [debut, fin[, ou [] s'il est incomplet."""
    t = debut
    while t < fin:
        j = local(t).date()
        if j not in fichiers:
            try:
                fichiers[j] = historique_jour(cfg, j)
            except ValueError as e:
                print(f"Historique du {j:%d/%m} indisponible : {e}", flush=True)
                fichiers[j] = {}
        t = minuit(t, 1)
    parts = []
    for t, x in sorted({t: x for f in fichiers.values() for t, x in f.items()}.items()):
        x0, x1 = max(t, debut), min(t + 600, fin)
        if x1 > x0:
            parts.append((x0, x1, x * (x1 - x0) / 600))
    if sum(b - a for a, b, _ in parts) < 0.9 * (fin - debut):
        return []
    somme = sum(x for *_, x in parts)
    if wh is not None:                              # l'index du compteur fait foi pour le total
        if not somme:
            return []
        parts = [(a, b, x * wh / somme) for a, b, x in parts]
    return parts


def veiller(cfg, meteo=True):
    """Rattrape les trous en arrière-plan, sans interrompre la collecte."""
    def boucle():
        essais, derniere = {}, 0.0
        while True:
            try:
                if meteo and time.time() - derniere > 6 * 3600:
                    with contextlib.closing(ouvrir(cfg["base"])) as db:
                        actualiser_meteo(db, cfg)
                    derniere = time.time()
            except Exception as e:                  # sans météo, l'analyse reste possible
                print(f"Météo indisponible : {e}", flush=True)
            time.sleep(600)
            try:
                db = ouvrir(cfg["base"])
                try:
                    nb, histo = rattraper(db, cfg, essais=essais)
                finally:
                    db.close()
                if nb:
                    print(f"{nb} interruption(s) comblée(s), dont {histo} avec l'historique du module", flush=True)
            except Exception as e:                  # ne doit jamais arrêter la collecte
                print(f"Rattrapage impossible : {e}", flush=True)
    threading.Thread(target=boucle, daemon=True).start()


# ---------------------------------------------------------------- noms et sessions

def nommer(db, nom, v, tableau="", ancien=None, variable=None):
    """Enregistre la signature d'un appareil et le tableau où il est branché (vide : celui de la maison).

    `variable` : sa puissance change en marche ; None garde ce qu'on savait.
    """
    nom, v, tableau = str(nom).strip()[:40], [float(x) for x in v], str(tableau or "").strip()[:40]
    if not nom or len(v) != 3 or not all(0 <= x < 1e5 for x in v) or not any(v):
        raise ValueError("nom ou signature manquant")
    if nom in (FOND, RESTE, PETITS, MAISON):
        raise ValueError("ce nom est réservé")
    tableau = "" if tableau == MAISON else tableau
    if nom != ancien and db.execute("SELECT 1 FROM appareils WHERE nom=? UNION SELECT 1 FROM tableaux WHERE tableau=?", (nom, nom)).fetchone():
        raise ValueError("ce nom est déjà utilisé")
    with db:
        if ancien:
            appareils.renommer(db, ancien, nom)
        if not db.execute("UPDATE appareils SET nom=?,p1=?,p2=?,p3=?,tableau=?,variable=coalesce(?,variable) WHERE nom=?",
                          (nom, *v, tableau, variable, ancien)).rowcount:
            db.execute("INSERT INTO appareils(nom,p1,p2,p3,tableau,variable) VALUES(?,?,?,?,?,?)", (nom, *v, tableau, int(variable or 0)))


def date_csv(s):
    s = s.strip()
    for f in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"):
        try:
            return int(datetime.strptime(s, f).replace(tzinfo=PARIS).timestamp())
        except ValueError:
            pass
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return int((d if d.tzinfo else d.replace(tzinfo=PARIS)).timestamp())


def importer_sessions(db, fichier, debut, fin, kwh):
    texte = Path(fichier).read_text(encoding="utf-8-sig")
    entete = texte.splitlines()[0] if texte.strip() else ""
    sep = max(";,\t", key=entete.count)
    lignes = list(csv.DictReader(texte.splitlines(), delimiter=sep))
    if not lignes or any(c not in lignes[0] for c in (debut, fin, kwh)):
        sys.exit(f"Colonnes introuvables. Colonnes du fichier : {', '.join(lignes[0]) if lignes else 'aucune'}")
    rangs = [(date_csv(l[debut]), date_csv(l[fin]), float(l[kwh].replace(",", "."))) for l in lignes if l[kwh]]
    with db:
        db.executemany("INSERT OR REPLACE INTO sessions VALUES(?,?,?)", rangs)
    return len(rangs)


# ---------------------------------------------------------------- interface web

def watts(db, t):
    """Watts réellement facturés, d'après l'avance de l'index sur deux minutes (à 30 W près) ; None s'il n'avance pas normalement."""
    l = db.execute("SELECT ts,idx FROM mesures WHERE ts>? AND ts<=? AND idx IS NOT NULL ORDER BY ts DESC", (t - 300, t)).fetchall()
    avant = next((x for x in l if l[0][0] - x[0] >= 120), None)
    w = avant and (l[0][1] - avant[1]) * 3600 / (l[0][0] - avant[0])
    return w if w is not None and 0 <= w <= 40_000 else None


def pointe(db, debut, fin, nb):
    """Moment où une phase a été la plus chargée."""
    l = db.execute("SELECT ts,total,p1,p2,p3,exact FROM mesures WHERE ts>=? AND ts<=? ORDER BY max(p1,p2,p3) DESC,total DESC LIMIT 1", (debut, fin)).fetchone()
    return l and {"ts": l[0], "phases": (list(l[2:5]) if l[5] else caler(l[1], l[2:5], nb))[:nb]}


def usage(tableau, g, c):
    """Une utilisation d'appareil, telle que la page l'affiche."""
    return {"nom": g["nom"] if g else "", "connu": bool(g and g["connu"]), "tableau": tableau, "debut": c["debut"], "fin": c["fin"], "va": c["va"], "kwh": c["kwh"], "v": [round(x) for x in c["v"]],
            "phases": "+".join(str(i + 1) for i in actives(c["v"])), "en_cours": c["en_cours"], "doute": c["doute"], "corrige": c["corrige"], "pistes": c.get("pistes", [])}


JOURS_GARDES = 500                  # jours d'analyses gardés en mémoire, toutes périodes comprises


def fraicheur(cout):
    """Secondes pendant lesquelles une analyse sert : cinq minutes, plus si elle est longue, pour laisser respirer un petit serveur."""
    return max(300, 20 * cout)


class Interface:
    """Données servies à l'interface (dossier web) ; l'analyse se refait en arrière-plan, au plus toutes les cinq minutes."""

    def __init__(self, cfg, demo=None):
        self.cfg, self.demo, self.cache, self.signaux = cfg, demo, {}, {}
        self.recu, self.copies, self.marche = (0, None), None, (0, [])
        self.verrou, self.fil, self.histo = threading.Lock(), threading.Lock(), threading.Lock()

    def base(self):
        return contextlib.closing(ouvrir(self.cfg["base"]))

    def analyse(self, jours, au=None):
        """`au` : dernier jour d'une période passée ; sans lui, la période va jusqu'à maintenant."""
        cle = jours, au
        t, r = self.cache.get(cle, (0, None))
        if r is None:
            with self.verrou:                       # une seule analyse à la fois
                return self.cache[cle][1] if cle in self.cache else self.refaire(cle)
        if au is None and time.time() - t > fraicheur(r["calcul"]) and self.fil.acquire(blocking=False):
            threading.Thread(target=self.rafraichir, args=(cle,), daemon=True).start()
        return r

    def refaire(self, cle):
        jours, au = cle
        maintenant = au and int(datetime.strptime(au, "%Y-%m-%d").replace(tzinfo=PARIS).timestamp()) + 86400
        maintenant = maintenant and minuit(maintenant + 7200) - 1       # +2 h : le jour peut durer 23 ou 25 h
        self.alleger(cle)
        with self.base() as db:
            t, x, cout = self.signaux.get(cle, (0, None, 0))
            if time.time() - t > fraicheur(cout):
                self.signaux.pop(cle, None)         # jamais deux signaux de la même période en mémoire
                t, x = time.time(), None
                x = lire_signaux(db, jours, maintenant, tarif(historique.prix_actuel(db, self.cfg)))
                cout = time.time() - t
                self.signaux[cle] = t, x, cout
            debut = time.time()
            r = analyser(db, jours, maintenant, prix=historique.prix_actuel(db, self.cfg), signaux=x)
            r["pointe"], r["equilibre"] = pointe(db, r["debut"], r["fin"], r["nb"]), degres.phases(db, r)
            r["calcul"] = cout + time.time() - debut
        self.cache[cle] = (t, r)
        return r

    def alleger(self, cle):
        """Fait de la place pour `cle` : les périodes calculées il y a le plus longtemps sont oubliées."""
        for d in (self.cache, self.signaux):
            reste, vivante = JOURS_GARDES - cle[0], cle[1] is None
            for c, _ in sorted(list(d.items()), key=lambda x: -x[1][0]):
                if c == cle:
                    continue
                reste -= c[0] + 5
                derniere = d is self.cache and c[1] is None and not vivante     # le direct a besoin d'une analyse d'aujourd'hui
                vivante = vivante or c[1] is None
                if reste < 0 and not derniere:
                    d.pop(c, None)

    def habitudes(self):
        """Horaires appris par la plus longue analyse récente : {tableau: {nom: horaires}}."""
        out = {}
        for g in max(self.recentes(), key=lambda r: r["jours"], default={"groupes": []})["groupes"]:
            if g.get("habitude"):
                out.setdefault(g["tableau"], {})[g["nom"]] = g["habitude"]
        return out

    def durees(self):
        """Durée habituelle des appareils nommés, d'après la même analyse : {tableau: {nom: s}}."""
        out = {}
        for g in max(self.recentes(), key=lambda r: r["jours"], default={"groupes": []})["groupes"]:
            if g["connu"] and g["nb"] >= 5:
                out.setdefault(g["tableau"], {})[g["nom"]] = g["duree"]
        return out

    def recentes(self):
        """Analyses qui vont jusqu'à maintenant, les seules à décrire l'installation d'aujourd'hui."""
        return [r for (_, au), (_, r) in list(self.cache.items()) if au is None]

    def rafraichir(self, cle):
        try:
            with self.verrou:
                self.refaire(cle)
        finally:
            self.fil.release()

    def etat(self, jours, au=None):
        r = self.analyse(jours, au)
        with self.base() as db:
            premier = db.execute("SELECT min(ts) FROM mesures").fetchone()[0]
            vente = historique.revente(db)
            noeuds = {n["id"]: n for n in maison.lire(db)["noeuds"]}
            places = [n for n in noeuds.values() if n["genre"] == "appareil"]
            mesures = circuits.lire(db)
            faites, doubles, su = appareils.corrigees(db)[:30], appareils.doublons(db), savoir.lire(db)
            deduits = savoir.appris({n: len(actives(x["v"])) for n, x in appareils.lire(db).items()}, su)
            temps = degres.lire(db, r)
        champs = ("jours", "postes", "par_jour", "variations", "climat", "constats", "bilan", "fond", "nb", "exact", "prix", "tableaux",
                  "lieux", "absents", "energie", "pointe", "equilibre", "periodes")
        r = {**r, "energie": r["energie"] and {**r["energie"], "vendu": r["energie"]["injecte"] * vente if vente else None}}
        return {**{k: r[k] for k in champs}, "demo": bool(self.demo), "temps": temps, "circuits": mesures, "fond_w": r["fond_w"], "corrections": faites, "doublons": doubles, "savoir": su, "deduits": [{"type": t, "genre": str(n), "nom": nom} for t, (n, nom) in deduits.items()],
                "types": {t: list(p["phases"]) for t, p in traces.PORTRAITS.items() if not t.endswith(" ")}, "ranges": [n["nom"] for n in places],
                "places": {n["nom"]: maison.branche(n, noeuds) for n in places},
                "icones": {n["nom"]: n["icone"] for n in places if n.get("icone")}, "interrupteurs": self.interrupteurs(),
                "premier": premier and local(premier).date().isoformat(), "du": local(r["debut"]).date().isoformat(), "au": local(r["fin"] - 1).date().isoformat(),
                "groupes": [{k: g[k] for k in ("nom", "connu", "tableau", "lieu", "phases", "va", "nb", "duree", "kwh", "heures", "piste", "pistes", "sur", "indices", "v", "variable", "petit")} | {"habitude": horaires.decrire(g.get("habitude"))}
                            | {"usages": [usage(g["tableau"], g, c) for c in sorted(g["cycles"], key=lambda c: -c["debut"])[:30] if c["fin"] > r["debut"]]}
                            for g in sorted(r["groupes"], key=lambda g: -g["kwh"])[:30]]}

    def jour(self, date, jours, au=None):
        d = datetime.strptime(date, "%Y-%m-%d").date()
        debut = int(datetime(d.year, d.month, d.day, tzinfo=PARIS).timestamp())
        r, fin, pas, trous, dernier, coupe = self.analyse(jours, au), minuit(debut, 1), 120, [], None, None
        noms = r["tableaux"]
        sommes = {}
        with self.base() as db:
            for k, source in enumerate([None, *noms]):
                for p in grille(db, debut, fin, source):
                    if p is None:
                        coupe = dernier if source is None else None
                        continue
                    if source is None:
                        if coupe is not None:
                            trous.append([coupe, p[0]])
                            coupe = None
                        dernier = p[0]
                    x = sommes.setdefault((p[0] - debut) // pas, [[0, 0, 0, 0] for _ in range(1 + len(noms))])[k]
                    ph = caler(p[1], p[2], r["nb"]) if source is None and not p[3] else p[2]
                    for i in range(3):
                        x[i] += ph[i]
                    x[3] += 1
        cycles = [{**usage(g["tableau"], g, c), "alerte": anormal(g, c)}
                  for g in sorted(r["groupes"], key=lambda g: -g["kwh"])[:30]
                  for c in g["cycles"] if c["fin"] > debut and c["debut"] < fin]
        points = [[debut + k * pas, [round(v / x[0][3]) for v in x[0][:3]], [round(sum(y[:3]) / y[3]) if y[3] else 0 for y in x[1:]]]
                  for k, x in sorted(sommes.items()) if x[0][3]]
        return {"debut": debut, "fin": fin, "pas": pas, "trous": trous, "cycles": cycles, "points": points}

    def signal(self, debut, fin, tableau="", phases="1+2+3"):
        """Mesures autour d'une utilisation : [instant, VA par phase, part de l'appareil par phase], None aux interruptions.

        La part de l'appareil est ce qui dépasse le niveau d'avant son démarrage, sur les phases qu'il utilise,
        sans les autres appareils repérés pendant ce temps.
        """
        voulues = {int(x) - 1 for x in phases.split("+")}
        if not 0 <= fin - debut <= 367 * 86400 or not voulues <= {0, 1, 2}:
            raise ValueError("cette utilisation a changé entre-temps, recharge la page")
        marge = max(60, min(1800, (fin - debut) // 5))
        depuis = max(debut - marge, fin - 7 * 86400)        # une très longue utilisation : ses sept derniers jours
        vues = max(self.recentes(), key=lambda r: r["jours"], default={"nb": 3, "groupes": []})
        nb, lui, autres = vues["nb"], None, []
        for g in vues["groupes"]:
            for c in g["cycles"] if g["tableau"] == tableau else ():
                if c["debut"] == debut and set(actives(c["v"])) == voulues:
                    lui = c
                elif debut < c["debut"] < fin and voulues & set(actives(c["v"])):
                    autres.append((c["debut"] - 2 * PAS, c["fin"] + 3 * PAS, [x if i in actives(c["v"]) else 0 for i, x in enumerate(c["v"])]))
        change = lui is None or lui["variable"]             # sa puissance bouge d'elle-même : on ne peut que retrancher les autres
        with self.base() as db:
            brut = list(grille(db, depuis, fin + marge, tableau or None))
            veille = list(grille(db, debut - marge, debut, tableau or None)) if depuis > debut - marge else brut
        avant = [p for p in veille if p and p[0] < debut - PAS][-12:] or [p for p in brut if p and p[0] > fin + PAS][:12]
        # Un Linky en ampères entiers donne chaque phase à 1 A près, mais le total à 10 VA près.
        vrai = lambda p: list(caler(p[1], p[2], nb)) if not tableau and not p[3] else list(p[2])
        repos = [statistics.median(x) for x in zip(*([p[1], *p[2], *vrai(p)] for p in avant))] if avant else [0] * 7
        seule = next(iter(voulues)) if len(voulues) == 1 and not tableau else None
        points, decal, suite = [], [0, 0, 0], []
        for p in brut:
            if p is None:
                points.append(None)
                continue
            v = vrai(p)
            part = [v[i] - repos[4 + i] if i in voulues else 0 for i in range(3)]
            if seule is not None and not p[3]:
                ecart = p[2][seule] - repos[1 + seule]
                part[seule] = min(ecart + VOLT, max(ecart - VOLT, p[1] - repos[0]))
            brute, part = part, [max(0, x + d) for x, d in zip(part, decal)]
            if debut + PAS < p[0] < fin - 2 * PAS:
                niveau = [statistics.median(x) for x in zip(*suite)] if suite else part
                if sum(part) < 0.15 * sum(niveau):     # il tourne encore : c'est un autre appareil qui vient de s'arrêter
                    decal, part = [n - x for n, x in zip(niveau, brute)], niveau
                en_plus = [w for a, b, w in autres if a <= p[0] <= b]
                if en_plus and change:
                    part = [max(0, x - sum(w)) for x, *w in zip(part, *en_plus)]
                elif en_plus and suite:             # puissance fixe : il garde la sienne pendant que d'autres s'ajoutent
                    part = [min(x, n) if any(w[i] for w in en_plus) else x for i, (x, n) in enumerate(zip(part, niveau))]
                else:
                    suite = [*suite[-11:], part]
            points.append([p[0], v, part])
        # Un appareil ne change jamais de phases : chacune garde sa part du début à la fin, et il ne prend rien quand il ne tourne pas.
        encore = bool(lui and lui.get("en_cours"))
        ses = lui["v"] if lui and any(p and p[3] for p in brut) else [1] * 3       # ampères entiers : l'écart entre ses phases n'est que l'arrondi
        parts = [ses[i] / sum(ses[k] for k in voulues) if i in voulues else 0 for i in range(3)]
        plateau = not change and fin - debut >= 600
        for p in points:
            if p and (p[0] < debut or p[0] >= fin and not encore):
                p[2] = [0, 0, 0]
            elif p and len(voulues) > 1 and not plateau:
                sommes = [p[2][i] / parts[i] for i in voulues]
                milieu = statistics.median(sommes)
                total = sum(p[2]) if max(abs(x - milieu) * parts[i] for x, i in zip(sommes, voulues)) <= 1.2 * VOLT else milieu    # sinon, une phase porte autre chose
                p[2] = [total * x for x in parts]
        if plateau:
            # Puissance fixe : un plateau, ou un palier qui dure et touche toutes ses phases à la fois. Un pic bref, ou sur une seule phase, vient d'ailleurs.
            siens, bons, v = actives(lui["v"]), [p for p in points if p and p[0] >= debut and (p[0] < fin or encore)], [sum(lui["v"]) * x for x in parts]
            ecarts, pas, tenu = [], max(1, len(bons) // 700), 0
            for p in bons:
                e = [p[2][i] - v[i] for i in siens]
                ecarts.append(min(e) if min(e) > 0 else max(e) if max(e) < 0 else 0)
            for k in range(0, len(bons), pas):
                e = statistics.median(ecarts[max(0, k - 24):k + 25])       # deux minutes de part et d'autre
                if len(siens) == 1 or abs(e - tenu) > 0.65 * VOLT:         # une borne change d'ampère en ampère : moins, c'est l'arrondi du compteur
                    tenu = e
                for p in bons[k:k + pas]:
                    p[2] = [max(0, v[i] + tenu) if i in siens else 0 for i in range(3)]
        n = max(1, -(-len(points) // 700))              # une longue utilisation est lissée pour rester légère
        if n > 1:
            bords = {next((k for k, p in enumerate(points) if p and p[0] >= t), 0) for t in (debut, fin)}      # sans mêler l'avant, le pendant et l'après
            coupes = sorted({0, len(points), *bords, *(k for a in {0, *bords} for k in range(a, min([b for b in bords if b > a], default=len(points)), n))})
            groupes, points = [points[a:b] for a, b in zip(coupes, coupes[1:])], []
            for g in groupes:
                bons = [p for p in g if p]
                points += [[bons[0][0], *([sum(x) / len(bons) for x in zip(*(p[k] for p in bons))] for k in (1, 2))]] if bons else []
                points += [None] if None in g else []
        return {"debut": debut, "fin": fin, "pas": n * PAS,
                "points": [p and [p[0], [round(x) for x in p[1]], [round(x) for x in p[2]]] for p in points]}

    def liaison(self, db):
        t = time.time()
        l = db.execute("SELECT essai,vu,erreur,mode FROM liaison").fetchone()
        dernier = db.execute("SELECT max(ts) FROM mesures").fetchone()[0]
        if not l and dernier:                       # mesures d'une version qui ne notait pas l'état
            l = dernier, dernier, None, None
        noms = {x["nom"] for x in self.cfg["tableaux"]} | set(next((r["tableaux"] for r in self.recentes()), []))
        capteurs, retires = [], {n for n, in db.execute("SELECT nom FROM retires")}
        for n in sorted(noms - retires):
            x = db.execute("SELECT ts FROM tableaux WHERE tableau=? ORDER BY ts DESC LIMIT 1", (n,)).fetchone()
            x = x or db.execute("SELECT ts FROM flux WHERE nom=? ORDER BY ts DESC LIMIT 1", (n,)).fetchone()
            capteurs.append({"nom": n, "vu": x and x[0], "ok": bool(x) and t - x[0] <= TROU})
        niveau, titre, detail, conseil = etat_liaison(l and l[:3], t, [c["nom"] for c in capteurs if not c["ok"]])
        if t - self.recu[0] > 60:                   # part des dernières 24 h couverte par des mesures
            ts = [x for x, in db.execute("SELECT ts FROM mesures WHERE ts>? ORDER BY ts", (t - 86400,))]
            vus = sum(b - a for a, b in zip(ts, ts[1:] + [t]) if b - a <= TROU)
            self.copies = None if self.demo else etat_copies(self.cfg)
            self.recu = t, vus / (t - max(ts[0], t - 86400)) if ts and t > ts[0] else None
        return {"niveau": niveau, "titre": titre, "detail": detail, "conseil": conseil, "vu": l and l[1], "mode": l and l[3],
                "relais": bool(self.cfg["mqtt"]["utilisateur"]), "sujet": self.cfg["mqtt"]["sujet"], "hote": self.cfg["hote"], "utilisateur": self.cfg["utilisateur"],
                "recu": self.recu[1], "copies": self.copies, "aujourdhui": local(t).date().isoformat(), "capteurs": capteurs}

    def direct(self, trace=False):
        d = self.instant()
        if trace and "ts" in d:                 # de quoi dessiner la courbe de l'assistant dès l'ouverture
            with self.base() as db:
                d["trace"] = db.execute("SELECT ts,total FROM mesures WHERE ts>? ORDER BY ts", (d["ts"] - 180,)).fetchall()
        return d

    def instant(self):
        with self.base() as db:
            liaison, m = self.liaison(db), historique.position(db, self.cfg)
            haut = round(soleil(time.time(), *((m["latitude"], m["longitude"]) if m else ())), 1)
            l = db.execute("SELECT ts,total,p1,p2,p3,exact FROM mesures ORDER BY ts DESC LIMIT 1").fetchone()
            if not l:
                return {"liaison": liaison, "soleil": haut}
            tabs = {}
            for t in next((r["tableaux"] for r in self.recentes()), []):
                x = db.execute("SELECT ts,p1+p2+p3 FROM tableaux WHERE tableau=? ORDER BY ts DESC LIMIT 1", (t,)).fetchone()
                if x and l[0] - x[0] < TROU:
                    tabs[t] = x[1]
            permis, w = (db.execute("SELECT souscrit FROM liaison").fetchone() or (None,))[0], watts(db, l[0])
            prix = tarif(historique.prix_actuel(db, self.cfg))
            jour, niveau = prix.situer(db, l[0] - 600, l[0] + 1, False).situation(l[0]) if prix else ("", "")
            marche = [usage(n, g, c) for n, g, c in self.tournent(db, l[0])]
            forfait = prix and {"prix": prix.a(l[0]), "jour": jour, "niveau": niveau}
            flux = [{"nom": n, "genre": g, "w": w, "p": p} for n, g, w, *p in (
                db.execute("SELECT nom,genre,w,p1,p2,p3 FROM flux WHERE nom=? ORDER BY ts DESC LIMIT 1", (n,)).fetchone()
                for n, in db.execute("SELECT DISTINCT nom FROM flux WHERE ts>?", (l[0] - TROU,)).fetchall())]
        total, phases, exact = l[1], list(l[2:5]), bool(l[5])
        nb = next((r["nb"] for r in self.recentes()), 3 if any(phases[1:]) else 1)
        if not exact:
            phases = caler(total, phases, nb)
        marge = permis and {"permis": permis, "phases": phases[:nb]}    # vu par le compteur : avant d'ajouter le solaire
        if len(flux) > 1 and any(f["genre"] == "reseau" for f in flux):     # le Linky ne voit que l'énergie achetée
            phases = [max(0, sum(f["p"][i] for f in flux)) for i in range(3)]
            total = max(0, sum(f["w"] for f in flux))
        return {"ts": l[0], "total": total, "watts": w, "marge": marge, "marche": marche, "forfait": forfait, "phases": phases, "exact": exact, "tableaux": tabs, "flux": [{k: f[k] for k in ("nom", "genre", "w")} for f in flux], "heure": time.time(), "soleil": haut, "liaison": liaison}

    def nommer(self, d):
        with self.base() as db:
            nommer(db, d["nom"], d["v"], d.get("tableau"), d.get("ancien"), None if d.get("variable") is None else int(bool(d["variable"])))
            maison.suivre(db, d.get("ancien"), d["nom"], str(d.get("tableau") or "").strip()[:40])
        return self.oublier_analyse()

    def maison(self, jours, au=None):
        """L'arbre de la maison et l'énergie de la période ; il se prépare aussi avant toute mesure."""
        with self.base() as db:
            vide = not db.execute("SELECT 1 FROM mesures LIMIT 1").fetchone()
        r = None if vide else self.analyse(jours, au)
        with self.base() as db:
            x = maison.lire(db)
        return {"rev": x["rev"], "demo": bool(self.demo), **maison.repartir(x["noeuds"], r)}

    def ranger(self, d):
        with self.base() as db:
            refaire = maison.enregistrer(db, d["noeuds"], d["rev"])
        return self.oublier_analyse() if refaire else {"ok": True}

    def sauver(self):
        if self.demo:
            raise ValueError("pas de sauvegarde pour la maison fictive")
        f = sauvegarder(self.cfg)
        self.recu = 0, None
        return {"ok": True, "creee": bool(f), "sauvegardes": etat_copies(self.cfg)}

    def remplacer(self, fichier):
        with self.verrou, self.histo:
            avant = restaurer(self.cfg, fichier)
            self.cache.clear()
            self.signaux.clear()
            self.recu, self.marche = (0, None), (0, [])
        with self.base() as db:
            nb = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("mesures", "releves", "factures", "appareils")}
        return {"ok": True, "nb": nb, "avant": avant and avant.name}

    def oublier_analyse(self):
        with self.verrou:
            self.cache.clear()
            self.marche = 0, []
        return {"ok": True}

    def tournent(self, db, t):
        """Appareils en marche. Relire quelques heures prend un instant : le résultat sert quinze secondes."""
        if time.time() - self.marche[0] > 15:
            r = max(self.recentes(), key=lambda r: r["jours"], default={"groupes": []})
            longs = [(g["tableau"], g, c) for g in r["groupes"] for c in g["cycles"] if c["en_cours"]]
            L = en_marche(db, t, habitudes=self.habitudes(), longs=longs, durees=self.durees())
            for n, g, c in L:                       # en Wh comme sur la facture, au rapport déjà mesuré pour cet appareil
                c["kwh"] *= next((x["r"] for h in r["groupes"] if g and h["tableau"] == n and h["nom"] == g["nom"] for x in h["cycles"] if x.get("r")), 1)
            self.marche = time.time(), [(n, g, c if g else {**c, "pistes": self.suggerer(db, r["groupes"], n, c)}) for n, g, c in L]
        return self.marche[1]

    @staticmethod
    def suggerer(db, groupes, tableau, c):
        """Ce que pourrait être un inconnu en marche : l'avis de la dernière analyse s'il s'est déjà montré, sinon le portrait de cette seule utilisation."""
        notes = [(e, i) for i, g in enumerate(groupes) if not g["connu"] and g["tableau"] == tableau and (e := ressemble(g["v"], c["v"], 0.15)) is not None]
        if notes and groupes[min(notes)[1]]["nb"] > 1:
            return groupes[min(notes)[1]]["pistes"]
        su = savoir.lire(db)
        deduits = savoir.appris({n: len(actives(x["v"])) for n, x in appareils.lire(db).items()}, su)
        return resumer({"nom": "", "connu": False, "tableau": tableau, "v": c["v"], "cycles": [c], "variable": bool(c.get("variable"))}, c["debut"] - 1, su, deduits)["pistes"]

    def utilisation(self, tableau, debut, noms):
        """L'utilisation que la page a montrée : (nom de l'appareil ou None, utilisation)."""
        vues = [(n, g and g["nom"], c) for n, g, c in self.marche[1]]
        vues += [(g["tableau"], g["nom"] if g["connu"] else None, c) for _, r in list(self.cache.values()) for g in r["groupes"] for c in g["cycles"]]
        pres = [(abs(c["debut"] - debut), c["en_cours"], i) for i, (n, nom, c) in enumerate(vues)
                if n == tableau and nom == noms and abs(c["debut"] - debut) <= corrections.ECART]
        return vues[min(pres)[2]][2] if pres else None

    def corriger(self, d):
        """« Ce n'est pas lui » : `appareil` est le nom affiché (vide s'il est inconnu), `nom` ce que c'était (vide si on l'ignore)."""
        tableau, debut = str(d.get("tableau") or ""), int(d["debut"])
        with self.base() as db:
            if d.get("annuler"):
                with db:
                    self.defaire(db, tableau, debut)
                return self.oublier_analyse()
            affiche, nom = d.get("appareil") or None, " ".join(str(d.get("nom") or "").split())[:40]
            c = self.utilisation(tableau, debut, affiche)
            if not c:
                raise ValueError("cette utilisation a changé entre-temps, recharge la page")
            connus = {n: x["lieu"] or MAISON for n, x in appareils.lire(db).items()}
            nom, cree = next((n for n in connus if n.casefold() == nom.casefold()), nom), 0
            if nom in connus:
                self.meme_signal(db, nom, connus[nom], tableau)
            elif nom:
                nommer(db, nom, c["v"], tableau, variable=int(c["variable"]))
                rev = maison.lire(db)["rev"]
                maison.suivre(db, None, nom, tableau)
                cree = 1 + (maison.lire(db)["rev"] != rev)
            ancienne = correction(c, [k for k in corrections.lire(db) if k["tableau"] == tableau])
            refus = set(ancienne["refus"] if ancienne else ()) | ({affiche} if affiche else set())
            with db:
                corrections.poser(db, tableau, {**c, "debut": -1}, refus - {nom}, nom, cree)     # le nouvel appareil d'abord, l'ancien peut partir ensuite
                if ancienne:
                    self.defaire(db, tableau, ancienne["debut"])
                db.execute("UPDATE OR REPLACE corrections SET debut=? WHERE tableau=? AND debut=-1", (c["debut"], tableau))
        return self.oublier_analyse()

    @staticmethod
    def meme_signal(db, nom, lieu, tableau):
        """Un appareil d'un tableau équipé d'un capteur ne se cherche que dans le signal de ce capteur."""
        mesure = db.execute("SELECT 1 FROM tableaux WHERE tableau=? LIMIT 1", (lieu,)).fetchone()
        if (lieu if mesure else "") != tableau:
            raise ValueError(T("« {0} » est branché sur un autre tableau", nom))

    def fusionner(self, d):
        """« C'est le même appareil » : `nom` (ou la signature `v` d'un inconnu) rejoint `avec`. `separer` défait."""
        with self.base() as db:
            if d.get("separer"):
                with db:
                    seul = appareils.separer(db, str(d["separer"]))
                if seul:
                    with db:
                        maison.remettre(db, seul[1], str(d["separer"]), seul[0])
                return self.oublier_analyse()
            connus, avec, nom = appareils.lire(db), str(d["avec"]), d.get("nom")
            if avec not in connus or nom and nom not in connus or nom == avec:
                raise ValueError("cet appareil a changé entre-temps, recharge la page")
            lieu = connus[avec]["lieu"] or MAISON
            if nom:
                sien = connus[nom]["lieu"] or MAISON
                self.meme_signal(db, avec, lieu, sien if db.execute("SELECT 1 FROM tableaux WHERE tableau=? LIMIT 1", (sien,)).fetchone() else "")
                with db:
                    appareils.absorber(db, nom, avec, maison.retirer(db, nom))
            else:
                v = [float(x) for x in d["v"]]
                if len(v) != 3 or not all(0 <= x < 1e5 for x in v) or not any(v):
                    raise ValueError("nom ou signature manquant")
                self.meme_signal(db, avec, lieu, str(d.get("tableau") or ""))
                with db:
                    appareils.absorber_inconnu(db, avec, v, bool(d.get("variable")))
        return self.oublier_analyse()

    def apprendre(self, d):
        """« Ce n'est pas ça » : ce que l'utilisateur sait de sa maison ; `oublier` retire une réponse."""
        with self.base() as db, db:
            if d.get("oublier"):
                savoir.retirer(db, int(d["oublier"]))
            else:
                savoir.poser(db, str(d["type"]), str(d["genre"]), d.get("v"), str(d.get("tableau") or ""))
        return self.oublier_analyse()

    @staticmethod
    def defaire(db, tableau, debut):
        """Retire une correction, et l'appareil qui n'était né que d'elle."""
        if seul := corrections.retirer(db, tableau, debut):
            db.execute("DELETE FROM appareils WHERE nom=?", seul[:1])
            if seul[1] == 2:
                maison.retirer(db, seul[0])

    def oublier(self, d):
        with self.base() as db, db:
            appareils.oublier(db, d["nom"])
        return self.oublier_analyse()

    def identifier(self, d):
        temps = [float(t) for t in d["temps"]]
        if len(temps) != 3 and not (len(temps) == 7 and d.get("eteint")):
            raise ValueError("trois instants attendus")
        with self.base() as db:
            noms = [n for n, in db.execute("SELECT DISTINCT tableau FROM tableaux WHERE ts>? AND ts<=?", (temps[0] - TROU, temps[2]))]
            r = identifier(db, temps, sorted(noms), bool(d.get("eteint")))
        r["deja"] = None
        if r["etat"] == "trouve":
            groupes = next((a["groupes"] for a in self.recentes()), [])
            notes = [(e, i) for i, g in enumerate(groupes)
                     if g["tableau"] == r["tableau"] and (e := ressemble(g["v"], r["v"], 0.15)) is not None]
            if notes:
                r["deja"] = {k: groupes[min(notes)[1]][k] for k in ("nom", "connu", "nb", "v", "piste")}
        return r

    def fenetre(self, d):
        with self.base() as db:
            return circuits.fenetre(db, *circuits.bornes((d["debut"], d["fin"]), time.time()))

    def circuit(self, d):
        """Mesure un circuit que l'on vient de couper puis de rallumer, et garde le résultat s'il est net."""
        with self.base() as db:
            if d.get("oublier"):
                circuits.oublier(db, d["oublier"])
                return {"circuits": circuits.lire(db)}
            nom = circuits.propre(d["nom"])
            r = circuits.mesurer(db, *(circuits.bornes(d[k], time.time()) for k in ("avant", "coupe", "apres")))
            if r["etat"] != "instable":
                nom = circuits.garder(db, nom, d.get("dans"), r["w"])
            return {**r, "nom": nom, "circuits": circuits.lire(db)}

    def gains(self, d=None):
        """Les changements notés et ce qu'ils ont rapporté ; `d` en ajoute ou en retire un d'abord."""
        aujourdhui = local(time.time()).date().isoformat()
        with self.base() as db:
            premier = db.execute("SELECT min(ts) FROM mesures").fetchone()[0]
            premier = premier and local(premier).date().isoformat()
            if d is not None:
                if "oublier" in d:
                    gains.oublier(db, d["oublier"])
                else:
                    gains.noter(db, d, premier, aujourdhui)
            if not premier:
                return {"changements": [], "sujets": [], "complets": [], "premier": None, "aujourdhui": aujourdhui, "mini": gains.MINI}
            L, r = gains.bilans(db, self.analyse, aujourdhui), self.analyse(30)
        return {"changements": L, "sujets": [p["nom"] for p in r["postes"] if p["nom"] != RESTE], "complets": [j["jour"] for j in r["jours"] if j["complet"]],
                "premier": premier, "aujourdhui": aujourdhui, "mini": gains.MINI}

    def reperes(self, d=None):
        """Les gros postes face à des valeurs habituelles ; `d` enregistre d'abord la description du logement."""
        if d is not None:
            with self.base() as db:
                reperes.enregistrer(db, d)
        r, h = self.analyse(30), self.historique()
        with self.base() as db:
            return reperes.comparer(db, r, h)

    def historique(self):
        analyses = self.recentes()
        groupes = max(analyses, key=lambda a: a["fin"] - a["debut"])["groupes"] if analyses else []
        # Les appareils d'un tableau mesuré sont déjà comptés dans la puissance de ce tableau.
        cycles = [(g["nom"], c["debut"], c["fin"], c["va"]) for g in groupes if not g["tableau"] for c in g["cycles"]]
        with self.histo, self.base() as db:
            return {**historique.historique(db, self.cfg, time.time(), cycles), "demo": bool(self.demo)}

    def saisir(self, d):
        """Ajoute ou retire un relevé, une facture ou les tarifs."""
        with self.base() as db:
            genre = d["genre"]
            if d.get("supprimer"):
                historique.supprimer(db, genre, d["cle"])
            elif genre == "releve":
                historique.ajouter_releve(db, d["jour"], d["index"], d.get("approx", False))
            elif genre == "facture":
                historique.ajouter_facture(db, d["debut"], d["fin"], d["montant"], d.get("kwh"), d.get("energie"), d.get("abonnement"))
            elif genre == "tarifs":
                if d.get("cle"):
                    historique.tarif_depuis(db, self.cfg, d["cle"])
                else:
                    historique.enregistrer_tarifs(db, d["tarifs"])
                    if "revente" in d:
                        historique.choisir_revente(db, d["revente"])
                    if "fournisseur" in d:
                        historique.choisir_fournisseur(db, d["fournisseur"])
                self.signaux.clear()                # les coûts sont calculés en lisant le signal
                return self.oublier_analyse()
            else:
                raise ValueError("genre inconnu")
        return {"ok": True}

    def importer(self, octets, choix=None):
        try:
            with self.histo, self.base() as db:
                return {"ok": True, "message": historique.importer(db, octets, choix)}
        except imports.Inconnu as e:
            return {"ok": False, "colonnes": e.colonnes, "exemple": e.exemple}

    def lieux(self, d):
        """Communes proposées pour un nom ; seul ce nom est envoyé à Open-Meteo."""
        self.hors_demo()
        nom = str(d["nom"]).strip()[:80]
        if len(nom) < 2:
            raise ValueError("écris au moins deux lettres")
        try:
            r = lire_json(f"https://geocoding-api.open-meteo.com/v1/search?count=6&language=fr&name={quote(nom)}").get("results") or []
        except (OSError, ValueError, http.client.HTTPException) as e:
            print(f"Recherche de commune impossible : {e}", flush=True)
            raise ValueError("la recherche de communes ne répond pas, réessaie dans quelques minutes") from None
        return [{"lieu": ", ".join(x[k] for k in ("name", "admin2", "country") if x.get(k)), "latitude": round(x["latitude"], 1),
                 "longitude": round(x["longitude"], 1)} for x in r]

    def meteo(self, d):
        self.hors_demo()
        with self.histo, self.base() as db:
            historique.choisir_position(db, d.get("lieu") and d)
            try:
                nb = actualiser_meteo(db, self.cfg)
            except (OSError, KeyError, ValueError) as e:
                raise ValueError(T("lieu enregistré, mais la météo ne répond pas ({0}) ; nouvel essai dans quelques heures", str(e))) from None
        self.oublier_analyse()
        return {"ok": True, "jours": nb}

    def chercher(self, _):
        self.hors_demo()
        try:
            return {"adresses": chercher_wifitic()}
        except OSError as e:
            print(f"Recherche du WifiTIC impossible : {e}", flush=True)
            raise ValueError("La recherche est bloquée sur cette machine. Sur un Mac, autorise Terminal ou Python dans Réglages Système > "
                             "Confidentialité et sécurité > Réseau local. Sinon, saisis l'adresse à la main.") from None

    def brancher(self, d):
        """Teste l'adresse donnée ; si le boîtier répond, l'enregistre et la collecte démarre."""
        self.hors_demo()
        acces = {"hote": adresse_locale(d["hote"]), "utilisateur": str(d.get("utilisateur") or "").strip(), "mot_de_passe": str(d.get("mot_de_passe") or "")}
        # Mot de passe laissé vide : on garde l'ancien, mais jamais pour l'envoyer à une autre adresse.
        if not acces["mot_de_passe"] and [acces[k] for k in ACCES[:2]] == [self.cfg[k] for k in ACCES[:2]]:
            acces["mot_de_passe"] = self.cfg["mot_de_passe"]
        r = {"ok": True, "compteur": True}
        try:
            trame = interroger({**self.cfg, **acces})
        except urllib.error.HTTPError as e:
            return {"ok": False, "cause": "acces" if e.code == 401 else "autre"}
        except (OSError, http.client.HTTPException):
            return {"ok": False, "cause": "injoignable"}
        except ValueError:
            return {"ok": False, "cause": "autre"}
        try:
            m = decoder(trame)
            r.update(total=m["total"], phases=m["nb"])
        except ValueError:                          # le boîtier est là, c'est le Linky qui manque
            if not isinstance(trame, dict) or not any(k in trame for k in CLES_WIFITIC):
                return {"ok": False, "cause": "autre"}
            r["compteur"] = False
        try:
            ecrire_acces(self.cfg, acces)
        except (OSError, ValueError) as e:
            raise ValueError(T("le boîtier répond, mais config.json ne peut pas être modifié ({0})", str(e))) from None
        return r

    def capteurs(self):
        """Les capteurs réglés, leur dernière mesure, et ce qu'il faut pour en ajouter un."""
        t, L = time.time(), []
        with self.base() as db:
            p = db.execute("SELECT p2,p3 FROM mesures ORDER BY ts DESC LIMIT 1").fetchone()
            for c in self.cfg["tableaux"]:
                x = db.execute("SELECT ts,w FROM flux WHERE nom=? ORDER BY ts DESC LIMIT 1" if est_flux(c) else
                               "SELECT ts,w FROM tableaux WHERE tableau=? ORDER BY ts DESC LIMIT 1", (c["nom"],)).fetchone()
                L.append({"nom": c["nom"], "type": c.get("type", "shelly"), "phases": connecteurs.phases(c), "sujet": c.get("sujet"), "hote": c.get("hote"),
                          "voie": c.get("voie", 1), "origine": c.get("origine"), "energie": c.get("energie"), "vu": x and x[0], "w": x and x[1], "ok": bool(x) and t - x[0] <= TROU, "simple": not est_flux(c)})
        nb = next((r["nb"] for r in self.recentes()), 1 if p and not any(p) else 3)
        return {"demo": bool(self.demo), "serveur": bool(self.cfg["mqtt"]["utilisateur"]), "nb": nb, "liste": L}

    def capteur(self, d):
        """Ajoute un capteur, ou le retire ; `effacer` oublie aussi ses mesures."""
        self.hors_demo()
        if "retirer" in d:
            return self.retirer_capteur(str(d["retirer"]), bool(d.get("effacer")))
        nom, serveur = " ".join(str(d.get("nom") or "").split()), bool(self.cfg["mqtt"]["utilisateur"])
        if not 1 <= len(nom) <= 40:
            raise ValueError("donne un nom de 40 caractères au plus")
        if nom in (FOND, RESTE, MAISON, PETITS, "Voiture"):
            raise ValueError("ce nom est réservé")
        tab = {"nom": nom, "type": str(d.get("type"))}
        if d.get("phase") == "toutes":
            tab["phases"] = [1, 2, 3]
        else:
            tab["phase"] = int(d.get("phase") or 0)
        if d.get("voie"):
            tab["voie"] = int(d["voie"])
        if tab["type"] == "json":
            tab["champs"] = {k: str(v).strip()[:80] for k, v in (d.get("champs") or {}).items() if str(v).strip()}
        for k in ("origine", "energie"):
            if str(d.get(k) or "").strip():
                tab[k] = str(d[k]).strip()
        if tab["type"] in connecteurs.ORIGINES and connecteurs.controler({**tab, "origine": tab.get("origine", "")}):
            raise ValueError("recopie le nom exact : sans espace pour Zigbee2MQTT, et commençant par « sensor. » pour Home Assistant")
        if serveur and tab["type"] == "zigbee2mqtt" and d.get("sur_place"):
            tab["sujet"] = f"zigbee2mqtt/{tab['origine']}"     # même relais : rien à recopier
        elif serveur:
            memes = [c for c in self.cfg["tableaux"] if c.get("sujet") and c["sujet"].strip("/") == d.get("avec")]
            tab["sujet"] = memes[0]["sujet"] if memes else connecteurs.sujet_libre(nom, self.cfg["tableaux"])
        else:
            tab["hote"] = adresse_locale(d.get("hote") or "")
        if connecteurs.controler(tab) or tab["type"] == "json" and "w" not in tab["champs"]:
            raise ValueError("réglage du capteur incorrect")
        with self.base() as db:
            # L'analyse ne distinguerait plus l'appareil reconnu par le Linky et celui que mesure le capteur.
            if db.execute("SELECT 1 FROM appareils WHERE nom=? COLLATE NOCASE", (nom,)).fetchone():
                raise ValueError(T("un appareil s'appelle déjà « {0} » : choisis un autre nom, par exemple « Prise {0} »", nom))
        lu = None
        if not serveur:
            try:
                lu = lire_tableau(tab)["w"]
            except (OSError, http.client.HTTPException):
                raise ValueError("rien ne répond à cette adresse") from None
            except ValueError as e:
                raise ValueError(T("le capteur répond, mais sa mesure n'est pas utilisable ({0})", str(e))) from None

        def ajouter(x):
            tabs = x.get("tableaux", [])
            if any(c["nom"].casefold() == nom.casefold() for c in tabs):
                raise ValueError("ce nom est déjà utilisé")
            return {"tableaux": [*tabs, tab]}
        with self.base() as db:
            reprendre(db, nom)
        self.ecrire_capteurs(ajouter)
        return {"ok": True, "nom": nom, "sujet": tab.get("sujet"), "w": lu}

    def ecrire_capteurs(self, changement):
        try:
            changer_config(self.cfg, changement)
        except OSError as e:
            raise ValueError(T("config.json ne peut pas être modifié ({0})", str(e))) from None

    def retirer_capteur(self, nom, effacer):
        if not any(c["nom"] == nom and not est_flux(c) for c in self.cfg["tableaux"]):
            raise ValueError("capteur inconnu")
        self.ecrire_capteurs(lambda x: {"tableaux": [c for c in x.get("tableaux", []) if c["nom"] != nom]})
        with self.base() as db:
            with db:
                db.execute("INSERT OR IGNORE INTO retires VALUES(?)", (nom,))
                if effacer:
                    db.execute("DELETE FROM tableaux WHERE tableau=?", (nom,))
            x = maison.lire(db)
            if effacer and any(n["capteur"] == nom for n in x["noeuds"]):
                maison.enregistrer(db, [{**n, "capteur": None if n["capteur"] == nom else n["capteur"]} for n in x["noeuds"]], x["rev"])
        with self.verrou:
            self.signaux.clear()
        return self.oublier_analyse()

    def hors_demo(self):
        if self.demo:
            raise ValueError("indisponible dans la démo")

    def cles(self):
        return {d: d in outils.lire_cles(self.cfg) for d in outils.DROITS}

    def changer_cle(self, d):
        self.hors_demo()
        if d["droit"] not in outils.DROITS:
            raise ValueError("droit inconnu")
        return {"cle": outils.changer_cle(self.cfg, d["droit"], bool(d.get("revoquer"))), "cles": self.cles()}

    def alertes(self, d):
        self.hors_demo()
        return alertes.agir(self.cfg, d)

    def guetter(self):
        alertes.guetter(self.cfg, ouvrir, lambda: next((r["groupes"] for r in self.recentes()), []))

    def interrupteurs(self):
        """Appareils à commander dans la maison fictive ; rien dans une vraie installation."""
        return [{"nom": n, "marche": x["marche"]} for n, x in self.demo.items()] if self.demo else []

    def basculer(self, d):
        if not self.demo:
            raise ValueError("réservé à la démonstration")
        self.demo[d["nom"]]["marche"] = bool(d["marche"])
        return {"interrupteurs": self.interrupteurs()}


COOKIE = "__Host-conso"


def nom_local(nom):
    """Adresse IP, nom de machine ou nom en .local : rien qu'un site Internet puisse porter."""
    try:
        return bool(ipaddress.ip_address(nom))
    except ValueError:
        return "." not in nom or nom.endswith(".local")


class Serveur(ThreadingHTTPServer):
    """Le nombre de requêtes traitées en même temps est limité : au-delà, la connexion est refusée."""

    def __init__(self, *a):
        self.places = threading.BoundedSemaphore(64)
        super().__init__(*a)

    def process_request(self, request, client_address):
        if self.places.acquire(blocking=False):
            super().process_request(request, client_address)
        else:
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.places.release()


def creer_serveur(ihm, adresse, port, protege=False):
    """`protege` : derrière un relais HTTPS, rien n'est lisible sans mot de passe."""
    garde = acces.Garde(ihm.cfg) if protege else None
    fichiers = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"), "/icone.svg": ("icone.svg", "image/svg+xml"),
                "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
                **{f"/{n}.js": (f"{n}.js", "text/javascript") for n in ("app", "capteurs", "chasse", "connexion", "foyer", "gains", "guide", "langue", "pictos", "reperes", "theme", "sw")},
                **{f"/langues/{l}.json": (f"langues/{l}.json", "application/json") for l in langues.LANGUES},
                **{f"/icone-{t}.png": (f"icone-{t}.png", "image/png") for t in (180, 192, 512)}}

    class Page(BaseHTTPRequestHandler):
        timeout = 30                                # une connexion muette ne garde pas sa place

        def parse_request(self):
            """Contrôles communs à toutes les requêtes, avant de lire quoi que ce soit d'autre."""
            if not super().parse_request():
                return False
            hote, origine = self.headers.get("Host") or "", self.headers.get("Origin")
            try:
                nom, self.taille = urlsplit("//" + hote).hostname or "", int(self.headers.get("Content-Length") or 0)
                ailleurs = self.command == "POST" and origine and urlsplit(origine).netloc != hote
                if self.taille < 0 or "Transfer-Encoding" in self.headers:
                    raise ValueError
            except ValueError:
                self.close_connection = True
                self.refus("requête refusée")
                return False
            # Sans mot de passe, un nom de domaine n'a rien à faire ici : un site malveillant peut faire pointer le sien vers cette machine.
            if ailleurs or (garde is None and not nom_local(nom)):
                self.close_connection = True
                self.refus("autre site refusé", 403)
                return False
            return True

        def jeton(self):
            # À la main : la bibliothèque standard perd tout dès qu'un autre cookie est mal formé.
            for x in self.headers.get("Cookie", "").split(";"):
                nom, _, valeur = x.strip().partition("=")
                if nom == COOKIE:
                    return valeur

        def ouvert(self):
            return garde is None or garde.valide(self.jeton())

        def biscuit(self, jeton):
            self.jeton_neuf = f"{COOKIE}={jeton}; Path=/; Max-Age={acces.DUREE if jeton else 0}; Secure; HttpOnly; SameSite=Lax"
            return {"ok": True}

        def compte(self, chemin, d):
            """Connexion, déconnexion et changement de mot de passe."""
            origine = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[-1].strip()     # posé par le relais
            if chemin == "/api/connexion":
                garde.controler(d["mot"], origine)
                return self.biscuit(garde.ouvrir())
            if chemin == "/api/deconnexion":
                garde.fermer(self.jeton())
                return self.biscuit("")
            return self.biscuit(garde.changer(d["ancien"], d["nouveau"], origine))

        def encoder(self, x):
            return json.dumps(langues.traduire(x, self.headers.get("X-Langue"))).encode()

        def repondre(self, corps, code=200, genre="application/json"):
            corps = corps if isinstance(corps, bytes) else self.encoder(corps)
            self.send_response(code)
            self.send_header("Content-Type", genre + ("" if genre.startswith("image/png") else "; charset=utf-8"))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                             "form-action 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "same-origin")
            if getattr(self, "jeton_neuf", None):
                self.send_header("Set-Cookie", self.jeton_neuf)
                self.jeton_neuf = None
            self.end_headers()
            self.wfile.write(corps)

        def refus(self, e, code=400):
            self.repondre(langues.message(e, self.headers.get("X-Langue")).encode(), code, "text/plain")

        def traiter(self, f):
            try:
                corps = self.encoder(f())
            except acces.Refus as e:
                self.refus(e, e.code)
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as e:
                self.refus(e)
            except Exception:                       # le détail va au journal, pas à l'écran
                traceback.print_exc()
                self.refus(ValueError("une erreur imprévue est survenue, réessaie dans un instant"), 500)
            else:
                self.repondre(corps)

        def telecharger(self):
            if ihm.demo:
                return self.refus("base fictive")
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "base.db.gz"
                try:
                    exporter(ihm.cfg, f)
                except (OSError, ValueError, sqlite3.Error) as e:
                    return self.refus(e)
                self.send_response(200)
                self.send_header("Content-Type", "application/gzip")
                self.send_header("Content-Length", str(f.stat().st_size))
                self.send_header("Content-Disposition", f'attachment; filename="conso-{local(time.time()):%Y-%m-%d}.db.gz"')
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with open(f, "rb") as g:
                    shutil.copyfileobj(g, self.wfile)

        def recevoir_base(self, taille):
            # Ce type de contenu n'est pas accepté depuis un autre site, comme le JSON plus bas.
            if ihm.demo or self.headers.get_content_type() != "application/octet-stream" or not 0 < taille <= 4 << 30:
                self.close_connection = True
                return self.refus("envoi refusé")
            with tempfile.TemporaryDirectory() as tmp:
                f, reste = Path(tmp) / "recu", taille
                with open(f, "wb") as g:
                    while reste and (bloc := self.rfile.read(min(reste, 1 << 20))):
                        g.write(bloc)
                        reste -= len(bloc)
                if reste:
                    return self.refus("envoi interrompu, rien n'a été changé")
                try:
                    self.repondre(ihm.remplacer(f))
                except (OSError, ValueError, sqlite3.Error) as e:
                    self.refus(e)

        def do_GET(self):
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}

            def periode():
                if "du" not in q:
                    return min(366, max(1, int(q.get("jours", 30)))), None
                du, au = (datetime.strptime(q[k], "%Y-%m-%d").date() for k in ("du", "au"))
                auj = local(time.time()).date()
                au = min(au, auj)
                if not 0 <= (au - du).days <= 366:
                    raise ValueError("choisis une période dans l'ordre, d'un an au plus")
                return ((au - du).days, None) if au == auj else ((au - du).days + 1, au.isoformat())
            if u.path == "/connexion" and garde:
                return self.repondre((ICI / "web" / "connexion.html").read_bytes(), genre="text/html")
            if u.path == "/" and not self.ouvert():
                self.send_response(303)
                self.send_header("Location", "connexion")
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                return self.end_headers()
            if u.path not in fichiers and u.path != "/mcp" and not self.ouvert():
                return self.refus("connecte-toi d'abord", 401)
            if u.path in fichiers:
                nom, genre = fichiers[u.path]
                self.repondre((ICI / "web" / nom).read_bytes(), genre=genre)
            elif u.path == "/api/etat":
                self.traiter(lambda: ihm.etat(*periode()))
            elif u.path == "/api/maison":
                self.traiter(lambda: ihm.maison(*periode()))
            elif u.path == "/api/jour":
                self.traiter(lambda: ihm.jour(q["date"], *periode()))
            elif u.path == "/api/signal":
                self.traiter(lambda: ihm.signal(int(q["debut"]), int(q["fin"]), q.get("tableau", ""), q.get("phases", "1+2+3")))
            elif u.path == "/api/acces":
                self.repondre({"protege": garde is not None})
            elif u.path == "/api/cles":
                self.traiter(ihm.cles)
            elif u.path == "/api/capteurs":
                self.traiter(ihm.capteurs)
            elif u.path == "/api/reperes":
                self.traiter(ihm.reperes)
            elif u.path == "/api/gains":
                self.traiter(ihm.gains)
            elif u.path == "/api/historique":
                self.traiter(ihm.historique)
            elif u.path == "/mcp":
                self.repondre(b"POST seulement", 405, "text/plain")
            elif u.path == "/api/base":
                self.telecharger()
            elif u.path == "/api/direct":
                self.traiter(lambda: ihm.direct("trace=1" in u.query))
            else:
                self.repondre(b"introuvable", 404, "text/plain")

        def claude(self, taille):
            """Point d'accès MCP : une clé est toujours exigée, même sur la machine."""
            droit = outils.droit_de(ihm.cfg, self.headers.get("Authorization"))
            if not droit:
                self.close_connection = True
                return self.repondre("clé absente ou refusée".encode(), 401, "text/plain")
            if self.headers.get_content_type() != "application/json" or not 0 < taille <= 200000:
                self.close_connection = True
                return self.refus("requête refusée")
            try:
                r = outils.repondre(ihm, json.loads(self.rfile.read(taille)), droit)
            except (ValueError, RecursionError):
                r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "JSON illisible"}}
            except Exception:
                traceback.print_exc()
                r = {"jsonrpc": "2.0", "id": None, "error": {"code": -32603, "message": "erreur imprévue"}}
            if r is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            self.repondre(r)

        def do_POST(self):
            # Exiger du JSON empêche un autre site d'envoyer ce formulaire à notre place.
            taille = self.taille
            if self.path == "/mcp":
                return self.claude(taille)
            if self.path != "/api/connexion" and not self.ouvert():
                self.close_connection = True
                return self.refus("connecte-toi d'abord", 401)
            if garde and self.path in ("/api/connexion", "/api/deconnexion", "/api/mot-de-passe"):
                if self.headers.get_content_type() != "application/json" or not 0 < taille <= 2000:
                    self.close_connection = True
                    return self.refus("requête refusée")
                corps = self.rfile.read(taille)
                return self.traiter(lambda: self.compte(self.path, json.loads(corps)))
            if self.path == "/api/base":
                return self.recevoir_base(taille)
            u = urlsplit(self.path)
            if u.path == "/api/importer":
                if self.headers.get_content_type() != "application/octet-stream" or not 0 < taille <= 30 << 20:
                    self.close_connection = True
                    return self.refus("fichier vide ou de plus de 30 Mo")
                octets, choix = self.rfile.read(taille), {k: v[0] for k, v in parse_qs(u.query).items()}
                return self.traiter(lambda: ihm.importer(octets, choix or None))
            actions = {"/api/nommer": ihm.nommer, "/api/oublier": ihm.oublier, "/api/corriger": ihm.corriger, "/api/fusionner": ihm.fusionner, "/api/savoir": ihm.apprendre, "/api/identifier": ihm.identifier,
                       "/api/saisir": ihm.saisir, "/api/cle": ihm.changer_cle,
                       "/api/chercher": ihm.chercher, "/api/brancher": ihm.brancher, "/api/lieux": ihm.lieux, "/api/meteo": ihm.meteo,
                       "/api/interrupteur": ihm.basculer, "/api/alertes": ihm.alertes, "/api/maison": ihm.ranger,
                       "/api/fenetre": ihm.fenetre, "/api/circuit": ihm.circuit, "/api/capteur": ihm.capteur,
                       "/api/logement": ihm.reperes, "/api/gain": ihm.gains}
            if garde and (self.path in ("/api/chercher", "/api/brancher") or self.path == "/api/capteur" and not ihm.cfg["mqtt"]["utilisateur"]):
                actions = {}                        # un serveur loué n'a pas à sonder le réseau de l'hébergeur
            if self.path not in actions or self.headers.get_content_type() != "application/json" or taille > 200000:
                self.close_connection = True
                return self.refus("requête refusée")
            corps = self.rfile.read(taille)
            self.traiter(lambda: actions[self.path](json.loads(corps)))

        def log_message(self, *a):
            pass

    return Serveur((adresse, port), Page)


def suivre_meteo(cfg):
    """Sans collecte sur cette machine, l'interface tient elle-même les températures à jour."""
    while True:
        try:
            with contextlib.closing(ouvrir(cfg["base"])) as db:
                actualiser_meteo(db, cfg)
        except Exception as e:                      # rien ne doit arrêter ce fil
            print(f"Météo indisponible : {e}", flush=True)
        time.sleep(6 * 3600)


def servir(cfg, adresse, port, demo=None, protege=False):
    print(f"Interface sur http://{adresse}:{port}/", flush=True)
    ihm = Interface(cfg, demo)
    if demo is None:
        sauver_chaque_jour(cfg)
        for tache in (suivre_meteo, tenir_collecte):
            threading.Thread(target=tache, args=(cfg,), daemon=True).start()
        threading.Thread(target=ihm.guetter, daemon=True).start()
    threading.Thread(target=ihm.analyse, args=(30,), daemon=True).start()       # prête avant l'ouverture de la page
    creer_serveur(ihm, adresse, port, protege).serve_forever()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--config", default=str(ICI / "config.json"))
    c = p.add_subparsers(dest="cmd", required=True)
    c.add_parser("verifier", help="teste la connexion au WifiTIC")
    c.add_parser("collecter", help="enregistre les mesures en continu")
    q = c.add_parser("rattraper", help="comble les interruptions avec l'index et l'historique du WifiTIC")
    q.add_argument("--jours", type=int, default=30)
    c.add_parser("recevoir", help="enregistre les mesures reçues en MQTT")
    q = c.add_parser("analyser", help="classe les postes et explique les variations")
    q.add_argument("--jours", type=int, default=30)
    q = c.add_parser("servir", help="ouvre l'interface web")
    q.add_argument("--adresse", default="127.0.0.1")
    q.add_argument("--port", type=int, default=8080)
    q.add_argument("--ouvrir", action="store_true", help="ouvre aussi la page dans le navigateur")
    q.add_argument("--protege", action="store_true", help="exige un mot de passe ; à placer derrière un relais HTTPS")
    q = c.add_parser("mot-de-passe", help="crée un nouveau mot de passe pour l'interface")
    q.add_argument("--si-absent", action="store_true", help="ne fait rien s'il en existe déjà un")
    q = c.add_parser("nommer", help="donne un nom à un groupe")
    q.add_argument("groupe")
    q.add_argument("nom")
    q.add_argument("--jours", type=int, default=30)
    q = c.add_parser("importer-zaptec", help="importe un CSV de sessions de charge")
    q.add_argument("fichier")
    for o in ("debut", "fin", "kwh"):
        q.add_argument(f"--{o}", default=o, help=f"nom de la colonne (défaut : {o})")
    q = c.add_parser("importer-releves", help="importe l'historique : Enedis, EDF ou TotalEnergies (CSV, XLSX, ZIP)")
    q.add_argument("fichiers", nargs="+")
    q = c.add_parser("cle", help="crée ou révoque une clé d'accès pour Claude")
    q.add_argument("droit", choices=outils.DROITS)
    q.add_argument("--revoquer", action="store_true")
    c.add_parser("sauvegarder", help="copie la base du jour (fait aussi chaque jour automatiquement)")
    q = c.add_parser("restaurer", help="remet une copie en place")
    q.add_argument("fichier")
    a = p.parse_args(argv)
    cfg = lire_config(a.config, a.cmd in ("verifier", "collecter", "recevoir", "rattraper"))
    if a.cmd == "verifier":
        try:
            m = decoder(interroger(cfg))
        except (OSError, ValueError) as e:
            sys.exit(f"Échec : {e}")
        print(f"Connexion réussie. Mode {m['mode']}, {m['nb']} phase(s), total {va(m['total'])}")
        for i in range(m["nb"]):
            print(f"  phase {i + 1} : {va(m['phases'][i])}" + ("" if m["exact"] else " (approché)"))
        if m["index"] is None:
            print("  index absent : les kWh seront estimés")
        for tab in cfg["tableaux"]:
            if not tab.get("hote"):
                continue
            try:
                m = lire_tableau(tab)
                print(f"{tab['nom']} : {va(m['total'])}" + ("" if m["sens"] else " ; puissance négative, une pince est sans doute à l'envers"))
            except (OSError, ValueError) as e:
                print(f"{tab['nom']} : échec : {e}")
    elif a.cmd in ("collecter", "recevoir"):
        try:
            with seul_a_collecter(cfg) if a.cmd == "collecter" else contextlib.nullcontext(True) as libre:
                if not libre:
                    sys.exit("Le WifiTIC est déjà lu, sans doute par l'interface : rien d'autre à lancer.")
                veiller(cfg)
                sauver_chaque_jour(cfg)
                (collecter if a.cmd == "collecter" else recevoir)(cfg)
        except KeyboardInterrupt:
            print("\nArrêt")
    elif a.cmd == "cle":
        cle = outils.changer_cle(cfg, a.droit, a.revoquer)
        print(f"Nouvelle clé, affichée une seule fois :\n{cle}" if cle else "Clé révoquée.")
    elif a.cmd == "mot-de-passe":
        if not (a.si_absent and acces.lire(cfg)):
            print(acces.generer(cfg))
    elif a.cmd in ("sauvegarder", "restaurer"):
        try:
            if a.cmd == "sauvegarder":
                f = sauvegarder(cfg)
                print(f"Copie créée : {f}" if f else "La copie du jour existe déjà.")
            else:
                avant = restaurer(cfg, a.fichier)
                print("Copie restaurée." + (f" L'ancienne base est gardée dans {avant}" if avant else ""))
        except (OSError, EOFError, ValueError, sqlite3.Error) as e:
            sys.exit(f"Échec : {e}")
    elif a.cmd == "servir":
        try:
            if a.ouvrir:
                threading.Timer(1, webbrowser.open, (f"http://localhost:{a.port}/",)).start()
            servir(cfg, a.adresse, a.port, protege=a.protege)
        except OSError as e:
            if e.errno != errno.EADDRINUSE:
                raise
            time.sleep(1.5 if a.ouvrir else 0)      # déjà lancé : la page ouverte suffit
            print(f"Le port {a.port} est déjà utilisé, sans doute par l'interface elle-même.")
        except KeyboardInterrupt:
            print("\nArrêt")
    else:
        db = ouvrir(cfg["base"])
        if a.cmd == "analyser":
            print(texte(analyser(db, a.jours, prix=historique.prix_actuel(db, cfg))))
        elif a.cmd == "nommer":
            g = next((g for g in analyser(db, a.jours)["groupes"] if g["nom"] == a.groupe), None)
            if not g:
                sys.exit(f"Groupe {a.groupe} inconnu : lance d'abord « analyser » avec le même --jours.")
            try:
                nommer(db, a.nom, g["v"], g["lieu"], a.groupe if g["connu"] else None)
            except ValueError as e:
                sys.exit(f"Impossible : {e}")
            print(f"{a.groupe} s'appelle maintenant « {a.nom} ».")
        elif a.cmd == "importer-releves":
            for f in a.fichiers:
                try:
                    print(historique.importer(db, Path(f).read_bytes()))
                except imports.Inconnu:
                    sys.exit(f"{f} : format non reconnu ; importe-le depuis l'interface, qui permet de choisir les colonnes.")
                except (OSError, ValueError) as e:
                    sys.exit(f"{f} : {e}")
        elif a.cmd == "rattraper":
            nb, histo = rattraper(db, cfg, a.jours)
            print(f"{nb} interruption(s) comblée(s), dont {histo} avec l'historique du module.")
        else:
            print(f"{importer_sessions(db, a.fichier, a.debut, a.fin, a.kwh)} session(s) importée(s).")


if __name__ == "__main__":
    main()
