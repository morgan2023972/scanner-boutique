"""scanner-boutique <url> [--json] [--pays P] [--date D] [--rapport DOSSIER --client C --boutique B]
                      [--sans-ajout] [--sans-acceptation] [--boutique-protegee] [--enregistrer F.har | --rejouer F.har]
scanner-boutique video <donnees.json> <sortie.mp4> [--voix DOSSIER]    (voir video/commande.py)

Visite la boutique dans Chromium (accueil, une collection, une fiche produit, ajout au panier, panier) et relève ce qui part vers
des tiers avant tout consentement, après un refus, après une acceptation, puis après un changement d'avis.
Codes : 0 rien à signaler ; 1 au moins une trouvaille « tiers » ou un constat ; 2 analyse impossible ou incomplète
(prime sur 1).
Sortie : texte lisible par défaut, scan.json avec --json. UTF-8, fins de ligne LF, sur les octets des flux.
"""
import argparse
import json
import os
import sys
from datetime import datetime
from urllib.parse import urldefrag, urlsplit

from scanner_boutique import classement, navigateur, rapport, rejeu
from scanner_boutique.pages import COLLECTION, LIBELLES, PRODUIT, refus_adresse

DELAI_DOCUMENT = 45.0  # secondes pour obtenir domcontentloaded
DUREE_OBSERVATION = 30.0  # secondes d'observation après domcontentloaded (accueil et fiche produit)
ATTENTE_BANDEAU = 5.0  # secondes de recherche du bandeau après l'observation
# Boutique de développement de l'utilisateur : son mot de passe n'est jamais un argument (historique du terminal).
VARIABLE_MOT_DE_PASSE = "SCANNER_MOT_DE_PASSE"
VARIABLE_BOUTIQUE = "SCANNER_BOUTIQUE_DEV"


def parser():
    ap = argparse.ArgumentParser(prog="scanner-boutique", description=__doc__.splitlines()[0])
    ap.add_argument("url", nargs="?", help="adresse http(s) de la boutique (facultative avec --rejouer)")
    ap.add_argument("--json", action="store_true", help="écrit scan.json sur la sortie standard")
    ap.add_argument("--pays", default="", help="pays déclaré (vide par défaut)")
    ap.add_argument("--date", help="date du scan, ISO 8601 (défaut : maintenant) ; fixée par les tests")
    ap.add_argument("--rapport", metavar="DOSSIER", help="dossier de rapport rapport-v1 (créé ou complété)")
    ap.add_argument("--client", help="client du rapport (obligatoire pour un dossier neuf)")
    ap.add_argument("--boutique", help="boutique du rapport (obligatoire pour un dossier neuf)")
    ap.add_argument("--delai", type=float, default=DELAI_DOCUMENT, help="secondes avant « délai dépassé » (45)")
    ap.add_argument("--observation", type=float, default=DUREE_OBSERVATION,
                    help="secondes d'observation de l'accueil et de la fiche produit, après domcontentloaded (30)")
    ap.add_argument("--observation-courte", type=float,
                    help="secondes d'observation de la collection, de l'ajout et du panier (défaut : moitié de --observation, soit 15)")
    ap.add_argument("--page-collection", metavar="URL", help="collection à visiter (défaut : premier lien trouvé)")
    ap.add_argument("--page-produit", metavar="URL", help="fiche produit à visiter (défaut : premier lien trouvé)")
    ap.add_argument("--sans-ajout", action="store_true",
                    help="n'ajoute rien au panier : il est vu vide (sans effet avec --rejouer, la visite en décide)")
    ap.add_argument("--sans-acceptation", action="store_true",
                    help="s'arrête après le refus : ni « accepter » ni « changer d'avis » (sans effet avec --rejouer)")
    ap.add_argument("--attente-bandeau", type=float, default=ATTENTE_BANDEAU,
                    help="secondes de recherche du bandeau après l'observation (5)")
    ap.add_argument("--boutique-protegee", action="store_true",
                    help=f"ouvre SA boutique de développement : hôte dans {VARIABLE_BOUTIQUE}, mot de passe dans "
                         f"{VARIABLE_MOT_DE_PASSE} (jamais la boutique d'un client)")
    har = ap.add_mutually_exclusive_group()
    har.add_argument("--enregistrer", metavar="FICHIER.har", help="enregistre la visite complète (jamais écrasé)")
    har.add_argument("--rejouer", metavar="FICHIER.har", help="rejoue hors ligne une visite enregistrée")
    ap.add_argument("--diagnostic-rejeu", action="store_true",
                    help="avec --rejouer : compteurs du rejeu sur la sortie d'erreur, sans adresse ni contenu")
    return ap


def _ecrire(flux, texte):
    """Écrit en UTF-8 avec LF sur les octets du flux, quelle que soit la plateforme."""
    flux.flush()
    tampon = getattr(flux, "buffer", None)
    if tampon is None:
        flux.write(texte)
    else:
        tampon.write(texte.encode("utf-8"))
        tampon.flush()


def _erreur(message):
    _ecrire(sys.stderr, f"erreur : {message}\n")
    return 2


def _avertir(message):
    _ecrire(sys.stderr, f"attention : {message}\n")


def _diagnostic(compteurs):
    _ecrire(sys.stderr, "diagnostic du rejeu : " + json.dumps(compteurs, ensure_ascii=False) + "\n")


def url_valide(url):
    try:
        morceaux = urlsplit(url)
        return morceaux.scheme in ("http", "https") and bool(morceaux.hostname)
    except ValueError:
        return False


def pages_imposees(args):
    """({rôle: adresse}, None), ou (None, message) si une adresse est invalide ou d'un autre domaine."""
    imposees = {}
    for role, option, adresse in ((COLLECTION, "--page-collection", args.page_collection),
                                  (PRODUIT, "--page-produit", args.page_produit)):
        if adresse is None:
            continue
        if (raison := refus_adresse(args.url, adresse)):
            return None, f"{option} : {raison}"
        imposees[role] = urldefrag(adresse).url
    return imposees, None


def mot_de_passe_pour(url):
    """(mot de passe, None), ou (None, message) : il ne sert qu'à l'hôte exact de SCANNER_BOUTIQUE_DEV."""
    hote, mot_de_passe = os.environ.get(VARIABLE_BOUTIQUE, "").strip().lower(), os.environ.get(VARIABLE_MOT_DE_PASSE, "")
    if not hote:
        return None, f"boutique de développement absente : définir la variable {VARIABLE_BOUTIQUE}"
    if urlsplit(url).hostname != hote:
        return None, f"mot de passe non utilisé : l'adresse n'est pas celle de {VARIABLE_BOUTIQUE}"
    if not mot_de_passe:
        return None, f"mot de passe absent : définir la variable {VARIABLE_MOT_DE_PASSE}"
    return mot_de_passe, None


def _oui_non(valeur):
    return "inconnu" if valeur is None else "oui" if valeur else "non"


def _lignes_bandeau(bandeau):
    if bandeau["statut"] != "fait":
        texte = f"impossible : {bandeau['raison']}"
    elif not bandeau["detecte"]:
        texte = "aucun bandeau détecté"
    else:
        texte = (f"{bandeau['type']}, refus au premier niveau : {_oui_non(bandeau['refus_premier_niveau'])}, "
                 f"page : {LIBELLES[bandeau['page']]}")
    return [f"[bandeau] {texte} (demandé par Shopify : {_oui_non(bandeau['demande_par_shopify'])})"]


def _lignes_phase(nom, phase):
    if phase["statut"] != "fait":
        return [f"[{nom}] {phase['statut']} : {phase['raison']}"]
    lignes = []
    for t in phase["trouvailles"]:
        objet = f"cookie {t['nom']} ({t['domaine']})" if t["type"] == "cookie" else f"requete {t['hote']}"
        lignes.append(f"[{nom}] {objet} : {t['traceur']} ({t['categorie']}) "
                      f"[{', '.join(LIBELLES[page] for page in t['pages'])}]")
    for c in phase["cookies_autres"]:
        lignes.append(f"[{nom}] cookie {c['nom']} ({c['domaine']}) : autre cookie de la boutique (non classé)")
    return lignes


def _lignes_scenario(nom, phase):
    """Lignes de « accepter » ou de « changer d'avis »."""
    lignes = _lignes_phase(nom, phase)
    if phase["statut"] != "fait":
        return lignes
    lignes += [f"[{nom}] {LIBELLES[p['role']]} : non vue, {p['raison']}" for p in phase["pages_non_vues"]]
    if nom == "apres_acceptation":
        return [*lignes, f"[{nom}] fait en {phase['clics']} clic(s), pour information : ces outils attendaient l'accord"]
    lignes += [f"[{nom}] encore présent juste après le retrait, pour information : cookie {c['nom']} ({c['domaine']}) : "
               f"{c['traceur']}" for c in phase["cookies_restants"]]
    reposes = sum(1 for t in phase["trouvailles"] if t["categorie"] == "tiers")
    return [*lignes, f"[{nom}] fait en {phase['clics']} clic(s) : {reposes} cookie(s) tiers reposé(s), "
                     f"{len(phase['hotes_contactes'])} hôte(s) contacté(s) pour information"]


def _ligne_page(page, comptes):
    """Une ligne par page : statut, puis traceurs reconnus et tiers à identifier dans chaque phase observée."""
    texte = {"sans_objet": "sans objet", "echec": "échec"}.get(page["statut"], page["statut"])
    texte += f", {page['raison']}" if "raison" in page else ""
    if "rempli" in page and page["statut"] == "fait":
        texte += ", rempli" if page["rempli"]["avant_consentement"] else ", vide"
    for nom, phase in (("avant consentement", "avant_consentement"), ("après refus", "apres_refus"),
                       ("après acceptation", "apres_acceptation"), ("après retrait", "apres_retrait")):
        if (compte := comptes.get(phase)) is not None:
            texte += f", {nom} : {compte['traceurs_reconnus']} traceur(s) et {compte['tiers_a_identifier']} tiers à identifier"
    return f"[page] {LIBELLES[page['role']]} {page['adresse'] or 'sans adresse'} : {texte}"


def rendre_texte(scan):
    avant, apres = scan["phases"]["avant_consentement"], scan["phases"]["apres_refus"]
    lignes = ["[acces] boutique protégée, ouverte avec son mot de passe : elle n'est pas en ligne"] \
        if scan["acces"] == classement.ACCES_MOT_DE_PASSE else []
    lignes += _lignes_phase("avant_consentement", avant) + _lignes_bandeau(scan["bandeau"])
    lignes += [f"[constat] {c['texte']}" for c in scan["constats"]]
    lignes += _lignes_phase("apres_refus", apres)
    if apres["statut"] == "fait":
        reposes = sum(1 for t in apres["trouvailles"] if t["categorie"] == "tiers")
        lignes.append(f"[apres_refus] fait : {reposes} cookie(s) tiers reposé(s), "
                      f"{len(apres['hotes_contactes'])} hôte(s) contacté(s) pour information")
    for nom in classement.SCENARIOS.values():
        if nom in scan["phases"]:
            lignes += _lignes_scenario(nom, scan["phases"][nom])
    lignes += [_ligne_page(page, scan["resume"]["par_page"][page["role"]]) for page in scan["pages_visitees"]]
    compte = scan["resume"]["avant_consentement"]
    cmp_ = len({t["traceur"] for t in avant["trouvailles"] if t["categorie"] == "cmp"})
    cdn = sum(1 for t in avant["trouvailles"] if t["categorie"] == "bibliotheque_cdn")
    lignes.append(f"résumé : {compte['traceurs_reconnus']} traceur(s) reconnu(s), {compte['tiers_a_identifier']} tiers à "
                  f"identifier, {cmp_} cmp, {cdn} bibliotheque_cdn, "
                  f"{len(avant['cookies_shopify'])} cookie(s) Shopify, {len(avant['cookies_autres'])} cookie(s) autre(s), "
                  f"région mesurée {scan['region_mesuree'] or 'aucune'}, code {scan['code_sortie']}")
    return "\n".join(lignes) + "\n"


def _terminer(args, scan):
    """Affiche le scan (JSON, ou texte si la phase avant consentement a abouti) ; un code 2 va aussi sur stderr."""
    if args.json:
        _ecrire(sys.stdout, json.dumps(scan, ensure_ascii=False, indent=2) + "\n")
    elif scan["phases"]["avant_consentement"]["statut"] == "fait":
        _ecrire(sys.stdout, rendre_texte(scan))
    if scan["code_sortie"] == 2:
        _erreur(scan["erreurs"][0])
    return scan["code_sortie"]


def main(argv=None, preparer_contexte=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["video"]:  # vidéo du rapport client : aucune visite
        from scanner_boutique.video import commande
        return commande.executer(argv[1:], lambda texte: _ecrire(sys.stdout, texte), _avertir, _erreur)
    try:
        ap = parser()
        args = ap.parse_args(argv)
        if args.url is None and not args.rejouer:
            ap.error("l'adresse de la boutique est obligatoire (sauf avec --rejouer)")
        if args.boutique_protegee and args.rejouer:
            ap.error("--boutique-protegee ne sert pas avec --rejouer (une visite se rejoue sans mot de passe)")
        if args.diagnostic_rejeu and not args.rejouer:
            ap.error("--diagnostic-rejeu ne sert qu'avec --rejouer")
        if args.rejouer and (args.page_collection or args.page_produit):
            ap.error("--page-collection et --page-produit ne servent pas avec --rejouer (les pages sont dans la visite)")
    except SystemExit as sortie:
        return sortie.code if isinstance(sortie.code, int) else 2
    date = args.date or datetime.now().replace(microsecond=0).isoformat()
    visite = None
    try:
        if args.rejouer:
            visite = rejeu.lire(args.rejouer)
            args.url = visite.url if args.url is None else args.url
        elif args.enregistrer and url_valide(args.url):
            rejeu.verifier_destination(args.enregistrer)
    except rejeu.ErreurHar as e:
        return _terminer(args, classement.echec_scan(args.url or "", args.pays, date, str(e)))
    if not url_valide(args.url):
        return _terminer(args, classement.echec_scan(args.url, args.pays, date, "URL invalide"))
    imposees, message = pages_imposees(args)
    if message:
        return _terminer(args, classement.echec_scan(args.url, args.pays, date, message))
    mot_de_passe = None
    if args.boutique_protegee:
        mot_de_passe, message = mot_de_passe_pour(args.url)
        if message:
            return _terminer(args, classement.echec_scan(args.url, args.pays, date, message))
    existant = None
    if args.rapport:
        try:
            existant = rapport.preparer(args.rapport, args.client, args.boutique)
        except rapport.ErreurRapport as e:
            return _erreur(str(e))
    try:
        observation = navigateur.observer(args.url, args.delai, args.observation, preparer_contexte,
                                           pays=args.pays, attente_bandeau=args.attente_bandeau,
                                           enregistrer=args.enregistrer, rejouer=visite,
                                           mot_de_passe=mot_de_passe, imposees=imposees, ajouter=not args.sans_ajout,
                                           accepter=not args.sans_acceptation,
                                           observation_courte=args.observation_courte, avertir=_avertir,
                                           diagnostic=_diagnostic if args.diagnostic_rejeu else None)
    except navigateur.ErreurAcces as e:
        scan = classement.echec_scan(args.url, args.pays, date, str(e))
    else:
        scan = classement.construire_scan(args.url, args.pays, date, observation)
    if args.rapport and scan["code_sortie"] != 2:
        try:
            rapport.ecrire(args.rapport, existant, (json.dumps(scan, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                           scan, args.client, args.boutique)
        except rapport.ErreurRapport as e:
            return _erreur(str(e))
    return _terminer(args, scan)
