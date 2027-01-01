"""Ma maison : tableaux, secteurs, pièces et appareils, rangés librement en arbre.

L'arbre est une liste de nœuds {id, parent, genre, nom, capteur, icone, va}, gardée dans les réglages de la base.
Chaque kWh est rangé à un seul endroit : la somme de l'arbre et du non réparti est le total du compteur.
"""
import json
import re

import appareils
import savoir
from analyse import FOND, MAISON, PETITS, RESTE
from langues import T

GENRES = ("tableau", "secteur", "piece", "appareil")
MAXI, PROFONDEUR = 300, 8


def lire(db):
    l = db.execute("SELECT valeur FROM reglages WHERE cle='maison'").fetchone()
    return json.loads(l[0]) if l else {"rev": 0, "noeuds": []}


def ecrire(db, noeuds, rev):
    db.execute("INSERT OR REPLACE INTO reglages VALUES('maison',?)", (json.dumps({"rev": rev, "noeuds": noeuds}, ensure_ascii=False),))


def verifier(noeuds, capteurs=()):
    """Arbre propre, ou une erreur claire. `capteurs` : tableaux équipés d'un capteur."""
    if not isinstance(noeuds, list) or len(noeuds) > MAXI:
        raise ValueError(T("{0} éléments au maximum", MAXI))
    out = {}
    for n in noeuds:
        i, nom = str(n["id"]), " ".join(str(n["nom"]).split())[:40]
        if not re.fullmatch(r"[a-z0-9]{1,16}", i) or i in out or n["genre"] not in GENRES:
            raise ValueError("arbre illisible")
        if not nom:
            raise ValueError("il manque un nom")
        c = n.get("capteur") or (nom if nom in capteurs and n["genre"] != "appareil" else None)
        out[i] = {"id": i, "parent": n.get("parent") or None, "genre": n["genre"], "nom": nom, "capteur": c and str(c)[:40]}
        if re.fullmatch(r"[a-z]{1,16}", str(n.get("icone") or "")):     # nom d'un dessin de pictos.js ; absent : il suit le nom
            out[i]["icone"] = n["icone"]
        if isinstance(n.get("va"), (int, float)) and 0 < n["va"] < 300 and n["genre"] == "appareil":    # mesuré par l'assistant, trop petit pour être suivi
            out[i]["va"] = round(n["va"])
    for n in out.values():
        p, vus = n["parent"], 0
        while p:
            if p not in out or out[p]["genre"] == "appareil" or vus > PROFONDEUR:
                raise ValueError("cet élément ne peut pas être rangé là")
            p, vus = out[p]["parent"], vus + 1
    noms = [n["nom"].casefold() for n in out.values() if n["genre"] == "appareil"]
    double = next((n["nom"] for n in out.values() if n["genre"] == "appareil" and noms.count(n["nom"].casefold()) > 1), None)
    if double:
        raise ValueError(T("« {0} » existe déjà : précise, par exemple « {0} salon »", double))
    if any(n["genre"] == "appareil" and n["nom"] in (FOND, RESTE, PETITS, MAISON) for n in out.values()):
        raise ValueError("ce nom est réservé")
    pris = [n["capteur"] for n in out.values() if n["capteur"]]
    if len(pris) != len(set(pris)):
        raise ValueError("un capteur ne peut mesurer qu'un seul élément")
    return list(out.values())


def ancetres(noeud, par_id):
    while noeud["parent"]:
        noeud = par_id[noeud["parent"]]
        yield noeud


def branche(noeud, par_id):
    """Tableau d'un appareil au sens de l'analyse : le capteur le plus proche, sinon le tableau le plus proche."""
    haut = list(ancetres(noeud, par_id))
    return next((n["capteur"] for n in haut if n["capteur"]), None) or next((n["nom"] for n in haut if n["genre"] == "tableau"), None)


def enregistrer(db, noeuds, rev):
    """Garde l'arbre, renomme et rattache les appareils reconnus. Vrai si l'analyse est à refaire."""
    avant = lire(db)
    if rev != avant["rev"]:
        raise ValueError("ta maison a été modifiée ailleurs, recharge la page")
    mesure = lambda n: db.execute("SELECT 1 FROM tableaux WHERE tableau=? LIMIT 1", (n,)).fetchone()
    capteurs = {str(n.get("nom")) for n in noeuds if mesure(str(n.get("nom")))} if isinstance(noeuds, list) else ()
    noeuds = verifier(noeuds, capteurs)
    connus = {n: t or "" for n, t in db.execute(f"SELECT nom,tableau FROM appareils WHERE {appareils.VISIBLE}")}
    pris = {n for n, in db.execute("SELECT nom FROM appareils")}        # doublons regroupés compris
    anciens = {n["id"]: n["nom"] for n in avant["noeuds"] if n["genre"] == "appareil"}
    par_id, change = {n["id"]: n for n in noeuds}, False
    with db:
        for n in noeuds:
            if n["genre"] != "appareil":
                continue
            a = anciens.get(n["id"])
            if a in connus and n["nom"] not in connus:
                if n["nom"] in pris or mesure(n["nom"]):
                    raise ValueError("ce nom est déjà utilisé")
                db.execute("UPDATE appareils SET nom=? WHERE nom=?", (n["nom"], a))
                appareils.renommer(db, a, n["nom"])
                pris = pris - {a} | {n["nom"]}
                connus[n["nom"]], change = connus.pop(a), True
            t = branche(n, par_id)
            t = "" if t == MAISON else t
            if n["nom"] in connus and t is not None and t != connus[n["nom"]]:
                db.execute("UPDATE appareils SET tableau=? WHERE nom=?", (t, n["nom"]))
                change = True
        ecrire(db, noeuds, rev + 1)
    return change


def suivre(db, ancien, nom, tableau):
    """Un appareil vient d'être nommé : l'arbre suit, et le range s'il connaît déjà son tableau."""
    x = lire(db)
    noeuds, nom = x["noeuds"], str(nom).strip()[:40]
    if not noeuds or any(n["genre"] == "appareil" and (n["nom"] == nom or n["nom"] != ancien and n["nom"].casefold() == nom.casefold()) for n in noeuds):
        return                                      # « four » devenu « Four » est bien le même
    n = next((n for n in noeuds if n["genre"] == "appareil" and n["nom"] == ancien), None)
    p = next((n for n in noeuds if n["genre"] != "appareil" and (tableau or MAISON) in (n["capteur"], n["genre"] == "tableau" and n["nom"])), None)
    if n:
        n["nom"] = nom
    elif p and len(noeuds) < MAXI:
        i = next(f"n{k}" for k in range(1, MAXI + 2) if all(m["id"] != f"n{k}" for m in noeuds))
        noeuds.append({"id": i, "parent": p["id"], "genre": "appareil", "nom": nom, "capteur": None})
    else:
        return
    with db:
        ecrire(db, noeuds, x["rev"] + 1)


def remettre(db, noeud, nom, tableau):
    """Rend à un appareil sa place d'avant, ou à défaut celle de son tableau."""
    x = lire(db)
    ids = {n["id"] for n in x["noeuds"]}
    if noeud and noeud["parent"] in ids | {None} and len(ids) < MAXI:
        i = noeud["id"] if noeud["id"] not in ids else next(f"n{k}" for k in range(1, MAXI + 2) if f"n{k}" not in ids)
        ecrire(db, [*x["noeuds"], {**noeud, "id": i, "nom": nom}], x["rev"] + 1)
    else:
        suivre(db, None, nom, tableau)


def retirer(db, nom):
    """Enlève un appareil de l'arbre, s'il y est encore, et le rend."""
    x = lire(db)
    noeuds = [n for n in x["noeuds"] if n["genre"] != "appareil" or n["nom"] != nom]
    if len(noeuds) < len(x["noeuds"]):
        ecrire(db, noeuds, x["rev"] + 1)
    return next((n for n in x["noeuds"] if n["genre"] == "appareil" and n["nom"] == nom), None)


def repartir(noeuds, r):
    """Range l'énergie de l'analyse `r` (None : aucune mesure) dans l'arbre."""
    r = r or {"postes": [], "groupes": [], "tableaux": [], "absents": [], "prix": False}
    par_id = {n["id"]: n for n in noeuds}
    noms = {n["nom"]: n["id"] for n in noeuds if n["genre"] == "appareil"}
    capteurs = {n["capteur"]: n["id"] for n in noeuds if n["capteur"]}
    propre = {i: [0.0, 0.0] for i in par_id}
    sources = {i: {} for i in par_id}               # origine mesurée (None : estimation) -> kWh, sous chaque nœud
    pleins, ranger, anonymes, diffus = {}, [], [0, 0.0, 0.0], [0.0, 0.0]

    def poser(i, kwh, cout, source):
        propre[i][0] += kwh
        propre[i][1] += cout
        for n in (par_id[i], *ancetres(par_id[i], par_id)):
            sources[n["id"]][source] = sources[n["id"]].get(source, 0) + kwh

    for p in r["postes"]:
        nom, kwh, cout, genre = p["nom"], p["kwh"], p["cout"], p["genre"]
        if genre == "mesuré":
            pleins[nom] = kwh
            dedans = [g for g in r["groupes"] if g["connu"] and g["tableau"] == nom and g["kwh"] > 0]
            k = min(1, kwh / (sum(g["kwh"] for g in dedans) or 1))
            for g in dedans:
                if g["nom"] in noms:
                    poser(noms[g["nom"]], g["kwh"] * k, cout * g["kwh"] * k / kwh, nom)
                    kwh, cout = kwh - g["kwh"] * k, cout - cout * g["kwh"] * k / kwh
                else:
                    ranger.append({"nom": g["nom"], "genre": "appareil", "kwh": g["kwh"] * k, "cout": cout * g["kwh"] * k / kwh, "dans": nom})
            i = capteurs.get(nom)
        else:
            i = noms.get(nom)
            if genre == "sessions":                 # les recharges importées vont à la borne, quel que soit son nom
                i = i or next((j for n, j in noms.items() if savoir.type_de(n) == "borne de recharge"), None)
                pleins[nom] = kwh
        if i:
            poser(i, kwh, cout, nom if nom in pleins else None)
        elif genre in ("mesuré", "sessions", "reconnu"):
            ranger.append({"nom": nom, "genre": "capteur" if genre == "mesuré" else "appareil", "kwh": kwh, "cout": cout, "dans": None})
        elif genre == "à nommer":
            anonymes = [anonymes[0] + 1, anonymes[1] + kwh, anonymes[2] + cout]
        else:
            diffus = [diffus[0] + kwh, diffus[1] + cout]
    vus = {x["nom"] for x in ranger}
    ranger += [{"nom": a["nom"], "genre": "appareil", "kwh": 0, "cout": 0, "dans": None} for a in r["absents"] if a["nom"] not in noms and a["nom"] not in vus]
    connus = {g["nom"] for g in r["groupes"] if g["connu"]} | {a["nom"] for a in r["absents"]} | {p["nom"] for p in r["postes"] if p["genre"] == "sessions"}

    total = {i: [0.0, 0.0] for i in par_id}
    for i, (k, c) in propre.items():
        for n in (par_id[i], *ancetres(par_id[i], par_id)):
            total[n["id"]][0] += k
            total[n["id"]][1] += c
    out = []
    for n in noeuds:
        s = {a: k for a, k in sources[n["id"]].items() if k > 0.01}
        out.append({**n, "kwh": total[n["id"]][0], "cout": total[n["id"]][1], "propre": propre[n["id"]],
                    "mesure": bool(s) and all(a is not None and k > 0.99 * pleins[a] for a, k in s.items()),
                    "connu": n["genre"] != "appareil" or n["nom"] in connus or n["capteur"] in r["tableaux"]})
    return {"noeuds": out, "ranger": ranger, "anonymes": anonymes, "diffus": diffus, "capteurs": list(r["tableaux"]), "prix": bool(r["prix"]),
            "kwh": sum(p["kwh"] for p in r["postes"]), "cout": sum(p["cout"] for p in r["postes"])}
