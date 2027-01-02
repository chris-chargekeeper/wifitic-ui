"""Analyse des mesures : quel poste coûte le plus, et lequel fait varier la consommation.

Un « poste » est, par ordre de fiabilité : un tableau mesuré par un capteur, la voiture
(sessions de charge), un appareil reconnu dans le signal, la consommation permanente,
et enfin ce qui reste non identifié. Leur somme est toujours le total du compteur.
"""
from __future__ import annotations

import bisect
import copy
import math
import statistics
from array import array
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import appareils
import corrections
import horaires
import savoir
import traces
from langues import Chiffre, T
from tarifs import tarif

PARIS = ZoneInfo("Europe/Paris")
VOLT = 230
PAS = 5             # s, grille d'analyse
TROU = 90           # s sans mesure : on considère la collecte interrompue
SEUIL = 300         # VA, plus petite marche retenue
SUITE = 900         # s, délai au plus entre deux paliers de la même machine
CHAUFFE = 18        # °C, température extérieure sous laquelle on chauffe
RECUL = 8           # jours de mesures, premier et dernier compris, avant de parler d'un coût par mois
FOND, RESTE, VOITURE = "Consommation permanente", "Non identifié", "Voiture"
PETITS = "Petits appareils"     # inconnus trop modestes pour mériter une question, et trop semblables pour être nommés à coup sûr
MAISON = "Maison"   # tableau par défaut d'un appareil


# ---------------------------------------------------------------- temps et affichage

def local(ts):
    return datetime.fromtimestamp(ts, PARIS)


def minuit(ts, jours=0):
    d = (local(ts) + timedelta(days=jours)).date()
    return int(datetime(d.year, d.month, d.day, tzinfo=PARIS).timestamp())


def decouper(debut, fin, heure=False):
    """Découpe [debut, fin[ aux heures ou aux jours : (instant, secondes)."""
    while debut < fin:
        borne = debut - debut % 3600 + 3600 if heure else minuit(debut, 1)
        yield debut, min(borne, fin) - debut
        debut = borne


def va(x):
    return Chiffre(f"{x / 1000:.1f} kVA".replace(".", ",") if x >= 1000 else f"{x:.0f} VA")


def fr(x, n=1):
    return Chiffre(f"{x:.{n}f}".replace(".", ","))


def wh(x, n=1, ref=None):
    """Énergie en Wh, kWh ou MWh selon sa taille, ou selon `ref` pour comparer deux valeurs."""
    m = abs(x if ref is None else ref)
    if m >= 9999.5:
        return Chiffre(fr(x / 1000) + " MWh")
    return Chiffre(f"{x * 1000:.0f} Wh" if 0 < m < 0.9995 else fr(x, n) + " kWh")


def duree(s):
    return Chiffre(f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h".replace(".", ","))


def heures_fortes(h):
    if not sum(h):
        return ""
    top = sorted(sorted(range(24), key=lambda i: -h[i])[:3])
    return ", ".join(f"{i} h" for i in top if h[i] > 0)


def soleil(ts, latitude=46.6, longitude=2.4):
    """Hauteur du soleil au-dessus de l'horizon, en degrés, à un demi-degré près ; sans lieu connu, le centre de la France."""
    j = ts / 86400 - 10957.5                        # jours depuis le 1er janvier 2000 à midi
    g = math.radians(357.529 + 0.98560028 * j)
    l = math.radians(280.459 + 0.98564736 * j + 1.915 * math.sin(g) + 0.02 * math.sin(2 * g))
    e = math.radians(23.439)
    droite, decl = math.atan2(math.cos(e) * math.sin(l), math.cos(l)), math.asin(math.sin(e) * math.sin(l))
    angle = math.radians((18.697374558 + 24.06570982441908 * j) * 15 + longitude) - droite
    x = math.radians(latitude)
    return math.degrees(math.asin(math.sin(x) * math.sin(decl) + math.cos(x) * math.cos(decl) * math.cos(angle)))


# ---------------------------------------------------------------- signaux

def grille(db, debut, fin, tableau=None, compteur=False):
    """Mesures recalées tous les PAS secondes ; None marque une interruption.

    Rend (instant, VA total, VA par phase, exact, W). Sans `tableau`, c'est la consommation de la maison :
    le Linky, corrigé de la production quand elle est mesurée. `compteur` rend toujours le Linky seul.
    """
    if tableau is None and not compteur and (noms := sources(db, debut, fin)):
        return maison_reelle(db, debut, fin, noms)
    return points(db, debut, fin, tableau)


def sources(db, debut, fin):
    """Capteurs de production, de batterie et de réseau, si leur somme donne la consommation de la maison.

    Le Linky ne voit que l'énergie achetée : sans capteur sur l'arrivée du réseau, le surplus injecté est inconnu.
    """
    g = dict(db.execute("SELECT DISTINCT nom,genre FROM flux WHERE ts>=? AND ts<?", (debut - TROU, fin)))
    return sorted(g) if "reseau" in g.values() and len(g) > 1 else []


def maison_reelle(db, debut, fin, noms):
    """Ce que consomme la maison : réseau (acheté moins injecté), production et batterie additionnés."""
    genres = dict(db.execute("SELECT DISTINCT nom,genre FROM flux"))
    suiveurs = [(genres[n] == "reseau", Suiveur(points(db, debut, fin, flux=n))) for n in noms]
    for p in points(db, debut, fin):
        v = p and [(r, s.a(p[0]), s.vu) for r, s in suiveurs]
        if p is None or any(x is None for _, x, _ in v):
            yield None
        elif not any(r and vu for r, _, vu in v):   # avant la pose du capteur réseau
            yield p
        else:
            ph = tuple(sum(x[i] for _, x, _ in v) for i in range(3))
            w = max(0, sum(ph))
            yield p[0], w, tuple(max(0, x) for x in ph), True, w


def points(db, debut, fin, tableau=None, flux=None):
    if flux is not None:
        lignes = db.execute("SELECT ts,w,p1,p2,p3,1,w FROM flux WHERE nom=? AND ts>=? AND ts<? ORDER BY ts", (flux, debut, fin))
    elif tableau is None:
        lignes = db.execute("SELECT ts,total,p1,p2,p3,exact,total FROM mesures WHERE ts>=? AND ts<? ORDER BY ts", (debut, fin))
    else:
        lignes = db.execute("SELECT ts,p1+p2+p3,p1,p2,p3,1,w FROM tableaux WHERE tableau=? AND ts>=? AND ts<? ORDER BY ts",
                            (tableau, debut, fin))
    prec = None
    for l in lignes:
        if prec is not None:
            reste = prec[1], prec[2:5], prec[5], prec[6]
            for t in range(-(-prec[0] // PAS) * PAS, min(l[0], prec[0] + TROU), PAS):
                yield (t, *reste)
            if l[0] - prec[0] > TROU:
                yield None
        prec = l
    if prec is not None:
        yield (-(-prec[0] // PAS) * PAS, prec[1], prec[2:5], prec[5], prec[6])


class Suiveur:
    """Lit un tableau au rythme du Linky : valeur, 0 avant sa pose, None s'il manque."""

    def __init__(self, points):
        self.points, self.cour, self.vu = points, None, None

    def a(self, t):
        while self.cour is None or self.cour[0] < t:
            self.cour = next(self.points, (float("inf"),))
        if self.cour[0] == t:
            self.vu = self.cour
            return self.cour[2]
        if self.vu is None:
            return 0, 0, 0
        # En fin de mesures, un capteur a souvent quelques secondes de retard sur le Linky.
        return self.vu[2] if self.cour[0] == float("inf") and t - self.vu[0] <= TROU else None


def caler(total, phases, nb=3):
    """Phases d'un Linky en ampères entiers, remises d'accord avec le total.

    Le compteur tronque : chaque phase cache entre 0 et 1 A. Faute de mieux, le manque est partagé à parts égales.
    """
    s = sum(phases)
    if 0 <= total - s <= nb * VOLT:
        return [p + (total - s) / nb if i < nb else p for i, p in enumerate(phases)]
    return [p * total / s for p in phases] if s else [total / nb if i < nb else 0 for i in range(3)]


def en_watts(points):
    for p in points:
        k = p[4] / p[1] if p and p[1] else 1
        yield p and (p[0], p[1] * k, tuple(x * k for x in p[2]), p[3], p[4])


def residu(db, debut, fin, tableaux):
    """Linky moins les tableaux mesurés : ce qui reste à expliquer."""
    # Avec du solaire, la maison est connue en watts : les tableaux doivent être soustraits dans la même unité.
    unite = en_watts if sources(db, debut, fin) else iter
    suiveurs = [Suiveur(unite(grille(db, debut, fin, n))) for n in tableaux]
    for p in grille(db, debut, fin):
        if p is None:
            yield None
            continue
        autres = [s.a(p[0]) for s in suiveurs]
        if None in autres:
            yield None
            continue
        ph = tuple(max(0, x - sum(a[i] for a in autres)) for i, x in enumerate(p[2]))
        total = max(0, p[1] - sum(sum(a) for a in autres))
        yield p[0], total, ph, p[3], total


# ---------------------------------------------------------------- détection

def vecteurs(avant, apres, exact):
    """Écart entre deux paliers -> une ou deux marches (phases, en VA)."""
    d = [y - x for x, y in zip(avant[1], apres[1])]
    fort = max(abs(x) for x in d)
    total = apres[0] - avant[0]
    mini = max(100 if exact else VOLT, 0.25 * fort)
    pos = [x if x >= mini else 0 for x in d]
    neg = [x if x <= -mini else 0 for x in d]
    if max(pos) >= SEUIL and min(neg) <= -SEUIL:
        return [neg, pos]                       # un arrêt et un démarrage simultanés
    if abs(total) < SEUIL:
        return []
    v = pos if total > 0 else neg
    if not any(v):
        return []
    if not exact:                               # ampères entiers : on recale sur le total
        if sum(1 for x in v if x) == 2:         # une phase qui ne bouge que d'un ampère, c'est l'arrondi du compteur, pas un appareil sur deux phases
            surs = [x if abs(x) >= 1.5 * VOLT else 0 for x in v]
            if any(surs):
                v = surs
            elif total > 0:                     # un ampère sur chacune : impossible de dire laquelle
                return []
        k = total / sum(v)
        v = [x * k for x in v]
    return [v]


def marches(points):
    """Repère les passages d'un palier stable à un autre."""
    ref, palier, n, attente = None, [], 0, []
    for p in points:
        if p is None:
            ref, attente = None, []
            yield None
            continue
        if ref is None:
            ref, palier, n = resume([p]), [p], 1
            continue
        q, r = p[2], ref[1]
        if (abs(p[1] - ref[0]) < SEUIL and abs(q[0] - r[0]) < SEUIL
                and abs(q[1] - r[1]) < SEUIL and abs(q[2] - r[2]) < SEUIL):
            attente = []
            palier.append(p)
            n += 1
            if n in (3, 6) or n % 12 == 0:      # le palier peut dériver lentement
                palier = palier[-12:]
                ref = resume(palier)
            continue
        attente.append(p)
        fin = attente[-3:]
        totaux = [x[1] for x in fin]
        stable = len(fin) == 3 and max(totaux) - min(totaux) <= max(150, 0.08 * abs(totaux[-1]))
        if stable or len(attente) >= 12:
            suite = resume(fin)
            for v in vecteurs(ref, suite, p[3]):
                yield attente[0][0], v
            ref, palier, n, attente = suite, fin, 3, []


def resume(pts):
    return (statistics.median(p[1] for p in pts),
            [statistics.median(p[2][i] for p in pts) for i in range(3)])


def actives(v):
    fort = max(abs(x) for x in v)
    return tuple(i for i, x in enumerate(v) if abs(x) >= 0.25 * fort)


def ressemble(a, b, tol):
    """Écart relatif entre deux signatures, ou None si elles ne correspondent pas."""
    if actives(a) != actives(b):
        return None
    pa, pb = abs(sum(a)), abs(sum(b))
    ecart = abs(pa - pb)
    return ecart / max(pa, pb) if ecart <= max(120, tol * max(pa, pb)) else None


def equilibre(v):
    """Marche partagée entre les trois phases, comme celle d'un moteur triphasé."""
    return len(actives(v)) == 3 and min(abs(x) for x in v) >= 0.4 * max(abs(x) for x in v)


def cycles(points):
    """Associe chaque arrêt au démarrage qui lui ressemble.

    Une pompe à chaleur triphasée change de puissance en marche : ses paliers, partis d'un même niveau et retombés
    ensemble, ne font qu'une utilisation, marquée « variable », à sa puissance moyenne.
    """
    ouverts, faits, dernier, cour = [], [], None, None

    class Ouvert(tuple):                            # (début, marche) ; triphasé : aussi son niveau de départ et ce qui passe au-dessus
        base, somme, nb, manque, hauts = None, 0, 0, None, ()     # hauts : ses cinq dernières minutes
        palier, doux = None, False                  # dernière baisse sans arrêt ; partie sans à-coup

    def fermer(o, t, v=None, complet=True, variable=False, reste=False):
        moy = [(x - y) / 2 for x, y in zip(o[1], v)] if v else o[1]
        if o.base and any(x is o for x in ouverts):
            ouverts[:] = [x for x in ouverts if x is not o]
        if o.base and not reste:                    # sa montée par à-coups a pu passer pour d'autres appareils : ils s'arrêtent avec elle
            traces = [x for x in ouverts if not x.base and x[0] > o[0]]
            if sum(cour) - sum(o.base) > max(150, 0.3 * sum(sum(x[1]) for x in traces)):     # il en reste : phase par phase
                traces = [x for x in traces if all(cour[i] <= o.base[i] + max(150, 0.3 * x[1][i]) for i in actives(x[1]))]
            ouverts[:] = [x for x in ouverts if not any(x is y for y in traces)]
            monte = o.nb and 3 * o.somme / o.nb > 0.8 * sum(o[1]) and max(o.hauts) > 1.15 * sum(o[1])
            variable = variable or bool(monte and any(x[0] - o[0] <= SUITE for x in traces))
            for x in traces:
                if not (monte and x[0] - o[0] <= SUITE):
                    fermer(x, t, complet=False)
        if o.base and o.nb and t - o[0] >= 300:
            # Partie doucement ou arrêtée par paliers : une pompe à chaleur, pas un moteur à puissance fixe.
            net = v and ressemble(o[1], v, 0.2) is not None
            monte = 3 * o.somme / o.nb > (2.5 if net else 1.3) * sum(o[1])
            variable = variable or monte or o.doux or not (net or reste) and o.palier is not None and t - o.palier <= 150
        if variable and o.nb:
            moy = [o.somme / o.nb] * 3
        faits.append({"debut": o[0], "fin": t, "v": moy, "va": sum(moy), "complet": complet, "variable": variable,
                      "en_cours": False, "base": o.base, "kwh": sum(moy) * (t - o[0]) / 3.6e6})

    def dessus(o):
        """Une plus grosse machine triphasée partie après elle, comme une voiture branchée pendant le chauffage : son niveau ne lui appartient pas."""
        gros = [x for x in ouverts if x.base and x[0] > o[0] and sum(x[1]) >= max(3000, 1.2 * sum(o[1]), 1.2 * (sum(x.base) - sum(o.base)))
                and sum(c <= b + max(150, 0.15 * w) for c, b, w in zip(cour, x.base, x[1])) < 2]      # et qui tourne encore
        return [sum(x[1][i] for x in gros) for i in range(3)]

    def retombes(q):
        """Machines triphasées revenues au niveau d'avant leur démarrage, sur deux phases au moins : l'autre a pu servir ailleurs."""
        return [o for o in ouverts if o.base and sum(x <= b + g + max(150, 0.15 * v) for x, b, g, v in zip(q, o.base, dessus(o), o[1])) >= 2]

    passe = []                                      # niveaux des cinq dernières minutes

    def doux(p):
        """Machine triphasée montée trop lentement pour faire une marche : ses trois phases ont grimpé ensemble."""
        passe.append((p[0], cour))
        if len(passe) < 4:
            return
        bas = min(passe, key=lambda x: sum(x[1]))[1]
        m = min(min(q[i] for _, q in passe[-3:]) - bas[i] for i in range(3))
        if m >= 200 and abs(sum(passe[-1][1]) - sum(passe[-3][1])) < 150 and not any(o.base for o in ouverts):
            t = next(a for a, q in passe if min(x - y for x, y in zip(q, bas)) >= 0.1 * m)
            ouverts[:] = [o for o in ouverts if o[0] < t or sum(o[1]) > m]      # ses propres à-coups
            o = Ouvert((t, [m] * 3))
            o.base, o.doux = list(bas), True
            ouverts.append(o)
            passe.clear()
        del passe[:-10]

    def fermer_reste(t):
        """Fin du signal : les paliers démarrés à la suite sont ceux d'une seule machine."""
        prec = tete = None
        for o in sorted(ouverts, key=lambda o: o[0]):
            if o.base and prec is not None and o[0] - prec <= SUITE:
                tete["variable"], prec = True, o[0]
                continue
            fermer(o, t, complet=False, reste=True)
            faits[-1]["ouvert"] = o
            if o.base:
                tete, prec = faits[-1], o[0]
        for c in faits:
            o = c.pop("ouvert", None)
            if o and c["variable"] and o.nb:
                c["v"] = [o.somme / o.nb] * 3
                c["va"] = sum(c["v"])
                c["kwh"] = c["va"] * (t - c["debut"]) / 3.6e6

    def suivre():
        nonlocal dernier, cour
        for p in points:
            if p is not None:
                dernier, cour = p[0], p[2] if p[3] else caler(p[1], p[2])      # ampères entiers : le total dit le reste
                for o in ouverts:
                    if o.base:                      # la phase la moins chargée ignore ce qui tourne sur une seule
                        o.somme += max(0, min(x - b - g for x, b, g in zip(cour, o.base, dessus(o))))
                        o.nb += 1
                        o.hauts = (*o.hauts[-59:], sum(cour) - sum(o.base))
                if p[0] % 30 == 0:
                    if ouverts:
                        controler(p)
                    doux(p)
            yield p

    def controler(p):
        """Ferme un appareil dont l'arrêt a été manqué : le signal est passé sous sa puissance."""
        finis = retombes(cour)
        for o in ouverts[:]:
            if o in finis if o.base else any(x > 0 and p[2][i] < 0.7 * x for i, x in enumerate(o[1])):
                n, t = o.manque or (0, p[0])
                o.manque = n + 1, t
                if n >= 3 and o in ouverts:
                    paliers = [x for x in finis if x is not o] if o.base else []
                    ouverts[:] = [x for x in ouverts if x is not o and x not in paliers]
                    if t - o[0] >= 60:
                        fermer(o, t, complet=False, variable=bool(paliers))
            else:
                o.manque = None

    masque = None, None                              # (instant, VA par phase) d'un arrêt caché par un démarrage
    for m in marches(suivre()):
        if m is None:
            fermer_reste(dernier)
            ouverts = []
            passe.clear()
            continue
        t, v = m
        if abs(sum(v)) >= 2 * SEUIL:                # une marche franche n'est pas une montée en douceur
            passe.clear()
        if sum(v) > 0:
            if masque[0] == t:
                v = [x + y if x > 0 else x for x, y in zip(v, masque[1])]
            o = Ouvert((t, v))
            if equilibre(v):
                o.base = [max(0, x - y) for x, y in zip(cour, v)]
            ouverts.append(o)
            continue
        if sum(v) < 0 and len(actives(v)) == 2:
            # Une machine triphasée s'arrête toujours sur ses trois phases : s'il en manque une, un autre appareil y a démarré au même instant.
            o = next((o for o in reversed(ouverts) if o.base and (x := sum(o[1][i] for i in actives(v)))
                      and 0.5 * x <= -sum(v) <= 1.5 * x and sum(cour[i] - o.base[i] for i in actives(v)) <= 0.5 * x), None)
            if o:
                masque = t, [0 if i in actives(v) else x for i, x in enumerate(o[1])]
                fermer(o, t, [-x for x in o[1]])
                continue
        if len(actives(v)) == 2 and -sum(v) < 3 * VOLT:       # arrêt partagé par l'arrondi : la phase est celle d'un appareil allumé
            seuls = [w for o in ouverts for i in actives(o[1]) if len(actives(o[1])) == 1 and i in actives(v)
                     and ressemble(o[1], w := [sum(v) if j == i else 0 for j in range(3)], 0.2) is not None]
            v = seuls[-1] if seuls else v
        finis = retombes(cour) if equilibre(v) else []
        if len(finis) > 1:
            o = min(finis, key=lambda o: o[0])
            for x in finis:
                ouverts.remove(x)
            fermer(o, t, variable=True)
            continue
        # Un palier qui baisse n'est pas un arrêt : une machine triphasée doit être retombée, ou s'arrêter juste comme elle a démarré.
        notes = [(e, -o[0], o) for o in ouverts if (e := ressemble(o[1], v, 0.2)) is not None and (
            not o.base or o in finis or e < 0.08 or min(x - b - g for x, b, g in zip(cour, o.base, dessus(o))) <= max(100, 0.1 * sum(o[1]) / 3))]
        if notes:
            o = min(notes)[2]
            ouverts.remove(o)
            fermer(o, t, v)
            continue
        for i, a in enumerate(ouverts):         # deux appareils coupés ensemble
            b = next((b for b in ouverts[i + 1:]
                      if ressemble([x + y for x, y in zip(a[1], b[1])], v, 0.1) is not None), None)
            if b:
                ouverts = [o for o in ouverts if o is not a and o is not b]
                for o in (a, b):
                    fermer(o, t)
                break
        else:
            if finis:                               # partie doucement, coupée à une autre puissance
                ouverts.remove(finis[0])
                fermer(finis[0], t, variable=True)
            elif equilibre(v):
                for o in ouverts:
                    if o.base:
                        o.palier = t
    ouverts = [o for o in ouverts if dernier - o[0] >= 60]
    n = len(faits)
    fermer_reste(dernier)
    for c in faits[n:]:
        c["en_cours"] = True
    faits = recoller(sorted(sans_paliers(faits), key=lambda c: c["debut"]))
    for c in faits:
        del c["base"]
    return faits


def recoller(faits):
    """Une pompe à chaleur qui dégivre ralentit une minute ou deux : c'est la même marche, comptée depuis son vrai niveau de départ."""
    out, prec = [], None
    for c in faits:
        suite = prec and c["base"] and 0 <= c["debut"] - prec["fin"] <= 150 and c["fin"] - c["debut"] >= 300 and 0.4 <= c["va"] / prec["va"] <= 2.5
        if c["base"] and (c["variable"] or suite):
            if suite:
                plus = max(0, 3 * min(x - y for x, y in zip(c["base"], prec["base"])))
                a, b, trou = prec["fin"] - prec["debut"], c["fin"] - c["debut"], c["debut"] - prec["fin"]
                va = (prec["va"] * a + plus * trou + (c["va"] + plus) * b) / max(1, a + trou + b)
                prec.update(fin=c["fin"], va=va, v=[va / 3] * 3, complet=c["complet"], en_cours=c["en_cours"], kwh=va * (a + trou + b) / 3.6e6)
                continue
            prec = c
        out.append(c)
    return out


def sans_paliers(faits):
    """Retire les allers-retours de puissance d'une machine en marche, sauf si un autre appareil démarre ainsi de son côté."""
    machines = [c for c in faits if c["variable"]]
    if not machines:
        return faits
    def part(c, m):                                 # plus forte que la machine elle-même et nettement finie : c'en est une autre
        return c["complet"] and c["fin"] - c["debut"] >= 600 and c["va"] >= 1.2 * m["va"]
    dedans = {id(c) for c in faits if equilibre(c["v"]) and any(m is not c and m["debut"] < c["debut"] and c["fin"] <= m["fin"] and not part(c, m) for m in machines)}
    seuls = [c for c in faits if id(c) not in dedans and not c["variable"]]
    return [c for c in faits if id(c) not in dedans or any(ressemble(s["v"], c["v"], 0.15) is not None for s in seuls)]


def pareil(forme, c, tol=0.15):
    """Écart entre un cycle et une signature (phases en VA, puissance variable ou non), ramené à `tol`."""
    v, variable = forme
    if not c.get("variable"):
        if variable and equilibre(v) and c.get("complet") and c["fin"] - c["debut"] < 300:
            return None                             # un coup de pompe d'une minute n'est pas une marche de chauffage
        e = ressemble(v, c["v"], tol)
        if e is None and variable and c["fin"] - c["debut"] >= 600 and equilibre(v) and equilibre(c["v"]):
            a, b = sum(v), sum(c["v"])              # une pompe à chaleur tient parfois la même puissance du début à la fin
            e = tol * abs(a - b) / (0.25 * max(a, b)) if min(a, b) >= 0.75 * max(a, b) else None
        return e
    if not variable:                                # une machine qui module n'est pas une pompe à puissance fixe, même à moyenne égale
        return None
    a, b = sum(v), sum(c["v"])                      # deux marches d'une pompe à chaleur n'ont pas la même moyenne
    return tol * abs(a - b) / (0.6 * max(a, b)) if actives(v) == actives(c["v"]) and min(a, b) >= 0.4 * max(a, b) else None


def correction(c, faites):
    """Correction que l'utilisateur a posée sur cette utilisation."""
    notes = [(abs(k["debut"] - c["debut"]), i) for i, k in enumerate(faites)
             if abs(k["debut"] - c["debut"]) <= corrections.ECART and ressemble(k["v"], c["v"], 0.3) is not None]
    return faites[min(notes)[1]] if notes else None


def distance(c, forme, durees):
    """Écart de puissance et de durée (de tant à tant) avec un exemple : 0 pour un jumeau, 1 à la limite de la puissance ou pour une durée double."""
    e = pareil(forme, c)
    if e is None:
        return None
    d = c["fin"] - c["debut"]
    if not durees or not c["complet"]:
        return e / 0.15 + 1
    return e / 0.15 + min(2, abs(math.log2(max(1, d) / max(1, min(max(d, durees[0]), durees[1])))))


class Lecons:
    """Ce que les corrections apprennent : des exemples de ce qu'un appareil est, et de ce qu'il n'est pas."""
    JUMEAU = 0.35

    def __init__(self, faits, connus, faites, durees=None):
        self.oui, self.non, self.connus = defaultdict(list), defaultdict(list), connus
        self.issus = {(k["nom"], n) for k in faites if k["nom"] for n in k["refus"]}     # nommés en corrigeant un autre
        self.de = {id(c): k for c in faits if (k := correction(c, faites))}
        vues = {(k["tableau"], k["debut"]) for k in self.de.values()}
        exemples = [(self.de[id(c)], (c["v"], c.get("variable")), c["fin"] - c["debut"]) for c in faits if id(c) in self.de and c["complet"]]
        exemples += [(k, (k["v"], False), k["fin"] - k["debut"]) for k in faites if k["fin"] and (k["tableau"], k["debut"]) not in vues]
        for k, v, d in exemples:
            if k["nom"]:
                self.oui[k["nom"]].append((v, (d, d)))
            for n in k["refus"]:
                self.non[n].append((v, (d, d)))
        libres = [c for c in faits if id(c) not in self.de and c["complet"]]
        # Un appareil bien connu ne se vide pas pour une seule correction : si trop d'utilisations ressemblent
        # à celle qui est refusée, rien ne les distingue et la leçon ne vaut que pour elle.
        self.non = {n: L for n, L in self.non.items() if n in connus
                    and sum(self.jumeau(c, L) and self.proche(n, c) is not None for c in libres) <= 3 * len(L)}
        self.duree, self.courante = {}, {}
        for n in connus:
            ds = [d for _, (d, _) in self.oui.get(n, ())] or [
                c["fin"] - c["debut"] for c in libres if self.proche(n, c) is not None
                and not any(self.jumeau(c, L) for m, L in self.oui.items()
                            if m != n and (n in self.non or (m, n) not in self.issus))]
            ds.sort()                               # ses durées habituelles, sans les plus rares
            self.duree[n] = (ds[len(ds) // 10], ds[-1 - len(ds) // 10]) if ds else None
            self.courante[n] = statistics.median(ds) if len(ds) >= 5 else (durees or {}).get(n)

    def proche(self, n, c):
        return min((e for f in self.connus[n] if (e := pareil(f, c)) is not None), default=None)

    def jumeau(self, c, exemples):
        return c["complet"] and any((d := distance(c, *x)) is not None and d < self.JUMEAU for x in exemples)

    def candidats(self, c):
        """(écart, nom) des appareils possibles, du plus proche au plus lointain."""
        k, notes = self.de.get(id(c)), []
        for n, formes in self.connus.items():
            if k and n in k["refus"]:
                continue
            exemples = self.oui.get(n, [])
            if not k and self.jumeau(c, self.non.get(n, ())) and not self.jumeau(c, exemples):
                continue
            # Une pompe qui tourne 40 s ne tourne pas une heure, sauf si tout le reste colle : elle est alors bloquée.
            if self.courante[n] and c["fin"] - c["debut"] >= max(300, 8 * self.courante[n]) and not (k and k["nom"] == n) \
                    and min((e for f in formes if (e := pareil(f, c)) is not None), default=1) > 0.06:
                continue
            ds = [d for x in [*((f, self.duree[n]) for f in formes), *exemples] if (d := distance(c, *x)) is not None]
            if ds:
                notes.append((min(ds), n))
        notes.sort(key=lambda x: x[0])
        # Rien ne les distingue : une correction isolée ne prend pas les autres utilisations de l'appareil corrigé.
        for i, (d, n) in enumerate(notes[1:], 1):
            if d - notes[0][0] < 0.35 and (notes[0][1], n) in self.issus:
                return [notes.pop(i), *notes]
        return notes


def demarrages(cs):
    """Heures de démarrage des utilisations : les relances d'un même usage ne comptent qu'une fois."""
    return [local(s[0]["debut"]) for s in traces.salves(sorted(cs, key=lambda c: c["debut"]))]


def par_heure(notes, c, lecons, habitudes):
    """Entre des appareils que le signal ne sépare pas, celui dont c'est l'heure passe devant. Une correction garde le dernier mot."""
    duel = [x for x in notes if x[0] - notes[0][0] < 0.35]
    if len(duel) < 2 or any((a, b) in lecons.issus for _, a in duel for _, b in duel) or any(lecons.jumeau(c, lecons.oui.get(n, ())) for _, n in duel):
        return notes
    h = local(c["debut"])
    duel.sort(key=lambda x: x[0] - 0.2 * horaires.bonus(h, savoir.type_de(x[1]), habitudes.get(x[1])))
    return duel + notes[len(duel):]


def regrouper(faits, connus, tableau="", limites=None, faites=(), habitudes=None, durees=None):
    """Range les cycles sous un appareil nommé, sinon par signature.

    `limites` : instant à partir duquel un appareil n'est plus cherché dans ce signal.
    `connus` : nom -> signature, ou toutes ses formes [(signature, variable)] quand des doublons sont regroupés.
    `habitudes` : nom -> horaires déjà appris ; sinon ils le sont ici, sur les utilisations sans ambiguïté.
    `durees` : nom -> durée habituelle déjà connue, quand `faits` n'en montre pas assez.
    `faites` : corrections de l'utilisateur ; elles l'emportent, et apprennent à ne pas refaire la même erreur.
    """
    limites = limites or {}
    connus = {n: f if isinstance(f[0], tuple) else [(f, False)] for n, f in connus.items()}
    groupes = {nom: {"nom": nom, "v": f[0][0], "cycles": [], "connu": True} for nom, f in connus.items()}
    lecons, libres = Lecons(faits, connus, [k for k in faites if k["tableau"] == tableau], durees), []
    choix, nets = [], defaultdict(list)
    for c in faits:
        k = lecons.de.get(id(c))
        sur = k["nom"] if k and k["nom"] in groupes else None
        notes = [] if sur else [x for x in lecons.candidats(c) if c["debut"] < limites.get(x[1], float("inf"))]
        choix.append((c, k, sur, notes))
        if sur or notes and (len(notes) == 1 or notes[1][0] - notes[0][0] >= 0.35):
            nets[sur or notes[0][1]].append(c)
    apprises = {n: horaires.apprendre(demarrages(cs)) for n, cs in nets.items()}
    for n, g in groupes.items():
        g["habitude"] = apprises.get(n)
    for c, k, sur, notes in choix:
        notes = par_heure(notes, c, lecons, apprises if habitudes is None else habitudes)
        nom = sur or (notes[0][1] if notes else None)
        autre = notes[1][1] if len(notes) > 1 and abs(notes[1][0] - notes[0][0]) < 0.35 and (nom, notes[1][1]) not in lecons.issus else None
        (groupes[nom]["cycles"] if nom else libres).append({**c, "doute": autre, "corrige": bool(k)})
    amas = []
    for c in sorted(libres, key=lambda c: c["va"]):
        g = next((g for g in reversed(amas) if g["variable"] == bool(c.get("variable")) and pareil((g["v"], g["variable"]), c) is not None), None)
        if g is None:
            amas.append(g := {"nom": "", "v": c["v"], "cycles": [], "connu": False, "variable": bool(c.get("variable"))})
        g["cycles"].append(c)
        g["v"] = [statistics.median(x["v"][i] for x in g["cycles"]) for i in range(3)]
    for g in [g for g in amas if not g["variable"]]:        # la même machine, les fois où elle n'a pas changé de puissance
        m = next((m for m in amas if m["variable"] and len(g["cycles"]) <= len(m["cycles"]) and all(pareil((m["v"], True), c) is not None for c in g["cycles"])), None)
        if m and max(c["fin"] - c["debut"] for c in g["cycles"]) >= 600:
            m["cycles"] = sorted(m["cycles"] + g["cycles"], key=lambda c: c["debut"])
            amas = [x for x in amas if x is not g]
    return [{"variable": any(c.get("variable") for c in g["cycles"]), **g, "tableau": tableau} for g in [*groupes.values(), *amas] if g["cycles"]]


def resumer(g, depuis, faits=(), deduits=None, exclus=()):
    """Statistiques d'un groupe sur la période affichée. `faits`, `deduits` : ce que l'utilisateur sait de sa maison."""
    cs = [c for c in g["cycles"] if c["fin"] > depuis]
    if not cs:
        return None
    durees = [c["fin"] - c["debut"] for c in cs if c["complet"]] or [c["fin"] - c["debut"] for c in cs]
    heures = [0.0] * 24
    for c in cs:
        for t, part in decouper(max(depuis, c["debut"]), c["fin"], heure=True):
            heures[local(t).hour] += c["va"] * c.get("r", 1) * part / 3.6e6
    d = statistics.median(durees)
    non, oui = savoir.ecarter(faits, deduits or {}, g["v"], g["tableau"], len(actives(g["v"])), lambda a, b: ressemble(a, b, 0.15) is not None)
    non |= {t for t, n in exclus if n == len(actives(g["v"]))}
    pistes, sur, i = traces.deviner(g["v"], g["cycles"], local, non, oui)
    if est_pac(g["tableau"]) or est_piscine(g["tableau"]):      # le tableau en dit plus que la trace
        pistes, sur = [piste(g["v"], d, g["tableau"])], False
    elif g["variable"] and len(actives(g["v"])) == 3 and "pompe à chaleur" not in non:
        # Une borne pilotée change aussi de puissance selon le reste de la maison.
        pistes = [p for p in pistes if p in ("pompe à chaleur", "borne de recharge")] or ["pompe à chaleur"]
        sur = sur and pistes == ["borne de recharge"]
    pistes = pistes or ([] if non else [piste(g["v"], d)])      # une famille vague pourrait nommer ce qui vient d'être écarté
    indices = traces.expliquer(i, duree) + ([T("change de puissance en marche")] if g["variable"] else [])
    return {**g, "va": sum(g["v"]), "kwh": sum(heures), "nb": len(cs), "heures": heures, "duree": d,
            "piste": pistes[0] if pistes else "", "pistes": pistes, "sur": sur, "indices": indices, "poids": traces.poids(i, len(cs), non, oui), "phases": "+".join(str(i + 1) for i in actives(g["v"]))}


# Un tableau garde le nom choisi par l'utilisateur, dans sa langue.
MOTS_PAC = ("pompe à chaleur", "heat pump", "bomba de calor", "pompa di calore", "wärmepumpe", "тепловой насос", "热泵", "हीट पंप", "مضخة حرارية")
MOTS_PISCINE = ("piscine", "pool", "piscina", "schwimmbad", "бассейн", "泳池", "पूल", "مسبح")


def est_pac(nom):
    n = nom.lower()
    return ("pac" in n.split() or any(m in n for m in MOTS_PAC)) and not est_piscine(nom)


def est_piscine(nom):
    return any(m in nom.lower() for m in MOTS_PISCINE)


def piste(v, duree, tableau=""):
    va, ph = sum(v), actives(v)
    if est_pac(tableau):
        return "résistance d'appoint" if va >= 4000 else "compresseur ou eau chaude"
    if est_piscine(tableau):
        return "filtration" if va < 1500 and duree >= 3600 else "PAC piscine" if duree >= 3600 else "plancha ou traitement"
    if len(ph) == 3:
        return "borne de recharge" if va >= 3000 and duree >= 1800 else "moteur triphasé, comme un forage"
    if va >= 3000 and duree >= 3600:
        return "borne de recharge ou gros chauffage"
    if duree >= 3600:
        return "chauffage, clim ou ballon" if va >= 1000 else "pompe ou clim"
    return "four, plaque ou machine" if va >= 1500 else "pompe ou petit électroménager"


def anormal(g, c):
    """Cycle en cours depuis bien plus longtemps que d'habitude."""
    if g["variable"] or savoir.type_de(g["nom"]) == "pompe à chaleur":      # par grand froid, elle peut chauffer des heures
        return False
    if any(x["complet"] and c["debut"] < x["debut"] and x["fin"] < c["fin"] for x in g["cycles"]):
        return False                                # il aurait tourné deux fois à la fois : c'est son arrêt qu'on a manqué
    finis = [x["fin"] - x["debut"] for x in g["cycles"] if x["complet"]]
    return (c["en_cours"] and len(finis) >= 3
            and c["fin"] - c["debut"] > max(1800, 3 * statistics.median(finis), 1.2 * max(finis)))


def tourne_encore(signal, c, maintenant):
    """Une utilisation en cours à la fin de l'analyse l'est-elle toujours ? `signal` : les mesures depuis."""
    dernier = None

    def suivre():
        nonlocal dernier
        for p in signal:
            dernier = p or dernier
            yield p
    # Une machine à puissance variable baisse sans s'arrêter : seul un niveau très bas dit qu'elle est éteinte.
    arret = any(m and sum(m[1]) < 0 and not c["variable"] and ressemble([-x for x in m[1]], c["v"], 0.2) is not None for m in marches(suivre()))
    bas = 0.25 if c["variable"] else 0.7
    return not arret and dernier is not None and maintenant - dernier[0] <= TROU and all(dernier[2][i] >= bas * c["v"][i] for i in actives(c["v"]))


def en_marche(db, maintenant, heures=24, habitudes=None, longs=(), durees=None):
    """Ce qui tourne à cet instant, relu sur les dernières heures : (tableau, appareil ou None, utilisation). `habitudes` : {tableau: {nom: horaires}}, `durees` : {tableau: {nom: s}}.

    `longs` : (tableau, groupe, utilisation) en cours d'après la dernière analyse, pour ce qui a démarré avant ces quelques heures.
    """
    fin = int(maintenant) + 1
    debut = fin - heures * 3600
    noms = [n for n, in db.execute("SELECT DISTINCT tableau FROM tableaux WHERE ts>=? AND ts<? ORDER BY tableau", (debut, fin))]
    declares = [(nom, x["formes"], x["lieu"] or MAISON) for nom, x in appareils.lire(db).items()]
    faites, out = appareils.corrigees(db), []
    for n in ["", *noms]:
        signal = grille(db, debut, fin, n) if n else residu(db, debut, fin, noms) if noms else grille(db, debut, fin)
        faits = [c for c in cycles(signal) if c["en_cours"] and maintenant - c["fin"] <= TROU]
        connus = {a: v for a, v, lieu in declares if (lieu == n if n else lieu not in noms)}
        for t, g, c in longs:
            if t == n and c["debut"] < debut + 60 and maintenant - c["fin"] < 86400:
                a = int(c["fin"]) - 120
                if tourne_encore(grille(db, a, fin, n) if n else residu(db, a, fin, noms) if noms else grille(db, a, fin), c, maintenant):
                    out.append((n, g if g["connu"] else None, {**c, "fin": fin, "kwh": c["va"] * (fin - c["debut"]) / 3.6e6}))
        out += [(n, g if g["connu"] else None, c) for g in regrouper(faits, connus, n, faites=faites, habitudes=(habitudes or {}).get(n, {}), durees=(durees or {}).get(n)) for c in g["cycles"]]
    return sorted(out, key=lambda x: -x[2]["va"])


# ---------------------------------------------------------------- assistant d'identification

def niveau(points, t):
    """Palier du signal juste avant l'instant t."""
    pts = [p for p in points if p is not None and p[0] <= t]
    if not pts or t - pts[-1][0] > TROU:
        raise ValueError("les mesures sont interrompues, réessaie quand le direct fonctionne")
    return resume([p for p in pts if p[0] >= t - 12] or pts[-1:]), pts[-1][3]


def moyenne(points, t, duree=20):
    """Total et phases moyens sur les dernières secondes, et agitation du total : de quoi voir plus petit qu'un ampère."""
    pts = [p for p in points if p is not None and t - duree <= p[0] <= t] or [p for p in points if p is not None and p[0] <= t][-1:]
    totaux = [p[1] for p in pts]
    return statistics.mean(totaux), [statistics.mean(p[2][i] for p in pts) for i in range(3)], statistics.pstdev(totaux)


def petit_saut(points, temps, eteint):
    """Petit appareil sur un Linky en ampères entiers : (VA par phase ou None, seuil visible, phase sûre ou non)."""
    a, m, b = (moyenne(points, t) for t in temps)
    seuil = max(30, 2 * max(a[2], m[2], b[2]))
    s = 1 if eteint else -1
    x, y = s * (m[0] - a[0]), s * (m[0] - b[0])
    if min(x, y) < seuil or abs(x - y) > max(25, 0.35 * max(x, y)):
        return None, seuil, False
    d = [s * (m[1][i] - (a[1][i] + b[1][i]) / 2) for i in range(3)]
    fort = max(range(3), key=lambda i: d[i])
    return [(x + y) / 2 if i == fort else 0.0 for i in range(3)], seuil, d[fort] >= 60 and d[fort] >= 2 * sorted(d)[1]


def identifier_petit(db, temps, tableaux):
    """Une lumière ou un petit appareil : éteint, allumé, éteint... trois fois de suite, pour que le hasard se compense.

    Essayé sur le signal d'une vraie maison : 40 VA vus huit fois sur dix, moins d'une fausse détection sur cent.
    """
    points = list(residu(db, temps[0] - 200, temps[-1] + 1, tableaux))
    niveau(points, temps[-1])                       # refuse des mesures interrompues
    m = [moyenne(points, t, 15) for t in temps]
    ecarts = [(m[i][0] - (m[i - 1][0] + m[i + 1][0]) / 2, [m[i][1][k] - (m[i - 1][1][k] + m[i + 1][1][k]) / 2 for k in range(3)])
              for i in range(1, len(m), 2)]
    sauts = [e for e, _ in ecarts]
    va_, doute = statistics.mean(sauts), 3 * max(4, statistics.stdev(sauts) / len(sauts) ** 0.5)
    if min(sauts) <= 0 or va_ < max(20, doute):
        return {"etat": "rien", "limite": max(30, doute)}
    d = [statistics.mean(p[k] for _, p in ecarts) for k in range(3)]
    fort = max(range(3), key=lambda k: d[k])
    sure = d[fort] >= min(60, va_ / 2) and d[fort] >= 2 * sorted(d)[1]
    return {"etat": "trouve", "tableau": "", "v": [va_ if k == fort else 0.0 for k in range(3)], "va": va_,
            "phases": str(fort + 1) if sure else "", "suivi": False}


def saut(bas, haut, exact):
    """Puissance ajoutée entre deux paliers, par phase ; None si elle est trop faible."""
    d, total = [y - x for x, y in zip(bas[1], haut[1])], haut[0] - bas[0]
    if total < (40 if exact else VOLT):
        return None
    mini = max(25 if exact else VOLT / 2, 0.25 * max(d))
    v = [x if x >= mini else 0.0 for x in d]
    if not any(v):
        return None
    return v if exact else [x * total / sum(v) for x in v]


def identifier(db, temps, tableaux, eteint=False):
    """Cherche ce qui s'est arrêté puis remis en marche.

    `temps` : instants où l'appareil tournait, était éteint, puis tournait de nouveau.
    `eteint` : l'inverse, il était éteint, tournait, puis était éteint de nouveau.
    """
    if len(temps) > 3:
        if not all(0 < b - a <= 600 for a, b in zip(temps, temps[1:])):
            raise ValueError("étapes incohérentes")
        r = identifier_petit(db, temps, tableaux)
        if r.get("va", 0) < SEUIL:
            return r
        temps = temps[:3]                           # pas si petit : la méthode habituelle connaît les phases et les tableaux
    marche, arret, reprise = temps
    if not marche < arret < reprise <= marche + 3600:
        raise ValueError("étapes incohérentes")
    trouves, douteux, limite = [], False, 40
    for n in [*tableaux, None]:
        a, b = marche - 200, reprise + 1
        points = list(grille(db, a, b, n) if n else residu(db, a, b, tableaux))
        try:
            (haut, e1), (bas, e2), (haut2, e3) = (niveau(points, t) for t in temps)
        except ValueError:
            if n:                                   # un capteur en panne n'empêche pas de chercher ailleurs
                continue
            raise
        exact = e1 and e2 and e3
        x, y = (saut(haut, bas, exact), saut(haut2, bas, exact)) if eteint else (saut(bas, haut, exact), saut(bas, haut2, exact))
        if x and y and actives(x) == actives(y) and abs(sum(x) - sum(y)) <= max(40, 0.3 * max(sum(x), sum(y))):
            trouves.append({"tableau": n or "", "v": [(i + j) / 2 for i, j in zip(x, y)]})
        elif (x and sum(x) >= SEUIL) or (y and sum(y) >= SEUIL):
            douteux = True
        elif not (x or y or exact or n):
            v, limite, sure = petit_saut(points, temps, eteint)
            if v:
                trouves.append({"tableau": "", "v": v, "sure": sure})
    trouves.sort(key=lambda f: -sum(f["v"]))
    if not trouves:
        return {"etat": "instable" if douteux else "rien", "limite": limite}
    if len(trouves) > 1 and sum(trouves[1]["v"]) > 0.3 * sum(trouves[0]["v"]):
        return {"etat": "plusieurs"}
    f = trouves[0]
    va_ = sum(f["v"])
    return {**f, "etat": "trouve", "va": va_, "phases": "+".join(str(i + 1) for i in actives(f["v"])) if f.get("sure", True) else "", "suivi": va_ >= SEUIL}


# ---------------------------------------------------------------- prix

def quart(ts):
    d = local(ts)
    return d.hour * 4 + d.minute // 15


def prix_moyen(table, a, b):
    if not table:
        return 0.0
    points = range(int(a), max(int(a) + 1, int(b)), 900)
    return sum(table.a(t) for t in points) / len(points)


# ---------------------------------------------------------------- énergie par jour

class Cumul:
    """Laisse passer un signal en cumulant énergie, coût et couverture par jour."""

    def __init__(self, table):
        self.table, self.kwh, self.cout, self.vus = table, defaultdict(float), defaultdict(float), defaultdict(int)
        self.periodes = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))    # jour -> période du forfait -> kWh, €
        self.niveaux, self.profil, self.exact, self.dernier = defaultdict(lambda: array("d")), [[0.0] * 4 for _ in range(24)], True, None

    def suivre(self, points):
        cle = jour = h = periode = None
        prix, pas = 0.0, 60 if self.table and self.table.fixe is None else 900      # le Linky bascule parfois à 22 h 38
        for p in points:
            if p is not None:
                if p[0] // pas != cle:          # les changements d'heure tombent sur un quart d'heure
                    cle, d = p[0] // pas, local(p[0])
                    jour, h = d.date().isoformat(), d.hour
                    prix = self.table.a(p[0]) if self.table else 0.0
                    periode = self.periodes[jour][self.table.situation(p[0])] if pas == 60 else None
                k = p[4] * PAS / 3.6e6
                self.kwh[jour] += k
                self.cout[jour] += k * prix
                if periode is not None:
                    periode[0] += k
                    periode[1] += k * prix
                self.vus[jour] += PAS
                r, q = self.profil[h], p[2]
                r[0] += q[0]
                r[1] += q[1]
                r[2] += q[2]
                r[3] += 1
                if p[0] % 30 == 0:
                    self.niveaux[jour].extend((p[0], p[1]))
                self.exact = self.exact and p[3]
                self.dernier = p[0]
            yield p

    def lire(self, points):
        for _ in self.suivre(points):
            pass
        return self


def veilles(db, niveaux, faits, index=True):
    """Ce qui tourne en permanence, jour par jour : ({jour: VA}, {jour: W par VA}).

    Lu la nuit, quand aucun appareil ne marche. Si le chauffage a tourné toute la nuit, le reste de la journée le dit.
    Ce qui est resté allumé sans être reconnu compte : c'est justement ce qu'il faut signaler.
    """
    pris = sorted((c["debut"] - 30, c["fin"] + 60) for c in faits if not c["en_cours"] or c["variable"] or len(actives(c["v"])) == 3 and c["fin"] - c["debut"] < 6 * 3600)
    fond, rapport, i, libre = {}, {}, 0, float("-inf")
    for j in sorted(niveaux):
        x, calmes = niveaux[j], []
        for t, w in zip(x[::2], x[1::2]):
            while i < len(pris) and pris[i][0] <= t:
                libre, i = max(libre, pris[i][1]), i + 1
            if t >= libre:
                calmes.append((t, w))
        nuit = [(t, w) for t, w in calmes if 1 <= local(t).hour < 5]
        calmes = nuit if len(nuit) >= 120 else calmes
        if len(calmes) < 120:                       # moins d'une heure : rien de sûr
            continue
        fond[j] = statistics.quantiles([w for _, w in calmes], n=10)[0]
        if not index:
            continue
        suites, wh, vah = [], 0, 0
        for t, w in calmes:
            if suites and t - suites[-1][-1][0] == 30:
                suites[-1].append((t, w))
            else:
                suites.append([(t, w)])
        for s in suites:
            if len(s) >= 20:
                bornes = [db.execute("SELECT idx FROM mesures WHERE ts<=? AND idx IS NOT NULL ORDER BY ts DESC LIMIT 1", (t,)).fetchone() for t in (s[0][0], s[-1][0])]
                if all(bornes) and bornes[1][0] >= bornes[0][0]:
                    wh += bornes[1][0] - bornes[0][0]
                    vah += sum(w for _, w in s[:-1]) * 30 / 3600
        if wh and vah:
            rapport[j] = min(1, wh / vah)
    return fond, rapport


def par_index(db, debut, fin, tableau=None, flux=None):
    """kWh par jour d'après le compteur d'énergie, insensible aux petites coupures."""
    table, filtre, args = ("mesures", "", ()) if tableau is None else ("tableaux", "tableau=? AND", (tableau,))
    col = "idx"
    if flux:
        table, filtre, args, col = "flux", "nom=? AND", flux[:1], {"plus": "plus", "moins": "moins"}[flux[1]]

    def a(t):
        l = db.execute(f"SELECT ts,{col} FROM {table} WHERE {filtre} ts<=? AND {col} IS NOT NULL ORDER BY ts DESC LIMIT 1", (*args, t)).fetchone()
        return l[1] if l and t - l[0] <= 600 else None
    out, t = {}, debut
    while t < fin:
        suite = minuit(t, 1)
        x, y = a(t), a(min(suite, fin))
        if x is None and y is not None and not out:     # premier jour : compté depuis la première mesure
            l = db.execute(f"SELECT ts,{col} FROM {table} WHERE {filtre} {col} IS NOT NULL ORDER BY ts LIMIT 1", args).fetchone()
            x = l[1] if t <= l[0] < suite else None
        if x is not None and y is not None and y >= x:
            out[jour_de(t)] = (y - x) / 1000
        t = suite
    return out


def par_flux(db, debut, fin, table):
    """kWh de chaque jour : produit, chargé, déchargé, acheté, injecté, et coût de l'achat."""
    out = defaultdict(lambda: defaultdict(float))
    sens = {"production": ("produit", None), "batterie": ("decharge", "charge"), "reseau": ("achete", "injecte")}
    for nom, genre in db.execute("SELECT DISTINCT nom,genre FROM flux WHERE ts>=? AND ts<?", (debut, fin)).fetchall():
        plus, moins = sens[genre]
        somme = defaultdict(lambda: [0.0, 0.0, 0.0])
        lignes = db.execute("SELECT ts,w FROM flux WHERE nom=? AND ts>=? AND ts<? ORDER BY ts", (nom, debut, fin)).fetchall()
        for (a, w), (b, _) in zip(lignes, lignes[1:]):
            k, s = w * min(b - a, TROU) / 3.6e6, somme[jour_de(a)]
            s[k < 0] += abs(k)
            s[2] += max(0, k) * (table.a(a) if table else 0)
        index = [par_index(db, debut, fin, flux=(nom, c)) for c in ("plus", "moins")]
        for j, (x, y, cout) in somme.items():       # l'index du capteur survit aux coupures
            vrai = index[0].get(j, x)
            out[j][plus] += vrai
            if moins:
                out[j][moins] += index[1].get(j, y)
            if genre == "reseau":
                out[j]["cout"] += cout * (vrai / x if x else 1)
    return out


def energie(ici, genres, moyen):
    """Bilan de la production sur la période affichée ; None sans panneaux, batterie ni injection."""
    s = {k: sum(j["flux"].get(k, 0) for j in ici) for k in ("produit", "charge", "decharge", "injecte")}
    produit = bool({"production", "batterie"} & set(genres))
    if not produit and not s["injecte"]:
        return None
    out = {**s, "complet": produit and "reseau" in genres, "batterie": "batterie" in genres, "production": "production" in genres,
           "par_jour": [j["flux"].get("produit", 0) for j in ici]}
    if out["complet"]:
        conso, achat = sum(j["kwh"] for j in ici), sum(j["achete"] for j in ici)
        out.update(garde=max(0, s["produit"] - s["injecte"]), autonomie=max(0, 1 - achat / conso) if conso else 0,
                   evite=max(0, conso - achat) * moyen if moyen else None)
    return out


def par_periode(linky, ici):
    """Ce que la maison achète dans chaque période du forfait : [jour, niveau, kWh, €], recalé sur le compteur."""
    out = defaultdict(lambda: [0.0, 0.0])
    for j in ici:
        d = linky.periodes.get(j["jour"], {})
        total = sum(k for k, _ in d.values())
        for p, (k, c) in d.items():
            f = j["achete"] / total if total else 0
            out[p][0] += k * f
            out[p][1] += c * f
    return [{"jour": p[0], "niveau": p[1], "kwh": k, "cout": c} for p, (k, c) in sorted(out.items(), key=lambda x: -x[1][0])]


def jour_de(ts):
    return local(ts).date().isoformat()


# ---------------------------------------------------------------- puissance réelle

def reels(db, faits):
    """Puissance réelle de chaque utilisation, en W dans `w`, lue sur l'index du Linky juste avant, pendant et juste après.

    Le signal est en VA, la facture en Wh. Une voiture paie presque tout ce qu'elle prend, des veilles la moitié :
    un seul rapport pour toute la maison ferait payer aux unes ce que consomme l'autre.
    """
    limites, autour = sorted({t for c in faits for t in (c["debut"], c["fin"])}), 600
    faits = sorted(faits, key=lambda c: c["debut"])
    debuts = [c["debut"] for c in faits]

    def pente(a, b):
        """(W, erreur en W) entre deux instants, ou None : l'index avance de 1 Wh à la fois."""
        if b - a < 15:
            return None
        x = db.execute("SELECT ts,idx FROM mesures WHERE ts>=? AND ts<=? AND idx IS NOT NULL ORDER BY ts LIMIT 1", (a, b)).fetchone()
        y = db.execute("SELECT ts,idx FROM mesures WHERE ts>=? AND ts<=? AND idx IS NOT NULL ORDER BY ts DESC LIMIT 1", (a, b)).fetchone()
        if not x or y[0] - x[0] < max(15, 0.5 * (b - a)) or y[1] < x[1]:
            return None
        return (y[1] - x[1]) * 3600 / (y[0] - x[0]), 3600 / (y[0] - x[0])

    def avant(t, mini=0):                           # de la dernière marche d'un autre appareil jusqu'à t
        i = bisect.bisect_left(limites, t)
        return pente(max(mini, t - autour, limites[i - 1] if i else 0) + PAS, t - PAS)

    def apres(t, maxi=float("inf")):
        i = bisect.bisect_right(limites, t)
        return pente(t + PAS, min(maxi, t + autour, limites[i] if i < len(limites) else maxi) - PAS)

    for c in faits:
        a, b, c["w"] = c["debut"], c["fin"], None
        bords = [(avant(a), apres(a, b))] + ([(apres(b), avant(b, a))] if c["complet"] else [])
        if c.get("variable"):                       # sa puissance change : toute la marche compte, moins ce qui a tourné en même temps
            hors = [x[0] for x in bords if x[0]]
            tout = pente(a, b)
            if hors and tout:
                autres = sum((min(b, o["fin"]) - o["debut"]) * o["va"] for o in faits[bisect.bisect_right(debuts, a):bisect.bisect_left(debuts, b)]) / (b - a)
                # La moins chargée des deux : juste après son arrêt, la machine finit souvent de ralentir.
                notes = [(tout[0] - autres - min(x[0] for x in hors), tout[1] + max(x[1] for x in hors))]
            else:
                notes = []
        else:
            notes = [(y[0] - x[0], x[1] + y[1]) for x, y in bords if x and y]
        notes = [(w, e) for w, e in notes if e <= 0.25 * c["va"]]
        if notes:
            w = sum(w / e ** 2 for w, e in notes) / sum(1 / e ** 2 for _, e in notes)
            # Au-delà, autre chose a bougé en même temps. Les VA d'une machine variable, lus sur sa phase la plus calme, sont un minimum.
            if 0.2 * c["va"] <= w <= (1.8 if c.get("variable") else 1.5) * c["va"]:
                c["w"] = w


def peser(g):
    """Rapport entre puissance réelle et VA d'un appareil, d'après toutes ses utilisations mesurées ; `r` manque sinon.

    Il dépasse 1 quand les veilles et l'appareil se compensent : le compteur montre alors moins de VA que l'appareil n'en prend.
    """
    notes = sorted((c["w"] / c["va"], min(3600, c["fin"] - c["debut"])) for c in g["cycles"] if c.get("w"))
    if not notes:
        return
    moitie, somme = sum(p for _, p in notes) / 2, 0
    for milieu, p in notes:
        somme += p
        if somme >= moitie:
            break
    for c in g["cycles"]:
        c["r"] = min(1.8 if g.get("variable") else 1.5, c["w"] / c["va"] if g.get("variable") and c.get("w") else milieu)
        c["kwh"] = c["va"] * c["r"] * (c["fin"] - c["debut"]) / 3.6e6


# ---------------------------------------------------------------- analyse

def lire_signaux(db, jours, maintenant, table):
    """Partie longue : relit les mesures et repère les cycles, sans rien savoir des noms d'appareils."""
    fin = int(maintenant) + 1 if maintenant else int(datetime.now().timestamp()) + 1
    debut = minuit(fin, -2 * jours)
    if table:
        table.situer(db, debut, fin)
    noms = [n for n, in db.execute("SELECT DISTINCT tableau FROM tableaux WHERE ts>=? AND ts<? ORDER BY tableau", (debut, fin))]
    linky, maison, tabs = Cumul(table), Cumul(table), {}
    for n in noms:
        c = Cumul(table)
        # Un « cycle » de plus d'un jour est la dérive d'un appareil à puissance variable.
        courts = [x for x in cycles(c.suivre(grille(db, debut, fin, n))) if x["fin"] - x["debut"] < 86400]
        premier, = db.execute("SELECT min(ts) FROM tableaux WHERE tableau=?", (n,)).fetchone()
        tabs[n] = {"cumul": c, "index": par_index(db, debut, fin, n), "premier": premier, "cycles": courts}
    if noms:
        linky.lire(grille(db, debut, fin))
        faits = cycles(maison.suivre(residu(db, debut, fin, noms)))
    else:
        faits = cycles(linky.suivre(grille(db, debut, fin)))
        maison = linky
    seul = not noms and not sources(db, debut, fin)     # l'index doit compter toute la maison, et elle seule
    if seul:
        reels(db, faits)
    fonds = veilles(db, maison.niveaux, faits, seul)
    maison.niveaux.clear()
    linky.niveaux.clear()
    return {"fonds": fonds, "debut": debut, "fin": fin, "noms": noms, "linky": linky, "maison": maison, "tabs": tabs, "cycles": faits}


def analyser(db, jours=30, maintenant=None, prix=None, signaux=None):
    """Analyse les `jours` derniers jours et les compare aux `jours` précédents.

    `signaux` évite de relire les mesures quand seuls des noms ou des tableaux ont changé.
    """
    table = tarif(prix)
    # 1. Le Linky, puis chaque tableau, puis ce qui reste une fois les tableaux retirés.
    x = signaux or lire_signaux(db, jours, maintenant, table)
    debut, fin, noms, tabs, faits = x["debut"], x["fin"], x["noms"], x["tabs"], x["cycles"]
    if table and signaux:
        table.situer(db, debut, fin)
    courant = minuit(fin, -jours)
    maison = copy.deepcopy(x["maison"])             # les totaux du Linky sont complétés plus bas
    linky = maison if x["maison"] is x["linky"] else copy.deepcopy(x["linky"])
    declares = {nom: (x["formes"], x["lieu"] or MAISON) for nom, x in appareils.lire(db).items()}
    groupes, faites = [], appareils.corrigees(db)
    for n in noms:
        groupes += regrouper(tabs[n]["cycles"], {a: v for a, (v, lieu) in declares.items() if lieu == n}, n, faites=faites)

    refait = defaultdict(float)
    for a, b, wh, src in db.execute("SELECT debut,fin,wh,source FROM reconstitue WHERE debut>=? AND debut<?", (debut, fin)):
        for t, s in decouper(a, b):
            j, k = jour_de(t), wh * s / (b - a) / 1000
            refait[j] += k
            linky.kwh[j] += k
            linky.cout[j] += k * prix_moyen(table, t, t + s)
            linky.vus[j] += s if src == "historique" else 0   # sans historique, la répartition reste inconnue

    # 2. La voiture : sessions de charge, et leur trace retirée des appareils à identifier.
    kwh, cout = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    sessions = db.execute("SELECT debut,fin,kwh FROM sessions WHERE fin>? AND debut<?", (debut, fin)).fetchall()
    for a, b, k in sessions:
        for t, s in decouper(a, b):
            if t >= debut:
                part = k * s / max(1, b - a)
                kwh[VOITURE][jour_de(t)] += part
                cout[VOITURE][jour_de(t)] += part * prix_moyen(table, t, t + s)
    # Un four allumé pendant la charge reste un four : seules les fortes puissances sont celles de la voiture.
    faits = [c for c in faits if c["va"] < 1300 or not any(
        min(b, c["fin"]) - max(a, c["debut"]) > 0.7 * (c["fin"] - c["debut"])
        and c["va"] >= 0.3 * k * 3.6e6 / max(1, b - a) for a, b, k in sessions)]
    # Un appareil d'un tableau mesuré n'est cherché ici que pour la période d'avant le capteur,
    # sauf si le capteur ne l'a jamais vu : il est alors sans doute rattaché au mauvais tableau.
    vus = {g["nom"] for g in groupes if g["connu"]}
    limites = {a: tabs[lieu]["premier"] for a, (_, lieu) in declares.items() if a in vus}
    groupes += regrouper(faits, {a: v for a, (v, _) in declares.items()}, "", limites, faites)
    for g in groupes:
        peser(g)
        g["lieu"] = g["tableau"] or (declares[g["nom"]][1] if g["connu"] else MAISON)
        g["ailleurs"] = (g["connu"] and not g["tableau"] and g["lieu"] in noms and g["nom"] not in vus
                         and any(c["debut"] > tabs[g["lieu"]]["premier"] for c in g["cycles"]))
    groupes.sort(key=lambda g: -sum(c["kwh"] for c in g["cycles"]))
    libres = 0
    for g in groupes:
        if not g["connu"]:
            libres += 1
            g["nom"] = f"G{libres}"

    # 3. Répartition jour par jour ; la somme des postes est le total du compteur.
    totaux = par_index(db, debut, fin)
    flux = par_flux(db, debut, fin, table)
    solaire = bool(sources(db, debut, fin))
    genres = {g for g, in db.execute("SELECT DISTINCT genre FROM flux WHERE ts>=? AND ts<?", (courant, fin))}
    vides, rapport = x["fonds"]
    fond_ref = statistics.median(vides.values()) if vides else 0
    brut = defaultdict(lambda: defaultdict(float))      # estimations en VA des appareils de la maison
    bprix = defaultdict(lambda: defaultdict(float))
    pese = defaultdict(lambda: [0.0, 0.0])          # part de ces VA dont la puissance réelle est mesurée : [VA, W], en kWh par jour
    for g in groupes:
        if g["tableau"] or (g["nom"] == VOITURE and sessions):
            continue
        for c in g["cycles"]:
            for t, s in decouper(c["debut"], c["fin"]):
                k, j = c["va"] * s / 3.6e6, jour_de(t)
                if "r" in c:
                    pese[j][0] += k
                    k *= c["r"]
                    pese[j][1] += k
                n = g["nom"], "r" in c
                brut[n][j] += k
                bprix[n][j] += k * prix_moyen(table, t, t + s)
    temps = dict(db.execute("SELECT jour,t FROM temperatures"))
    journees = []
    for j in sorted(linky.kwh):
        moyen = linky.cout[j] / linky.kwh[j] if linky.kwh[j] else 0
        total = achete = totaux.get(j, linky.kwh[j])
        ratio, x = 1, flux.get(j, {})
        if solaire and "achete" in x:                 # une part de la consommation n'est pas achetée
            achete = totaux.get(j, x["achete"])
            total = max(0, achete + x.get("produit", 0) + x.get("decharge", 0) - x.get("charge", 0) - x.get("injecte", 0))
            paye = x["cout"] * (achete / x["achete"] if x["achete"] else 1)
            ratio = min(1, paye / (total * moyen)) if total * moyen else 1
        moyen *= ratio                              # chaque appareil profite du soleil à part égale, jour par jour
        partiel = j == jour_de(fin) or linky.vus[j] < 23 * 3600 * 0.98
        complet = not partiel
        reste, reste_cout = total, total * moyen
        for n, x in tabs.items():
            c = x["cumul"]
            k = min(reste, x["index"].get(j, c.kwh[j]))
            p = c.cout[j] / c.kwh[j] * ratio if c.kwh[j] else moyen
            kwh[n][j], cout[n][j] = k, min(k * p, reste_cout)       # sous des panneaux, un circuit peut paraître plus cher que le jour
            reste, reste_cout = reste - k, reste_cout - cout[n][j]
            pose = jour_de(x["premier"]) < j
            complet = complet and pose and (j in x["index"] or c.vus[j] >= 0.95 * linky.vus[j])
        cout[VOITURE][j] *= ratio
        # Le signal est en VA, le compteur en Wh : on recale les estimations sur le compteur.
        facteur = min(1.05, max(0.4, reste / maison.kwh[j])) if maison.kwh[j] else 1
        flou = maison.kwh[j] - pese[j][0]
        if pese[j][0] and flou > 0.05:              # ce qui est mesuré est juste : le recalage ne porte que sur le reste
            facteur = min(1.05, max(0.3, (reste - pese[j][1]) / flou))
        if kwh[VOITURE][j] > reste:
            cout[VOITURE][j] *= reste / kwh[VOITURE][j]
            kwh[VOITURE][j] = reste
        cout[VOITURE][j] = min(cout[VOITURE][j], reste_cout)
        reste, reste_cout = reste - kwh[VOITURE][j], reste_cout - cout[VOITURE][j]
        estimes = {}
        for (n, vrai), d in brut.items():
            if d[j]:
                e, x = 1 if vrai else facteur, estimes.get(n, (0, 0))
                estimes[n] = x[0] + d[j] * e, x[1] + bprix[n, vrai][j] * e * ratio
        f = min(vides.get(j, fond_ref), 1.3 * fond_ref) * maison.vus[j] / 3.6e6 * rapport.get(j, facteur)
        estimes[FOND] = (f, f * ratio * (statistics.mean(table) if table else 0))
        somme = sum(k for k, _ in estimes.values())
        ajuste = min(1, reste / somme) if somme else 1
        somme_cout = sum(p for _, p in estimes.values()) * ajuste
        rabais = max(0, reste_cout) / somme_cout if somme_cout > max(0, reste_cout) else 1    # jamais plus que le total du jour
        for n, (k, p) in estimes.items():
            kwh[n][j], cout[n][j] = k * ajuste, p * ajuste * rabais
            reste, reste_cout = reste - k * ajuste, reste_cout - cout[n][j]
        kwh[RESTE][j], cout[RESTE][j] = max(0, reste), max(0, reste_cout)
        journees.append({"jour": j, "kwh": total, "cout": total * moyen, "index": j in totaux, "refait": refait[j],
                         "voiture": kwh[VOITURE][j], "partiel": partiel, "complet": complet, "temp": temps.get(j),
                         "achete": achete, "flux": dict(flux.get(j, {}))})

    # 4. Lecture : classement, variations, climat, points à vérifier.
    d0 = jour_de(courant)
    ici, avant = [j for j in journees if j["jour"] >= d0], [j for j in journees if j["jour"] < d0]
    faits_maison = savoir.lire(db)
    deduits = savoir.appris({n: len(actives(f[0][0])) for n, (f, _) in declares.items()}, faits_maison)
    affiches = [r for g in groupes if (r := resumer(g, courant, faits_maison, deduits))]
    if exclus := savoir.trancher([(r["pistes"], len(actives(r["v"])), r["poids"]) for r in affiches if not r["connu"]]):
        affiches = [r if r["connu"] else resumer(g, courant, faits_maison, deduits, exclus)
                    for g, r in ((next(g for g in groupes if g["nom"] == r["nom"] and g["connu"] == r["connu"] and g["tableau"] == r["tableau"]), r) for r in affiches)]
    duree_vue = sum(linky.vus[j["jour"]] for j in ici) / 86400
    for g in affiches:
        g["petit"] = petit(g, duree_vue)
        if g["petit"]:                              # un seul poste pour tous ; chacun garde sa fiche
            for d in (kwh, cout):
                for j, x in d.pop(g["nom"], {}).items():
                    d[PETITS][j] += x
    r = {"debut": courant, "fin": fin, "jours": ici, "groupes": affiches, "fond": fond_ref, "fonds": vides,
         "exact": linky.exact, "derniere": linky.dernier, "tableaux": noms, "prix": bool(table),
         "nb": max([i + 1 for l in linky.profil for i in range(3) if l[i]], default=1)}
    r["postes"] = classer(kwh, cout, ici, avant, noms, affiches, bool(sessions))
    r["par_jour"] = {p["nom"]: [kwh[p["nom"]][j["jour"]] for j in ici] for p in r["postes"]}
    r["cout_par_jour"] = {p["nom"]: [cout[p["nom"]][j["jour"]] for j in ici] for p in r["postes"]}
    r["variations"] = variations(kwh, ici, r["postes"])
    r["climat"] = climat(kwh, avant + ici, noms)
    achat = sum(j["achete"] for j in ici)
    r["energie"] = energie(ici, genres, sum(j["cout"] for j in ici) / achat if table and achat else None)
    r["periodes"] = par_periode(linky, ici) if table else []
    vus = sum(maison.vus[j["jour"]] for j in ici)
    r["fond_w"] = sum(kwh[FOND][j["jour"]] for j in ici) * 3.6e6 / vus if vus else 0       # en W, comme sur la facture
    r["constats"] = constats(r, table, kwh, cout, sessions)
    r["lieux"] = par_lieu(r["postes"], affiches, noms)
    presents = {g["nom"] for g in affiches}
    r["absents"] = [{"nom": n, "v": f[0][0], "lieu": lieu} for n, (f, lieu) in declares.items() if n not in presents]
    r["alertes"] = [c["texte"] for c in r["constats"] if c["urgent"]]
    r["bilan"] = bilan(r)
    return r


def classer(kwh, cout, ici, avant, tableaux, groupes, sessions):
    js, plein = [j["jour"] for j in ici], [j["jour"] for j in ici if j["complet"]]
    passe = [j["jour"] for j in avant if j["complet"]]
    total = sum(j["kwh"] for j in ici) or 1
    total_cout = sum(j["cout"] for j in ici)
    par_nom, out = {g["nom"]: g for g in groupes if not g["tableau"]}, []
    for n in list(kwh):
        k, c = sum(kwh[n][j] for j in js), sum(cout[n][j] for j in js)
        if k < 0.05:
            continue
        g = par_nom.get(n)
        genre = ("mesuré" if n in tableaux else "sessions" if n == VOITURE and sessions else
                 "permanent" if n == FOND else "reste" if n == RESTE else "petits" if n == PETITS else "reconnu" if g and g["connu"] else "à nommer")
        out.append({
            "nom": n, "genre": genre, "kwh": k, "cout": c, "part": c / total_cout if total_cout else k / total,
            "piste": g["piste"] if g and not g["connu"] else None,
            "jour": statistics.mean(kwh[n][j] for j in plein) if plein else None,
            "avant": statistics.mean(kwh[n][j] for j in passe) if len(passe) >= 5 else None,
            "details": [x["nom"] for x in groupes if x["tableau"] == n] if n in tableaux else []})
    return sorted(out, key=lambda p: (p["genre"] == "reste", -p["cout"], -p["kwh"]))


def par_lieu(postes, groupes, mesures):
    """Les mêmes coûts, regroupés par tableau électrique."""
    lieu = {g["nom"]: g["lieu"] for g in groupes if not g["tableau"]}
    out = {}
    for p in postes:
        n = p["nom"] if p["nom"] in mesures or p["nom"] == VOITURE else lieu.get(p["nom"], MAISON)
        x = out.setdefault(n, {"nom": n, "kwh": 0, "cout": 0, "part": 0, "mesure": n in mesures or n == VOITURE and p["genre"] == "sessions",
                               "appareils": list(p["details"])})
        for k in ("kwh", "cout", "part"):
            x[k] += p[k]
        if p["nom"] != n and p["nom"] not in x["appareils"]:
            x["appareils"].append(p["nom"])
    return sorted(out.values(), key=lambda x: (-x["cout"], -x["kwh"]))


def petit(g, jours):
    """Inconnu sans enjeu : une seule phase, moins de 0,5 kWh par jour et de 1 kWh à chaque fois. Le Linky seul ne sait pas le nommer à coup sûr."""
    return (not g["connu"] and not g["tableau"] and not g["sur"] and not g["variable"] and len(actives(g["v"])) == 1
            and g["kwh"] < 0.5 * max(1, jours) and all(c["kwh"] < 1 for c in g["cycles"]))


def variations(kwh, ici, postes):
    """Part de chaque poste dans les écarts d'un jour à l'autre (covariance avec le total)."""
    js = sorted((j for j in ici if j["complet"]), key=lambda j: j["kwh"])
    if len(js) < 7:
        return None
    tot = [j["kwh"] for j in js]
    moy, tiers = statistics.mean(tot), len(js) // 3
    var = sum((x - moy) ** 2 for x in tot)
    if not moy or (var / len(js)) ** 0.5 < 0.05 * moy:
        return None
    out = []
    for p in postes:
        x = [kwh[p["nom"]][j["jour"]] for j in js]
        m = statistics.mean(x)
        out.append({"nom": p["nom"], "genre": p["genre"], "part": sum((a - m) * (b - moy) for a, b in zip(x, tot)) / var,
                    "calme": statistics.mean(x[:tiers]), "fort": statistics.mean(x[-tiers:])})
    return {"postes": sorted(out, key=lambda v: -v["part"]), "jours": len(js),
            "calme": statistics.mean(tot[:tiers]), "fort": statistics.mean(tot[-tiers:])}


def climat(kwh, journees, tableaux):
    """Compare les 7 derniers jours à ce que la température laissait attendre."""
    js = [j for j in journees if j["complet"] and j["temp"] is not None]
    if len(js) < 17:
        return []
    ref, recents, out = js[:-7], js[-7:], []
    froid = lambda j: max(0, CHAUFFE - j["temp"])
    x = [froid(j) for j in ref]
    mx = statistics.mean(x)
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx < 4 * len(x) or statistics.mean(froid(j) for j in recents) > max(x) + 2:
        return []                                   # pas assez de contraste pour conclure
    for n in tableaux or [None]:
        val = lambda j: kwh[n][j["jour"]] if n else j["kwh"]
        y = [val(j) for j in ref]
        my = statistics.mean(y)
        syy = sum((b - my) ** 2 for b in y)
        sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
        if sxy <= 0 or not syy or (r2 := sxy * sxy / sxx / syy) < 0.3:
            continue
        pente = sxy / sxx
        out.append({"nom": n, "r2": r2, "degre": pente,
                    "attendu": statistics.mean(my + pente * (froid(j) - mx) for j in recents),
                    "constate": statistics.mean(val(j) for j in recents)})
    return out


def constats(r, table, kwh, cout, sessions):
    """Points à vérifier, avec leur coût mensuel quand il est calculable."""
    out, js = [], [j["jour"] for j in r["jours"]]
    prix = statistics.mean(table) if table else None
    moyen = (sum(j["cout"] for j in r["jours"]) / (sum(j["kwh"] for j in r["jours"]) or 1)) if table else None

    appoints = set()

    def ajouter(titre, texte, mois=None, urgent=False, action=None, sujet=None):
        """mois : argent concerné, pas une économie garantie. sujet : appareil visé, pour son illustration."""
        out.append({"titre": titre, "texte": texte, "mois": mois, "urgent": urgent, "action": action or titre, "sujet": sujet})

    if r["derniere"] and r["fin"] - r["derniere"] > 600:
        ajouter(T("Collecte arrêtée"), T("Aucune mesure depuis le {0} : vérifie le WifiTIC et le collecteur.", f"{local(r['derniere']):%d/%m, %H:%M}"), urgent=True)
    for g in r["groupes"]:
        if g["ailleurs"]:
            ajouter(T("Tableau à corriger"), T("{0} est rattaché au tableau {1}, mais le capteur de ce tableau ne le voit pas. "
                    "Change son tableau dans la liste des appareils.", g["nom"], g["lieu"]))
        for c in g["cycles"]:
            if anormal(g, c):
                finis = [x["fin"] - x["debut"] for x in g["cycles"] if x["complet"]]
                ajouter(T("Appareil qui ne s'arrête pas"),
                        T("{0} ({1}) tourne depuis {2}, contre {3} d'habitude. Coût indiqué s'il ne s'arrête plus.", avec_piste(g), va(g["va"]),
                          duree(c["fin"] - c["debut"]), duree(statistics.median(finis))),
                        g["va"] * g["cycles"][-1].get("r", 1) / 1000 * 24 * 30 * prix if prix else None, True,
                        T("Regarde pourquoi {0} ne s'arrête plus", g["nom"] if g["connu"] else T("un appareil non identifié")), g["nom"] if g["connu"] else g["piste"] or g["nom"])
        if est_pac(g["tableau"]) and g["va"] >= 4000 and len(js):
            k = sum(c["kwh"] for c in g["cycles"] if c["fin"] > r["debut"])
            n = min(7, len(js))
            recent = sum(c["kwh"] for c in g["cycles"] if c["fin"] > r["fin"] - n * 86400) / n
            appoints.add(g["tableau"])
            ajouter(T("Résistance d'appoint probable"),
                    T("{0} : un palier fixe de {1} s'est déclenché {2} fois, soit {3}. "
                      "Vérifie les réglages de l'appoint électrique et le compteur d'heures de la pompe à chaleur.",
                      g["tableau"], va(g["va"]), g["nb"], wh(k, 0)),
                    recent * moyen * 30 if moyen else None, recent > 3, T("Limite la résistance d'appoint de {0}", g["tableau"]), "résistance d'appoint")
    js_fond = sorted(r["fonds"])
    if len(js_fond) >= 6:
        ref, der = statistics.median(r["fonds"][j] for j in js_fond[:-1]), r["fonds"][js_fond[-1]]
        if der > ref + 100 and der > 1.3 * ref:
            ajouter(T("Consommation de fond en hausse"), T("La nuit dernière : {0}, contre {1} d'habitude.", va(der), va(ref)),
                    (der - ref) * r["fond_w"] / (r["fond"] or 1) / 1000 * 720 * prix if prix else None, True, T("Cherche ce qui est resté allumé cette nuit"), FOND)
    for c in r["climat"]:
        ecart = c["constate"] - c["attendu"]
        if ecart > 3 and ecart > 0.2 * c["attendu"]:
            ajouter(T("Plus que ce que le froid explique"),
                    T("{0} : {1} par jour depuis une semaine, contre {2} attendus à cette température.{3}",
                      c["nom"] or T("La maison"), wh(c["constate"], 0), wh(c["attendu"], 0, c["constate"]),
                      T(" Cause probable : la résistance d'appoint.") if c["nom"] in appoints else ""),
                    ecart * 30 * moyen if moyen and c["nom"] not in appoints else None, True,
                    T("Contrôle les réglages de {0}", c["nom"] or T("ton chauffage")), c["nom"] or "chauffage")
    t = [j["temp"] for j in r["jours"] if j["temp"] is not None]
    for p in r["postes"]:
        if est_piscine(p["nom"]) and p["genre"] == "mesuré" and t and statistics.mean(t) < 10 and (p["jour"] or 0) > 4:
            ajouter(T("Piscine active en plein froid"), T("{0} : {1} par jour alors qu'il fait {2} °C en moyenne. "
                    "Vérifie que la pompe à chaleur est coupée et réduis la filtration, en gardant la protection contre le gel.",
                    p["nom"], wh(p["jour"]), fr(statistics.mean(t), 0)),
                    p["jour"] * 30 * moyen if moyen else None, action=T("Mets la piscine au ralenti pour l'hiver"), sujet=p["nom"])
        if p["nom"] == RESTE and p["part"] > 0.25:
            ajouter(T("Une part reste inexpliquée"), T("{0} % de la consommation n'est pas identifiée. "
                    "Nommer les groupes ou mesurer un tableau de plus permettrait de l'expliquer.", fr(p["part"] * 100, 0)))
    if table and max(table) > min(table) and sessions:
        kv, cv = sum(kwh[VOITURE][j] for j in js), sum(cout[VOITURE][j] for j in js)
        trop = cv - kv * min(table)
        if kv and trop > 0.15 * cv:
            ajouter(T("Voiture chargée en heures pleines"), T("Programmer toute la charge en heures creuses réduirait son coût."), trop * 30 / len(js),
                    action=T("Charge la voiture en heures creuses"), sujet=VOITURE)
    e = r["energie"]
    if e and e["complet"] and len(js) >= 3 and e["injecte"] > 0.2 * e["produit"] > 0:
        ajouter(T("Surplus solaire peu utilisé"), T("{0} sur {1} produits sont partis vers le réseau. "
                "Lance l'eau chaude, la filtration, la voiture ou les machines en milieu de journée. Le montant ne déduit pas une éventuelle revente.",
                wh(e["injecte"], 0, e["produit"]), wh(e["produit"], 0)),
                e["injecte"] * 30 / len(js) * prix if prix else None, action=T("Décale des usages aux heures de soleil"), sujet="panneaux solaires")
    if r["fond"] > 300 and prix:
        ajouter(T("Consommation permanente"), T("{0} tournent en continu dans la maison : frigo, lampe UV, box, veilles, ventilation. "
                "Coupe les circuits un par un pour voir ce qui pèse.", va(r["fond"])), r["fond_w"] / 1000 * 720 * prix,
                action=T("Traque ce qui tourne jour et nuit"), sujet=FOND)
    return sorted(out, key=lambda c: (not c["urgent"], -(c["mois"] or 0)))


def avec_piste(x):
    return T("{0} ({1} ?)", T("Inconnu {0}", x["nom"][1:]), x["piste"]) if x.get("piste") and not x.get("connu") else x["nom"]


def bilan(r):
    """Les deux phrases qui répondent à la question."""
    vrais = [p for p in r["postes"] if p["genre"] != "reste"]
    if not vrais:
        return []
    p = vrais[0]
    part = fr(p["part"] * 100, 0)
    out = [(T("« {0} » est le premier poste : {1} % du coût, soit {2} € par mois à ce rythme.", avec_piste(p), part, fr(p["cout"] / len(r["jours"]) * 30, 0))
            if len(r["jours"]) >= RECUL else T("« {0} » est le premier poste : {1} % du coût.", avec_piste(p), part)) if r["prix"]
           else T("« {0} » est le premier poste : {1} % de la consommation.", avec_piste(p), part)]
    if r["variations"]:
        v = r["variations"]["postes"][0]
        out.append(T("D'un jour à l'autre, c'est surtout « {0} » qui fait varier la consommation ({1} % des écarts).", v["nom"], fr(min(1, v["part"]) * 100, 0)))
    hausses = [p for p in r["postes"] if p["avant"] is not None and p["jour"] is not None]
    if hausses:
        h = max(hausses, key=lambda p: p["jour"] - p["avant"])
        d = h["jour"] - h["avant"]
        if d > 1 and d > 0.1 * h["avant"]:
            out.append(T("Plus forte hausse par rapport à la période précédente : « {0} », +{1} par jour.", h["nom"], wh(d)))
    return out


def texte(r):
    if not r["jours"]:
        return "Pas encore de mesures."
    out = r["bilan"] + [""]
    for c in r["constats"]:
        m = f" (environ {fr(c['mois'], 0)} € par mois)" if c["mois"] else ""
        out.append(f"  {'!' if c['urgent'] else '-'} {c['titre']}{m} : {c['texte']}")
    out += ["", f"{'Poste':<28}{'Source':<11}{'kWh':>8}{'Coût':>9}{'Part':>7}{'kWh/jour':>10}{'Avant':>8}"]
    for p in r["postes"]:
        out.append(f"{p['nom'][:27]:<28}{p['genre']:<11}{fr(p['kwh'], 0):>8}{fr(p['cout'], 2) + ' €' if r['prix'] else '':>9}"
                   f"{p['part'] * 100:>5.0f} %{fr(p['jour']) if p['jour'] is not None else '':>10}{fr(p['avant']) if p['avant'] is not None else '':>8}")
    out += ["", f"{'Appareil':<12}{'Tableau':<20}{'Phases':<8}{'Puissance':>10}{'Cycles':>8}{'Durée':>9}{'kWh':>8}  Heures / piste"]
    for g in sorted(r["groupes"], key=lambda g: -g["kwh"])[:25]:
        out.append(f"{g['nom'][:11]:<12}{(g['tableau'] or 'reste')[:19]:<20}{g['phases']:<8}{va(g['va']):>10}{g['nb']:>8}{duree(g['duree']):>9}"
                   f"{fr(g['kwh']):>8}  {heures_fortes(g['heures'])}" + ("" if g["connu"] or not g["piste"] else f" ({g['piste']} ?)"))
    return "\n".join(out)
