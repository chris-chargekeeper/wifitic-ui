"""Appareils nommés par l'utilisateur : une signature, et celles des doublons qu'il a regroupés avec.

Un doublon garde sa ligne, avec dans `meme` le nom de l'appareil qui l'a absorbé : séparer remet tout comme avant.
"""
import json

import corrections

VISIBLE = "coalesce(meme,'')=''"


def creer_colonnes(db, ajouter):
    ajouter(db, "appareils", "tableau", "TEXT DEFAULT ''")
    ajouter(db, "appareils", "variable", "INTEGER DEFAULT 0")    # puissance qui monte par paliers
    ajouter(db, "appareils", "meme", "TEXT DEFAULT ''")
    ajouter(db, "appareils", "anonyme", "INTEGER DEFAULT 0")     # doublon qui n'a jamais eu de nom à lui
    ajouter(db, "appareils", "place", "TEXT DEFAULT ''")         # sa place dans la maison avant le regroupement


def racines(db):
    """Nom de chaque appareil -> nom sous lequel il compte."""
    parent = {n: m or "" for n, m in db.execute("SELECT nom,meme FROM appareils")}
    out = {}
    for n in parent:
        r, vus = n, set()
        while parent.get(r) and r not in vus:
            vus.add(r)
            r = parent[r]
        out[n] = r
    return out


def lire(db):
    """{nom: {"v", "lieu" (vide : la maison), "formes": [(signature, variable)]}}, doublons regroupés."""
    racine, out = racines(db), {}
    lignes = db.execute("SELECT nom,p1,p2,p3,tableau,variable FROM appareils ORDER BY coalesce(meme,'')<>'', rowid").fetchall()
    for n, a, b, c, lieu, variable in lignes:
        if racine[n] == n:
            out[n] = {"v": [a, b, c], "lieu": lieu or "", "formes": [([a, b, c], bool(variable))]}
    for n, a, b, c, _, variable in lignes:
        if racine[n] != n and racine[n] in out:
            out[racine[n]]["formes"].append(([a, b, c], bool(variable)))
    return out


def doublons(db):
    racine = racines(db)
    return [{"nom": n, "avec": racine[n], "anonyme": bool(x), "v": v} for n, x, *v in
            db.execute("SELECT nom,anonyme,p1,p2,p3 FROM appareils ORDER BY rowid") if racine[n] != n]


def corrigees(db):
    """Corrections, sous le nom que porte aujourd'hui chaque appareil."""
    racine = racines(db)
    out = []
    for k in corrections.lire(db):
        nom = racine.get(k["nom"], k["nom"])
        out.append({**k, "nom": nom, "refus": sorted({racine.get(x, x) for x in k["refus"]} - {nom})})
    return out


def renommer(db, ancien, nom):
    db.execute("UPDATE appareils SET meme=? WHERE meme=?", (nom, ancien))
    corrections.renommer(db, ancien, nom)
    db.execute("UPDATE changements SET sujet=? WHERE sujet=?", (nom, ancien))


def absorber(db, nom, avec, noeud=None):
    corrections.adopter(db, nom)
    corrections.adopter(db, avec)
    db.execute("UPDATE appareils SET meme=?, place=? WHERE nom=?", (avec, json.dumps(noeud, ensure_ascii=False) if noeud else "", nom))


def absorber_inconnu(db, avec, v, variable):
    pris = {n for n, in db.execute("SELECT nom FROM appareils")}
    nom = next(x for k in range(2, len(pris) + 3) if (x := f"{avec} ({k})") not in pris)
    corrections.adopter(db, avec)
    db.execute("INSERT INTO appareils(nom,p1,p2,p3,variable,meme,anonyme) VALUES(?,?,?,?,?,?,1)", (nom, *v, int(variable), avec))


def separer(db, nom):
    """Rend (tableau, place dans la maison) de l'appareil qui réapparaît, ou None s'il n'avait pas de nom."""
    l = db.execute("SELECT anonyme,tableau,place FROM appareils WHERE nom=? AND coalesce(meme,'')<>''", (nom,)).fetchone()
    if not l:
        raise ValueError("cet appareil n'est plus regroupé, recharge la page")
    if l[0]:
        db.execute("DELETE FROM appareils WHERE nom=?", (nom,))
        return None
    db.execute("UPDATE appareils SET meme='', place='' WHERE nom=?", (nom,))
    return l[1] or "", json.loads(l[2]) if l[2] else None


def oublier(db, nom):
    """Ses doublons nommés réapparaissent, les autres redeviennent inconnus."""
    db.execute("DELETE FROM appareils WHERE nom=? OR meme=? AND anonyme=1", (nom, nom))
    db.execute("UPDATE appareils SET meme='', place='' WHERE meme=?", (nom,))
    corrections.renommer(db, nom, "")
