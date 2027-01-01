"""V3.1g AE, AF, AG (validés le 01/01/2027) : accepter dans un navigateur neuf, changer d'avis, rejeu.

La boutique `quatre-scenarios` a un cas par titre de page. Ce qu'un visiteur ne ferait pas (fonction cachée, lien caché, case
décochée, page de politique, bouton d'âge) part vers une adresse non prévue : `lancer()` échoue. Les tests des versions
précédentes gardent leur visite sans acceptation (--sans-acceptation dans RAPIDE).
"""
import json
import sys
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, nb_demandes

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
AVEC = [a for a in RAPIDE if a != "--sans-acceptation"]
CLE = "_scanner_boutique"
PAGES = ["accueil", "collection", "produit", "panier"]
TIKTOK, KLAVIYO = "analytics.tiktok.com", "static.klaviyo.com"
SANS_MOYEN = {"code": "aucun_moyen_changer_avis", "texte": "aucun moyen de changer d'avis trouvé (à vérifier)"}


def visiter(cas, *args, boutique="quatre-scenarios", **options):
    r = lancer(boutique, "--json", *AVEC, *args, titre=cas, **options)
    return r, json.loads(r.out)


def phase(data, nom):
    return data["phases"][nom]


def trouvailles(data, nom):
    return {t.get("hote") or t["nom"]: t["pages"] for t in phase(data, nom)["trouvailles"] if t["categorie"] == "tiers"}


def impossible(data, nom):
    p = phase(data, nom)
    assert p["statut"] == "impossible" and p["trouvailles"] == [] and p["hotes_contactes"] == []
    assert data["resume"][nom] is None and all(c[nom] is None for c in data["resume"]["par_page"].values())
    return p["raison"]


# ---------- AE : accepter ----------

@navigateur
def test_AE1_AE2_AF7_la_boutique_qui_respecte_les_quatre_scenarios():
    r, data = visiter("respecte")
    assert r.code == 0 and data["erreurs"] == [] and data["constats"] == []
    assert list(data["phases"]) == ["avant_consentement", "apres_refus", "apres_acceptation", "apres_retrait"]
    assert trouvailles(data, "avant_consentement") == trouvailles(data, "apres_refus") == {}
    # AE2 : les outils retenus par le bandeau, avec leurs pages, sans code 1.
    accepte = phase(data, "apres_acceptation")
    assert accepte["statut"] == "fait" and accepte["clics"] == 1 and accepte["pages_non_vues"] == []
    assert trouvailles(data, "apres_acceptation") == {"_ttp": ["accueil"], TIKTOK: PAGES, KLAVIYO: ["produit"]}
    # AF5 et AF6 : ce qui reste juste après le retrait, et le nombre de clics.
    retire = phase(data, "apres_retrait")
    assert retire["statut"] == "fait" and retire["clics"] == 2 and retire["pages_non_vues"] == []
    assert retire["cookies_restants"] == [{"nom": "_ttp", "domaine": ".exemple.test", "traceur": "TikTok Pixel"}]
    assert trouvailles(data, "apres_retrait") == {} and TIKTOK not in retire["hotes_contactes"]
    assert data["resume"]["apres_acceptation"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 0}
    assert data["resume"]["par_page"]["produit"]["apres_acceptation"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 0}
    assert data["resume"]["par_page"]["panier"]["apres_retrait"] == {"traceurs_reconnus": 0, "tiers_a_identifier": 0}
    # Chaque page une fois par scénario ; l'accueil, page du bandeau, est rouvert pour chacun des trois choix.
    assert [nb_demandes(r, URL + c) for c in ("collections/soins", "products/creme", "cart")] == [4, 4, 4]
    assert nb_demandes(r, URL) == 7


@navigateur
def test_AE3_sans_refus_au_premier_ecran_l_acceptation_est_testee():
    r, data = visiter("sans-refus")
    assert phase(data, "apres_refus")["statut"] == "impossible" and phase(data, "apres_acceptation")["statut"] == "fait"
    assert TIKTOK in trouvailles(data, "apres_acceptation")
    assert impossible(data, "apres_retrait") == "refus global absent des réglages"
    assert [c["code"] for c in data["constats"]] == ["refus_absent_premier_niveau"] and data["erreurs"] == []


@navigateur
def test_AE4_sans_bandeau_aucun_clic():
    r, data = visiter("x", boutique="sans-tiers")
    raison = "aucun bandeau détecté depuis la localisation déclarée"
    assert impossible(data, "apres_acceptation") == impossible(data, "apres_retrait") == raison
    assert r.code == 0 and data["constats"] == [] and nb_demandes(r, URL) == 1


@navigateur
def test_AE5_un_bouton_accepter_isole_n_est_pas_clique():
    r, data = visiter("isole")
    assert impossible(data, "apres_acceptation") == "bouton d'acceptation non reconnu avec certitude"
    assert SANS_MOYEN not in data["constats"] and data["erreurs"] == []


@pytest.mark.parametrize("texte,conteneur,refus,cookies,place", [
    ("Accepter", None, False, False, None), ("J’accepte", None, False, False, None),
    ("Accepter", "onetrust-banner-sdk", False, False, (0, 0)), ("Accepter", None, True, False, (0, 0)),
    ("Accepter les cookies", None, False, True, (0, 0)), ("Tout accepter", None, False, True, (0, 0)),
    ("Accept all", None, False, True, (0, 0)), ("Je choisis", None, True, False, None)])
def test_AE5_quand_un_bouton_d_acceptation_est_sur(texte, conteneur, refus, cookies, place):
    from scanner_boutique.bandeau import placer_acceptation
    boutons = [{"id": "", "texte": texte, "visible": True, "conteneur": conteneur}]
    if refus:
        boutons.append({"id": "", "texte": "Refuser", "visible": True, "conteneur": conteneur})
    assert placer_acceptation([{"conteneurs": [], "boutons": boutons}]) == place
    boutons[0]["visible"] = False
    assert placer_acceptation([{"conteneurs": [], "boutons": boutons}]) is None


@navigateur
@pytest.mark.parametrize("cas,raison", [
    ("recouvert", "le clic sur l'acceptation a échoué"),
    ("oubli", "choix non conservé après l'acceptation (bandeau réaffiché)")])
def test_AE6_AF10_acceptation_en_echec_les_phases_d_avant_sont_gardees(cas, raison):
    r, data = visiter(cas)
    _, sans = visiter(cas, "--sans-acceptation")
    assert impossible(data, "apres_acceptation") == impossible(data, "apres_retrait") == raison
    for nom in ("avant_consentement", "apres_refus"):
        assert phase(data, nom) == phase(sans, nom) and phase(data, nom)["statut"] == "fait"
    assert data["constats"] == [] and data["erreurs"] == [] and r.code == 0  # D5 : pas de code 2


@navigateur
def test_AE7_region_hors_du_pays_declare_aucun_clic():
    r, data = visiter("x", "--pays", "FR", boutique="region-refus")
    assert r.code == 2
    assert impossible(data, "apres_acceptation") == impossible(data, "apres_retrait") == data["erreurs"][0]
    assert nb_demandes(r, URL) == 1


@navigateur
def test_AE8_sans_acceptation_la_visite_d_avant():
    r, data = visiter("respecte", "--sans-acceptation")
    assert list(data["phases"]) == ["avant_consentement", "apres_refus"] and "acceptation" not in r.out
    assert list(data["resume"]) == ["avant_consentement", "apres_refus", "par_page"] and nb_demandes(r, URL) == 3


@navigateur
def test_le_navigateur_neuf_garde_l_acces_a_la_boutique_protegee():
    variables = {"SCANNER_BOUTIQUE_DEV": "exemple.test", "SCANNER_MOT_DE_PASSE": 'S3cret&é+ x%/"9'}
    r, data = visiter("x", "--boutique-protegee", boutique="protegee", variables=variables)
    # Le bouton « Accept » de cette boutique factice ne fait rien : le bandeau revient, mais jamais la page de mot de passe.
    assert impossible(data, "apres_acceptation") == "choix non conservé après l'acceptation (bandeau réaffiché)"
    assert data["erreurs"] == [] and len(r.journal["envois"]) == 1


# ---------- AF : changer d'avis ----------

@navigateur
def test_AF4_cookie_repose_apres_le_retrait():
    r, data = visiter("revient")
    assert trouvailles(data, "apres_retrait") == {"_ttp": ["produit"]} and r.code == 1
    assert trouvailles(data, "apres_refus") == {} and data["erreurs"] == []


@navigateur
@pytest.mark.parametrize("cas", ["flottant", "diese"])
def test_AF3_identifiants_documentes_sans_texte_connu(cas):
    _, data = visiter(cas)
    assert phase(data, "apres_retrait")["statut"] == "fait" and phase(data, "apres_retrait")["clics"] == 2


@navigateur
def test_AF2_AF3_AF8_aucun_lien_visible():
    # Un lien caché, une fonction de la boutique et un lien « Cookies » vers une page de politique existent : aucun ne sert.
    r, data = visiter("sans-lien")
    assert impossible(data, "apres_retrait") == "aucun moyen de changer d'avis trouvé"
    assert data["constats"] == [SANS_MOYEN] and data["erreurs"] == [] and r.code == 0  # D4
    assert phase(data, "apres_acceptation")["statut"] == "fait"


@navigateur
def test_AF9_reglages_sans_refus_global():
    r, data = visiter("cases")
    assert impossible(data, "apres_retrait") == "refus global absent des réglages"
    assert data["constats"] == [] and data["erreurs"] == [] and r.code == 0


@pytest.mark.parametrize("texte,connu", [
    ("Gérer mes cookies", True), ("Préférences de cookies", True), ("Cookie preferences", True), ("COOKIE SETTINGS ›", True),
    ("Cookies", True), ("Paramètres des cookies", True), ("Politique de cookies", False), ("Cookie policy", False),
    ("Recette de cookies", False), ("Politique de confidentialité", False), ("", False)])
def test_AF3_textes_des_reglages(texte, connu):
    from scanner_boutique.catalogue import est_libelle_reglages
    assert est_libelle_reglages(texte) is connu


def test_AF3_un_identifiant_documente_passe_avant_un_texte():
    from scanner_boutique.bandeau import placer_reglages
    lien = {"texte": "Gérer mes cookies", "ancre": "", "identifie": False, "visible": True, "autre_page": False}
    assert placer_reglages([{"reglages": [lien]}]) == (0, 0)
    assert placer_reglages([{"reglages": [lien, {**lien, "texte": "", "identifie": True}]}]) == (0, 1)
    assert placer_reglages([{"reglages": [lien, {**lien, "texte": "Vie privée", "ancre": "#reopenBanner"}]}]) == (0, 1)
    assert placer_reglages([{"reglages": [{**lien, "visible": False}, {**lien, "autre_page": True}]}]) is None


# ---------- sortie texte, classement ----------

@navigateur
def test_sortie_texte():
    r = lancer("quatre-scenarios", *AVEC, titre="revient")
    for attendu in (
            "[apres_acceptation] cookie _ttp (.exemple.test) : TikTok Pixel (tiers) [accueil]\n",
            "[apres_acceptation] fait en 1 clic(s), pour information : ces outils attendaient l'accord\n",
            "[apres_retrait] cookie _ttp (.exemple.test) : TikTok Pixel (tiers) [fiche produit]\n",
            "[apres_retrait] encore présent juste après le retrait, pour information : cookie _ttp (.exemple.test) : TikTok Pixel\n",
            "[apres_retrait] fait en 2 clic(s) : 1 cookie(s) tiers reposé(s), 1 hôte(s) contacté(s) pour information\n",
            "après acceptation : 2 traceur(s) et 0 tiers à identifier", "après retrait : 1 traceur(s) et 0 tiers à identifier"):
        assert attendu in r.out, attendu


def test_une_page_en_echec_dans_un_scenario_est_dite_sans_effacer_les_autres():
    from scanner_boutique.bandeau import Bandeau
    from scanner_boutique.classement import ECHEC, Observation, Page, Scenario, construire_scan
    vue = Observation(url_finale=URL, requetes=["https://analytics.tiktok.com/a.js"])
    accueil = Observation(url_finale=URL, bandeau=Bandeau(True, "onetrust", True), apres=Observation(url_finale=URL),
                          pages=[Page("accueil", URL), Page("panier", URL + "cart", avant=Observation())])
    accueil.acceptation = Scenario(vues=[("accueil", vue)], pages_non_vues=[("panier", "délai dépassé")], clics=1)
    accueil.retrait = Scenario(raison="x")
    data = construire_scan(URL, "", "2026-01-01T00:00:00", accueil)
    assert phase(data, "apres_acceptation")["pages_non_vues"] == [{"role": "panier", "raison": "délai dépassé"}]
    assert trouvailles(data, "apres_acceptation") == {TIKTOK: ["accueil"]}
    assert data["resume"]["par_page"]["panier"]["apres_acceptation"] is None
    assert all(p["statut"] != ECHEC for p in data["pages_visitees"]) and data["code_sortie"] == 0


# ---------- AG : enregistrement et rejeu ----------

def enregistrer(tmp_path, cas, *args, **options):
    chemin = tmp_path / "v.har"
    r, _ = visiter(cas, "--enregistrer", str(chemin), *args, **options)
    assert [p.name for p in tmp_path.iterdir()] == ["v.har"]  # aucun brouillon ne reste
    return chemin, r


def rejouer(chemin, *args):
    r, data = visiter("x", "--rejouer", str(chemin), *args, boutique="rejeu-garde")
    assert r.journal["demandes"] == []
    return r, data


@navigateur
@pytest.mark.parametrize("cas", ["revient", "sans-lien", "oubli"])
def test_AG1_trois_rejeux_identiques_et_fideles_au_direct(tmp_path, cas):
    chemin, direct = enregistrer(tmp_path, cas)
    sorties = [rejouer(chemin)[0] for _ in range(3)]
    assert {(r.code, r.out, r.err) for r in sorties} == {(direct.code, direct.out, direct.err)}


@navigateur
def test_AG1_avec_l_ajout_au_panier_seulement_avant_et_apres_le_refus(tmp_path):
    chemin = tmp_path / "v.har"
    avec_ajout = [a for a in AVEC if a != "--sans-ajout"]
    direct = lancer("ajout-panier", "--json", *avec_ajout, "--enregistrer", str(chemin), titre="respecte")
    assert len(direct.journal["envois"]) == 2
    data = json.loads(direct.out)
    assert phase(data, "apres_acceptation")["statut"] == "impossible"  # ce bandeau n'a pas de bouton d'acceptation
    assert rejouer(chemin)[0].out == direct.out


@navigateur
def test_AG2_une_visite_sans_acceptation_se_rejoue_comme_avant(tmp_path):
    chemin, direct = enregistrer(tmp_path, "respecte", "--sans-acceptation")
    assert "acceptation" not in json.loads(chemin.read_bytes())["log"][CLE]  # la forme d'un HAR plus ancien
    r, _ = rejouer(chemin)
    assert (r.code, r.out) == (direct.code, direct.out) and "apres_acceptation" not in r.out


@navigateur
@pytest.mark.parametrize("premier,debut", [
    ("accepter", "visite incomplète : après l'acceptation : "), ("retirer", "visite incomplète : après le retrait : ")])
def test_AG3_visite_interrompue_pendant_un_nouveau_scenario(tmp_path, premier, debut):
    chemin, _ = enregistrer(tmp_path, "respecte")
    har = json.loads(chemin.read_bytes())
    bloc = har["log"][CLE]
    moments = [o["moment"] for o in bloc["ouvertures"]]
    assert list(dict.fromkeys(moments)) == ["avant", "refus", "apres", "accepter", "accepte", "retirer", "retire"]
    assert bloc["acceptation"] is True
    bloc["ouvertures"] = bloc["ouvertures"][:moments.index(premier)]
    chemin.write_bytes(json.dumps(har).encode("utf-8"))
    r, data = rejouer(chemin)
    assert r.code == 2 and data["erreurs"][0].startswith(debut)
    assert phase(data, "apres_refus")["statut"] == "fait"
