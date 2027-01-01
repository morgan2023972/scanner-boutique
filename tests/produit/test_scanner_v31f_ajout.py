"""V3.1f AA, AB, AC (validés le 01/01/2027) : ajout au panier, panier rempli, reprise après le refus, rejeu.

La boutique `ajout-panier` a un cas par titre de page. Un clic sur un autre bouton que celui de l'ajout part vers une adresse
non prévue : `lancer()` échoue. Les tests des versions précédentes gardent leur visite sans ajout (--sans-ajout dans RAPIDE).
"""
import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, nb_demandes
from hars import DEBUT, HTML, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
FICHE, PANIER = URL + "products/creme", URL + "cart"
AVEC = [a for a in RAPIDE if a != "--sans-ajout"] + ["--observation-courte", "0.8"]
CLE = "_scanner_boutique"


def visiter(cas, *args, boutique="ajout-panier"):
    r = lancer(boutique, "--json", *AVEC, *args, titre=cas)
    return r, json.loads(r.out)


def etape(data, role="ajout"):
    return next((p for p in data["pages_visitees"] if p["role"] == role), None)


def rempli(data):
    p = etape(data, "panier")["rempli"]
    return p["avant_consentement"], p["apres_refus"]


def trouvailles(data, phase="avant_consentement"):
    return {t.get("hote") or t["nom"]: t["pages"] for t in data["phases"][phase]["trouvailles"] if t["categorie"] == "tiers"}


def ajouts(r):
    return [corps for adresse, corps in r.journal["envois"] if adresse.endswith(("/cart/add", "/cart/add.js"))]


def non_fait(raison):
    return {"code": "ajout_non_fait", "texte": f"ajout au panier non fait : {raison}"}


# ---------- AA1 à AA5 : ajout réussi ----------

@navigateur
def test_AA1_AA2_AA3_ajout_puis_panier_rempli():
    r, data = visiter("respecte")
    assert r.code == 1 and data["erreurs"] == [] and data["constats"] == []
    assert [(p["role"], p["adresse"], p["statut"]) for p in data["pages_visitees"]] == [
        ("accueil", URL, "fait"), ("collection", URL + "collections/soins", "fait"), ("produit", FICHE, "fait"),
        ("ajout", FICHE, "fait"), ("panier", PANIER, "fait")]
    assert rempli(data) == (True, True) and all("rempli" not in p for p in data["pages_visitees"][:4])
    # AA2 : ce qui part au clic est à l'étape « ajout » ; AA3 : ce qui dépend du panier plein est au panier.
    assert trouvailles(data) == {"analytics.tiktok.com": ["ajout"], "_ttp": ["ajout"], "static.klaviyo.com": ["panier"]}
    assert data["resume"]["par_page"]["ajout"] == {
        "avant_consentement": {"traceurs_reconnus": 1, "tiers_a_identifier": 0},
        "apres_refus": {"traceurs_reconnus": 0, "tiers_a_identifier": 0}}
    # AA4 : un seul ajout par phase, avec l'option déjà sélectionnée.
    assert ajouts(r) == ["id=42", "id=42"]


@navigateur
def test_AA1_envoi_ordinaire_du_formulaire_qui_mene_au_panier():
    r, data = visiter("classique")
    assert etape(data)["statut"] == "fait" and rempli(data) == (True, True) and len(ajouts(r)) == 2
    assert nb_demandes(r, PANIER) == 4  # dans chaque phase : la page où mène l'ajout, puis le panier ouvert par son adresse
    # Arrivé au panier par l'ajout, le traceur du panier part dès cette étape.
    assert trouvailles(data)["static.klaviyo.com"] == ["ajout", "panier"]


@navigateur
def test_AA_sortie_texte():
    r = lancer("ajout-panier", *AVEC, titre="respecte")
    assert "[avant_consentement] cookie _ttp (.exemple.test) : TikTok Pixel (tiers) [ajout au panier]\n" in r.out
    assert f"[page] ajout au panier {FICHE} : fait, avant consentement : 1 traceur(s)" in r.out
    assert f"[page] panier {PANIER} : fait, rempli, avant consentement" in r.out


# ---------- AA6 à AA11 : ajout impossible, en échec, ou non voulu ----------

@navigateur
@pytest.mark.parametrize("cas,raison", [
    ("epuise", "produit épuisé ou option à choisir"), ("option", "produit épuisé ou option à choisir"),
    ("sans-bouton", "aucun bouton d'ajout reconnu")])
def test_AA6_ajout_sans_objet_le_panier_est_vu_vide(cas, raison):
    r, data = visiter(cas)
    assert r.code == 0 and data["erreurs"] == [] and data["constats"] == [non_fait(raison)]
    assert (etape(data)["statut"], etape(data)["raison"]) == ("sans_objet", raison)
    assert rempli(data) == (False, False) and ajouts(r) == [] and data["phases"]["apres_refus"]["statut"] == "fait"
    assert data["resume"]["par_page"]["ajout"] == {"avant_consentement": None, "apres_refus": None}


@navigateur
def test_AA7_sans_fiche_produit():
    r, data = visiter("x", boutique="sans-collection-ni-produit")
    assert r.code == 0 and etape(data) == {"role": "ajout", "adresse": None, "statut": "sans_objet",
                                           "raison": "aucune fiche produit"}
    assert {c["code"] for c in data["constats"]} == {"aucune_collection", "aucun_produit"}  # dit une seule fois
    assert rempli(data) == (False, None)


@navigateur
def test_AA7_fiche_en_echec():
    _, data = visiter("x", boutique="fiche-404")
    assert (etape(data)["statut"], etape(data)["raison"]) == ("sans_objet", "fiche produit non visitée")
    assert [c["code"] for c in data["constats"]] == ["page_non_visitee"]


@navigateur
def test_AA8_bouton_recouvert_pas_de_clic_force_puis_ajout_apres_le_refus():
    r, data = visiter("recouvert")
    assert (etape(data)["statut"], etape(data)["raison"]) == ("echec", "bouton recouvert")
    assert data["constats"] == [non_fait("bouton recouvert")] and data["erreurs"] == [] and r.code == 0
    assert ajouts(r) == ["id=42"] and rempli(data) == (False, True)


@navigateur
@pytest.mark.parametrize("cas,raison,envois", [
    ("muet", "aucune réponse de la boutique à l'ajout", 0), ("refuse", "ajout refusé par la boutique (HTTP 422)", 1)])
def test_AA5_AA9_sans_confirmation_de_la_boutique_l_ajout_n_est_pas_fait(cas, raison, envois):
    r, data = visiter(cas)
    assert (etape(data)["statut"], etape(data)["raison"]) == ("echec", raison)
    assert data["constats"] == [non_fait(raison)] and r.code == 0
    assert len(ajouts(r)) == envois and rempli(data) == (False, False)  # aucun nouvel essai, même après le refus
    assert etape(data, "panier")["statut"] == "fait" and data["phases"]["apres_refus"]["statut"] == "fait"


@navigateur
def test_AA10_un_clic_qui_mene_au_paiement_est_abandonne():
    r, data = visiter("paiement")
    assert (etape(data)["statut"], etape(data)["raison"]) == ("echec", "le clic mène au paiement")
    assert nb_demandes(r, URL + "checkout") == 1 and r.journal["envois"] == []
    assert "paiement.example" not in r.out and rempli(data) == (False, False)


@navigateur
def test_AA11_sans_ajout_la_visite_d_avant():
    r, data = visiter("respecte", "--sans-ajout")
    assert ajouts(r) == [] and "ajout" not in r.out and "rempli" not in r.out and trouvailles(data) == {}
    assert [p["role"] for p in data["pages_visitees"]] == ["accueil", "collection", "produit", "panier"]


def test_D3_l_ajout_a_l_observation_courte():
    from scanner_boutique.pages import duree_ajout, durees
    assert duree_ajout(durees(30.0)) == 15.0 and duree_ajout(durees(30.0, 7.0)) == 7.0


@pytest.mark.parametrize("url,paiement", [
    (URL + "checkout", True), (URL + "fr/checkouts/cn/abc", True), ("https://shop.app/checkout/1", True),
    ("https://checkout.shopify.com/1", True), (URL + "cart", False), (URL + "products/checkout", False)])
def test_AA10_adresses_du_paiement(url, paiement):
    from scanner_boutique.pages import est_paiement
    assert est_paiement(url) is paiement


# ---------- AB : après le refus ----------

@navigateur
def test_AB2_cookie_repose_au_moment_de_l_ajout():
    r, data = visiter("repose")
    assert r.code == 1 and trouvailles(data, "apres_refus") == {"_ttp": ["ajout"]} and len(ajouts(r)) == 2


@navigateur
def test_AB3_refus_respecte():
    _, data = visiter("respecte")
    assert trouvailles(data, "apres_refus") == {}


@navigateur
def test_AB4_ajout_rate_apres_le_refus_seulement():
    r, data = visiter("rate-apres")
    raison = "après le refus : ajout refusé par la boutique (HTTP 422)"
    assert (etape(data)["statut"], etape(data)["raison"]) == ("echec", raison)
    assert rempli(data) == (True, False) and data["erreurs"] == [] and r.code == 1
    assert trouvailles(data)["_ttp"] == ["ajout"]
    assert data["resume"]["par_page"]["ajout"]["avant_consentement"] == {"traceurs_reconnus": 1, "tiers_a_identifier": 0}
    assert data["resume"]["par_page"]["ajout"]["apres_refus"] is None


# ---------- AC : enregistrement et rejeu ----------

def enregistrer(tmp_path, cas, *args, boutique="ajout-panier"):
    chemin = tmp_path / "v.har"
    r, _ = visiter(cas, "--enregistrer", str(chemin), *args, boutique=boutique)
    return chemin, r


def rejouer(chemin, *args):
    r, data = visiter("x", "--rejouer", str(chemin), *args, boutique="rejeu-garde")
    assert r.journal["demandes"] == []
    return r, data


@navigateur
@pytest.mark.parametrize("cas", ["repose", "classique", "recouvert", "rate-apres", "epuise"])
def test_AC1_trois_rejeux_identiques_et_fideles_au_direct(tmp_path, cas):
    chemin, direct = enregistrer(tmp_path, cas)
    sorties = [rejouer(chemin)[0] for _ in range(3)]
    assert {(r.code, r.out, r.err) for r in sorties} == {(direct.code, direct.out, direct.err)}


@navigateur
def test_AC1_le_har_date_l_ajout_dans_les_deux_phases(tmp_path):
    chemin, _ = enregistrer(tmp_path, "respecte")
    bloc = json.loads(chemin.read_bytes())["log"][CLE]
    etapes = ["accueil", "collection", "produit", "ajout", "panier"]
    assert bloc["ajout"] is True and [(o["moment"], o["role"]) for o in bloc["ouvertures"]] == [
        *(("avant", e) for e in etapes), ("refus", "accueil"), *(("apres", e) for e in etapes)]


@navigateur
def test_AC2_une_visite_d_avant_la_v31f_se_rejoue_sans_ajout(tmp_path):
    chemin, direct = enregistrer(tmp_path, "x", "--sans-ajout", boutique="quatre-pages")
    assert "ajout" not in json.loads(chemin.read_bytes())["log"][CLE]  # la forme d'un HAR plus ancien
    r, data = rejouer(chemin)
    assert r.out == direct.out and r.code == direct.code and etape(data) is None


@navigateur
def test_AC3_visite_interrompue_avant_l_ajout(tmp_path):
    chemin, _ = enregistrer(tmp_path, "respecte")
    har = json.loads(chemin.read_bytes())
    bloc = har["log"][CLE]
    limite = next(o["instant"] for o in bloc["ouvertures"] if o["role"] == "ajout")
    bloc["ouvertures"] = [o for o in bloc["ouvertures"] if o["instant"] < limite]
    bloc["rechargement"] = None
    chemin.write_bytes(json.dumps(har).encode("utf-8"))
    r, data = rejouer(chemin)
    assert r.code == 2 and data["erreurs"][0].startswith("visite incomplète : ajout au panier")
    assert etape(data, "panier")["statut"] == "echec"


@navigateur
def test_AC1_une_boutique_qui_redirige_vers_le_panier_garde_son_cookie_au_rejeu(tmp_path):
    # Réponse habituelle de Shopify à l'envoi du formulaire : 302 vers /cart, avec le cookie du panier. Aucune boutique
    # factice ne peut répondre par un 3xx (voir hars.py).
    liens = '<!doctype html><a href="/collections/soins">S</a><a href="/products/creme">C</a>'
    fiche = ('<!doctype html><form action="/cart/add" method="post"><input type="hidden" name="id" value="1">'
             '<button name="add">Ajouter</button></form>')
    etapes = ["accueil", "collection", "produit", "ajout", "panier"]
    contenu = har(entree(URL, liens, HTML), entree(URL + "collections/soins", liens, HTML, secondes=10),
                  entree(FICHE, fiche, HTML, secondes=20),
                  entree(URL + "cart/add", "", ("location", PANIER), ("set-cookie", "cart=c1; path=/"), statut=302,
                         methode="POST", secondes=31),
                  entree(PANIER, "<!doctype html>Panier", HTML, secondes=32), entree(PANIER, "<!doctype html>Panier", HTML, secondes=41),
                  rechargement=None, neutres=None)
    contenu["log"][CLE].update(ajout=True, ouvertures=[
        {"moment": "avant", "role": e, "instant": (DEBUT + timedelta(seconds=10 * i)).isoformat()} for i, e in enumerate(etapes)])
    r, data = rejouer(ecrire(tmp_path / "v.har", contenu))
    assert r.code == 0 and etape(data)["statut"] == "fait" and rempli(data) == (True, None)
    assert data["phases"]["avant_consentement"]["cookies_shopify"] == [{"nom": "cart", "domaine": "exemple.test"}]
