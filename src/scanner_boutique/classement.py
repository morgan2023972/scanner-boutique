"""Classement d'une observation en scan.json (V3.0) : fonctions pures, sans navigateur.

Phase `avant_consentement` : chaque hôte tiers contacté et chaque cookie posé donne une trouvaille, classée par
catalogue. Les phases `apres_refus` et `pixels` sont « sans_objet » en V3.0 (V3.1 et V3.2).
Tri : trouvailles par (type, hôte ou nom, domaine), cookies par (nom, domaine), hôtes triés : sortie déterministe.
"""
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from scanner_boutique import catalogue

REFUS = "accès refusé par la boutique"
PROTEGEE = "boutique protégée"
INCONNU = "tiers non identifié"
STATUTS_REFUS = (401, 403, 429)


@dataclass
class Observation:
    """Ce que le navigateur a relevé : réponse du document, requêtes du contexte, cookies, région Shopify."""
    statut: int | None = 200
    url_finale: str | None = None
    titre: str = ""
    requetes: list = field(default_factory=list)
    cookies: list = field(default_factory=list)  # {"name": ..., "domain": ...} (forme de Playwright)
    region: str = ""
    shopify: bool = False


def verifier_acces(observation):
    """Message d'échec d'accès (le scan s'arrête, code 2), ou None."""
    if observation.statut in STATUTS_REFUS:
        return REFUS
    if observation.statut is not None and observation.statut >= 400:
        return f"boutique injoignable (HTTP {observation.statut})"
    titre = (observation.titre or "").lower()
    if any(marqueur in titre for marqueur in catalogue.MARQUEURS_ANTIROBOT):
        return REFUS
    if observation.url_finale and urlsplit(observation.url_finale).path.rstrip("/") == "/password":
        return PROTEGEE
    return None


def code_sortie(trouvailles, erreurs):
    """2 analyse impossible ou incomplète (prime sur 1) ; 1 au moins une trouvaille « tiers » ; 0 sinon."""
    if erreurs:
        return 2
    return 1 if any(t["categorie"] == "tiers" for t in trouvailles) else 0


def _hote(url):
    try:
        return (urlsplit(url).hostname or "").lower() or None
    except ValueError:
        return None


def _sans_www(hote):
    return hote[4:] if hote and hote.startswith("www.") else hote


def _cadre(url, pays, date, plateforme, region, avant, erreurs, trouvailles):
    return {
        "url": url,
        "pays": pays,
        "date": date,
        "plateforme": plateforme,
        "region_mesuree": region,
        "bandeau": {"statut": "sans_objet", "raison": "prévu en V3.1"},
        "constats": [],
        "phases": {
            "avant_consentement": avant,
            "apres_refus": {"statut": "sans_objet", "raison": "prévu en V3.1", "trouvailles": []},
        },
        "pixels": {"statut": "sans_objet", "raison": "prévu en V3.2", "liste": []},
        "erreurs": erreurs,
        "code_sortie": code_sortie(trouvailles, erreurs),
    }


def echec_scan(url, pays, date, message):
    """Scan d'une analyse impossible : aucune trouvaille inventée, code 2."""
    avant = {"statut": "echec", "trouvailles": [], "hotes_contactes": [], "cookies_shopify": [],
             "cookies_autres": []}
    return _cadre(url, pays, date, "", "", avant, [message], [])


def _url_sans_requete(url):
    s = urlsplit(url)
    return f"{s.scheme}://{s.netloc.lower()}{s.path}"


def construire_scan(url, pays, date, observation):
    message = verifier_acces(observation)
    if message:
        return echec_scan(url, pays, date, message)
    boutique = {h for h in (_sans_www(_hote(url)), _sans_www(_hote(observation.url_finale or ""))) if h}

    def de_la_boutique(hote):
        return any(hote == b or hote.endswith("." + b) for b in boutique)

    par_hote = {}
    for requete in observation.requetes:
        s = urlsplit(requete)
        hote = _hote(requete)
        if s.scheme not in ("http", "https") or not hote:
            continue
        par_hote.setdefault(hote, []).append(_url_sans_requete(requete))
    trouvailles = []
    for hote, urls in par_hote.items():
        if de_la_boutique(hote) or catalogue.est_hote_shopify(hote):
            continue
        if (nom := catalogue.cmp_pour_hote(hote)):
            traceur, categorie = nom, "cmp"
        elif (nom := catalogue.cdn_pour_hote(hote)):
            traceur, categorie = nom, "bibliotheque_cdn"
        else:
            traceur, categorie = catalogue.traceur_pour_hote(hote) or INCONNU, "tiers"
        trouvailles.append({"type": "requete", "hote": hote, "url": min(urls), "traceur": traceur,
                            "categorie": categorie})
    cookies_shopify, cookies_autres, vus = [], [], set()
    for cookie in observation.cookies:
        nom, domaine = cookie["name"], cookie["domain"]
        if (nom, domaine) in vus:
            continue
        vus.add((nom, domaine))
        if catalogue.est_cookie_shopify(nom):
            cookies_shopify.append({"nom": nom, "domaine": domaine})
        elif (traceur := catalogue.traceur_pour_cookie(nom)):
            trouvailles.append({"type": "cookie", "nom": nom, "domaine": domaine, "traceur": traceur,
                                "categorie": "tiers"})
        elif de_la_boutique(domaine.lstrip(".").lower()):
            cookies_autres.append({"nom": nom, "domaine": domaine})
        else:
            trouvailles.append({"type": "cookie", "nom": nom, "domaine": domaine, "traceur": INCONNU,
                                "categorie": "tiers"})
    trouvailles.sort(key=lambda t: (t["type"], t.get("hote") or t["nom"], t.get("domaine", "")))
    avant = {
        "statut": "fait",
        "trouvailles": trouvailles,
        "hotes_contactes": sorted(par_hote),
        "cookies_shopify": sorted(cookies_shopify, key=lambda c: (c["nom"], c["domaine"])),
        "cookies_autres": sorted(cookies_autres, key=lambda c: (c["nom"], c["domaine"])),
    }
    return _cadre(url, pays, date, "shopify" if observation.shopify else "inconnue", observation.region or "",
                  avant, [], trouvailles)
