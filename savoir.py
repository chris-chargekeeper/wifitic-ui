"""Ce que l'utilisateur sait de sa maison, et que le signal ne dit pas : « mon forage est en triphasé », « je n'ai pas de bouilloire ».

Ces réponses écartent les suggestions impossibles, pour tous les appareils inconnus et pour les suivants.
"""
import functools
import json
import re
import time

import traces
from langues import LANGUES, dico

# Appareils qu'on n'a presque jamais en deux exemplaires : celui qui porte ce nom dit si c'est du triphasé.
UNIQUES = {"pompe de forage": ("forage",), "ballon d'eau chaude": ("ballon", "chauffe-eau"), "pompe de filtration": ("filtration",),
           "plaque de cuisson": ("plaque",), "borne de recharge": ("voiture", "borne", "wallbox", "zaptec", "tesla")}


def creer_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS savoir(id INTEGER PRIMARY KEY, type TEXT, genre TEXT, signature TEXT DEFAULT '',
        tableau TEXT DEFAULT '', fait INTEGER)""")
    if db.execute("SELECT 1 FROM savoir WHERE type='charge de voiture'").fetchone():     # ancien nom de ce type
        db.execute("UPDATE savoir SET type='borne de recharge' WHERE type='charge de voiture'")


def lire(db):
    """Les plus récentes d'abord. genre : « 1 » ou « 3 » phases, « absent » de la maison, « pas » celui-ci (avec sa signature)."""
    return [{"id": i, "type": t, "genre": g, "v": json.loads(v) if v else None, "tableau": n} for i, t, g, v, n in
            db.execute("SELECT id,type,genre,signature,tableau FROM savoir ORDER BY fait DESC, id DESC")]


def poser(db, type_, genre, v=None, tableau=""):
    p = traces.PORTRAITS.get(type_)
    if not p or genre not in ("1", "3", "absent", "pas") or genre in "13" and int(genre) not in p["phases"]:
        raise ValueError("cette suggestion a changé entre-temps, recharge la page")
    signature = ""
    if genre == "pas":
        v = [float(x) for x in v or ()]
        if len(v) != 3 or not all(0 <= x < 1e5 for x in v) or not any(v):
            raise ValueError("cette suggestion a changé entre-temps, recharge la page")
        signature = json.dumps([round(x) for x in v])
    else:                                           # une réponse sur l'appareil remplace la précédente
        db.execute("DELETE FROM savoir WHERE type=? AND genre<>'pas'", (type_,))
    db.execute("INSERT INTO savoir(type,genre,signature,tableau,fait) VALUES(?,?,?,?,?)", (type_, genre, signature, tableau, int(time.time())))


def retirer(db, id_):
    db.execute("DELETE FROM savoir WHERE id=?", (id_,))


# Autres façons courantes de nommer un appareil, pour lui prêter ses horaires typiques.
AUTRES = {"machine à café": ("café", "cafetière", "expresso", "espresso", "nespresso", "senseo", "coffee"), "grille-pain": ("toaster",), "défroisseur": ("défroisseuse", "steamer"), "fer à repasser": ("repassage", "centrale vapeur"), "appareil à raclette": ("raclette",), "sèche-cheveux": ("sèche cheveux",),
          "micro-ondes": ("micro-onde", "micro onde"), "lave-linge": ("machine à laver",), "sèche-linge": ("sèche linge",),
          "lave-vaisselle": ("lave vaisselle",), "plaque de cuisson": ("plaque", "induction")}


def mots(type_):
    return {type_, *UNIQUES.get(type_, ()), *AUTRES.get(type_, ()), *(dico(l)["noms"].get(type_, type_) for l in LANGUES),
            *(dico(l)["phrases"].get(type_[0].upper() + type_[1:], type_) for l in LANGUES)}      # nom proposé par les modèles de maison


@functools.lru_cache(512)
def type_de(nom):
    """Type d'appareil derrière un nom choisi par l'utilisateur, ou None. Le mot le plus long l'emporte : un « four à micro-ondes » n'est pas un four."""
    bas = nom.casefold()
    vus = [(len(m), t) for t in traces.PORTRAITS if not t.endswith(" ") for m in mots(t)
           if re.search(rf"(?<!\w){re.escape(m.casefold())}", bas) or not m.isascii() and ord(m[0]) > 0x250 and m.casefold() in bas]
    return max(vus)[1] if vus else None


def appris(noms, faits):
    """{type: (phases, nom)} d'après les appareils déjà nommés : `noms` {nom: nombre de phases}. Une réponse de l'utilisateur l'emporte."""
    dits = {f["type"] for f in faits if f["genre"] != "pas"}
    out = {}
    for t in UNIQUES:
        vus = [(n, nom) for nom, n in noms.items() if n in (1, 3) and any(m.casefold() in nom.casefold() for m in mots(t))]
        if t not in dits and len({n for n, _ in vus}) == 1:
            out[t] = vus[0]
    return out


def trancher(pistes):
    """Un appareil unique n'est pas à la fois en monophasé et en triphasé : [(type, phases)] à ne plus proposer.

    `pistes` : (types suggérés, nombre de phases, crédit de chaque type) de chaque inconnu ; la suggestion la plus crédible l'emporte.
    """
    out = set()
    for t in UNIQUES:
        mieux = {n: max((v.get(t, 0) for noms, m, v in pistes if m == n and t in noms), default=0) for n in (1, 3)}
        if all(mieux.values()):
            out.add((t, min(mieux, key=mieux.get)))
    return out


def ecarter(faits, deduits, v, tableau, phases, pareil):
    """(types impossibles pour cette trace, types dont le nombre de phases est confirmé). `pareil(a, b)` compare deux signatures."""
    non, oui = set(), set()
    for t, n in [(f["type"], int(f["genre"])) for f in faits if f["genre"] in ("1", "3")] + [(t, n) for t, (n, _) in deduits.items()]:
        # Deux phases ne sont ni l'un ni l'autre : on n'en conclut rien.
        (oui if n == phases else non if phases in (1, 3) else set()).add(t)
    non |= {f["type"] for f in faits if f["genre"] == "absent" or f["genre"] == "pas" and f["tableau"] == tableau and pareil(f["v"], v)}
    return non, oui - non
