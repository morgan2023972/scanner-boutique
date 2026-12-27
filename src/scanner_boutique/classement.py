"""Classement d'une observation en scan.json (V3.1b) : fonctions pures, sans navigateur.

Phase `avant_consentement` : chaque hôte tiers contacté et chaque cookie posé donne une trouvaille, classée par
catalogue. Phase `apres_refus` : seuls les cookies reposés après « refuser, effacer, recharger » sont des trouvailles, les
hôtes contactés sont listés pour information. `pixels` est « sans_objet » (V3.2).
Tri : trouvailles par (type, hôte ou nom, domaine), cookies par (nom, domaine), hôtes triés : sortie déterministe.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from scanner_boutique import catalogue
from scanner_boutique.bandeau import Bandeau

REFUS = "accès refusé par la boutique"
PROTEGEE = "boutique protégée"
INCONNU = "tiers non identifié"
STATUTS_REFUS = (401, 403, 429)
ACCES_PUBLIC, ACCES_MOT_DE_PASSE = "public", "mot_de_passe"

SANS_BANDEAU = "aucun bandeau détecté depuis la localisation déclarée"
SANS_REFUS = "refus absent du premier niveau"
# Constats : le code est stable (rapport client, fiches), le texte est affiché.
CONSTAT_SANS_REFUS = {"code": "refus_absent_premier_niveau", "texte": "refus absent du premier niveau (à vérifier)"}
CONSTAT_SANS_BANDEAU_PAYS = {"code": "aucun_bandeau_pays", "texte": "aucun bandeau pour ce pays"}


@dataclass
class Observation:
    """Ce que le navigateur a relevé : réponse du document, requêtes du contexte, cookies, région Shopify, bandeau.

    `apres` est l'observation faite après « refuser, effacer, recharger » ; `echec_refus` dit pourquoi elle manque alors
    qu'un refus était visible. `acces` dit comment la boutique a été ouverte.
    """
    statut: int | None = 200
    url_finale: str | None = None
    titre: str = ""
    requetes: list = field(default_factory=list)
    cookies: list = field(default_factory=list)  # {"name": ..., "domain": ...} (forme de Playwright)
    region: str = ""
    shopify: bool = False
    demande_par_shopify: bool | None = None
    bandeau: Bandeau = field(default_factory=Bandeau)
    apres: Observation | None = None
    echec_refus: str = ""
    acces: str = ACCES_PUBLIC


def est_page_mot_de_passe(url):
    return urlsplit(url or "").path.rstrip("/") == "/password"


def verifier_acces(observation):
    """Message d'échec d'accès (le scan s'arrête, code 2), ou None."""
    if observation.statut in STATUTS_REFUS:
        return REFUS
    if observation.statut is not None and observation.statut >= 400:
        return f"boutique injoignable (HTTP {observation.statut})"
    titre = (observation.titre or "").lower()
    if any(marqueur in titre for marqueur in catalogue.MARQUEURS_ANTIROBOT):
        return REFUS
    if est_page_mot_de_passe(observation.url_finale):
        return PROTEGEE
    return None


def ecart_region(pays, region):
    """Avertissement si la région mesurée n'est pas dans le pays déclaré (SC0), ou None. Sans l'un des deux : None."""
    if pays and region and not region.upper().startswith(pays.upper()):
        return f"région mesurée {region}, pays déclaré {pays}"
    return None


def code_sortie(trouvailles, erreurs, constats=()):
    """2 analyse impossible ou incomplète (prime sur 1) ; 1 au moins une trouvaille « tiers » ou un constat ; 0 sinon."""
    if erreurs:
        return 2
    return 1 if constats or any(t["categorie"] == "tiers" for t in trouvailles) else 0


def _hote(url):
    try:
        return (urlsplit(url).hostname or "").lower() or None
    except ValueError:
        return None


def _sans_www(hote):
    return hote[4:] if hote and hote.startswith("www.") else hote


def _url_sans_requete(url):
    s = urlsplit(url)
    return f"{s.scheme}://{s.netloc.lower()}{s.path}"


def _domaines(url, observation):
    return {h for h in (_sans_www(_hote(url)), _sans_www(_hote(observation.url_finale or ""))) if h}


def _de_la_boutique(hote, boutique):
    return any(hote == b or hote.endswith("." + b) for b in boutique)


def _urls_par_hote(requetes):
    par_hote = {}
    for requete in requetes:
        hote = _hote(requete)
        if hote and urlsplit(requete).scheme in ("http", "https"):
            par_hote.setdefault(hote, []).append(_url_sans_requete(requete))
    return par_hote


def _trouvailles_requetes(par_hote, boutique):
    trouvailles = []
    for hote, urls in par_hote.items():
        if _de_la_boutique(hote, boutique) or catalogue.est_hote_shopify(hote):
            continue
        if (nom := catalogue.cmp_pour_hote(hote)):
            traceur, categorie = nom, "cmp"
        elif (nom := catalogue.cdn_pour_hote(hote)):
            traceur, categorie = nom, "bibliotheque_cdn"
        else:
            traceur, categorie = catalogue.traceur_pour_hote(hote) or INCONNU, "tiers"
        trouvailles.append({"type": "requete", "hote": hote, "url": min(urls), "traceur": traceur,
                            "categorie": categorie})
    return trouvailles


def _classer_cookies(cookies, boutique):
    """(trouvailles, cookies propres à Shopify, autres cookies de la boutique)."""
    trouvailles, shopify, autres = [], [], []
    for nom, domaine in dict.fromkeys((c["name"], c["domain"]) for c in cookies):
        if catalogue.est_cookie_shopify(nom):
            shopify.append({"nom": nom, "domaine": domaine})
            continue
        if (cmp_ := catalogue.cmp_pour_cookie(nom)):
            traceur, categorie = cmp_, "cmp"
        elif (connu := catalogue.traceur_pour_cookie(nom)):
            traceur, categorie = connu, "tiers"
        elif _de_la_boutique(domaine.lstrip(".").lower(), boutique):
            autres.append({"nom": nom, "domaine": domaine})
            continue
        else:
            traceur, categorie = INCONNU, "tiers"
        trouvailles.append({"type": "cookie", "nom": nom, "domaine": domaine, "traceur": traceur,
                            "categorie": categorie})
    return trouvailles, shopify, autres


def _phase(trouvailles, par_hote, shopify, autres):
    return {
        "statut": "fait",
        "trouvailles": sorted(trouvailles, key=lambda t: (t["type"], t.get("hote") or t["nom"], t.get("domaine", ""))),
        "hotes_contactes": sorted(par_hote),
        "cookies_shopify": sorted(shopify, key=lambda c: (c["nom"], c["domaine"])),
        "cookies_autres": sorted(autres, key=lambda c: (c["nom"], c["domaine"])),
    }


def _phase_avant(observation, boutique):
    par_hote = _urls_par_hote(observation.requetes)
    trouvailles, shopify, autres = _classer_cookies(observation.cookies, boutique)
    return _phase(_trouvailles_requetes(par_hote, boutique) + trouvailles, par_hote, shopify, autres)


def cookies_gardes(acces):
    """Noms gardés par l'effacement : le choix du visiteur, et l'accès si la boutique a été ouverte par mot de passe."""
    return catalogue.COOKIES_DE_CHOIX | (catalogue.COOKIES_ACCES if acces == ACCES_MOT_DE_PASSE else frozenset())


def _phase_apres(observation, boutique):
    """Cookies reposés après l'effacement : ceux que le protocole garde n'en sont pas."""
    gardes = cookies_gardes(observation.acces)
    reposes = [c for c in observation.cookies if c["name"] not in gardes]
    trouvailles, shopify, autres = _classer_cookies(reposes, boutique)
    return _phase(trouvailles, _urls_par_hote(observation.requetes), shopify, autres)


def _impossible(raison):
    return {"statut": "impossible", "raison": raison, "trouvailles": [], "hotes_contactes": []}


def _compter(phase):
    """Traceurs distincts nommés par le catalogue, et trouvailles à identifier. None si la phase n'a pas été faite."""
    if phase["statut"] != "fait":
        return None
    noms = [t["traceur"] for t in phase["trouvailles"] if t["categorie"] == "tiers"]
    return {"traceurs_reconnus": len(set(noms) - {INCONNU}), "tiers_a_identifier": noms.count(INCONNU)}


def _bandeau(statut, demande, bandeau=None, raison=None):
    donnees = {"statut": statut}
    if raison is not None:
        donnees["raison"] = raison
    donnees["detecte"] = bandeau.detecte if bandeau else None
    donnees["type"] = bandeau.type if bandeau else None
    donnees["refus_premier_niveau"] = bandeau.refus_premier_niveau if bandeau else None
    donnees["demande_par_shopify"] = demande
    return donnees


def _cadre(url, pays, date, acces, plateforme, region, bandeau, constats, avant, apres, erreurs):
    return {
        "url": url,
        "pays": pays,
        "date": date,
        "acces": acces,
        "plateforme": plateforme,
        "region_mesuree": region,
        "bandeau": bandeau,
        "constats": constats,
        "phases": {"avant_consentement": avant, "apres_refus": apres},
        "pixels": {"statut": "sans_objet", "raison": "prévu en V3.2", "liste": []},
        "resume": {"avant_consentement": _compter(avant), "apres_refus": _compter(apres)},
        "erreurs": erreurs,
        "code_sortie": code_sortie(avant["trouvailles"] + apres["trouvailles"], erreurs, constats),
    }


def echec_scan(url, pays, date, message):
    """Scan d'une analyse impossible : aucune trouvaille inventée, code 2."""
    avant = {"statut": "echec", "trouvailles": [], "hotes_contactes": [], "cookies_shopify": [],
             "cookies_autres": []}
    return _cadre(url, pays, date, None, "", "", _bandeau("impossible", None, raison=message), [], avant,
                  _impossible(message), [message])


def construire_scan(url, pays, date, observation):
    message = verifier_acces(observation)
    if message:
        return echec_scan(url, pays, date, message)
    boutique = _domaines(url, observation)
    avant = _phase_avant(observation, boutique)
    region, demande, bandeau = observation.region or "", observation.demande_par_shopify, observation.bandeau
    constats, erreurs = [], []
    ecart = ecart_region(pays, region)
    if ecart:
        erreurs.append(ecart)
        releve, apres = _bandeau("impossible", demande, raison=ecart), _impossible(ecart)
    else:
        releve = _bandeau("fait", demande, bandeau)
        if not bandeau.detecte:
            apres = _impossible(SANS_BANDEAU)
            if demande is False and any(t["categorie"] == "tiers" for t in avant["trouvailles"]):
                constats.append(dict(CONSTAT_SANS_BANDEAU_PAYS))
        elif not bandeau.refus_premier_niveau:
            apres = _impossible(SANS_REFUS)
            constats.append(dict(CONSTAT_SANS_REFUS))
        elif observation.apres is None:
            erreurs.append(observation.echec_refus)
            apres = _impossible(observation.echec_refus)
        else:
            apres = _phase_apres(observation.apres, boutique)
    return _cadre(url, pays, date, observation.acces, "shopify" if observation.shopify else "inconnue", region, releve,
                  constats, avant, apres, erreurs)
