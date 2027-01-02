"""Traductions : le français est la langue source, web/langues/xx.json porte les autres.

Une phrase variable s'écrit T("Le {0} manque", x). Elle reste du français ordinaire partout,
et n'est traduite qu'au moment de répondre à l'interface.
"""
import ast
import functools
import json
import re
from pathlib import Path

ICI = Path(__file__).resolve().parent
LANGUES = ("en", "es", "it", "de", "pt", "ru", "zh", "hi", "ar")
POINT = {"en", "zh", "hi", "ar"}                    # séparateur décimal
# Noms fixes : ils servent d'identifiants dans la base, seul leur affichage est traduit.
NOMS = ("Consommation permanente", "Non identifié", "Petits appareils", "Voiture", "Appareils de la maison", "Maison", "Reste de la maison",
        "Solaire", "Batterie", "Réseau", "Base", "Heures creuses", "Tarif actuel", "pompe à chaleur", "résistance d'appoint",
        "compresseur ou eau chaude", "filtration", "PAC piscine", "plancha ou traitement", "borne de recharge",
        "moteur triphasé, comme un forage", "borne de recharge ou gros chauffage", "chauffage, clim ou ballon", "pompe ou clim",
        "four, plaque ou machine", "pompe ou petit électroménager", "four", "plaque de cuisson", "bouilloire", "micro-ondes",
        "lave-linge", "lave-vaisselle", "sèche-linge", "ballon d'eau chaude", "radiateur", "climatisation", "pompe de filtration",
        "pompe de forage", "machine à café", "grille-pain", "défroisseur", "fer à repasser", "sèche-cheveux",
        "friteuse", "appareil à raclette", "plancha")


class Chiffre(str):
    """Nombre déjà mis en forme, avec une virgule décimale."""


class T(str):
    def __new__(cls, modele, *args):
        s = super().__new__(cls, modele.format(*args) if args else modele)
        s.modele, s.args = modele, args
        return s

    def __str__(self):                              # str(exception) garde ainsi la phrase traduisible
        return self


@functools.lru_cache(None)
def dico(langue):
    return json.loads((ICI / "web" / "langues" / f"{langue}.json").read_text(encoding="utf-8"))


def traduire(x, langue):
    if langue not in LANGUES:
        return x
    if isinstance(x, T):
        d = dico(langue)
        nu = x.modele.strip()
        modele = x.modele.replace(nu, d["phrases"].get(nu, nu)) if nu else x.modele
        return modele.format(*(traduire(a, langue) if isinstance(a, (T, Chiffre)) else d["noms"].get(a, a) if isinstance(a, str) else a
                               for a in x.args)) if x.args else modele
    if isinstance(x, Chiffre):
        return x.replace(",", ".") if langue in POINT else x
    if isinstance(x, dict):
        return {k: traduire(v, langue) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [traduire(v, langue) for v in x]
    return x


def message(e, langue):
    """Texte d'une erreur, traduit s'il est connu."""
    s = str(e)
    return traduire(s if isinstance(s, T) else T(s), langue)


# ---------------------------------------------------------------- inventaire des phrases, pour les tests et les traducteurs

def phrases_js(t):
    """Clés des gabarits _t`…`, y compris imbriqués dans les expressions."""
    out = []

    def gabarit(i, marque):
        cle, n = "", 0
        while t[i] != "`":
            if t[i] == "\\":
                cle += {"n": "\n"}.get(t[i + 1], t[i + 1])
                i += 2
            elif t.startswith("${", i):
                cle += f"{{{n}}}"
                n += 1
                i = code(i + 2, True)
            else:
                cle += t[i]
                i += 1
        if marque:
            out.append(cle.strip())
        return i + 1

    def code(i, dedans=False):
        prof = 0
        while i < len(t):
            c = t[i]
            if dedans and c == "}" and not prof:
                return i + 1
            prof += (c == "{") - (c == "}")
            if t.startswith("//", i) and t[i - 1] in " \n;}":
                i = t.find("\n", i) if "\n" in t[i:] else len(t)
            elif c == "/" and re.search(r"[(,=:\[!&|?{};]\s*$", t[max(0, i - 20):i]):
                i = re.compile(r"/(?:\\.|\[(?:\\.|[^\]])*\]|[^/\\\[])+/").match(t, i).end()
            elif c in "'\"":
                i = re.compile(rf"{c}(?:\\.|[^{c}\\])*{c}").match(t, i).end()
            elif c == "`":
                i = gabarit(i + 1, bool(re.search(r"(?<![\w$])_t$", t[max(0, i - 3):i])))
            else:
                i += 1
        return i
    code(0)
    return out


def phrases_html(t):
    corps = re.sub(r"<(script|svg|title)\b.*?</\1>", "", t[t.index("<body"):], flags=re.S)
    out = re.findall(r'(?:aria-label|placeholder)="([^"]+)"', corps)

    def mixte(m):
        if re.search(r"<[ab]\b", m[2]):
            out.append(m[2])
            return ""
        return m[0]
    corps = re.sub(r"<(p|li)\b[^>]*>(.*?)</\1>", mixte, corps, flags=re.S)
    return [" ".join(x.split()).replace("&amp;", "&") for x in out + re.findall(r">([^<]+)<", corps) if re.search(r"[^\W\d]{2}", x)]


def phrases_py(t):
    out = []
    for n in ast.walk(ast.parse(t)):
        if isinstance(n, ast.Call):
            nom = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if nom in ("T", "ValueError", "Refus", "refus"):
                out += [a.value for a in n.args[:1] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            elif nom == "nombre_positif":
                out += [a.value for a in n.args[1:2] if isinstance(a, ast.Constant)]
    return [x.strip() for x in out]


def inventaire():
    lire = lambda *p: ICI.joinpath(*p).read_text(encoding="utf-8")
    L = phrases_html(lire("web", "index.html")) + phrases_html(lire("web", "connexion.html"))
    for f in ("app", "connexion", "foyer", "chasse", "reperes", "capteurs", "gains", "guide", "langue"):
        L += phrases_js(lire("web", f + ".js"))
    for f in ("conso", "acces", "alertes", "analyse", "appareils", "circuits", "degres", "gains", "reperes", "savoir", "historique", "imports", "maison", "traces", "tarifs", "voiture"):
        L += phrases_py(lire(f + ".py"))
    ignore = {"Ma conso", "…", "kWh", "€"}
    return [x for x in dict.fromkeys(L) if x not in ignore]


if __name__ == "__main__":                          # liste ce qui manque dans chaque langue
    for l in LANGUES:
        manque = [x for x in inventaire() if x not in dico(l)["phrases"]]
        print(l, len(manque), *manque[:20], sep="\n  ")
