"""scanner-boutique <url> [--json] [--pays P] [--date D] [--rapport DOSSIER --client C --boutique B]
                      [--enregistrer F.har | --rejouer F.har]

Visite la boutique dans Chromium et relève ce qui part vers des tiers avant tout consentement, puis après un refus.
Codes : 0 rien à signaler ; 1 au moins une trouvaille « tiers » ou un constat ; 2 analyse impossible ou incomplète
(prime sur 1).
Sortie : texte lisible par défaut, scan.json avec --json. UTF-8, fins de ligne LF, sur les octets des flux.
"""
import argparse
import json
import sys
from datetime import datetime
from urllib.parse import urlsplit

from scanner_boutique import classement, navigateur, rapport, rejeu

DELAI_DOCUMENT = 45.0  # secondes pour obtenir domcontentloaded
DUREE_OBSERVATION = 30.0  # secondes d'observation après domcontentloaded
ATTENTE_BANDEAU = 5.0  # secondes de recherche du bandeau après l'observation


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
                    help="secondes d'observation après domcontentloaded (30)")
    ap.add_argument("--attente-bandeau", type=float, default=ATTENTE_BANDEAU,
                    help="secondes de recherche du bandeau après l'observation (5)")
    har = ap.add_mutually_exclusive_group()
    har.add_argument("--enregistrer", metavar="FICHIER.har", help="enregistre la visite complète (jamais écrasé)")
    har.add_argument("--rejouer", metavar="FICHIER.har", help="rejoue hors ligne une visite enregistrée")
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


def url_valide(url):
    try:
        morceaux = urlsplit(url)
        return morceaux.scheme in ("http", "https") and bool(morceaux.hostname)
    except ValueError:
        return False


def _oui_non(valeur):
    return "inconnu" if valeur is None else "oui" if valeur else "non"


def _lignes_bandeau(bandeau):
    if bandeau["statut"] != "fait":
        texte = f"impossible : {bandeau['raison']}"
    elif not bandeau["detecte"]:
        texte = "aucun bandeau détecté"
    else:
        texte = f"{bandeau['type']}, refus au premier niveau : {_oui_non(bandeau['refus_premier_niveau'])}"
    return [f"[bandeau] {texte} (demandé par Shopify : {_oui_non(bandeau['demande_par_shopify'])})"]


def _lignes_phase(nom, phase):
    if phase["statut"] != "fait":
        return [f"[{nom}] {phase['statut']} : {phase['raison']}"]
    lignes = []
    for t in phase["trouvailles"]:
        objet = f"cookie {t['nom']} ({t['domaine']})" if t["type"] == "cookie" else f"requete {t['hote']}"
        lignes.append(f"[{nom}] {objet} : {t['traceur']} ({t['categorie']})")
    for c in phase["cookies_autres"]:
        lignes.append(f"[{nom}] cookie {c['nom']} ({c['domaine']}) : autre cookie de la boutique (non classé)")
    return lignes


def rendre_texte(scan):
    avant, apres = scan["phases"]["avant_consentement"], scan["phases"]["apres_refus"]
    lignes = _lignes_phase("avant_consentement", avant) + _lignes_bandeau(scan["bandeau"])
    lignes += [f"[constat] {c['texte']}" for c in scan["constats"]]
    lignes += _lignes_phase("apres_refus", apres)
    if apres["statut"] == "fait":
        lignes.append(f"[apres_refus] fait : {sum(scan['resume']['apres_refus'].values())} cookie(s) tiers reposé(s), "
                      f"{len(apres['hotes_contactes'])} hôte(s) contacté(s) pour information")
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
    try:
        ap = parser()
        args = ap.parse_args(argv)
        if args.url is None and not args.rejouer:
            ap.error("l'adresse de la boutique est obligatoire (sauf avec --rejouer)")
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
    existant = None
    if args.rapport:
        try:
            existant = rapport.preparer(args.rapport, args.client, args.boutique)
        except rapport.ErreurRapport as e:
            return _erreur(str(e))
    try:
        observation = navigateur.observer(args.url, args.delai, args.observation, preparer_contexte,
                                           pays=args.pays, attente_bandeau=args.attente_bandeau,
                                           enregistrer=args.enregistrer, rejouer=visite)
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
