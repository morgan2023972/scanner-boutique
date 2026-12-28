"""V3.1a SD : protocole « refuser, effacer, recharger », sur boutiques factices."""
import sys
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, nb_demandes, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

pytestmark = pytest.mark.navigateur
URL = "https://exemple.test/"


def phase(data, nom="apres_refus"):
    return data["phases"][nom]


def cookies(data, nom):
    return [(t["nom"], t["traceur"], t["categorie"]) for t in phase(data, nom)["trouvailles"] if t["type"] == "cookie"]


def test_SD1_refus_respecte_aucune_trouvaille_et_cookies_shopify_a_part():
    r, data = scan("refus-respecte", "--pays", "FR")
    assert phase(data) == {
        "statut": "fait", "trouvailles": [], "hotes_contactes": ["exemple.test"],
        "cookies_shopify": [{"nom": "_shopify_y", "domaine": ".exemple.test"}], "cookies_autres": []}
    assert data["resume"]["apres_refus"] == {"traceurs_reconnus": 0, "tiers_a_identifier": 0}
    assert data["erreurs"] == [] and data["constats"] == []
    assert r.code == 1  # à cause des traceurs d'avant consentement, pas du refus
    assert nb_demandes(r, URL) == 3  # une visite, une réouverture pour refuser, un rechargement


def test_SD4_un_cookie_efface_et_non_repose_ne_compte_pas():
    _, data = scan("refus-respecte")
    assert ("_fbp", "Meta Pixel", "tiers") in cookies(data, "avant_consentement")
    assert cookies(data, "apres_refus") == []
    _, data = scan("refus-ignore")
    assert ("_gcl_au", "Google Ads", "tiers") in cookies(data, "avant_consentement")
    assert "_gcl_au" not in {c[0] for c in cookies(data, "apres_refus")}


def test_SD2_et_SD3_traceurs_reposes_presents_dans_les_deux_phases():
    r, data = scan("refus-ignore")
    reposes = [("_fbp", "Meta Pixel", "tiers"), ("_ga", "Google Analytics", "tiers")]
    assert r.code == 1 and cookies(data, "apres_refus") == reposes
    assert phase(data)["trouvailles"][0] == {"type": "cookie", "nom": "_fbp", "domaine": ".exemple.test",
                                             "traceur": "Meta Pixel", "categorie": "tiers", "pages": ["accueil"]}
    assert set(reposes) <= set(cookies(data, "avant_consentement"))
    assert phase(data)["cookies_autres"] == [{"nom": "FPID", "domaine": ".exemple.test"}]
    assert data["resume"]["apres_refus"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 0}


def test_SD2_le_code_1_vient_aussi_de_la_seule_phase_apres_refus():
    from scanner_boutique.bandeau import Bandeau
    from scanner_boutique.classement import Observation, construire_scan
    apres = Observation(cookies=[{"name": "_ga", "domain": ".exemple.test"}])
    data = construire_scan(URL, "", "d", Observation(bandeau=Bandeau(True, "onetrust", True), apres=apres))
    assert phase(data, "avant_consentement")["trouvailles"] == [] and data["code_sortie"] == 1


def test_SD2_bis_hotes_encore_contactes_en_information_sans_code_1():
    from scanner_boutique.bandeau import Bandeau
    from scanner_boutique.classement import Observation, construire_scan
    _, data = scan("hotes-apres-refus")
    assert phase(data)["statut"] == "fait" and phase(data)["trouvailles"] == []
    assert phase(data)["hotes_contactes"] == ["exemple.test", "static.klaviyo.com"]
    apres = Observation(requetes=["https://static.klaviyo.com/k.js", "https://connect.facebook.net/f.js"])
    data = construire_scan(URL, "", "d", Observation(bandeau=Bandeau(True, "cookiebot", True), apres=apres))
    assert data["code_sortie"] == 0
    assert phase(data)["hotes_contactes"] == ["connect.facebook.net", "static.klaviyo.com"]


def test_SD_les_cookies_de_choix_gardes_ne_sont_pas_des_cookies_reposes():
    from scanner_boutique import catalogue
    from scanner_boutique.bandeau import Bandeau
    from scanner_boutique.classement import Observation, construire_scan
    choix = {"_shopify_cmp", "_tracking_consent", "OptanonConsent", "OptanonAlertBoxClosed", "CookieConsent",
             "_pandectes_gdpr"}
    assert catalogue.COOKIES_DE_CHOIX == choix
    apres = Observation(cookies=[{"name": n, "domain": ".exemple.test"} for n in choix])
    data = construire_scan(URL, "", "d", Observation(bandeau=Bandeau(True, "onetrust", True), apres=apres))
    assert phase(data) == {"statut": "fait", "trouvailles": [], "hotes_contactes": [], "cookies_shopify": [],
                           "cookies_autres": []}


def test_SD_choix_perdu_le_bandeau_revient_jamais_d_accusation_a_tort():
    r, data = scan("choix-perdu")
    raison = "choix non conservé après effacement (bandeau réaffiché)"
    assert r.code == 2 and data["erreurs"] == [raison] and phase(data)["statut"] == "impossible"
    assert phase(data)["raison"] == raison and phase(data)["trouvailles"] == []
    assert cookies(data, "avant_consentement") == [("_fbp", "Meta Pixel", "tiers")]


def test_SD_rechargement_en_echec_code_2_trouvailles_gardees():
    r, data = scan("rechargement-bloque", "--delai", "3")
    raison = "échec du rechargement après refus : délai dépassé"
    assert r.code == 2 and data["erreurs"] == [raison] and phase(data)["raison"] == raison
    assert r.err.endswith(f"erreur : {raison}\n")
    assert cookies(data, "avant_consentement") == [("_fbp", "Meta Pixel", "tiers")]
    assert data["resume"]["apres_refus"] is None  # non mesuré : jamais 0


def test_SD_sortie_texte_des_deux_phases():
    r = lancer("refus-ignore", *RAPIDE)
    assert r.code == 1 and r.err == "" and r.out == (
        "[avant_consentement] cookie OptanonConsent (.exemple.test) : OneTrust (cmp) [accueil]\n"
        "[avant_consentement] cookie _fbp (.exemple.test) : Meta Pixel (tiers) [accueil]\n"
        "[avant_consentement] cookie _ga (.exemple.test) : Google Analytics (tiers) [accueil]\n"
        "[avant_consentement] cookie _gcl_au (.exemple.test) : Google Ads (tiers) [accueil]\n"
        "[avant_consentement] requete connect.facebook.net : Meta Pixel (tiers) [accueil]\n"
        "[avant_consentement] cookie FPID (.exemple.test) : autre cookie de la boutique (non classé)\n"
        "[bandeau] onetrust, refus au premier niveau : oui, page : accueil (demandé par Shopify : oui)\n"
        "[apres_refus] cookie _fbp (.exemple.test) : Meta Pixel (tiers) [accueil]\n"
        "[apres_refus] cookie _ga (.exemple.test) : Google Analytics (tiers) [accueil]\n"
        "[apres_refus] cookie FPID (.exemple.test) : autre cookie de la boutique (non classé)\n"
        "[apres_refus] fait : 2 cookie(s) tiers reposé(s), 2 hôte(s) contacté(s) pour information\n"
        "[page] accueil https://exemple.test/ : fait, avant consentement : 3 traceur(s) et 0 tiers à identifier, "
        "après refus : 2 traceur(s) et 0 tiers à identifier\n"
        + "".join(f"[page] {page} https://exemple.test/{chemin} : fait, avant consentement : 0 traceur(s) et 0 tiers à "
                  "identifier, après refus : 0 traceur(s) et 0 tiers à identifier\n"
                  for page, chemin in [("collection", "collections/all"), ("fiche produit", "products/neutre"),
                                       ("panier", "cart")]) +
        "résumé : 3 traceur(s) reconnu(s), 0 tiers à identifier, 1 cmp, 0 bibliotheque_cdn, 1 cookie(s) Shopify, "
        "1 cookie(s) autre(s), région mesurée FRIDF, code 1\n")


def test_SD_avec_rapport_un_code_2_partiel_n_ecrit_rien(tmp_path):
    cible = tmp_path / "rapport"
    r, _ = scan("choix-perdu", "--rapport", str(cible), "--client", "Client", "--boutique", "exemple.test")
    assert r.code == 2 and not cible.exists()
    r, _ = scan("refus-ignore", "--rapport", str(cible), "--client", "Client", "--boutique", "exemple.test")
    assert r.code == 1 and (cible / "scan.json").read_bytes() == r.out.encode("utf-8")
