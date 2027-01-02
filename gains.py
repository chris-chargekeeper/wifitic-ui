"""Prouver une économie : on note un changement, et on compare les jours d'avant et d'après à température égale.

Rien n'est annoncé tant que l'écart ne dépasse pas nettement ce qui varie tout seul d'un jour à l'autre.
"""
import json
import math
import statistics
from datetime import date, timedelta

from analyse import CHAUFFE, VOITURE, est_piscine
from degres import chauffe, par_degre, rafraichit
from langues import T

MINI = 5                # journées complètes nécessaires de chaque côté
FENETRE = 28            # jours comparés au plus, avant comme après
FRAIS = 20              # °C, moyenne du jour au-dessus de laquelle une clim commence à compter
MAX = 30                # changements gardés
MOTS_BORNE = ("borne", "wallbox", "charging station", "ladestation")


def creer_table(db):
    db.execute("CREATE TABLE IF NOT EXISTS changements(id INTEGER PRIMARY KEY, jour TEXT, nom TEXT, sujet TEXT DEFAULT '', bilan TEXT)")


def lire(db):
    return [{"id": i, "jour": j, "nom": n, "sujet": s, "bilan": b and json.loads(b)}
            for i, j, n, s, b in db.execute("SELECT id,jour,nom,sujet,bilan FROM changements ORDER BY jour DESC,id DESC")]


def revoir(db, jour):
    """Un changement ajouté ou retiré déplace les bornes de ses voisins : leur bilan est à refaire."""
    d = date.fromisoformat(jour)
    db.execute("UPDATE changements SET bilan=NULL WHERE jour>=? AND jour<=?",
               ((d - timedelta(FENETRE + 2)).isoformat(), (d + timedelta(FENETRE + 2)).isoformat()))


def noter(db, d, premier, aujourdhui):
    nom, sujet = (" ".join(str(d.get(k) or "").split())[:n] for k, n in (("nom", 80), ("sujet", 40)))
    if not nom:
        raise ValueError(T("dis ce que tu as changé"))
    try:
        jour = date.fromisoformat(str(d.get("jour"))).isoformat()
    except ValueError:
        raise ValueError(T("choisis une date")) from None
    if not premier or not premier <= jour <= aujourdhui:
        raise ValueError(T("la date doit tomber entre ta première mesure et aujourd'hui"))
    if db.execute("SELECT count(*) FROM changements").fetchone()[0] >= MAX:
        raise ValueError(T("supprime d'abord un ancien changement"))
    with db:
        revoir(db, jour)
        db.execute("INSERT INTO changements(jour,nom,sujet) VALUES(?,?,?)", (jour, nom, sujet))


def oublier(db, n):
    l = db.execute("SELECT jour FROM changements WHERE id=?", (int(n),)).fetchone()
    with db:
        if l:
            revoir(db, l[0])
        db.execute("DELETE FROM changements WHERE id=?", (int(n),))


def periode(jour, aujourdhui):
    """(jours, dernier jour, définitif) : l'analyse à lire. Courte tant qu'elle suffit, arrêtée une fois la comparaison finie."""
    d, a = date.fromisoformat(jour), date.fromisoformat(aujourdhui)
    fin = d + timedelta(FENETRE + 1)
    if fin < a:
        return 2 * FENETRE + 4, fin.isoformat(), True
    return (30 if (a - d).days <= 15 else 2 * FENETRE + 4), None, False


def valeurs(r, sujet):
    """{jour: (kWh, coût, température)} des journées complètes ; None si le poste n'existe pas. Sans sujet : la maison, hors recharge de la voiture."""
    if sujet and sujet not in r["par_jour"]:
        return None
    auto = [n for n in r["par_jour"] if n == VOITURE or any(m in n.lower() for m in MOTS_BORNE)]

    def val(i, j, serie, total):
        return serie[sujet][i] if sujet else max(0, j[total] - sum(serie[n][i] for n in auto))
    return {j["jour"]: (val(i, j, r["par_jour"], "kwh"), val(i, j, r["cout_par_jour"], "cout"), j["temp"])
            for i, j in enumerate(r["jours"]) if j["complet"]}


def ecart(x, y, pente=None):
    """(avant ajusté, après, écart, erreur type, pente connue). x, y : (avant, après), une même pente des deux côtés."""
    mx, my = ([statistics.mean(v) for v in s] for s in (x, y))
    sxx = sum((a - mx[k]) ** 2 for k in (0, 1) for a in x[k])
    n = len(x[0]) + len(x[1])
    libre = sxx >= n                                # assez de contraste de température pour mesurer la pente ici
    if libre:
        pente = max(0, sum((a - mx[k]) * (b - my[k]) for k in (0, 1) for a, b in zip(x[k], y[k])) / sxx)
    b = pente or 0
    attendu = my[0] + b * (mx[1] - mx[0])
    s2 = sum((v - my[k] - b * (a - mx[k])) ** 2 for k in (0, 1) for a, v in zip(x[k], y[k])) / max(1, n - 3)
    erreur = math.sqrt(s2 * (1 / len(x[0]) + 1 / len(x[1]) + ((mx[1] - mx[0]) ** 2 / sxx if libre else 0)))
    return attendu, my[1], my[1] - attendu, erreur, pente is not None


def comparer(r, c, voisins, degre=None):
    """Le bilan d'un changement. `voisins` : jours des autres changements qui touchent le même poste ou toute la maison."""
    v = valeurs(r, c["sujet"])
    if v is None:
        return {"etat": "absent"}
    jour = date.fromisoformat(c["jour"])
    debut = max([(jour - timedelta(FENETRE + 1)).isoformat(), *(j for j in voisins if j < c["jour"])])
    fin = min([(jour + timedelta(FENETRE + 1)).isoformat(), *(j for j in voisins if j > c["jour"])])
    sensible = not c["sujet"] or chauffe(c["sujet"]) or rafraichit(c["sujet"]) or est_piscine(c["sujet"])
    cotes = [[x for j, x in sorted(v.items()) if debut < j < c["jour"]], [x for j, x in sorted(v.items()) if c["jour"] < j < fin]]
    if sensible and any(x[2] is not None for g in cotes for x in g):
        cotes = [[x for x in g if x[2] is not None] for g in cotes]
    n = [len(g) for g in cotes]
    out = {"jours": n}
    if n[0] < MINI:
        return {**out, "etat": "avant"}
    if n[1] < MINI:
        # Un autre changement a déjà coupé la suite : attendre n'y fera rien.
        return {**out, "etat": "coupe" if any(j > c["jour"] for j in voisins) else "attente", "manque": MINI - n[1]}
    temps = [[x[2] for x in g] for g in cotes]
    connues = all(t is not None for g in temps for t in g)
    froid, chaud = ([[max(0, f(t)) for t in g] for g in temps] if connues else None for f in (lambda t: CHAUFFE - t, lambda t: t - FRAIS))
    plat = [[0] * k for k in n]
    x = plat if not sensible or not connues else froid if sum(map(sum, froid)) >= sum(map(sum, chaud)) else chaud
    series = [ecart(x, [[p[k] for p in g] for g in cotes], degre if k == 0 and x is froid and not c["sujet"] else None) for k in (0, 1)]
    kwh, cout = series
    juge = cout if r["prix"] else kwh               # au bon prix de chaque heure : décaler un appareil compte aussi
    if sensible:
        if not connues:
            return {**out, "etat": "meteo"}
        if not juge[4] and abs(statistics.mean(x[1]) - statistics.mean(x[0])) > 2:
            return {**out, "etat": "meteo"}
        out["temps"] = [statistics.mean(t) for t in temps]
    net = abs(juge[2]) > (2.4 if sum(n) < 20 else 2.1) * juge[3] and abs(juge[2]) > 0.03 * juge[0]
    return {**out, "etat": "flou" if not net else "net" if juge[2] < 0 else "hausse", "ajuste": abs(kwh[0] - statistics.mean(p[0] for p in cotes[0])) >= 0.05,
            "kwh": kwh[:4], "cout": cout[:4] if r["prix"] else None}


def bilans(db, analyser, aujourdhui):
    """Tous les changements avec leur bilan. Un bilan définitif est gardé : il n'est plus jamais recalculé."""
    L, degre = lire(db), par_degre(db)
    for c in L:
        if c["bilan"]:
            continue
        jours, au, fini = periode(c["jour"], aujourdhui)
        voisins = [x["jour"] for x in L if x["id"] != c["id"] and (not x["sujet"] or not c["sujet"] or x["sujet"] == c["sujet"])]
        c["bilan"] = comparer(analyser(jours, au), c, voisins, degre)
        if fini:
            with db:
                db.execute("UPDATE changements SET bilan=? WHERE id=?", (json.dumps(c["bilan"]), c["id"]))
    return L
