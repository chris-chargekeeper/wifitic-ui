"""Un gros poste est-il normal ? On le compare à des valeurs publiées, rapportées à la maison, ou à ses propres habitudes.

Un repère ne condamne rien : il dit où regarder. Chaque ligne cite sa source et ce qu'elle vaut.
"""
import json
import statistics
from datetime import date, timedelta

from analyse import CHAUFFE, est_pac, est_piscine, fr
import voiture
from langues import T

# Permanent, en W : « 150 à 300 W » pour un logement équipé sans excès, recoupé avec les appareils mesurés par l'ADEME en 2019-2020
# (frigo, congélateur, ventilation et box : environ 120 W, sans les petites veilles).
PERMANENT = (150, 300)
SOURCE_PERMANENT = ("Selectra", "https://selectra.info/energie/guides/conso/talon-de-consommation")
# Chauffage par pompe à chaleur, en kWh d'électricité par m² et par an : moyenne de maisons mesurées ; l'étude ne donne pas de fourchette, d'où la marge.
PAC, MARGE = 28, 0.5
RENDEMENT = 2.9         # kWh de chaleur par kWh d'électricité dans la même étude : la chaleur qu'un radiateur doit fournir à lui seul
SOURCE_PAC = ("Selectra", "https://selectra.info/energie/actualites/marche/pompe-a-chaleur-rendement-region-radiateur")
# Piscine, en kWh par m³ et par an : filtration seule (ENGIE et Selectra, calculs), puis ce qu'ajoute une pompe à chaleur de mai à septembre.
FILTRATION, CHAUFFEE = (28, 48), 30
SOURCE_PISCINE = ("Selectra, ENGIE", "https://www.fournisseurs-electricite.com/compteur/consommation-electrique/piscine")
MOTS_FORAGE = ("forage", "borehole", "well pump", "pozo", "pozzo", "brunnen", "furo", "скважин", "水井", "बोरवेल", "بئر")
CHAUFFAGES = ("", "pac", "radiateurs", "autre")
MINI = 7                # jours complets avant de projeter une année ou de parler d'habitude


def lire(db):
    l = db.execute("SELECT valeur FROM reglages WHERE cle='logement'").fetchone()
    return {"surface": None, "chauffage": "", "piscine": None, "chauffee": False,
            "borne": None, "km": None, "panneaux": False, "batterie": False, **(json.loads(l[0]) if l else {})}


def enregistrer(db, d):
    def nombre(x, mini, maxi, erreur):
        if x in (None, ""):
            return None
        try:
            v = float(str(x).replace(",", ".").replace(" ", ""))
        except ValueError:
            raise ValueError(erreur) from None
        if not mini <= v <= maxi:                   # refuse aussi « nan »
            raise ValueError(erreur)
        return v
    chauffage = d.get("chauffage") or ""
    if chauffage not in CHAUFFAGES:
        raise ValueError("chauffage inconnu")
    v = {"surface": nombre(d.get("surface"), 10, 2000, T("surface entre 10 et 2000 m²")), "chauffage": chauffage,
         "piscine": nombre(d.get("piscine"), 1, 1000, T("volume de piscine entre 1 et 1000 m³")), "chauffee": bool(d.get("chauffee")),
         "borne": None if d.get("borne") is None else bool(d["borne"]), "km": nombre(d.get("km"), 100, 200000, T("distance entre 100 et 200 000 km par an")),
         "panneaux": bool(d.get("panneaux")), "batterie": bool(d.get("batterie"))}
    if not v["borne"]:
        v["km"] = None
    with db:
        db.execute("INSERT OR REPLACE INTO reglages VALUES('logement',?)", (json.dumps(v),))


def froid(t):
    return max(0, CHAUFFE - t)


def annee_de_froid(db, jour):
    """Degrés-jours des douze derniers mois, ou None s'il manque trop de températures."""
    d = date.fromisoformat(jour)
    t = [x for x, in db.execute("SELECT t FROM temperatures WHERE jour>? AND jour<=?", ((d - timedelta(365)).isoformat(), jour))]
    return sum(froid(x) for x in t) * 365 / len(t) if len(t) >= 330 else None


def par_an(db, r):
    """kWh de chauffage par an, projetés depuis les jours mesurés selon le froid. None tant qu'il n'y a pas de quoi."""
    noms = [p["nom"] for p in r["postes"] if est_pac(p["nom"]) and p["genre"] in ("reconnu", "mesuré")]
    js = [(sum(r["par_jour"][n][i] for n in noms), froid(j["temp"])) for i, j in enumerate(r["jours"]) if j["complet"] and j["temp"] is not None]
    js = [x for x in js if x[1] > 2]
    if not noms or len(js) < MINI:
        return None
    an = annee_de_froid(db, r["jours"][-1]["jour"])
    return an and sum(k for k, _ in js) / sum(f for _, f in js) * an


def ligne(genre, titre, sujet, valeur, zone, unite, texte, source=None, conseil="", au_plus=False, an=1, **plus):
    """`au_plus` : la valeur contient aussi autre chose, un dépassement reste à confirmer. `an` : kWh par an pour une unité."""
    bas, haut = zone
    etat = "normal" if valeur <= haut else "confirmer" if au_plus else "eleve"
    if valeur < bas and not au_plus:
        etat = "sobre"
    return {"genre": genre, "titre": titre, "sujet": sujet, "valeur": valeur, "bas": bas, "haut": haut, "unite": unite, "etat": etat, "texte": texte,
            "conseil": conseil if etat in ("eleve", "confirmer") else "", "trop": (valeur - haut) * an if etat == "eleve" else 0,
            "source": source and {"nom": source[0], "url": source[1]}, **plus}


def permanent(r):
    if not r["fond_w"]:
        return []
    return [ligne("permanent", T("Ce qui tourne jour et nuit"), "Consommation permanente", r["fond_w"], PERMANENT, "W",
                  T("Un foyer équipé sans excès tourne entre {0} et {1} W : frigo, congélateur, ventilation, box et veilles.", *PERMANENT),
                  SOURCE_PERMANENT, T("Coupe tes circuits un par un pour trouver d'où ça vient."), an=8.76)]


def chauffage(db, r, saisons, l):
    if l["chauffage"] not in ("pac", "radiateurs") or not l["surface"]:
        return []
    repere = PAC if l["chauffage"] == "pac" else PAC * RENDEMENT
    zone = (repere * (1 - MARGE), repere * (1 + MARGE))
    an = par_an(db, r) if l["chauffage"] == "pac" else None
    releves = an is None
    if releves:
        if not saisons or saisons["hiver"] <= 0:
            return [attente("chauffage", T("Chauffage"), "chauffage", T("Il faut une semaine de mesures par temps froid, ou douze relevés mensuels dans Réglages."))]
        an = saisons["hiver"]
    texte = (T("Moyenne mesurée sur une centaine de maisons : {0} kWh par m² et par an. L'isolation et la région font beaucoup varier ce chiffre.", fr(repere, 0))
             if l["chauffage"] == "pac" else
             T("Environ {0} kWh par m² et par an, calculés à partir de maisons mesurées avec une pompe à chaleur. L'isolation et la région font beaucoup varier ce chiffre.", fr(repere, 0)))
    texte += " " + T("La zone verte va de la moitié à une fois et demie ce repère.")
    texte += " " + (T("Ta valeur vient de tes relevés : tout ce que l'hiver ajoute, donc aussi l'éclairage ou la voiture.") if releves
                    else T("Ta valeur est projetée sur un an d'après le froid des derniers jours."))
    return [ligne("chauffage", T("Chauffage"), "pompe à chaleur" if l["chauffage"] == "pac" else "chauffage", an / l["surface"], zone, T("kWh/m² par an"), texte, SOURCE_PAC,
                  T("Regarde la température de consigne, la courbe de chauffe et le compteur d'heures de la résistance d'appoint.") if l["chauffage"] == "pac"
                  else T("Regarde la température de chaque pièce et les radiateurs allumés en ton absence."), au_plus=releves, an=l["surface"])]


def piscine(saisons, l):
    if not l["piscine"]:
        return []
    if not saisons:
        return [attente("piscine", T("Piscine"), "piscine", T("Il faut douze relevés mensuels dans Réglages pour voir ce que l'été ajoute."))]
    bas, haut = (x + (CHAUFFEE if l["chauffee"] else 0) for x in FILTRATION)
    return [ligne("piscine", T("Piscine"), "piscine", saisons["ete"], (bas * l["piscine"], haut * l["piscine"]), T("kWh par an"),
                  T("Ordre de grandeur calculé pour {0} m³. Ta valeur vient de tes relevés : tout ce que l'été ajoute, donc aussi la clim ou l'arrosage.", fr(l["piscine"], 0)),
                  SOURCE_PISCINE, T("Regarde la durée de filtration : en été, la moitié de la température de l'eau, en heures par jour. Couvre le bassin la nuit."), au_plus=True)]


def forages(r):
    """Aucune valeur publiée ne convient à un forage : il se compare à lui-même."""
    out = []
    for p in r["postes"]:
        if p["genre"] not in ("reconnu", "mesuré") or est_piscine(p["nom"]) or not any(m in p["nom"].lower() for m in MOTS_FORAGE):
            continue
        k = [x for x, j in zip(r["par_jour"][p["nom"]], r["jours"]) if j["complet"]]
        if len(k) < 2 * MINI:
            out.append(attente("forage", p["nom"], p["nom"], T("Je le compare à ses propres habitudes. Jours mesurés : {0} sur {1}.", len(k), 2 * MINI), perso=True))
            continue
        avant, recent = statistics.mean(k[:-MINI]), statistics.mean(k[-MINI:])
        zone = (avant * (1 - MARGE), max(avant * (1 + MARGE), avant + 0.3))         # quelques centaines de Wh ne sont pas une fuite
        out.append(ligne("forage", p["nom"], p["nom"], recent, zone, T("kWh par jour"), T("Comparé à ses propres habitudes : {0} kWh par jour avant cette semaine.", fr(avant)),
                         conseil=T("Cherche une fuite, un robinet resté ouvert ou un ballon d'eau dégonflé."), an=365, perso=True))
    return out


def attente(genre, titre, sujet, texte, perso=False):
    return {"genre": genre, "titre": titre, "sujet": sujet, "etat": "attente", "texte": texte, "conseil": "", "trop": 0, "source": None, "perso": perso}


def sources():
    """Toutes les données de référence, en disant qui les publie et ce qu'on a réellement lu."""
    return [{"nom": n, "public": p, "titre": t, "texte": x, "url": u} for n, p, t, x, u in (
        ("ADEME, RTE, Enertech", True, T("Panel usages électrodomestiques, 2021"),
         T("Appareils mesurés en continu dans 100 logements. Sert à recouper la consommation permanente."),
         "https://librairie.ademe.fr/changement-climatique/4473-panel-usages-electrodomestiques.html"),
        ("ADEME, Enertech", True, T("Performances de 100 pompes à chaleur, 2025"),
         T("Mesures dans 100 maisons. La moyenne de 28 kWh par m² vient de cette campagne, mais nous l'avons lue chez Selectra, pas dans le rapport."),
         "https://librairie.ademe.fr/batiment/8617-mesure-des-performances-de-100-pac-air-eau-et-eau-eau-installees-en-maisons-individuelles.html"),
        ("Selectra", False, T("Consommation permanente d'un logement"), T("De 150 à 300 W, chiffre attribué à l'ADEME sans document précis."), SOURCE_PERMANENT[1]),
        ("Selectra", False, T("Pompes à chaleur par région"), T("Reprend les résultats de la campagne de l'ADEME."), SOURCE_PAC[1]),
        ("Selectra", False, T("Consommation d'une piscine"), T("Calculs selon le volume, pas des mesures."), SOURCE_PISCINE[1]),
        ("Guide-Piscine", False, T("Durée de filtration d'une piscine"), T("Conseils de professionnels selon la température de l'eau."),
         "https://www.guide-piscine.fr/construire-sa-piscine/construire/temps-de-filtration-d-une-piscine-quelle-duree-quotidienne-3212_A"),
        ("ENGIE", False, T("Consommation d'une piscine"), T("Calculs selon le volume, pas des mesures."),
         "https://particuliers.engie.fr/economies-energie/conseils-economies-energie/conseils-calcul-consommation/reduire-consommation-piscine.html"),
        ("Open-Meteo", False, T("Températures"), T("Moyenne de chaque jour près de chez toi, si tu as choisi ta commune."), "https://open-meteo.com/"),
        *voiture.sources())]


def cache(l):
    """Ce que le Linky ne voit pas, et qui fausse donc les comparaisons."""
    return [x for x in (l["panneaux"] and T("Tes panneaux cachent une partie de ta conso : le Linky ne voit que ce que tu achètes. En journée, tes vraies valeurs sont plus hautes."),
                        l["batterie"] and T("Ta batterie brouille les heures : elle peut alimenter la maison la nuit sans que le Linky le voie.")) if x]


def comparer(db, r, h):
    """`r` : l'analyse des derniers jours ; `h` : l'historique, dont la répartition annuelle des relevés."""
    l, saisons = lire(db), h["repartition"]
    return {"logement": l, "borne_vue": voiture.vue(r), "notes": cache(l), "voiture": voiture.conseil(db, r, h, l), "lignes": [*permanent(r), *chauffage(db, r, saisons, l), *piscine(saisons, l), *forages(r)], "sources": sources()}
