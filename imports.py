"""Fichiers d'historique : Enedis (tous fournisseurs), EDF, TotalEnergies, ou n'importe quel tableau dont on choisit les colonnes.

Le format est reconnu à ses titres de colonnes, jamais au nom du fichier. Seules les dates et les valeurs
sont gardées : ni numéro de compteur, ni nom, ni adresse.
"""
from __future__ import annotations

import csv
import io
import re
import statistics
import zipfile
import zlib
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

from analyse import PARIS
from langues import T

MAXI = 20 << 20                     # taille dépliée : trois ans de relevés à la demi-heure en font la moitié
CASES = 1_000_000
NATURES = ("index", "kwh", "wh", "w")


class Inconnu(ValueError):
    """Format non reconnu : l'utilisateur doit désigner les colonnes."""

    def __init__(self, lignes):
        super().__init__("format non reconnu")
        i = entete_probable(lignes)
        self.colonnes = [c or f"Colonne {n + 1}" for n, c in enumerate(lignes[i])]
        self.exemple = lignes[i + 1:i + 4]


# ---------------------------------------------------------------- lecture brute

def lire_tables(octets):
    """Un fichier CSV, XLSX ou ZIP de CSV -> liste de tableaux de textes."""
    if octets[:4] != b"PK\x03\x04":
        return [lire_csv(octets)]
    try:
        with zipfile.ZipFile(io.BytesIO(octets)) as z:
            if sum(i.file_size for i in z.infolist()) > MAXI:
                raise ValueError("fichier trop volumineux")
            if "xl/workbook.xml" in z.namelist():
                return lire_xlsx(z)
            return [lire_csv(z.read(n)) for n in sorted(z.namelist()) if n.lower().endswith(".csv") and not n.startswith("__MACOSX")]
    except (zipfile.BadZipFile, ElementTree.ParseError, KeyError, IndexError, EOFError, zlib.error, RuntimeError) as e:
        raise ValueError(T("fichier abîmé ou protégé ({0})", str(e))) from None


def lire_csv(octets):
    try:
        texte = octets.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = octets.decode("latin-1")
    if "\0" in texte[:2000]:
        raise ValueError("ce fichier n'est ni un CSV, ni un XLSX, ni un ZIP")
    debut = "\n".join(texte.splitlines()[:30])
    sep = max(";\t,", key=debut.count)
    if len(octets) > MAXI or texte.count(sep) > CASES or texte.count("\n") > CASES:
        raise ValueError("fichier trop volumineux")
    try:
        return [[c.strip() for c in l] for l in csv.reader(texte.splitlines(), delimiter=sep)]
    except csv.Error as e:                          # un guillemet jamais refermé, par exemple
        raise ValueError(T("fichier abîmé ou protégé ({0})", str(e))) from None


def lire_xlsx(z):
    def xml(nom):
        brut = z.read(nom)
        if b"<!DOCTYPE" in brut.replace(b"\0", b""):       # même écrit en UTF-16
            raise ValueError("fichier refusé")
        return ElementTree.fromstring(brut)
    nu = lambda e: e.tag.rpartition("}")[2]
    textes = lambda e: "".join(t.text or "" for t in e.iter() if nu(t) == "t")
    communs = [textes(e).strip() for e in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in z.namelist() else []
    tables, reste = [], CASES
    for nom in sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)):
        lignes = []
        for ligne in (e for e in xml(nom).iter() if nu(e) == "row"):
            vals = []
            for c in ligne:
                lettres = re.match(r"[A-Z]+", c.get("r", ""))
                col = len(vals)
                if lettres:
                    col = 0
                    for x in lettres[0]:
                        col = col * 26 + ord(x) - 64
                    col -= 1
                if col > 500:
                    continue
                vals += [""] * (col + 1 - len(vals))
                v = next((e.text or "" for e in c if nu(e) == "v"), "")
                vals[col] = communs[int(v)] if c.get("t") == "s" and v else (textes(c) if c.get("t") == "inlineStr" else v).strip()
            reste -= len(vals) + 1
            if reste < 0:
                raise ValueError("fichier trop volumineux")
            lignes.append(vals)
        tables.append(lignes)
    return tables


def entete_probable(lignes):
    """Ligne qui précède la première ligne portant une date et un nombre."""
    for i, l in enumerate(lignes[:200]):
        if i and any(quand(c) for c in l) and any(nombre(c) is not None for c in l):
            avant = next((j for j in range(i - 1, -1, -1) if sum(map(bool, lignes[j])) >= 2), None)
            if avant is not None:
                return avant
    raise ValueError("aucune ligne avec une date et une valeur dans ce fichier")


FORMATS = ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")


def quand(x, excel=False):
    """Heure locale sans fuseau, ou None."""
    x = str(x).strip()
    if len(x) > 40:
        return None
    if excel and re.fullmatch(r"\d{5}(\.\d+)?", x):
        return datetime(1899, 12, 30) + timedelta(seconds=round(float(x) * 86400))
    if re.match(r"\d{4}-\d\d-\d\dT", x):
        try:
            d = datetime.fromisoformat(x.replace("Z", "+00:00"))
            return d.astimezone(PARIS).replace(tzinfo=None) if d.tzinfo else d
        except ValueError:
            return None
    for f in FORMATS:
        try:
            return datetime.strptime(x, f)
        except ValueError:
            continue
    return None


def nombre(x):
    if len(str(x)) > 40:
        return None
    m = re.fullmatch(r"(-?\d[\d\s\u00a0\u202f]*(?:[.,]\d+)?)(?:\s*(?:kwh|wh|kw|w|kva|va))?", str(x).strip(), re.I)
    return float(re.sub(r"\s", "", m[1]).replace(",", ".")) if m else None


# ---------------------------------------------------------------- conversions

def par_jour(tranches):
    """(début, durée en heures, kWh) -> kWh des seuls jours complets."""
    total, heures = {}, {}
    for d, h, k in tranches:
        j = d.date()
        total[j], heures[j] = total.get(j, 0) + k, heures.get(j, 0) + h
    return {j: k for j, k in total.items() if heures[j] >= 22.9}         # le jour du passage à l'heure d'été en a 23


def courbe(points, fin=True):
    """(heure, W) -> kWh par jour. Le pas se déduit de l'écart entre deux points, car il n'est pas toujours écrit."""
    points = sorted(dict(points).items())
    ecarts = [(b[0] - a[0]).total_seconds() / 60 for a, b in zip(points, points[1:])]
    if not ecarts:
        return {}
    usuel = statistics.median(ecarts)
    if usuel > 60:
        raise ValueError("des puissances toutes les heures au moins sont nécessaires pour calculer des kWh")
    # Le pas d'un point « fin » est l'écart qui le précède ; celui d'un point « début », l'écart qui le suit.
    pas = [usuel, *ecarts] if fin else [*ecarts, usuel]
    r = []
    for (t, w), p in zip(points, pas):
        p = p if p in (5, 10, 15, 20, 30, 60) else usuel
        r.append((t - timedelta(minutes=p) if fin else t, p / 60, w * p / 60000))
    return par_jour(r)


def differences(index):
    """{jour: index au début du jour} -> kWh de chaque jour connu."""
    return {j: index[j + timedelta(1)] - x for j, x in index.items() if j + timedelta(1) in index and index[j + timedelta(1)] >= x}


# ---------------------------------------------------------------- formats connus

def simple(x):
    return re.sub(r"\s+", " ", str(x)).strip().lower()


def reconnaitre(lignes):
    """{jour: kWh} si le tableau contient des formats connus, sinon None. Un fichier Enedis peut en enchaîner plusieurs."""
    jours, reconnu, meta, i = {}, False, "", 0
    while i < len(lignes):
        l = [simple(c) for c in lignes[i]]
        suite = lignes[i + 1:]
        if l and l[0] == "identifiant prm" and suite:
            meta = " ".join(map(simple, suite[0]))
            i += 2
            continue
        lu = None
        if "horodate" in l and "eas t" in l:
            lu = differences({t.date(): v / 1000 for c in jusqu_au_bout(suite) if (t := quand(c[0])) and not t.hour and not t.minute
                              and len(c) > l.index("eas t") and (v := nombre(c[l.index("eas t")])) is not None})
        elif l[:2] == ["horodate", "valeur"]:
            lu = courbe((t, v) for c in jusqu_au_bout(suite) if (t := quand(c[0])) and len(c) > 1 and (v := nombre(c[1])) is not None) \
                if "courbe de charge" in meta else {}
        elif "début" in l and "fin" in l and "valeur (en kw)" in l:
            a, b, v = l.index("début"), l.index("fin"), l.index("valeur (en kw)")
            lu = par_jour({x: (x, h, k * h) for c in suite if len(c) > max(a, b, v) and (x := quand(c[a], True)) and (y := quand(c[b], True))
                           and (k := nombre(c[v])) is not None and 0 < (h := (y - x).total_seconds() / 3600) <= 1}.values())
        elif "date" in l and "valeur (en kwh)" in l:
            a, v = l.index("date"), l.index("valeur (en kwh)")
            lu = {t.date(): k for c in suite if len(c) > max(a, v) and (t := quand(c[a], True)) and (k := nombre(c[v])) is not None}
        elif len(l) > 1 and l[0].startswith("date et heure de rel") and l[1] == "puissance atteinte (w)":
            lu = edf_puissances(suite)
        elif l and l[0].startswith("date de relev") and any(c.startswith("index") for c in l[1:]):
            lu = edf_index(l, suite)
        elif len(l) > 1 and l[0] == "date de consommation" and (m := re.fullmatch(r"consommation \((k?)wh\)", l[1])):
            lu = {t.date(): k * (1 if m[1] else .001) for c in suite if len(c) > 1 and (t := quand(c[0])) and (k := nombre(c[1])) is not None}
        if lu is not None:
            reconnu = True
            if "production" not in meta:            # l'énergie produite n'est pas une consommation
                jours.update(lu)
        i += 1
    return jours if reconnu else None


def jusqu_au_bout(lignes):
    """Un bloc Enedis s'arrête à la première ligne qui ne commence pas par une date."""
    for l in lignes:
        if l and l[0]:
            if not quand(l[0]):
                return
            yield l


def edf_puissances(lignes):
    """Heures regroupées sous leur date ; chaque heure est une fin de demi-heure, et 00:00 clôt la journée affichée."""
    total, nb, jour = {}, {}, None
    for l in lignes:
        if l and (t := quand(l[0])):
            jour = t.date()
        elif l and jour and re.fullmatch(r"\d\d:[03]0:00", l[0]) and len(l) > 1 and (w := nombre(l[1])) is not None:
            total[jour], nb[jour] = total.get(jour, 0) + w / 2000, nb.get(jour, 0) + 1
    return {j: k for j, k in total.items() if 46 <= nb[j] <= 50}


def edf_index(titres, lignes):
    cols, lus = [i for i, c in enumerate(titres) if c.startswith("index")], {}
    for l in lignes:
        if l and (t := quand(l[0])):
            lus[t.date()] = {i: v for i in cols if i < len(l) and (v := nombre(l[i])) is not None}
    r = {}
    for j, a in lus.items():
        b = lus.get(j + timedelta(1))
        if a and b and a.keys() == b.keys() and sum(b.values()) >= sum(a.values()):    # colonnes différentes : changement de contrat
            r[j] = sum(b.values()) - sum(a.values())
    return r


def au_choix(lignes, i_date, i_val, nature):
    """Colonnes désignées à la main -> ("index" ou "jours", {jour: valeur})."""
    if nature not in NATURES:
        raise ValueError("nature des valeurs inconnue")
    points = [(t, v) for l in lignes if len(l) > max(i_date, i_val) and min(i_date, i_val) >= 0
              and (t := quand(l[i_date], True)) and (v := nombre(l[i_val])) is not None and v >= 0]
    if len(points) < 2:
        raise ValueError("moins de deux lignes avec une date et une valeur dans ces colonnes")
    if nature == "index":
        return "index", {t.date(): v for t, v in sorted(points)}
    if nature == "w":
        return "jours", courbe(points, fin=False)
    points.sort()
    if statistics.median((b[0] - a[0]).total_seconds() for a, b in zip(points, points[1:])) > 1.5 * 86400:
        raise ValueError("ces consommations couvrent plus d'un jour : importe des index, ou un fichier jour par jour")
    r = {}
    for t, v in points:
        r[t.date()] = r.get(t.date(), 0) + v / (1000 if nature == "wh" else 1)
    return "jours", r


def verifier_jours(jours, aujourdhui):
    if not jours:
        raise ValueError("fichier reconnu, mais aucune journée complète de consommation dedans")
    if any(not 0 <= k <= 2000 for k in jours.values()):
        raise ValueError("des valeurs dépassent 2 000 kWh par jour : l'unité n'est sans doute pas la bonne")
    return {j: k for j, k in jours.items() if date(2005, 1, 1) <= j <= aujourdhui}
