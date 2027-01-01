"""Recharger la voiture la nuit vaut-il un changement de forfait ? Le calcul porte sur toute la maison, pas sur la seule voiture.

Le kWh de jour coûte plus cher en heures creuses : ce que la voiture gagne la nuit, le reste de la maison peut le perdre le jour.
"""
from __future__ import annotations

from datetime import date

import historique
import savoir
from langues import T
from tarifs import tarif

# Tarif réglementé résidentiel, TTC, en vigueur depuis le 1er août 2026. Les heures creuses réelles dépendent de la commune.
CREUSES = ["22:00-06:00"]
GRILLE = (("Heures creuses", {"hp": 0.2142, "hc": 0.1589, "heures_creuses": CREUSES}),
          ("Tempo", {"heures_creuses": CREUSES, "jours": {"bleu": {"hp": 0.1654, "hc": 0.1356}, "blanc": {"hp": 0.1921, "hc": 0.1536}, "rouge": {"hp": 0.7295, "hc": 0.1615}}}))
REVISION = date(2027, 2, 1)     # prochaine révision attendue : ces prix deviennent douteux
SOURCE_PRIX = ("Selectra", "https://selectra.info/energie/guides/electricite/trv")
SOURCE_KM = ("Selectra", "https://selectra.info/energie/guides/conso/voiture-electrique")
CENT_KM = 20                    # kWh pris à la prise pour 100 km
RECUL = 14                      # jours complets avant de projeter les recharges mesurées sur un an
SEMAINE = 7                     # jours complets avant de croire les heures de la maison


def borne(nom):
    return savoir.type_de(nom) == "borne de recharge"


def vue(r):
    """Le Linky a-t-il déjà vu une recharge reconnue ?"""
    return any(borne(p["nom"]) and p["kwh"] > 0 and p["genre"] != "à nommer" for p in r["postes"])


def par_an(r, l):
    """(kWh par an, « km », « mesure » ou None)"""
    if l["km"]:
        return l["km"] * CENT_KM / 100, "km"
    complets = [i for i, j in enumerate(r["jours"]) if j["complet"]]
    if len(complets) >= RECUL:
        k = sum(r["par_jour"][p["nom"]][i] for p in r["postes"] if borne(p["nom"]) and p["nom"] in r["par_jour"] for i in complets)
        if k > 0:
            return k * 365 / len(complets), "mesure"
    return None, None


def heures(db, r):
    """kWh par quart d'heure de la maison sans la voiture, en semaine et le week-end ; à plat tant que le recul manque."""
    complets = {j["jour"] for j in r["jours"] if j["complet"]}
    jours = [j for j in historique.bilans_jours(db, r["fin"]) if j[0] in complets]
    if len(jours) < SEMAINE:
        return [5.0] * 96, [2.0] * 96, False
    Q = {j[0]: list(j[3]) for j in jours}
    for g in r["groupes"]:
        for c in g["cycles"] if borne(g["nom"]) else ():
            t, w = c["debut"], (c.get("kwh") or 0) / max(1, c["fin"] - c["debut"])
            while t < c["fin"]:
                suite = min(c["fin"], (t // 900 + 1) * 900)
                q = Q.get(historique.jour_de(t))
                if q:
                    k = historique.quart(t)
                    q[k] = max(0.0, q[k] - w * (suite - t))
                t = suite
    week_end = [sum(q[i] for j, q in Q.items() if date.fromisoformat(j).weekday() >= 5) for i in range(96)]
    return [sum(q[i] for q in Q.values()) - week_end[i] for i in range(96)], week_end, True


def prix_nuit(t, saison):
    """Prix moyen du kWh quand toute la charge tombe aux heures les moins chères."""
    bas = t.super or t.creux
    return t.annuel([5.0 * (q in bas) for q in range(96)], [2.0 * (q in bas) for q in range(96)], saison)[0] if bas else None


def conseil(db, r, h, l, aujourdhui=None):
    """Ce que rapporterait chaque forfait à heures, voiture chargée la nuit. None si la question ne se pose pas."""
    base = next((t for t in h["tarifs"] if t["actuel"]), None)
    if not (l["borne"] or l["borne"] is None and vue(r)) or not base or not base["prix"] or isinstance(base["prix"], dict) or not h["kwh_an"]:
        return None
    auto, origine = par_an(r, l)
    if not auto:
        return {"etat": "attente"}
    semaine, week_end, mesure = heures(db, r)
    saison = historique.saisons(historique.Index(db))
    maison = max(0.0, h["kwh_an"] - auto)
    abo = base["abonnement"] or 0
    saisies = [(t["nom"], t["prix"], t["abonnement"] or 0, False) for t in h["tarifs"] if not t["actuel"] and isinstance(t["prix"], dict)]
    offres = [(n, p, abo, True) for n, p in GRILLE if n not in {s[0] for s in saisies}] + saisies        # une offre saisie remplace celle du même nom
    lignes = []
    for nom, prix, a, public in offres:
        t = tarif(prix)
        nuit = prix_nuit(t, None)                                   # on charge toute l'année, pas surtout l'hiver
        if nuit is None or t.jours and not saison:
            continue
        an = maison * t.annuel(semaine, week_end, saison)[0] + auto * nuit + 12 * a
        rouge = t.jours.get("rouge")
        lignes.append({"nom": nom, "public": public, "gain": (maison + auto) * base["prix"] + 12 * abo - an, "voiture": auto * (base["prix"] - nuit),
                       "nuit": nuit, "rouge": rouge["hp"] if rouge else None})
    return {"etat": "calcul", "kwh": auto, "origine": origine, "cout": auto * base["prix"], "mesure": mesure, "lignes": sorted(lignes, key=lambda x: -x["gain"]),
            "perime": (aujourdhui or date.today()) >= REVISION, "cent_km": CENT_KM}


def sources():
    return (("Selectra", False, T("Prix du tarif réglementé, août 2026"), T("Heures creuses et Tempo, toutes taxes comprises. Mêmes prix chez Hello Watt et Kelwatt."), SOURCE_PRIX[1]),
            ("CRE", True, T("Tarifs réglementés au 1er août 2026"), T("La délibération officielle qui propose la hausse. Ses prix détaillés sont dans une annexe que nous n'avons pas lue."),
             "https://www.cre.fr/fileadmin/Documents/Deliberations/2026/260715_2026-147_TRVE.pdf"),
            ("Selectra", False, T("Consommation d'une voiture électrique"), T("Moyenne de 19,8 kWh pour 100 km sur 254 modèles, d'après des fiches de l'ADEME. Nous comptons 20."), SOURCE_KM[1]))
