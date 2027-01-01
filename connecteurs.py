"""Les appareils de mesure que le programme sait lire. Un nouveau modèle = une classe ici, rien d'autre à changer.

Deux familles, deux formats communs :
- COMPTEURS, branchés sur la prise TIC du Linky : tout est ramené à la trame du WifiTIC ;
- CAPTEURS, sur une prise, un disjoncteur ou un tableau : tout est ramené à la mesure triphasée d'un Shelly Pro 3EM,
  avec une seule voie « a » pour un appareil monophasé.

Un connecteur ne fait que traduire ce qu'il reçoit : ni réseau, ni base de données.
"""
import json
import math
import re
import unicodedata


def nb(v):
    """Nombre fini, sinon None."""
    try:
        x = None if v is None or isinstance(v, bool) else float(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return x if x is not None and math.isfinite(x) else None


def liste(v):
    return v if isinstance(v, list) else [v]


def produit(*v):
    v = [nb(x) for x in v]
    return None if None in v else math.prod(v)


def wh(kwh):
    return produit(kwh, 1000)


def voies(w, va=(), u=(), i=(), index=None, retour=None):
    """Une ou trois voies -> (puissances, index en Wh). Sans puissance apparente, on prend tension × intensité, sinon les watts."""
    w = [nb(x) for x in w]
    if len(w) not in (1, 3) or None in w:
        raise ValueError("puissance absente ou nombre de voies inattendu")
    a = lambda l, k: l[k] if k < len(l) else None
    em = {"total_act_power": sum(w)}
    for k, (lettre, x) in enumerate(zip("abc", w)):
        s = next((abs(v) for v in (nb(a(va, k)), produit(a(u, k), a(i, k))) if v is not None), abs(x))
        em[f"{lettre}_act_power"], em[f"{lettre}_aprt_power"] = x, max(s, abs(x))
    return em, {"total_act": nb(index), "total_act_ret": nb(retour)}


def objet(contenu):
    """Le message d'un capteur, en JSON pour presque tous."""
    d = json.loads(contenu)
    if not isinstance(d, dict):
        raise ValueError("réponse inattendue")
    return d


# ---------------------------------------------------------------- capteurs

class Shelly:
    """Gen2 et suivants : compteurs triphasés (em), pinces (em1), prises et modules sans relais (pm1) ou avec relais (switch)."""
    nom, mqtt, http = "Shelly", True, "/rpc/Shelly.GetStatus"
    presence = ("online", "true")

    @staticmethod
    def sujets(tab):
        v = tab.get("voie", 1) - 1
        return [f"status/{x}" for x in ("em:0", "emdata:0", f"em1:{v}", f"em1data:{v}", f"pm1:{v}", f"switch:{v}")]

    @classmethod
    def lire(cls, tab, sujet, vus):
        """`sujet` vient d'arriver, `vus` garde le dernier message de chacun. None : message sans puissance."""
        genre, d = sujet.split("/")[1].split(":")[0], vus[sujet]
        if genre == "em":
            return d, vus.get("status/emdata:0")
        if genre == "em1":
            x = vus.get(sujet.replace("em1:", "em1data:")) or {}
            return voies([d.get("act_power")], [d.get("aprt_power")], index=x.get("total_act_energy"), retour=x.get("total_act_ret_energy"))
        if genre in ("pm1", "switch") and "apower" in d:
            return voies([d["apower"]], [d.get("aprtpower")], [d.get("voltage")], [d.get("current")],
                         (d.get("aenergy") or {}).get("total"), (d.get("ret_aenergy") or {}).get("total"))
        return None

    @classmethod
    def reponse(cls, tab, d):
        vus = {f"status/{k}": v for k, v in d.items()}
        return next((r for s in cls.sujets(tab) if s in vus and (r := cls.lire(tab, s, vus))), None)


class Shelly1:
    """Première génération (Plug S, 1PM, 2.5, EM, 3EM) : leur MQTT n'est pas chiffré, on ne les lit donc que sur place."""
    nom, mqtt, http, presence = "Shelly première génération", False, "/status", None

    @classmethod
    def reponse(cls, tab, d):
        L, compteurs = d.get("emeters"), True
        if not L:
            L, compteurs = d.get("meters") or [], False
        if compteurs and len(phases(tab) or []) != 1 and len(L) == 3:
            lus = L
        else:
            lus = L[tab.get("voie", 1) - 1:][:1]
        if not lus or not all(isinstance(x, dict) and x.get("is_valid", True) for x in lus):
            return None

        def va(x):                                  # l'EM donne la puissance réactive, le 3EM l'intensité
            w, q = nb(x.get("power")), nb(x.get("reactive"))
            return None if w is None or q is None else math.hypot(w, q)

        def somme(cle):                             # l'index d'une prise repart de zéro à chaque coupure : on s'en passe
            v = [nb(x.get(cle)) for x in lus]
            return sum(v) if compteurs and None not in v else None
        return voies([x.get("power") for x in lus], [va(x) for x in lus], [x.get("voltage") for x in lus], [x.get("current") for x in lus],
                     somme("total"), somme("total_returned"))


class Tasmota:
    """Prises et modules sous Tasmota. FullTopic à régler sur %topic%/%prefix%/."""
    nom, mqtt, http = "Tasmota", True, "/cm?cmnd=Status%2010"
    presence = ("tele/LWT", "Online")

    @staticmethod
    def sujets(tab):
        return ["tele/SENSOR"]

    @staticmethod
    def traduire(d):
        e = d.get("ENERGY")
        if not e:
            return None
        return voies(*(liste(e.get(k)) for k in ("Power", "ApparentPower", "Voltage", "Current")), index=wh(e.get("Total")))

    @classmethod
    def lire(cls, tab, sujet, vus):
        return cls.traduire(vus[sujet])

    @classmethod
    def reponse(cls, tab, d):
        return cls.traduire(d.get("StatusSNS") or {})


class Json:
    """N'importe quel appareil qui publie un objet JSON : « champs » dit où lire les watts, les volts-ampères et les kWh."""
    nom, mqtt, http, presence = "JSON", True, None, None
    champs = {"w": "power", "va": "apparent_power", "u": "voltage", "i": "current", "kwh": "energy"}

    @staticmethod
    def sujets(tab):
        return [""]

    @classmethod
    def lire(cls, tab, sujet, vus):
        champs = {**cls.champs, **tab.get("champs", {})}

        def a(cle):
            x = vus[sujet]
            for k in champs[cle].split("."):        # « energie.puissance » : un objet dans l'autre
                x = x.get(k) if isinstance(x, dict) else None
            return x
        if a("w") is None:
            return None
        return voies(*(liste(a(k)) for k in ("w", "va", "u", "i")), index=wh(a("kwh")))


class Zigbee(Json):
    """Prises Zigbee, à travers Zigbee2MQTT."""
    nom, presence = "Zigbee2MQTT", ("availability", '{"state":"online"}')
    champs = {**Json.champs, "va": "power_apparent"}


class HomeAssistant:
    """Une automatisation de Home Assistant publie « 1234.5 W; 56.7 kWh ». Pas de JSON : il transformerait ce texte en objet avant l'envoi."""
    nom, mqtt, http, presence = "Home Assistant", True, None, None
    unites = {"W": ("w", 1), "kW": ("w", 1000), "Wh": ("wh", 1), "kWh": ("wh", 1000), "MWh": ("wh", 1e6)}

    @staticmethod
    def sujets(tab):
        return [""]

    @classmethod
    def decoder(cls, contenu):
        d = {}
        for x in contenu.decode().split(";"):
            valeur, _, unite = x.strip().partition(" ")
            if unite.strip() in cls.unites and nb(valeur) is not None:
                cle, facteur = cls.unites[unite.strip()]
                d[cle] = nb(valeur) * facteur
        return d

    @classmethod
    def lire(cls, tab, sujet, vus):
        d = vus[sujet]
        return voies([d["w"]], index=d.get("wh")) if "w" in d else None


CAPTEURS = {"shelly": Shelly, "shelly1": Shelly1, "tasmota": Tasmota, "zigbee2mqtt": Zigbee, "homeassistant": HomeAssistant, "json": Json}
# Le nom de l'appareil dans le logiciel qui le lit, recopié dans les réglages que la page prépare : ni espace, ni signe qui les casserait.
ORIGINES = {"zigbee2mqtt": r"[^\s#+\"'\\<>]{1,80}", "homeassistant": r"sensor\.[a-z0-9_]{1,80}"}


# ---------------------------------------------------------------- boîtiers branchés sur le Linky

def trame(total, va, amp, index, periode=None, historique=False, production=None, **contrat):
    return {"consumption": {"papp_g": total, "phases": [{"app": x, "iinst": i} for x, i in zip(va, amp)],
                            "counters": [{"value": index}], "runningPeriod": periode},
            "counter": {"state": "ok", "modulation": 1 if historique else 2, **contrat}, "production": production}


class WifiTIC:
    nom, sujets = "WifiTIC", ("teleinfo",)

    @staticmethod
    def traduire(d, mode):
        return d


class TasmotaTeleinfo:
    """Firmware Tasmota Teleinfo de Nicolas Bernaerts, avec « Consommation & Production » publié et FullTopic %topic%/%prefix%/."""
    nom, sujets = "Tasmota Teleinfo", ("tele/SENSOR",)

    @staticmethod
    def traduire(d, mode):
        m, c = d.get("METER"), d.get("CONTRACT") or {}
        if not m:
            return None
        n = 3 if nb(m.get("PH")) == 3 else 1
        va, amp = ([m.get(f"{x}{k}", m.get(x) if n == 1 else None) for k in range(1, n + 1)] for x in "PI")
        # Le boîtier ne dit pas le mode du Linky. En triphasé « historique », ses puissances par phase sont calculées : on s'en méfie.
        return trame(m.get("P"), va, amp, c.get("CONSO"), c.get("period"), mode != "standard",
                     {"pprod": m.get("PP"), "counter": c.get("PROD")} if c.get("PROD") else None, isous=m.get("ISUB"))


class ZLinky:
    """ZLinky TIC de LiXee, à travers Zigbee2MQTT."""
    nom, sujets = "ZLinky", ("",)

    @staticmethod
    def traduire(d, mode):
        fins = ("", "_ph_b", "_ph_c")
        if nb(d.get("apparent_power")) is None:
            return None
        va, amp = ([d.get(x + f) for f in fins] for x in ("apparent_power", "rms_current"))
        n = 3 if nb(amp[1]) is not None and nb(amp[2]) is not None else 1
        histo = mode == "historique" or mode != "standard" and (n == 1 or None in va)
        if histo:                                   # « apparent_power » est alors le total des trois phases
            total, va = va[0], [va[0], 0, 0]
        else:
            total = sum(nb(x) or 0 for x in va[:n])
        tranches = [nb(d.get(f"current_tier{k}_summ_delivered")) for k in range(1, 11)]
        index = nb(d.get("current_summ_delivered")) or sum(x for x in tranches if x) or None
        return trame(total, va[:n], amp[:n], wh(index), d.get("active_register_tier_delivered"), histo)


COMPTEURS = {"wifitic": WifiTIC, "tasmota-teleinfo": TasmotaTeleinfo, "zlinky": ZLinky}


# ---------------------------------------------------------------- réglages

def capteur(tab):
    return CAPTEURS[tab.get("type", "shelly")]


def phases(tab):
    """Phases du Linky que suivent les voies, ou None si rien n'est dit."""
    return [tab["phase"]] if "phase" in tab else tab.get("phases")


def sujets(tab):
    """Sujets MQTT d'un capteur : {sujet complet: sa partie propre au modèle}, et celui qui dit s'il est connecté."""
    c, racine = capteur(tab), tab["sujet"].strip("/")
    return {f"{racine}/{x}".strip("/"): x for x in c.sujets(tab)}, f"{racine}/{c.presence[0]}" if c.presence else None


def sujet_libre(nom, tabs):
    """« Lave-linge été » -> tableaux/lave-linge-ete, sans reprendre le sujet d'un autre."""
    nu = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode().lower()
    base = "tableaux/" + (re.sub(r"[^a-z0-9]+", "-", nu).strip("-") or "capteur")
    pris = {t["sujet"].strip("/") for t in tabs if t.get("sujet")}
    return next(x for k in range(1, len(pris) + 2) if (x := base if k == 1 else f"{base}-{k}") not in pris)


def controler(tab):
    """Ce qui ne va pas dans la configuration d'un capteur, ou None."""
    c = CAPTEURS.get(tab.get("type", "shelly"))
    if not c:
        return f"type inconnu, choisis parmi {', '.join(CAPTEURS)}"
    if tab.get("hote") and not tab.get("sujet") and not c.http:
        return f"un capteur {c.nom} ne se lit que par MQTT : remplace « hote » par « sujet »"
    if tab.get("sujet") and not c.mqtt:
        return f"un {c.nom} ne se lit que sur place : remplace « sujet » par « hote »"
    motif = ORIGINES.get(tab.get("type"))
    if any(k in tab and not (motif and isinstance(tab[k], str) and re.fullmatch(motif, tab[k])) for k in ("origine", "energie")):
        return "« origine » ou « energie » n'est pas un nom que ce logiciel accepte"
    p = phases(tab)
    if p is not None and (not isinstance(p, list) or len(p) not in (1, 3) or len(set(p)) != len(p) or not set(p) <= {1, 2, 3}):
        return "« phase » va de 1 à 3, et « phases » en donne une, ou trois différentes"
    if type(tab.get("voie", 1)) is not int or tab.get("voie", 1) < 1:
        return "« voie » commence à 1"
    champs = tab.get("champs", {})
    if not isinstance(champs, dict) or not all(k in Json.champs and isinstance(v, str) for k, v in champs.items()):
        return f"« champs » n'accepte que {', '.join(Json.champs)}"
    return None


def relier(tab, lu):
    """Phases du Linky pour cette mesure. Une seule voie doit dire la sienne : se tromper fausserait le reste de la maison."""
    attendu = 3 if "c_act_power" in lu[0] or "c_aprt_power" in lu[0] else 1
    p = phases(tab) or ([1, 2, 3] if attendu == 3 else None)
    if p is None:
        raise ValueError("ajoute « phase » (1, 2 ou 3 ; toujours 1 en monophasé) à ce capteur")
    if len(p) != attendu:
        raise ValueError(f"ce capteur mesure {attendu} voie(s), mais {len(p)} phase(s) sont indiquées")
    return p
