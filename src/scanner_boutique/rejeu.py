"""Visites enregistrées (HAR) : enregistrement complété, lecture, rejeu hors ligne.

`route_from_har` de Playwright n'est pas utilisé : une redirection de la page de départ y bloque la navigation, une réponse
qui pose plusieurs cookies n'en pose qu'un, et la deuxième visite d'une même URL y reçoit la réponse de la première.
Ici, la n-ième demande d'une URL reçoit sa n-ième réponse, page ouverte par page ouverte ; une requête absente du HAR,
ou restée sans réponse à l'enregistrement, est abandonnée. Rien ne part sur le réseau (voir ARGUMENTS_HORS_LIGNE).

Le fichier est allégé : contenu des images, polices et vidéos retiré (medias.py), corps identiques écrits une seule fois.
Un HAR ordinaire, sans ces ajouts, se rejoue aussi.
"""
import base64
import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl, urldefrag, urljoin, urlsplit

from scanner_boutique import medias
from scanner_boutique.ajout import est_envoi
from scanner_boutique.catalogue import COOKIES_ACCES
from scanner_boutique.pages import AJOUT, Choix

# Bloc ajouté au HAR : URL saisie, instant du rechargement, ouvertures de page, adresses choisies, cookies d'accès
# (valeur masquée). La même clé, dans le contenu d'une réponse, dit ce qui en a été retiré.
CLE = "_scanner_boutique"
POIDS_MAX = 90 * 10**6  # octets : GitHub refuse un fichier de plus de 100 Mo
MASQUE = "masque"
COOKIE_ACCES_LISIBLE = re.compile(r"((?:^|[;,\n])\s*(?:%s)=)[^;,\n]*" % "|".join(sorted(COOKIES_ACCES)))
# Filet sous l'interception : ni résolution de nom, ni proxy (redirections du navigateur, WebSocket).
ARGUMENTS_HORS_LIGNE = ["--host-resolver-rules=MAP * ~NOTFOUND", "--no-proxy-server"]
REDIRECTIONS = (301, 302, 303, 307, 308)
SAUTS_MAX = 20
LONGUEUR_CHANGEANTE = 8  # caractères : une heure en secondes en a 10, un tirage davantage
# Ce que devient une demande (compteurs du diagnostic).
SERVIE, REPLI, CORPS_VIDE = "servie", "servie_par_repli", "servie_corps_absent"
INCONNUE, PLUS_TARD, INACHEVEE = "absente", "absente_mais_vue_plus_tard", "restee_sans_reponse_a_l_enregistrement"
SANS_REPONSE = (INCONNUE, PLUS_TARD, INACHEVEE)
# En-têtes qui décrivent le transport d'origine : le HAR contient le corps déjà décodé.
NOM_ENTETE = re.compile(r"[!#$%&'*+.^_`|~0-9a-z-]+")  # un autre nom (vide, « :status ») n'est pas un en-tête à servir
ENTETES_DE_TRANSPORT = ("content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive")


class ErreurHar(Exception):
    """HAR inutilisable (à lire ou à écrire) : code 2, aucun navigateur lancé."""


# ---------- enregistrement ----------

def verifier_destination(chemin):
    chemin = Path(chemin)
    if chemin.suffix.lower() != ".har":
        raise ErreurHar(f"enregistrement impossible : {chemin} doit finir par .har")
    if chemin.exists():
        raise ErreurHar(f"enregistrement impossible : {chemin} existe déjà (il n'est jamais écrasé)")
    if not chemin.parent.is_dir():
        raise ErreurHar(f"enregistrement impossible : le dossier {chemin.parent} n'existe pas")


def brouillon(chemin):
    """Où Playwright écrit le HAR brut : le nom final n'apparaît qu'une fois le fichier complété et masqué."""
    chemin = Path(chemin)
    return chemin.with_name(chemin.name + ".partiel")


def brouillon_suite(chemin):
    """HAR brut du navigateur neuf de « accepter » et « changer d'avis »."""
    chemin = Path(chemin)
    return chemin.with_name(chemin.name + ".suite.partiel")


def publier(brut, chemin):
    try:
        os.replace(brut, chemin)
    except OSError as e:
        Path(brut).unlink(missing_ok=True)
        raise ErreurHar(f"enregistrement impossible : {e}") from None


def _masquer(har):
    """Masque la valeur des cookies d'accès : elle ouvre la boutique protégée à qui lit le fichier."""
    for entree in har["log"]["entries"]:
        for message in (entree["request"], entree["response"]):
            for entete in message.get("headers", []):
                if entete["name"].lower() in ("cookie", "set-cookie"):
                    entete["value"] = COOKIE_ACCES_LISIBLE.sub(r"\g<1>" + MASQUE, entete["value"])
            for cookie in message.get("cookies", []):
                if cookie["name"] in COOKIES_ACCES:
                    cookie["value"] = MASQUE


def _alleger(har):
    """Retire le contenu des images, polices et vidéos, et n'écrit qu'une fois un corps qui revient d'une page à l'autre."""
    premiers = {}
    for rang, entree in enumerate(har["log"]["entries"]):
        contenu = entree["response"].get("content") or {}
        texte, codage, mime = contenu.get("text"), contenu.get("encoding"), contenu.get("mimeType") or ""
        if not texte:
            continue
        type_ressource = entree.get("_resourceType", "")
        octets = base64.b64decode(texte) if codage == "base64" else texte.encode("utf-8")
        if medias.a_retirer(type_ressource, mime, len(octets)):
            contenu[CLE] = {"retire": type_ressource, "dimensions": medias.dimensions(octets)}
        elif len(octets) > medias.GARDE:
            premier = premiers.setdefault((hashlib.sha256(octets).digest(), codage), rang)
            if premier == rang:
                continue
            contenu[CLE] = {"identique_a": premier}
        else:
            continue
        contenu.pop("text")
        contenu.pop("encoding", None)


def completer(chemin, url, rechargement, cookies_acces=(), ouvertures=(), choix=None, ajout=False, acceptation=False, suite=None):
    """Ajoute au HAR écrit par Playwright l'URL saisie et l'instant du rechargement (datetime UTC, ou None), puis l'allège.

    `ouvertures` : (moment, rôle, instant) de chaque page ouverte ; `choix` : adresse retenue par rôle (Choix ou None).
    `ajout` : la visite comprend l'ajout au panier ; `acceptation` : elle comprend « accepter » et « changer d'avis ». `suite` : HAR
    brut du navigateur neuf de ces deux scénarios, ou None ; il est réuni au premier, puis supprimé. `cookies_acces` : cookies qui ont ouvert une boutique protégée ; ils sont notés et masqués partout. En cas d'échec,
    le fichier est supprimé.
    """
    chemin = Path(chemin)
    try:
        har = json.loads(chemin.read_bytes().decode("utf-8"))
        if suite is not None:
            har["log"]["entries"] += json.loads(Path(suite).read_bytes().decode("utf-8"))["log"]["entries"]
        har["log"][CLE] = {"url": url, "rechargement": rechargement.isoformat() if rechargement else None}
        if ouvertures:
            har["log"][CLE]["ouvertures"] = [{"moment": m, "role": r, "instant": i.isoformat()} for m, r, i in ouvertures]
            har["log"][CLE]["pages"] = {role: c and {"adresse": c.adresse, "supposee": c.supposee}
                                        for role, c in (choix or {}).items()}
        if ajout:
            har["log"][CLE]["ajout"] = True
        if acceptation:
            har["log"][CLE]["acceptation"] = True
        if cookies_acces:
            _masquer(har)
            har["log"][CLE]["cookies_acces"] = [
                {"name": c["name"], "value": MASQUE, "domain": c["domain"], "path": c["path"],
                 "httpOnly": bool(c.get("httpOnly"))} for c in cookies_acces]
        _alleger(har)
        chemin.write_bytes((json.dumps(har, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as e:
        chemin.unlink(missing_ok=True)
        raise ErreurHar(f"enregistrement impossible : {e}") from None
    finally:
        if suite is not None:  # jamais masqué : il ne doit pas rester
            Path(suite).unlink(missing_ok=True)


# ---------- lecture ----------

def _instant(texte):
    instant = datetime.fromisoformat(texte.replace("Z", "+00:00"))
    return instant if instant.tzinfo else instant.replace(tzinfo=timezone.utc)


def _sans_fragment(url):
    return urldefrag(url).url


def _sans_requete(url):
    return url.split("#")[0].split("?")[0]


def _changeante(url):
    """Vrai si l'adresse porte, après le « ? », une valeur assez longue pour être une heure ou un tirage au hasard."""
    return any(len(valeur) >= LONGUEUR_CHANGEANTE for _, valeur in parse_qsl(urlsplit(url).query))


def _entete_valide(valeur):
    """Valeur que Chromium accepte. Un en-tête répété peut être noté en une valeur, une ligne par répétition : les lignes
    sont jointes par des virgules, comme le veut HTTP. Un seul en-tête invalide lui ferait refuser toute la réponse, sans
    erreur visible : la page attendrait jusqu'au délai."""
    return ", ".join(v.strip() for v in re.split(r"[\r\n]+", valeur.replace("\0", "")) if v.strip())


def _reponse(entree, corps_lus=None):
    """`corps_lus` : corps des réponses déjà lues, où un corps écrit une seule fois est retrouvé."""
    corps_lus = [] if corps_lus is None else corps_lus
    reponse = entree["response"]
    entetes = [(e["name"].lower(), e["value"]) for e in reponse["headers"]]
    statut, contenu = int(reponse["status"]), reponse.get("content") or {}
    allege = contenu.get(CLE) or {}
    if "retire" in allege:
        taille = allege.get("dimensions")
        corps = medias.remplacant(allege["retire"], contenu.get("mimeType") or "", taille and tuple(map(int, taille)))
        statut = 200 if statut == 206 else statut  # un morceau du fichier d'origine : le petit fichier est entier
        entetes = [(n, v) for n, v in entetes if n not in ("content-range", "accept-ranges")]
    elif "identique_a" in allege:
        corps = corps_lus[allege["identique_a"]]
    else:
        corps = contenu.get("text") or ""
        corps = base64.b64decode(corps) if contenu.get("encoding") == "base64" else corps.encode("utf-8")
    corps_lus.append(corps)
    lieu = reponse.get("redirectURL") or next((v for n, v in entetes if n == "location"), "")
    url = entree["request"]["url"]
    return {"url": url, "statut": statut, "entetes": entetes, "corps": corps,
            "vers": _sans_fragment(urljoin(url, lieu)) if lieu else "", "instant": _instant(entree["startedDateTime"]),
            # Corps absent : réponse vraiment vide, ou que le navigateur n'a pas pu rendre (préchargement tiré du cache).
            "type": str(entree.get("_resourceType") or "non précisé"), "demandee": False, "corps_repris": False,
            "mime": str(contenu.get("mimeType") or ""),
            "corps_absent": statut == 200 and not corps}


def _corps_perdu(entree):
    """Vrai si la réponse avait un corps que le navigateur n'a pas pu rendre : la page s'est rechargée ou a été quittée juste
    après l'avoir reçue (taille -1), ou un préchargement l'a tirée du cache (rien n'a été transféré)."""
    reponse, contenu = entree["response"], entree["response"].get("content") or {}
    if entree["request"]["method"].upper() != "GET" or int(reponse["status"]) != 200:
        return False
    if contenu.get("text") or CLE in contenu:
        return False
    return contenu.get("size") == -1 or reponse.get("_transferSize") == 0


def _retrouver_les_corps(entrees, perdus):
    """Rend à une réponse le corps reçu une autre fois pour la même adresse : la suivante d'abord, sinon une précédente."""
    par_adresse = {}
    for rang, (cle, reponse) in enumerate(entrees):
        if reponse["corps"] and reponse["statut"] == 200:
            par_adresse.setdefault(cle, []).append((rang, reponse["corps"]))
    for rang, (cle, reponse) in enumerate(entrees):
        if rang in perdus and cle in par_adresse:
            connus = par_adresse[cle]
            reponse["corps"] = next((corps for r, corps in connus if r > rang), connus[-1][1])
            reponse["corps_absent"], reponse["corps_repris"] = False, True


def _retrouver_les_entetes(entrees):
    """Complète les en-têtes d'une réponse revalidée : le navigateur la note en 200, avec les seuls en-têtes du « 304 ».

    Sans content-type, une page s'affiche comme du texte et aucun de ses scripts ne tourne. Comme dans un cache, les en-têtes
    manquants viennent de la dernière réponse complète de la même adresse ; à défaut, le type est celui noté par le HAR.
    """
    completes = {}
    for cle, reponse in entrees:
        if any(nom == "content-type" for nom, _ in reponse["entetes"]):
            if reponse["statut"] == 200:
                completes[cle] = reponse["entetes"]
            continue
        if reponse["statut"] != 200:
            continue
        presents = {nom for nom, _ in reponse["entetes"]} | {"set-cookie"}
        reponse["entetes"] += [(n, v) for n, v in completes.get(cle, ()) if n not in presents]
        if cle not in completes and "/" in reponse["mime"]:
            type_ = reponse["mime"].split(";")[0].strip()
            # Le HAR garde un texte déjà décodé : il est servi en UTF-8, quel que soit le jeu de caractères d'origine.
            reponse["entetes"].append(("content-type", f"{type_}; charset=utf-8" if type_.startswith("text/") else type_))


def lire(chemin):
    """Lit et valide un HAR. Retourne un Rejeu, ou lève ErreurHar."""
    try:
        log = json.loads(Path(chemin).read_bytes().decode("utf-8-sig"))["log"]
        corps_lus = []
        entrees = [((e["request"]["method"].upper(), _sans_fragment(e["request"]["url"])), _reponse(e, corps_lus))
                   for e in log["entries"]]
        _retrouver_les_corps(entrees, {rang for rang, e in enumerate(log["entries"]) if _corps_perdu(e)})
        _retrouver_les_entetes(entrees)
        infos = log.get(CLE) or {}
        url = infos.get("url") or (entrees[0][1]["url"] if entrees else "")
        rechargement = _instant(infos["rechargement"]) if infos.get("rechargement") else None
        cookies_acces = [{**{cle: str(c[cle]) for cle in ("name", "value", "domain", "path")},
                          "httpOnly": bool(c.get("httpOnly"))}
                         for c in infos.get("cookies_acces") or []]
        ouvertures = [((o["moment"], o["role"]), _instant(o["instant"])) for o in infos.get("ouvertures") or []]
        choix = {role: None if c is None else Choix(str(c["adresse"]), bool(c["supposee"]))
                 for role, c in (infos.get("pages") or {}).items()}
    except OSError as e:
        raise ErreurHar(f"HAR illisible : {chemin} ({e.strerror or e})") from None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise ErreurHar(f"HAR invalide : {chemin} n'est pas une visite enregistrée") from None
    if not entrees or not isinstance(url, str):
        raise ErreurHar(f"HAR invalide : {chemin} ne contient aucune requête")
    return Rejeu(url, entrees, rechargement, cookies_acces, ouvertures, choix, infos.get("ajout") is True, infos.get("acceptation") is True)


# ---------- rejeu ----------

def decaler_expiration(set_cookie, instant, maintenant):
    """Décale `Expires` de l'écart entre l'enregistrement et le rejeu : un cookie de 30 minutes en garde 30."""
    morceaux = set_cookie.split(";")
    for i, morceau in enumerate(morceaux[1:], 1):
        nom, _, valeur = morceau.partition("=")
        if nom.strip().lower() == "expires":
            try:
                date = parsedate_to_datetime(valeur.strip().replace("-", " "))
                if date.tzinfo is None:
                    date = date.replace(tzinfo=timezone.utc)
                date = (date + (maintenant - instant)).astimezone(timezone.utc)
                morceaux[i] = " Expires=" + format_datetime(date, usegmt=True)
            except (ValueError, TypeError, IndexError, OverflowError):
                pass  # date illisible : laissée telle quelle, le navigateur en juge
    return ";".join(morceaux)


class Rejeu:
    """Réponses rangées par phase : une par page ouverte, ou deux (avant et après le rechargement) si le HAR ne date pas
    ses ouvertures."""

    def __init__(self, url, entrees, rechargement=None, cookies_acces=(), ouvertures=(), choix=None, ajout=False,
                 acceptation=False):
        self.ajout = ajout  # faux pour une visite d'avant la V3.1f : elle se rejoue sans ajout
        self.acceptation = acceptation  # de même pour une visite d'avant la V3.1g
        self.url, self.cookies_acces, self.choix = url, cookies_acces, choix or {}
        limites = [instant for _, instant in ouvertures] or ([rechargement] if rechargement else [])
        self._limites = limites
        self._ouvertures = {nom: rang for rang, (nom, _) in enumerate(ouvertures, 1)}
        self._phases = [{} for _ in range(len(limites) + 1)]  # réponses par (méthode, adresse)
        self._chemins = [{} for _ in range(len(limites) + 1)]  # les mêmes, adresse sans sa partie « ?… »
        for cle, reponse in entrees:
            phase, (methode, adresse) = sum(reponse["instant"] >= limite for limite in limites), cle
            self._phases[phase].setdefault(cle, []).append(reponse)
            self._chemins[phase].setdefault((methode, _sans_requete(adresse)), []).append(reponse)
        self._phase = 0
        self.instant = entrees[0][1]["instant"]  # début de l'enregistrement : heure de départ du rejeu
        self._rangs = {}
        self.absentes = 0  # demandes sans réponse enregistrée, abandonnées
        self.replis = 0  # demandes servies par une réponse de même chemin
        self.derniere = None  # ce qui vient d'être servi, sans adresse (diagnostic)
        self.sauts = []  # URL traversées par les redirections, que le navigateur ne demande pas lui-même

    def ouvrir(self, moment, role):
        """À appeler avant d'ouvrir une page : les réponses viennent désormais de cette page de l'enregistrement."""
        self._phase = self._ouvertures.get((moment, role), self._phase)

    def a_ouvert(self, moment, role):
        """Faux si l'enregistrement s'est arrêté avant le refus : sans cela, les réponses d'avant le refus passeraient pour
        celles d'après. Une page d'avant le refus qui manque se voit à l'absence de sa réponse (voir `contient`)."""
        return (moment == "avant" and role != AJOUT) or not self._ouvertures or (moment, role) in self._ouvertures

    def ouverture(self, moment, role):
        """Instant où cette page a été ouverte à l'enregistrement, ou None s'il n'est pas noté."""
        rang = self._ouvertures.get((moment, role))
        return rang and self._limites[rang - 1]

    def contient(self, url):
        """Vrai si l'enregistrement a demandé cette page, même sans recevoir de réponse."""
        return any(("GET", _sans_fragment(url)) in phase for phase in self._phases)

    def recharger(self):
        """À appeler avant le rechargement : les réponses viennent désormais de la deuxième partie de la visite."""
        if not self._ouvertures:
            self._phase = len(self._phases) - 1

    def _suivante(self, methode, url):
        """Réponse enregistrée pour cette adresse ; à défaut, pour le même chemin.

        Les requêtes de mesure portent une heure ou un tirage après le « ? », différents à chaque visite : la n-ième
        demande d'un chemin reçoit alors la n-ième réponse enregistrée pour ce chemin. Sans valeur de ce genre
        (« ?page=2 »), l'adresse désigne un autre contenu : pas de repli.
        """
        reponse = self._tirer(self._phases, (methode, _sans_fragment(url)))
        if reponse is None and _changeante(url):
            reponse = self._tirer(self._chemins, (methode, _sans_requete(url)))
            self.replis += reponse is not None
        return reponse

    def _tirer(self, index, cle):
        # Une réponse d'une page précédente peut servir (cache) ; celle d'une page suivante, ou d'après le refus, jamais.
        for phase in range(self._phase, -1, -1):
            reponses = index[phase].get(cle)
            if reponses:
                place = (index is self._chemins, phase, cle)
                rang = self._rangs.get(place, 0)
                self._rangs[place] = rang + 1
                reponse = reponses[min(rang, len(reponses) - 1)]
                reponse["demandee"] = True
                if reponse["statut"] <= 0:
                    # Interrompue par un rechargement de la page, puis reçue : au rejeu, le rechargement ne tombe pas au
                    # même moment, et la demande qui compte pourrait recevoir l'interruption.
                    reponse = next((r for r in reponses[rang + 1:] if r["statut"] > 0), reponse)
                return self._sans_304(index, cle, reponse)
        return None

    def _sans_304(self, index, cle, reponse):
        """« Non modifié » renvoie au cache, absent du rejeu : on sert la réponse complète connue de cette adresse."""
        if reponse["statut"] != 304:
            return reponse
        toutes = [r for phase in index[:self._phase + 1] for r in phase.get(cle, [])]
        return next((r for r in toutes if r["statut"] == 200), {**reponse, "statut": 200, "corps_absent": True})

    def arrivee(self, url):
        """Adresse finale de la page de départ, redirections suivies dans le HAR (les sauts sont notés)."""
        for _ in range(SAUTS_MAX):
            avant = dict(self._rangs), self.replis
            reponse = self._suivante("GET", url)
            if reponse is None or reponse["statut"] not in REDIRECTIONS or not reponse["vers"]:
                self._rangs, self.replis = avant  # la page elle-même reste à servir
                return url
            self.sauts.append(url)
            url = reponse["vers"]
        return url

    def servir(self, route, prechargement=False):
        """Répond depuis le HAR, sinon abandonne la requête. Retourne ce que la demande est devenue.

        Un préchargement jamais reçu reste en attente, comme à l'enregistrement : un échec ferait passer la page au suivant,
        et leur nombre dépendrait de la vitesse du rejeu.
        """
        requete, replis, self.derniere = route.request, self.replis, None
        methode, url = requete.method.upper(), requete.url
        reponse = self._suivante(methode, url)
        for _ in range(SAUTS_MAX):
            if reponse is None or reponse["statut"] <= 0:
                self.absentes += 1
                if not prechargement:
                    route.abort("failed")
                if reponse is not None:
                    return INACHEVEE
                cle = (methode, _sans_fragment(url))
                return PLUS_TARD if any(cle in phase for phase in self._phases[self._phase + 1:]) else INCONNUE
            self.derniere = {"statut": reponse["statut"], "type": reponse["type"], "octets": len(reponse["corps"]),
                             "corps_repris": reponse["corps_repris"], "page": self._page_de(reponse),
                             "redirection": reponse["statut"] in REDIRECTIONS}
            if reponse["statut"] not in REDIRECTIONS or not reponse["vers"]:
                route.fulfill(status=reponse["statut"], headers=self._entetes(reponse), body=reponse["corps"])
                return CORPS_VIDE if reponse["corps_absent"] else REPLI if self.replis > replis else SERVIE
            if requete.is_navigation_request():
                # Le cadre doit prendre l'origine d'arrivée : la page servie y va d'elle-même, requête interceptée.
                vers = json.dumps(reponse["vers"]).replace("<", "\\u003c")
                entetes = {"content-type": "text/html; charset=utf-8"}
                if est_envoi(requete) and (cookies := self._entetes(reponse).get("set-cookie")):
                    entetes["set-cookie"] = cookies  # le panier de la boutique est posé par cette réponse-là
                route.fulfill(status=200, headers=entetes,
                              body=f"<!doctype html><title>{escape(url)}</title><script>location.replace({vers})</script>")
                return SERVIE
            self.sauts.append(reponse["vers"])
            methode = methode if reponse["statut"] in (307, 308) else "GET"
            url = reponse["vers"]
            reponse = self._suivante(methode, url)
        route.abort("failed")
        return INCONNUE

    def _page_de(self, reponse):
        """Page de l'enregistrement d'où vient cette réponse : « moment page »."""
        rang = sum(reponse["instant"] >= limite for limite in self._limites)
        return next((" ".join(nom) for nom, r in self._ouvertures.items() if r == rang), "")

    def enregistrees(self, moment, role):
        """Réponses de cette page dans l'enregistrement, et celles que le rejeu n'a jamais demandées, par type."""
        if (moment, role) not in self._ouvertures:
            return {}
        reponses = [r for liste in self._phases[self._ouvertures[moment, role]].values() for r in liste]
        return {"enregistrees": dict(sorted(Counter(r["type"] for r in reponses).items())),
                "enregistrees_jamais_demandees":
                    dict(sorted(Counter(r["type"] for r in reponses if not r["demandee"]).items()))}

    def _entetes(self, reponse):
        entetes, cookies, maintenant = {}, [], datetime.now(timezone.utc)
        for nom, valeur in reponse["entetes"]:
            if nom == "set-cookie":
                cookies += [decaler_expiration(c, reponse["instant"], maintenant) for c in valeur.split("\n")]
            elif nom not in ENTETES_DE_TRANSPORT and NOM_ENTETE.fullmatch(nom):
                valeur = _entete_valide(valeur)
                entetes[nom] = f"{entetes[nom]}, {valeur}" if nom in entetes else valeur
        if cookies:
            entetes["set-cookie"] = "\n".join(cookies)  # Playwright pose un cookie par ligne
        return entetes
