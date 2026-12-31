"""Ce que l'utilisateur corrige après coup : « ce n'est pas lui », « c'était celui-là ».

Une correction porte sur une seule utilisation, retrouvée par le signal où elle a été vue, son heure et sa puissance.
"""
import json
import time

ECART = 20          # s, le début d'une utilisation bouge un peu selon la période analysée


def creer_tables(db):
    db.execute("""CREATE TABLE IF NOT EXISTS corrections(tableau TEXT, debut INTEGER, fin INTEGER, p1 REAL, p2 REAL, p3 REAL,
        refus TEXT, nom TEXT, fait INTEGER, cree INTEGER, PRIMARY KEY(tableau, debut)) WITHOUT ROWID""")


def lire(db):
    """Les plus récentes d'abord. `nom` vide : on sait seulement ce que ce n'était pas."""
    return [{"tableau": t, "debut": a, "fin": b, "v": v, "refus": json.loads(r), "nom": n} for t, a, b, *v, r, n in
            db.execute("SELECT tableau,debut,fin,p1,p2,p3,refus,nom FROM corrections ORDER BY fait DESC, debut DESC")]


def poser(db, tableau, c, refus, nom, cree=0):
    """`c` : l'utilisation corrigée ; `cree` : 1 si l'appareil est né de cette correction, 2 s'il a aussi été rangé dans la maison ; `fin` reste vide tant qu'elle n'est pas terminée, sa durée n'apprend rien."""
    db.execute("INSERT OR REPLACE INTO corrections VALUES(?,?,?,?,?,?,?,?,?,?)",
               (tableau, c["debut"], c["fin"] if c["complet"] else None, *c["v"], json.dumps(sorted(refus), ensure_ascii=False), nom, int(time.time()), cree))


def retirer(db, tableau, debut):
    """Retire une correction. Rend (nom, cree) de l'appareil qui n'existait que pour elle, sinon None."""
    cle = "tableau=? AND debut=?"
    l = db.execute(f"SELECT nom,cree FROM corrections WHERE {cle}", (tableau, debut)).fetchone()
    db.execute(f"DELETE FROM corrections WHERE {cle}", (tableau, debut))
    if not l or not l[1]:
        return None
    autre = db.execute("SELECT tableau,debut FROM corrections WHERE nom=? LIMIT 1", l[:1]).fetchone()
    if autre:                                       # une autre utilisation porte encore ce nom : elle prend le relais
        db.execute(f"UPDATE corrections SET cree=? WHERE {cle}", (l[1], *autre))
        return None
    return l


def adopter(db, nom):
    """L'utilisateur a repris l'appareil à son compte : annuler une correction ne l'effacera plus."""
    db.execute("UPDATE corrections SET cree=0 WHERE nom=?", (nom,))


def renommer(db, ancien, nom):
    """L'appareil change de nom, ou disparaît (`nom` vide) : ses corrections suivent."""
    adopter(db, ancien)
    for k in lire(db):
        if ancien == k["nom"] or nom and ancien in k["refus"]:
            refus = [nom if nom and x == ancien else x for x in k["refus"]]
            db.execute("UPDATE corrections SET nom=?, refus=? WHERE tableau=? AND debut=?",
                       (nom if k["nom"] == ancien else k["nom"], json.dumps(sorted(set(refus)), ensure_ascii=False), k["tableau"], k["debut"]))
