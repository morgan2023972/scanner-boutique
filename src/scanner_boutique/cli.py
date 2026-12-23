"""scanner-boutique <url> [--json] [--pays P] [--date D] [--rapport DOSSIER --client C --boutique B]

Visite la boutique dans Chromium et relève, avant tout consentement, ce qui part vers des tiers.
Codes : 0 rien à signaler ; 1 au moins une trouvaille « tiers » ; 2 analyse impossible ou incomplète (prime sur 1).
Sortie : texte lisible par défaut, scan.json avec --json. UTF-8, fins de ligne LF, sur les octets des flux.
"""
import argparse
import json
import sys
from datetime import datetime
from urllib.parse import urlsplit

from scanner_boutique import classement, navigateur, rapport

DELAI_DOCUMENT = 45.0  # secondes pour obtenir domcontentloaded
DUREE_OBSERVATION = 30.0  # secondes d'observation après domcontentloaded


def parser():
    ap = argparse.ArgumentParser(prog="scanner-boutique", description=__doc__.splitlines()[0])
    ap.add_argument("url", help="adresse http(s) de la boutique")
    ap.add_argument("--json", action="store_true", help="écrit scan.json sur la sortie standard")
    ap.add_argument("--pays", default="", help="pays déclaré (vide par défaut)")
    ap.add_argument("--date", help="date du scan, ISO 8601 (défaut : maintenant) ; fixée par les tests")
    ap.add_argument("--rapport", metavar="DOSSIER", help="dossier de rapport rapport-v1 (créé ou complété)")
    ap.add_argument("--client", help="client du rapport (obligatoire pour un dossier neuf)")
    ap.add_argument("--boutique", help="boutique du rapport (obligatoire pour un dossier neuf)")
    ap.add_argument("--delai", type=float, default=DELAI_DOCUMENT, help="secondes avant « délai dépassé » (45)")
    ap.add_argument("--observation", type=float, default=DUREE_OBSERVATION,
                    help="secondes d'observation après domcontentloaded (30)")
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


def rendre_texte(scan):
    avant = scan["phases"]["avant_consentement"]
    lignes = []
    for t in avant["trouvailles"]:
        if t["type"] == "cookie":
            lignes.append(f"[avant_consentement] cookie {t['nom']} ({t['domaine']}) : {t['traceur']} ({t['categorie']})")
        else:
            lignes.append(f"[avant_consentement] requete {t['hote']} : {t['traceur']} ({t['categorie']})")
    for c in avant["cookies_autres"]:
        lignes.append(f"[avant_consentement] cookie {c['nom']} ({c['domaine']}) : autre cookie de la boutique (non classé)")
    lignes.append(f"[apres_refus] sans objet : {scan['phases']['apres_refus']['raison']}")
    nombre = {c: sum(1 for t in avant["trouvailles"] if t["categorie"] == c) for c in ("tiers", "cmp", "bibliotheque_cdn")}
    lignes.append(f"résumé : {nombre['tiers']} tiers, {nombre['cmp']} cmp, {nombre['bibliotheque_cdn']} bibliotheque_cdn, "
                  f"{len(avant['cookies_shopify'])} cookie(s) Shopify, {len(avant['cookies_autres'])} cookie(s) autre(s), "
                  f"région mesurée {scan['region_mesuree'] or 'aucune'}, code {scan['code_sortie']}")
    return "\n".join(lignes) + "\n"


def _terminer(args, scan):
    """Affiche le scan (JSON, ou texte si le scan a abouti) ; en échec, le message va aussi sur la sortie d'erreur."""
    if args.json:
        _ecrire(sys.stdout, json.dumps(scan, ensure_ascii=False, indent=2) + "\n")
    elif scan["code_sortie"] != 2:
        _ecrire(sys.stdout, rendre_texte(scan))
    if scan["code_sortie"] == 2:
        _erreur(scan["erreurs"][0])
    return scan["code_sortie"]


def main(argv=None, preparer_contexte=None):
    try:
        args = parser().parse_args(argv)
    except SystemExit as sortie:
        return sortie.code if isinstance(sortie.code, int) else 2
    date = args.date or datetime.now().replace(microsecond=0).isoformat()
    if not url_valide(args.url):
        return _terminer(args, classement.echec_scan(args.url, args.pays, date, "URL invalide"))
    existant = None
    if args.rapport:
        try:
            existant = rapport.preparer(args.rapport, args.client, args.boutique)
        except rapport.ErreurRapport as e:
            return _erreur(str(e))
    try:
        observation = navigateur.observer(args.url, args.delai, args.observation, preparer_contexte)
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
