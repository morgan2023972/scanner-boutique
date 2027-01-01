"""Classement d'une observation en scan.json (V3.1d) : fonctions pures, sans navigateur.

Phase `avant_consentement` : chaque hôte tiers contacté et chaque cookie posé donne une trouvaille, classée par
catalogue. Phase `apres_refus` : seuls les cookies reposés après « refuser, effacer, recharger » sont des trouvailles, les
hôtes contactés sont listés pour information. Phases `apres_acceptation` et `apres_retrait` (V3.1g), présentes si la visite les
a tentées : la première est un inventaire, sans code 1 ; la seconde se juge comme `apres_refus`. `pixels` est « sans_objet » (V3.2).
Une phase réunit les quatre pages ; `pages` dit, pour un hôte, où il a été contacté et, pour un cookie, où il est apparu.
Tri : trouvailles par (type, hôte ou nom, domaine), cookies par (nom, domaine), hôtes triés, pages dans l'ordre de la
visite : sortie déterministe.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from scanner_boutique import catalogue
from scanner_boutique.bandeau import Bandeau
from scanner_boutique.pages import ACCUEIL, AJOUT, COLLECTION, LIBELLES, PANIER, PRODUIT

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
# Pages sans objet : une boutique sans collection ni produit n'est pas en faute, ces constats ne donnent pas le code 1.
CONSTATS_SANS_PAGE = {
    COLLECTION: {"code": "aucune_collection", "texte": "aucune collection trouvée"},
    PRODUIT: {"code": "aucun_produit", "texte": "aucune fiche produit trouvée"}}
# Une page autre que l'accueil qui ne se charge pas : dite, sans donner le code 1 non plus.
PAGE_NON_VISITEE = "page_non_visitee"
# Un ajout au panier impossible ou en échec : dit, avec sa raison, sans code 1. Sans fiche produit, un autre constat le dit déjà.
AJOUT_NON_FAIT = "ajout_non_fait"
SANS_FICHE, FICHE_NON_VISITEE = "aucune fiche produit", "fiche produit non visitée"
# Le lien peut exister sous un nom inconnu du scanner : à vérifier, sans code 1.
SANS_MOYEN = "aucun moyen de changer d'avis trouvé"
CONSTAT_SANS_MOYEN = {"code": "aucun_moyen_changer_avis", "texte": SANS_MOYEN + " (à vérifier)"}
SANS_CODE_1 = {c["code"] for c in CONSTATS_SANS_PAGE.values()} | {PAGE_NON_VISITEE, AJOUT_NON_FAIT, CONSTAT_SANS_MOYEN["code"]}

FAIT, SANS_OBJET, ECHEC = "fait", "sans_objet", "echec"
NON_VISITEE = "non visitée"
APRES_LE_REFUS = "après le refus : "
SCENARIOS = {"acceptation": "apres_acceptation", "retrait": "apres_retrait"}  # attribut de l'Observation -> phase
APRES_LE_CHOIX = {"acceptation": "après l'acceptation : ", "retrait": "après le retrait : "}


@dataclass
class Page:
    """Une page de la visite. `avant` et `apres` : ses observations (celles de l'accueil sont dans l'Observation elle-même)."""
    role: str
    adresse: str | None = None
    statut: str = FAIT
    raison: str = ""
    hors_enregistrement: bool = False  # rejeu : le HAR s'arrête avant cette page, la visite est donc incomplète
    avant: Observation | None = None
    apres: Observation | None = None

    def echouer(self, raison):
        self.statut, self.raison = ECHEC, raison


@dataclass
class Scenario:
    """« Accepter » ou « changer d'avis ». `raison` dit pourquoi il est impossible (vide : il a été fait)."""
    raison: str = ""
    vues: list = field(default_factory=list)  # [(rôle, Observation)]
    pages_non_vues: list = field(default_factory=list)  # [(rôle, raison)]
    clics: int = 0
    cookies_restants: list = field(default_factory=list)  # cookies présents juste après le retrait, avant l'effacement
    sans_moyen: bool = False  # rien ne permet de changer d'avis
    hors_enregistrement: bool = False  # rejeu : le HAR s'arrête pendant ce scénario


@dataclass
class Observation:
    """Ce que le navigateur a relevé : réponse du document, requêtes du contexte, cookies, région Shopify, bandeau.

    `apres` est l'observation faite après « refuser, effacer, recharger » ; `echec_refus` dit pourquoi elle manque alors
    qu'un refus était visible. `acces` dit comment la boutique a été ouverte. `liens` : adresses des liens, dans l'ordre.
    `acceptation` et `retrait` : les scénarios de la V3.1g, None si la visite ne les comprend pas.
    Sur l'accueil, `pages` décrit toute la visite (vide : l'accueil seul) et `page_du_bandeau` dit où le bandeau est apparu.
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
    acceptation: Scenario | None = None
    retrait: Scenario | None = None
    acces: str = ACCES_PUBLIC
    liens: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    page_du_bandeau: str = ACCUEIL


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
    """2 analyse impossible ou incomplète (prime sur 1) ; 1 au moins une trouvaille « tiers » ou un constat ; 0 sinon.

    Une page sans objet ou non visitée est un constat pour information : il ne donne pas le code 1.
    """
    if erreurs:
        return 2
    return 1 if any(c["code"] not in SANS_CODE_1 for c in constats) or any(t["categorie"] == "tiers" for t in trouvailles) else 0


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


def _urls_par_hote(vues):
    """{hôte: (adresses, rôles des pages)} pour toutes les pages d'une phase ; `vues` : [(rôle, Observation)]."""
    par_hote = {}
    for role, observation in vues:
        for requete in observation.requetes:
            hote = _hote(requete)
            if hote and urlsplit(requete).scheme in ("http", "https"):
                urls, roles = par_hote.setdefault(hote, ([], []))
                urls.append(_url_sans_requete(requete))
                if role not in roles:
                    roles.append(role)
    return par_hote


def _cookies_apparus(vues, gardes=frozenset()):
    """{(nom, domaine): rôle de la première page où le cookie est présent} : il le reste sur les pages suivantes."""
    apparus = {}
    for role, observation in vues:
        for c in observation.cookies:
            if c["name"] not in gardes:
                apparus.setdefault((c["name"], c["domain"]), role)
    return apparus


def _trouvailles_requetes(par_hote, boutique):
    trouvailles = []
    for hote, (urls, roles) in par_hote.items():
        if _de_la_boutique(hote, boutique) or catalogue.est_hote_shopify(hote):
            continue
        if (nom := catalogue.cmp_pour_hote(hote)):
            traceur, categorie = nom, "cmp"
        elif (nom := catalogue.cdn_pour_hote(hote)):
            traceur, categorie = nom, "bibliotheque_cdn"
        else:
            traceur, categorie = catalogue.traceur_pour_hote(hote) or INCONNU, "tiers"
        trouvailles.append({"type": "requete", "hote": hote, "url": min(urls), "traceur": traceur,
                            "categorie": categorie, "pages": roles})
    return trouvailles


def _classer_cookies(cookies, boutique):
    """(trouvailles, cookies propres à Shopify, autres cookies de la boutique)."""
    trouvailles, shopify, autres = [], [], []
    for (nom, domaine), role in cookies.items():
        if catalogue.est_cookie_shopify(nom):
            shopify.append({"nom": nom, "domaine": domaine})
            continue
        if (cmp_ := catalogue.cmp_pour_cookie(nom)):
            traceur, categorie = cmp_, "cmp"
        elif (connu := catalogue.traceur_pour_cookie(nom, domaine)):
            traceur, categorie = connu, "tiers"
        elif _de_la_boutique(domaine.lstrip(".").lower(), boutique):
            autres.append({"nom": nom, "domaine": domaine})
            continue
        else:
            traceur, categorie = INCONNU, "tiers"
        trouvailles.append({"type": "cookie", "nom": nom, "domaine": domaine, "traceur": traceur,
                            "categorie": categorie, "pages": [role]})
    return trouvailles, shopify, autres


def _phase(trouvailles, par_hote, shopify, autres):
    return {
        "statut": "fait",
        "trouvailles": sorted(trouvailles, key=lambda t: (t["type"], t.get("hote") or t["nom"], t.get("domaine", ""))),
        "hotes_contactes": sorted(par_hote),
        "cookies_shopify": sorted(shopify, key=lambda c: (c["nom"], c["domaine"])),
        "cookies_autres": sorted(autres, key=lambda c: (c["nom"], c["domaine"])),
    }


def _phase_avant(vues, boutique):
    par_hote = _urls_par_hote(vues)
    trouvailles, shopify, autres = _classer_cookies(_cookies_apparus(vues), boutique)
    return _phase(_trouvailles_requetes(par_hote, boutique) + trouvailles, par_hote, shopify, autres)


def cookies_gardes(acces):
    """Noms gardés par l'effacement : le choix du visiteur, et l'accès si la boutique a été ouverte par mot de passe."""
    return catalogue.COOKIES_DE_CHOIX | (catalogue.COOKIES_ACCES if acces == ACCES_MOT_DE_PASSE else frozenset())


def _phase_apres(vues, boutique):
    """Cookies reposés après l'effacement : ceux que le protocole garde n'en sont pas."""
    reposes = _cookies_apparus(vues, cookies_gardes(vues[0][1].acces))
    trouvailles, shopify, autres = _classer_cookies(reposes, boutique)
    return _phase(trouvailles, _urls_par_hote(vues), shopify, autres)


def _phase_scenario(nom, scenario, boutique):
    """Phase d'un nouveau scénario : l'acceptation se relève comme l'arrivée, le retrait comme le refus."""
    if scenario.raison:
        return _impossible(scenario.raison)
    phase = (_phase_avant if nom == "acceptation" else _phase_apres)(scenario.vues, boutique)
    phase["clics"] = scenario.clics
    phase["pages_non_vues"] = [{"role": role, "raison": raison} for role, raison in scenario.pages_non_vues]
    if nom == "retrait":
        restants, _, _ = _classer_cookies({(c["name"], c["domain"]): ACCUEIL for c in scenario.cookies_restants}, boutique)
        phase["cookies_restants"] = sorted(
            ({cle: t[cle] for cle in ("nom", "domaine", "traceur")} for t in restants if t["categorie"] == "tiers"),
            key=lambda c: (c["nom"], c["domaine"]))
    return phase


def _impossible(raison):
    return {"statut": "impossible", "raison": raison, "trouvailles": [], "hotes_contactes": []}


def _compter(phase):
    """Traceurs distincts nommés par le catalogue, et trouvailles à identifier. None si la phase n'a pas été faite."""
    if phase["statut"] != "fait":
        return None
    noms = [t["traceur"] for t in phase["trouvailles"] if t["categorie"] == "tiers"]
    return {"traceurs_reconnus": len(set(noms) - {INCONNU}), "tiers_a_identifier": noms.count(INCONNU)}


def _compter_par_page(pages, vues):
    """Le même compte, page par page. `vues` : rôles observés dans chaque phase ; None pour une page qui ne l'a pas été."""
    def compter(phase, roles, role):
        if role not in roles:
            return None
        return _compter({**phase, "trouvailles": [t for t in phase["trouvailles"] if role in t["pages"]]})

    return {page.role: {nom: compter(phase, roles, page.role) for nom, (phase, roles) in vues.items()} for page in pages}


def _bandeau(statut, demande, bandeau=None, raison=None, page=None):
    donnees = {"statut": statut}
    if raison is not None:
        donnees["raison"] = raison
    donnees["detecte"] = bandeau.detecte if bandeau else None
    donnees["type"] = bandeau.type if bandeau else None
    donnees["refus_premier_niveau"] = bandeau.refus_premier_niveau if bandeau else None
    donnees["demande_par_shopify"] = demande
    donnees["page"] = page if bandeau and bandeau.detecte else None
    return donnees


def _page_visitee(page, pages, vues):
    """Le panier d'une visite avec ajout dit, pour chaque phase observée, si un article y avait été mis."""
    donnees = {"role": page.role, "adresse": page.adresse, "statut": page.statut}
    if page.raison:
        donnees["raison"] = page.raison
    if page.role == PANIER and any(p.role == AJOUT for p in pages):
        donnees["rempli"] = {nom: (AJOUT in roles) if roles else None
                             for nom, roles in ((nom, vues.get(nom, (None, ()))[1]) for nom in
                                                ("avant_consentement", "apres_refus"))}
    return donnees


def _cadre(url, pays, date, acces, plateforme, region, bandeau, constats, avant, apres, erreurs, pages=(), vues=None,
           scenarios=None):
    scenarios = scenarios or {}
    fautes = scenarios.get("apres_retrait", {"trouvailles": []})["trouvailles"]
    return {
        "url": url,
        "pays": pays,
        "date": date,
        "acces": acces,
        "plateforme": plateforme,
        "region_mesuree": region,
        "pages_visitees": [_page_visitee(p, pages, vues or {}) for p in pages],
        "bandeau": bandeau,
        "constats": constats,
        "phases": {"avant_consentement": avant, "apres_refus": apres, **scenarios},
        "pixels": {"statut": "sans_objet", "raison": "prévu en V3.2", "liste": []},
        "resume": {"avant_consentement": _compter(avant), "apres_refus": _compter(apres),
                   **{nom: _compter(phase) for nom, phase in scenarios.items()},
                   "par_page": _compter_par_page(pages, vues or {})},
        "erreurs": erreurs,
        "code_sortie": code_sortie(avant["trouvailles"] + apres["trouvailles"] + fautes, erreurs, constats),
    }


def echec_scan(url, pays, date, message):
    """Scan d'une analyse impossible : aucune page n'a pu être observée, aucune trouvaille inventée, code 2."""
    avant = {"statut": "echec", "trouvailles": [], "hotes_contactes": [], "cookies_shopify": [],
             "cookies_autres": []}
    return _cadre(url, pays, date, None, "", "", _bandeau("impossible", None, raison=message), [], avant,
                  _impossible(message), [message])


def construire_scan(url, pays, date, observation):
    message = verifier_acces(observation)
    if message:
        return echec_scan(url, pays, date, message)
    boutique = _domaines(url, observation)
    pages = observation.pages or [Page(ACCUEIL, url)]
    vues_avant = [(ACCUEIL, observation)] + [(p.role, p.avant) for p in pages if p.avant]
    vues_apres = []
    avant = _phase_avant(vues_avant, boutique)
    region, demande, bandeau = observation.region or "", observation.demande_par_shopify, observation.bandeau
    constats = [dict(CONSTATS_SANS_PAGE[p.role]) for p in pages
                if p.statut == SANS_OBJET and p.role != AJOUT]
    erreurs = []
    ecart = ecart_region(pays, region)
    if ecart:
        erreurs.append(ecart)
        releve, apres = _bandeau("impossible", demande, raison=ecart), _impossible(ecart)
    else:
        releve = _bandeau("fait", demande, bandeau, page=observation.page_du_bandeau)
        incomplete = _visite_incomplete(pages)
        constats += [_constat_non_visitee(p) for p in pages if p.statut == ECHEC and p.role != AJOUT and not incomplete]
        constats += [{"code": AJOUT_NON_FAIT, "texte": f"{LIBELLES[AJOUT]} non fait : {p.raison}"} for p in pages
                     if p.role == AJOUT and p.statut != FAIT and p.raison not in (SANS_FICHE, FICHE_NON_VISITEE)
                     and not incomplete]
        if observation.apres is not None:
            vues_apres = [(ACCUEIL, observation.apres)] + [(p.role, p.apres) for p in pages if p.apres]
            apres = _phase_apres(vues_apres, boutique)
        elif observation.echec_refus or incomplete:
            apres = _impossible(observation.echec_refus or incomplete)
        elif not bandeau.detecte:
            apres = _impossible(SANS_BANDEAU)
        elif not bandeau.refus_premier_niveau:
            apres = _impossible(SANS_REFUS)
        if observation.echec_refus or incomplete:
            erreurs.append(observation.echec_refus or incomplete)
        if bandeau.detecte and not bandeau.refus_premier_niveau:
            constats.append(dict(CONSTAT_SANS_REFUS))
        # Page en échec : le bandeau est peut-être sur cette page, qui n'a pas été vue.
        elif not bandeau.detecte and all(p.statut != ECHEC or p.role == AJOUT for p in pages) and demande is False \
                and any(t["categorie"] == "tiers" for t in avant["trouvailles"]):
            constats.append(dict(CONSTAT_SANS_BANDEAU_PAYS))
    vues = {"avant_consentement": (avant, dict(vues_avant)), "apres_refus": (apres, dict(vues_apres))}
    scenarios = {}
    for nom, cle in SCENARIOS.items():
        scenario = getattr(observation, nom)
        if scenario is None:
            continue
        scenarios[cle] = _phase_scenario(nom, scenario, boutique)
        vues[cle] = scenarios[cle], {} if scenario.raison else dict(scenario.vues)
        if scenario.hors_enregistrement and not erreurs:
            erreurs.append(f"visite incomplète : {APRES_LE_CHOIX[nom]}{scenario.raison}")
        if scenario.sans_moyen:
            constats.append(dict(CONSTAT_SANS_MOYEN))
    return _cadre(url, pays, date, observation.acces, "shopify" if observation.shopify else "inconnue", region, releve,
                  constats, avant, apres, erreurs, pages, vues, scenarios)


def raison_sans_choix(observation, pays):
    """Pourquoi aucun choix ne peut être fait sur le bandeau (région, enregistrement arrêté, pas de bandeau), ou «  »."""
    return (ecart_region(pays, observation.region) or _visite_incomplete(observation.pages)
            or ("" if observation.bandeau.detecte else SANS_BANDEAU))


def _constat_non_visitee(page):
    accord = "non visité" if page.role == PANIER else NON_VISITEE
    return {"code": PAGE_NON_VISITEE, "texte": f"{LIBELLES[page.role]} {accord} : {page.raison}"}


def _visite_incomplete(pages):
    """Message de la page où l'enregistrement rejoué s'arrête, ou None."""
    page = next((p for p in pages if p.hors_enregistrement), None)
    return page and f"visite incomplète : {LIBELLES[page.role]} : {page.raison}"
