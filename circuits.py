"""Ce que consomme un circuit en permanence : on le coupe deux minutes, on le rallume, et le compteur dit la différence.

Le calcul part de l'index du Linky, en Wh facturés : il voit ce que la puissance affichée, arrondie à 230 VA, ne montre pas.
"""
import statistics
import time

from langues import T

ATTENTE = 120           # s de mesure à chaque étape
SEUIL = 70              # W : en dessous, la maison varie toute seule d'autant (vérifié sur de vraies nuits et journées)
BOUGE = 500             # VA d'écart dans une même fenêtre : un appareil a démarré ou s'est arrêté
PAS_FRANC = 170         # VA entre la première et la seconde moitié d'une fenêtre
DERIVE = 150            # W d'écart entre avant et après : la maison a changé, on ne conclut pas
AGE = 3 * 3600          # s : on ne mesure que ce qui vient de se passer


def creer_table(db):
    db.execute("CREATE TABLE IF NOT EXISTS circuits(id INTEGER PRIMARY KEY, nom TEXT, dans TEXT DEFAULT '', w REAL, fait INTEGER)")


def bornes(x, maintenant):
    a, b = (float(t) for t in x)
    if not maintenant - AGE < a < b < maintenant + 60 or b - a > 900:
        raise ValueError(T("cette mesure est trop ancienne, recommence"))
    return a, b


def fenetre(db, debut, fin):
    """{etat, w} pendant une fenêtre : « calme », « bouge », « soleil » (l'index n'avance pas à cause des panneaux) ou « attend »."""
    l = db.execute("SELECT ts,total,idx FROM mesures WHERE ts>=? AND ts<=? AND idx IS NOT NULL ORDER BY ts", (debut, fin)).fetchall()
    if len(l) < 2 or l[-1][0] - l[0][0] < 0.5 * (fin - debut) or l[-1][2] < l[0][2]:
        return {"etat": "attend", "w": None}
    if db.execute("SELECT 1 FROM flux WHERE ts>=? AND ts<=? AND genre IN ('production','batterie') AND abs(w)>30 LIMIT 1", (debut - 60, fin)).fetchone():
        return {"etat": "soleil", "w": None}
    va = [x[1] for x in l]
    w = (l[-1][2] - l[0][2]) * 3600 / (l[-1][0] - l[0][0])
    k = len(va) // 2                                # une petite marche au milieu compte aussi : elle fausserait tout
    marche = k > 2 and abs(statistics.mean(va[:k]) - statistics.mean(va[k:])) > PAS_FRANC
    return {"etat": "bouge" if max(va) - min(va) > BOUGE or marche else "soleil" if not w and min(va) > 300 else "calme", "w": w}


def mesurer(db, avant, coupe, apres):
    """{etat, w, marge}. La maison rallumée doit retrouver son niveau d'avant, sinon autre chose a changé."""
    f = [fenetre(db, *x) for x in (avant, coupe, apres)]
    if any(x["etat"] != "calme" for x in f):
        return {"etat": "instable", "w": None, "marge": None}
    a, b, c = (x["w"] for x in f)
    w, derive = (a + c) / 2 - b, abs(a - c)
    etat = "instable" if derive > max(DERIVE, 0.3 * w) or w < -SEUIL else "rien" if w < SEUIL else "trouve"
    return {"etat": etat, "w": max(0, round(w)), "marge": round(max(SEUIL, derive / 2 + 40))}


def propre(nom):
    nom = " ".join(str(nom or "").split())[:40]
    if not nom:
        raise ValueError(T("donne un nom à ce circuit"))
    return nom


def garder(db, nom, dans, w, t=None):
    nom, dans = propre(nom), " ".join(str(dans or "").split())[:40]
    noms = {n.casefold(): n for n, in db.execute("SELECT nom FROM circuits ORDER BY id")}
    nom, dans = noms.get(nom.casefold(), nom), noms.get(dans.casefold(), "")
    parents = {c["nom"]: c["dans"] for c in lire(db)}
    haut = dans
    while haut and haut != nom:                     # un circuit ne se range pas dans lui-même
        haut = parents.get(haut, "")
    with db:
        db.execute("INSERT INTO circuits(nom,dans,w,fait) VALUES(?,?,?,?)", (nom, "" if haut == nom else dans, w, int(t or time.time())))
    return nom


def lire(db):
    """Un circuit par nom : sa dernière mesure, et la première pour voir le gain."""
    out = {}
    for nom, dans, w, fait in db.execute("SELECT nom,dans,w,fait FROM circuits ORDER BY id"):
        c = out.setdefault(nom, {"nom": nom, "avant": w, "depuis": fait, "nb": 0})
        c.update(dans=dans, w=w, fait=fait, nb=c["nb"] + 1)
    for c in out.values():
        c["dans"] = c["dans"] if c["dans"] in out else ""
        c["gagne"] = c["avant"] - c["w"] if c["avant"] - c["w"] >= SEUIL else 0
    return sorted(out.values(), key=lambda c: -c["w"])


def oublier(db, nom):
    with db:
        db.execute("UPDATE circuits SET dans='' WHERE dans=?", (str(nom),))
        db.execute("DELETE FROM circuits WHERE nom=?", (str(nom),))
