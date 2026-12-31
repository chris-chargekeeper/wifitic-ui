"""À quelle heure un appareil sert : d'abord des repères généraux, puis les habitudes de la maison.

L'heure est un indice, jamais une preuve : elle ne départage que ce que la puissance, les phases et la durée laissent en balance.
"""
import math

# Repères de départ, choisis à la main d'après les heures de repas françaises : (de, à, poids), le reste du temps pèse REPOS.
REPOS = 0.4
REPERES = {
    "machine à café": ((6, 10, 4), (12, 14.5, 2), (15, 17, 1)),
    "grille-pain": ((6, 10, 5), (15.5, 17.5, 1.5)),
    "bouilloire": ((6, 10, 3), (15, 18, 1.5), (19.5, 22, 1.2)),
    "micro-ondes": ((6.5, 9, 1.5), (11.5, 14, 3), (18.5, 21, 3)),
    "four": ((10.5, 13.5, 3), (17.5, 21, 4)),
    "plaque de cuisson": ((10.5, 13.5, 3), (17.5, 21, 4)),
    "friteuse": ((10.5, 13.5, 3), (17.5, 21, 4)),
    "appareil à raclette": ((11.5, 14, 2), (18.5, 22, 4)),
    "plancha": ((10.5, 14, 3), (17.5, 21.5, 4)),
    "sèche-cheveux": ((6, 9, 3), (18, 22, 1.5)),
    "lave-linge": ((8, 21, 1),),
    "sèche-linge": ((9, 22, 1),),
    "lave-vaisselle": ((13, 15.5, 1.5), (19.5, 24, 2.5)),
}
CASES = 48                      # demi-heures
JOURS, USAGES = 5, 8            # recul minimal avant de parler d'habitude
POIDS_REPERE = 8                # le repère compte comme autant d'utilisations : il s'efface peu à peu
AUTRE_JOUR = 0.3                # ce que la semaine dit du week-end, et l'inverse


def lisser(t, fois):
    for _ in range(fois):
        t = [(t[i - 1] + 2 * t[i] + t[(i + 1) % CASES]) / 4 for i in range(CASES)]
    return t


def normer(t):
    m = sum(t) / CASES
    return [x / m for x in t] if m else [1.0] * CASES


def case(h):
    return int((h.hour + h.minute / 60) * CASES / 24)


def repere(type_):
    """Fréquence attendue par demi-heure, 1 en moyenne ; plate pour un appareil sans horaire typique."""
    bandes = REPERES.get(type_)
    if not bandes:
        return [1.0] * CASES
    return normer(lisser([max([p for a, b, p in bandes if a <= i * 24 / CASES < b], default=REPOS) for i in range(CASES)], 3))


REPERE = {t: repere(t) for t in REPERES}


def credit(type_, heures):
    """Facteur, autour de 1, que les heures de démarrage donnent à ce type d'appareil. Il pèse plus quand les jours s'accumulent."""
    if type_ not in REPERE or not heures:
        return 1.0
    force = min(1.5, 0.5 * math.sqrt(len({h.date() for h in heures})))
    return math.exp(force * sum(math.log(max(0.2, REPERE[type_][case(h)])) for h in heures) / len(heures))


def apprendre(heures):
    """Habitudes tirées des démarrages sûrs d'un appareil, semaine et week-end à part."""
    t = {"semaine": [0] * CASES, "weekend": [0] * CASES}
    for h in heures:
        t["weekend" if h.weekday() >= 5 else "semaine"][case(h)] += 1
    return {"jours": len({h.date() for h in heures}), "nb": len(heures), **t}


def connue(hab):
    return bool(hab) and hab["jours"] >= JOURS and hab["nb"] >= USAGES


def attendu(h, type_=None, hab=None):
    """Fréquence attendue à cet instant, 1 en moyenne : le repère général, puis de plus en plus les habitudes de la maison."""
    base = REPERE[type_][case(h)] if type_ in REPERE else 1.0
    if not connue(hab):
        return base
    ici, autre = ("weekend", "semaine") if h.weekday() >= 5 else ("semaine", "weekend")
    vus = [a + AUTRE_JOUR * b for a, b in zip(hab[ici], hab[autre])]
    n = sum(vus)
    return (POIDS_REPERE * base + n * normer(lisser(vus, 4))[case(h)]) / (POIDS_REPERE + n)


def bonus(h, type_=None, hab=None):
    """Entre -1 (jamais à cette heure) et 1 (son heure habituelle)."""
    return max(-1.0, min(1.0, math.log(max(0.05, attendu(h, type_, hab))) / 1.5))


def plages(t):
    """Une ou deux plages [heure, heure] qui réunissent l'essentiel des démarrages, [] s'il sert à toute heure."""
    d = normer(lisser(t, 3))
    hauts = [x > 1.5 for x in d]
    if not any(hauts) or all(hauts):
        return []
    depart, blocs = hauts.index(False), []
    for k in range(CASES):
        i = (depart + k) % CASES
        if hauts[i]:
            if blocs and blocs[-1][-1] == (i - 1) % CASES:
                blocs[-1].append(i)
            else:
                blocs.append([i])
    for b in blocs:                                 # le lissage déborde : on s'arrête aux démarrages réellement vus
        while b and not t[b[0]]:
            b.pop(0)
        while b and not t[b[-1]]:
            b.pop()
    blocs = sorted(filter(None, blocs), key=lambda b: -sum(t[i] for i in b))[:2]
    if sum(t[i] for b in blocs for i in b) < 0.6 * sum(t):
        return []
    par_heure = CASES // 24
    return sorted([b[0] // par_heure, (b[-1] // par_heure + 1) % 24] for b in blocs)


def decrire(hab):
    """Pour l'interface : {jours, faut, quand: [(« tous », « semaine » ou « weekend », plages)]}, `quand` vide tant que le recul manque."""
    if not hab:
        return None
    quand = []
    if connue(hab):
        s, w = hab["semaine"], hab["weekend"]
        ps, pw = plages(s), plages(w)
        quand = [("semaine", ps), ("weekend", pw)] if min(sum(s), sum(w)) >= 4 and ps != pw else [("tous", plages([a + b for a, b in zip(s, w)]))]
    return {"jours": hab["jours"], "nb": hab["nb"], "faut": JOURS, "quand": quand}
