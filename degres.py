"""Ce que la température change à la consommation, et l'équilibre des phases.

Lecture seulement : rien ici ne reconnaît un appareil, on compare des jours déjà analysés.
"""
import statistics
from datetime import date, datetime

from analyse import CHAUFFE, FOND, RESTE, est_pac, fr, wh
from langues import T

CHAUD = 22              # °C, moyenne du jour à partir de laquelle une clim peut peser
ECART, SEUL = 3, 1      # °C d'écart pour comparer des groupes de jours, ou seulement deux jours
MOTS_CLIM = ("clim", "air cond", "klima", "aire acond", "condizion", "кондиц", "空调", "एसी", "مكيف")
MOTS_CHAUFFAGE = ("chauffage", "radiateur", "heating", "heater", "heizung", "calefac", "riscald", "aquec", "отоп", "供暖", "हीट", "تدفئة")
HAUT = 0.8              # part de la limite d'une phase à partir de laquelle on prévient
JOURS_PHASES = 31


def par_degre(db):
    """kWh de plus par jour et par degré de moins, d'après les deux dernières années de relevés mensuels ; None si le lien n'est pas net."""
    temps = dict(db.execute("SELECT jour,t FROM temperatures"))
    l = [(date.fromisoformat(j), x) for j, x in db.execute("SELECT jour,idx FROM releves ORDER BY jour DESC LIMIT 25")][::-1]
    points = []
    for (a, x), (b, y) in zip(l, l[1:]):
        n = (b - a).days
        t = [temps[j] for i in range(1, n + 1) if (j := date.fromordinal(a.toordinal() + i).isoformat()) in temps]
        if 20 <= n <= 45 and y > x and len(t) >= 0.8 * n and statistics.mean(t) < CHAUFFE:
            points.append((CHAUFFE - statistics.mean(t), (y - x) / n))
    if len(points) < 6:
        return None
    mx, my = (statistics.mean(p[i] for p in points) for i in (0, 1))
    sxx, syy = sum((x - mx) ** 2 for x, _ in points), sum((y - my) ** 2 for _, y in points)
    sxy = sum((x - mx) * (y - my) for x, y in points)
    return sxy / sxx if sxx >= 4 * len(points) and sxy > 0 and sxy * sxy >= 0.4 * sxx * syy else None


def chauffe(nom):
    return est_pac(nom) or any(m in nom.lower() for m in MOTS_CHAUFFAGE)


def rafraichit(nom):
    return any(m in nom.lower() for m in MOTS_CLIM)


def comparer(r):
    """Deux groupes de jours complets, du plus froid (ou chaud) au plus doux ; None sans contraste."""
    js = [(i, j) for i, j in enumerate(r["jours"]) if j["complet"] and j["temp"] is not None]
    if len(js) < 2:
        return None
    plusieurs = len(js) >= 6
    if plusieurs:
        tri, n = sorted(js, key=lambda x: x[1]["temp"]), len(js) // 3
        bas, haut = tri[:n], tri[-n:]
    else:                                           # trop peu de jours : les deux derniers, s'ils se suivent
        veille, dernier = js[-2:]
        if (date.fromisoformat(dernier[1]["jour"]) - date.fromisoformat(veille[1]["jour"])).days != 1:
            return None
        bas, haut = sorted(([veille], [dernier]), key=lambda x: x[0][1]["temp"])
    t = lambda g: statistics.mean(j["temp"] for _, j in g)
    if t(haut) - t(bas) < (ECART if plusieurs else SEUL):
        return None
    if t(bas) < CHAUFFE - 1:
        sens, fort, doux = "froid", bas, haut
    elif t(haut) >= CHAUD:
        sens, fort, doux = "chaud", haut, bas
    else:
        return None
    k = lambda g: statistics.mean(j["kwh"] for _, j in g)
    postes = {n: statistics.mean(v[i] for i, _ in fort) - statistics.mean(v[i] for i, _ in doux) for n, v in r["par_jour"].items()}
    return {"sens": sens, "plusieurs": plusieurs, "jour": js[-1][1]["jour"], "recent": fort[0][0] == js[-1][0], "t": (t(fort), t(doux)),
            "kwh": (k(fort), k(doux)), "ecart": k(fort) - k(doux), "degres": abs(t(fort) - t(doux)), "postes": postes,
            "chauffage": statistics.mean(sum(v[i] for n, v in r["par_jour"].items() if chauffe(n)) for i, _ in fort)}


def phrases(r, degre):
    """Ce que la température explique sur la période affichée, sans jamais lui attribuer plus que ce qu'on sait."""
    c = comparer(r)
    if not c:
        return []
    froid, (ta, tb), (ka, kb) = c["sens"] == "froid", c["t"], c["kwh"]
    if c["plusieurs"]:
        faits = T("Les jours les plus froids ({0} °C) ont consommé {1}, contre {2} les jours les plus doux ({3} °C).", fr(ta), wh(ka, 0), wh(kb, 0, ka), fr(tb)) if froid else \
            T("Les jours les plus chauds ({0} °C) ont consommé {1}, contre {2} les jours moins chauds ({3} °C).", fr(ta), wh(ka, 0), wh(kb, 0, ka), fr(tb))
    else:
        a, b = (ka, kb) if c["recent"] else (kb, ka)
        x, y = (ta, tb) if c["recent"] else (tb, ta)
        faits = T("Le {0}, il a fait {1} °C, contre {2} °C la veille. Ta maison a consommé {3}, contre {4}.", f"{datetime.fromisoformat(c['jour']):%d/%m}", fr(x), fr(y), wh(a, 0), wh(b, 0, a))
    d = c["ecart"]
    if d <= max(1, 0.05 * kb):
        return [faits, T("Le froid n'a pas fait monter ta consommation.") if froid else T("La chaleur n'a pas fait monter ta consommation.")]
    out, lui = [faits], chauffe if froid else rafraichit
    # Ce que ces degrés ajoutent à eux seuls : d'après les relevés, sinon en supposant le chauffage proportionnel au froid.
    attendu = None if not froid else degre * c["degres"] if degre else c["chauffage"] * c["degres"] / max(c["degres"], CHAUFFE - ta) or None
    nom, k = max(((n, x) for n, x in c["postes"].items() if n not in (RESTE, FOND)), key=lambda x: x[1], default=("", 0))
    if k >= 0.5 * d:
        out.append(T("L'écart vient surtout de « {0} » : {1} de plus.", nom, wh(k, 0)))
    if attendu and attendu < 0.5 * d:
        out.append(T("Le froid seul n'en explique qu'une partie, environ {0}. Le reste vient d'autre chose.", wh(attendu, 0, d)))
    elif k >= 0.5 * d and not lui(nom):
        out.append(T("La température n'y est sans doute pour rien."))
    elif k < 0.5 * d and (attendu or c["plusieurs"]):
        out.append(T("C'est sans doute le chauffage.") if froid else T("C'est sans doute la climatisation."))
    return out


def lire(db, r):
    """Pour l'écran : les phrases, et l'effet d'un degré quand les relevés le montrent."""
    degre = par_degre(db)
    return {"phrases": phrases(r, degre), "degre": degre, "connue": bool(db.execute("SELECT 1 FROM temperatures LIMIT 1").fetchone())}


def phases(db, r):
    """Charge moyenne de chaque phase et temps passé près de la limite, sur un mois au plus. None en monophasé."""
    permis = (db.execute("SELECT souscrit FROM liaison").fetchone() or (None,))[0]
    if r["nb"] < 2 or not permis:
        return None
    # Le Linky arrondit chaque phase à l'ampère inférieur : le total, plus fin, les remet d'accord.
    x = lambda i: f"CASE WHEN exact OR p1+p2+p3<=0 THEN p{i} ELSE p{i}*total/(p1+p2+p3) END"
    l = db.execute(f"""SELECT sum(d),sum(d*a),sum(d*b),sum(d*c),sum(CASE WHEN a>=:h THEN d END),sum(CASE WHEN b>=:h THEN d END),sum(CASE WHEN c>=:h THEN d END)
        FROM (SELECT min(60,lead(ts) OVER (ORDER BY ts)-ts) d,{x(1)} a,{x(2)} b,{x(3)} c FROM mesures WHERE ts>=:debut AND ts<=:fin)""",
                   {"h": HAUT * permis, "debut": max(r["debut"], r["fin"] - JOURS_PHASES * 86400), "fin": r["fin"]}).fetchone()
    if not l[0] or l[0] < 86400:                    # moins d'un jour mesuré : trop tôt pour juger
        return None
    nb = r["nb"]
    return {"permis": permis, "moyennes": [v / l[0] for v in l[1:1 + nb]], "haut": [v or 0 for v in l[4:4 + nb]], "jours": l[0] / 86400}

