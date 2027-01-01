"""Deviner un appareil d'après sa trace : puissance, phases, durée, relances et horaires.

Chaque appareil a un portrait : pour chaque indice, une plage habituelle et une plage possible.
La vraisemblance d'un appareil est le produit de ces accords, comparée à celle des autres.
Le Linky compte en ampères entiers : cela reste une supposition, que seul un nom donné par l'utilisateur confirme.
"""
import math
import statistics
from datetime import datetime

import horaires
from langues import T

COURT, LONG = 12 * 60, 80 * 60     # s : relance d'un thermostat, reprise d'un programme
MINI = 0.04                         # accord hors de toute plage : improbable, jamais exclu
FOND = 0.015                        # vraisemblance d'« autre chose »
M, H = 60, 3600

# va : VA. t : durée d'une marche. n : marches par utilisation. l : durée d'une utilisation.
# reprise : part des utilisations suivies d'une autre dans l'heure. jour : utilisations par jour d'usage.
# repas, nuit : part des démarrages à ces heures. fixe : 1 si toujours à la même heure.
# Quatre bornes : possible dès a, habituel de b à c, possible jusqu'à d.
PORTRAITS = {
    "four": dict(phases=(1,), va=(1300, 1900, 3300, 3800), t=(30, 60, 12 * M, 30 * M), n=(1, 3, 25, 60),
                 l=(8 * M, 20 * M, 90 * M, 4 * H), jour=(0, 1, 2, 4)),
    "plaque de cuisson": dict(phases=(1, 2, 3), va=(700, 1200, 7400, 9000), t=(5, 10, 4 * M, 20 * M), n=(1, 4, 80, 300),
                              l=(2 * M, 5 * M, 50 * M, 2 * H), jour=(0, 1, 3, 7)),
    "bouilloire": dict(phases=(1,), va=(1300, 1700, 2600, 3100), t=(30, 60, 5 * M, 8 * M), n=(1, 1, 1.2, 3),
                       l=(30, 60, 5 * M, 12 * M), jour=(0, 1, 5, 9), reprise=(0, 0, 0.2, 0.6)),
    "micro-ondes": dict(phases=(1,), va=(700, 900, 1600, 1900), t=(10, 20, 4 * M, 12 * M), n=(1, 1, 2, 5),
                        l=(10, 20, 6 * M, 20 * M), jour=(0, 1, 6, 12)),
    "machine à café": dict(phases=(1,), va=(800, 1100, 1600, 2100), t=(6, 15, 90, 4 * M), n=(1, 1, 6, 20),
                           l=(6, 15, 8 * M, 40 * M), jour=(0, 1, 5, 12)),
    "grille-pain": dict(phases=(1,), va=(550, 750, 1300, 1900), t=(40, 90, 4 * M, 6 * M), n=(1, 1, 2, 5),
                        l=(40, 90, 8 * M, 20 * M), jour=(0, 1, 2, 5)),
    "défroisseur": dict(phases=(1,), va=(800, 1200, 2200, 2600), t=(20, 90, 20 * M, 45 * M), n=(1, 1, 12, 40),
                        l=(60, 2 * M, 40 * M, 90 * M), jour=(0, 1, 1.5, 3)),
    "fer à repasser": dict(phases=(1,), va=(900, 1300, 2600, 3100), t=(4, 8, 60, 3 * M), n=(2, 6, 60, 150),
                           l=(4 * M, 10 * M, 60 * M, 2 * H), jour=(0, 1, 1.3, 3)),
    "sèche-cheveux": dict(phases=(1,), va=(600, 900, 2200, 2500), t=(20, 60, 8 * M, 15 * M), n=(1, 1, 3, 8),
                          l=(30, 90, 12 * M, 25 * M), jour=(0, 1, 2, 5)),
    "friteuse": dict(phases=(1,), va=(800, 1200, 2300, 3300), t=(20, 60, 10 * M, 20 * M), n=(1, 3, 20, 40),
                     l=(8 * M, 15 * M, 50 * M, 90 * M), jour=(0, 1, 1.2, 2)),
    "appareil à raclette": dict(phases=(1,), va=(500, 800, 1500, 2000), t=(3 * M, 15 * M, 2 * H, 3 * H), n=(1, 1, 8, 30),
                                l=(20 * M, 40 * M, 2.5 * H, 4 * H), jour=(0, 1, 1, 2)),
    "plancha": dict(phases=(1,), va=(1000, 1600, 3600, 4500), t=(30, 2 * M, 25 * M, 60 * M), n=(1, 1, 15, 40),
                    l=(10 * M, 20 * M, 80 * M, 2 * H), jour=(0, 1, 1.3, 2)),
    "lave-linge": dict(phases=(1,), va=(1500, 1750, 2300, 2700), t=(5 * M, 9 * M, 28 * M, 45 * M), n=(1, 1, 1.5, 4),
                       l=(5 * M, 9 * M, 35 * M, 70 * M), jour=(0, 1, 2, 4), reprise=(0, 0, 0.25, 0.6), nuit=(0, 0, 0.4, 1)),
    "lave-vaisselle": dict(phases=(1,), va=(1500, 1750, 2300, 2700), t=(4 * M, 7 * M, 22 * M, 35 * M), n=(1, 1, 1.5, 4),
                           l=(4 * M, 7 * M, 28 * M, 60 * M), jour=(1, 1.7, 3, 6), reprise=(0.2, 0.4, 0.67, 0.85)),
    "sèche-linge": dict(phases=(1,), va=(400, 550, 2800, 3200), t=(25 * M, 40 * M, 110 * M, 3 * H), n=(1, 1, 2, 6),
                        l=(25 * M, 40 * M, 2 * H, 3 * H), jour=(0, 1, 1.6, 4), nuit=(0, 0, 0.3, 1), fixe=(0, 0, 0.93, 1)),
    "ballon d'eau chaude": dict(phases=(1, 3), va=(1000, 1200, 3200, 4600), t=(30 * M, 75 * M, 6 * H, 9 * H), n=(1, 1, 1.5, 3),
                                l=(30 * M, 75 * M, 6 * H, 9 * H), jour=(0, 1, 1.4, 3), fixe=(0.8, 0.96, 1, 1), nuit=(0, 0.7, 1, 1)),
    "radiateur": dict(phases=(1,), va=(450, 700, 2200, 3000), t=(2 * M, 5 * M, 60 * M, 5 * H), n=(2, 6, 200, 900),
                      l=(H, 3 * H, 24 * H, 90 * H), jour=(0, 1, 5, 14), repas=(0, 0, 0.5, 0.8)),
    # Le même, quand le thermostat espace ses relances.
    "radiateur ": dict(phases=(1,), va=(450, 700, 2200, 3000), t=(3 * M, 6 * M, 40 * M, 90 * M), n=(1, 1, 3, 8),
                       l=(3 * M, 6 * M, 60 * M, 3 * H), jour=(5, 10, 50, 90), reprise=(0.6, 0.85, 1, 1), repas=(0, 0, 0.5, 0.8)),
    "climatisation": dict(phases=(1,), va=(300, 400, 2200, 3500), t=(8 * M, 45 * M, 8 * H, 24 * H), n=(1, 1, 5, 20),
                          l=(20 * M, H, 10 * H, 30 * H), jour=(0, 1, 3, 9), fixe=(0, 0, 0.985, 1)),
    "pompe de filtration": dict(phases=(1, 3), va=(300, 400, 1500, 2200), t=(H, 3 * H, 14 * H, 24 * H), n=(1, 1, 1.2, 2),
                                l=(H, 3 * H, 14 * H, 24 * H), jour=(0, 1, 2, 4), fixe=(0.8, 0.985, 1, 1), nuit=(0, 0, 0.3, 1)),
    "pompe de forage": dict(phases=(1, 3), va=(400, 600, 2600, 4500), t=(20, 60, 30 * M, 3 * H), n=(1, 1, 3, 10),
                            l=(30, 60, 45 * M, 4 * H), jour=(1, 3, 15, 50), fixe=(0, 0, 0.75, 1), repas=(0, 0, 0.45, 0.8),
                            reprise=(0, 0, 0.6, 0.95)),
    "pompe à chaleur": dict(phases=(1, 3), va=(700, 1500, 7000, 12000), t=(5 * M, 12 * M, 5 * H, 24 * H), n=(1, 1, 5, 20),
                            l=(8 * M, 15 * M, 10 * H, 48 * H), jour=(1, 4, 20, 50), fixe=(0, 0, 0.7, 1)),
    "borne de recharge": dict(phases=(1, 3), va=(1400, 3000, 11500, 23000), t=(25 * M, 90 * M, 10 * H, 24 * H), n=(1, 1, 1.5, 4),
                              l=(25 * M, 90 * M, 10 * H, 24 * H), jour=(0, 1, 1.4, 3)),
}
# Rien dans le signal ne dit « moteur » ou « résistance », mais ces appareils ne sont que rarement triphasés.
# Ceux qui servent peu ne passent pas devant une bouilloire ou une plaque.
RARES = {**{(n, 1): 0.25 for n in ("défroisseur", "fer à repasser", "sèche-cheveux", "friteuse", "appareil à raclette", "plancha")},
         ("plaque de cuisson", 3): 0.15, ("ballon d'eau chaude", 3): 0.4, ("pompe de filtration", 3): 0.5,
         ("pompe à chaleur", 1): 0.5, ("pompe de forage", 1): 0.7}


def accord(x, bornes):
    """1 dans la plage habituelle, puis décroît jusqu'aux limites du possible."""
    a, b, c, d = bornes
    if b <= x <= c:
        return 1.0
    k = (x - a) / (b - a) if a < x < b else (d - x) / (d - c) if c < x < d else 0
    return MINI + (1 - MINI) * k


def salves(cs, ecart=COURT):
    """Marches rapprochées, réunies en une utilisation."""
    out = []
    for c in cs:
        if out and c["debut"] - out[-1][-1]["fin"] <= ecart:
            out[-1].append(c)
        else:
            out.append([c])
    return out


def indices(v, cs, locale=datetime.fromtimestamp):
    """Ce que la trace dit de l'appareil. Les indices qui demandent du recul n'apparaissent qu'après trois utilisations."""
    cs = sorted((c for c in cs if c["complet"]), key=lambda c: c["debut"]) or sorted(cs, key=lambda c: c["debut"])
    S = salves(cs)
    fort = max(abs(x) for x in v)
    i = {"va": abs(sum(v)), "phases": sum(abs(x) >= 0.25 * fort for x in v), "nb": len(S),
         "t": statistics.median(c["fin"] - c["debut"] for c in cs), "n": statistics.median(len(s) for s in S),
         "l": statistics.median(s[-1]["fin"] - s[0]["debut"] for s in S)}
    # Rien de terminé : la durée vue n'est qu'un début, elle ne dit pas « courte utilisation ».
    i["debut"] = not any(c["complet"] for c in cs)
    i["marche"] = i["debut"] and any(c.get("en_cours") for c in cs)
    i["stable"] = i["phases"] == 3 and i["t"] >= 15 * M and not any(c.get("variable") for c in cs)
    i["heures"] = d = [locale(s[0]["debut"]) for s in S]
    if len(S) >= 3:
        h = [x.hour + x.minute / 60 for x in d]
        angles = [2 * math.pi * x / 24 for x in h]
        i["fixe"] = math.hypot(sum(map(math.cos, angles)), sum(map(math.sin, angles))) / len(S)
        i["repas"] = sum(11 <= x < 14 or 18 <= x < 21.5 for x in h) / len(S)
        i["matin"] = sum(6 <= x < 10 for x in h) / len(S)
        i["nuit"] = sum(x >= 21.5 or x < 7 for x in h) / len(S)
        i["jour"] = len(S) / len({x.date() for x in d})
        i["reprise"] = sum(b[0]["debut"] - a[-1]["fin"] <= LONG for a, b in zip(S, S[1:])) / len(S)
    return i


def classer(i, non=(), oui=()):
    """[(appareil, part de vraisemblance)], du plus probable au moins probable. `non` : écartés, `oui` : nombre de phases confirmé."""
    notes = {}
    for nom, p in PORTRAITS.items():
        if nom.strip() in non or i["phases"] not in p["phases"] or nom.endswith(" ") and "reprise" not in i:
            continue
        note = 1.0 if nom in oui else RARES.get((nom, i["phases"]), 1.0)
        for k, bornes in p.items():
            if k != "phases" and k in i:
                note *= accord(max(i[k], bornes[1]) if k in ("t", "l") and i.get("debut") else i[k], bornes)
        if nom == "pompe à chaleur" and i.get("stable"):
            note *= 0.6                             # la plupart modulent leur puissance, une borne la tient
        nom = nom.strip()
        note *= horaires.credit(nom, i.get("heures"))
        notes[nom] = max(note, notes.get(nom, 0))
    total = sum(notes.values()) + FOND
    return sorted(((n, x / total) for n, x in notes.items()), key=lambda x: -x[1])


def poids(i, marches, non=(), oui=()):
    """{appareil: crédit de la suggestion} pour départager deux traces : sa part face aux autres appareils, plus sûre quand la trace s'est répétée."""
    return {n: p * (1 - 0.5 ** marches) for n, p in classer(i, non, oui)}


def deviner(v, cs, locale=datetime.fromtimestamp, non=(), oui=()):
    """(noms possibles, assez sûr ou non, indices)."""
    i = indices(v, cs, locale)
    L = classer(i, non, oui)
    # Une puissance hors de portée ne se propose pas, même quand rien d'autre ne colle mieux.
    loin = {n for n in {n.strip() for n in PORTRAITS} if not any(b[0] / 1.2 <= i["va"] <= b[3] * 1.2 for m, p in PORTRAITS.items() if m.strip() == n for b in [p["va"]])}
    L = [x for x in L if x[0] not in loin] or [("", 0)]
    noms = [n for n, p in L if n and p >= max(0.12, 0.25 * L[0][1])][:3]
    sur = bool(noms) and i["nb"] >= 5 and L[0][1] >= 0.7
    return noms[:1] if sur else noms, sur, i


def expliquer(i, duree):
    """Les indices en clair, pour que l'utilisateur puisse juger."""
    out = [T("{0} phases", i["phases"]) if i["phases"] > 1 else T("une seule phase")]
    if i["n"] >= 2:
        out.append(T("se coupe et redémarre {0} fois par utilisation", round(i["n"])))
    out.append(T("en marche depuis {0}", duree(i["l"])) if i.get("marche") else T("utilisation de {0}", duree(i["l"])))
    if i.get("reprise", 0) >= 0.4:
        out.append(T("chauffe en plusieurs fois"))
    if i.get("fixe", 0) >= 0.985:
        out.append(T("toujours à la même heure"))
    elif i.get("matin", 0) >= 0.7:
        out.append(T("surtout le matin"))
    elif i.get("repas", 0) >= 0.7:
        out.append(T("surtout aux heures de repas"))
    elif i.get("nuit", 0) >= 0.7:
        out.append(T("surtout la nuit"))
    if i["nb"] < 5:
        out.append(T("vu {0} fois seulement", i["nb"]))
    return out
