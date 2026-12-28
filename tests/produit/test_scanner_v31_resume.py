"""V3.1a SB6 (traceurs reconnus, tiers à identifier) et SC2 bis (CMP reconnue à son cookie), sans navigateur."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def construire(requetes=(), cookies=()):
    from scanner_boutique.classement import Observation, construire_scan
    return construire_scan("https://exemple.test/", "", "2026-12-22T10:00:00", Observation(
        requetes=list(requetes), cookies=[{"name": n, "domain": d} for n, d in cookies]))


def resume(scan):
    from scanner_boutique.cli import rendre_texte
    return rendre_texte(scan).splitlines()[-1]


def test_SB6_traceurs_reconnus_et_tiers_a_identifier_separes():
    scan = construire(["https://connect.facebook.net/f.js", "https://avis.example/a.js", "https://polices.example/p.css",
                       "https://code.jquery.com/j.js"], [("_fbp", ".exemple.test"), ("uid", ".avis.example")])
    assert scan["resume"]["avant_consentement"] == {"traceurs_reconnus": 1, "tiers_a_identifier": 3}
    assert resume(scan).startswith("résumé : 1 traceur(s) reconnu(s), 3 tiers à identifier, 0 cmp, 1 bibliotheque_cdn, ")
    assert scan["code_sortie"] == 1
    tiers = [t for t in scan["phases"]["avant_consentement"]["trouvailles"] if t["categorie"] == "tiers"]
    assert len(tiers) == 5 and all(set(t) <= {"type", "hote", "url", "nom", "domaine", "traceur", "categorie", "pages"}
                                   for t in tiers)


@pytest.mark.parametrize("requete", ["https://connect.facebook.net/f.js", "https://avis.example/a.js"])
def test_SB6_le_code_reste_1_dans_les_deux_cas(requete):
    assert construire([requete])["code_sortie"] == 1


@pytest.mark.parametrize("cookie,cmp_", [("_pandectes_gdpr", "Pandectes"), ("OptanonConsent", "OneTrust"),
                                         ("OptanonAlertBoxClosed", "OneTrust"), ("CookieConsent", "Cookiebot")])
def test_SC2_bis_cmp_reconnue_a_son_cookie_de_choix(cookie, cmp_):
    scan = construire(cookies=[(cookie, ".exemple.test")])
    avant = scan["phases"]["avant_consentement"]
    assert avant["trouvailles"] == [{"type": "cookie", "nom": cookie, "domaine": ".exemple.test", "traceur": cmp_,
                                     "categorie": "cmp", "pages": ["accueil"]}]
    assert avant["cookies_autres"] == [] and scan["code_sortie"] == 0
    assert ", 1 cmp, " in resume(scan)


def test_SC2_bis_une_cmp_vue_par_son_hote_et_ses_cookies_compte_une_fois():
    scan = construire(["https://cdn.cookielaw.org/o.js", "https://consent.cookiebot.com/uc.js"],
                      [("OptanonConsent", ".exemple.test"), ("OptanonAlertBoxClosed", ".exemple.test")])
    assert ", 2 cmp, " in resume(scan)


def test_SC2_bis_nom_exact_seulement():
    scan = construire(cookies=[("cookieconsent", ".exemple.test"), ("OptanonConsent2", ".exemple.test")])
    assert scan["phases"]["avant_consentement"]["trouvailles"] == []
    assert len(scan["phases"]["avant_consentement"]["cookies_autres"]) == 2
