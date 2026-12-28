"""V3.1a SC : bandeau de consentement (région, CMP, refus au premier niveau), sur boutiques factices."""
import sys
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
SANS_BANDEAU = "aucun bandeau détecté depuis la localisation déclarée"
ECART = "région mesurée MQ, pays déclaré FR"
SANS_REFUS = {"code": "refus_absent_premier_niveau", "texte": "refus absent du premier niveau (à vérifier)"}
SANS_BANDEAU_PAYS = {"code": "aucun_bandeau_pays", "texte": "aucun bandeau pour ce pays"}
CLIC = "le clic sur le refus a échoué"


def bandeau(type_, refus, demande=None):
    return {"statut": "fait", "detecte": type_ is not None, "type": type_, "refus_premier_niveau": refus,
            "demande_par_shopify": demande, "page": "accueil" if type_ else None}


def impossible(raison):
    return {"statut": "impossible", "raison": raison, "trouvailles": [], "hotes_contactes": []}


def trouvailles(data, phase="avant_consentement"):
    return [(t["type"], t.get("hote") or t["nom"]) for t in data["phases"][phase]["trouvailles"]]


# ---------- SC0 : région mesurée hors du pays déclaré ----------

@navigateur
def test_SC0_region_hors_du_pays_declare_code_2_sans_aucun_clic():
    r, data = scan("region-refus", "--pays", "FR")
    assert r.code == 2 and data["code_sortie"] == 2 and data["erreurs"] == [ECART]
    assert r.err == f"erreur : {ECART}\n"
    assert data["region_mesuree"] == "MQ" and data["pays"] == "FR"
    assert data["bandeau"] == {"statut": "impossible", "raison": ECART, "detecte": None, "type": None,
                               "refus_premier_niveau": None, "demande_par_shopify": False, "page": None}
    assert data["phases"]["apres_refus"] == impossible(ECART) and data["constats"] == []
    assert trouvailles(data) == [("requete", "connect.facebook.net")]  # la phase avant consentement est gardée
    assert not any("clic.gif" in u for u in r.journal["demandes"])


@navigateur
def test_SC0_en_texte_les_trouvailles_et_l_avertissement_sont_affiches():
    r = lancer("region-refus", *RAPIDE, "--pays", "FR")
    assert r.code == 2 and r.err == f"erreur : {ECART}\n"
    assert "[avant_consentement] requete connect.facebook.net : Meta Pixel (tiers) [accueil]\n" in r.out
    assert f"[bandeau] impossible : {ECART} (demandé par Shopify : non)\n" in r.out


@navigateur
@pytest.mark.parametrize("options", [[], ["--pays", "MQ"], ["--pays", "mq"]])
def test_SC0_sans_pays_ou_dans_le_pays_le_bandeau_est_traite(options):
    r, data = scan("region-refus", *options)
    assert data["bandeau"]["statut"] == "fait" and data["bandeau"]["type"] == "onetrust"
    assert any("clic.gif" in u for u in r.journal["demandes"])


@pytest.mark.parametrize("pays,region,ecart", [
    ("FR", "MQ", ECART), ("FR", "FRIDF", None), ("fr", "FRIDF", None), ("US", "USCA", None), ("", "MQ", None),
    ("FR", "", None), ("MQ", "FRIDF", "région mesurée FRIDF, pays déclaré MQ")])
def test_SC0_regle_de_comparaison(pays, region, ecart):
    from scanner_boutique.classement import ecart_region
    assert ecart_region(pays, region) == ecart


# ---------- SC2 : CMP reconnue ou bandeau inconnu ----------

@navigateur
@pytest.mark.parametrize("boutique,type_,demande", [
    ("refus-ignore", "onetrust", True), ("refus-respecte", "pandectes", True), ("hotes-apres-refus", "cookiebot", True),
    ("bandeau-ombre", "inconnu", None), ("bandeau-iframe", "inconnu", None)])
def test_SC2_bandeau_avec_refus_au_premier_niveau(boutique, type_, demande):
    _, data = scan(boutique)
    assert data["bandeau"] == bandeau(type_, True, demande)
    assert data["phases"]["apres_refus"]["statut"] == "fait" and data["constats"] == []


@navigateur
def test_SC2_un_bandeau_tardif_est_attendu():
    _, data = scan("bandeau-tardif", "--attente-bandeau", "6")
    assert data["bandeau"] == bandeau("onetrust", False)


def test_SC2_attente_du_bandeau_par_defaut_5_s():
    from scanner_boutique import cli
    assert cli.parser().parse_args(["https://exemple.test/"]).attente_bandeau == 5


# ---------- langue du navigateur ----------

@navigateur
def test_langue_francaise_avec_pays_FR_et_langue_par_defaut_sinon():
    _, data = scan("langue", "--pays", "FR")
    assert data["bandeau"]["refus_premier_niveau"] is False  # libellés français de cette boutique : pas de refus
    _, data = scan("langue")
    assert data["bandeau"]["refus_premier_niveau"] is True


# ---------- SC3 : aucun bandeau ----------

@navigateur
@pytest.mark.parametrize("boutique,code", [("sans-tiers", 0), ("meta-requete", 1)])
def test_SC3_aucun_bandeau_le_code_ne_depend_que_de_l_avant(boutique, code):
    r, data = scan(boutique)
    assert r.code == code and data["bandeau"] == bandeau(None, None)
    assert data["phases"]["apres_refus"] == impossible(SANS_BANDEAU)
    assert data["constats"] == [] and data["erreurs"] == []


@navigateur
def test_SC3_bis_shopify_ne_demande_pas_de_bandeau_et_des_traceurs_se_chargent():
    r, data = scan("sans-bandeau-pays", "--pays", "FR")
    assert r.code == 1 and data["constats"] == [SANS_BANDEAU_PAYS]
    assert data["bandeau"] == bandeau(None, None, False)
    assert "[constat] aucun bandeau pour ce pays\n" in lancer("sans-bandeau-pays", *RAPIDE).out


@pytest.mark.parametrize("demande,requetes,constats,code", [
    (False, [], [], 0), (True, ["https://connect.facebook.net/f.js"], [], 1),
    (None, ["https://connect.facebook.net/f.js"], [], 1),
    (False, ["https://connect.facebook.net/f.js"], [SANS_BANDEAU_PAYS], 1),
    (False, ["https://code.jquery.com/j.js"], [], 0)])
def test_SC3_bis_exige_la_reponse_non_et_un_tiers(demande, requetes, constats, code):
    from scanner_boutique.classement import Observation, construire_scan
    data = construire_scan("https://exemple.test/", "FR", "d", Observation(requetes=requetes, demande_par_shopify=demande))
    assert data["constats"] == constats and data["code_sortie"] == code


# ---------- SC4 : pas de refus visible ; SC4 bis : clic en échec ----------

@navigateur
@pytest.mark.parametrize("boutique,type_,demande", [("sans-refus", "inconnu", True), ("refus-cache", "cookiebot", None)])
def test_SC4_refus_absent_ou_cache_constat_et_code_1(boutique, type_, demande):
    r, data = scan(boutique)
    assert r.code == 1 and data["constats"] == [SANS_REFUS] and data["erreurs"] == []
    assert data["bandeau"] == bandeau(type_, False, demande)
    assert data["phases"]["apres_refus"] == impossible("refus absent du premier niveau")
    assert trouvailles(data) == []  # le code 1 vient du seul constat


@navigateur
@pytest.mark.parametrize("boutique", ["clic-echoue", "clic-detache"])
def test_SC4_bis_clic_en_echec_code_2_trouvailles_gardees(boutique):
    r, data = scan(boutique)
    assert r.code == 2 and data["erreurs"] == [CLIC] and r.err == f"erreur : {CLIC}\n"
    assert data["bandeau"] == bandeau("onetrust", True) and data["phases"]["apres_refus"] == impossible(CLIC)
    assert trouvailles(data) == [("requete", "connect.facebook.net")]


# ---------- SC5 : faux positifs ----------

@navigateur
@pytest.mark.parametrize("boutique", ["faux-positif", "iframe-cachee"])
def test_SC5_ni_mot_banner_ni_bandeau_non_affiche(boutique):
    r, data = scan(boutique)
    assert r.code == 0 and data["bandeau"] == bandeau(None, None) and data["constats"] == []


# ---------- libellés ----------

REFUS = ["Refuser", "Tout refuser", "Continuer sans accepter", "Refuser tout", "Reject all", "Reject All", "Decline",
         "  TOUT \n refuser ", "Continuer sans accepter →", "× Refuser", "Je refuse", "Tout rejeter",
         "Continue without accepting", "Refuser\u00a0tous les cookies"]
ACCEPTATION = ["Accepter", "Tout accepter", "J'accepte", "J\u2019accepte", "ACCEPT ALL", "Autoriser tous les cookies"]
NI_L_UN_NI_L_AUTRE = ["", "→", "OK", "Je choisis", "Paramétrer", "Refuser un colis abîmé", "Ne pas refuser",
                      "Accepter les retours sous 30 jours", "Voir les cookies", "refus"]


@pytest.mark.parametrize("texte", REFUS)
def test_libelles_de_refus(texte):
    from scanner_boutique import catalogue
    assert catalogue.est_libelle_refus(texte) and not catalogue.est_libelle_acceptation(texte)


@pytest.mark.parametrize("texte", ACCEPTATION)
def test_libelles_d_acceptation(texte):
    from scanner_boutique import catalogue
    assert catalogue.est_libelle_acceptation(texte) and not catalogue.est_libelle_refus(texte)


@pytest.mark.parametrize("texte", NI_L_UN_NI_L_AUTRE)
def test_autres_textes(texte):
    from scanner_boutique import catalogue
    assert not catalogue.est_libelle_refus(texte) and not catalogue.est_libelle_acceptation(texte)


def test_les_listes_de_libelles_sont_normalisees_et_disjointes():
    from scanner_boutique import catalogue
    toutes = [*catalogue.LIBELLES_REFUS, *catalogue.LIBELLES_ACCEPTATION]
    assert all(catalogue.normaliser_libelle(l) == l for l in toutes) and len(toutes) == len(set(toutes))
