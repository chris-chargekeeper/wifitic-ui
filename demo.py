#!/usr/bin/env python3
"""Maison fictive à quatre tableaux : six semaines de mesures, puis un direct simulé.

N'utilise ni config.json ni la vraie base : tout est recréé dans demo.db.
Scénario : la résistance d'appoint de la pompe à chaleur s'est mise à tourner depuis une semaine.
"""
import argparse
import math
import os
import random
import threading
import time
from datetime import date, timedelta
from pathlib import Path

import conso
import historique
import maison
import reperes

H = 3600
JOURS = 42
BASE = Path(__file__).resolve().parent / "demo.db"
PAC, PISCINE = "PAC chauffage", "Piscine"
PRIX = {"hp": 0.21, "hc": 0.16, "heures_creuses": ["22:00-06:00"]}      # exemple, pas ton contrat
# Appareils que l'on allume et éteint depuis l'assistant d'identification.
INTERRUPTEURS = {"Clim": {"v": (650, 0, 0), "tableau": "", "marche": False},
                 "Plancha": {"v": (0, 0, 2000), "tableau": PISCINE, "marche": False},
                 "Lampe UV": {"v": (0, 80, 0), "tableau": "", "marche": False},
                 "Circuit bureau": {"v": (0, 190, 0), "tableau": "", "marche": True}}
COSPHI = {PAC: 0.92, PISCINE: 0.85, "": 0.96}
CONFIG = {**conso.DEFAUT, "base": str(BASE), "prix": PRIX}
SOLEIL, BATTERIE, RESEAU = "Panneaux solaires", "Batterie", "Réseau"
GENRES = {SOLEIL: "production", BATTERIE: "batterie", RESEAU: "reseau"}
MUETS = set()       # sources sans capteur
CAPACITE = 7000     # Wh
CHANGE = 12         # il y a douze jours, la filtration est passée de 11 à 8 heures par jour


def meteo(j):
    """Température moyenne fictive du jour j (0 = aujourd'hui)."""
    return round(6 - 2 * (j + JOURS) / JOURS + 3 * math.sin(j * 0.9) + 1.5 * math.sin(j * 2.3), 1)


def evenements(maintenant):
    """(début, durée, VA par phase, nom, tableau)"""
    alea, e = random.Random(7), []
    for j in range(-JOURS, 1):
        d = conso.minuit(maintenant, j)
        a = lambda h, m=20: int(d + h * H + alea.uniform(-m, m) * 60)
        e.append((a(3, 5), int(alea.uniform(1.6, 2.2) * H), (800, 790, 810), "eau chaude", PAC))
        if j >= -7:
            e.append((a(5, 15), int(alea.uniform(4, 6) * H), (2000, 2000, 2000), "appoint", PAC))
        e.append((d + 10 * H, (8 if j >= -CHANGE else 11) * H, (900, 0, 0), "filtration", PISCINE))
        for h in alea.sample(range(6, 23), 6):
            e.append((a(h), alea.randint(8, 16) * 60, (520, 500, 510), "forage", ""))
        e.append((a(19), alea.randint(35, 60) * 60, (0, 0, 2600), "four", ""))
        if alea.random() < 0.5:
            e.append((a(14), 25 * 60, (0, 1900, 0), "lave-linge", ""))
            e.append((a(15.5), 70 * 60, (0, 950, 0), "sèche-linge", ""))
        e.append((a(21.5), int(alea.uniform(2, 3) * H), (650, 0, 0), "clim", ""))
        if j % 3 == 0 and j < 0:
            e.append((a(20, 10) + 1800, int(alea.uniform(3, 5) * H), (3700, 3680, 3720), "voiture", ""))
    # Le forage est resté bloqué en marche il y a trois heures.
    debut = maintenant - 3 * H
    e = [x for x in e if x[3] != "forage" or x[0] + x[1] < debut - 600]
    e.append((debut, 30 * 86400, (520, 500, 510), "forage", ""))
    return sorted(e)


def puissance(actifs, t, temp, alea):
    """VA par phase de chaque tableau."""
    b = [alea.uniform(-10, 10) for _ in range(3)]
    frigo = 110 if t % 2700 < 900 else 0
    ph = {"": [190 + b[0], 150 + frigo + b[1], 170 + b[2]], PISCINE: [25, 5, 5]}
    # Compresseur à puissance variable, d'autant plus chargé qu'il fait froid.
    c = max(0.0, (18 - temp) * 45 * (1 + 0.35 * math.sin(t / 5200) + 0.15 * math.sin(t / 1700)))
    ph[PAC] = [15 + c + b[1] / 2, 15 + c + b[2] / 2, 15 + c + b[0] / 2]
    for x in actifs:
        if x[0] <= t < x[0] + x[1]:
            ph[x[4]] = [m + n for m, n in zip(ph[x[4]], x[2])]
    return ph


def soleil(t):
    """Watts produits par 6 kWc fictifs, selon l'heure et un ciel qui change chaque jour."""
    d = conso.local(t)
    h, ciel = d.hour + d.minute / 60, 0.55 + 0.45 * math.sin(d.toordinal() * 1.7)
    voile = 1 - 0.25 * (1 + math.sin(t / 900)) / 2
    return max(0.0, 5200 * math.sin(math.pi * (h - 8) / 10) * ciel * voile) if 8 < h < 18 else 0.0


# Tempo fictif : le Linky annonce la couleur du jour, qui change à 6 h.
TEMPO = {"jours": {"bleu": {"hp": 0.16, "hc": 0.13}, "blanc": {"hp": 0.19, "hc": 0.15}, "rouge": {"hp": 0.71, "hc": 0.16}}, "heures_creuses": ["22:00-06:00"]}
FORFAIT = None


def periode(t):
    if FORFAIT != "tempo":
        return None
    j, h = conso.local(t - 6 * 3600).timetuple().tm_yday, conso.local(t).hour
    return f"{'HP' if 6 <= h < 22 else 'HC'} {('ROUGE', 'BLEU', 'BLEU', 'BLANC', 'BLEU')[j % 5]}"


class Compteurs:
    def __init__(self, solaire=False):
        self.idx = {None: 43_000_000.0, PAC: 1_200_000.0, PISCINE: 400_000.0}
        self.solaire, self.charge, self.flux = solaire, 2000.0, {n: [0.0, 0.0] for n in GENRES}

    def produire(self, t, maison, secondes):
        """Flux des panneaux, de la batterie et du réseau ; `maison` : W consommés par phase."""
        prod, manque = soleil(t), sum(maison)
        bat = max(-2500, min(2500, manque - prod))
        bat = max(bat, -(CAPACITE - self.charge) * 3600 / max(1, secondes)) if bat < 0 else min(bat, self.charge * 3600 / max(1, secondes))
        self.charge -= bat * secondes / 3600
        ph = {SOLEIL: [prod / 3] * 3, BATTERIE: [bat / 3] * 3, RESEAU: [x - (prod + bat) / 3 for x in maison]}
        out = {}
        for n, v in ph.items():
            w, i = sum(v), self.flux[n]
            i[w < 0] += abs(w) * secondes / 3600
            out[n] = {"total": w, "phases": v, "w": w, "plus": round(i[0], 1), "moins": round(i[1], 1), "periode": None}
        return out

    def lire(self, ph, secondes, t=0):
        """Mesures du Linky et de chaque capteur, puis avance des index."""
        w = {n: sum(v) * COSPHI[n] for n, v in ph.items()}
        tout = [sum(v[i] for v in ph.values()) for i in range(3)]
        out = {None: {"total": sum(tout), "phases": tout, "exact": True, "index": round(self.idx[None]), "periode": periode(t)}}
        for n in (PAC, PISCINE):
            out[n] = {"total": sum(ph[n]), "phases": ph[n], "w": w[n], "exact": True, "index": round(self.idx[n], 1), "periode": None}
            self.idx[n] += w[n] * secondes / 3600
        if self.solaire:
            maison = [sum(v[i] * COSPHI[n] for n, v in ph.items()) for i in range(3)]
            flux = self.produire(t, maison, secondes)
            achat = max(0.0, flux[RESEAU]["w"])
            part = achat / (sum(maison) or 1)
            out[None].update(total=achat, phases=[x * part for x in maison])
            self.idx[None] += achat * secondes / 3600
            return {**out, **flux}
        self.idx[None] += sum(w.values()) * secondes / 3600
        return out


def passe(db, maintenant):
    """Relevés mensuels, factures et tarifs fictifs d'avant les mesures."""
    j, idx = conso.local(conso.minuit(maintenant, -JOURS)).date(), 43_000.0
    dates = [d for i in range(1, 1200) if (d := j - timedelta(i)).day == 27][:38]
    kwh_jour = {12: 62, 1: 66, 2: 58, 3: 44, 4: 30, 5: 27, 6: 31, 7: 36, 8: 37, 9: 30, 10: 34, 11: 50}
    suite = j - timedelta(1)
    for d in dates:
        idx -= (suite - d).days * kwh_jour[suite.month] * (1 - 0.0004 * (j - d).days)
        historique.ajouter_releve(db, d.isoformat(), round(idx))
        suite = d
    normale = {1: 5, 2: 6, 3: 9, 4: 12, 5: 16, 6: 20, 7: 22.5, 8: 22, 9: 18, 10: 14, 11: 9, 12: 6}
    db.executemany("INSERT OR IGNORE INTO temperatures VALUES(?,?)", [
        (d.isoformat(), round(normale[d.month] + 2 * math.sin(i * 0.37) + 1.3 * math.sin(d.year * 5 + d.month), 1))
        for i in range(1170) if (d := j - timedelta(i))])
    r = [(date.fromisoformat(a), b) for a, b in db.execute("SELECT jour,idx FROM releves ORDER BY jour")]
    for (a, x), (b, y) in zip(r[::12], r[12::12]):
        historique.ajouter_facture(db, (a + timedelta(1)).isoformat(), b.isoformat(), round((y - x) * 0.19 + 285, 2), y - x)
    historique.enregistrer_tarifs(db, [{"nom": "Heures creuses", "prix": PRIX, "abonnement": 24.5, "actuel": FORFAIT is None},
                                       {"nom": "Base", "prix": 0.20, "abonnement": 23.8},
                                       {"nom": "Tempo", "prix": TEMPO, "abonnement": 24.1, "actuel": FORFAIT == "tempo"}])
    historique.choisir_revente(db, 0.04)
    reperes.enregistrer(db, {"surface": 140, "chauffage": "pac", "piscine": 50, "chauffee": True})


N = lambda i, parent, genre, nom, capteur=None: {"id": i, "parent": parent, "genre": genre, "nom": nom, "capteur": capteur}
ARBRE = [N("m", None, "tableau", "Maison"), N("pac", None, "tableau", PAC, PAC), N("pis", None, "tableau", PISCINE, PISCINE), N("g", None, "tableau", "Garage"),
         N("cui", "m", "piece", "Cuisine"), N("ch", "m", "piece", "Chambre"), N("j", "m", "secteur", "Jardin"),
         N("f", "cui", "appareil", "Four"), N("fr", "cui", "appareil", "Frigo"), N("cl", "ch", "appareil", "Clim"),
         N("fo", "j", "appareil", "Forage"), N("fi", "pis", "appareil", "Filtration"), N("v", "g", "appareil", "Borne de recharge")]


def generer(db, maintenant, solaire=False):
    alea, evts, c = random.Random(3), evenements(maintenant), Compteurs(solaire)
    trou = (conso.minuit(maintenant, -5) + 13 * H, conso.minuit(maintenant, -5) + 16 * H)
    lignes, vus, k, actifs = {n: [] for n in (None, PAC, PISCINE, *GENRES)}, {}, 0, []
    for j in range(-JOURS, 1):
        temp = meteo(j)
        for t in range(conso.minuit(maintenant, j), min(maintenant, conso.minuit(maintenant, j + 1)), 5):
            while k < len(evts) and evts[k][0] <= t:
                actifs.append(evts[k])
                k += 1
            if t % 60 == 0:
                actifs = [e for e in actifs if t < e[0] + e[1]]
            for n, m in c.lire(puissance(actifs, t, temp, alea), 5, t).items():
                if n is None and trou[0] < t < trou[1]:
                    continue
                dernier, ecrit = vus.get(n, (None, 0))
                if dernier is None or t - ecrit >= 60 or conso.a_changer(dernier, m):
                    lignes[n].append((t, m["total"], *m["phases"], 1, m["index"], m["periode"]) if n is None
                                     else (n, GENRES[n], t, m["w"], *m["phases"], m["plus"], m["moins"]) if n in GENRES
                                     else (n, t, m["w"], *m["phases"], m["index"]))
                    vus[n] = m, t
    with db:
        db.executemany("INSERT INTO mesures VALUES(?,?,?,?,?,?,?,?)", lignes[None])
        db.executemany("INSERT INTO tableaux VALUES(?,?,?,?,?,?,?)", lignes[PAC] + lignes[PISCINE])
        db.executemany("INSERT INTO flux VALUES(?,?,?,?,?,?,?,?,?)", sum((lignes[n] for n in GENRES if n not in MUETS), []))
        db.executemany("INSERT INTO sessions VALUES(?,?,?)",
                       [(d, d + l, sum(v) * COSPHI[""] * l / 3.6e6) for d, l, v, n, _ in evts if n == "voiture"])
        db.executemany("INSERT INTO temperatures VALUES(?,?)",
                       [(conso.local(conso.minuit(maintenant, j)).date().isoformat(), meteo(j)) for j in range(-JOURS, 1)])
    conso.nommer(db, "Four", (0, 0, 2600))
    conso.nommer(db, "Filtration", (900, 0, 0), PISCINE)
    conso.rattraper(db, conso.DEFAUT, JOURS)
    jour = lambda j: conso.local(conso.minuit(maintenant, j)).date().isoformat()
    conso.gains.noter(db, {"nom": "Filtration de la piscine raccourcie", "sujet": PISCINE, "jour": jour(-CHANGE)}, jour(-JOURS), jour(0))
    conso.gains.noter(db, {"nom": "Chauffage baissé d'un degré", "sujet": PAC, "jour": jour(-3)}, jour(-JOURS), jour(0))
    maison.enregistrer(db, ARBRE, 0)
    return evts, c


def direct(evts, c):
    db, alea, avant = conso.ouvrir(BASE), random.Random(), time.time()
    while True:
        t = time.time()
        allumes = [(t, 1, x["v"], n, x["tableau"]) for n, x in INTERRUPTEURS.items() if x["marche"]]
        for n, m in c.lire(puissance(evts + allumes, t, meteo(0), alea), t - avant, t).items():
            if n is None:
                conso.enregistrer(db, t, m)
            elif n in MUETS:
                continue
            elif n in GENRES:
                conso.enregistrer_flux(db, n, t, m, GENRES[n])
            else:
                conso.enregistrer_tableau(db, n, t, m)
        conso.battre(db, t, t, None, "historique", 8000)
        avant = t
        time.sleep(3)


def main():
    global BASE, FORFAIT
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8791)))
    p.add_argument("--solaire", action="store_true", help="ajoute des panneaux et une batterie")
    p.add_argument("--injection", action="store_true", help="ajoute des panneaux sans aucun capteur : seul le Linky compte le surplus")
    p.add_argument("--tempo", action="store_true", help="forfait Tempo, avec la couleur du jour lue sur le Linky")
    a = p.parse_args()
    port = a.port
    if a.injection:
        a.solaire = True
        for n in (SOLEIL, BATTERIE):
            MUETS.add(n)
    if a.solaire:
        BASE = Path(CONFIG["base"]).with_name("demo-solaire.db")
        CONFIG["base"] = str(BASE)
    if a.tempo:
        FORFAIT, BASE = "tempo", BASE.with_name(BASE.stem + "-tempo.db")
        CONFIG["base"] = str(BASE)
    for suffixe in ("", "-wal", "-shm"):
        Path(f"{BASE}{suffixe}").unlink(missing_ok=True)
    print("Création de la maison fictive, une vingtaine de secondes...", flush=True)
    db = conso.ouvrir(BASE)
    evts, c = generer(db, int(time.time()), a.solaire)
    passe(db, int(time.time()))
    db.close()
    threading.Thread(target=direct, args=(evts, c), daemon=True).start()
    try:
        conso.servir(CONFIG, "127.0.0.1", port, demo=INTERRUPTEURS)
    except KeyboardInterrupt:
        print("\nArrêt")


if __name__ == "__main__":
    main()
