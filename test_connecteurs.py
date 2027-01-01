"""Chaque connecteur, avec des réponses simulées d'après la documentation des fabricants."""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import conso
import connecteurs as co

EM = {"a_act_power": 90, "b_act_power": 190, "c_act_power": 260, "a_aprt_power": 100, "b_aprt_power": 200, "c_aprt_power": 300,
      "total_act_power": 540}
PRISE = {"id": 0, "output": True, "apower": 2000.0, "voltage": 230.0, "current": 9.0, "aenergy": {"total": 1234.5}}


def lire(tab, sujet, vus):
    return conso.decoder_capteur(tab, *co.capteur(tab).lire(tab, sujet, vus))


class Capteurs(unittest.TestCase):
    def test_shelly_triphase(self):
        vus = {"status/em:0": EM, "status/emdata:0": {"total_act": 1234.5}}
        m = lire({"phases": [2, 3, 1]}, "status/em:0", vus)
        self.assertEqual((m["phases"], m["w"], m["index"]), ([300, 100, 200], 540, 1234.5))
        self.assertIsNone(co.Shelly.lire({}, "status/emdata:0", vus))

    def test_prise(self):
        m = lire({"phase": 3}, "status/switch:0", {"status/switch:0": PRISE})
        self.assertEqual((m["phases"], m["w"], m["index"]), ([0, 0, 2070], 2000, 1234.5))
        m = lire({"phases": [1]}, "status/pm1:0", {"status/pm1:0": {"apower": 50, "aprtpower": 80}})
        self.assertEqual((m["phases"], m["index"]), ([80, 0, 0], None))

    def test_pince(self):
        vus = {"status/em1:1": {"act_power": 951.2, "aprt_power": 951.9}, "status/em1data:1": {"total_act_energy": 77}}
        m = lire({"phase": 2, "voie": 2}, "status/em1:1", vus)
        self.assertEqual((m["phases"], m["index"]), ([0, 951.9, 0], 77))
        m = lire({"phase": 2, "voie": 2, "genre": "production", "inverse": True}, "status/em1:1", vus)
        self.assertEqual((m["w"], m["moins"]), (-951.2, 77))

    def test_relais_sans_mesure(self):
        """Le contact sec d'un Shelly EM Gen3 est un « switch » sans puissance."""
        self.assertIsNone(co.Shelly.lire({}, "status/switch:0", {"status/switch:0": {"output": False}}))

    def test_reponse_http(self):
        d = {"wifi": {}, "switch:0": {"output": False}, "em1:0": {"act_power": 10, "aprt_power": 12}, "em1data:0": {"total_act_energy": 5}}
        with mock.patch.object(conso, "lire_json", return_value=d) as f:
            m = conso.lire_tableau({"nom": "Clim", "hote": "192.168.1.9", "phase": 3})
        f.assert_called_once_with("http://192.168.1.9/rpc/Shelly.GetStatus")
        self.assertEqual((m["total"], m["index"]), (12, 5))
        with mock.patch.object(conso, "lire_json", return_value={"wifi": {}}), self.assertRaises(ValueError):
            conso.lire_tableau({"nom": "Clim", "hote": "192.168.1.9", "phase": 3})

    def test_tasmota(self):
        e = {"Total": 3.185, "Power": 1000, "ApparentPower": 1100, "Voltage": 230, "Current": 4.8}
        m = lire({"type": "tasmota", "phase": 1}, "tele/SENSOR", {"tele/SENSOR": {"Time": "x", "ENERGY": e}})
        self.assertEqual((m["phases"], m["w"]), ([1100, 0, 0], 1000))
        self.assertAlmostEqual(m["index"], 3185)
        self.assertIsNone(co.Tasmota.lire({}, "tele/SENSOR", {"tele/SENSOR": {"Time": "x"}}))
        m = lire({"type": "tasmota"}, "tele/SENSOR", {"tele/SENSOR": {"ENERGY": {"Total": 1, "Power": [1, 2, 3], "Voltage": 230}}})
        self.assertEqual(m["phases"], [1, 2, 3])
        with mock.patch.object(conso, "lire_json", return_value={"StatusSNS": {"ENERGY": e}}):
            self.assertEqual(conso.lire_tableau({"type": "tasmota", "hote": "192.168.1.9", "phase": 1})["w"], 1000)

    def test_zigbee_et_json(self):
        m = lire({"type": "zigbee2mqtt", "phase": 2}, "", {"": {"power": 60, "voltage": 230, "current": 0.3, "energy": 1.5}})
        self.assertEqual((m["w"], m["index"]), (60, 1500))
        self.assertAlmostEqual(m["phases"][1], 69)
        tab = {"type": "json", "champs": {"w": "mesure.puissance", "kwh": "total"}}
        m = lire({**tab, "phase": 1}, "", {"": {"mesure": {"puissance": "42.5"}, "total": 2}})
        self.assertEqual((m["w"], m["index"]), (42.5, 2000))
        m = lire(tab, "", {"": {"mesure": {"puissance": [1, 2, 3]}}})
        self.assertEqual(m["phases"], [1, 2, 3])
        self.assertIsNone(co.Json.lire(tab, "", {"": {"autre": 1}}))

    def test_shelly_premiere_generation(self):
        m = lambda d, **tab: conso.decoder_capteur({"type": "shelly1", **tab}, *co.Shelly1.reponse({"type": "shelly1", **tab}, d))
        prise = {"meters": [{"power": 60.5, "is_valid": True, "total": 9000}, {"power": 20, "is_valid": True, "total": 1}]}
        x = m(prise, phase=2)
        self.assertEqual((x["phases"], x["w"], x["index"]), ([0, 60.5, 0], 60.5, None))       # son index repart de zéro : on s'en passe
        self.assertEqual(m(prise, phase=1, voie=2)["w"], 20)
        em = {"emeters": [{"power": 300, "reactive": 400, "voltage": 230, "is_valid": True, "total": 1200.5, "total_returned": 0}] * 2}
        x = m(em, phase=3, voie=2)
        self.assertEqual((x["phases"], x["index"]), ([0, 0, 500], 1200.5))
        tri = {"emeters": [{"power": w, "pf": 1, "current": w / 200, "voltage": 230, "is_valid": True, "total": 10, "total_returned": 0} for w in (200, 400, 600)]}
        x = m(tri, phases=[1, 2, 3])
        self.assertEqual(([round(p) for p in x["phases"]], x["w"], x["index"]), ([230, 460, 690], 1200, 30))
        self.assertEqual(m(tri, phase=1, voie=3)["w"], 600)
        for d in ({}, {"meters": []}, {"meters": [{"power": 5, "is_valid": False}]}, {"meters": [3]}):
            self.assertIsNone(co.Shelly1.reponse({"phase": 1}, d))

    def test_home_assistant(self):
        """Texte relevé sur un vrai Home Assistant 2026.12."""
        d = co.HomeAssistant.decoder(b"1.2345 kW; 56.7 kWh")
        m = lire({"type": "homeassistant", "phase": 3}, "", {"": d})
        self.assertEqual((m["phases"], m["w"], m["index"]), ([0, 0, 1234.5], 1234.5, 56700))
        m = lire({"type": "homeassistant", "phase": 1}, "", {"": co.HomeAssistant.decoder(b"60 W; unavailable None")})
        self.assertEqual((m["w"], m["index"]), (60, None))
        for x in (b"", b"unavailable W", b"5 kWh", b"nan W", b"12 A", b"12"):
            self.assertIsNone(co.HomeAssistant.lire({}, "", {"": co.HomeAssistant.decoder(x)}), x)

    def test_valeurs_absurdes(self):
        for w in ("NaN", "inf", True, "x", {}, [1, 2], []):
            with self.assertRaises(ValueError, msg=w):
                lire({"type": "json", "phase": 1}, "", {"": {"power": w}})

    def test_phase_obligatoire(self):
        """Une prise rangée au hasard sur la phase 1 fausserait le reste de la maison."""
        with self.assertRaisesRegex(ValueError, "phase"):
            lire({}, "status/switch:0", {"status/switch:0": PRISE})
        with self.assertRaisesRegex(ValueError, "3 voie"):
            lire({"phase": 1}, "status/em:0", {"status/em:0": EM})


class Compteurs(unittest.TestCase):
    def test_tasmota_teleinfo(self):
        d = {"METER": {"PH": 3, "ISUB": 20, "P": 2300, "I1": 5, "I2": 1, "I3": 4, "P1": 1150, "P2": 230, "P3": 920},
             "CONTRACT": {"CONSO": 43414118, "period": "TH"}}
        m = conso.decoder(co.TasmotaTeleinfo.traduire(d, ""))
        self.assertEqual((m["total"], m["nb"], m["exact"], m["index"], m["souscrit"], m["periode"]), (2300, 3, False, 43414118, 4000, "TH"))
        m = conso.decoder(co.TasmotaTeleinfo.traduire(d, "standard"))
        self.assertEqual((m["phases"], m["exact"]), ([1150, 230, 920], True))
        d = {"METER": {"PH": 1, "P": 800, "I": 3, "PP": 500}, "CONTRACT": {"CONSO": 10, "PROD": 20}}
        m = conso.decoder(co.TasmotaTeleinfo.traduire(d, ""))
        self.assertEqual((m["total"], m["nb"], m["exact"], m["injection"]), (800, 1, True, (500, 20)))
        self.assertIsNone(co.TasmotaTeleinfo.traduire({"ENERGY": {}}, ""))

    def test_zlinky(self):
        z = lambda d, mode="": conso.decoder(co.ZLinky.traduire(d, mode))
        m = z({"apparent_power": 800, "rms_current": 3, "current_summ_delivered": 12.34})
        self.assertEqual((m["total"], m["nb"], m["exact"], m["index"]), (800, 1, True, 12340))
        tri = {"apparent_power": 2300, "rms_current": 5, "rms_current_ph_b": 1, "rms_current_ph_c": 4,
               "current_tier1_summ_delivered": 1, "current_tier2_summ_delivered": 2}
        m = z(tri)
        self.assertEqual((m["total"], m["nb"], m["exact"], m["index"]), (2300, 3, False, 3000))
        m = z({**tri, "apparent_power": 1000, "apparent_power_ph_b": 200, "apparent_power_ph_c": 900})
        self.assertEqual((m["total"], m["phases"], m["exact"]), (2100, [1000, 200, 900], True))
        self.assertIsNone(co.ZLinky.traduire({"linkquality": 90}, ""))


class Configuration(unittest.TestCase):
    def charger(self, d):
        with tempfile.TemporaryDirectory() as r:
            f = Path(r) / "config.json"
            f.write_text(json.dumps(d), encoding="utf-8")
            return conso.lire_config(f)

    def test_refus(self):
        for t in ({"type": "inconnu"}, {"phase": 4}, {"phases": [1, 1, 2]}, {"phases": [1, 2]}, {"voie": 0}, {"type": "json", "hote": "192.168.1.2"},
                  {"type": "json", "champs": {"x": "y"}}, {"type": "shelly1", "sujet": "a"}, {"type": "homeassistant", "hote": "192.168.1.2"},
                  {"type": "homeassistant", "origine": "sensor.a') }}"}, {"type": "zigbee2mqtt", "origine": "a\ntopic #"}, {"origine": "x"}):
            with self.assertRaises(SystemExit, msg=t):
                self.charger({"tableaux": [{"nom": "A", "sujet": "", **t}]})
        with self.assertRaises(SystemExit):
            self.charger({"mqtt": {"type": "inconnu"}})

    def test_ancienne_configuration(self):
        c = self.charger({"mqtt": {"sujet": "wifitic"}, "tableaux": [{"nom": "PAC", "sujet": "tableaux/pac"}, {"nom": "Piscine", "hote": "192.168.1.5", "phases": [3, 1, 2]}]})
        self.assertEqual([co.capteur(t) for t in c["tableaux"]], [co.Shelly] * 2)
        self.assertEqual(c["mqtt"]["type"], "wifitic")


class Ecran(unittest.TestCase):
    """« Ajouter un capteur » : la page écrit les réglages, la réception les suit sans être relancée."""

    def setUp(self):
        r = tempfile.TemporaryDirectory()
        self.addCleanup(r.cleanup)
        self.f = Path(r.name) / "config.json"

    def ihm(self, serveur=True, **plus):
        self.f.write_text(json.dumps({"base": str(self.f.with_name("a.db")), "garde": "intact", "mqtt": {"utilisateur": "conso" if serveur else ""}, **plus}))
        self.cfg = conso.lire_config(self.f)
        return conso.Interface(self.cfg)

    def tabs(self):
        return json.loads(self.f.read_text())["tableaux"]

    def test_serveur(self):
        i = self.ihm()
        r = i.capteur({"nom": " Prise  été ", "type": "shelly", "phase": "2"})
        self.assertEqual(r["sujet"], "tableaux/prise-ete")
        i.capteur({"nom": "Prise ete", "type": "tasmota", "phase": "1"})
        i.capteur({"nom": "Clim", "type": "shelly", "phase": "toutes"})
        i.capteur({"nom": "Four", "type": "shelly", "phase": 3, "voie": 2, "avec": "tableaux/prise-ete"})
        self.assertEqual(self.tabs(), [{"nom": "Prise été", "type": "shelly", "phase": 2, "sujet": "tableaux/prise-ete"},
                                       {"nom": "Prise ete", "type": "tasmota", "phase": 1, "sujet": "tableaux/prise-ete-2"},
                                       {"nom": "Clim", "type": "shelly", "phases": [1, 2, 3], "sujet": "tableaux/clim"},
                                       {"nom": "Four", "type": "shelly", "phase": 3, "voie": 2, "sujet": "tableaux/prise-ete"}])
        self.assertEqual(json.loads(self.f.read_text())["garde"], "intact")
        conso.lire_config(self.f)                       # relisible au prochain démarrage
        self.assertEqual([c["vu"] for c in i.capteurs()["liste"]], [None] * 4)

    def test_refus(self):
        i = self.ihm()
        i.capteur({"nom": "Four", "type": "shelly", "phase": 1})
        with i.base() as db, db:
            db.execute("INSERT INTO appareils(nom,p1,p2,p3) VALUES('Lave-linge',500,0,0)")
        for d in ({"nom": "four", "type": "shelly", "phase": 1}, {"nom": "", "type": "shelly", "phase": 1}, {"nom": "Voiture", "type": "shelly", "phase": 1},
                  {"nom": "A", "type": "shelly"}, {"nom": "A", "type": "inconnu", "phase": 1}, {"nom": "A", "type": "shelly", "phase": 4},
                  {"nom": "A", "type": "json", "phase": 1}, {"nom": "lave-linge", "type": "shelly", "phase": 1}, {"retirer": "absent"}):
            with self.subTest(d), self.assertRaises(ValueError):
                i.capteur(d)
        self.assertEqual(len(self.tabs()), 1)
        with self.assertRaises(ValueError):
            conso.Interface(self.cfg, demo=True).capteur({"nom": "B", "type": "shelly", "phase": 1})

    def test_relais_de_la_maison(self):
        """Le nom recopié sert dans des réglages que l'on colle ailleurs : rien ne doit pouvoir s'y glisser."""
        i, n = self.ihm(), iter("ABCDEFGHIJKL")
        zig, ha = ({"type": t, "phase": 1} for t in ("zigbee2mqtt", "homeassistant"))
        i.capteur({**zig, "nom": "Zig", "origine": " salon/prise_tv ", "energie": ""})
        i.capteur({**zig, "nom": "Zag", "origine": "prise", "sur_place": True})
        i.capteur({**ha, "nom": "HA", "origine": "sensor.four_power", "energie": "sensor.four_energy"})
        self.assertEqual([(t["sujet"], t["origine"], t.get("energie")) for t in self.tabs()],
                         [("tableaux/zig", "salon/prise_tv", None), ("zigbee2mqtt/prise", "prise", None), ("tableaux/ha", "sensor.four_power", "sensor.four_energy")])
        conso.lire_config(self.f)
        for d in (zig, {**zig, "origine": "prise four"}, {**zig, "origine": "a\ntopic"}, {**zig, "origine": "#"}, ha, {**ha, "origine": "switch.four"},
                  {**ha, "origine": "sensor.x') }}"}, {**ha, "origine": "sensor.x", "energie": "x"}, {"type": "shelly1", "phase": 1}):
            with self.subTest(d), self.assertRaises(ValueError):
                i.capteur({**d, "nom": next(n)})
        self.assertEqual(len(self.tabs()), 3)

    def test_sur_place(self):
        i, d = self.ihm(serveur=False), {"nom": "Four", "type": "shelly", "phase": 1}
        for hote in ("", "8.8.8.8", "exemple.fr", "127.0.0.1"):
            with self.subTest(hote), mock.patch.object(conso, "lire_tableau", side_effect=AssertionError), self.assertRaises(ValueError):
                i.capteur({**d, "hote": hote})
        for e in (OSError(), ValueError("réponse inattendue")):
            with mock.patch.object(conso, "lire_tableau", side_effect=e), self.assertRaises(ValueError):
                i.capteur({**d, "hote": "192.168.1.9"})
        self.assertNotIn("tableaux", json.loads(self.f.read_text()))
        with mock.patch.object(conso, "lire_tableau", return_value={"w": 54}):
            self.assertEqual(i.capteur({**d, "hote": "192.168.1.9"})["w"], 54)
        self.assertEqual(self.tabs()[0]["hote"], "192.168.1.9")

    def test_retirer(self):
        i, m = self.ihm(), {"w": 50, "phases": [60, 0, 0], "index": None}
        nb = lambda db: db.execute("SELECT count(*) FROM tableaux").fetchone()[0]
        with i.base() as db:
            for effacer, reste in ((False, 1), (True, 0)):
                i.capteur({"nom": "Four", "type": "shelly", "phase": 1})
                conso.enregistrer_tableau(db, "Four", 1000, m)
                i.capteur({"retirer": "Four", "effacer": effacer})
                conso.enregistrer_tableau(db, "Four", 1010, m)      # la dernière mesure, arrivée trop tard
                self.assertEqual((nb(db), self.tabs()), (reste, []))

    def test_suivi(self):
        """Une autre partie du programme voit la nouvelle liste ; une liste fausse laisse l'ancienne en place."""
        i = self.ihm()
        autre = conso.lire_config(self.f)
        r = conso.Reglage(autre)
        i.capteur({"nom": "Four", "type": "shelly", "phase": 1})
        r.change()
        self.assertEqual([t["nom"] for t in autre["tableaux"]], ["Four"])
        self.f.write_text(json.dumps({"tableaux": [{"nom": "X", "type": "rien", "sujet": "a"}]}))
        with contextlib.redirect_stdout(io.StringIO()):
            r.change()
        self.assertEqual([t["nom"] for t in autre["tableaux"]], ["Four"])

    def test_fils(self):
        """Sur place : un fil par capteur, arrêté quand il est retiré."""
        self.ihm(serveur=False)
        cfg, lances, A, B = self.cfg, [], *({"nom": n, "hote": "192.168.1.9", "phase": 1} for n in "AB")
        suites = iter([[A, B], [B], []])
        cfg["tableaux"] = [A]
        with mock.patch.object(conso, "suivre_tableau", lambda _c, t, arret: lances.append((t["nom"], arret))), \
                mock.patch.object(conso, "interroger", side_effect=lambda _c: cfg.update(tableaux=next(suites)) or {}), \
                mock.patch.object(conso, "decoder", side_effect=ValueError("rien")), mock.patch.object(conso.Reglage, "attendre"), \
                contextlib.redirect_stdout(io.StringIO()):
            conso.collecter(cfg, 3)
        self.assertEqual([(n, a.is_set()) for n, a in lances], [("A", True), ("B", False)])


class Reception(unittest.TestCase):
    """La réception entière, avec un faux relais MQTT."""

    def recevoir(self, cfg, messages):
        """Joue (instant, sujet, contenu, gardé) et rend les lignes écrites et les abonnements."""
        abonnes, heure = [], [0]

        class Client:
            def __init__(self, *_): pass
            def username_pw_set(self, *_): pass
            def connect_async(self, *_, **__): pass
            def subscribe(self, l): abonnes.extend(x for x, _ in l)

            def loop_forever(self, **_):
                self.on_connect(self, None, None, types.SimpleNamespace(is_failure=False), None)
                for t, sujet, d, garde in messages:
                    heure[0] = t
                    contenu = d if isinstance(d, bytes) else json.dumps(d).encode()
                    self.on_message(self, None, types.SimpleNamespace(topic=sujet, payload=contenu, retain=garde))

        client = types.ModuleType("paho.mqtt.client")
        client.Client, client.CallbackAPIVersion = Client, types.SimpleNamespace(VERSION2=2)
        paquet = types.ModuleType("paho.mqtt")
        paquet.client = client
        faux = {"paho": types.ModuleType("paho"), "paho.mqtt": paquet, "paho.mqtt.client": client}
        with tempfile.TemporaryDirectory() as r:
            cfg = {**conso.DEFAUT, **cfg, "base": str(Path(r) / "a.db"), "mqtt": {**conso.DEFAUT["mqtt"], **cfg.get("mqtt", {})}}
            with mock.patch.dict(sys.modules, faux), mock.patch.object(conso.time, "time", lambda: heure[0]), \
                    mock.patch.object(conso.threading, "Thread"), contextlib.redirect_stdout(io.StringIO()) as sortie:
                conso.recevoir(cfg)
            with contextlib.closing(conso.ouvrir(cfg["base"])) as db:
                return (db.execute("SELECT tableau,ts,w,p1,p2,p3,idx FROM tableaux ORDER BY tableau,ts").fetchall(),
                        db.execute("SELECT ts,total FROM mesures ORDER BY ts").fetchall(), abonnes, sortie.getvalue())

    TIC = {"phases": [{"app": 500, "iinst": 2}], "compteurs": [{"value": 1}]}

    def test_hub(self):
        """Linky, deux circuits d'un même Shelly, une prise et un capteur triphasé à l'ancienne, en même temps."""
        cfg = {"tableaux": [{"nom": "Clim", "sujet": "tableaux/em", "phase": 3}, {"nom": "Four", "sujet": "tableaux/em", "phase": 2, "voie": 2},
                            {"nom": "PAC", "sujet": "tableaux/pac"}, {"nom": "Lave-linge", "sujet": "tableaux/ll/", "type": "tasmota", "phase": 1}]}
        pince = lambda w: {"act_power": w, "aprt_power": w}
        t, m, abonnes, sortie = self.recevoir(cfg, [
            (1000, "wifitic/teleinfo", self.TIC, False),
            (1001, "tableaux/em/status/em1:0", pince(900), False),
            (1001, "tableaux/em/status/em1:1", pince(2500), False),
            (1002, "tableaux/pac/status/emdata:0", {"total_act": 7}, False),
            (1003, "tableaux/pac/status/em:0", EM, False),
            (1004, "tableaux/ll/tele/SENSOR", {"ENERGY": {"Power": 100, "Total": 1}}, False),
            (1005, "tableaux/inconnu/status/em:0", EM, False),
            (1006, "tableaux/pac/status/em:0", b"[", False),
            (1007, "tableaux/pac/status/em:0", b"[]", False)])
        self.assertEqual(t, [("Clim", 1001, 900, 0, 0, 900, None), ("Four", 1001, 2500, 0, 2500, 0, None),
                             ("Lave-linge", 1004, 100, 100, 0, 0, 1000), ("PAC", 1003, 540, 100, 200, 300, 7)])
        self.assertEqual(m, [(1000, 500)])
        self.assertIn("/wifitic/teleinfo", abonnes)
        self.assertEqual(sortie.count("trame ignorée"), 1)      # une ligne de journal, pas une par message

    def test_capteur_ajoute_en_route(self):
        """Ajouté puis retiré pendant la réception : écouté aussitôt, oublié ensuite."""
        cfg, prise = {"tableaux": []}, {"nom": "Four", "sujet": "tableaux/four", "phase": 1}
        reel = conso.Journal.ajouter

        def ajouter(j, t, m):                           # la trame du Linky sert d'horloge aux changements
            for c in self.reglages:
                c["tableaux"] = [prise] if t == 1000 else []
            return reel(j, t, m)
        self.reglages, lire = [], conso.par_linky
        with mock.patch.object(conso.Journal, "ajouter", ajouter), \
                mock.patch.object(conso, "par_linky", lambda c: self.reglages.append(c) or lire(c)):
            t, *_ = self.recevoir(cfg, [(999, "tableaux/four/status/switch:0", PRISE, False), (1000, "wifitic/teleinfo", self.TIC, False),
                                        (1001, "tableaux/four/status/switch:0", PRISE, False), (1020, "wifitic/teleinfo", self.TIC, False),
                                        (1021, "tableaux/four/status/switch:0", PRISE, False)])
        self.assertEqual([(x[0], x[1]) for x in t], [("Four", 1001)])

    def test_capteur_silencieux(self):
        """Une prise connectée qui se tait garde sa valeur ; débranchée, elle ne compte plus."""
        tic = [(1000 + 30 * k, "wifitic/teleinfo", self.TIC, False) for k in range(1, 9)]
        on, off = ((t, "tableaux/p/online", x, True) for t, x in ((999, b"true"), (1130, b"false")))
        prise = (1000, "tableaux/p/status/switch:0", PRISE, False)
        cfg = {"tableaux": [{"nom": "P", "sujet": "tableaux/p", "phase": 1}]}
        lus = lambda l: [x[1] for x in self.recevoir(cfg, sorted(l, key=lambda x: x[0]))[0]]
        self.assertEqual(lus([*tic, on, prise]), [1000, 1060, 1120, 1180, 1240])
        self.assertEqual(lus([*tic, on, off, prise]), [1000, 1060, 1120])
        self.assertEqual(lus([*tic, prise]), [1000])
        self.assertEqual(lus([*tic, on, (*prise[:3], True)]), [])                  # message gardé par le relais : sans âge

    def test_zigbee_et_home_assistant(self):
        """Messages relevés sur un vrai relais, après le pont de la maison."""
        cfg = {"tableaux": [{"nom": "Zig", "type": "zigbee2mqtt", "sujet": "tableaux/zig", "phase": 2, "origine": "salon/prise_tv"},
                            {"nom": "HA", "type": "homeassistant", "sujet": "tableaux/ha", "phase": 1, "origine": "sensor.x"}]}
        t, *_ = self.recevoir(cfg, [
            (999, "tableaux/zig/availability", b'{"state":"online"}', True),
            (1000, "tableaux/zig", {"power": 61, "power_apparent": 70, "energy": 1.5, "state": "ON"}, False),
            (1001, "tableaux/ha", b"1.5 kW; 2 kWh", False), (1002, "tableaux/ha", b"\xff", False), (1090, "wifitic/teleinfo", self.TIC, False)])
        self.assertEqual(t, [("HA", 1001, 1500, 1500, 0, 0, 2000), ("Zig", 1000, 61, 0, 70, 0, 1500), ("Zig", 1090, 61, 0, 70, 0, 1500)])

    def test_autre_boitier(self):
        cfg = {"mqtt": {"type": "tasmota-teleinfo"}}
        _, m, abonnes, sortie = self.recevoir(cfg, [(1000, "wifitic/tele/SENSOR", {"Time": "x"}, False),
                                                    (1001, "wifitic/tele/SENSOR", {"METER": {"PH": 1, "P": 800, "I": 3}}, False)])
        self.assertEqual((m, sortie.count("ignorée")), ([(1001, 800)], 0))
        self.assertIn("wifitic/tele/SENSOR", abonnes)


if __name__ == "__main__":
    unittest.main()
