"""Tests avec une maison et un WifiTIC simulés : python3 -m unittest -v"""
import contextlib
import html
import http.client
import io
import json
import os
import re
import random
import socket
import sqlite3
import struct
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

import acces
import alertes
import analyse
import circuits
import reperes
import conso
import degres
import demo
import gains
import historique
import imports
import langues
import maison as foyer
import horaires
import savoir
import traces
import tarifs
import voiture
import outils

J0 = int(datetime(2026, 11, 2, tzinfo=conso.PARIS).timestamp())
H = 3600


def trame(app=None, amp=None, total=None, idx=1000):
    n = len(app or amp)
    phases = [{k: v[i] for k, v in (("app", app), ("iinst", amp)) if v} for i in range(n)]
    c = {"phases": phases, "counters": [{"value": idx}], "runningPeriod": "Toutes heures"}
    if total is not None:
        c["papp_g"] = total
    return {"consumption": c, "counter": {"state": "ok", "modulation": 2 if app else 1, "type": 2}}


def maison(jours):
    """(début, durée, VA par phase, nom) d'une maison plausible."""
    e = []
    for j in range(jours):
        d = J0 + j * 86400
        e.append((d + 2 * H, 3 * H, (0, 2200, 0), "ballon"))
        e.append((d + 10 * H, 6 * H, (900, 0, 0), "piscine"))
        e += [(d + h * H + 700, 600, (500, 500, 500), "forage") for h in (7, 13, 19)]
        if j % 3 == 0:
            e.append((d + 22 * H + 1300, 4 * H, (3700, 3700, 3700), "voiture"))
    return e


def remplir(db, evts, jours, historique, graine=1):
    alea, idx, prec, ecrit = random.Random(graine), 0.0, None, 0
    lignes = []
    for t in range(J0, J0 + jours * 86400, 5):
        ph = [150 + alea.gauss(0, 8) for _ in range(3)]
        for d, l, v, _ in evts:
            if d <= t < d + l:
                ph = [a + b for a, b in zip(ph, v)]
        idx += sum(ph) * 5 / 3600
        if historique:
            m = conso.decoder(trame(amp=[round(x / 230) for x in ph], total=round(sum(ph), -1), idx=int(idx)))
        else:
            m = conso.decoder(trame(app=[round(x) for x in ph], idx=int(idx)))
        if prec is None or t - ecrit >= 60 or conso.a_changer(prec, m):
            lignes.append((t, m["total"], *m["phases"], int(m["exact"]), m["index"], m["periode"]))
            prec, ecrit = m, t
    with db:
        db.executemany("INSERT INTO mesures VALUES(?,?,?,?,?,?,?,?)", lignes)


class Langues(unittest.TestCase):
    """Chaque phrase de l'interface existe dans les dix langues, avec les mêmes variables et les mêmes balises."""

    def test_completes(self):
        phrases = langues.inventaire()
        self.assertGreater(len(phrases), 500)
        marques = lambda s: sorted(re.findall(r"\{\d+\}|<[^>]+>", s))
        for l in langues.LANGUES:
            d = langues.dico(l)
            self.assertEqual([x for x in phrases if not d["phrases"].get(x)], [], l)
            self.assertEqual([x for x in langues.NOMS if not d["noms"].get(x)], [], l)
            self.assertEqual([x for x in phrases if marques(x) != marques(d["phrases"][x])], [], l)

    def test_une_fonction_par_nom(self):
        """Les scripts de l'interface partagent le même espace : un nom repris écraserait l'autre sans rien dire."""
        noms = [n for f in ("pictos", "guide", "foyer", "chasse", "reperes", "capteurs", "app") for n in re.findall(r"^(?:async )?function (\w+)", (langues.ICI / "web" / f"{f}.js").read_text(), re.M)]
        self.assertEqual({n for n in noms if noms.count(n) > 1}, set())

    def test_serveur(self):
        p = langues.T("{0} : {1} par jour depuis une semaine, contre {2} attendus à cette température.{3}",
                      "PAC {x}", langues.Chiffre("12,5 kWh"), langues.Chiffre("8,1 kWh"), "")
        self.assertTrue(p.startswith("PAC {x} : 12,5 kWh"))
        self.assertEqual(langues.traduire({"a": [p]}, None)["a"][0], p)
        en = langues.traduire({"a": [p]}, "en")["a"][0]
        self.assertIn("12.5 kWh", en)
        self.assertIn("PAC {x}", en)
        self.assertNotEqual(langues.message(ValueError("fichier trop volumineux"), "de"), "fichier trop volumineux")
        self.assertEqual(langues.message(ValueError("inconnu {"), "de"), "inconnu {")
        self.assertEqual(langues.traduire("x", "../en"), "x")


class Decodage(unittest.TestCase):
    def test_trame_reelle_triphasee(self):
        """Trame d'un vrai WifiTIC en triphasé standard, publiée par le projet AuroreVgn/wifiTIC (MIT, voir LICENCES.md)."""
        m = conso.decoder({"time": "2026-12-09T22:35:46+0100", "consumption": {
            "period": 0, "phases": [{"app": 410, "iinst": 2}, {"app": 564, "iinst": 3}, {"app": 572, "iinst": 2}],
            "runningPeriod": "Toutes heures", "counters": [{"value": 43414118}]},
            "counter": {"modulation": 2, "state": "ok", "contract": 1, "type": 2, "psous": 9, "pcoup": 9,
                        "phases": [{"voltage": 232}, {"voltage": 225}, {"voltage": 231}]}})
        self.assertEqual((m["total"], m["phases"], m["exact"], m["index"], m["mode"]), (1546, [410, 564, 572], True, 43414118, "standard"))

    def test_standard(self):
        m = conso.decoder(trame(app=[404, 561, 586]))
        self.assertEqual((m["total"], m["phases"], m["exact"]), (1551, [404, 561, 586], True))

    def test_historique(self):
        m = conso.decoder(trame(amp=[2, 3, 2], total=1550))
        self.assertEqual((m["total"], m["phases"], m["exact"]), (1550, [460, 690, 460], False))

    def test_historique_total_sur_la_phase_1(self):
        """Le boîtier réel met le total du compteur sur la phase 1 et 0 sur les deux autres."""
        d = trame(app=[1390, 0, 0], amp=[1, 1, 3])
        d["counter"]["modulation"] = 1
        m = conso.decoder(d)
        self.assertEqual((m["total"], m["phases"], m["exact"], m["mode"]), (1390, [230, 230, 690], False, "historique"))
        neuf = trame(app=[230, 230, 460], amp=[1, 1, 2], total=1320)            # version 1.6 du boîtier
        neuf["counter"]["modulation"] = 1
        m = conso.decoder(neuf)
        self.assertEqual((m["total"], m["phases"], m["exact"]), (1320, [230, 230, 460], False))
        d["counter"]["modulation"] = 2
        self.assertEqual(conso.decoder(d)["phases"], [1390, 0, 0])

    def test_ancien_format(self):
        m = conso.decoder({"phases": [{"app": 540}], "compteurs": [{"value": 13313106}], "Etat": "ok", "modulation": 1})
        self.assertEqual((m["total"], m["index"], m["mode"]), (540, 13313106, "historique"))

    def test_trames_refusees(self):
        incomplete = trame(app=[1, 2, 3])
        del incomplete["consumption"]["phases"][1]["app"]
        coupee = trame(app=[1, 2, 3])
        coupee["counter"]["state"] = "timeout"
        for d in (incomplete, coupee, [], {}):
            with self.assertRaises(ValueError):
                conso.decoder(d)


class Detection(unittest.TestCase):
    JOURS = 9

    def verifier_maison(self, historique):
        db, evts = conso.ouvrir(":memory:"), maison(self.JOURS)
        remplir(db, evts, self.JOURS, historique)
        r = conso.analyser(db, 30, J0 + self.JOURS * 86400 - 1)
        for nom, phases, puissance in (("ballon", "2", 2200), ("piscine", "1", 900),
                                       ("forage", "1+2+3", 1500), ("voiture", "1+2+3", 11100)):
            vrais = [e for e in evts if e[3] == nom]
            g = [g for g in r["groupes"] if g["phases"] == phases and abs(g["va"] - puissance) < 0.12 * puissance]
            self.assertEqual(len(g), 1, nom)
            bons = sum(any(abs(c["debut"] - e[0]) <= 30 and abs(c["fin"] - e[0] - e[1]) <= 30 for c in g[0]["cycles"]) for e in vrais)
            self.assertGreaterEqual(bons / len(vrais), 0.9, nom)
            self.assertLessEqual(g[0]["nb"], len(vrais) + 1, nom)
        attendu = sum(sum(v) * l for _, l, v, _ in evts) / 3.6e6 + 0.45 * 24 * self.JOURS
        self.assertAlmostEqual(sum(j["kwh"] for j in r["jours"]), attendu, delta=attendu * 0.03)
        return db, r

    def test_standard(self):
        self.verifier_maison(False)

    def test_historique(self):
        self.verifier_maison(True)

    def test_nommer_puis_reconnaitre(self):
        db, r = self.verifier_maison(False)
        g = next(g for g in r["groupes"] if g["phases"] == "2")
        conso.nommer(db, "Ballon <b>", g["v"])
        r = conso.analyser(db, 30, r["fin"])
        self.assertEqual(next(g for g in r["groupes"] if g["connu"])["nb"], self.JOURS)
        self.assertIn("Ballon <b>", conso.texte(r))
        with self.assertRaises(ValueError):
            conso.nommer(db, "Ballon <b>", g["v"])

    def test_alertes(self):
        evts = [e for e in maison(8) if e[3] == "forage" and e[0] < J0 + 7 * 86400]
        evts.append((J0 + 7 * 86400, 86400, (500, 500, 500), "forage bloqué"))
        db = conso.ouvrir(":memory:")
        remplir(db, evts, 8, False)
        a = conso.analyser(db, 30, J0 + 8 * 86400 - 1)["alertes"]
        self.assertTrue(any("tourne depuis" in x for x in a), a)
        self.assertTrue(any("La nuit dernière" in x for x in a), a)

    def test_interruption(self):
        db = conso.ouvrir(":memory:")
        evts = [(J0 + H, 10 * H, (0, 2000, 0), "x")]
        remplir(db, evts, 1, False)
        db.execute("DELETE FROM mesures WHERE ts>? AND ts<?", (J0 + 2 * H, J0 + 5 * H))
        r = conso.analyser(db, 30, J0 + 86400 - 1)
        self.assertTrue(all(c["fin"] - c["debut"] <= H + 120 for g in r["groupes"] for c in g["cycles"]))

    def test_vide(self):
        r = conso.analyser(conso.ouvrir(":memory:"))
        self.assertIn("Pas encore", conso.texte(r))


class Reseau(unittest.TestCase):
    def test_collecte_et_sessions(self):
        class Module(BaseHTTPRequestHandler):
            n = 0

            def do_GET(self):
                Module.n += 1
                ok = Module.n != 2
                corps = json.dumps(trame(app=[400 + 100 * Module.n, 500, 600])).encode()
                self.send_response(200 if ok else 500)
                self.end_headers()
                self.wfile.write(corps if ok else b"")

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Module)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as d:
            cfg = {**conso.DEFAUT, "hote": f"127.0.0.1:{srv.server_port}", "intervalle_s": 1.1, "base": str(Path(d) / "t.db")}
            conso.collecter(cfg, tours=3)
            db = conso.ouvrir(cfg["base"])
            self.assertEqual(db.execute("SELECT count(*) FROM mesures").fetchone()[0], 2)
            f = Path(d) / "z.csv"
            f.write_text("Début;Fin;Énergie\n02/11/2026 22:00;03/11/2026 02:00;44,4\n", encoding="utf-8")
            self.assertEqual(conso.importer_sessions(db, f, "Début", "Fin", "Énergie"), 1)
            remplir(db, maison(2), 2, False)
            js = {j["jour"]: j["voiture"] for j in conso.analyser(db, 30, J0 + 2 * 86400 - 1)["jours"]}
            self.assertAlmostEqual(js["2026-11-02"], 22.2, places=1)
            self.assertAlmostEqual(js["2026-11-03"], 22.2, places=1)
            db.close()
        srv.shutdown()
        srv.server_close()


class Rattrapage(unittest.TestCase):
    """Coupure de 9 h 20 à 15 h 40 le 2e jour : la piscine y démarre."""
    A, B = J0 + 86400 + 9 * H + 1200, J0 + 86400 + 15 * H + 2400
    EVTS = [(J0 + 86400 + 10 * H, 6 * H, (900, 0, 0), "piscine")]

    def setUp(self):
        self.db = conso.ouvrir(":memory:")
        remplir(self.db, self.EVTS, 3, False)
        self.vrai = conso.analyser(self.db, 30, J0 + 3 * 86400 - 1)["jours"]

    def tearDown(self):
        self.db.close()

    def couper(self, a, b):
        self.db.execute("DELETE FROM mesures WHERE ts>? AND ts<?", (a, b))

    def watts(self, t):
        return 450 + sum(sum(v) for d, l, v, _ in self.EVTS if d <= t < d + l)

    def servir(self, genre):
        """Module simulé ; genre : json, binaire ou panne."""
        essai, demandes = self, []

        class Module(BaseHTTPRequestHandler):
            def do_GET(self):
                demandes.append(self.path)
                annee, n = map(int, self.path.split("/")[-2:])
                base = conso.minuit(J0, n - datetime(2026, 11, 2).timetuple().tm_yday)
                if genre == "panne" or annee != (2026 if genre == "json" else 126):
                    return self.send_error(404)
                if genre == "json":
                    pts = [[base + i * 600, essai.watts(base + i * 600) * 0.9] for i in range(144)]
                    corps = json.dumps({"version": 3, "headers": ["Toutes heures", "Production"],
                                        "data": [pts, [[t, 5000] for t, _ in pts]]}).encode()
                else:
                    corps = b"\xfa\x00\x01\x00\x01" + b"".join(
                        struct.pack("<B10H", i + 1, round(essai.watts(base + i * 600) / 6), *[0] * 8, 999) for i in range(144))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(corps)

            def log_message(self, *a):
                pass

        srv = HTTPServer(("127.0.0.1", 0), Module)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return {**conso.DEFAUT, "hote": f"127.0.0.1:{srv.server_port}"}, demandes

    def kwh(self):
        return conso.analyser(self.db, 30, J0 + 3 * 86400 - 1)["jours"]

    def test_historique_json_et_binaire(self):
        for genre in ("json", "binaire"):
            with self.subTest(genre):
                self.db.execute("DELETE FROM reconstitue")
                self.couper(self.A, self.B)
                cfg, demandes = self.servir(genre)
                self.assertEqual(conso.rattraper(self.db, cfg, 0), (1, 1))
                parts = self.db.execute("SELECT debut,wh*3600/(fin-debut) FROM reconstitue ORDER BY debut").fetchall()
                self.assertLess(parts[0][1], 600)               # avant 10 h : le fond seul
                self.assertGreater(parts[-1][1], 1200)          # ensuite : la piscine
                n = len(demandes)
                self.assertEqual(conso.rattraper(self.db, cfg, 0), (0, 0))
                self.assertEqual(len(demandes), n)
                j = self.kwh()[1]
                self.assertFalse(j["partiel"])
                self.assertAlmostEqual(j["kwh"], self.vrai[1]["kwh"], delta=0.1)

    def test_coupure_a_minuit(self):
        self.couper(J0 + 86400 - 2 * H, J0 + 86400 + 3 * H)
        cfg, _ = self.servir("json")
        self.assertEqual(conso.rattraper(self.db, cfg, 0), (1, 1))
        for obtenu, vrai in zip(self.kwh(), self.vrai):
            self.assertAlmostEqual(obtenu["kwh"], vrai["kwh"], delta=0.15)

    def test_sans_historique_puis_retour_du_module(self):
        self.couper(self.A, self.B)
        self.assertEqual(conso.rattraper(self.db, dict(conso.DEFAUT), 0), (1, 0))
        j = self.kwh()[1]
        self.assertTrue(j["partiel"])
        self.assertAlmostEqual(j["kwh"], self.vrai[1]["kwh"], delta=0.1)
        panne, demandes = self.servir("panne")
        essais = {}
        self.assertEqual(conso.rattraper(self.db, panne, 0, essais), (0, 0))
        n = len(demandes)
        conso.rattraper(self.db, panne, 0, essais)
        self.assertEqual(len(demandes), n)                      # pas d'insistance
        cfg, _ = self.servir("json")
        self.assertEqual(conso.rattraper(self.db, cfg, 0), (1, 1))

    def test_detection_non_faussee(self):
        self.couper(self.A, self.B)
        cfg, _ = self.servir("json")
        conso.rattraper(self.db, cfg, 0)
        r = conso.analyser(self.db, 30, J0 + 3 * 86400 - 1)
        self.assertFalse(any(c["debut"] < self.B and c["fin"] > self.A + conso.TROU for g in r["groupes"] for c in g["cycles"]))
        self.assertGreater(sum(j["refait"] for j in r["jours"]), 0.5)


class InterfaceWeb(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "t.db")}
        db = conso.ouvrir(cfg["base"])
        maintenant = conso.time.time()
        decalage = conso.minuit(maintenant, -2) - J0
        remplir(db, [(J0 + 2 * H, H, (0, 2200, 0), "x"), (J0 + 26 * H, H, (0, 2200, 0), "x")], 2, False)
        with db:
            db.execute("DELETE FROM mesures WHERE ts>? AND ts<?", (J0 + 8 * H, J0 + 10 * H))
            db.execute("UPDATE mesures SET ts=-(ts+?)", (decalage,))
            db.execute("UPDATE mesures SET ts=-ts")
        db.close()
        self.date = conso.local(J0 + decalage).date().isoformat()
        srv = conso.creer_serveur(conso.Interface(cfg), "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}"

    def lire(self, chemin, corps=None, genre="application/json"):
        req = urllib.request.Request(self.url + chemin, corps and corps.encode(), {"Content-Type": genre} if corps else {})
        with urllib.request.urlopen(req, timeout=20) as rep:
            return json.loads(rep.read())

    def test_page_reperes(self):
        self.assertEqual(self.lire("/api/reperes")["logement"]["surface"], None)
        r = self.lire("/api/logement", json.dumps({"surface": 120, "chauffage": "radiateurs"}))
        self.assertEqual((r["logement"]["surface"], r["logement"]["chauffage"]), (120, "radiateurs"))
        self.assertIn("chauffage", [x["genre"] for x in r["lignes"]])
        self.refuse(400, "/api/logement", json.dumps({"surface": 1}))
        r = self.lire("/api/logement", json.dumps({"borne": True, "km": "15 000", "panneaux": True, "batterie": True}))
        self.assertEqual((r["logement"]["km"], len(r["notes"])), (15000, 2))
        r = self.lire("/api/logement", json.dumps({"borne": False, "km": "15000"}))
        self.assertEqual((r["logement"]["km"], r["voiture"], r["notes"]), (None, None, []))

    def refuse(self, code, *a):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.lire(*a)
        e.exception.close()
        self.assertEqual(e.exception.code, code)

    def test_application_installable(self):
        for chemin, genre in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css"), ("/icone-512.png", "image/png")):
            with urllib.request.urlopen(self.url + chemin, timeout=5) as r:
                self.assertTrue(r.headers["Content-Type"].startswith(genre), chemin)
                self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        icones = {i["src"] for i in self.lire("/manifest.webmanifest")["icons"]}
        with urllib.request.urlopen(self.url + "/sw.js", timeout=5) as r:
            garde = {x for x in re.findall(r"'([\w.-]+\.\w+)'", r.read().decode().split("];")[0])}
        for f in icones | garde:                                     # tout ce que l'application annonce existe
            with urllib.request.urlopen(f"{self.url}/{f}", timeout=5) as r:
                self.assertEqual(r.status, 200)
        self.refuse(404, "/../conso.db")
        self.refuse(404, "/web/app.js")

    def test_parcours(self):
        e = self.lire("/api/etat?jours=7")
        self.assertEqual([(g["nom"], g["phases"], g["nb"]) for g in e["groupes"]], [("G1", "2", 2)])
        j = self.lire(f"/api/jour?date={self.date}&jours=7")
        self.assertEqual((len(j["cycles"]), len(j["trous"])), (1, 1))
        self.assertAlmostEqual(self.lire("/api/direct")["total"], 450, delta=60)
        corps = json.dumps({"ancien": None, "v": e["groupes"][0]["v"], "nom": "Ballon"})
        self.lire("/api/nommer", corps)
        g = self.lire("/api/etat?jours=7")["groupes"][0]
        self.assertEqual((g["nom"], g["connu"]), ("Ballon", True))
        self.refuse(400, "/api/nommer", corps)                      # nom déjà pris
        self.lire("/api/nommer", json.dumps({"ancien": "Ballon", "v": g["v"], "nom": "Eau chaude"}))
        self.assertEqual(self.lire("/api/etat?jours=7")["groupes"][0]["nom"], "Eau chaude")

    def test_ma_maison(self):
        x = self.lire("/api/maison?jours=7")
        self.assertGreater(x["kwh"], 0)
        self.lire("/api/maison", json.dumps({"rev": 0, "noeuds": [MaMaison.N("m", None, "tableau", "Annexe")]}))
        g = self.lire("/api/etat?jours=7")["groupes"][0]
        self.lire("/api/nommer", json.dumps({"nom": "Clim", "v": g["v"], "tableau": "Annexe"}))
        x = self.lire("/api/maison?jours=7")
        self.assertEqual([(n["nom"], round(n["kwh"], 6)) for n in x["noeuds"]], [(n, round(x["noeuds"][1]["kwh"], 6)) for n in ("Annexe", "Clim")])
        self.assertGreater(x["noeuds"][0]["kwh"], 1)
        self.assertEqual(self.lire("/api/etat?jours=7")["ranges"], ["Clim"])
        with self.assertRaises(urllib.error.HTTPError):
            self.lire("/api/maison", json.dumps({"rev": 0, "noeuds": []}))

    def test_changer_de_tableau_puis_oublier(self):
        g = self.lire("/api/etat?jours=7")["groupes"][0]
        self.lire("/api/nommer", json.dumps({"nom": "Clim", "v": g["v"], "tableau": "Maison"}))
        avant = self.lire("/api/etat?jours=7")
        self.assertEqual([x["nom"] for x in avant["lieux"]], ["Maison"])
        self.lire("/api/nommer", json.dumps({"ancien": "Clim", "nom": "Clim", "v": g["v"], "tableau": "Annexe"}))
        apres = self.lire("/api/etat?jours=7")
        self.assertEqual(apres["groupes"][0]["lieu"], "Annexe")
        x = {l["nom"]: l["kwh"] for l in apres["lieux"]}
        clim = next(p["kwh"] for p in apres["postes"] if p["nom"] == "Clim")
        self.assertAlmostEqual(x["Annexe"], clim, places=3)
        self.assertAlmostEqual(sum(x.values()), avant["lieux"][0]["kwh"], places=3)
        self.lire("/api/oublier", '{"nom":"Clim"}')
        self.assertFalse(self.lire("/api/etat?jours=7")["groupes"][0]["connu"])

    def test_renommer_ne_relit_pas_le_signal(self):
        avant = self.lire("/api/etat?jours=7")
        vrai, conso.lire_signaux = conso.lire_signaux, None         # une relecture échouerait
        self.addCleanup(setattr, conso, "lire_signaux", vrai)
        self.lire("/api/nommer", json.dumps({"nom": "Clim", "v": avant["groupes"][0]["v"], "tableau": "Annexe"}))
        apres = self.lire("/api/etat?jours=7")
        self.assertEqual(apres["groupes"][0]["nom"], "Clim")
        self.assertEqual([j["kwh"] for j in apres["jours"]], [j["kwh"] for j in avant["jours"]])

    def test_requetes_refusees(self):
        self.refuse(400, "/api/interrupteur", '{"nom":"Clim","marche":true}')      # hors démonstration
        self.refuse(400, "/api/identifier", '{"temps":[1,2]}')
        self.refuse(400, "/api/nommer", '{"nom":"Maison","v":[1,2,3]}')
        self.refuse(400, "/api/nommer", '{"nom":"x","v":[1,2,3]}', "text/plain")
        self.refuse(400, "/api/nommer", '{"nom":"","v":[1,2,3]}')
        self.refuse(400, "/api/jour?date=hier")
        self.refuse(404, "/config.json")


class Assistant(unittest.TestCase):
    """Un appareil tourne, s'arrête à 60 s, repart à 120 s ; un autre change parfois en même temps."""

    def essai(self, v, tableau="", perturbe=False, historique=False):
        db, alea = conso.ouvrir(":memory:"), random.Random(5)
        for t in range(J0 - 200, J0 + 181, 3):
            tab = [20 + alea.uniform(-3, 3)] * 3
            ph = [180 + alea.uniform(-8, 8) for _ in range(3)]
            if not J0 + 60 <= t < J0 + 120:
                if tableau:
                    tab = [a + b for a, b in zip(tab, v)]
                else:
                    ph = [a + b for a, b in zip(ph, v)]
            if perturbe and t >= J0 + 125:
                ph[1] += 1500
            tout = [a + b for a, b in zip(ph, tab)]
            m = conso.decoder(trame(amp=[round(x / 230) for x in tout], total=round(sum(tout), -1)) if historique
                              else trame(app=[round(x) for x in tout]))
            conso.enregistrer(db, t, m)
            if t < J0 + 178:                                        # capteur un peu en retard
                conso.enregistrer_tableau(db, "Piscine", t, {"w": sum(tab), "phases": tab, "index": None})
        return analyse.identifier(db, [J0 + 50, J0 + 100, J0 + 180], ["Piscine"])

    def test_sur_la_maison(self):
        r = self.essai((650, 0, 0))
        self.assertEqual((r["etat"], r["tableau"], r["phases"], r["suivi"]), ("trouve", "", "1", True))
        self.assertAlmostEqual(r["va"], 650, delta=30)

    def test_sur_un_tableau_mesure(self):
        r = self.essai((0, 0, 2000), "Piscine")
        self.assertEqual((r["etat"], r["tableau"], r["phases"]), ("trouve", "Piscine", "3"))

    def test_tic_historique(self):
        r = self.essai((700, 700, 700), historique=True)
        self.assertEqual((r["etat"], r["phases"]), ("trouve", "1+2+3"))
        self.assertAlmostEqual(r["va"], 2100, delta=150)

    def test_faible_perturbe_ou_absent(self):
        r = self.essai((0, 80, 0))
        self.assertEqual((r["etat"], r["suivi"]), ("trouve", False))
        self.assertEqual(self.essai((650, 0, 0), perturbe=True)["etat"], "instable")
        self.assertEqual(self.essai((0, 0, 0))["etat"], "rien")

    def test_petites_lumieres(self):
        """Le total permet de voir bien moins qu'un ampère, sans rien inventer dans une maison qui varie."""
        def essai(va, graine, bruit=18):
            db, alea = conso.ouvrir(":memory:"), random.Random(graine)
            for t in range(J0, J0 + 200, 5):
                on = 80 <= t - J0 < 115
                total = 1390 + alea.gauss(0, bruit) + (va if on else 0)
                conso.enregistrer(db, t, conso.decoder(trame(amp=[1, 1, 3], total=round(total, -1))))
            r = analyse.identifier(db, [J0 + 75, J0 + 110, J0 + 150], [], True)
            db.close()
            return r
        r = [essai(80, g) for g in range(60)]
        self.assertGreater(sum(x["etat"] == "trouve" for x in r), 50)
        self.assertFalse(any(x.get("suivi") for x in r))
        self.assertAlmostEqual(sum(x["va"] for x in r if x["etat"] == "trouve") / sum(x["etat"] == "trouve" for x in r), 80, delta=12)
        self.assertLessEqual(sum(essai(0, g)["etat"] == "trouve" for g in range(200)), 2)
        self.assertGreaterEqual(essai(15, 1)["limite"], 30)

    def test_trois_allumages(self):
        """Répéter l'allumage fait ressortir un luminaire de 40 VA d'une maison qui varie."""
        def essai(va, graine):
            db, alea = conso.ouvrir(":memory:"), random.Random(graine)
            for t in range(J0, J0 + 260, 5):
                on = (t - J0) // 25 in (3, 5, 7)
                conso.enregistrer(db, t, conso.decoder(trame(amp=[1, 1, 3], total=round(1390 + alea.gauss(0, 18) + (va if on else 0), -1))))
            r = analyse.identifier(db, [J0 + 73 + 25 * i for i in range(7)], [], True)
            db.close()
            return r
        r = [x for g in range(60) if (x := essai(40, g))["etat"] == "trouve"]
        self.assertGreater(len(r), 48)
        self.assertAlmostEqual(sum(x["va"] for x in r) / len(r), 40, delta=6)
        self.assertLessEqual(sum(essai(0, g)["etat"] == "trouve" for g in range(200)), 5)
        self.assertEqual((essai(1000, 1)["suivi"], essai(1000, 1)["etat"]), (True, "trouve"))

    def test_phases_calees_sur_le_total(self):
        """Un Linky en ampères entiers tronque chaque phase : le total, lui, est juste."""
        for total, ph, nb in ((1270, (0, 230, 460), 3), (690, (0, 230, 460), 3), (400, (230, 0, 0), 1), (150, (0, 0, 0), 3), (3000, (230, 230, 230), 3)):
            x = analyse.caler(total, ph, nb)
            self.assertAlmostEqual(sum(x), total)
            if nb == 1:
                self.assertEqual(x[1:], [0, 0])
        self.assertEqual([round(x) for x in analyse.caler(1270, (0, 230, 460))], [193, 423, 653])

    def test_depart_eteint(self):
        """L'assistant part d'un appareil éteint : allumé, puis éteint de nouveau."""
        db = conso.ouvrir(":memory:")
        for t in range(J0, J0 + 200, 2):
            conso.enregistrer(db, t, conso.decoder(trame(app=[150, 150 + (1200 if 75 <= t - J0 < 120 else 0), 150])))
        r = analyse.identifier(db, [J0 + 60, J0 + 110, J0 + 160], [], True)
        self.assertEqual((r["etat"], r["phases"]), ("trouve", "2"))
        self.assertAlmostEqual(r["va"], 1200, delta=30)
        self.assertEqual(analyse.identifier(db, [J0 + 60, J0 + 110, J0 + 160], [])["etat"], "rien")

    def test_mesures_interrompues(self):
        with self.assertRaises(ValueError):
            analyse.identifier(conso.ouvrir(":memory:"), [J0, J0 + 60, J0 + 120], [])


class Sauvegarde(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d = Path(d.name)
        self.cfg = {**conso.DEFAUT, "base": str(self.d / "conso.db"), "sauvegarde": {"dossier": "", "garder": 3}}
        self.db = conso.ouvrir(self.cfg["base"])
        self.addCleanup(self.db.close)
        self.mesurer(1)

    def mesurer(self, ts):
        conso.enregistrer(self.db, ts, {"total": 1, "phases": [1, 0, 0], "exact": True, "index": None, "periode": None})

    def test_copie_et_restauration(self):
        f = conso.sauvegarder(self.cfg)                          # base ouverte, écritures encore dans le journal WAL
        self.assertIsNone(conso.sauvegarder(self.cfg))           # une seule par jour
        self.assertEqual([x.name for x in f.parent.iterdir()], [f.name])
        self.mesurer(2)                                          # plus récente que la copie : gardée
        with self.db:
            self.db.execute("DELETE FROM mesures WHERE ts=1")    # perdue depuis la copie : retrouvée
        avant = conso.restaurer(self.cfg, f)                     # la connexion ouverte continue de marcher
        self.mesurer(3)
        for chemin, n in ((self.cfg["base"], 3), (avant, 1)):
            db = conso.ouvrir(str(chemin))
            self.assertEqual(db.execute("SELECT count(*) FROM mesures").fetchone()[0], n)
            db.close()

    def test_base_abimee(self):
        f = conso.sauvegarder(self.cfg)
        self.db.close()
        Path(self.cfg["base"]).write_bytes(b"abime" * 5000)
        self.assertTrue(conso.restaurer(self.cfg, f).exists())
        db = conso.ouvrir(self.cfg["base"])
        self.assertEqual(db.execute("SELECT count(*) FROM mesures").fetchone()[0], 1)
        db.close()

    def serveur(self, cfg, demo=None):
        srv = conso.creer_serveur(conso.Interface(cfg, demo), "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}"

    def envoyer(self, url, corps, genre="application/octet-stream"):
        with urllib.request.urlopen(urllib.request.Request(url + "/api/base", corps, {"Content-Type": genre}), timeout=20) as rep:
            return json.loads(rep.read())

    def test_changement_de_serveur(self):
        historique.ajouter_releve(self.db, "2026-12-27", 41234)
        conso.nommer(self.db, "Four", (0, 0, 2600))
        with urllib.request.urlopen(self.serveur(self.cfg) + "/api/base", timeout=20) as rep:
            self.assertIn("conso-", rep.headers["Content-Disposition"])
            fichier = rep.read()
        (self.d / "neuf").mkdir()
        neuf = {**self.cfg, "base": str(self.d / "neuf" / "conso.db")}
        db = conso.ouvrir(neuf["base"])                          # le nouveau serveur enregistre déjà
        self.addCleanup(db.close)
        conso.enregistrer(db, 50, {"total": 9, "phases": [9, 0, 0], "exact": True, "index": None, "periode": None})
        conso.battre(db, 50, 50)
        url = self.serveur(neuf)
        for corps, genre in ((b"rien", "application/octet-stream"), (fichier[:-40], "application/octet-stream"), (fichier, "text/plain")):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.envoyer(url, corps, genre)
            e.exception.close()
        self.assertEqual(db.execute("SELECT count(*) FROM releves").fetchone()[0], 0)
        d = self.envoyer(url, fichier)
        self.assertEqual(d["nb"], {"mesures": 2, "releves": 1, "factures": 0, "appareils": 1})
        self.assertEqual(db.execute("SELECT vu FROM liaison").fetchone()[0], 50)
        self.assertEqual(db.execute("SELECT idx FROM releves").fetchone()[0], 41234)

    def test_demo_refusee(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.envoyer(self.serveur(self.cfg, {"Clim": {"marche": False}}), b"x")
        e.exception.close()

    def test_garde_les_dernieres(self):
        d = self.d / "sauvegardes"
        d.mkdir()
        (d / "photo.jpg").write_text("à garder")
        for j in range(1, 6):
            conso.sauvegarder(self.cfg, f"2026-01-0{j}")
        self.assertEqual(sorted(x.name for x in d.iterdir()), [f"conso-2026-01-0{j}.db.gz" for j in (3, 4, 5)] + ["photo.jpg"])

    def test_refus(self):
        faux = self.d / "faux.db.gz"
        with conso.gzip.open(faux, "wb") as g:
            g.write(b"pas une base" * 500)
        with self.assertRaises(ValueError):
            conso.restaurer(self.cfg, faux)
        self.assertEqual(self.db.execute("SELECT count(*) FROM mesures").fetchone()[0], 1)
        absent = {**self.cfg, "sauvegarde": {"dossier": str(self.d / "debranche" / "conso"), "garder": 3}}
        with self.assertRaises(OSError):
            conso.sauvegarder(absent)
        with patch.object(conso, "verifiee", return_value=False), self.assertRaises(ValueError):
            conso.sauvegarder(self.cfg)
        self.assertEqual(conso.etat_copies(self.cfg)["nb"], 0)


class Attaques(unittest.TestCase):
    """Chaque test rejoue une attaque qui marchait avant correction."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dossier = Path(d.name)
        self.cfg = {**conso.DEFAUT, "base": str(self.dossier / "conso.db")}
        conso.ouvrir(self.cfg["base"]).close()

    def serveur(self, **k):
        srv = conso.creer_serveur(conso.Interface(self.cfg), "127.0.0.1", 0, **k)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv

    def brut(self, srv, texte):
        with socket.create_connection(("127.0.0.1", srv.server_port), timeout=10) as s:
            s.sendall(texte.replace("\n", "\r\n").encode())
            return s.recv(200).decode("latin-1").split("\r\n")[0]

    def test_nom_de_domaine_detourne(self):
        srv = self.serveur()
        for hote, code in (("evil.example:8080", "403"), ("evil.example.", "403"), ("localhost.evil.example", "403"), ("127.0.0.1", "200"),
                           ("192.168.1.20:8080", "200"), ("localhost:8080", "200"), ("[::1]:8080", "200"), ("mac.local", "200")):
            self.assertIn(code, self.brut(srv, f"GET /api/acces HTTP/1.0\nHost: {hote}\n\n"), hote)
        self.assertIn("403", self.brut(srv, "POST /api/cle HTTP/1.0\nHost: evil.example\nOrigin: http://evil.example\nContent-Length: 0\n\n"))
        self.assertIn("403", self.brut(srv, "POST /api/cle HTTP/1.0\nHost: localhost\nOrigin: http://evil.example\nContent-Length: 0\n\n"))

    def test_entetes_tordus(self):
        srv = self.serveur()
        for e in ("Content-Length: -1", "Content-Length: abc", "Origin: http://[", "Transfer-Encoding: chunked"):
            self.assertIn("400", self.brut(srv, f"POST /api/nommer HTTP/1.0\nHost: localhost\n{e}\n\n"), e)

    def test_connexions_muettes(self):
        srv = self.serveur()
        prises = [socket.create_connection(("127.0.0.1", srv.server_port)) for _ in range(100)]
        time.sleep(.5)
        self.assertLess(threading.active_count(), 80)
        for p in prises:
            p.close()
        time.sleep(.5)
        self.assertIn("200", self.brut(srv, "GET /api/acces HTTP/1.0\nHost: localhost\n\n"))
        self.assertEqual(srv.RequestHandlerClass.timeout, 30)

    def test_serveur_loue_ne_sonde_pas_le_reseau(self):
        acces.definir(self.cfg, Acces.MOT)
        srv = self.serveur(protege=True)
        c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
        self.addCleanup(c.close)
        c.request("POST", "/api/connexion", json.dumps({"mot": Acces.MOT}), {"Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        cookie = r.headers["Set-Cookie"].split(";")[0]
        with patch.object(conso, "interroger", side_effect=AssertionError), patch.object(conso, "chercher_wifitic", side_effect=AssertionError):
            for chemin in ("/api/brancher", "/api/chercher"):
                c.request("POST", chemin, '{"hote":"172.17.0.1"}', {"Content-Type": "application/json", "Cookie": cookie})
                r = c.getresponse()
                r.read()
                self.assertEqual(r.status, 400)

    def test_essais_comptes_par_abonne(self):
        for a, b in (("2a01:e0a:1:2::1", "2a01:e0a:1:2:ffff::9"), ("::ffff:9.9.9.9", "9.9.9.9")):
            self.assertEqual(acces.origine(a), acces.origine(b))
        self.assertNotEqual(acces.origine("2a01:e0a:1:2::1"), acces.origine("2a01:e0a:1:3::1"))
        self.assertNotEqual(acces.origine("9.9.9.9"), acces.origine("9.9.9.8"))
        self.assertEqual(acces.origine("?"), "?")
        with patch.object(acces, "TOURS", 1000):
            acces.definir(self.cfg, Acces.MOT)
        garde = acces.Garde(self.cfg)
        codes = []
        for k in range(1, 8):
            with self.assertRaises(acces.Refus) as r:
                garde.controler("faux", f"2a01:e0a:1:2::{k}")
            codes.append(r.exception.code)
        self.assertEqual(codes, [403] * 5 + [429] * 2)

    def test_trames_hostiles(self):
        for v in ("NaN", "1e999", "-Infinity", "9" * 400):
            with self.assertRaises(ValueError):
                conso.decoder(json.loads('{"Etat":"ok","phases":[{"app":%s}]}' % v))
        self.assertLessEqual(len(conso.decoder({"Etat": "ok", "phases": [{"app": 5}], "periode": "x" * 10 ** 6})["periode"]), 40)

    def test_fichiers_hostiles(self):
        debut = time.time()
        self.assertIsNone(imports.nombre("1" + " " * 20000 + "x"))
        self.assertIsNone(imports.quand("1" * 100000))
        self.assertLess(time.time() - debut, 1)
        ligne = '<row><c r="SG1"><v>1</v></c></row>'
        for contenu in ("<sheetData>" + ligne * 100_000 + "</sheetData>", '<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>'.encode("utf-16")):
            f = io.BytesIO()
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("xl/workbook.xml", "<a/>")
                z.writestr("xl/worksheets/s.xml", contenu)
            with self.assertRaisesRegex(ValueError, "volumineux|refusé"):
                imports.lire_tables(f.getvalue())
        with self.assertRaisesRegex(ValueError, "volumineux"):
            imports.lire_csv(b"1;" * 1_100_000)

    def test_declencheur_cache_dans_une_base(self):
        f = self.dossier / "piege.db"
        with contextlib.closing(sqlite3.connect(f)) as db:
            db.executescript("CREATE TABLE a(x); CREATE TRIGGER mesures AFTER INSERT ON a BEGIN DELETE FROM a; END; CREATE TABLE mesures(ts);")
        self.assertFalse(conso.verifiee(f))

    def test_dates_absurdes(self):
        with contextlib.closing(conso.ouvrir(self.cfg["base"])) as db:
            for j in ("0001-01-01", "9999-12-31"):
                with self.assertRaises(ValueError):
                    historique.ajouter_releve(db, j, 5)
                with self.assertRaises(ValueError):
                    historique.enregistrer_index(db, {j: 5.0})
                with self.assertRaises(ValueError):
                    historique.ajouter_facture(db, j, j, 5)
            with self.assertRaises(ValueError):
                historique.enregistrer_index(db, {"2026-01-01": float("inf")})

    def test_changer_le_mot_de_passe_retire_les_cles(self):
        cle = outils.changer_cle(self.cfg, "ecriture")
        self.assertEqual(outils.droit_de(self.cfg, "Bearer " + cle), "ecriture")
        acces.definir(self.cfg, Acces.MOT)
        self.assertIsNone(outils.droit_de(self.cfg, "Bearer " + cle))


class Solidite(unittest.TestCase):
    """Une panne passagère ne doit ni arrêter un fil, ni couper la page, ni remplir la mémoire."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "s.db"), "hote": "192.168.1.9", "intervalle_s": 0}
        self.db = conso.ouvrir(self.cfg["base"])
        self.addCleanup(self.db.close)
        self.ihm = conso.Interface(self.cfg)
        muet = contextlib.redirect_stdout(io.StringIO())
        muet.__enter__()
        self.addCleanup(muet.__exit__, None, None, None)

    def allume(self, heures):
        """1 500 VA sans arrêt depuis tant d'heures, sur la phase 1."""
        t = int(time.time()) // 5 * 5
        L = [(x, 300 + v, 100 + v, 100, 100) for x in range(t - heures * H - 86400, t, 30) for v in [1500 * (x >= t - heures * H)]]
        with self.db:
            self.db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)", L)
        return t

    def panne(self):
        return self.db.execute("SELECT erreur FROM liaison").fetchone()[0]

    def test_base_occupee_un_instant(self):
        occupee, trame = sqlite3.OperationalError("database is locked"), {"Etat": "ok", "phases": [{"app": 500}]}
        with patch.object(conso, "interroger", return_value=trame), patch.object(conso.Reglage, "attendre"):
            with patch.object(conso, "enregistrer", side_effect=occupee):
                conso.collecter(self.cfg, 1)
            self.assertEqual(self.panne(), "base")
            with patch.object(conso, "enregistrer", side_effect=occupee), patch.object(conso, "battre", side_effect=occupee):
                conso.collecter(self.cfg, 2)                # l'état non plus ne peut pas s'écrire : la boucle continue
            conso.collecter(self.cfg, 1)
        self.assertIsNone(self.panne())
        self.assertEqual(self.db.execute("SELECT count(*) FROM mesures").fetchone()[0], 1)
        for e, attendu in ((http.client.IncompleteRead(b""), "injoignable"), (TypeError("x"), "tic"), (TimeoutError(), "injoignable")):
            with patch.object(conso, "interroger", side_effect=e), patch.object(conso.Reglage, "attendre"):
                conso.collecter(self.cfg, 1)
            self.assertEqual(self.panne(), attendu)
        self.assertEqual(conso.etat_liaison((1000, 500, "base"), 1000)[1], "Enregistrement impossible")

    def test_erreur_imprevue(self):
        srv = conso.creer_serveur(self.ihm, "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def envoyer(chemin, corps, genre="application/json", **e):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=20)
            self.addCleanup(c.close)
            c.request("POST", chemin, corps, {"Content-Type": genre, **e})
            r = c.getresponse()
            return r.status, r.read().decode()
        code, texte = envoyer("/api/importer", b'Date;kWh\n01/01/2026;"' + b"x" * 140_000, "application/octet-stream")
        self.assertEqual(code, 400)
        self.assertIn("abîmé", texte)
        with contextlib.redirect_stderr(io.StringIO()) as journal:
            code, texte = envoyer("/api/oublier", '{"nom":{"a":1}}', **{"X-Langue": "en"})
            self.assertEqual((code, "unexpected" in texte), (500, True))
            cle = outils.changer_cle(self.cfg, "lecture")
            for f, attendu in (({"name": "etat_wifitic"}, "Erreur imprévue"), ([1], "erreur imprévue")):
                with patch.object(self.ihm, "direct", side_effect=sqlite3.OperationalError("disk I/O error")):
                    code, texte = envoyer("/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": f}), Authorization="Bearer " + cle)
                self.assertEqual(code, 200)
                self.assertIn(attendu, json.dumps(json.loads(texte), ensure_ascii=False))
                self.assertNotIn("disk", texte)
        self.assertIn("disk I/O error", journal.getvalue())
        with patch.object(conso, "lire_json", side_effect=OSError):
            self.assertEqual(envoyer("/api/lieux", '{"nom":"Lyon"}')[0], 400)

    def test_classeur_abime(self):
        f = io.BytesIO()
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("xl/workbook.xml", "<a/>")
            z.writestr("xl/worksheets/s.xml", '<a><row><c r="A1" t="s"><v>7</v></c></row></a>')
        with self.assertRaisesRegex(ValueError, "abîmé"):
            imports.lire_tables(f.getvalue())

    def test_memoire_bornee(self):
        self.allume(1)
        with patch.object(conso, "lire_signaux", return_value={}), patch.object(conso, "analyser", side_effect=lambda db, j, *a, **k: {
                "jours": j, "debut": 0, "fin": 1, "nb": 1, "groupes": []}), patch.object(conso, "pointe"):
            for j in range(1, 100):
                self.ihm.analyse(j)
                self.ihm.oublier_analyse() if j % 7 == 0 else None
            for d in (self.ihm.cache, self.ihm.signaux):
                self.assertLessEqual(sum(j for j, _ in d), conso.JOURS_GARDES)
                self.assertIn((99, None), d)
            for a in range(2000, 2010):
                self.ihm.analyse(366, f"{a}-12-31")
            self.assertEqual(len(self.ihm.cache), 2)        # la dernière, et une qui va jusqu'à aujourd'hui pour le direct
            self.assertEqual(len(self.ihm.recentes()), 1)

    def test_longue_analyse_moins_souvent(self):
        self.assertEqual((conso.fraicheur(2), conso.fraicheur(80)), (300, 1600))

    def test_allume_depuis_longtemps(self):
        t = self.allume(200)
        self.assertEqual(self.ihm.direct()["marche"], [])           # pas encore d'analyse : on ne l'invente pas
        g = self.ihm.etat(30)["groupes"][0]
        self.ihm.marche = 0, []
        m, = self.ihm.direct()["marche"]
        self.assertEqual((m["debut"], round(m["va"])), (t - 200 * H, 1500))
        s = self.ihm.signal(m["debut"], g["usages"][0]["fin"], "", g["phases"])["points"]
        self.assertAlmostEqual((s[-1][0] - s[0][0]) / 86400, 7, delta=0.1)
        self.assertTrue(all(abs(p[2][0] - 1500) < 20 for p in s[:-5]))
        with self.db:                                               # il s'arrête après l'analyse
            self.db.executemany("INSERT OR REPLACE INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,300,100,100,100,1)", [(x,) for x in range(t - 40, t + 1, 5)])
        self.ihm.marche = 0, []
        self.assertEqual(self.ihm.direct()["marche"], [])

    def test_suggestion_en_direct(self):
        """Un inconnu en marche porte ses suggestions, avec ou sans analyse, et un nom donné les retire."""
        t = int(time.time()) // 5 * 5
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)",
                                [(x, 300 + 3650 * on, 100 + 1250 * on, 100 + 1200 * on, 100 + 1200 * on) for x in range(t - 2 * H, t + 1, 5) for on in (x >= t - 1200,)])
        for _ in range(2):
            self.ihm.marche = 0, []
            m, = self.ihm.direct()["marche"]
            self.assertEqual((m["connu"], m["phases"], m["pistes"][0]), (False, "1+2+3", "borne de recharge"))
            self.ihm.etat(30)
        self.ihm.corriger({"tableau": "", "debut": m["debut"], "appareil": "", "nom": "Borne de recharge"})
        m, = self.ihm.direct()["marche"]
        self.assertEqual((m["nom"], m["connu"], m["pistes"]), ("Borne de recharge", True, []))

    def test_changer_la_casse_ou_reprendre_un_nom(self):
        N = lambda i, p, g, n: {"id": i, "parent": p, "genre": g, "nom": n, "capteur": None}
        conso.nommer(self.db, "four", (0, 0, 2600))
        conso.nommer(self.db, "Clim", (800, 0, 0))
        conso.nommer(self.db, "Clim salon", (1200, 0, 0))
        foyer.enregistrer(self.db, [N("m", None, "tableau", "Maison"), N("f", "m", "appareil", "four"), N("c", "m", "appareil", "Clim")], 0)
        self.ihm.nommer({"ancien": "four", "nom": "Four", "v": [0, 0, 2600]})
        x = foyer.lire(self.db)
        self.assertEqual([n["nom"] for n in x["noeuds"]], ["Maison", "Four", "Clim"])
        self.ihm.nommer({"ancien": "Four", "nom": "Four", "v": [0, 0, 2500]})
        self.assertEqual(foyer.lire(self.db)["rev"], x["rev"])     # rien n'a changé dans l'arbre
        self.ihm.fusionner({"nom": "Clim salon", "avec": "Clim"})
        x = foyer.lire(self.db)
        x["noeuds"][2]["nom"] = "Clim salon"
        with self.assertRaisesRegex(ValueError, "déjà utilisé"):
            foyer.enregistrer(self.db, x["noeuds"], x["rev"])
        x["noeuds"][2]["nom"], x["noeuds"][1]["nom"] = "Four", "Plaque"     # l'un libère le nom que l'autre prend
        foyer.enregistrer(self.db, x["noeuds"], x["rev"])
        self.assertEqual(set(conso.appareils.lire(self.db)), {"Plaque", "Four"})


class Acces(unittest.TestCase):
    MOT = "une phrase assez longue"

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "conso.db")}
        conso.ouvrir(self.cfg["base"]).close()
        court = patch.object(acces, "TOURS", 1000)
        court.start()
        self.addCleanup(court.stop)
        srv = conso.creer_serveur(conso.Interface(self.cfg), "127.0.0.1", 0, protege=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port = srv.server_port

    def demander(self, chemin, corps=None, cookie="", genre="application/json", **entetes):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        self.addCleanup(c.close)
        c.request("POST" if corps is not None else "GET", chemin, corps, {"Content-Type": genre, "Cookie": cookie, **entetes})
        r = c.getresponse()
        r.texte = r.read().decode("utf-8", "replace")
        return r

    def entrer(self, mot=MOT, **k):
        r = self.demander("/api/connexion", json.dumps({"mot": mot}), **k)
        return r.status, (r.headers["Set-Cookie"] or "").split(";")[0]

    def test_tout_est_ferme_sans_session(self):
        acces.definir(self.cfg, self.MOT)
        for chemin in ("/api/etat", "/api/base", "/api/cles", "/api/direct", "/api/historique", "/api/jour?date=2026-01-01", "/api/acces", "/nimporte"):
            for cookie in ("", "__Host-conso=faux", "__Host-conso=", "n'importe quoi;;="):
                self.assertEqual(self.demander(chemin, cookie=cookie).status, 401, chemin)
        source = Path(conso.__file__).read_text(encoding="utf-8")
        chemins = set(re.findall(r'"(/api/[a-z-]+)"', source)) - {"/api/connexion"}
        self.assertGreater(len(chemins), 12)
        for chemin in chemins:                                      # y compris ceux ajoutés plus tard
            self.assertEqual(self.demander(chemin, "{}").status, 401, chemin)
        r = self.demander("/")
        self.assertEqual((r.status, r.headers["Location"]), (303, "connexion"))
        self.assertIn("password", self.demander("/connexion").texte)
        self.assertEqual(self.demander("/style.css").status, 200)
        self.assertEqual(self.demander("/mcp", "{}").status, 401)

    def test_connexion_puis_deconnexion(self):
        self.assertEqual(self.entrer()[0], 403)                     # aucun mot de passe créé : personne n'entre
        acces.definir(self.cfg, self.MOT)
        self.assertEqual(self.entrer("mauvais")[0], 403)
        r = self.demander("/api/connexion", json.dumps({"mot": self.MOT}))
        for x in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"):
            self.assertIn(x, r.headers["Set-Cookie"])
        c = r.headers["Set-Cookie"].split(";")[0]
        self.assertEqual(self.demander("/", cookie=f'a={{"x": 1}}; b c=[e]; {c}; d').status, 200)      # cookies d'autres logiciels
        self.assertEqual(self.demander("/", cookie=c).status, 200)
        self.assertEqual(json.loads(self.demander("/api/acces", cookie=c).texte), {"protege": True})
        fichier = acces.fichier(self.cfg)
        self.assertEqual(fichier.stat().st_mode & 0o777, 0o600)
        for secret in (self.MOT, c.split("=")[1]):
            self.assertNotIn(secret, fichier.read_text())
        self.assertEqual(self.demander("/api/deconnexion", "{}", c, Origin="https://ailleurs.example").status, 403)
        self.assertEqual(self.demander("/api/deconnexion", "{}", c).status, 200)
        self.assertEqual(self.demander("/api/etat", cookie=c).status, 401)

    def test_changer_ferme_les_autres_sessions(self):
        acces.definir(self.cfg, self.MOT)
        a, b = self.entrer()[1], self.entrer()[1]
        envoyer = lambda ancien, nouveau: self.demander("/api/mot-de-passe", json.dumps({"ancien": ancien, "nouveau": nouveau}), a)
        self.assertEqual(envoyer("faux", "un autre mot de passe").status, 403)
        self.assertEqual(envoyer(self.MOT, "court").status, 400)
        r = envoyer(self.MOT, "un autre mot de passe")
        self.assertEqual(r.status, 200)
        self.assertEqual(self.demander("/", cookie=b).status, 303)
        self.assertEqual(self.demander("/", cookie=r.headers["Set-Cookie"].split(";")[0]).status, 200)
        self.assertEqual(self.entrer()[0], 403)

    def test_trop_d_essais(self):
        acces.definir(self.cfg, self.MOT)
        for _ in range(acces.ESSAIS):                               # l'adresse ajoutée par le visiteur ne compte pas
            self.assertEqual(self.entrer("faux", **{"X-Forwarded-For": f"{_}.1.1.1, 9.9.9.9"})[0], 403)
        self.assertEqual(self.entrer(**{"X-Forwarded-For": "9.9.9.9"})[0], 429)
        self.assertEqual(self.entrer(**{"X-Forwarded-For": "8.8.8.8"})[0], 200)

    def test_image_du_serveur_complete(self):
        """Tout module atteint depuis conso.py, même indirectement, est embarqué dans le conteneur."""
        garde, embarque = Path(conso.ICI, ".dockerignore").read_text().split(), {}
        for f in Path(conso.ICI).glob("*.py"):
            for regle in garde:                                     # la dernière règle qui correspond l'emporte
                if f.match(regle.lstrip("!")):
                    embarque[f.stem] = regle.startswith("!")
        vus, reste = set(), ["conso"]
        while reste:
            m = reste.pop()
            if m in vus or m not in embarque or m == "demo":        # la démonstration ne tourne pas sur le serveur
                continue
            vus.add(m)
            self.assertTrue(embarque[m], m)
            reste += re.findall(r"^ *(?:import|from) (\w+)", Path(conso.ICI, f"{m}.py").read_text(encoding="utf-8"), re.M)
        self.assertLessEqual({"traces", "maison", "alertes"}, vus)
        self.assertFalse(embarque["test_conso"] or embarque["demo"])

    def test_session_expiree_et_commande(self):
        mot = acces.generer(self.cfg)
        self.assertEqual(len(mot), 24)
        c = self.entrer(mot)[1]
        self.assertEqual(self.demander("/", cookie=c).status, 200)
        with patch.object(acces.time, "time", return_value=time.time() + acces.DUREE + 1):
            self.assertEqual(self.demander("/", cookie=c).status, 303)


class MaMaison(unittest.TestCase):
    N = staticmethod(lambda i, parent, genre, nom, capteur=None: {"id": i, "parent": parent, "genre": genre, "nom": nom, "capteur": capteur})

    def setUp(self):
        N = self.N
        self.db = conso.ouvrir(":memory:")
        self.arbre = [N("m", None, "tableau", "Maison"), N("p", None, "tableau", "Bassin", "Piscine"), N("c", "m", "piece", "Cuisine"), N("f", "c", "appareil", "Four"),
                      N("l", "p", "appareil", "Filtration"), N("v", None, "appareil", "Voiture"), N("x", "m", "appareil", "Cafe")]
        poste = lambda nom, genre, kwh: {"nom": nom, "genre": genre, "kwh": kwh, "cout": kwh / 5}
        g = lambda nom, tableau, kwh: {"nom": nom, "tableau": tableau, "kwh": kwh, "connu": True}
        self.r = {"postes": [poste("Piscine", "mesuré", 50), poste("Four", "reconnu", 10), poste("Voiture", "sessions", 30), poste("Clim", "reconnu", 5),
                             poste("G1", "à nommer", 4), poste("Consommation permanente", "permanent", 20), poste("Non identifié", "reste", 1)],
                  "groupes": [g("Filtration", "Piscine", 40), g("Four", "", 10), g("Clim", "", 5)], "tableaux": ["Piscine"], "absents": [{"nom": "Forage"}], "prix": True}

    def test_la_somme_est_celle_du_compteur(self):
        def verifier(arbre):
            x = foyer.repartir(foyer.verifier(arbre), self.r)
            for k, i in (("kwh", 0), ("cout", 1)):
                hors = sum(y[k] for y in x["ranger"] if not y["dans"]) + x["anonymes"][i + 1] + x["diffus"][i]
                self.assertAlmostEqual(sum(n["propre"][i] for n in x["noeuds"]) + hors, x[k])
                self.assertAlmostEqual(sum(n[k] for n in x["noeuds"] if not n["parent"]) + hors, x[k])
            return x, {n["nom"]: n for n in x["noeuds"]}
        x, n = verifier(self.arbre)
        self.assertEqual([round(n[k]["kwh"], 6) for k in ("Maison", "Cuisine", "Bassin", "Filtration", "Voiture")], [10, 10, 50, 40, 30])
        self.assertEqual([n[k]["mesure"] for k in ("Maison", "Bassin", "Filtration", "Voiture")], [False, True, False, True])
        for borne in ("Borne de recharge", "Charging point", "Zaptec"):         # l'appareil peut porter le nom de la borne
            m, n2 = verifier([{**a, "nom": borne} if a["id"] == "v" else a for a in self.arbre])
            self.assertEqual((n2[borne]["kwh"], n2[borne]["mesure"]), (30, True))
            self.assertNotIn("Voiture", [y["nom"] for y in m["ranger"]])
        self.assertEqual((n["Four"]["connu"], n["Cafe"]["connu"]), (True, False))
        self.assertEqual({y["nom"]: y["kwh"] for y in x["ranger"]}, {"Clim": 5, "Forage": 0})
        # Un appareil rangé hors de son tableau mesuré emporte sa part, sans être compté deux fois.
        _, n = verifier([{**a, "parent": "m"} if a["id"] == "l" else a for a in self.arbre])
        self.assertEqual((n["Maison"]["kwh"], n["Bassin"]["kwh"], n["Bassin"]["mesure"]), (50, 10, False))
        x, _ = verifier([a for a in self.arbre if a["id"] not in "pl"])
        self.assertEqual({y["nom"] for y in x["ranger"]}, {"Piscine", "Filtration", "Clim", "Forage"})
        x, _ = verifier([])
        self.assertEqual(foyer.repartir(self.arbre, None)["kwh"], 0)

    def test_icone(self):
        foyer.enregistrer(self.db, [{**self.arbre[0], "icone": None}, {**self.arbre[3], "parent": "m", "icone": "plaque"}, {**self.arbre[6], "icone": "<b>"}], 0)
        self.assertEqual([n.get("icone") for n in foyer.lire(self.db)["noeuds"]], [None, "plaque", None])
        foyer.suivre(self.db, "Four", "Four du bas", "")
        n = next(n for n in foyer.lire(self.db)["noeuds"] if n["id"] == "f")
        self.assertEqual((n["nom"], n["icone"]), ("Four du bas", "plaque"))

    def test_puissance_d_un_petit_appareil(self):
        for va, garde in ((81.4, 81), (0, None), (450, None), (float("nan"), None), ("80", None), (None, None)):
            self.assertEqual(foyer.verifier([{**self.arbre[5], "va": va}])[0].get("va"), garde)

    def test_arbres_refuses(self):
        N = self.N
        for mauvais in ("x", [N("a", "b", "piece", "A"), N("b", "a", "piece", "B")], [N("a", "z", "piece", "A")], [N("a", None, "piece", " ")],
                        [N("a", None, "truc", "A")], [N("<a>", None, "piece", "A")], [N("a", None, "piece", "A"), N("a", None, "piece", "B")],
                        [N("a", None, "appareil", "A"), N("b", "a", "piece", "B")], [N("a", None, "appareil", "Four"), N("b", None, "appareil", "four")],
                        [N("a", None, "appareil", "Maison")], [N("a", None, "piece", "A", "X"), N("b", None, "piece", "B", "X")],
                        [N(f"a{i}", None, "piece", "A") for i in range(301)], [N(f"a{i}", f"a{i - 1}" if i else None, "piece", "A") for i in range(12)]):
            with self.subTest(str(mauvais)[:60]), self.assertRaises(ValueError):
                foyer.enregistrer(self.db, mauvais, 0)
        self.assertEqual(foyer.lire(self.db), {"rev": 0, "noeuds": []})

    def test_l_arbre_suit_les_appareils_reconnus(self):
        db, lieu = self.db, lambda n: self.db.execute("SELECT tableau FROM appareils WHERE nom=?", (n,)).fetchone()
        db.execute("INSERT INTO tableaux(tableau,ts,p1,p2,p3) VALUES('Piscine',1,0,0,0)")
        conso.nommer(db, "Four", (0, 0, 2600))
        self.assertFalse(foyer.enregistrer(db, self.arbre, 0))
        with self.assertRaises(ValueError):                             # une autre page a enregistré entre-temps
            foyer.enregistrer(db, self.arbre, 0)
        self.assertTrue(foyer.enregistrer(db, [{**n, "parent": "p"} if n["id"] == "f" else n for n in self.arbre], 1))
        self.assertEqual(lieu("Four"), ("Piscine",))
        self.assertTrue(foyer.enregistrer(db, [{**n, "nom": "Four vapeur"} if n["id"] == "f" else n for n in self.arbre], 2))
        self.assertEqual((lieu("Four"), lieu("Four vapeur")), (None, ("",)))
        with self.assertRaises(ValueError):                             # le nom d'un capteur
            foyer.enregistrer(db, [{**n, "nom": "Piscine"} if n["id"] == "f" else n for n in self.arbre], 3)
        self.assertEqual(lieu("Four vapeur"), ("",))
        foyer.suivre(db, "Four vapeur", "Four bas", "")
        foyer.suivre(db, None, "Robot", "Piscine")
        n = {x["nom"]: x["parent"] for x in foyer.lire(db)["noeuds"]}
        self.assertEqual((n["Four bas"], n["Robot"], "Four vapeur" in n), ("c", "p", False))


class Alertes(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "conso.db")}
        self.db = conso.ouvrir(self.cfg["base"])
        self.addCleanup(self.db.close)

    def derouler(self, puissance, duree, seuil=1500, exact=True):
        """Joue une maison seconde par seconde, comme le ferait le boîtier, et rend les alertes avec leur retard."""
        journal, guet, out = conso.Journal(self.db), alertes.Guet(J0 + 60), []
        for t in range(J0, J0 + duree, 5):
            ph = [200 + x for x in puissance(t - J0)]
            m = conso.decoder(trame(app=ph) if exact else trame(amp=[round(x / 230) for x in ph], total=sum(ph)))
            journal.ajouter(t, m)
            conso.battre(self.db, t, t)
            out += [(t - J0 - (x[1] - J0), *x) for x in guet.passer(self.db, t, seuil)]
        return out

    def test_annonce_vite_et_une_seule_fois(self):
        conso.nommer(self.db, "Four", [0, 0, 2100])
        for exact in (True, False):
            self.db.execute("DELETE FROM mesures")
            r = self.derouler(lambda t: (0, 0, 2100 if t >= 300 else 0), 1500, exact=exact)
            self.assertEqual(len(r), 1, r)
            retard, tableau, _, v, pic = r[0]
            self.assertLessEqual(retard, 20)
            self.assertAlmostEqual(sum(v), 2100, delta=120)
            self.assertAlmostEqual(pic, 2700, delta=120)
            self.assertEqual(alertes.reconnaitre(self.db, tableau, v), (["Four"], None))
        titre, corps = alertes.rediger(["Four"], None, [0, 0, 2100], 2700)
        self.assertEqual((titre, corps), ("Four vient de démarrer", "+2,1 kVA d'un coup. Pic de la maison : 2,7 kVA."))
        self.assertIn("2.1 kVA", langues.traduire(corps, "en"))

    def test_previent_avant_une_coupure(self):
        def jouer(puissance, duree=900, permis=4000, exact=False):
            self.db.execute("DELETE FROM mesures")
            journal, guet, out = conso.Journal(self.db), alertes.Guet(J0), []
            for t in range(J0, J0 + duree, 5):
                ph = puissance(t - J0)
                journal.ajouter(t, conso.decoder(trame(app=ph) if exact else trame(amp=[int(x // 230) for x in ph], total=sum(ph))))
                conso.battre(self.db, t, t, permis=permis)
                guet.passer(self.db, t, 6000)
                if x := guet.deborder(self.db, t):
                    out.append((t - J0, *x))
            return out
        for exact in (True, False):
            r = jouer(lambda t: (300, 300, 4600 if t >= 300 else 700), exact=exact)
            self.assertEqual([(x[1], x[3]) for x in r], [(3, 4000)])
            self.assertLessEqual(r[0][0], 320)
        self.assertEqual(jouer(lambda t: (300, 300, 3700)), [])                             # la voiture seule
        self.assertEqual(jouer(lambda t: (300, 300, 6000 if t == 300 else 700)), [])        # un moteur qui démarre
        self.assertEqual([x[1] for x in jouer(lambda t: (6500,), permis=6000, exact=True)], [None])
        self.db.execute("DELETE FROM liaison")
        self.assertEqual(jouer(lambda t: (300, 300, 9000), permis=None), [])                # abonnement inconnu
        titre, corps = alertes.prevenir(3, 4600, 4000)
        self.assertEqual(titre, "Trop d'appareils sur la phase 3")
        self.assertIn("4.6 kVA", langues.traduire(corps, "en"))

    def test_seuil_thermostat_et_arret(self):
        self.assertEqual(self.derouler(lambda t: (1200 if t >= 300 else 0, 0, 0), 600), [])
        self.db.execute("DELETE FROM mesures")
        self.assertEqual(len(self.derouler(lambda t: (0, 2000 if t >= 300 and t % 240 < 120 else 0, 0), 3600)), 1)    # four qui régule
        self.db.execute("DELETE FROM mesures")
        r = self.derouler(lambda t: (0, 2000 if 300 <= t < 600 or t >= 3000 else 0, 0), 3600)                        # revient après 40 min
        self.assertEqual(len(r), 2)

    def test_deux_appareils_et_inconnu(self):
        conso.nommer(self.db, "Four", [0, 0, 2100])
        conso.nommer(self.db, "Lave-linge", [0, 0, 2000])
        self.assertEqual(alertes.reconnaitre(self.db, "", [0, 0, 2090])[0], ["Four", "Lave-linge"])
        groupe = {"nom": "G1", "connu": False, "tableau": "", "nb": 3, "v": [3000, 0, 0], "piste": "four, plaque ou machine"}
        self.assertEqual(alertes.reconnaitre(self.db, "", [3050, 0, 0], [groupe]), ([], "four, plaque ou machine"))
        self.assertEqual(alertes.reconnaitre(self.db, "", [0, 3050, 0], [groupe]), ([], None))

    def test_services_autorises(self):
        for u in ("https://fcm.googleapis.com/fcm/send/x", "https://web.push.apple.com/x", "https://updates.push.services.mozilla.com/wpush/v2/x"):
            self.assertTrue(alertes.service_connu(u), u)
        for u in ("http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://fcm.googleapis.com.pirate.example/", "https://a@fcm.googleapis.com/",
                  "https://fcm.googleapis.com:8080/", "https://pushXapple.com/", "https://169.254.169.254/", "https://[", None):
            self.assertFalse(alertes.service_connu(u), u)

    @unittest.skipUnless(alertes.possible(), "cryptography absent")
    def test_chiffrement_de_la_norme(self):
        """Exemple de la RFC 8291, annexe A."""
        from cryptography.hazmat.primitives.asymmetric import ec
        k = ec.derive_private_key(int.from_bytes(alertes.octets("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
        r = alertes.chiffrer(b"When I grow up, I want to be a watermelon",
                             "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                             "BTBZMqHH6r4Tts7J_aSIgg", k, alertes.octets("DGv6ra1nlYgDCS1FRnbzlw"))
        self.assertEqual(alertes.b64(r), "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
                         "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")

    @unittest.skipUnless(alertes.possible(), "cryptography absent")
    def test_abonnement(self):
        from cryptography.hazmat.primitives.asymmetric import ec
        ihm = conso.Interface(self.cfg)
        d = {"action": "abonner", "adresse": "https://web.push.apple.com/abc", "auth": alertes.b64(b"0" * 16), "langue": "en",
             "p256dh": alertes.b64(alertes.publique(ec.generate_private_key(ec.SECP256R1())))}
        for faux in ({"adresse": "https://ailleurs.example/x"}, {"p256dh": "AAAA"}, {"auth": "AAAA"}):
            with self.assertRaises(ValueError):
                ihm.alertes({**d, **faux})
        self.assertTrue(ihm.alertes(d)["actif"])
        self.assertTrue(ihm.alertes(d)["actif"])
        self.assertEqual(len(alertes.lire(self.cfg)["abonnes"]), 1)
        self.assertEqual(alertes.fichier(self.cfg).stat().st_mode & 0o777, 0o600)
        self.assertEqual(ihm.alertes({"action": "regler", "seuil": 3000})["seuil"], 3000)
        with self.assertRaises(ValueError):
            ihm.alertes({"action": "regler", "seuil": 1})
        with patch.object(alertes, "poster", return_value=201) as p:
            ihm.alertes({**d, "action": "essai"})
            self.assertEqual(p.call_args[0][2]["titre"], langues.traduire(langues.T("Notification d'essai"), "en"))
        with patch.object(alertes, "poster", side_effect=[410, 201]), patch.object(alertes.time, "sleep"):
            ihm.alertes({**d, "action": "essai"})                   # tout neuf : on réessaie sans l'effacer
        x = alertes.lire(self.cfg)
        x["abonnes"][0]["cree"] -= 3600
        alertes.ecrire(self.cfg, x)
        with patch.object(alertes, "poster", return_value=410), patch.object(alertes.time, "sleep"), self.assertRaises(ValueError):
            ihm.alertes({**d, "action": "essai"})
        self.assertEqual(alertes.lire(self.cfg)["abonnes"], [])     # téléphone parti : abonnement retiré
        ihm.alertes(d)
        with patch.object(acces, "TOURS", 1000):
            acces.definir(self.cfg, "une phrase assez longue")
        self.assertFalse(alertes.fichier(self.cfg).exists())


class Claude(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "conso.db")}
        srv = conso.creer_serveur(conso.Interface(self.cfg), "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_port}/mcp"

    def demander(self, cle, methode, params=None, **entetes):
        corps = json.dumps({"jsonrpc": "2.0", "id": 1, "method": methode, "params": params or {}}).encode()
        req = urllib.request.Request(self.url, corps, {"Content-Type": "application/json", "Authorization": f"Bearer {cle}", **entetes})
        with urllib.request.urlopen(req, timeout=20) as rep:
            return json.loads(rep.read())

    def refuse(self, code, *a, **k):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.demander(*a, **k)
        e.exception.close()
        self.assertEqual(e.exception.code, code)

    def appeler(self, cle, outil, **a):
        r = self.demander(cle, "tools/call", {"name": outil, "arguments": a})
        return (r["result"]["isError"], r["result"]["content"][0]["text"]) if "result" in r else r["error"]["code"]

    def test_cles(self):
        self.refuse(401, "", "ping")
        lecture, ecriture = (outils.changer_cle(self.cfg, d) for d in outils.DROITS)
        f = outils.fichier_cles(self.cfg)
        self.assertNotIn(lecture, f.read_text())
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        self.refuse(401, lecture + "x", "ping")
        self.refuse(403, lecture, "ping", Origin="http://ailleurs.example")
        noms = lambda c: {o["name"] for o in self.demander(c, "tools/list")["result"]["tools"]}
        self.assertEqual(noms(lecture), {"etat_wifitic", "bilan_appareils", "journees", "historique"})
        self.assertEqual(noms(ecriture), set(outils.OUTILS))
        self.assertEqual(self.appeler(lecture, "ajouter_releve", jour="2026-12-27", index_kwh=5), -32602)
        neuve = outils.changer_cle(self.cfg, "lecture")
        self.refuse(401, lecture, "ping")
        self.assertEqual(self.demander(neuve, "ping")["result"], {})
        outils.changer_cle(self.cfg, "lecture", revoquer=True)
        self.refuse(401, neuve, "ping")

    def test_outils(self):
        cle = outils.changer_cle(self.cfg, "ecriture")
        self.assertFalse(self.appeler(cle, "ajouter_releve", jour="2026-11-27", index_kwh=1000)[0])
        self.assertFalse(self.appeler(cle, "ajouter_releve", jour="2026-12-27", index_kwh=1500)[0])
        self.assertTrue(self.appeler(cle, "ajouter_releve", jour="2026-12-27", index_kwh=1600)[0])      # jamais remplacé
        self.assertTrue(self.appeler(cle, "ajouter_releve", jour="27/12/2026", index_kwh=1600)[0])
        self.assertTrue(self.appeler(cle, "ajouter_releve", jour="2026-12-28")[0])
        self.assertFalse(self.appeler(cle, "ajouter_montant", debut="2026-11-27", fin="2026-12-27", total_ttc=99)[0])
        self.assertTrue(self.appeler(cle, "ajouter_montant", debut="2026-11-27", fin="2026-12-27", total_ttc=5)[0])
        h = json.loads(self.appeler(cle, "historique")[1])
        self.assertEqual((h["mois"][-1]["kwh"], h["montants"][0]["montant"], h["releves"][0]["idx"]), (500, 99, 1500))
        self.assertTrue(json.loads(self.appeler(cle, "sauvegarder")[1])["creee"])
        self.assertEqual(json.loads(self.appeler(cle, "etat_wifitic")[1])["liaison"]["niveau"], "absent")
        self.assertFalse(self.appeler(cle, "bilan_appareils")[0])
        self.assertTrue(self.appeler(cle, "nommer_appareil", appareil="G9", nouveau_nom="x")[0])


class Corrections(unittest.TestCase):
    """« Ce n'est pas lui » : une utilisation change d'appareil, et la leçon sert aux suivantes."""

    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.cfg = {**conso.DEFAUT, "base": str(Path(self.d.name) / "c.db")}
        self.db = conso.ouvrir(self.cfg["base"])

    def tearDown(self):
        self.db.close()
        self.d.cleanup()

    @staticmethod
    def c(debut, minutes, w, complet=True, phase=2):
        v = [0, 0, 0]
        v[phase] = w
        return {"debut": debut, "fin": debut + minutes * 60, "v": v, "va": w, "complet": complet, "en_cours": not complet, "kwh": w * minutes / 6e4}

    def faite(self, c, refus=(), nom=""):
        return {"tableau": "", "debut": c["debut"] + 5, "fin": c["fin"], "v": c["v"], "refus": list(refus), "nom": nom}

    def ranger(self, faits, connus, faites=()):
        gs = analyse.regrouper(faits, connus, faites=faites)
        return {(g["nom"] if g["connu"] else "?"): [c["debut"] for c in g["cycles"]] for g in gs}, {c["debut"]: c["doute"] for g in gs for c in g["cycles"]}

    def test_lecon(self):
        """Une machine de 20 min prise pour une autre de 60 min : la correction vaut aussi pour les suivantes."""
        longs, courts = [self.c(i * 9000, 60, 2000) for i in range(6)], [self.c(100000 + i * 9000, 20, 2010) for i in range(3)]
        connus = {"Lave-vaisselle": [0, 0, 2000]}
        self.assertEqual(len(self.ranger(longs + courts, connus)[0]["Lave-vaisselle"]), 9)
        r, _ = self.ranger(longs + courts, connus, [self.faite(courts[0], ["Lave-vaisselle"])])
        self.assertEqual((len(r["Lave-vaisselle"]), len(r["?"])), (6, 3))
        r, _ = self.ranger(longs + courts, {**connus, "Lave-linge": [0, 0, 2010]}, [self.faite(courts[0], ["Lave-vaisselle"], "Lave-linge")])
        self.assertEqual((len(r["Lave-vaisselle"]), len(r["Lave-linge"])), (6, 3))

    def test_ne_vide_pas_un_appareil_bien_connu(self):
        tous = [self.c(i * 9000, 20, 2000) for i in range(20)]
        r, _ = self.ranger(tous, {"Pompe": [0, 0, 2000]}, [self.faite(tous[3], ["Pompe"])])
        self.assertEqual((len(r["Pompe"]), r["?"]), (19, [tous[3]["debut"]]))

    def test_un_nouveau_nom_ne_prend_pas_tout(self):
        """Le four, une fois, était une raclette de même puissance : les autres soirs restent au four, avec un doute au plus."""
        alea = random.Random(3)
        tous = [self.c(i * 90000, alea.randint(35, 60), alea.uniform(2570, 2630)) for i in range(30)]
        connus = {"Four": [0, 0, 2600], "Raclette": tous[4]["v"]}
        r, doute = self.ranger(tous, connus, [self.faite(tous[4], ["Four"], "Raclette")])
        self.assertEqual((len(r["Four"]), r["Raclette"]), (29, [tous[4]["debut"]]))
        self.assertLessEqual({*doute.values()}, {None, "Raclette"})

    def test_annuler_efface_l_appareil_ne_de_la_correction(self):
        fin = int(time.time()) // 5 * 5
        self.remplir(fin)
        conso.nommer(self.db, "Four", [0, 0, 2000])
        with self.db:
            foyer.ecrire(self.db, [{"id": "n1", "parent": None, "genre": "tableau", "nom": "Maison", "capteur": None}], 1)
        ihm = conso.Interface(self.cfg)
        usages = lambda: next(g for g in ihm.etat(2)["groupes"] if g["nom"] == "Four")["usages"]
        noms = lambda: {n for n, in self.db.execute("SELECT nom FROM appareils")}
        arbre = lambda: [n["nom"] for n in foyer.lire(self.db)["noeuds"]]
        u = [x["debut"] for x in usages() if not x["en_cours"]]
        dire = lambda t, nom, avant="Four": ihm.corriger({"tableau": "", "debut": t, "appareil": avant, "nom": nom})
        annuler = lambda t: ihm.corriger({"tableau": "", "debut": t, "annuler": True})
        dire(u[0], "Raclette")
        self.assertEqual((noms(), arbre()), ({"Four", "Raclette"}, ["Maison", "Raclette"]))
        ihm.etat(2)
        dire(u[0], "Plancha", "Raclette")                          # finalement non : la raclette n'a plus lieu d'être
        self.assertEqual((noms(), arbre()), ({"Four", "Plancha"}, ["Maison", "Plancha"]))
        self.assertEqual(ihm.etat(2)["corrections"][0]["refus"], ["Four", "Raclette"])
        dire(u[1], "Plancha")
        annuler(u[0])
        self.assertIn("Plancha", noms())                           # une autre utilisation la nomme encore
        annuler(u[1])
        self.assertEqual((noms(), arbre(), len(usages())), ({"Four"}, ["Maison"], 3))
        dire(u[0], "Raclette")
        ihm.nommer({"nom": "Raclette", "ancien": "Raclette", "v": [0, 0, 1500]})      # testée depuis : elle reste
        annuler(u[0])
        self.assertEqual(noms(), {"Four", "Raclette"})

    def test_doute_puis_confirmation(self):
        a = self.c(0, 20, 2000)
        connus = {"A": [0, 0, 2000], "B": [0, 0, 2030]}
        self.assertEqual(self.ranger([a], connus)[1][0], "B")
        r, doute = self.ranger([a], connus, [self.faite(a, [], "B")])
        self.assertEqual((r, doute[0]), ({"B": [0]}, None))
        self.assertIsNone(self.ranger([a], {"A": [0, 0, 2000], "B": [2000, 0, 0]})[1][0])

    def remplir(self, fin):
        """Une longue chauffe et une courte, finies ; une en cours depuis dix minutes."""
        self.usages = [(fin - 5 * H, fin - 5 * H + 3000), (fin - 3 * H, fin - 3 * H + 1200), (fin - 600, fin + 9)]
        with self.db:
            for t in range(fin - 6 * H, fin + 1, 5):
                m = conso.decoder(trame(app=[200, 200, 200 + 2000 * any(a <= t < b for a, b in self.usages)]))
                conso.enregistrer(self.db, t, m)

    def test_de_bout_en_bout(self):
        fin = int(time.time()) // 5 * 5
        self.remplir(fin)
        conso.nommer(self.db, "Lave-vaisselle", [0, 0, 2000])
        ihm = conso.Interface(self.cfg)
        m = ihm.direct()["marche"]
        self.assertEqual([(x["nom"], x["en_cours"], x["phases"]) for x in m], [("Lave-vaisselle", True, "3")])
        self.assertAlmostEqual(m[0]["debut"], fin - 600, delta=10)
        nb = lambda: {g["nom"]: len(g["usages"]) for g in ihm.etat(2)["groupes"] if g["connu"]}
        self.assertEqual(nb(), {"Lave-vaisselle": 3})
        # En marche : corrigé vers un appareil nouveau, qui prend sa signature.
        ihm.corriger({"tableau": "", "debut": m[0]["debut"], "appareil": "Lave-vaisselle", "nom": "Bouilloire"})
        self.assertEqual([x["nom"] for x in ihm.direct()["marche"]], ["Bouilloire"])
        self.assertEqual(nb(), {"Lave-vaisselle": 2, "Bouilloire": 1})
        # Après coup, sans savoir ce que c'était : son énergie quitte l'appareil, le total ne change pas.
        e = ihm.etat(2)
        total, avant = sum(j["kwh"] for j in e["jours"]), next(g for g in e["groupes"] if g["nom"] == "Lave-vaisselle")
        u = avant["usages"][0]
        ihm.corriger({"tableau": "", "debut": u["debut"], "appareil": "Lave-vaisselle", "nom": "bouilloire"})
        e = ihm.etat(2)
        self.assertEqual(nb(), {"Lave-vaisselle": 1, "Bouilloire": 2})
        self.assertAlmostEqual(sum(j["kwh"] for j in e["jours"]), total, places=6)
        self.assertLess(next(g for g in e["groupes"] if g["nom"] == "Lave-vaisselle")["kwh"], avant["kwh"])
        # Renommer garde les corrections, annuler les retire, oublier les vide.
        ihm.nommer({"nom": "Théière", "ancien": "Bouilloire", "v": [0, 0, 2000]})
        self.assertEqual(nb(), {"Lave-vaisselle": 1, "Théière": 2})
        self.assertEqual({k["nom"] for k in ihm.etat(2)["corrections"]}, {"Théière"})
        ihm.oublier({"nom": "Théière"})
        self.assertEqual(nb(), {"Lave-vaisselle": 1})
        for k in ihm.etat(2)["corrections"]:
            ihm.corriger({"tableau": "", "debut": k["debut"], "annuler": True})
        self.assertEqual((nb(), ihm.etat(2)["corrections"]), ({"Lave-vaisselle": 3}, []))

    def test_machine_a_puissance_variable(self):
        """Une pompe à chaleur monte par paliers puis s'arrête d'un coup : une seule utilisation, même avec un four et une pompe autour."""
        for exact in (True, False):
            points = []
            for t in range(0, 7200, 5):
                ph = [230 + (t // 5 % 3) * 8] * 3
                if 1200 <= t < 4200:
                    n = 650 if t < 1500 else 1000 if t < 2400 else 700 if t < 3000 else 1050
                    ph = [p + n for p in ph]
                if 5400 <= t < 5450 or 2600 <= t < 2650:
                    ph = [p + 600 for p in ph]                      # la pompe, seule puis pendant la machine
                if 2000 <= t < 3500:
                    ph[2] += 2600
                points.append((t, sum(ph), tuple(ph if exact else [p // 230 * 230 for p in ph]), exact, sum(ph)))
            cs = analyse.cycles(iter(points))
            m = [c for c in cs if c["variable"]]
            self.assertEqual([(c["debut"], c["fin"], c["en_cours"]) for c in m], [(1200, 4200, False)], exact)
            self.assertAlmostEqual(m[0]["va"], 3 * 900, delta=300)
            four = [c for c in cs if analyse.actives(c["v"]) == (2,)]
            self.assertEqual([(c["debut"], c["fin"]) for c in four], [(2000, 3500)])
            self.assertEqual([c["debut"] for c in cs if c["fin"] - c["debut"] == 50 and c["debut"] > 5000], [5400])
            en_route = analyse.cycles(iter([p for p in points if p[0] < 1800]))
            self.assertEqual([(c["debut"], c["en_cours"]) for c in en_route], [(1200, True)])
        # Une machine qui monte doucement pendant une recharge : ses à-coups ne sont pas d'autres appareils restés allumés.
        points = []
        for t in range(0, 9000, 5):
            ph = [230.0] * 3
            if t >= 600:
                ph = [p + 1250 for p in ph]
            if 3000 <= t < 4600:
                ph = [p + 700 + (450 if t >= 3000 + d else 0) for p, d in zip(ph, (180, 220, 60))]
            points.append((t, sum(ph), tuple(ph), True, sum(ph)))
        cs = analyse.cycles(iter(points))
        self.assertEqual([(c["debut"], c["variable"], c["en_cours"]) for c in cs], [(600, False, True), (3000, True, False)])
        self.assertAlmostEqual(cs[1]["fin"], 4600, delta=60)
        # Une pompe triphasée qui s'arrête quand un autre appareil démarre sur l'une de ses phases : l'arrêt compte quand même.
        points = []
        for t in range(0, 1800, 5):
            on, cafe = 600 <= t < 660, 660 <= t < 700
            a = [1 + 2 * on + 5 * cafe, 1 + 2 * on, 1 + 2 * on]
            points.append((t, 860 + 1700 * on + 1250 * cafe, tuple(230 * x for x in a), False, 0))
        self.assertEqual([(c["debut"], c["fin"], analyse.actives(c["v"])) for c in analyse.cycles(iter(points))], [(600, 660, (0, 1, 2)), (660, 700, (0,))])
        # Ampères entiers : l'arrondi d'une phase voisine ne fait pas un appareil sur deux phases, une vraie plaque si.
        for w, arrivee, depart, attendu in ((430, 1, 0, [(600, 660, (2,))]), (430, 0, 1, [(600, 660, (2,))]), (5400, 0, 0, [(600, 660, (1, 2))])):
            points = []
            for t in range(0, 1800, 5):
                on = 600 <= t < 660
                a = [7, 6 + (arrivee if on else depart if t >= 660 else 0), 8 + 2 * on] if w == 430 else [7, 6 + 12 * on, 8 + 12 * on]
                points.append((t, 5130 + w * on, tuple(230 * x for x in a), False, 5130 + w * on))
            self.assertEqual([(c["debut"], c["fin"], analyse.actives(c["v"])) for c in analyse.cycles(iter(points))], attendu)
        self.assertEqual(analyse.vecteurs((5130, [1610, 1380, 1840]), (5570, [1610, 1610, 2070]), False), [])
        # Deux marches de puissance moyenne différente restent la même machine.
        a, b = ({**self.c(d, 60, w), "v": [w / 3] * 3, "variable": True} for d, w in ((0, 2100), (9000, 3000)))
        r, _ = self.ranger([a, b], {"PAC": [([700] * 3, True)]})
        self.assertEqual(r, {"PAC": [0, 9000]})
        self.assertEqual(set(self.ranger([a, b], {"Forage": [700] * 3})[0]), {"?"})

    def test_signal_d_une_utilisation(self):
        """Le détail montre la forme exacte d'une utilisation courte, même quand le Linky compte en ampères entiers."""
        t0 = 1_800_000_000
        with self.db:
            for t in range(t0 - 300, t0 + 400, 5):
                w = 1260 if t0 <= t < t0 + 40 else 0
                ph = (320 + w, 300, 700)
                self.db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,0)", (t, sum(ph), *(p // 230 * 230 for p in ph)))
        ihm = conso.Interface(self.cfg)
        r = ihm.signal(t0, t0 + 40, "", "1")
        self.assertEqual((r["pas"], r["points"][0][0], [p[0] for p in r["points"] if p[2][0] > 100]), (5, t0 - 60, list(range(t0, t0 + 40, 5))))
        self.assertEqual({p[2][0] for p in r["points"]}, {0, 1260})
        self.assertEqual({(p[2][1], p[2][2]) for p in r["points"]}, {(0, 0)})
        # Un four qui s'arrête pendant ce temps ne fait pas disparaître l'appareil.
        with self.db:
            self.db.execute("DELETE FROM mesures")
            for t in range(t0 - 300, t0 + 1500, 5):
                ph = (320 + 2500 * (t < t0 + 300) + 1260 * (t0 <= t < t0 + 900), 300, 700)
                self.db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)", (t, sum(ph), *ph))
        parts = {p[0]: p[2][0] for p in ihm.signal(t0, t0 + 900, "", "1")["points"]}
        self.assertEqual({parts[t] for t in range(t0, t0 + 890, 5)}, {1260})
        self.assertEqual(parts[t0 + 950], 0)
        # Des pics brefs, ou sur une seule phase, ne sont pas la borne ; un palier franc sur les trois phases, si.
        borne = {"debut": t0, "fin": t0 + 3600, "v": [1200] * 3, "variable": False}
        with self.db:
            self.db.execute("DELETE FROM mesures")
            for t in range(t0 - 300, t0 + 4000, 5):
                w = 100 + (1200 + 700 * (t >= t0 + 2400)) * (t0 <= t < t0 + 3600)
                ph = [w + 1800 * (600 <= t - t0 < 645), w + 2100 * (t % 150 < 15), w + 300 * (1000 <= t - t0 < 1900)]
                self.db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)", (t, sum(ph), *ph))
        ihm.recentes = lambda: [{"jours": 30, "nb": 3, "groupes": [{"tableau": "", "cycles": [borne]}]}]
        parts = {p[0]: p[2] for p in ihm.signal(t0, t0 + 3600, "", "1+2+3")["points"] if p}
        self.assertEqual({tuple(v) for t, v in parts.items() if t0 + 10 < t < t0 + 2390}, {(1200,) * 3})
        self.assertEqual({tuple(v) for t, v in parts.items() if t0 + 2410 < t < t0 + 3580}, {(1900,) * 3})
        # Une pompe triphasée garde ses trois phases, et le fer qui chauffe juste avant n'est pas elle, même si le compteur arrondit.
        pompe = {"debut": t0, "fin": t0 + 50, "v": [530, 530, 760], "variable": False}
        with self.db:
            self.db.execute("DELETE FROM mesures")
            for t in range(t0 - 300, t0 + 400, 5):
                on, fer = 0 <= t - t0 < 50, -35 <= t - t0 < -25 or 20 <= t - t0 < 30
                a = [2 + 2 * on, 1 + 2 * on + 9 * fer, 3 + 3 * on]
                self.db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,0)", (t, 1600 + 1820 * on + 2100 * fer, *(230 * x for x in a)))
        ihm.recentes = lambda: [{"jours": 30, "nb": 3, "groupes": [{"tableau": "", "cycles": [pompe]}]}]
        for t, _, part in ihm.signal(t0, t0 + 50, "", "1+2+3")["points"]:
            self.assertEqual(len(set(part)), 1, t - t0)
            self.assertTrue(500 < part[0] < 900 if t0 <= t < t0 + 50 else part[0] == 0, (t - t0, part))
        # Une autre machine triphasée tourne pendant la recharge : la courbe de la borne ne la montre pas.
        borne, autre = ({"debut": t0 + d, "fin": t0 + f, "v": [w] * 3, "variable": False} for d, f, w in ((0, 900, 1200), (300, 600, 800)))
        with self.db:
            self.db.execute("DELETE FROM mesures")
            for t in range(t0 - 300, t0 + 1500, 5):
                w = 100 + 1200 * (t0 <= t < t0 + 900) + 800 * (t0 + 300 <= t < t0 + 600)
                self.db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)", (t, 3 * w, w, w, w))
        ihm.recentes = lambda: [{"jours": 30, "nb": 3, "groupes": [{"tableau": "", "cycles": [borne, autre]}]}]
        for variable in (False, True):
            borne["variable"] = variable
            parts = {p[0]: p[2] for p in ihm.signal(t0, t0 + 900, "", "1+2+3")["points"]}
            self.assertEqual({tuple(parts[t]) for t in range(t0, t0 + 890, 5) if not variable or not -10 <= t - t0 - 300 < 0 and not 0 <= t - t0 - 600 <= 15}, {(1200, 1200, 1200)})
        self.assertLess(len(ihm.signal(t0 - 6 * 86400, t0, "", "1+2+3")["points"]), 800)
        self.assertEqual(ihm.signal(t0 - 9000, t0 - 8000)["points"], [])
        for x in ((t0, t0 - 1), (0, t0), (t0, t0 + 1, "", "4")):
            with self.assertRaises(ValueError):
                ihm.signal(*x)

    def test_doublons(self):
        """« C'est le même appareil » : une seule fiche, puis chacun retrouve la sienne."""
        fin = int(time.time()) // 5 * 5
        self.remplir(fin)
        with self.db:
            self.db.execute("UPDATE mesures SET total=total-700, p3=p3-700 WHERE ts BETWEEN ? AND ?", (fin - 3 * H, fin - 3 * H + 1199))
            foyer.ecrire(self.db, [{"id": "n1", "parent": None, "genre": "tableau", "nom": "Maison", "capteur": None},
                                   {"id": "n2", "parent": "n1", "genre": "piece", "nom": "Cuisine", "capteur": None},
                                   {"id": "n3", "parent": "n2", "genre": "appareil", "nom": "Bouilloire", "capteur": None}], 1)
        conso.nommer(self.db, "Four", [0, 0, 2000])
        ihm = conso.Interface(self.cfg)
        nb = lambda: {(g["nom"] if g["connu"] else "?"): g["nb"] for g in ihm.etat(2)["groupes"]}
        self.assertEqual(nb(), {"Four": 2, "?": 1})
        g = next(g for g in ihm.etat(2)["groupes"] if not g["connu"])
        ihm.fusionner({"v": g["v"], "tableau": "", "avec": "Four"})
        self.assertEqual(nb(), {"Four": 3})
        d = ihm.etat(2)["doublons"]
        self.assertEqual([(x["avec"], x["anonyme"]) for x in d], [("Four", True)])
        ihm.fusionner({"separer": d[0]["nom"]})
        self.assertEqual((nb(), ihm.etat(2)["doublons"]), ({"Four": 2, "?": 1}, []))
        # Deux appareils nommés : la maison n'en montre plus qu'un, puis le remet dans sa pièce.
        avant = foyer.lire(self.db)["noeuds"]
        ihm.nommer({"nom": "Bouilloire", "v": g["v"]})
        ihm.fusionner({"nom": "Bouilloire", "avec": "Four"})
        self.assertEqual((nb(), ihm.etat(2)["absents"]), ({"Four": 3}, []))
        self.assertNotIn("Bouilloire", [n["nom"] for n in foyer.lire(self.db)["noeuds"]])
        ihm.nommer({"nom": "Grand four", "ancien": "Four", "v": [0, 0, 2000]})
        self.assertEqual(nb(), {"Grand four": 3})
        self.assertEqual(alertes.reconnaitre(self.db, "", g["v"])[0], ["Grand four"])
        ihm.fusionner({"separer": "Bouilloire"})
        self.assertEqual(nb(), {"Grand four": 2, "Bouilloire": 1})
        places = lambda L: [(n["nom"], n["parent"]) for n in L if n["nom"] != "Grand four"]
        self.assertEqual(places(foyer.lire(self.db)["noeuds"]), places(avant))
        # Oublier l'appareil principal rend sa liberté au doublon nommé.
        ihm.fusionner({"nom": "Bouilloire", "avec": "Grand four"})
        ihm.oublier({"nom": "Grand four"})
        self.assertEqual(nb(), {"Bouilloire": 1, "?": 2})
        for x in ({"avec": "Absent", "nom": "Bouilloire"}, {"avec": "Bouilloire", "nom": "Bouilloire"}, {"avec": "Bouilloire", "v": [0, 0, 0]}, {"separer": "Bouilloire"}):
            with self.assertRaises(ValueError):
                ihm.fusionner(x)

    def test_refus_clairs(self):
        fin = int(time.time()) // 5 * 5
        self.remplir(fin)
        conso.nommer(self.db, "Lave-vaisselle", [0, 0, 2000])
        conso.nommer(self.db, "PAC piscine", [0, 0, 900], "Piscine")
        conso.enregistrer_tableau(self.db, "Piscine", fin - 9 * H, {"w": 5, "phases": [5, 0, 0], "index": None})
        ihm = conso.Interface(self.cfg)
        ihm.etat(2)
        debut = ihm.direct()["marche"][0]["debut"]
        for d in ({"debut": debut - 3600}, {"debut": debut, "nom": "PAC piscine"}, {"debut": debut, "nom": conso.RESTE}):
            with self.assertRaises(ValueError):
                ihm.corriger({"tableau": "", "appareil": "Lave-vaisselle", **d})
        self.assertEqual(ihm.etat(2)["corrections"], [])


class Forfaits(unittest.TestCase):
    TEMPO = {"jours": {"bleu": {"hp": 0.16, "hc": 0.13}, "blanc": {"hp": 0.19, "hc": 0.15}, "rouge": {"hp": 0.71, "hc": 0.16}}, "heures_creuses": ["22:00-06:00"]}
    FLEX = {"jours": {"normal": {"hp": 0.2, "hc": 0.15}, "pointe": {"hp": 0.8, "hc": 0.2}}, "heures_creuses": ["13h-18h", "20h-8h"]}

    def test_libelles_du_linky(self):
        for x, attendu in {"Toutes heures": (None, None), "Non définie": (None, None), None: (None, None), "HC": (None, "hc"), "HP": (None, "hp"), "HP  ROUGE": ("rouge", "hp"),
                           "Heures Creuses Bleu": ("bleu", "hc"), "HCJW": ("blanc", "hc"), "HPJR": ("rouge", "hp"), "Heures pleines sobriété": ("pointe", "hp"),
                           "HC pointe": ("pointe", "hc"), "Heures creuses éco": ("normal", "hc"), "PM": ("pointe", None), "HN": ("normal", None),
                           "Week-end": (None, "hc"), "Heures super creuses": (None, "hsc")}.items():
            self.assertEqual(tarifs.classer(x), attendu, x)

    def annoncer(self, db, *etapes):
        """(début, fin, libellé), une mesure par minute."""
        with db:
            db.executemany("INSERT INTO mesures VALUES(?,?,?,?,?,?,?,?)", [(t, 1000, 1000, 0, 0, 1, (t - J0) / 3.6, p) for a, b, p in etapes for t in range(a, b, 60)])

    def test_le_linky_passe_avant_les_horaires(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        self.annoncer(db, (J0 + 21 * H, J0 + 21 * H + 1800, "HP"), (J0 + 21 * H + 1800, J0 + 22 * H + 1800, "HC"))
        t = tarifs.tarif({"hp": 0.2, "hc": 0.1, "heures_creuses": ["22:00-06:00"]}).situer(db, J0, J0 + 86400)
        self.assertEqual([t.a(J0 + 21 * H + s) for s in (0, 1799, 1800, 3000)], [0.2, 0.2, 0.1, 0.1])
        self.assertEqual((t.a(J0 + 12 * H), t.a(J0 + 23 * H)), (0.2, 0.1))                  # sans mesure : les horaires saisis

    def test_tempo(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        self.annoncer(db, (J0 + 7 * H, J0 + 8 * H, "HP ROUGE"), (J0 + 86400 + 7 * H, J0 + 86400 + 8 * H, "HP BLEU"))
        t = tarifs.tarif(self.TEMPO).situer(db, J0, J0 + 3 * 86400)
        self.assertEqual([t.a(J0 + h * H) for h in (7, 12, 23, 29, 31, 36)], [0.71, 0.71, 0.16, 0.16, 0.16, 0.16])  # la couleur dure jusqu'à 6 h
        self.assertEqual(t.situation(J0 + 29 * H), ("rouge", "hc"))
        self.assertAlmostEqual(t.a(J0 + 2 * 86400 + 12 * H), (300 * .16 + 43 * .19 + 22 * .71) / 365)      # couleur inconnue : moyenne de l'année
        r = analyse.analyser(db, 2, J0 + 2 * 86400 - 1, self.TEMPO)
        self.assertEqual({(p["jour"], p["niveau"]) for p in r["periodes"]}, {("rouge", "hp"), ("bleu", "hp")})
        self.assertAlmostEqual(sum(j["cout"] for j in r["jours"]), 0.71 + 0.16, delta=0.03)

    def test_jour_cher_annonce_une_fois(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        historique.enregistrer_tarifs(db, [{"nom": "Tempo", "prix": self.TEMPO, "actuel": True}])
        self.annoncer(db, (J0 + 5 * H, J0 + 6 * H, "HC BLEU"), (J0 + 6 * H, J0 + 7 * H, "HP ROUGE"))
        self.assertIsNone(alertes.jour_cher(db, conso.DEFAUT, J0 + 5 * H + 600))
        j, titre, corps = alertes.jour_cher(db, conso.DEFAUT, J0 + 6 * H + 120)
        self.assertIn("rouge", titre)
        self.assertIn("0,71 €", corps)
        self.assertIsNone(alertes.jour_cher(db, conso.DEFAUT, J0 + 6 * H + 600, j))
        historique.enregistrer_tarifs(db, [{"nom": "Base", "prix": 0.2, "actuel": True}])
        self.assertIsNone(alertes.jour_cher(db, conso.DEFAUT, J0 + 6 * H + 120))

    def test_cout_annuel(self):
        plat, rien = [1.0] * 96, [0.0] * 96
        an = lambda p, s=plat, w=plat, saison=None: tarifs.tarif(p).annuel(s, w, saison)
        self.assertEqual(an(0.2), (0.2, None))
        self.assertAlmostEqual(an({"hp": 0.3, "hc": 0.1, "heures_creuses": ["00:00-12:00"]})[0], 0.2)
        self.assertEqual(an({"hp": 0.3, "hc": 0.1, "week_end": True}, plat, rien)[0], 0.3)
        self.assertAlmostEqual(an({"hp": 0.3, "hc": 0.1, "week_end": True}, rien, plat)[0], 0.1)
        self.assertAlmostEqual(an({"hp": 0.3, "hc": 0.2, "hsc": 0.1, "heures_creuses": ["22:00-06:00"], "heures_super_creuses": ["02:00-06:00"]})[0], (16 * .3 + 4 * .2 + 4 * .1) / 24)
        doux, froid = an(self.TEMPO)[0], an(self.TEMPO, saison={"hiver": 2, "froid": 1.6})[0]
        self.assertGreater(froid, doux * 1.1)                       # chauffer à l'électricité rend les jours rouges plus lourds
        self.assertEqual(an(self.TEMPO, rien, rien), (None, None))

    def test_saisie(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        for p in (self.TEMPO, self.FLEX, {"hp": "0,25", "hc": "0,15", "week_end": True}, {"hp": 0.3, "hc": 0.2, "hsc": 0.1, "heures_creuses": ["22h-6h"], "heures_super_creuses": ["2h-6h"]}):
            historique.enregistrer_tarifs(db, [{"nom": "x", "prix": p, "actuel": True}])
            self.assertEqual(len(tarifs.tarif(historique.prix_actuel(db, conso.DEFAUT))), 96)
        for p in ({"hp": 0.2, "hc": 0.1}, {"hp": 0.2, "hc": 0.1, "heures_creuses": ["22-06"]}, {"hp": 0.2, "hc": 0.1, "heures_creuses": ["25:00-06:00"]},
                  {"jours": {"vert": {"hp": 1, "hc": 1}}}, {"jours": {"normal": {"hp": .2, "hc": .1}, "pointe": {"hp": .8, "hc": .2}}}, {"hp": 0.3, "hc": 0.2, "hsc": 0.1, "heures_creuses": ["22h-6h"]}):
            with self.assertRaises(ValueError):
                historique.enregistrer_tarifs(db, [{"nom": "x", "prix": p, "actuel": True}])


class InjectionLinky(unittest.TestCase):
    """Le Linky d'un producteur compte lui-même ce qui part au réseau : aucun capteur à poser sur l'arrivée."""

    def test_lecture(self):
        d = trame(app=[0, 0, 0], idx=5000)
        self.assertIsNone(conso.decoder(d)["injection"])
        for p, attendu in (({"pprod": 1500, "counter": 9000}, (1500, 9000)), ({"pprod": 0, "counter": 0}, None), ({"pprod": "x", "counter": 9000}, (0, 9000)), ([], None), ({"pprod": -5, "counter": 1}, None)):
            self.assertEqual(conso.decoder({**d, "production": p})["injection"], attendu)

    def monter(self, panneaux):
        """600 W en continu ; de 11 h à 15 h, 3000 W de soleil."""
        db, achat, vente, toit = conso.ouvrir(":memory:"), 5000.0, 9000.0, 0.0
        self.addCleanup(db.close)
        journal = conso.Journal(db, injection=True)
        capteur = conso.Journal(db, {"nom": "Toit", "genre": "production"})
        for t in range(J0, J0 + 2 * 86400 + 1, 30):
            prod = 3000 if 11 <= (t - J0) % 86400 / 3600 < 15 else 0
            net = 600 - prod
            d = trame(app=[max(0, net), 0, 0], idx=round(achat))
            journal.ajouter(t, conso.decoder({**d, "production": {"pprod": max(0, -net), "counter": round(vente)}}))
            if panneaux:
                capteur.ajouter(t, {"total": prod, "w": prod, "phases": [prod, 0, 0], "plus": toit, "moins": 0, "periode": None})
            achat, vente, toit = achat + max(0, net) / 120, vente + max(0, -net) / 120, toit + prod / 120
        return analyse.analyser(db, 2, J0 + 2 * 86400 - 1, 0.2)

    def test_bilan(self):
        e = self.monter(False)["energie"]
        self.assertFalse(e["complet"] or e["production"])
        self.assertAlmostEqual(e["injecte"], 2 * 9.6, delta=0.1)
        r = self.monter(True)
        self.assertTrue(r["energie"]["complet"])
        for j in r["jours"]:
            self.assertAlmostEqual(j["kwh"], 14.4, delta=0.1)
            self.assertAlmostEqual(j["cout"], 12 * 0.2, delta=0.03)

    def test_circuit_mesure_sous_les_panneaux(self):
        """Un circuit qui tourne au soleil de midi, alors que la maison n'achète que la nuit, au prix bas."""
        db, achat, circuit = conso.ouvrir(":memory:"), 5000.0, 0.0
        self.addCleanup(db.close)
        m, t_ = [], []
        for t in range(J0, J0 + 2 * 86400 + 1, 30):
            h = (t - J0) % 86400 / 3600
            nuit, midi = 200 if h < 5 else 0, 2000 if 11 <= h < 15 else 0
            m.append((t, nuit, nuit, 0, 0, 1, achat, None))
            t_.append(("Piscine", t, midi, midi, 0, 0, circuit))
            achat, circuit = achat + nuit / 120, circuit + midi / 120
        db.executemany("INSERT INTO mesures VALUES(?,?,?,?,?,?,?,?)", m)
        db.executemany("INSERT INTO tableaux VALUES(?,?,?,?,?,?,?)", t_)
        r = analyse.analyser(db, 2, J0 + 2 * 86400 - 1, {"hp": 0.3, "hc": 0.1, "heures_creuses": ["22:00-06:00"]})
        self.assertAlmostEqual(sum(j["cout"] for j in r["jours"]), 0.2, delta=0.01)
        self.assertAlmostEqual(sum(p["cout"] for p in r["postes"]), sum(j["cout"] for j in r["jours"]), delta=0.001)

    def test_un_capteur_reseau_prime(self):
        self.assertTrue(conso.par_linky(conso.DEFAUT))
        self.assertFalse(conso.par_linky({**conso.DEFAUT, "tableaux": [{"nom": "x", "genre": "reseau"}]}))


class Production(unittest.TestCase):
    def test_signe_et_inversion(self):
        em = {"a_act_power": -900, "b_act_power": -600, "c_act_power": 0}
        d = {"total_act": 10, "total_act_ret": 20}
        m = conso.decoder_flux(em, d, inverse=True)
        self.assertEqual((m["w"], m["phases"][0], m["plus"], m["moins"]), (1500, 900, 20, 10))
        self.assertEqual(conso.decoder_flux(em, d)["w"], -1500)
        with self.assertRaises(ValueError):
            conso.decoder_flux({"a_act_power": 1}, d)

    def monter(self, reseau=True):
        """Trois jours : 600 W en continu, un four le soir, des panneaux à midi, une batterie l'après-midi."""
        db, ix = conso.ouvrir(":memory:"), defaultdict(float)
        m, f = [], []
        for t in range(J0, J0 + 3 * 86400 + 1, 20):
            h = (t - J0) % 86400 / 3600
            maison = 600 + (2600 if 19 <= h < 20 else 0)
            prod = 3000 if 11 <= h < 15 else 0
            bat = -1000 if 11 <= h < 13 else 1000 if 19 <= h < 20 else 0
            net = maison - prod - bat
            m.append((t, max(0, net), 0, 0, max(0, net), 1, ix["linky"], None))
            for n, g, w in (("Toit", "production", prod), ("Accu", "batterie", bat), ("Arrivée", "reseau", net)):
                if g != "reseau" or reseau:
                    f.append((n, g, t, w, 0, 0, w, ix[n, 0], ix[n, 1]))
                ix[n, int(w < 0)] += abs(w) * 20 / 3600
            ix["linky"] += max(0, net) * 20 / 3600
        with db:
            db.executemany("INSERT INTO mesures VALUES(?,?,?,?,?,?,?,?)", m)
            db.executemany("INSERT INTO flux VALUES(?,?,?,?,?,?,?,?,?)", f)
        self.addCleanup(db.close)
        return analyse.analyser(db, 3, J0 + 3 * 86400 - 1, 0.2)

    def test_consommation_reelle(self):
        r = self.monter()
        jour = 0.6 * 24 + 2.6                                       # ce que la maison consomme vraiment
        for j in r["jours"]:
            self.assertAlmostEqual(j["kwh"], jour, delta=0.1)
            self.assertAlmostEqual(j["cout"], j["achete"] * 0.2, delta=0.02)
        self.assertAlmostEqual(sum(p["kwh"] for p in r["postes"]), 3 * jour, delta=0.2)
        self.assertAlmostEqual(sum(p["cout"] for p in r["postes"]), sum(j["cout"] for j in r["jours"]), delta=0.02)
        self.assertEqual([(g["nb"], round(g["va"], -2)) for g in r["groupes"]], [(3, 2600)])   # le soleil n'est pas un appareil
        e = r["energie"]
        self.assertAlmostEqual(e["produit"], 36, delta=0.3)
        self.assertAlmostEqual(e["injecte"], 3 * (1.4 * 2 + 2.4 * 2), delta=0.3)
        self.assertAlmostEqual(e["autonomie"], 1 - sum(j["achete"] for j in r["jours"]) / (3 * jour), delta=0.01)
        self.assertIn("Surplus solaire peu utilisé", [c["titre"] for c in r["constats"]])

    def test_sans_capteur_reseau(self):
        r = self.monter(False)
        self.assertFalse(r["energie"]["complet"])                   # l'injection reste inconnue : rien n'est inventé
        self.assertNotIn("autonomie", r["energie"])
        self.assertAlmostEqual(r["jours"][0]["kwh"], r["jours"][0]["achete"])


def xlsx(*feuilles):
    """Petit classeur Excel fictif : textes partagés, comme dans les vrais fichiers, et nombres."""
    communs, b = [], io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", "<workbook/>")
        for n, lignes in enumerate(feuilles, 1):
            x = ""
            for i, l in enumerate(lignes, 1):
                x += f'<row r="{i}">'
                for j, v in enumerate(l):
                    if isinstance(v, str):
                        communs.append(v)
                        x += f'<c r="{chr(66 + j)}{i}" t="s"><v>{len(communs) - 1}</v></c>'
                    elif v is not None:
                        x += f'<c r="{chr(66 + j)}{i}"><v>{v}</v></c>'
                x += "</row>"
            z.writestr(f"xl/worksheets/sheet{n}.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{x}</sheetData></worksheet>')
        z.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si><t>{html.escape(c)}</t></si>" for c in communs) + "</sst>")
    return b.getvalue()


class Imports(unittest.TestCase):
    """Fichiers fictifs, construits d'après les formats publiés."""
    META = "Identifiant PRM;Type de donnees;Date de debut;Date de fin;Grandeur physique;Grandeur metier;Etape metier;Unite;Pas en minutes\n"

    def setUp(self):
        self.db = conso.ouvrir(":memory:")
        self.addCleanup(self.db.close)

    def jours(self):
        return dict(self.db.execute("SELECT jour,round(kwh,3) FROM quotidien ORDER BY jour"))

    def test_enedis_excel_quotidien(self):
        f = xlsx([["Accueil"]], [["PRM", "00000000000000"], [], ["Date", "Valeur (en kWh)"], ["26/07/2024", 7], ["27/07/2024", "NA"], ["28/07/2024", 9.5]])
        self.assertIn("2 jours lus", historique.importer(self.db, f))
        self.assertEqual(self.jours(), {"2024-07-26": 7, "2024-07-28": 9.5})

    def test_enedis_excel_courbe(self):
        t = datetime(2025, 1, 1)
        L = [[f"{t + timedelta(minutes=30 * i):%d/%m/%Y %H:%M:%S}", f"{t + timedelta(minutes=30 * i + 30):%d/%m/%Y %H:%M:%S}", 1.5] for i in range(60)]
        historique.importer(self.db, xlsx([["Début", "Fin", "Valeur (en kW)"], *L]))
        self.assertEqual(self.jours(), {"2025-01-01": 36})          # le 2 janvier est incomplet : écarté

    def test_enedis_index_et_production(self):
        bloc = lambda sens, idx: (self.META + f"0;Index;x;x;Energie active;{sens};Comptage Brut;Wh\nHorodate;Type de releve;EAS F1;EAS F2;EAS T\n"
                                  + "".join(f"2020-08-0{2 + i}T00:00:00+02:00;Arrêté quotidien;1;2;{v}\n" for i, v in enumerate(idx)))
        f = bloc("Consommation", (5000000, 5012000, 5030500)) + "\nPeriode;Identifiant calendrier fournisseur\n" + bloc("Production", (100, 9000100, 9000200))
        historique.importer(self.db, ("\ufeff" + f).encode())
        self.assertEqual(self.jours(), {"2020-08-02": 12, "2020-08-03": 18.5})

    def test_enedis_courbe_csv(self):
        t = datetime(2022, 1, 18)
        L = "".join(f"{t + timedelta(minutes=30 * i + 30):%Y-%m-%dT%H:%M:%S}+01:00;1000;\n" for i in range(48))
        historique.importer(self.db, (self.META + "0;Courbe de charge;x;x;Energie active;Consommation;Comptage Brut;W;\nHorodate;Valeur\n" + L).encode())
        self.assertEqual(self.jours(), {"2022-01-18": 24})
        with self.assertRaises(ValueError):                         # des puissances maximales ne font pas des kWh
            historique.importer(self.db, (self.META + "0;Puissance maximale quotidienne;x;x;x;Consommation;x;W;\nHorodate;Valeur\n" + L).encode())

    def test_edf_zip(self):
        heures = ["00:00:00"] + [f"{h:02}:{m}:00" for h in range(23, -1, -1) for m in ("30", "00")][:-1]
        p = "\nRécapitulatif de mes puissances atteintes en W\n\nDate et heure de relève par le distributeur;Puissance atteinte (W);Nature de la donnée\n\n30/01/2026;;\n"
        p += "".join(f"{h};2000;Réelle\n" for h in heures) + "09:09:06;9999;Réelle\n"
        i = "Date de relevé de l'index;Type d'index;Index Heures Creuses (kWh);Index Heures Pleines (kWh);Index Base (kWh)\n02/02/2026;Réel;110;220;\n01/02/2026;Réel;105;207;\n"
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("mes-puissances.csv", p.encode("latin-1"))
            z.writestr("mes-index.csv", i.encode("latin-1"))
        historique.importer(self.db, b.getvalue())
        self.assertEqual(self.jours(), {"2026-01-30": 48, "2026-02-01": 18})
        historique.importer(self.db, "Date de consommation;Consommation (kWh);Nature\n02/01/2026;19,00;Réelle\n".encode())
        self.assertEqual(self.jours()["2026-01-02"], 19)

    def test_colonnes_au_choix(self):
        f = "Client;Jour;Conso\nX;01/03/2025;12,5\nX;02/03/2025;13\n".encode()
        with self.assertRaises(imports.Inconnu) as e:
            historique.importer(self.db, f)
        self.assertEqual(e.exception.colonnes, ["Client", "Jour", "Conso"])
        historique.importer(self.db, f, {"date": "1", "valeur": "2", "nature": "kwh"})
        self.assertEqual(self.jours(), {"2025-03-01": 12.5, "2025-03-02": 13})
        historique.importer(self.db, b"d,i\n2025-01-31,1000\n2025-02-28,1400\n", {"date": "0", "valeur": "1", "nature": "index"})
        self.assertEqual(self.db.execute("SELECT count(*) FROM releves").fetchone()[0], 2)
        for mauvais in ({"date": "0", "valeur": "2", "nature": "kwh"}, {"date": "1", "valeur": "2", "nature": "x"}):
            with self.assertRaises(ValueError):
                historique.importer(self.db, f, mauvais)
        for octets in (b"", b"PK\x03\x04abime", b"\0\1\2", b"rien"):
            with self.assertRaises(ValueError):
                historique.importer(self.db, octets)

    def test_mois_calendaires_sans_releve(self):
        d = date(2025, 1, 10)
        L = "".join(f"{d + timedelta(i):%d/%m/%Y};10\n" for i in range(100) if i != 40)     # un jour manque
        historique.importer(self.db, ("Date;Valeur (en kWh)\n" + L).encode())
        h = historique.historique(self.db, conso.DEFAUT, datetime(2025, 9, 1, 12, tzinfo=conso.PARIS).timestamp())
        self.assertEqual([(m["fin"], round(m["kwh"])) for m in h["mois"]], [("2025-01-31", 220), ("2025-02-28", 280), ("2025-03-31", 310), ("2025-04-19", 190)])
        self.assertTrue(h["mois"][-1]["en_cours"])

    def test_cale_sur_les_releves(self):
        for j, i in (("2025-02-27", 1000), ("2025-03-27", 1290)):
            historique.ajouter_releve(self.db, j, i)
        L = lambda k: ("Date;Valeur (en kWh)\n" + "".join(f"{date(2025, 1, 1) + timedelta(i):%d/%m/%Y};{k}\n" for i in range(100))).encode()
        with self.assertRaisesRegex(ValueError, "bon compteur"):
            historique.importer(self.db, L(50))
        historique.importer(self.db, L(10))
        x = historique.Index(self.db)
        self.assertAlmostEqual(x.entre(date(2025, 2, 27), date(2025, 3, 27))[0], 290)       # l'index fait foi
        self.assertAlmostEqual(x.entre(date(2025, 1, 27), date(2025, 2, 27))[0], 310)
        self.assertAlmostEqual(x.a(date(2025, 3, 28))[0], 1300)
        h = historique.historique(self.db, conso.DEFAUT, datetime(2025, 9, 1, 12, tzinfo=conso.PARIS).timestamp())
        self.assertEqual([m["fin"] for m in h["mois"]], ["2025-02-27", "2025-03-27", "2025-04-10"])

    def test_par_l_interface(self):
        with tempfile.TemporaryDirectory() as d:
            ihm = conso.Interface({**conso.DEFAUT, "base": str(Path(d) / "t.db")})
            r = ihm.importer(b"a;b\n01/03/2025;12\n02/03/2025;13\n")
            self.assertEqual((r["ok"], r["colonnes"]), (False, ["a", "b"]))
            self.assertTrue(ihm.importer(b"Date;Valeur (en kWh)\n01/03/2025;12\n")["ok"])


class Reconnexion(unittest.TestCase):
    TRAME = {"etat": "ok", "phases": [{"app": 500, "iinst": 2}], "compteurs": [1000]}

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.f = Path(d.name) / "config.json"
        self.f.write_text(json.dumps({"hote": "192.168.1.9", "utilisateur": "moi", "mot_de_passe": "secret-test", "prix": 0.2}))
        self.cfg = conso.lire_config(self.f)
        self.ihm = conso.Interface(self.cfg)

    def test_adresse_de_la_maison_seulement(self):
        self.assertEqual(conso.adresse_locale("http://192.168.1.25/"), "192.168.1.25")
        for x in ("8.8.8.8", "127.0.0.1", "169.254.169.254", "exemple.fr", "192.168.1.25:80", "192.168.1.2/../x", ""):
            with self.assertRaises(ValueError, msg=x):
                conso.adresse_locale(x)

    def test_branche_et_enregistre(self):
        recus = []
        with patch.object(conso, "interroger", lambda c: recus.append(c) or self.TRAME):
            r = self.ihm.brancher({"hote": "192.168.1.30"})
        self.assertTrue(r["ok"] and r["compteur"])
        self.assertEqual(recus[0]["mot_de_passe"], "")              # jamais envoyé à une nouvelle adresse
        d = json.loads(self.f.read_text())
        self.assertEqual((d["hote"], d["prix"]), ("192.168.1.30", 0.2))
        self.assertEqual(self.f.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.cfg["hote"], "192.168.1.30")          # la collecte en cours suit

    def test_garde_le_mot_de_passe_connu(self):
        with patch.object(conso, "interroger", lambda c: self.TRAME):
            self.ihm.brancher({"hote": "192.168.1.9", "utilisateur": "moi", "mot_de_passe": ""})
        self.assertEqual(json.loads(self.f.read_text())["mot_de_passe"], "secret-test")
        with self.ihm.base() as db:
            self.assertNotIn("secret-test", json.dumps(self.ihm.liaison(db)))

    def test_echecs_expliques_sans_rien_changer(self):
        avant = self.f.read_text()
        for e, cause in ((urllib.error.HTTPError("u", 401, "", {}, None), "acces"), (OSError("x"), "injoignable"), (ValueError("x"), "autre")):
            with patch.object(conso, "interroger", side_effect=e):
                self.assertEqual(self.ihm.brancher({"hote": "192.168.1.30"}), {"ok": False, "cause": cause})
        with patch.object(conso, "interroger", lambda c: {"autre": 1}):
            self.assertEqual(self.ihm.brancher({"hote": "192.168.1.30"})["cause"], "autre")
        self.assertEqual(self.f.read_text(), avant)
        with patch.object(conso, "interroger", lambda c: {"etat": "ko"}):
            self.assertEqual(self.ihm.brancher({"hote": "192.168.1.30"}), {"ok": True, "compteur": False})

    def test_vrai_boitier_sans_linky(self):
        """Trame relevée le 30/12/2026 sur un boîtier alimenté mais pas encore câblé (identifiant remplacé)."""
        trame = {"time": "2026-12-30T22:16:49+0100", "counter": {"modulation": 2, "id": "000000000000", "state": "timeout", "type": 1}}
        with patch.object(conso, "interroger", lambda c: trame):
            self.assertEqual(self.ihm.brancher({"hote": "192.168.1.30"}), {"ok": True, "compteur": False})

    def test_recherche_d_un_boitier_muet(self):
        """Sans annonce SSDP, le boîtier est trouvé parmi les appareils de la maison, sans confondre avec les autres."""
        pages = {"192.168.1.43": b'{"counter": {"state": "timeout"}}', "192.168.1.254": b"<html>box</html>", "192.168.1.9": b'{"autre": 1}'}

        def ouvrir(url, timeout):
            return contextlib.closing(io.BytesIO(pages[url.split("/")[2]]))
        with patch.object(conso, "voisins", lambda: [f"192.168.1.{n}" for n in range(1, 255)]), \
                patch.object(conso, "page_ouverte", lambda ip: ip in pages), patch.object(conso.SANS_RENVOI, "open", ouvrir), \
                patch.object(conso.socket, "socket") as s:
            s.return_value.__enter__.return_value.recvfrom.side_effect = OSError
            self.assertEqual(conso.chercher_wifitic(.05), ["192.168.1.43"])

    def test_repart_apres_correction(self):
        r = conso.Reglage(self.cfg)
        self.assertFalse(r.change())
        self.f.write_text(json.dumps({"hote": "192.168.1.77"}))
        os.utime(self.f, (1, 1))
        self.assertTrue(r.change())
        self.assertEqual(self.cfg["hote"], "192.168.1.77")

    def test_une_seule_collecte(self):
        with conso.seul_a_collecter(self.cfg) as a, conso.seul_a_collecter(self.cfg) as b:
            self.assertEqual((a, b), (True, False))

    def test_collecte_lancee_par_l_interface(self):
        """Sans autre commande : l'adresse arrive, les mesures suivent."""
        fait = threading.Event()
        self.cfg["hote"] = ""

        def collecter(cfg):
            fait.set()
            threading.Event().wait()
        with patch.object(conso, "collecter", collecter), patch.object(conso, "veiller", lambda *a, **k: None):
            threading.Thread(target=conso.tenir_collecte, args=(self.cfg,), daemon=True).start()
            self.assertFalse(fait.wait(0.3))
            self.cfg["hote"] = "192.168.1.30"
            self.assertTrue(fait.wait(6))


class Meteo(unittest.TestCase):
    def test_hauteur_du_soleil(self):
        haut = lambda s: analyse.soleil(datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=conso.PARIS).timestamp(), 48.85, 2.35)
        self.assertAlmostEqual(haut("2026-12-31 08:43"), -0.8, delta=0.5)       # lever du soleil à Paris
        self.assertAlmostEqual(haut("2026-06-21 13:52"), 64.6, delta=0.5)
        self.assertLess(haut("2026-12-31 00:10"), -40)

    def test_archives_et_cause(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        idx = 1000
        for an, n in ((2024, 300), (2025, 600)):                    # deux fois plus, sans qu'il fasse plus froid
            historique.ajouter_releve(db, f"{an}-10-31", idx)
            idx += n
            historique.ajouter_releve(db, f"{an}-11-30", idx)
        historique.choisir_position(db, {"lieu": "Exemple", "latitude": 48.87654, "longitude": 2.34567})
        urls = []

        def rendre(url):
            urls.append(url)
            a, b = (re.search(k + r"=([\d-]+)", url) for k in ("start_date", "end_date"))
            d = datetime.fromisoformat(a[1] if a else "2026-10-01")
            fin = datetime.fromisoformat(b[1] if b else "2026-12-01")
            js = [(d + conso.timedelta(i)).date().isoformat() for i in range((fin - d).days + 1)]
            return {"daily": {"time": js, "temperature_2m_mean": [10.0] * len(js)}}
        with patch.object(conso, "lire_json", rendre):
            conso.actualiser_meteo(db, conso.DEFAUT)
            conso.actualiser_meteo(db, conso.DEFAUT)
        self.assertEqual(sum("archive" in u for u in urls), 1)      # les archives ne sont demandées qu'une fois
        self.assertTrue(all("latitude=48.9&longitude=2.3" in u for u in urls))
        h = historique.historique(db, conso.DEFAUT, datetime(2025, 12, 1, 12, tzinfo=conso.PARIS).timestamp())
        m = next(m for m in h["mois"] if m["fin"] == "2025-11-30")
        self.assertEqual((m["temp"], m["temp_avant"], m["cause"]), (10, 10, "autre"))
        froid = {"kwh": 200, "avant": 100, "temp": 5, "temp_avant": 9}
        self.assertEqual(historique.cause_meteo(froid), "meteo")
        self.assertIsNone(historique.cause_meteo({**froid, "kwh": 101}))


class Marge(unittest.TestCase):
    def test_abonnement(self):
        for c, nb, attendu in (({"isous": 20}, 3, 4000), ({"isous": 30}, 1, 6000), ({"psous": 9}, 3, 3000), ({"psous": 9}, 1, 9000), ({"psous": "x"}, 3, None),
                               ({"isous": 0}, 3, None), ({"isous": float("nan")}, 3, None), ({"isous": 1e9}, 3, None), ({}, 1, None)):
            self.assertEqual(conso.souscrit(c, nb), attendu, c)
        d = trame(amp=[0, 1, 3], total=1370)
        d["counter"]["isous"] = 20
        self.assertEqual(conso.decoder(d)["souscrit"], 4000)

    def test_watts_factures_et_pointe(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = {**conso.DEFAUT, "base": str(Path(d) / "t.db")}
            t, ihm = int(time.time()) - 600, conso.Interface(cfg)
            with contextlib.closing(conso.ouvrir(cfg["base"])) as db:
                for i in range(0, 601, 10):
                    conso.enregistrer(db, t + i, conso.decoder(trame(amp=[0, 1, 9 if i == 300 else 3], total=2750 if i == 300 else 1370, idx=1000 + round(i * 800 / 3600))))
                conso.battre(db, t + 600, t + 600, permis=4000)
                self.assertEqual(conso.pointe(db, t, t + 600, 3)["ts"], t + 300)
                conso.battre(db, t + 600, t + 600)                  # une trame sans abonnement ne l'efface pas
            x = ihm.direct()
            self.assertAlmostEqual(x["watts"], 800, delta=31)
            self.assertEqual(x["marge"]["permis"], 4000)
            self.assertAlmostEqual(sum(x["marge"]["phases"]), 1370)
            with contextlib.closing(conso.ouvrir(cfg["base"])) as db:
                db.execute("UPDATE mesures SET idx=NULL")
                self.assertIsNone(conso.watts(db, t + 600))
                db.execute("UPDATE mesures SET idx=600-ts+?", (t,))
                self.assertIsNone(conso.watts(db, t + 600))         # compteur remplacé


class Voyant(unittest.TestCase):
    def test_etats(self):
        t = 1_000_000
        for l, muets, niveau, titre in [
                (None, [], "absent", "WifiTIC non branché"),
                ((t - 5, t - 5, None), [], "ok", "WifiTIC connecté"),
                ((t - 5, t - 5, None), ["PAC"], "attention", "Capteur muet"),
                ((t - 5, t - 90, "injoignable"), [], "attention", "Reconnexion en cours"),
                ((t - 5, t - 900, "injoignable"), [], "panne", "WifiTIC injoignable"),
                ((t - 5, None, "tic"), [], "panne", "Compteur non lu"),
                ((t - 5, t - 900, None), [], "panne", "WifiTIC muet"),
                ((t - 5, t - 900, "broker"), [], "panne", "Relais MQTT injoignable"),
                ((t - 900, t - 900, None), [], "panne", "Enregistrement arrêté"),
                ((t - 900, t - 900, "acces"), [], "panne", "Accès refusé")]:
            with self.subTest(titre):
                self.assertEqual(conso.etat_liaison(l, t, muets)[:2], (niveau, titre))

    def test_collecte(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        cfg = {**conso.DEFAUT, "base": str(Path(d.name) / "t.db"), "intervalle_s": 0}
        ihm = conso.Interface(cfg)
        self.assertEqual(ihm.direct()["liaison"]["niveau"], "absent")
        refus = urllib.error.HTTPError("http://x", 401, "non", {}, io.BytesIO())
        self.addCleanup(refus.close)
        for reponse, niveau, titre in [
                ({"phases": [{"app": 700}]}, "ok", "WifiTIC connecté"),
                (OSError("coupé"), "attention", "Reconnexion en cours"),
                ({"Etat": "nok"}, "attention", "Reconnexion en cours"),
                ({"phases": [{"app": 700}]}, "ok", "WifiTIC connecté"),
                (refus, "panne", "Accès refusé")]:
            with patch.object(conso, "interroger", side_effect=[reponse]), patch("builtins.print"):
                try:
                    conso.collecter(cfg, tours=1)
                except SystemExit:
                    self.assertIs(reponse, refus)
            l = ihm.direct()["liaison"]
            self.assertEqual((l["niveau"], l["titre"]), (niveau, titre))
        self.assertIsNotNone(l["vu"])


class Historique(unittest.TestCase):
    ENTETE = '"Numero de compteur";"Numero d\'appareil";Energie;"Date de la rélève";Relève;"Consommation";"Totale"\n'
    MAINTENANT = int(datetime(2026, 11, 20, 12, tzinfo=conso.PARIS).timestamp())

    def setUp(self):
        """Trois ans de relevés au 27 : 600 kWh par mois, puis 1000 de juin à octobre la dernière année."""
        self.db, idx, lignes = conso.ouvrir(":memory:"), 10000, []
        self.addCleanup(self.db.close)
        for n in range(37):
            a, m = divmod(2023 * 12 + 9 + n, 12)
            if n:
                idx += 1000 if n > 24 and 6 <= m + 1 <= 10 else 600
            lignes.append(f'123;456;ELEC;27/{m + 1:02}/{a};"BASE : {idx} kWh";"x";"x"')
            if (a, m + 1) == (2025, 8):
                lignes.append(f'123;456;ELEC;30/08/2025;"BASE : {idx + 50} kWh";"x";"x"')
        self.nb = historique.importer_releves(self.db, self.ENTETE + "\n".join(reversed(lignes)) + "\n\n")
        historique.enregistrer_tarifs(self.db, [
            {"nom": "Base", "prix": "0,20", "abonnement": 24, "actuel": True},
            {"nom": "HC", "prix": {"hp": 0.21, "hc": 0.16, "heures_creuses": ["22:00-06:00"]}, "abonnement": 24}])

    def test_mois_annees_et_hausse(self):
        self.assertEqual(self.nb, 38)
        h = historique.historique(self.db, conso.DEFAUT, self.MAINTENANT)
        self.assertEqual(len(h["mois"]), 36)                     # le relevé du 30 août ne coupe pas le mois
        self.assertEqual([round(a["kwh"]) for a in h["annees"]], [7200, 7200, 9200])
        self.assertEqual(h["douze"]["kwh"], 9200)
        self.assertAlmostEqual(h["douze"]["cout"], 9200 * 0.2 + 288, delta=1)
        self.assertEqual([(a["an"], a["kwh"], a["en_cours"]) for a in h["civiles"]], [(2024, 7200, False), (2025, 7200, False), (2026, 8000, True)])
        self.assertIsNone(h["civiles"][0]["croissance"])
        self.assertAlmostEqual(h["civiles"][1]["croissance"], 0, delta=0.01)
        self.assertAlmostEqual(h["civiles"][2]["croissance"], 8000 / 6000 - 1)      # mêmes dates un an plus tôt
        p = h["projection"]                                      # deux mois connus en 2023, sur douze égaux
        self.assertEqual((p["an"], p["connu"], p["annees"]), (2023, 1200, 2))
        self.assertAlmostEqual(p["kwh"], 7200)
        self.assertLessEqual(p["bas"], p["kwh"])
        self.assertLessEqual(p["kwh"], p["haut"])
        x, = h["hausses"]
        self.assertEqual((x["de"], x["a"], round(x["part"], 2)), ("2026-05-28", "2026-10-27", 1))
        self.assertAlmostEqual(sum(v for k, v in h["repartition"].items() if k in ("base", "hiver", "ete", "autre")), 9200)
        hc = h["tarifs"][1]
        self.assertIsNone(hc["an"])                              # pas de profil horaire : pas de montant inventé
        self.assertAlmostEqual(hc["seuil"], 0.2)
        self.assertEqual((h["pics"], h["profil"]), ([], None))

    def test_montant_paye_par_annee(self):
        db = conso.ouvrir(":memory:")
        for a in (2023, 2024, 2025):
            for m in range(1, 13):
                historique.ajouter_releve(db, f"{a}-{m:02}-27", ((a - 2023) * 12 + m) * 100)
        historique.enregistrer_tarifs(db, [{"nom": "Base", "prix": 0.2, "abonnement": 10, "actuel": True}])
        maintenant = datetime(2025, 12, 28, 12, tzinfo=conso.PARIS).timestamp()
        an = lambda: {c["an"]: (round(c["cout"], 2), round(c["facture"], 3)) for c in historique.historique(db, conso.DEFAUT, maintenant, [])["civiles"]}
        self.assertEqual(an(), {2024: (360, 0), 2025: (360, 0)})
        historique.ajouter_facture(db, "2024-12-28", "2025-12-27", 500, 1200)           # l'année entière
        historique.ajouter_facture(db, "2023-12-28", "2024-01-27", 60, 100)             # un mois : 60 au lieu de 30
        historique.ajouter_facture(db, "2024-01-20", "2024-01-27", 99, 20)              # doublon ignoré
        self.assertEqual(an(), {2024: (390, round(31 / 366, 3)), 2025: (500, 1)})
        historique.supprimer(db, "facture", "2024-12-28/2025-12-27")
        historique.ajouter_facture(db, "2024-11-28", "2025-01-27", 122, 200)            # à cheval : 30 jours puis 31, à 2 par jour
        self.assertEqual(an(), {2024: (420, round(61 / 366, 3)), 2025: (392, round(31 / 365, 3))})

    def test_fournisseur(self):
        self.assertEqual(historique.fournisseur(self.db), "")
        historique.choisir_fournisseur(self.db, "  Mon   fournisseur " + "x" * 60)
        self.assertEqual(historique.fournisseur(self.db), ("Mon fournisseur " + "x" * 60)[:40])
        historique.choisir_fournisseur(self.db, None)
        self.assertEqual(historique.fournisseur(self.db), "")

    def test_structure_du_prix(self):
        # 600 kWh à 0,10 € HT, abonnement 18 € HT, total 144 € TTC dont 24 € d'abonnement TTC
        historique.ajouter_facture(self.db, "2026-02-27", "2026-03-27", "144,00", None, 60, 18)
        historique.tarif_depuis(self.db, conso.DEFAUT, "2026-02-28/2026-03-27")
        h = historique.historique(self.db, conso.DEFAUT, self.MAINTENANT)
        t = h["tarifs"][0]
        self.assertEqual((t["prix"], t["energie_ht"], t["abonnement_ht"], t["estime"]), (0.2, 0.1, 18, False))
        reel, = [m for m in h["mois"] if m["reel"]]
        self.assertEqual((reel["fin"], reel["cout"], reel["detail"]), ("2026-03-27", 144, {"energie": 60, "abonnement": 18, "taxes": 66}))
        autre = h["mois"][-1]                                    # 1000 kWh, calculé avec le même tarif
        self.assertAlmostEqual(autre["cout"], 224)
        self.assertAlmostEqual(autre["detail"]["taxes"], 224 - 100 - 18)
        self.assertEqual(h["factures"][0]["kwh"], 600)
        with self.assertRaises(ValueError):
            historique.ajouter_facture(self.db, "2026-04-27", "2026-05-27", 50, None, 60, 18)

    def test_entre_deux_releves(self):
        """Le WifiTIC prolonge les relevés ; la comparaison reste possible hors des jours de relevé."""
        t = int(datetime(2026, 11, 10, tzinfo=conso.PARIS).timestamp())
        idx = self.db.execute("SELECT max(idx) FROM releves").fetchone()[0]
        historique.ajouter_releve(self.db, "2026-11-01", idx + 90)
        self.db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,500,500,0,0,1,?)",
                            [(t + k * 10, (idx + 300) * 1000 + k) for k in range(8641)])
        self.db.execute("INSERT INTO sessions VALUES(?,?,7)", (t, t + H))
        self.db.executemany("INSERT INTO tableaux VALUES('PAC',?,2000,2000,0,0,NULL)", [(t + k * 10,) for k in range(360)])
        h = historique.historique(self.db, conso.DEFAUT, t + 86400 + H)
        self.assertEqual(h["annees"][-1]["fin"], "2026-11-10")
        self.assertIsNone(h["annees"][-1]["compare"])            # aucun point commun avec l'an passé depuis le 27
        self.assertEqual((h["douze"]["fin"], h["douze"]["kwh"]), ("2026-10-27", 9200))
        self.assertEqual([a["nom"] for a in h["pics"][0]["appareils"]], [historique.VOITURE, "PAC"])

    def test_saisies_refusees(self):
        for f in (lambda: historique.ajouter_releve(self.db, "2026-01-05", 1),
                  lambda: historique.importer_releves(self.db, self.ENTETE + '1;2;ELEC;05/11/2026;"BASE : 3 kWh";;'),
                  lambda: historique.importer_releves(self.db, "a;b\n1;2"),
                  lambda: historique.ajouter_facture(self.db, "2026-02-01", "2026-01-01", 10),
                  lambda: historique.enregistrer_tarifs(self.db, [{"nom": "x", "prix": 0.2}])):
            with self.assertRaises(ValueError):
                f()
        self.assertEqual(self.db.execute("SELECT count(*) FROM releves").fetchone()[0], 38)

    def test_heures_pleines_et_creuses(self):
        db = conso.ouvrir(":memory:")
        historique.importer_releves(db, self.ENTETE + '1;2;ELEC;27/10/2026;"HP : 1 200 kWh HC : 800 kWh";;')
        self.assertEqual(db.execute("SELECT idx FROM releves").fetchone()[0], 2000)

    def test_avec_mesures(self):
        db = conso.ouvrir(":memory:")
        remplir(db, [(J0 + j * 86400 + 2 * H, H, (6000, 0, 0), "x") for j in range(9)], 9, False)
        historique.enregistrer_tarifs(db, [
            {"nom": "Base", "prix": 0.20, "actuel": True},
            {"nom": "HC", "prix": {"hp": 0.21, "hc": 0.16, "heures_creuses": ["22:00-06:00"]}}])
        h = historique.historique(db, conso.DEFAUT, J0 + 9 * 86400 - 1, [("Four", J0, J0 + 10 * 86400, 6000)])
        self.assertAlmostEqual(h["pics"][0]["va"], 6450, delta=60)
        self.assertEqual(h["pics"][0]["appareils"], [{"nom": "Four", "va": 6000}])
        self.assertAlmostEqual(sum(h["profil"]), 0.45 * 24 + 6, delta=0.4)
        self.assertAlmostEqual(h["tarifs"][1]["part_hc"], (0.45 * 8 + 6) / (0.45 * 24 + 6), delta=0.02)
        self.assertLess(h["tarifs"][1]["an"], h["tarifs"][0]["an"])
        self.assertEqual(db.execute("SELECT count(*) FROM bilans").fetchone()[0], 8)     # le jour en cours n'est pas figé


class Couts(unittest.TestCase):
    PRIX = {"hp": 0.20, "hc": 0.10, "heures_creuses": ["22:00-06:00"]}

    def controler_somme(self, r):
        """La somme des postes est le total du compteur, chaque jour."""
        for i, j in enumerate(r["jours"]):
            self.assertAlmostEqual(sum(v[i] for v in r["par_jour"].values()), j["kwh"], delta=0.05)
        self.assertAlmostEqual(sum(p["cout"] for p in r["postes"]), sum(j["cout"] for j in r["jours"]), delta=0.05)

    def test_tarif(self):
        t = analyse.tarif(self.PRIX)
        self.assertEqual([t[q] for q in (0, 23, 24, 87, 88, 95)], [0.10, 0.10, 0.20, 0.20, 0.10, 0.10])
        self.assertEqual(analyse.tarif(0.2), [0.2] * 96)
        self.assertIsNone(analyse.tarif(None))

    def test_postes_sans_capteur(self):
        db = conso.ouvrir(":memory:")
        remplir(db, maison(9), 9, False)
        r = conso.analyser(db, 9, J0 + 9 * 86400 - 1, self.PRIX)
        self.controler_somme(r)
        p = {x["piste"]: x for x in r["postes"]}
        self.assertAlmostEqual(p["ballon d'eau chaude"]["cout"], 9 * 2.2 * 3 * 0.10, delta=0.3)     # 2 h à 5 h : creuses
        self.assertAlmostEqual(p["pompe de filtration"]["cout"], 9 * 0.9 * 6 * 0.20, delta=0.5)                  # 10 h à 16 h : pleines
        self.assertEqual(r["variations"]["postes"][0]["nom"], next(x["nom"] for x in r["postes"] if "borne de recharge" in (x["piste"] or "")))

    def test_four_pendant_une_charge(self):
        db = conso.ouvrir(":memory:")
        charge = (J0 + 20 * H, 4 * H, (3700, 3700, 3700), "voiture")
        remplir(db, [charge, (J0 + 21 * H, H, (0, 0, 2600), "four")], 2, False)
        db.execute("INSERT INTO sessions VALUES(?,?,44.4)", (charge[0], charge[0] + charge[1]))
        r = conso.analyser(db, 2, J0 + 2 * 86400 - 1)
        self.assertEqual([(g["phases"], g["nb"]) for g in r["groupes"]], [("3", 1)])
        self.controler_somme(r)

    def test_arret_manque(self):
        """Un démarrage sans arrêt reconnu ne doit pas rester compté des jours."""
        def points():
            for t in range(J0, J0 + 86400, 5):
                k = (t - J0) / H
                p1 = 2000 if 1 <= k < 2 else 1400 if 2 <= k < 2.5 else 0        # s'éteint en deux temps
                yield t, 150 + p1, (150 + p1, 0, 0), 1, 150 + p1
        for c in analyse.cycles(points()):
            self.assertLess(c["fin"], J0 + 3 * H)

    def test_alerte_impossible(self):
        """Un appareil ne tourne pas deux fois à la fois : pas d'alerte si une autre utilisation tombe pendant la longue."""
        cycle = lambda h, n, fini=True: {"debut": h * H, "fin": h * H + n, "complet": fini, "en_cours": not fini}
        courts, long = [cycle(h, 240) for h in (1, 2, 3)], cycle(10, 5 * H, False)
        g = {"nom": "G1", "variable": False, "cycles": [*courts, long]}
        self.assertTrue(analyse.anormal(g, long))
        self.assertFalse(analyse.anormal({**g, "cycles": [*g["cycles"], cycle(12, 240)]}, long))

    def test_appareil_rattache_au_mauvais_tableau(self):
        db = conso.ouvrir(":memory:")
        remplir(db, [(J0 + h * H, H, (900, 0, 0), "clim") for h in (3, 10, 27, 34)], 2, False)
        with db:
            db.executemany("INSERT INTO tableaux VALUES('Piscine',?,30,10,10,10,NULL)", [(t,) for t in range(J0, J0 + 2 * 86400, 60)])
        conso.nommer(db, "Clim", (900, 0, 0), "Piscine")
        r = conso.analyser(db, 2, J0 + 2 * 86400 - 1)
        self.assertEqual([(g["nom"], g["lieu"], g["nb"]) for g in r["groupes"]], [("Clim", "Piscine", 4)])
        self.assertIn("Tableau à corriger", [c["titre"] for c in r["constats"]])
        self.controler_somme(r)
        conso.nommer(db, "Clim", (900, 0, 0), "Maison", "Clim")
        r = conso.analyser(db, 2, J0 + 2 * 86400 - 1)
        self.assertNotIn("Tableau à corriger", [c["titre"] for c in r["constats"]])
        self.assertIn("Clim", next(x for x in r["lieux"] if x["nom"] == "Maison")["appareils"])

    def test_shelly(self):
        em = {"a_aprt_power": 100, "b_aprt_power": 200, "c_aprt_power": 300, "total_act_power": 540}
        m = conso.decoder_shelly(em, {"total_act": 1234.5}, (2, 3, 1))
        self.assertEqual((m["phases"], m["w"], m["index"], m["sens"]), ([300, 100, 200], 540, 1234.5, True))
        self.assertFalse(conso.decoder_shelly({**em, "total_act_power": -5}, None)["sens"])
        with self.assertRaises(ValueError):
            conso.decoder_shelly({**em, "b_aprt_power": None}, None)

    def test_meteo_position_arrondie(self):
        urls, vrai = [], conso.lire_json
        conso.lire_json = lambda u: urls.append(u) or {"daily": {"time": ["2026-11-02"], "temperature_2m_mean": [7.5]}}
        self.addCleanup(setattr, conso, "lire_json", vrai)
        db = conso.ouvrir(":memory:")
        self.assertEqual(conso.actualiser_meteo(db, dict(conso.DEFAUT)), 0)
        self.assertEqual(urls, [])                              # rien n'est envoyé sans réglage
        conso.actualiser_meteo(db, {**conso.DEFAUT, "meteo": {"latitude": 48.87654, "longitude": 2.34567}})
        self.assertIn("latitude=48.9&longitude=2.3", urls[0])
        self.assertNotIn("48.8765", urls[0])

    def test_premiere_ouverture_simultanee(self):
        with tempfile.TemporaryDirectory() as d, ThreadPoolExecutor(8) as g:
            for n in range(12):
                for cols in g.map(self.colonnes, [str(Path(d) / f"{n}.db")] * 8):
                    self.assertIn("tableau", cols)

    @staticmethod
    def colonnes(chemin):
        with contextlib.closing(conso.ouvrir(chemin)) as db:
            return [c[1] for c in db.execute("PRAGMA table_info(appareils)")]

    def test_ancienne_base(self):
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / "a.db")
            db = conso.sqlite3.connect(f)
            db.execute("CREATE TABLE appareils(nom TEXT PRIMARY KEY, p1 REAL, p2 REAL, p3 REAL)")
            db.execute("INSERT INTO appareils VALUES('Four',0,0,2600)")
            db.commit()
            db.close()
            db = conso.ouvrir(f)
            self.assertEqual(db.execute("SELECT nom,tableau FROM appareils").fetchall(), [("Four", "")])
            db.close()

    def test_maison_a_quatre_tableaux(self):
        maintenant = int(datetime(2026, 12, 15, 19, tzinfo=conso.PARIS).timestamp())
        self.addCleanup(setattr, demo, "JOURS", demo.JOURS)
        demo.JOURS = 28
        db = conso.ouvrir(":memory:")
        evts, _ = demo.generer(db, maintenant)
        db.execute("DELETE FROM tableaux WHERE ts>?", (maintenant - 45,))       # capteurs un peu en retard
        r = conso.analyser(db, 14, maintenant, demo.PRIX)
        self.controler_somme(r)
        self.assertEqual(r["postes"][0]["nom"], demo.PAC)
        titres = [c["titre"] for c in r["constats"]]
        for t in ("Résistance d'appoint probable", "Plus que ce que le froid explique", "Appareil qui ne s'arrête pas", "Piscine active en plein froid"):
            self.assertIn(t, titres)

        def vrai(nom):
            return sum(sum(v) * demo.COSPHI[tab] * (min(d + l, maintenant) - d) / 3.6e6
                       for d, l, v, n, tab in evts if n == nom and r["debut"] <= d < maintenant)
        p = {x["nom"]: x["kwh"] for x in r["postes"]}
        self.assertAlmostEqual(p["Four"], vrai("four"), delta=0.1 * vrai("four"))
        self.assertAlmostEqual(p["Voiture"], vrai("voiture"), delta=0.1 * vrai("voiture"))
        forage = next(x["kwh"] for x in r["postes"] if "forage" in (x["piste"] or ""))
        self.assertAlmostEqual(forage, vrai("forage"), delta=0.1 * vrai("forage"))


class Traces(unittest.TestCase):
    """Deviner un appareil d'après la forme de ses marches."""

    def deviner(self, va, marches, phases=1, jours=10):
        v = [va / phases if i < phases else 0 for i in range(3)]
        cs = [{"debut": J0 + j * 86400 + h * H, "fin": J0 + j * 86400 + h * H + d, "complet": True}
              for j in range(jours) for h, d in marches(j)]
        return traces.deviner(v, cs, conso.local)

    def test_savoir_de_la_maison(self):
        """« Mon forage est en triphasé » écarte la suggestion en monophasé, pour tous les inconnus, et s'oublie."""
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        savoir.creer_table(db)
        eq = lambda a, b: analyse.ressemble(a, b, 0.15) is not None
        mono, tri = [690, 0, 0], [560, 560, 600]
        def non(v, n, tableau=""):
            return savoir.ecarter(savoir.lire(db), {}, v, tableau, n, eq)
        savoir.poser(db, "pompe de forage", "3")
        self.assertEqual((non(mono, 1), non(tri, 3)), (({"pompe de forage"}, set()), (set(), {"pompe de forage"})))
        cs = [{"debut": J0 + k * 5 * H, "fin": J0 + k * 5 * H + 180, "complet": True} for k in range(12)]
        self.assertIn("pompe de forage", traces.deviner(mono, cs, conso.local)[0])
        self.assertNotIn("pompe de forage", traces.deviner(mono, cs, conso.local, *non(mono, 1))[0])
        savoir.poser(db, "pompe de forage", "absent")
        self.assertEqual(([f["genre"] for f in savoir.lire(db)], non(tri, 3)[0]), (["absent"], {"pompe de forage"}))
        savoir.poser(db, "micro-ondes", "pas", [1260, 0, 0])
        self.assertEqual([("micro-ondes" in non(v, 1, t)[0]) for v, t in (([1280, 0, 0], ""), ([1280, 0, 0], "PAC"), ([700, 0, 0], ""))], [True, False, False])
        for x in (("licorne", "3"), ("four", "3"), ("four", "9"), ("four", "pas"), ("four", "pas", [0, 0, 0])):
            with self.assertRaises(ValueError):
                savoir.poser(db, *x)
        for f in savoir.lire(db):
            savoir.retirer(db, f["id"])
        self.assertEqual(non(mono, 1), (set(), set()))
        # Un appareil déjà nommé apprend la même chose, dans toutes les langues ; une réponse l'emporte.
        self.assertEqual(savoir.appris({"Pompe du forage": 3, "Radiateur": 1}, []), {"pompe de forage": (3, "Pompe du forage")})
        self.assertIn("pompe de forage", savoir.appris({langues.dico("en")["noms"]["pompe de forage"]: 3}, []))
        self.assertEqual(savoir.appris({"Forage": 3}, [{"type": "pompe de forage", "genre": "1"}]), {})
        self.assertEqual(savoir.appris({"Forage": 3, "Vieux forage": 1}, []), {})
        # Sans rien savoir, le même appareil n'est jamais proposé en monophasé et en triphasé à la fois.
        f = "pompe de forage"
        self.assertEqual(savoir.trancher([([f], 3, {f: .6}), ([f], 1, {f: .3}), (["four"], 1, {f: .9})]), {(f, 1)})
        self.assertEqual(savoir.trancher([([f], 3, {f: .6}), (["radiateur"], 1, {})]), set())
        # Mesures réelles : deux marches triphasées de moins d'une minute l'emportent sur une seule marche monophasée.
        tri2 = [{"debut": J0 + a * H, "fin": J0 + a * H + d, "complet": True, "kwh": 0} for a, d in ((2, 45), (10, 205))]
        credits = [traces.poids(traces.indices(v, c, conso.local), len(c))[f] for v, c in
                   (([504, 504, 687], tri2), ([690, 0, 0], [{**tri2[0], "fin": tri2[0]["debut"] + 170}]))]
        self.assertGreater(credits[0], credits[1])

    def test_horaires(self):
        """L'heure départage, sans jamais l'emporter sur la puissance ; les habitudes remplacent peu à peu les repères."""
        noms = lambda h: self.deviner(1260, lambda j: [(h + j % 3 / 6, 40)])[0]
        self.assertEqual((noms(7.5)[0], noms(19.3)[0]), ("machine à café", "micro-ondes"))
        self.assertNotIn("four", self.deviner(690, lambda j: [(19, 170)])[0])
        for nom, t in (("Cafetière", "machine à café"), ("Four à micro-ondes", "micro-ondes"), ("Mon four", "four"), ("Coffee machine", "machine à café"),
                       ("Lave-vaisselle", "lave-vaisselle"), ("Télé", None), ("咖啡机", "machine à café")):
            self.assertEqual(savoir.type_de(nom), t, nom)
        jour = lambda j, h: conso.local(conso.minuit(J0, j) + h * H)
        hab = horaires.apprendre([jour(j, 7 if jour(j, 12).weekday() < 5 else 10) for j in range(21)])
        self.assertEqual(horaires.decrire(hab)["quand"], [("semaine", [[7, 8]]), ("weekend", [[10, 11]])])
        self.assertEqual(horaires.decrire(horaires.apprendre([jour(j, 7) for j in range(4)]))["quand"], [])
        self.assertEqual(horaires.plages([1] * 48), [])
        self.assertEqual(horaires.plages([9, 9] + [0] * 44 + [9, 9]), [[23, 1]])
        soir = horaires.apprendre([jour(j, 21) for j in range(30)])     # cette maison prend son café le soir
        self.assertGreater(horaires.attendu(jour(31, 21), "machine à café", soir), horaires.attendu(jour(31, 8), "machine à café", soir))
        self.assertLess(horaires.attendu(jour(31, 21), "machine à café"), horaires.attendu(jour(31, 8), "machine à café"))

    def test_heure_departage(self):
        """Deux appareils nommés de puissance voisine : l'heure tranche, mais pas contre la puissance ni contre une correction."""
        def ranger(w, h, faites=()):
            c = {"debut": conso.minuit(J0, 1) + int(h * H), "v": [w, 0, 0], "va": w, "complet": True, "en_cours": False, "kwh": 0.01}
            c["fin"] = c["debut"] + 40
            gs = analyse.regrouper([c], {"Café": [1250, 0, 0], "Micro-ondes": [1270, 0, 0]}, faites=[{**f, "debut": c["debut"], "v": c["v"], "fin": c["fin"], "tableau": ""} for f in faites])
            return next(g["nom"] for g in gs)
        self.assertEqual([ranger(1260, h) for h in (7.5, 19.5)], ["Café", "Micro-ondes"])
        self.assertEqual(ranger(1260, 19.5, [{"nom": "Café", "refus": ["Micro-ondes"]}]), "Café")
        loin = lambda h: next(g["nom"] for g in analyse.regrouper([{"debut": conso.minuit(J0, 1) + int(h * H), "fin": conso.minuit(J0, 1) + int(h * H) + 40, "v": [1250, 0, 0], "va": 1250,
                              "complet": True, "en_cours": False, "kwh": 0.01}], {"Café": [1250, 0, 0], "Micro-ondes": [1370, 0, 0]}))
        self.assertEqual(loin(19.5), "Café")

    def test_formes(self):
        cas = {
            "four": (2500, lambda j: [(19 + j % 3 / 4, 600)] + [(19 + j % 3 / 4 + .25 + k * .1, 150) for k in range(6)]),
            "lave-vaisselle": (2000, lambda j: [(20 + j % 4 / 3, 700), (21 + j % 4 / 3, 800)]),
            "lave-linge": (2000, lambda j: [(9 + j * 5 % 11, 1000)] if j % 2 else []),
            "ballon d'eau chaude": (2200, lambda j: [(2, 3 * H)]),
            "pompe de filtration": (900, lambda j: [(10, 6 * H)]),
            "climatisation": (1100, lambda j: [(13 + j * 3 % 9, (2 + j % 3) * H)]),
            "bouilloire": (2100, lambda j: [(7 + j % 3 / 5, 180), (16 + j % 4 / 3, 150)]),
        }
        for nom, (va, m) in cas.items():
            self.assertEqual(self.deviner(va, m)[0][0], nom)
        # Ceux qui servent peu sont proposés parmi d'autres.
        for nom, va, m in (("défroisseur", 1850, lambda j: [(9.5 + j, 400)] if j % 4 == 0 else []),
                           ("fer à repasser", 2300, lambda j: [(15 + k / 60, 20) for k in range(30)] if j % 5 == 0 else [])):
            self.assertIn(nom, self.deviner(va, m)[0])
        self.assertEqual(self.deviner(7000, lambda j: [(20 + j % 4, 4 * H)] if j % 3 == 0 else [], 3)[0], ["borne de recharge"])

    def test_borne_de_recharge(self):
        """Une charge lente en triphasé est proposée dès le début, sans attendre la fin ; un forage ou une pompe à chaleur restent ce qu'ils sont."""
        def essai(minutes, fini, v=(1370, 1142, 1142), variable=False):
            c = {"debut": J0, "fin": J0 + int(minutes * 60), "v": list(v), "va": sum(v), "complet": fini, "en_cours": not fini, "variable": variable}
            return analyse.resumer({"nom": "G1", "v": list(v), "cycles": [c], "connu": False, "variable": variable, "tableau": ""}, J0 - H)
        for minutes, fini in ((2, False), (20, False), (90, False), (6 * 60, True)):
            self.assertIn("borne de recharge", essai(minutes, fini)["pistes"], minutes)
        for minutes, fini in ((20, False), (6 * 60, True)):
            self.assertEqual(essai(minutes, fini)["piste"], "borne de recharge", minutes)
        self.assertIn("en marche depuis 20 min", essai(20, False)["indices"])
        self.assertNotIn("borne de recharge", essai(3, True, (560, 560, 600))["pistes"])
        self.assertNotIn("borne de recharge", essai(20, True, (1000, 1000, 1000))["pistes"])
        self.assertIn("borne de recharge", essai(5 * 60, True, (2400, 2300, 2300), True)["pistes"])
        self.assertEqual(essai(20, True, (900, 900, 900), True)["pistes"], ["pompe à chaleur"])

    def test_puissance_reelle(self):
        """Une voiture paie presque tout ce qu'elle prend, des veilles la moitié : chacun garde ses kWh, et la somme reste le compteur."""
        jour, usages = conso.minuit(J0, 1), []
        usages += [(jour + 14 * H, 3 * H, (1200, 1200, 1200), 4100)]                                  # la voiture
        usages += [(jour + h * H, 900, (0, 1500, 0), 900) for h in (8, 10, 12)]                        # un moteur
        def essai(avec_index):
            db, idx, lignes = conso.ouvrir(":memory:"), 0.0, []
            self.addCleanup(db.close)
            for t in range(jour, jour + 24 * H, 5):
                on = [(v, w) for a, d, v, w in usages if a <= t < a + d]
                p = [400 + sum(v[i] for v, _ in on) for i in range(3)]
                idx += (600 + sum(w for _, w in on)) * 5 / 3600
                lignes.append((t, sum(p), *p, 1, int(idx) if avec_index else None))
            with db:
                db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,?,?,?,?,?,?)", lignes)
            conso.nommer(db, "Borne", (1200, 1200, 1200))
            conso.nommer(db, "Pompe", (0, 1500, 0))
            r = analyse.analyser(db, 1, jour + 24 * H - 1, prix=0.2)
            return idx / 1000, {p["nom"]: p for p in r["postes"]}, {g["nom"]: g for g in r["groupes"]}
        total, p, g = essai(True)
        self.assertAlmostEqual(p["Borne"]["kwh"], 12.3, delta=0.3)
        self.assertAlmostEqual(p["Borne"]["cout"], 2.46, delta=0.06)
        self.assertAlmostEqual(g["Borne"]["kwh"], 12.3, delta=0.3)
        self.assertAlmostEqual(p["Pompe"]["kwh"], 0.675, delta=0.05)
        self.assertAlmostEqual(p[analyse.FOND]["kwh"], 14.4, delta=0.5)
        self.assertAlmostEqual(sum(x["kwh"] for x in p.values()), total, delta=0.1)
        _, p, g = essai(False)                      # sans index, le signal seul : l'estimation d'avant
        self.assertAlmostEqual(g["Borne"]["kwh"], 10.8, delta=0.2)

    def test_chauffage_toute_la_nuit(self):
        """Une pompe à chaleur partie en douceur et arrêtée par paliers reste une seule machine : ni une veille, ni la pompe de forage."""
        jour = conso.minuit(J0, 1)
        nuits = [(0.3, 2.5), (2.53, 5.2), (5.4, 6.4)]           # un dégivrage de deux minutes, puis une vraie pause
        forages = [jour + int(h * H) for h in (1.5, 8, 10, 12, 14, 16, 18)]
        def pac(t):
            for a, b in nuits:
                x, fin = t - jour - a * H, t - jour - b * H
                if x >= 0 and fin < 0:
                    return min(640, x * 2.5) if a < 1 else 640
                if 0 <= fin < 40:
                    return 300
            return 0
        db, idx, lignes = conso.ouvrir(":memory:"), 5000.0, []
        self.addCleanup(db.close)
        for t in range(jour, jour + 24 * H, 5):
            x, f = pac(t), 565 if any(a <= t < a + 40 for a in forages) else 0
            reel = [400 + x + f] * 3
            idx += (600 + 3 * 1.3 * x + 3 * f) * 5 / 3600
            lignes.append((t, sum(reel), *(r // 230 * 230 for r in reel), 0, int(idx)))
        with db:
            db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,?,?,?,?,?,?)", lignes)
        conso.nommer(db, "Pompe de forage", (565, 565, 565))
        r = analyse.analyser(db, 1, jour + 24 * H - 1, prix=0.2)
        g, p = {g["nom"]: g for g in r["groupes"]}, {p["nom"]: p for p in r["postes"]}
        self.assertEqual(sorted(g), ["G1", "Pompe de forage"])
        self.assertTrue(all(c["fin"] - c["debut"] <= 60 for c in g["Pompe de forage"]["cycles"]))
        self.assertEqual(g["G1"]["pistes"][0], "pompe à chaleur")
        self.assertEqual(len([c for c in g["G1"]["cycles"]]), 2)
        self.assertAlmostEqual(g["G1"]["kwh"], 1.92 * 1.3 * 5.85, delta=1)
        self.assertAlmostEqual(r["fond"], 1200, delta=30)
        self.assertAlmostEqual(p[analyse.FOND]["kwh"], 14.4, delta=0.5)
        self.assertAlmostEqual(r["fond_w"], 600, delta=25)                 # le coût des veilles est en W, pas en VA
        # Une fois nommée, elle ne prend pas non plus les coups de pompe du forage, même à puissance voisine.
        conso.nommer(db, "Pompe à chaleur", [640] * 3, variable=1)
        g = {g["nom"]: g for g in analyse.analyser(db, 1, jour + 24 * H - 1, prix=0.2)["groupes"]}
        self.assertEqual({n: len(x["cycles"]) for n, x in g.items()}, {"Pompe à chaleur": 2, "Pompe de forage": len(forages)})
        with db:
            db.execute("DELETE FROM appareils WHERE nom='Pompe à chaleur'")
        # En direct, au bout de quelques minutes, ce n'est plus la pompe de forage.
        t = jour + int(5.8 * H)
        with db:
            db.execute("DELETE FROM mesures WHERE ts>?", (t,))
        L = analyse.en_marche(db, t, durees={"": {"Pompe de forage": 40}})
        self.assertEqual([(g, analyse.actives(c["v"])) for _, g, c in L], [(None, (0, 1, 2))])

    def test_voiture_branchee_pendant_le_chauffage(self):
        points = []
        for t in range(0, 6 * H, 5):
            ph = [300 + 630 * (H <= t < 3 * H) + 1220 * (2 * H <= t < 5 * H)] * 3
            points.append((t, sum(ph), tuple(ph), True, sum(ph)))
        cs = analyse.cycles(iter(points))
        self.assertEqual([(c["debut"], c["fin"], round(c["va"])) for c in cs], [(H, 3 * H, 1890), (2 * H, 5 * H, 3660)])
        points = []                                 # la voiture finit avant le chauffage
        for t in range(0, 6 * H, 5):
            ph = [300 + 630 * (H <= t < 5 * H) + 1220 * (2 * H <= t < 4 * H)] * 3
            points.append((t, sum(ph), tuple(ph), True, sum(ph)))
        cs = analyse.cycles(iter(points))
        self.assertEqual([(c["debut"], c["fin"], round(c["va"])) for c in cs], [(H, 5 * H, 1890), (2 * H, 4 * H, 3660)])

    def test_premier_jour_compte_depuis_la_premiere_mesure(self):
        db, jour = conso.ouvrir(":memory:"), conso.minuit(J0, 1)
        self.addCleanup(db.close)
        with db:                                    # branché à 23 h : 1 kVA pendant une heure, mais 0,5 kWh au compteur
            db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,1000,1000,0,0,1,?)", [(t, 7000 + (t - jour - 23 * H) * 500 / 3600) for t in range(jour + 23 * H, jour + 26 * H, 5)])
        js = {j["jour"]: j["kwh"] for j in analyse.analyser(db, 2, jour + 26 * H - 1)["jours"]}
        self.assertAlmostEqual(js[analyse.jour_de(jour)], 0.5, delta=0.01)

    def test_puissance_hors_de_portee(self):
        """2,9 kVA pendant 15 s : ni une machine à café, ni un micro-ondes."""
        noms, _, _ = self.deviner(2880, lambda j: [(20.7, 15)], jours=1)
        self.assertFalse({"machine à café", "micro-ondes"} & set(noms))

    def test_mesurer_un_circuit(self):
        """Couper, rallumer : l'index dit ce que pesait le circuit, et rien n'est conclu si autre chose a bougé."""
        t0 = int(time.time()) - 600
        def maison_(circuit, autre=lambda t: 0):
            db, idx = conso.ouvrir(":memory:"), 1000.0
            self.addCleanup(db.close)
            for t in range(t0, t0 + 540, 5):
                w = 500 + (0 if 160 <= t - t0 < 320 else circuit) + autre(t - t0)
                idx += w * 5 / 3600
                db.execute("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,?,?,0,0,1,?)", (t, round(w / 230) * 230, w, int(idx)))
            return db
        F = [(t0 + 30, t0 + 150), (t0 + 180, t0 + 300), (t0 + 350, t0 + 470)]
        r = circuits.mesurer(maison_(180), *F)
        self.assertEqual(r["etat"], "trouve")
        self.assertAlmostEqual(r["w"], 180, delta=40)
        self.assertEqual(circuits.mesurer(maison_(0), *F)["etat"], "rien")
        for autre in (lambda t: 2000 * (200 < t < 230), lambda t: 400 * (t > 330)):       # bouilloire, puis radiateur resté allumé
            self.assertEqual(circuits.mesurer(maison_(180, autre), *F)["etat"], "instable")
        db = maison_(180)
        db.execute("INSERT INTO flux(nom,genre,ts,w) VALUES('Toit','production',?,900)", (t0 + 200,))
        self.assertEqual(circuits.fenetre(db, *F[1])["etat"], "soleil")
        self.assertEqual(circuits.fenetre(db, t0 + 530, t0 + 650)["etat"], "attend")
        for mauvais in ((t0, t0), (0, 10), (t0 - 5 * H, t0), (float("nan"), t0)):
            with self.assertRaises(ValueError):
                circuits.bornes(mauvais, time.time())

    def test_garder_les_circuits(self):
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        circuits.garder(db, " Bureau ", "", 180)
        circuits.garder(db, "Prises", "bureau", 120)
        circuits.garder(db, "BUREAU", "Prises", 60)                # même circuit, et jamais rangé dans son propre détail
        b, p = (next(c for c in circuits.lire(db) if c["nom"] == n) for n in ("Bureau", "Prises"))
        self.assertEqual((b["w"], b["avant"], b["gagne"], b["dans"], b["nb"]), (60, 180, 120, "", 2))
        self.assertEqual((p["dans"], p["gagne"]), ("Bureau", 0))
        circuits.oublier(db, "Bureau")
        self.assertEqual([(c["nom"], c["dans"]) for c in circuits.lire(db)], [("Prises", "")])
        with self.assertRaises(ValueError):
            circuits.garder(db, "  ", "", 10)

    def test_reperes(self):
        """Un poste élevé se voit, une valeur mêlée à autre chose ne fait que demander confirmation, et il faut assez de jours pour conclure."""
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        d0 = reperes.date(2026, 1, 20)
        jour = lambda i: (d0 - reperes.timedelta(i)).isoformat()
        with db:
            db.executemany("INSERT INTO temperatures VALUES(?,?)", [(jour(i), 8 if i < 180 else 20) for i in range(365)])

        def vue(n, pac=20, forage=(1,), fond=200):
            js = [{"jour": jour(n - 1 - i), "temp": 8, "complet": True} for i in range(n)]
            f = [forage[min(i * len(forage) // n, len(forage) - 1)] for i in range(n)]
            return {"jours": js, "fond_w": fond, "postes": [{"nom": x, "genre": "reconnu"} for x in ("Pompe à chaleur", "Pompe de forage")],
                    "par_jour": {"Pompe à chaleur": [pac] * n, "Pompe de forage": f}}
        saisons = {"hiver": 9000, "ete": 2000}
        lire = lambda r, s=saisons: {x["genre"]: x for x in reperes.comparer(db, r, {"repartition": s, "tarifs": [], "kwh_an": None})["lignes"]}
        self.assertEqual({k: x["etat"] for k, x in lire(vue(7)).items()}, {"permanent": "normal", "forage": "attente"})     # rien n'est supposé sur la maison
        reperes.enregistrer(db, {"surface": "100", "chauffage": "pac", "piscine": "50", "chauffee": False})
        x = lire(vue(7, fond=670))
        self.assertAlmostEqual(x["chauffage"]["valeur"], 36)                 # 20 kWh par jour pendant 180 jours froids, pour 100 m²
        self.assertEqual((x["chauffage"]["etat"], x["piscine"]["etat"], x["permanent"]["etat"]), ("normal", "normal", "eleve"))
        self.assertAlmostEqual(x["permanent"]["trop"], 370 * 8.76)
        self.assertEqual(lire(vue(7, pac=40))["chauffage"]["etat"], "eleve")
        x = lire(vue(6))["chauffage"]                                        # trop peu de jours : les relevés, sans accuser
        self.assertEqual((x["valeur"], x["etat"], x["trop"]), (90, "confirmer", 0))
        self.assertEqual(lire(vue(6), None)["chauffage"]["etat"], "attente")
        self.assertEqual(lire(vue(14, forage=(1, 3)))["forage"]["etat"], "eleve")
        self.assertEqual(lire(vue(14, forage=(0.1, 0.3)))["forage"]["etat"], "normal")
        for faux in ({"surface": "nan"}, {"surface": 3}, {"piscine": "x"}, {"chauffage": "feu"}):
            with self.assertRaises(ValueError):
                reperes.enregistrer(db, faux)
        self.assertEqual(reperes.lire(db)["surface"], 100)

    def test_voiture_la_nuit(self):
        """Le gain porte sur toute la maison ; sans kilomètres ni recul on demande, et une offre saisie se compare aux autres."""
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        r = {"jours": [], "postes": [{"nom": "Borne de recharge", "kwh": 15, "genre": "reconnu"}], "par_jour": {"Borne de recharge": []}, "groupes": [], "fin": J0}
        base = {"nom": "Base", "prix": 0.1985, "abonnement": 23.76, "actuel": True}
        h = {"kwh_an": 11400, "tarifs": [base], "repartition": None}
        l = reperes.lire(db)
        self.assertEqual(voiture.conseil(db, r, h, l), {"etat": "attente"})                         # borne vue par le Linky, rien à déclarer
        self.assertIsNone(voiture.conseil(db, {**r, "postes": []}, h, l))
        self.assertIsNone(voiture.conseil(db, r, h, {**l, "borne": False}))                         # la réponse passe avant ce que le Linky croit voir
        self.assertIsNone(voiture.conseil(db, r, {**h, "tarifs": [{**base, "prix": voiture.GRILLE[0][1]}]}, l))
        l = {**l, "borne": True, "km": 15000}
        v = voiture.conseil(db, r, h, l, voiture.date(2027, 1, 1))
        self.assertEqual(([x["nom"] for x in v["lignes"]], v["kwh"], v["perime"]), (["Heures creuses"], 3000, False))       # Tempo exige un an de relevés
        plat = (16 * 0.2142 + 8 * 0.1589) / 24
        self.assertAlmostEqual(v["lignes"][0]["gain"], 8400 * (0.1985 - plat) + 3000 * (0.1985 - 0.1589), 6)
        offre = {"nom": "Nuit", "prix": {"hp": 0.5, "hc": 0.3, "hsc": 0.1, "heures_creuses": ["22:00-06:00"], "heures_super_creuses": ["02:00-06:00"]}, "abonnement": 20, "actuel": False}
        x = voiture.conseil(db, r, {**h, "tarifs": [base, offre]}, l)["lignes"][-1]
        self.assertEqual((x["nom"], x["nuit"]), ("Nuit", 0.1))
        self.assertLess(x["gain"], 0)                                                              # la voiture y gagne, la maison y perd
        self.assertTrue(voiture.conseil(db, r, h, l, voiture.date(2027, 3, 1))["perime"])

    def test_voiture_retiree_des_heures(self):
        """Les heures de la maison ne comptent pas la recharge, même à cheval sur deux jours."""
        jours = [conso.minuit(J0, i) for i in range(7)]
        quarts = [[0.1] * 96 for _ in jours]
        for i in range(4):
            quarts[0][92 + i] += 1
            quarts[1][i] += 1
        bilans = [(analyse.jour_de(t), 0, 0, q) for t, q in zip(jours, quarts)]
        r = {"jours": [{"jour": b[0], "complet": True} for b in bilans], "fin": J0,
             "groupes": [{"nom": "Borne de recharge", "cycles": [{"debut": jours[1] - 3600, "fin": jours[1] + 3600, "kwh": 8}]}]}
        with patch("historique.bilans_jours", return_value=bilans):
            semaine, fete, mesure = voiture.heures(None, r)
        self.assertTrue(mesure)
        for a, b in zip(semaine, fete):
            self.assertAlmostEqual(a + b, 0.7)

    def test_petits_appareils_regroupes(self):
        """Une bouilloire inconnue ne mérite pas une question ; un ballon ou une machine triphasée, si. La somme reste le compteur."""
        jour, lignes, idx = conso.minuit(J0, 1), [], 0.0
        usages = [(jour + 7 * H, 180, (2000, 0, 0)), (jour + 16 * H, 60, (0, 1300, 0)), (jour + 2 * H, 2 * H, (0, 0, 2400)), (jour + 12 * H, 120, (700, 700, 700))]
        for t in range(jour, jour + 24 * H, 5):
            p = [200 + sum(v[i] for a, d, v in usages if a <= t < a + d) for i in range(3)]
            idx += sum(p) * 5 / 3600
            lignes.append((t, sum(p), *p, 1, int(idx)))
        db = conso.ouvrir(":memory:")
        self.addCleanup(db.close)
        with db:
            db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact,idx) VALUES(?,?,?,?,?,?,?)", lignes)
        def lire():
            r = analyse.analyser(db, 1, jour + 24 * H - 1, prix=0.2)
            self.assertAlmostEqual(sum(p["kwh"] for p in r["postes"]), idx / 1000, delta=0.05)
            return {round(g["va"], -2): g["petit"] for g in r["groupes"]}, {p["genre"]: p for p in r["postes"] if p["nom"] == analyse.PETITS}
        petits, poste = lire()
        self.assertEqual(petits, {2000: True, 1300: True, 2400: False, 2100: False})
        self.assertAlmostEqual(poste["petits"]["kwh"], 0.122, delta=0.02)
        conso.nommer(db, "Bouilloire", (2000, 0, 0))            # nommé, il reprend sa place
        self.assertFalse(lire()[0][2000])
        with self.assertRaises(ValueError):
            conso.nommer(db, analyse.PETITS, (1300, 0, 0))

    def test_ancien_nom_de_la_borne(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        savoir.creer_table(db)
        db.execute("INSERT INTO savoir(type,genre,fait) VALUES('charge de voiture','absent',1)")
        savoir.creer_table(db)
        self.assertEqual([x["type"] for x in savoir.lire(db)], ["borne de recharge"])

    def test_prudence(self):
        """Une seule utilisation ne suffit jamais pour être affirmatif."""
        noms, sur, i = self.deviner(1900, lambda j: [(23, 21 * 60)], jours=1)
        self.assertIn("lave-linge", noms)
        self.assertGreater(len(noms), 1)
        self.assertFalse(sur)
        self.assertIn("vu 1 fois seulement", traces.expliquer(i, analyse.duree))


class Degres(unittest.TestCase):
    """La température et les phases : ne rien attribuer de plus que ce que montrent les mesures."""

    def analyse(self, jours, **postes):
        return {"jours": [{"jour": f"2026-01-{i + 1:02}", "temp": t, "kwh": k, "complet": True} for i, (t, k) in enumerate(jours)], "par_jour": postes}

    def test_veille(self):
        p = lambda r, d=None: " ".join(degres.phrases(r, d))
        r = self.analyse([(8.3, 40), (6.6, 57)], **{"Pompe à chaleur": [9, 26], "Four": [1, 1]})
        self.assertIn("« Pompe à chaleur » : 17 kWh de plus", p(r))
        self.assertIn("qu'une partie, environ 4 kWh", p(r))         # 1,7 °C ne fait pas 17 kWh
        self.assertNotIn("qu'une partie", p(r, 9))
        self.assertIn("pour rien", p(self.analyse([(25, 20), (23, 15)], Voiture=[6, 0])))
        self.assertIn("n'a pas fait monter", p(self.analyse([(8, 40), (5, 39)], Four=[1, 1])))
        for l in ([(8, 40)], [(8, 40), (7.5, 60)], [(17.5, 20), (20, 30)], [(None, 20), (3, 30)]):
            self.assertEqual(degres.phrases(self.analyse(l, Four=[1] * len(l)), None), [])

    def test_plusieurs_jours(self):
        chaud = self.analyse([(20 + i, 10 + 2 * i) for i in range(9)], Climatisation=[2 * i for i in range(9)])
        self.assertIn("« Climatisation »", " ".join(degres.phrases(chaud, None)))
        muet = self.analyse([(20 + i, 10 + 2 * i) for i in range(9)], Four=[1] * 9)
        self.assertIn("sans doute la climatisation", " ".join(degres.phrases(muet, None)))
        froid = self.analyse([(9 - i, 20 + 2 * i) for i in range(9)], Four=[1] * 9)
        self.assertIn("sans doute le chauffage", " ".join(degres.phrases(froid, 2)))

    def test_releves_et_phases(self):
        with tempfile.TemporaryDirectory() as d, contextlib.closing(conso.ouvrir(Path(d) / "x.db")) as db:
            self.assertIsNone(degres.par_degre(db))
            j, idx = degres.date(2025, 1, 1), 1000
            for n in range(13):
                db.execute("INSERT INTO releves(jour,idx) VALUES(?,?)", (j.isoformat(), idx))
                t = abs(6 - n) * 2 + 3
                for _ in range(30):
                    j = degres.date.fromordinal(j.toordinal() + 1)
                    db.execute("INSERT INTO temperatures VALUES(?,?)", (j.isoformat(), t))
                    idx += 10 + 1.5 * (18 - t)
            self.assertAlmostEqual(degres.par_degre(db), 1.5)
            r = {"nb": 3, "debut": 0, "fin": 200000}
            self.assertIsNone(degres.phases(db, r))             # limite inconnue
            db.execute("INSERT INTO liaison(id,souscrit) VALUES(1,4000)")
            db.executemany("INSERT INTO mesures(ts,total,p1,p2,p3,exact) VALUES(?,?,?,?,?,1)",
                           [(t, 5000, 1000, 3600 if t < 60000 else 0, 500) for t in range(0, 100000, 20)])
            p = degres.phases(db, r)
            self.assertAlmostEqual(p["moyennes"][0], 1000)
            self.assertEqual([p["haut"][0], p["haut"][1]], [0, 60000])
            self.assertIsNone(degres.phases(db, {**r, "nb": 1}))
            self.assertIsNone(degres.phases(db, {**r, "fin": 50000}))


class Gains(unittest.TestCase):
    """Une économie n'est annoncée que si elle dépasse ce qui varie tout seul, à température égale."""
    JOUR = "2026-01-15"

    def analyse(self, avant, apres, temp=lambda i: 5 + i % 4, bruit=lambda i: (i * 7 % 5 - 2) / 4, nom="Ballon"):
        d0, ici = date(2026, 1, 15), []
        for i in [*range(-avant, 0), *range(1, apres + 1)]:
            t = temp(i)
            ici.append(((d0 + timedelta(i)).isoformat(), t, self.effet(i, t) + bruit(i)))
        js = [{"jour": j, "temp": t, "kwh": k + 30, "cout": (k + 30) * 0.2, "complet": True} for j, t, k in ici]
        return {"jours": js, "prix": True, "par_jour": {nom: [k for *_, k in ici], "Voiture": [i * 9 % 40 for i in range(len(ici))]},
                "cout_par_jour": {nom: [k * 0.2 for *_, k in ici], "Voiture": [0.2 * (i * 9 % 40) for i in range(len(ici))]}}

    effet = staticmethod(lambda i, t: 10 if i < 0 else 7)

    def bilan(self, r, sujet="Ballon", voisins=(), degre=None):
        return gains.comparer(r, {"jour": self.JOUR, "sujet": sujet}, list(voisins), degre)

    def test_verdicts(self):
        b = self.bilan(self.analyse(14, 10))
        self.assertEqual((b["etat"], b["jours"]), ("net", [14, 10]))
        self.assertAlmostEqual(b["kwh"][2], -3, delta=0.4)
        self.assertAlmostEqual(b["cout"][2], -0.6, delta=0.08)
        self.assertEqual(self.bilan(self.analyse(14, 3))["manque"], 2)
        self.assertEqual(self.bilan(self.analyse(4, 10))["etat"], "avant")
        self.assertEqual(self.bilan(self.analyse(14, 10), "Inconnu")["etat"], "absent")
        self.assertEqual(self.bilan(self.analyse(14, 10), voisins=["2026-01-18"])["etat"], "coupe")
        self.assertEqual(self.bilan(self.analyse(14, 10), voisins=["2026-01-12"])["etat"], "avant")
        self.effet = lambda i, t: 10
        self.assertEqual(self.bilan(self.analyse(14, 10))["etat"], "flou")
        self.effet = lambda i, t: 10 if i < 0 else 13
        self.assertEqual(self.bilan(self.analyse(14, 10))["etat"], "hausse")

    def test_temperature(self):
        """Il fait plus doux après : la baisse due au temps ne compte pas comme une économie."""
        doux = lambda i: (4 if i < 0 else 9) + i % 4
        self.effet = lambda i, t: 2 * (18 - t)
        b = self.bilan(self.analyse(14, 10, doux, nom="Pompe à chaleur"), "Pompe à chaleur")
        self.assertEqual((b["etat"], b["ajuste"]), ("flou", True))
        self.effet = lambda i, t: 2 * (18 - t) * (1 if i < 0 else 0.8)
        b = self.bilan(self.analyse(14, 10, doux, nom="Pompe à chaleur"), "Pompe à chaleur")
        self.assertEqual(b["etat"], "net")
        self.assertLess(-b["kwh"][2], 8)                # bien moins que l'écart brut, près de 13
        fixe = lambda i: 4 if i < 0 else 9
        self.assertEqual(self.bilan(self.analyse(14, 10, fixe, nom="Pompe à chaleur"), "Pompe à chaleur")["etat"], "meteo")
        self.effet = lambda i, t: 10
        self.assertEqual(self.bilan(self.analyse(14, 10, lambda i: None, nom="Pompe à chaleur"), "Pompe à chaleur")["etat"], "meteo")

    def test_carnet(self):
        with tempfile.TemporaryDirectory() as d, contextlib.closing(conso.ouvrir(Path(d) / "x.db")) as db:
            noter = lambda **x: gains.noter(db, {"nom": "Ballon réglé", "sujet": "Ballon", "jour": self.JOUR, **x}, "2026-01-01", "2026-03-20")
            for faux in ({"nom": " "}, {"jour": "hier"}, {"jour": "2025-12-31"}, {"jour": "2026-03-21"}, {"jour": None}):
                with self.assertRaises(ValueError):
                    noter(**faux)
            noter()
            appels = []
            lire = lambda jours, au: appels.append((jours, au)) or self.analyse(14, 28)
            self.assertEqual(gains.bilans(db, lire, "2026-03-20")[0]["bilan"]["etat"], "net")
            gains.bilans(db, lire, "2026-03-20")
            self.assertEqual(appels, [(60, "2026-02-13")])      # un bilan fini n'est plus recalculé
            conso.nommer(db, "Ballon", (900, 0, 0))
            conso.nommer(db, "Cumulus", (900, 0, 0), ancien="Ballon")
            self.assertEqual(gains.lire(db)[0]["sujet"], "Cumulus")
            noter(jour="2026-01-20", sujet="")
            self.assertEqual([c["bilan"] for c in gains.lire(db)], [None, None])
            gains.oublier(db, 1)
            self.assertEqual([c["jour"] for c in gains.lire(db)], ["2026-01-20"])
            self.assertEqual(gains.periode("2026-01-15", "2026-01-30"), (30, None, False))
            self.assertEqual(gains.periode("2026-01-15", "2026-02-10"), (60, None, False))


if __name__ == "__main__":
    unittest.main()
