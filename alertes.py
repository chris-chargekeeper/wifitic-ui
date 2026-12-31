"""Notifications sur le téléphone quand un gros appareil démarre (Web Push, sans compte ni application tierce).

Le message est chiffré pour l'appareil qui le reçoit (RFC 8291) : Apple, Google ou Mozilla le transportent sans pouvoir le lire.
Les abonnements et la clé de signature restent à côté de la base, hors des sauvegardes.
"""
from __future__ import annotations

import base64
import contextlib
import hmac
import json
import os
import secrets
import sqlite3
import struct
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import appareils
from analyse import MAISON, caler, fr, grille, marches, residu, ressemble, va
from historique import prix_actuel
from langues import LANGUES, T, traduire
from tarifs import tarif

SEUILS, SEUIL = (1000, 1500, 2000, 3000, 6000), 1500    # VA
TENUE = 10                          # s au-dessus du maximum avant de prévenir : un moteur qui démarre ne compte pas
FENETRE, REPOS = 600, 1800          # s relues à chaque passage ; s sans démarrage avant de prévenir à nouveau
MAXIMUM = 20                        # appareils abonnés
# Seuls ces services de notification reçoivent une requête : l'adresse vient du navigateur.
SERVICES = ("fcm.googleapis.com", ".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
CONTACT = "https://github.com/chris-chargekeeper/wifitic-ui"
VERROU = threading.RLock()


def possible():
    try:
        import cryptography  # noqa: F401
    except ImportError:
        return False
    return True


def b64(x):
    return base64.urlsafe_b64encode(x).rstrip(b"=").decode()


def octets(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------------------------------------------------------------- réglages et abonnements

def fichier(cfg):
    return Path(f"{cfg['base']}.alertes")


def lire(cfg):
    f = fichier(cfg)
    return {"seuil": SEUIL, "abonnes": [], **(json.loads(f.read_text()) if f.exists() else {})}


def ecrire(cfg, d):
    f = fichier(cfg)
    tmp = f.with_name(f".{f.name}.{secrets.token_hex(6)}")
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as g:
        json.dump(d, g)
    os.replace(tmp, f)


def cle(cfg):
    """Clé qui signe les envois, créée au premier usage."""
    from cryptography.hazmat.primitives.asymmetric import ec
    with VERROU:
        d = lire(cfg)
        if "cle" not in d:
            d["cle"] = b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))
            ecrire(cfg, d)
    return ec.derive_private_key(int.from_bytes(octets(d["cle"]), "big"), ec.SECP256R1())


def publique(k):
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    return k.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def service_connu(adresse):
    try:
        u = urlsplit(adresse)
        hote, port = u.hostname or "", u.port
    except ValueError:
        return False
    return (u.scheme == "https" and port in (None, 443) and not u.username
            and any(hote == s or s[0] == "." and hote.endswith(s) for s in SERVICES))


def verifier(d):
    from cryptography.hazmat.primitives.asymmetric import ec
    adresse, p, a = d["adresse"], d["p256dh"], d["auth"]
    try:
        if not service_connu(adresse) or len(adresse) > 2000 or len(octets(a)) != 16:
            raise ValueError
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), octets(p))
    except (ValueError, TypeError):
        raise ValueError("abonnement refusé : ce service de notification est inconnu") from None
    return {"adresse": adresse, "p256dh": p, "auth": a, "langue": d.get("langue") if d.get("langue") in LANGUES else None, "cree": int(time.time())}


def essayer(cfg, adresse, n):
    if n:
        time.sleep(4)
    return envoyer(cfg, T("Notification d'essai"), T("Tout marche. Tu recevras une alerte ici quand un gros appareil démarre."), adresse)


def agir(cfg, d):
    """Demandes venues de l'écran des réglages."""
    if not possible():
        return {"possible": False}
    action, adresse = d.get("action"), d.get("adresse")
    with VERROU:
        x = lire(cfg)
        autres = [a for a in x["abonnes"] if a["adresse"] != adresse]
        if action == "abonner":
            if len(autres) >= MAXIMUM:
                raise ValueError("trop d'appareils reçoivent déjà les notifications")
            ecrire(cfg, {**x, "abonnes": [*autres, verifier(d)]})
        elif action == "retirer":
            ecrire(cfg, {**x, "abonnes": autres})
        elif action == "regler":
            if d["seuil"] not in SEUILS:
                raise ValueError("seuil inconnu")
            ecrire(cfg, {**x, "seuil": d["seuil"]})
    if action == "essai" and not any(essayer(cfg, adresse, n) for n in range(3)):
        raise ValueError("la notification n'est pas partie : désactive puis réactive-la sur cet appareil")
    k = b64(publique(cle(cfg)))
    x = lire(cfg)
    return {"possible": True, "cle": k, "seuil": x["seuil"], "seuils": SEUILS, "actif": any(a["adresse"] == adresse for a in x["abonnes"])}


# ---------------------------------------------------------------- envoi

def hkdf(sel, secret, info, n):
    return hmac.digest(hmac.digest(sel, secret, "sha256"), info + b"\1", "sha256")[:n]


def chiffrer(texte, p256dh, auth, ephemere=None, sel=None):
    """Chiffre pour un seul navigateur (RFC 8291, aes128gcm)."""
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    k, sel, lui = ephemere or ec.generate_private_key(ec.SECP256R1()), sel or os.urandom(16), octets(p256dh)
    commun = k.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), lui))
    moi = publique(k)
    graine = hkdf(octets(auth), commun, b"WebPush: info\0" + lui + moi, 32)
    corps = AESGCM(hkdf(sel, graine, b"Content-Encoding: aes128gcm\0", 16)).encrypt(
        hkdf(sel, graine, b"Content-Encoding: nonce\0", 12), texte + b"\2", None)
    return sel + struct.pack(">IB", 4096, len(moi)) + moi + corps


def signature(k, adresse):
    """Prouve au service de notification que l'envoi vient bien de cette installation (RFC 8292)."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    u = urlsplit(adresse)
    jeton = ".".join(b64(json.dumps(x, separators=(",", ":")).encode()) for x in (
        {"typ": "JWT", "alg": "ES256"}, {"aud": f"https://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": CONTACT}))
    r, s = utils.decode_dss_signature(k.sign(jeton.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={jeton}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(publique(k))}"


class SansRenvoi(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def poster(k, abonne, message):
    """Code de réponse du service de notification, 0 s'il est injoignable."""
    req = urllib.request.Request(abonne["adresse"], chiffrer(json.dumps(message).encode(), abonne["p256dh"], abonne["auth"]), {
        "Authorization": signature(k, abonne["adresse"]), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "TTL": "900", "Urgency": "high"})       # après un quart d'heure, l'alerte n'a plus d'intérêt
    try:
        with urllib.request.build_opener(SansRenvoi).open(req, timeout=10) as r:
            return r.status
    except urllib.error.HTTPError as e:
        e.close()
        return e.code
    except OSError:
        return 0


def envoyer(cfg, titre, corps, adresse=None):
    """Envoie à tous les abonnés, ou à un seul ; rend le nombre d'envois acceptés."""
    k, partis, perdus = cle(cfg), 0, set()
    for a in lire(cfg)["abonnes"]:
        if adresse is not None and a["adresse"] != adresse:
            continue
        code = poster(k, a, {"titre": traduire(titre, a["langue"]), "corps": traduire(corps, a["langue"])})
        partis += 200 <= code < 300
        # Désinstallée ou refusée sur ce téléphone ; mais un abonnement tout neuf met parfois quelques secondes à être connu.
        if code in (404, 410) and time.time() - a["cree"] > 600:
            perdus.add(a["adresse"])
        if not 200 <= code < 300:
            print(f"Notification non remise : {code or 'service injoignable'}", flush=True)
    if perdus:
        with VERROU:
            x = lire(cfg)
            ecrire(cfg, {**x, "abonnes": [a for a in x["abonnes"] if a["adresse"] not in perdus]})
    return partis


# ---------------------------------------------------------------- guet

class Guet:
    """Repère les démarrages dans les dernières minutes, chacun une seule fois."""

    def __init__(self, depuis):
        self.depuis, self.vus, self.pleines, self.memoire = depuis, [], {}, sqlite3.connect(":memory:", check_same_thread=False)
        self.memoire.executescript("""
            CREATE TABLE mesures(ts INTEGER, total REAL, p1 REAL, p2 REAL, p3 REAL, exact INTEGER, idx REAL, periode TEXT);
            CREATE TABLE tableaux(tableau TEXT, ts INTEGER, w REAL, p1 REAL, p2 REAL, p3 REAL, idx REAL);
            CREATE TABLE flux(nom TEXT, genre TEXT, ts INTEGER, w REAL, p1 REAL, p2 REAL, p3 REAL, plus REAL, moins REAL);""")

    def relire(self, db, t):
        """Copie les dernières minutes. Une valeur stable n'est écrite qu'une fois par minute : elle est prolongée
        jusqu'au dernier contact, sinon l'alerte attendrait la mesure suivante."""
        vu = (db.execute("SELECT vu FROM liaison").fetchone() or (None,))[0] or 0
        for table, cle_, i in (("mesures", None, 0), ("tableaux", 0, 1), ("flux", 0, 2)):
            lignes = db.execute(f"SELECT * FROM {table} WHERE ts>? AND ts<=? ORDER BY ts", (t - FENETRE, t)).fetchall()
            derniers = {l[cle_] if cle_ is not None else None: l for l in lignes}
            lignes += [(*l[:i], int(vu), *l[i + 1:]) for l in derniers.values() if 0 < vu - l[i] <= 75 and vu <= t]
            self.memoire.execute(f"DELETE FROM {table}")
            if lignes:
                self.memoire.executemany(f"INSERT INTO {table} VALUES({','.join('?' * len(lignes[0]))})", lignes)
        self.memoire.commit()

    def passer(self, db, t, seuil):
        """Démarrages d'au moins `seuil` VA à annoncer : (tableau, instant, VA par phase, VA de toute la maison)."""
        self.relire(db, t)
        m, a, b = self.memoire, t - FENETRE, t + 1
        noms = sorted(n for n, in m.execute("SELECT DISTINCT tableau FROM tableaux"))
        self.vus = [x for x in self.vus if t - x[1] <= REPOS]
        out = []
        for n in [*noms, ""]:
            for x in marches(grille(m, a, b, n) if n else residu(m, a, b, noms)):
                if x is None or sum(x[1]) < seuil or x[0] < self.depuis:
                    continue
                pareils = [y for y in self.vus if y[0] == n and ressemble(y[2], x[1], 0.2) is not None]
                if any(abs(y[1] - x[0]) <= 20 for y in pareils):
                    continue                        # déjà vu au passage précédent
                self.vus.append((n, *x))
                if not pareils:
                    pic = max((p[1] for p in grille(m, x[0], b) if p), default=sum(x[1]))
                    out.append((n, *x, pic))
        return out


    def deborder(self, db, t):
        """(phase ou None, VA, VA permis) quand une phase dépasse l'abonnement ; à appeler après `passer`."""
        permis, vu = db.execute("SELECT souscrit,vu FROM liaison").fetchone() or (None, None)
        l = self.memoire.execute("SELECT ts,total,p1,p2,p3,exact FROM mesures ORDER BY ts").fetchall()
        if not permis or not l or t - (vu or 0) > 30:
            return None
        nb = 3 if any(x[3] or x[4] for x in l) else 1
        debut = max((x[0] for x in l if x[0] <= t - TENUE), default=None)
        if debut is None:
            return None
        tenues = [x[2:5] if x[5] else caler(x[1], x[2:5], nb) for x in l if x[0] >= debut]
        bas = [min(x[i] for x in tenues) for i in range(nb)]
        i = max(range(nb), key=lambda k: bas[k])
        if bas[i] < permis or t - self.pleines.get(i, 0) < REPOS:
            return None
        self.pleines[i] = t
        return i + 1 if nb > 1 else None, bas[i], permis


def prevenir(phase, v, permis):
    """Avertissement avant une coupure."""
    if phase:
        return T("Trop d'appareils sur la phase {0}", phase), T("Elle porte {0}, ton abonnement en permet {1}. Arrête un gros appareil, sinon le compteur peut couper.", va(v), va(permis))
    return T("Trop d'appareils en même temps"), T("La maison tire {0}, ton abonnement en permet {1}. Arrête un gros appareil, sinon le compteur peut couper.", va(v), va(permis))


def jour_cher(db, cfg, t, dernier=None):
    """(date, titre, texte) au début d'une période rouge ou de pointe annoncée par le Linky, une seule fois par jour."""
    prix = tarif(prix_actuel(db, cfg))
    if not prix or not prix.jours:
        return None
    jour, niveau = prix.situer(db, int(t) - 1200, int(t) + 1, False).situation(t)
    if jour not in ("rouge", "pointe") or niveau != "hp" or prix.jour(t) == dernier:
        return None
    titre = T("Jour rouge : l'électricité est très chère") if jour == "rouge" else T("Jour de pointe : l'électricité est très chère")
    return prix.jour(t), titre, T("{0} € le kWh en ce moment. Décale la voiture, la piscine et les machines aux heures creuses.", fr(prix.a(t), 2))


def reconnaitre(db, tableau, v, groupes=()):
    """Noms donnés par l'utilisateur qui correspondent, sinon une piste tirée des démarrages passés."""
    mesures = {n for n, in db.execute("SELECT DISTINCT tableau FROM tableaux")}
    notes = []
    for nom, x in appareils.lire(db).items():
        ici = (x["lieu"] or MAISON) == tableau if tableau else x["lieu"] not in mesures
        proches = [e for f, _ in x["formes"] if (e := ressemble(f, v, 0.15)) is not None] if ici else []
        if proches:
            notes.append((min(proches), nom))
    if notes:
        return [n for _, n in sorted(notes)[:2]], None
    pistes = [(e, g["piste"]) for g in groupes if not g["connu"] and g["piste"] and g["tableau"] == tableau and g["nb"] >= 2
              and (e := ressemble(g["v"], v, 0.15)) is not None]
    return [], min(pistes)[1] if pistes else None


def rediger(noms, piste, v, pic):
    saut, total = va(sum(v)), va(pic)
    if noms:
        titre = T("{0} vient de démarrer", *noms) if len(noms) == 1 else T("{0} ou {1} vient de démarrer", *noms)
        return titre, T("+{0} d'un coup. Pic de la maison : {1}.", saut, total)
    if piste:
        return T("Un gros appareil vient de démarrer"), T("+{0} d'un coup, peut-être : {1}. Pic de la maison : {2}.", saut, piste, total)
    return T("Un gros appareil vient de démarrer"), T("+{0} d'un coup, appareil pas encore identifié. Pic de la maison : {1}.", saut, total)


def guetter(cfg, ouvrir, groupes, pause=5):
    """Boucle de fond : ne lit rien tant que personne n'est abonné."""
    if not possible():
        return
    guet = cher = None
    while True:
        try:
            x = lire(cfg)
            if not x["abonnes"]:
                guet = None
            else:
                guet = guet or Guet(time.time())
                with contextlib.closing(ouvrir(cfg["base"])) as db:
                    textes = [rediger(*reconnaitre(db, n, v, groupes()), v, pic) for n, _, v, pic in guet.passer(db, time.time(), x["seuil"])]
                    trop = guet.deborder(db, time.time())
                    if x := jour_cher(db, cfg, time.time(), cher):
                        cher = x[0]
                        textes.append(x[1:])
                for titre, corps in [prevenir(*trop)] * bool(trop) + textes:
                    envoyer(cfg, titre, corps)
        except Exception as e:                      # ne doit jamais arrêter l'interface
            print(f"Notifications interrompues : {e}", flush=True)
            time.sleep(60)
        time.sleep(pause)
