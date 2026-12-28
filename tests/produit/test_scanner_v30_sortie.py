"""V3.0 SF : sortie texte et JSON, codes. Les sorties comparées fixent l'encodage (PYTHONUTF8=1, UTF-8) et les fins
de ligne (LF) : `lancer` refuse toute sortie standard contenant un retour chariot."""
import json
import sys
from pathlib import Path

import pytest

from boutiques import DATE, RAPIDE, lancer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur

AVANT = "fait, avant consentement : %d traceur(s) et 0 tiers à identifier"


def lignes_page(traceurs_accueil):
    """Les quatre pages d'une boutique factice à une page, sans phase après refus."""
    adresses = [("accueil", ""), ("collection", "collections/all"), ("fiche produit", "products/neutre"), ("panier", "cart")]
    return "".join(f"[page] {page} https://exemple.test/{chemin} : {AVANT % (traceurs_accueil if chemin == '' else 0)}\n"
                   for page, chemin in adresses)


TEXTE_META = (
    "[avant_consentement] requete connect.facebook.net : Meta Pixel (tiers) [accueil]\n"
    "[bandeau] aucun bandeau détecté (demandé par Shopify : inconnu)\n"
    "[apres_refus] impossible : aucun bandeau détecté depuis la localisation déclarée\n"
    + lignes_page(1) +
    "résumé : 1 traceur(s) reconnu(s), 0 tiers à identifier, 0 cmp, 0 bibliotheque_cdn, "
    "0 cookie(s) Shopify, 0 cookie(s) autre(s), "
    "région mesurée aucune, code 1\n")
TEXTE_COOKIES_SHOPIFY = (
    "[avant_consentement] cookie theme_pref (.exemple.test) : autre cookie de la boutique (non classé)\n"
    "[bandeau] aucun bandeau détecté (demandé par Shopify : inconnu)\n"
    "[apres_refus] impossible : aucun bandeau détecté depuis la localisation déclarée\n"
    + lignes_page(0) +
    "résumé : 0 traceur(s) reconnu(s), 0 tiers à identifier, 0 cmp, 0 bibliotheque_cdn, "
    "7 cookie(s) Shopify, 1 cookie(s) autre(s), "
    "région mesurée aucune, code 0\n")


# ---------- SF1 : codes ----------

@navigateur
@pytest.mark.parametrize("boutique,code", [("sans-tiers", 0), ("shopify-cmp-cdn", 0), ("meta-requete", 1),
                                           ("cookies-script", 1), ("injoignable", 2), ("password", 2)])
def test_SF1_codes_de_sortie(boutique, code):
    assert lancer(boutique, *RAPIDE).code == code


@navigateur
def test_SF1_le_code_2_prime_sur_le_1_et_n_invente_aucune_trouvaille():
    # dcl-bloque : le document ne devient jamais prêt, quoi qu'il ait demandé avant : 2, jamais 1, aucune trouvaille.
    r = lancer("dcl-bloque", "--json", *RAPIDE, "--delai", "1")
    assert r.code == 2 and json.loads(r.out)["phases"]["avant_consentement"]["trouvailles"] == []


# ---------- SF2 : sortie texte par défaut ----------

@navigateur
def test_SF2_sortie_texte_exacte_une_ligne_par_trouvaille_puis_un_resume():
    r = lancer("meta-requete", *RAPIDE)
    assert r.code == 1 and r.out == TEXTE_META and r.err == ""


@navigateur
def test_SF2_les_autres_cookies_de_la_boutique_sont_affiches_et_comptes():
    r = lancer("cookies-shopify", *RAPIDE)
    assert r.code == 0 and r.out == TEXTE_COOKIES_SHOPIFY and r.err == ""


@navigateur
def test_SF2_json_sur_la_sortie_standard_en_utf8_lf_et_texte_sans_json():
    r = lancer("meta-requete", "--json", *RAPIDE)
    assert r.out.endswith("}\n") and "\r" not in r.out
    assert r.out == json.dumps(json.loads(r.out), ensure_ascii=False, indent=2) + "\n"
    assert json.loads(r.out)["date"] == DATE
    assert lancer("meta-requete", *RAPIDE).out.lstrip().startswith("[")


@navigateur
def test_SF2_accents_en_utf8_sur_la_sortie_standard():
    r = lancer("sans-tiers", *RAPIDE)
    assert "résumé : " in r.out and "aucun bandeau détecté" in r.out
    assert "résumé".encode("utf-8") in r.out.encode("utf-8")


@navigateur
@pytest.mark.parametrize("boutique,message", [("injoignable", "boutique injoignable"), ("password", "boutique protégée")])
def test_SF2_erreur_sur_la_sortie_d_erreur_rien_sur_la_sortie_standard_en_texte(boutique, message):
    r = lancer(boutique, *RAPIDE)
    assert r.code == 2 and r.out == "" and r.err == f"erreur : {message}\n"


# ---------- rendu du texte, sans navigateur ----------

def scan_exemple(**changes):
    from scanner_boutique.classement import Observation, construire_scan
    kw = dict(requetes=["https://connect.facebook.net/fr_FR/fbevents.js", "https://cdn.cookielaw.org/o.js",
                        "https://code.jquery.com/j.js"],
              cookies=[{"name": "_fbp", "domain": ".exemple.test"}, {"name": "cart", "domain": ".exemple.test"},
                       {"name": "theme_pref", "domain": ".exemple.test"}], shopify=True, region="FRIDF")
    kw.update(changes)
    return construire_scan("https://exemple.test/", "FR", DATE, Observation(**kw))


def test_rendu_texte_trouvailles_cookies_autres_et_resume():
    from scanner_boutique.cli import rendre_texte
    assert rendre_texte(scan_exemple()) == (
        "[avant_consentement] cookie _fbp (.exemple.test) : Meta Pixel (tiers) [accueil]\n"
        "[avant_consentement] requete cdn.cookielaw.org : OneTrust (cmp) [accueil]\n"
        "[avant_consentement] requete code.jquery.com : jQuery (bibliotheque_cdn) [accueil]\n"
        "[avant_consentement] requete connect.facebook.net : Meta Pixel (tiers) [accueil]\n"
        "[avant_consentement] cookie theme_pref (.exemple.test) : autre cookie de la boutique (non classé)\n"
        "[bandeau] aucun bandeau détecté (demandé par Shopify : inconnu)\n"
        "[apres_refus] impossible : aucun bandeau détecté depuis la localisation déclarée\n"
        f"[page] accueil https://exemple.test/ : {AVANT % 1}\n"
        "résumé : 1 traceur(s) reconnu(s), 0 tiers à identifier, 1 cmp, 1 bibliotheque_cdn, "
        "1 cookie(s) Shopify, 1 cookie(s) autre(s), "
        "région mesurée FRIDF, code 1\n")


def test_rendu_texte_sans_rien_a_signaler():
    from scanner_boutique.cli import rendre_texte
    assert rendre_texte(scan_exemple(requetes=[], cookies=[], region="")) == (
        "[bandeau] aucun bandeau détecté (demandé par Shopify : inconnu)\n"
        "[apres_refus] impossible : aucun bandeau détecté depuis la localisation déclarée\n"
        f"[page] accueil https://exemple.test/ : {AVANT % 0}\n"
        "résumé : 0 traceur(s) reconnu(s), 0 tiers à identifier, 0 cmp, 0 bibliotheque_cdn, "
        "0 cookie(s) Shopify, 0 cookie(s) autre(s), "
        "région mesurée aucune, code 0\n")
