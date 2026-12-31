"""Prix du kWh, quel que soit le forfait : prix unique, heures creuses, super creuses, week-end, Tempo, jours de pointe.

Trois briques suffisent : l'heure, le week-end et le type de jour. La période annoncée par le Linky passe avant les horaires saisis,
car lui seul connaît la couleur du jour et l'heure exacte de bascule.
"""
from __future__ import annotations

import bisect
import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")
# Types de jours : (nom, jours par an, saison où ils tombent). La couleur Tempo change à 6 h, pas à minuit.
JOURS = {"tempo": (("bleu", None, None), ("blanc", 43, "froid"), ("rouge", 22, "hiver")),
         "flex": (("normal", None, None), ("pointe", 20, "froid"))}
SILENCE = 180                       # s sans mesure après lesquelles la dernière période annoncée ne vaut plus


def classer(periode):
    """Libellé du Linky -> (type de jour ou None, « hp », « hc », « hsc » ou None)."""
    x = unicodedata.normalize("NFD", str(periode or "").lower())
    x = " ".join("".join(c for c in x if not unicodedata.combining(c)).replace("_", " ").split())
    code = re.fullmatch(r"(hc|hp)j([bwr])\.*", x)                          # codes du mode historique
    if code:
        return {"b": "bleu", "w": "blanc", "r": "rouge"}[code[2]], code[1]
    jour = next((j for j, m in (("rouge", "rouge"), ("blanc", "blanc"), ("bleu", "bleu"), ("pointe", "sobri"), ("pointe", "pointe"), ("normal", "eco"), ("normal", "normal"))
                 if m in x), "pointe" if re.match(r"pm\b", x) else "normal" if re.match(r"hn\b", x) else None)
    if "super" in x or re.search(r"\bhsc", x):
        return jour, "hsc"
    if "creuse" in x or "week" in x or re.search(r"\b(hc|we)", x):
        return jour, "hc"
    return jour, "hp" if "pleine" in x or re.search(r"\bhp", x) else None


def plages(textes):
    """Quarts d'heure de la journée couverts par des plages « 22:00-06:00 »."""
    out = set()
    for p in textes:
        m = re.fullmatch(r"\s*(\d{1,2})\s*[:hH]\s*(\d{2})?\s*-\s*(\d{1,2})\s*[:hH]\s*(\d{2})?\s*", str(p))
        if not m or int(m[1]) > 24 or int(m[3]) > 24 or int(m[2] or 0) > 59 or int(m[4] or 0) > 59:
            raise ValueError("plage horaire illisible : écris-la comme 22:00-06:00")
        a, b = (int(m[i]) * 4 + int(m[i + 1] or 0) // 15 for i in (1, 3))
        out |= {q % 96 for q in range(a, b if b > a else b + 96)}
    return out


class Tarif(list):
    """Liste des 96 prix moyens d'une journée, et surtout `a(instant)`, le prix exact."""

    def __init__(self, prix):
        self.creux, self.super, self.periodes, self.debuts, self.couleurs = set(), set(), [], [], {}
        if not isinstance(prix, dict) or not ("hp" in prix or "jours" in prix):
            p = float(prix["base"] if isinstance(prix, dict) else prix)
            self.niveaux, self.jours, self.semaine, self.fixe = {}, {}, False, p
            super().__init__([p] * 96)
            return
        self.fixe, self.semaine = None, bool(prix.get("week_end"))
        self.creux, self.super = plages(prix.get("heures_creuses", [])), plages(prix.get("heures_super_creuses", []))
        self.jours = {j: {n: float(p) for n, p in v.items()} for j, v in prix.get("jours", {}).items()}
        self.niveaux = {n: float(prix[n]) for n in ("hp", "hc", "hsc") if n in prix} if not self.jours else {}
        poids = self.poids()
        prix_ = lambda n: sum(self.jours[j][n] * k for j, k in poids.items()) / 365 if self.jours else self.niveaux[n]
        super().__init__([prix_(self.horaire(q)) for q in range(96)])
        if self.semaine:
            self[:] = [(5 * p + 2 * prix_("hc")) / 7 for p in self]

    def poids(self, saison=None):
        """Jours de chaque type dans l'année, pondérés par la consommation de leur saison (1 = moyenne de l'année)."""
        if not self.jours:
            return {}
        genre = "tempo" if "bleu" in self.jours else "flex"
        out = {j: n * (saison or {}).get(s, 1) for j, n, s in JOURS[genre] if n}
        return {JOURS[genre][0][0]: max(0.0, 365 - sum(out.values())), **out}

    def horaire(self, q):
        return "hsc" if q in self.super else "hc" if q in self.creux else "hp"

    def jour(self, ts):
        return (datetime.fromtimestamp(ts, PARIS) - timedelta(hours=6 if "bleu" in self.jours else 0)).date()

    def situer(self, db, debut, fin, veille=True):
        """Relit les périodes annoncées par le Linky ; `veille` retrouve aussi la couleur en cours au début."""
        if self.fixe is not None:
            return self
        self.periodes, avant, vu = [], None, None
        for ts, p in db.execute("SELECT ts,periode FROM mesures WHERE ts>=? AND ts<? ORDER BY ts", (debut - 86400 * (veille and bool(self.jours)), fin)):
            if vu is not None and ts - vu > SILENCE:
                self.periodes.append((vu + SILENCE, (None, None)))
                avant = None
            if p != avant:
                self.periodes.append((ts, x := classer(p)))
                if x[0] in self.jours:
                    self.couleurs[self.jour(ts)] = x[0]
            avant, vu = p, ts
        if vu is not None:
            self.periodes.append((vu + SILENCE, (None, None)))
        self.debuts = [t for t, _ in self.periodes]
        return self

    def situation(self, ts):
        """(type de jour ou None, niveau) en vigueur à cet instant ; ("", "") pour un prix unique."""
        if self.fixe is not None:
            return "", ""
        i = bisect.bisect_right(self.debuts, ts) - 1
        jour, niveau = self.periodes[i][1] if i >= 0 else (None, None)
        if niveau is None or niveau not in (self.niveaux or ("hp", "hc")):
            d = datetime.fromtimestamp(ts, PARIS)
            niveau = "hc" if self.semaine and d.weekday() >= 5 else self.horaire(d.hour * 4 + d.minute // 15)
        if not self.jours:
            return "", niveau
        return (jour if jour in self.jours else self.couleurs.get(self.jour(ts))), niveau

    def a(self, ts):
        """€ par kWh à cet instant ; sans la couleur du jour, la moyenne de l'année."""
        if self.fixe is not None:
            return self.fixe
        jour, niveau = self.situation(ts)
        if self.niveaux:
            return self.niveaux[niveau]
        if jour is None:
            return sum(self.jours[j][niveau] * k for j, k in self.poids().items()) / 365
        return self.jours[jour][niveau]

    def annuel(self, semaine, week_end, saison=None):
        """(prix moyen du kWh, part au prix réduit) sur un an, d'après les kWh par quart d'heure en semaine et le week-end."""
        if self.fixe is not None:
            return self.fixe, None
        parts = dict.fromkeys(("hp", "hc", "hsc"), 0.0)
        for q in range(96):
            parts[self.horaire(q)] += semaine[q]
            parts["hc" if self.semaine else self.horaire(q)] += week_end[q]
        total = sum(parts.values())
        if not total:
            return None, None
        cout = lambda t: sum(parts[n] * t.get(n, 0) for n in parts) / total
        if self.jours:
            poids = self.poids(saison)
            return sum(cout(self.jours[j]) * k for j, k in poids.items()) / sum(poids.values()), (parts["hc"] + parts["hsc"]) / total
        return cout(self.niveaux), (parts["hc"] + parts["hsc"]) / total


def tarif(prix):
    """None s'il n'est pas renseigné."""
    return Tarif(prix) if prix else None


def verifier(p, nombre):
    """Prix saisi, nettoyé ; `nombre(valeur)` refuse ce qui n'est pas un prix."""
    if not isinstance(p, dict):
        return nombre(p)
    out = {"heures_creuses": [str(x).strip()[:20] for x in p.get("heures_creuses") or []][:12]}
    if p.get("week_end"):
        out["week_end"] = True
    if p.get("jours"):
        genre = next((g for g in JOURS.values() if {j for j, _, _ in g} == set(p["jours"])), None)
        if not genre:
            raise ValueError("types de jours inconnus")
        out["jours"] = {j: {n: nombre(p["jours"][j][n]) for n in ("hp", "hc")} for j, _, _ in genre}
        if not (out["heures_creuses"] or p.get("week_end")) and any(v["hp"] != v["hc"] for v in out["jours"].values()):
            raise ValueError("indique les plages d'heures creuses")
        return out
    out.update(hp=nombre(p["hp"]), hc=nombre(p["hc"]))
    if p.get("hsc") not in (None, ""):
        out.update(hsc=nombre(p["hsc"]), heures_super_creuses=[str(x).strip()[:20] for x in p.get("heures_super_creuses") or []][:12])
        if not out["heures_super_creuses"]:
            raise ValueError("indique les plages d'heures super creuses")
    if not out["heures_creuses"] and not p.get("week_end"):
        raise ValueError("indique les plages d'heures creuses")
    return out
