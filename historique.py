"""Historique long : années, mois, pics, tarifs et factures.

Tout part de l'index du compteur, connu par les relevés du fournisseur puis par le WifiTIC.
Un relevé daté du 27 vaut pour la fin de cette journée.
"""
from __future__ import annotations

import csv
import json
import re
from datetime import date, timedelta

import imports
from langues import T
from analyse import PARIS, PAS, TROU, VOITURE, datetime, grille, jour_de, local, minuit, quart, wh
from tarifs import tarif, verifier

HIVER, ETE = (11, 12, 1, 2, 3), (5, 6, 7, 8, 9)


def ajouter_colonne(db, table, colonne, genre):
    """Sans erreur si un autre programme fait la même chose au même moment."""
    absente = lambda: colonne not in [c[1] for c in db.execute(f"PRAGMA table_info({table})")]
    if absente():
        db.execute("BEGIN IMMEDIATE")
        with db:
            if absente():
                db.execute(f"ALTER TABLE {table} ADD COLUMN {colonne} {genre}")


def creer_tables(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS releves(jour TEXT PRIMARY KEY, idx REAL, approx INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS quotidien(jour TEXT PRIMARY KEY, kwh REAL);
        CREATE TABLE IF NOT EXISTS factures(debut TEXT, fin TEXT, montant REAL, kwh REAL, PRIMARY KEY(debut, fin));
        CREATE TABLE IF NOT EXISTS bilans(jour TEXT PRIMARY KEY, pic REAL, pic_ts INTEGER, quarts TEXT);
        CREATE TABLE IF NOT EXISTS reglages(cle TEXT PRIMARY KEY, valeur TEXT);
    """)
    for c in ("energie", "abonnement"):             # parts hors taxes ; le reste du montant est fait de taxes
        ajouter_colonne(db, "factures", c, "REAL")


# ---------------------------------------------------------------- saisie

def nombre_positif(x, nom, maxi=1e7):
    x = float(str(x).replace(",", ".").replace(" ", ""))
    if not 0 <= x <= maxi:
        raise ValueError(T("{0} : valeur hors limites", T(nom)))
    return x


def verifier_date(j, avance=1):
    """Une date absurde rendrait l'historique incalculable. Un jour d'avance : l'horloge d'un serveur n'est pas à l'heure de Paris."""
    if not date(2005, 1, 1) <= j <= date.today() + timedelta(avance):
        raise ValueError("cette date est impossible")
    return j


def ajouter_releve(db, jour, idx, approx=False):
    jour, idx = verifier_date(date.fromisoformat(jour)).isoformat(), nombre_positif(idx, "index")
    avant = db.execute("SELECT max(idx) FROM releves WHERE jour<?", (jour,)).fetchone()[0]
    apres = db.execute("SELECT min(idx) FROM releves WHERE jour>?", (jour,)).fetchone()[0]
    if (avant is not None and idx < avant) or (apres is not None and idx > apres):
        raise ValueError("cet index n'est pas cohérent avec les relevés voisins")
    with db:
        db.execute("INSERT OR REPLACE INTO releves VALUES(?,?,?)", (jour, idx, int(approx)))


def importer_releves(db, texte):
    """Fichier « Mes relèves » de TotalEnergies. Seuls la date et l'index sont gardés, pas le numéro de compteur."""
    lignes = list(csv.reader(texte.lstrip("\ufeff").splitlines(), delimiter=";"))
    entete = [c.lower() for c in lignes[0]] if lignes else []
    try:
        i_date = next(i for i, c in enumerate(entete) if "date" in c)
        i_idx = next(i for i, c in enumerate(entete) if c.startswith("rel"))
    except StopIteration:
        raise ValueError("colonnes « Date de la relève » et « Relève » introuvables") from None
    lus = {}
    for l in lignes[1:]:
        if len(l) <= max(i_date, i_idx) or not l[i_date].strip():
            continue
        # Une ligne peut porter plusieurs registres (heures pleines et creuses) : l'index est leur somme.
        valeurs = re.findall(r"(\d[\d \u00a0\u202f]*(?:,\d+)?)\s*kWh", l[i_idx][:200])
        if valeurs:
            lus[datetime.strptime(l[i_date].strip(), "%d/%m/%Y").date().isoformat()] = sum(
                float(re.sub(r"\s", "", v).replace(",", ".")) for v in valeurs)
    if not lus:
        raise ValueError("aucun relevé dans ce fichier")
    return enregistrer_index(db, lus)


def enregistrer_index(db, lus):
    for j, v in lus.items():
        verifier_date(date.fromisoformat(j))
        nombre_positif(v, "index")
    tous = {**dict(db.execute("SELECT jour,idx FROM releves")), **lus}
    suite = [tous[j] for j in sorted(tous)]
    if suite != sorted(suite):
        raise ValueError("ces index ne se suivent pas avec ceux déjà enregistrés (changement de compteur ?)")
    with db:
        db.executemany("INSERT OR REPLACE INTO releves VALUES(?,?,0)", lus.items())
    return len(lus)


def importer(db, octets, choix=None):
    """Importe un fichier de n'importe quel format connu, ou avec les colonnes choisies. Rend une phrase pour l'utilisateur."""
    tables = [t for t in imports.lire_tables(octets) if any(any(l) for l in t)]
    if not tables:
        raise ValueError("fichier vide")
    if choix:
        lignes = max(tables, key=len)
        genre, lus = imports.au_choix(lignes, int(choix["date"]), int(choix["valeur"]), choix["nature"])
        if genre == "index":
            return T("{0} relevés d'index lus", enregistrer_index(db, {j.isoformat(): v for j, v in lus.items()}))
        return enregistrer_jours(db, lus)
    jours, reconnu = {}, False
    for t in tables:
        titres = " ".join(t[0]).lower()
        if re.search("date de la r[eé]l", titres):              # « Mes relèves » de TotalEnergies
            return T("{0} relevés d'index lus", importer_releves(db, octets.decode("utf-8-sig", "replace")))
        if (r := imports.reconnaitre(t)) is not None:
            reconnu = True
            jours.update(r)
    if not reconnu:
        raise imports.Inconnu(max(tables, key=len))
    return enregistrer_jours(db, jours)


def enregistrer_jours(db, jours):
    jours = imports.verifier_jours(jours, date.today())
    releves = [(date.fromisoformat(j), i) for j, i in db.execute("SELECT jour,idx FROM releves ORDER BY jour")]
    for (a, x), (b, y) in zip(releves, releves[1:]):
        k = [jours.get(a + timedelta(n)) for n in range(1, (b - a).days + 1)]
        if len(k) >= 20 and None not in k and abs(sum(k) - (y - x)) > max(20, 0.2 * (y - x)):
            raise ValueError(T("du {0} au {1}, ce fichier compte {2} et tes relevés {3} : est-ce le bon compteur ?",
                               f"{a:%d/%m/%Y}", f"{b:%d/%m/%Y}", wh(sum(k), 0, y - x), wh(y - x, 0)))
    with db:
        db.executemany("INSERT OR REPLACE INTO quotidien VALUES(?,?)", [(j.isoformat(), k) for j, k in jours.items()])
    return T("{0} jours lus, du {1} au {2}", len(jours), f"{min(jours):%d/%m/%Y}", f"{max(jours):%d/%m/%Y}")


def ajouter_facture(db, debut, fin, montant, kwh=None, energie=None, abonnement=None):
    a, b = verifier_date(date.fromisoformat(debut), 366), verifier_date(date.fromisoformat(fin), 366)
    if b < a:
        raise ValueError("la fin précède le début")
    montant = nombre_positif(montant, "montant")
    kwh, energie, abonnement = (nombre_positif(x, n) if x not in (None, "") else None
                                for x, n in ((kwh, "kWh"), (energie, "énergie"), (abonnement, "abonnement")))
    if (energie or 0) + (abonnement or 0) > montant:
        raise ValueError("l'énergie et l'abonnement dépassent le total")
    # Le site écrit « du 27 au 27 » : le premier 27 est le jour du relevé précédent, pas un jour consommé.
    index = Index(db)
    if index.a(a) and not index.a(a - timedelta(1)) and b > a:
        a += timedelta(1)
    if kwh is None and (x := index.entre(a - timedelta(1), b)):
        kwh = x[0]
    with db:
        db.execute("INSERT OR REPLACE INTO factures(debut,fin,montant,kwh,energie,abonnement) VALUES(?,?,?,?,?,?)",
                   (a.isoformat(), b.isoformat(), montant, kwh, energie, abonnement))


def supprimer(db, genre, cle):
    with db:
        if genre == "releve":
            db.execute("DELETE FROM releves WHERE jour=?", (cle,))
        elif genre == "facture":
            db.execute("DELETE FROM factures WHERE debut||'/'||fin=?", (cle,))
        elif genre == "quotidien":
            db.execute("DELETE FROM quotidien")
        else:
            raise ValueError("genre inconnu")


# ---------------------------------------------------------------- tarifs

def position(db, cfg):
    """Lieu choisi dans l'interface, sinon celui de config.json."""
    l = db.execute("SELECT valeur FROM reglages WHERE cle='meteo'").fetchone()
    return json.loads(l[0]) if l else cfg["meteo"]


def choisir_position(db, d):
    """Enregistre un lieu arrondi à environ 10 km ; None le retire. Changer de lieu efface les températures."""
    with db:
        db.execute("DELETE FROM reglages WHERE cle='meteo'")
        db.execute("DELETE FROM temperatures")
        if d:
            lat, lon = float(d["latitude"]), float(d["longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("position impossible")
            db.execute("INSERT INTO reglages VALUES('meteo',?)",
                       (json.dumps({"lieu": str(d.get("lieu", ""))[:80], "latitude": round(lat, 1), "longitude": round(lon, 1)}),))


def cause_meteo(m):
    """La météo peut-elle expliquer une hausse par rapport au même mois un an plus tôt ?"""
    if not m["avant"] or m["temp"] is None or m["temp_avant"] is None or m["kwh"] < 1.15 * m["avant"]:
        return None
    ecart = m["temp"] - m["temp_avant"]
    if m["temp"] < 17:                              # saison de chauffage
        return "meteo" if ecart <= -1 else "autre" if ecart >= -0.3 else None
    if m["temp"] > 20:                              # saison de clim
        return "meteo" if ecart >= 1 else "autre" if ecart <= 0.3 else None
    return "autre"


def lire_tarifs(db, cfg):
    l = db.execute("SELECT valeur FROM reglages WHERE cle='tarifs'").fetchone()
    if l:
        return json.loads(l[0])
    return [{"nom": "Tarif actuel", "prix": cfg["prix"], "abonnement": None, "actuel": True, "estime": False}] if cfg["prix"] else []


def enregistrer_tarifs(db, tarifs):
    out = []
    for t in tarifs:
        p, nom = t["prix"], str(t["nom"]).strip()[:40]
        p = verifier(p, lambda x: nombre_positif(x, "prix", 5))
        tarif(p)                                    # refuse une plage illisible
        if not nom or not p:
            raise ValueError("nom ou prix manquant")
        abo = t.get("abonnement")
        out.append({"nom": nom, "prix": p, "abonnement": None if abo in (None, "") else nombre_positif(abo, "abonnement", 1000),
                    **{c: nombre_positif(t[c], "prix hors taxes", 1000) for c in ("energie_ht", "abonnement_ht") if t.get(c) not in (None, "")},
                    "actuel": bool(t.get("actuel")), "estime": bool(t.get("estime"))})
    if len(out) > 8:
        raise ValueError("8 offres au plus")
    if sum(t["actuel"] for t in out) != 1:
        raise ValueError("un seul tarif doit être l'actuel")
    with db:
        db.execute("INSERT OR REPLACE INTO reglages VALUES('tarifs',?)", (json.dumps(out),))


def revente(db):
    """€ par kWh injecté, ou None."""
    l = db.execute("SELECT valeur FROM reglages WHERE cle='revente'").fetchone()
    return json.loads(l[0]) if l else None


def choisir_revente(db, prix):
    p = None if prix in (None, "") else nombre_positif(prix, "prix de revente", 5)
    with db:
        db.execute("INSERT OR REPLACE INTO reglages VALUES('revente',?)", (json.dumps(p),))


def fournisseur(db):
    l = db.execute("SELECT valeur FROM reglages WHERE cle='fournisseur'").fetchone()
    return json.loads(l[0]) if l else ""


def choisir_fournisseur(db, nom):
    """Nom libre, vide pour le retirer."""
    with db:
        db.execute("INSERT OR REPLACE INTO reglages VALUES('fournisseur',?)", (json.dumps(" ".join(str(nom or "").split())[:40]),))


def tarif_depuis(db, cfg, cle):
    """Cale le tarif de base actuel sur un montant réel détaillé."""
    l = db.execute("SELECT debut,fin,montant,kwh,energie,abonnement FROM factures WHERE debut||'/'||fin=?", (cle,)).fetchone()
    tarifs = lire_tarifs(db, cfg)
    t = actuel(tarifs)
    if not l or not l[3] or l[4] is None or l[5] is None:
        raise ValueError("il faut les kWh, l'énergie et l'abonnement hors taxes")
    if not t or isinstance(t["prix"], dict) or not t["abonnement"]:
        raise ValueError("saisis d'abord l'abonnement TTC de ton option Base")
    n = nb_mois(date.fromisoformat(l[0]) - timedelta(1), date.fromisoformat(l[1]))
    t.update(prix=round((l[2] - t["abonnement"] * n) / l[3], 6), energie_ht=round(l[4] / l[3], 6),
             abonnement_ht=round(l[5] / n, 4), estime=False)
    enregistrer_tarifs(db, tarifs)


def actuel(tarifs):
    return next((t for t in tarifs if t["actuel"]), None)


def prix_actuel(db, cfg):
    t = actuel(lire_tarifs(db, cfg))
    return t["prix"] if t else cfg["prix"]


# ---------------------------------------------------------------- index et périodes

class Index:
    """Index du compteur en kWh à la fin d'un jour, d'après les relevés sinon les mesures."""

    def __init__(self, db):
        self.db = db
        self.releves = {date.fromisoformat(j): (i, bool(a)) for j, i, a in db.execute("SELECT jour,idx,approx FROM releves ORDER BY jour")}
        self.memo, self.suivi, self.chaine = {}, {}, {}
        self.enchainer({date.fromisoformat(j): k for j, k in db.execute("SELECT jour,kwh FROM quotidien ORDER BY jour")})

    def enchainer(self, jours):
        """Transforme les consommations quotidiennes importées en index, calés sur les relevés quand il y en a.

        Une suite de jours sans aucun index connu garde le sien, à part : on ne la compare jamais aux autres."""
        suite, avant = [], None
        for j in [*jours, None]:
            if avant and (j is None or (j - avant).days > 4):
                self.caler(suite, len(self.chaine) + 1)
                suite = []
            elif avant and (j - avant).days > 1:            # jusqu'à trois jours manquants : moyenne des voisins
                trou = (jours[avant] + jours[j]) / 2
                suite += [(avant + timedelta(n), trou, True) for n in range(1, (j - avant).days)]
            if j:
                suite.append((j, jours[j], False))
            avant = j

    def caler(self, suite, numero):
        points, x = [(suite[0][0] - timedelta(1), 0.0, False)], 0.0
        for j, k, a in suite:
            x += k
            points.append((j, x, a))
        reperes = [(n, c[0]) for n, (j, _, _) in enumerate(points) if (c := self.releves.get(j) or (self.mesure(j) if n in (0, len(points) - 1) else None))]
        for n, (j, x, a) in enumerate(points):
            if j in self.releves:
                continue
            g = next((r for r in reversed(reperes) if r[0] <= n), None)
            d = next((r for r in reperes if r[0] >= n), None)
            if g and d and g != d:                          # entre deux index, leur écart fait foi
                y, z = points[g[0]][1], points[d[0]][1]
                part = (x - y) / (z - y) if z > y else (n - g[0]) / (d[0] - g[0])
                x = g[1] + (d[1] - g[1]) * part
            elif g or d:
                r = g or d
                x += r[1] - points[r[0]][1]
            else:
                self.chaine[j] = numero
            self.suivi[j] = x, a

    def a(self, j):
        return self.releves.get(j) or self.suivi.get(j) or self.mesure(j)

    def mesure(self, j):
        if j not in self.memo:
            s = j + timedelta(1)
            t = int(datetime(s.year, s.month, s.day, tzinfo=PARIS).timestamp())
            l = self.db.execute("SELECT ts,idx FROM mesures WHERE ts<=? AND idx IS NOT NULL ORDER BY ts DESC LIMIT 1", (t,)).fetchone()
            self.memo[j] = (l[1] / 1000, False) if l and t - l[0] <= 600 else None
        return self.memo[j]

    def entre(self, a, b):
        """(kWh, approché) entre deux fins de journée, ou None."""
        if self.chaine.get(a, 0) != self.chaine.get(b, 0):
            return None
        x, y = self.a(a), self.a(b)
        return (y[0] - x[0], x[1] or y[1]) if x and y and y[0] >= x[0] else None


def un_an_avant(d, n=1):
    try:
        return d.replace(year=d.year - n)
    except ValueError:                              # 29 février
        return d.replace(year=d.year - n, day=28)


def nb_mois(a, b):
    """Nombre d'abonnements mensuels entre deux dates."""
    return (b.year - a.year) * 12 + b.month - a.month if a.day == b.day else (b - a).days * 12 / 365


def mois_suivant(d, jour):
    a, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    fin = (date(a + m // 12, m % 12 + 1, 1) - timedelta(1)).day
    return date(a, m, min(jour, fin))


def mois_avant(d, jour):
    fin = d.replace(day=1) - timedelta(1)
    return fin.replace(day=min(jour, fin.day))


def bornes(db, index, hier):
    """Fins de période : les relevés, puis le même jour de chaque mois grâce aux mesures."""
    dates = []
    for d in sorted(index.releves):                 # un relevé intermédiaire ne coupe pas un mois en deux
        if not dates or (d - dates[-1]).days >= 15:
            dates.append(d)
    premier = db.execute("SELECT min(ts) FROM mesures WHERE idx IS NOT NULL").fetchone()[0]
    suivi = sorted(index.suivi)                     # jours connus par un fichier importé
    debuts = suivi[:1] + ([local(premier).date()] if premier else [])
    if dates:
        jour, d = dates[-1].day, dates[-1]
        while suivi and (avant := mois_avant(dates[0], jour)) >= suivi[0] and index.a(avant):
            dates.insert(0, avant)
    elif debuts:                                    # sans relevé : mois du calendrier
        dates = [min(debuts)]
        jour, d = 31, dates[0].replace(day=1) - timedelta(1)
    else:
        return []
    if debuts:
        while (d := mois_suivant(d, jour)) <= hier:
            if d > dates[-1] and index.a(d):
                dates.append(d)
        dernier = hier if index.a(hier) else suivi[-1] if suivi else dates[-1]
        if dernier > dates[-1]:
            dates.append(dernier)
    return dates


def bilan_annuel(mois):
    """Répartit les 12 derniers mois entre base, hiver et été ; la base est le mois le plus sobre."""
    pleins = [m for m in mois if 25 <= m["jours"] <= 35 and not m["approx"]][-12:]
    if len(pleins) < 12 or sum(m["jours"] for m in pleins) > 372:
        return None
    base = min(m["kwh"] / m["jours"] for m in pleins)
    out = {"base": 0.0, "hiver": 0.0, "ete": 0.0, "autre": 0.0}
    for m in pleins:
        milieu = (date.fromisoformat(m["debut"]) + timedelta(m["jours"] // 2)).month
        out["base"] += base * m["jours"]
        out["hiver" if milieu in HIVER else "ete" if milieu in ETE else "autre"] += m["kwh"] - base * m["jours"]
    return {**out, "par_jour": base, "total": sum(m["kwh"] for m in pleins)}


def hausses(annees, mois):
    """Pour chaque forte hausse annuelle, les cinq mois de suite qui l'expliquent le mieux."""
    out = []
    for x, y in zip(annees, annees[1:]):
        if y["en_cours"] or y["kwh"] < 1.1 * x["kwh"]:
            continue
        ecarts = [(m, m["kwh"] - m["avant"]) for m in mois if y["debut"] <= m["debut"] and m["fin"] <= y["fin"] and m["avant"]]
        if len(ecarts) != 12:
            continue
        i = max(range(8), key=lambda i: sum(e for _, e in ecarts[i:i + 5]))
        bloc = sum(e for _, e in ecarts[i:i + 5])
        out.append({"debut": y["debut"], "fin": y["fin"], "kwh": y["kwh"] - x["kwh"], "part": bloc / (y["kwh"] - x["kwh"]),
                    "de": ecarts[i][0]["debut"], "a": ecarts[i + 4][0]["fin"]})
    return out


def projeter(index, dates, fins, civiles):
    """Estime la première année, connue en partie, d'après la part que ces mêmes dates pèsent les autres années.

    La fourchette va de la plus petite à la plus grande de ces parts.
    """
    if not fins:
        return None
    an, debut = min(fins), dates[0]
    fin = fins[an]
    connu, jours = index.entre(debut, fin), (fin - debut).days
    parts = []
    for p in civiles:
        if not p["en_cours"] and p["kwh"] and (x := index.entre(un_an_avant(debut, an - p["an"]), fins[p["an"]])):
            parts.append(x[0] / p["kwh"])
    if not connu or debut.year != an or not 45 <= jours < 350 or len(parts) < 2 or min(parts) <= 0:
        return None
    return {"an": an, "kwh": connu[0] / (sum(parts) / len(parts)), "bas": connu[0] / max(parts), "haut": connu[0] / min(parts),
            "connu": connu[0], "debut": (debut + timedelta(1)).isoformat(), "fin": fin.isoformat(), "annees": len(parts)}


# ---------------------------------------------------------------- jours, pics et profil

def bilans_jours(db, fin_ts):
    """Pic et consommation par quart d'heure de chaque jour ; les jours passés sont gardés en base."""
    premier = db.execute("SELECT min(ts) FROM mesures").fetchone()[0]
    if premier is None:
        return []
    faits = {j: (j, p, t, json.loads(q)) for j, p, t, q in db.execute("SELECT * FROM bilans")}
    auj, out, neufs, t = jour_de(fin_ts), [], [], minuit(premier)
    while t < fin_ts:
        j, suite = jour_de(t), minuit(t, 1)
        if j not in faits:
            q, pic = [0.0] * 96, (0.0, None)
            cle = k = None
            for p in grille(db, t, suite, compteur=True):
                if p is None:
                    continue
                if p[0] // 900 != cle:
                    cle, k = p[0] // 900, quart(p[0])
                q[k] += p[1] * PAS / 3.6e6
                if p[1] > pic[0]:
                    pic = p[1], p[0]
            if pic[1]:
                faits[j] = (j, pic[0], pic[1], q)
                if j != auj:
                    neufs.append((j, pic[0], pic[1], json.dumps([round(x, 4) for x in q])))
        if j in faits:
            out.append(faits[j])
        t = suite
    if neufs:
        with db:
            db.executemany("INSERT OR REPLACE INTO bilans VALUES(?,?,?,?)", neufs)
    return out


def saisons(index):
    """Consommation d'un jour d'hiver, et d'un jour de saison froide, rapportée à celle d'un jour moyen : les jours chers tombent là."""
    dates = sorted({*index.releves, *index.suivi})
    dates = [j for j in dates if j >= dates[-1] - timedelta(400)]
    periodes = [((a + (b - a) / 2).month, x[0], (b - a).days) for a, b in zip(dates, dates[1:]) if (b - a).days <= 45 and (x := index.entre(a, b))]
    if len({m for m, _, _ in periodes}) < 12:
        return {}

    def par_jour(mois):
        k, n = (sum(p[i] for p in periodes if p[0] in mois) for i in (1, 2))
        return k / n
    an, hiver, froid = par_jour(range(1, 13)), par_jour((12, 1, 2)), par_jour((11, 12, 1, 2, 3))
    return {"hiver": hiver / an, "froid": froid / an} if an else {}


def comparer(tarifs, kwh_an, semaine, week_end, saison):
    """Coût annuel de chaque offre. Un prix à l'heure exige un profil mesuré ; des jours chers, tous en hiver, exigent un an de relevés."""
    base, out = actuel(tarifs), []
    for t in tarifs:
        p, part = tarif(t["prix"]).annuel(semaine, week_end, saison) if semaine or not isinstance(t["prix"], dict) else (None, None)
        if isinstance(t["prix"], dict) and "jours" in t["prix"] and not saison:
            p = None
        r = {**t, "part_hc": part, "seuil": None, "an": kwh_an * p + 12 * (t["abonnement"] or 0) if p and kwh_an else None, "moyen": p,
             "heures": [tarif(t["prix"]).horaire(4 * h) for h in range(24)] if isinstance(t["prix"], dict) else None}
        x = t["prix"]
        if isinstance(x, dict) and "hp" in x and base and not isinstance(base["prix"], dict) and kwh_an and x["hp"] > x["hc"]:
            ecart_abo = 12 * ((t["abonnement"] or 0) - (base["abonnement"] or 0))
            r["seuil"] = ((x["hp"] - base["prix"]) * kwh_an + ecart_abo) / ((x["hp"] - x["hc"]) * kwh_an)
        out.append(r)
    return out


def presents(db, ts, cycles):
    """Ce qui tournait à un instant : tableaux mesurés, voiture en charge, appareils reconnus."""
    out = {}
    for n, in db.execute("SELECT DISTINCT tableau FROM tableaux WHERE ts>? AND ts<=?", (ts - TROU, ts)).fetchall():
        w = db.execute("SELECT p1+p2+p3 FROM tableaux WHERE tableau=? AND ts<=? ORDER BY ts DESC LIMIT 1", (n, ts)).fetchone()[0]
        if w >= 300:
            out[n] = w
    for a, b, k in db.execute("SELECT debut,fin,kwh FROM sessions WHERE debut<=? AND fin>?", (ts, ts)):
        out.setdefault(VOITURE, k * 3.6e6 / max(1, b - a))
    for n, a, b, v in cycles:
        if a <= ts < b and (n != VOITURE or VOITURE not in out):
            out[n] = v
    return [{"nom": n, "va": v} for n, v in sorted(out.items(), key=lambda x: -x[1])]


# ---------------------------------------------------------------- synthèse

def historique(db, cfg, maintenant, cycles=()):
    """`cycles` : (nom, début, fin, VA) des appareils reconnus, pour expliquer les pics récents."""
    maintenant = int(maintenant)
    index, hier = Index(db), local(maintenant).date() - timedelta(1)
    tarifs = lire_tarifs(db, cfg)
    t = actuel(tarifs)
    jours = bilans_jours(db, maintenant)
    pleins = [j for j in jours if j[0] != jour_de(maintenant)][-60:]
    quarts = [sum(j[3][q] for j in pleins) for q in range(96)] if len(pleins) >= 7 else None
    moyen, saison = None, saisons(index)
    fetes = [sum(j[3][q] for j in pleins if date.fromisoformat(j[0]).weekday() >= 5) for q in range(96)] if quarts else None
    ouvres = [a - b for a, b in zip(quarts, fetes)] if quarts else None
    if t:
        table = tarif(t["prix"])
        moyen = (table.annuel(ouvres, fetes, saison)[0] if quarts else None) or sum(table) / 96

    reels = {(a, b): (m, e, s) for a, b, m, e, s in db.execute("SELECT debut,fin,montant,energie,abonnement FROM factures")}

    temps = dict(db.execute("SELECT jour,t FROM temperatures"))

    def moyenne(a, b):
        ts = [temps[j] for i in range(1, (b - a).days + 1) if (j := (a + timedelta(i)).isoformat()) in temps]
        return sum(ts) / len(ts) if len(ts) >= 0.8 * (b - a).days else None

    def periode(a, b, **plus):
        x = index.entre(a, b)
        if not x:
            return None
        n, avant = (b - a).days, index.entre(un_an_avant(a), un_an_avant(b))
        abo = t["abonnement"] or 0 if t else 0
        cout = lambda k: k * moyen + abo * nb_mois(a, b) if moyen else None
        c, ici = cout(x[0]), ((a + timedelta(1)).isoformat(), b.isoformat())
        detail = None
        if ici in reels:                            # montant réel, sinon tarif actuel
            c, e, s = reels[ici]
            detail = {"energie": e, "abonnement": s, "taxes": c - e - s} if e is not None and s is not None else None
        elif c and t.get("energie_ht") and t.get("abonnement_ht"):
            e, s = x[0] * t["energie_ht"], t["abonnement_ht"] * nb_mois(a, b)
            detail = {"energie": e, "abonnement": s, "taxes": c - e - s}
        return {"reel": ici in reels, "detail": detail, "debut": (a + timedelta(1)).isoformat(), "fin": b.isoformat(), "jours": n, "kwh": x[0], "approx": x[1], "cout": c,
                "temp": moyenne(a, b), "temp_avant": moyenne(un_an_avant(a), un_an_avant(b)),
                "avant": avant[0] if avant else None, "avant_approx": avant[1] if avant else False, **plus}

    def payer(p):
        """Montant d'une année : les factures connues, et le tarif actuel pour les jours qu'elles ne couvrent pas."""
        a, b = date.fromisoformat(p["debut"]) - timedelta(1), date.fromisoformat(p["fin"])
        montant, kwh, mensualites, jours_, vu = 0, 0, 0, 0, a
        for (x, y), (m, _, _) in sorted(reels.items()):
            x, y = date.fromisoformat(x) - timedelta(1), date.fromisoformat(y)
            u, v = max(x, a), min(y, b)
            if u >= v or u < vu or not (k := index.entre(u, v)):
                continue
            montant += m * (v - u).days / (y - x).days      # une facture à cheval sur deux années est partagée au jour
            kwh, mensualites, jours_, vu = kwh + k[0], mensualites + nb_mois(u, v), jours_ + (v - u).days, v
        p["facture"] = jours_ / p["jours"]
        if p["facture"] >= 1:
            p["cout"] = montant
        elif moyen:
            p["cout"] = montant + max(0, p["kwh"] - kwh) * moyen + (t["abonnement"] or 0) * max(0, nb_mois(a, b) - mensualites)

    dates = bornes(db, index, hier)
    mois = [p for a, b in zip(dates, dates[1:]) if (b - a).days <= 45 and (p := periode(a, b, en_cours=b == dates[-1] and b not in index.releves and (b - a).days < 28))]
    for m in mois:
        m["cause"] = cause_meteo(m)
    # Années civiles : de la dernière date connue fin décembre à la suivante, puis l'année en cours.
    fins = {d.year: d for d in dates if d.month == 12 and d.day >= 20}
    civiles = []
    for an, a in fins.items():
        if (b := fins.get(an + 1)):
            p = periode(a, b, an=an + 1, en_cours=False)
            prec = civiles[-1] if civiles and civiles[-1]["an"] == an else None
            if p:                                   # par jour : deux années n'ont pas toujours la même durée
                p["croissance"] = p["kwh"] / p["jours"] / (prec["kwh"] / prec["jours"]) - 1 if prec and prec["kwh"] else None
        else:
            memes = [p for d in dates if d > a and (p := periode(a, d, an=an + 1, en_cours=True))]
            p = next((x for x in reversed(memes) if x["avant"]), memes[-1] if memes else None)
            if p:
                p["croissance"] = p["kwh"] / p["avant"] - 1 if p["avant"] else None
        if p:
            payer(p)
            civiles.append(p)
    annees, douze = [], None
    if dates:
        a, der = dates[0], dates[-1]
        while a < der:
            b = un_an_avant(a, -1)
            if b <= der:
                p = periode(a, b, en_cours=False)
            else:
                p, b = periode(a, der, en_cours=True), der
                # Entre deux relevés, on compare jusqu'à la dernière date connue aussi un an plus tôt.
                memes = (periode(a, d) for d in reversed(dates) if d > a)
                if p:
                    p["compare"] = next((x for x in memes if x and x["avant"]), None)
            if p:
                annees.append(p)
            a = b
        # Sans relevé un an plus tôt jour pour jour, on prend le plus proche à trois jours près.
        for d in reversed(dates):
            if (douze := next((p for e in (0, 1, -1, 2, -2, 3, -3) if (p := periode(un_an_avant(d) + timedelta(e), d))), None)):
                break
    projection = projeter(index, dates, fins, civiles)
    if projection:
        projection["cout"] = projection["kwh"] * moyen + 12 * (t["abonnement"] or 0) if moyen else None
    kwh_an = douze["kwh"] if douze else (sum(m["kwh"] for m in mois) / sum(m["jours"] for m in mois) * 365 if mois else None)

    pics = []
    for j, va, ts, _ in sorted(jours, key=lambda j: -j[1])[:6]:
        pics.append({"ts": ts, "va": va, "appareils": presents(db, ts, cycles)})
    total = sum(quarts) if quarts else 0
    par_jour = kwh_an / 365 if kwh_an else 0
    if pleins and total:                            # le signal est en VA : on le cale sur l'index quand il est connu
        a, b = date.fromisoformat(pleins[0][0]) - timedelta(1), date.fromisoformat(pleins[-1][0])
        x = index.entre(a, b) or index.entre(a + timedelta(1), b)
        par_jour = x[0] / max(1, (b - a).days) if x else total / len(pleins)
    return {
        "mois": mois, "annees": annees, "civiles": civiles, "projection": projection, "douze": douze, "repartition": bilan_annuel(mois), "hausses": hausses(annees, mois), "pics": pics,
        "profil": [sum(quarts[4 * h:4 * h + 4]) / total * par_jour for h in range(24)] if total else None,
        "creuses": next(([h for h in range(24) if p.horaire(4 * h) != "hp"] for x in tarifs if (p := tarif(x["prix"])).creux or p.super), []),
        "fournisseur": fournisseur(db), "revente": revente(db), "tarifs": comparer(tarifs, kwh_an, ouvres, fetes, saison), "saison": bool(saison), "prix_moyen": moyen, "kwh_an": kwh_an,
        "quotidien": dict(zip(("nb", "du", "au"), db.execute("SELECT count(*),min(jour),max(jour) FROM quotidien").fetchone())),
        "releves": [{"jour": j.isoformat(), "idx": i, "approx": a} for j, (i, a) in sorted(index.releves.items(), reverse=True)],
        "factures": [{"debut": a, "fin": b, "montant": m, "kwh": k, "energie": e, "abonnement": s} for a, b, m, k, e, s in
                     db.execute("SELECT debut,fin,montant,kwh,energie,abonnement FROM factures ORDER BY fin DESC, debut DESC")],
        "mesures": bool(jours), "meteo": (position(db, cfg) or {}).get("lieu", "position de config.json") if position(db, cfg) else None}
