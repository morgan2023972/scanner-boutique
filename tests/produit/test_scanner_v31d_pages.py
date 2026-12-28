"""V3.1d PA : une visite de quatre pages (accueil, collection, fiche produit, panier vide), sur boutiques factices."""
import json
import sys
from pathlib import Path

import pytest

from boutiques import DATE, RAPIDE, lancer, nb_demandes, sans_requete, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
COLLECTION, FICHE, PANIER = URL + "fr/collections/soins", URL + "fr/collections/soins/products/creme", URL + "cart"
QUATRE = [URL, COLLECTION, FICHE, PANIER]
ROLES = ["accueil", "collection", "produit", "panier"]


def pages(data):
    return [(p["role"], p["adresse"], p["statut"], p.get("raison")) for p in data["pages_visitees"]]


def trouvailles(data, phase="avant_consentement"):
    return {t.get("hote") or t["nom"]: t["pages"] for t in data["phases"][phase]["trouvailles"]}


def compte(traceurs, a_identifier=0):
    return {"traceurs_reconnus": traceurs, "tiers_a_identifier": a_identifier}


# ---------- PA1, PA2, PA7, PA8 : la visite complète ----------

@navigateur
def test_PA_visite_complete_ordre_pages_trouvailles_et_resume():
    r, data = scan("quatre-pages", "--pays", "FR")
    assert r.code == 1 and data["erreurs"] == [] and data["constats"] == []
    # PA1 : avant, réouverture de l'accueil pour refuser, puis après ; chaque page par son adresse, dans l'ordre.
    ouvertes = [u for u in r.journal["demandes"] if sans_requete(u) in QUATRE]
    assert ouvertes == [*QUATRE, URL, *QUATRE]
    assert pages(data) == [(role, adresse, "fait", None) for role, adresse in zip(ROLES, QUATRE)]
    # PA2 : un hôte est dit sur toutes les pages qui le contactent, un cookie sur la page où il apparaît.
    assert trouvailles(data) == {"connect.facebook.net": ["accueil", "collection"], "_fbp": ["accueil"],
                                 "analytics.tiktok.com": ["produit"], "_ttp": ["produit"], "inconnu.example": ["panier"]}
    assert trouvailles(data, "apres_refus") == {"_ga": ["panier"]}  # reposé seulement sur le panier
    resume = data["resume"]
    assert resume["avant_consentement"] == compte(2, 1) and resume["apres_refus"] == compte(1)
    assert resume["par_page"] == {
        "accueil": {"avant_consentement": compte(1), "apres_refus": compte(0)},
        "collection": {"avant_consentement": compte(1), "apres_refus": compte(0)},
        "produit": {"avant_consentement": compte(1), "apres_refus": compte(0)},
        "panier": {"avant_consentement": compte(0, 1), "apres_refus": compte(1)}}
    assert data["bandeau"]["page"] == "accueil"
    # R4 : l'hôte et le cookie qui n'apparaissent qu'à la réouverture ont bien été provoqués, et ne sont nulle part.
    assert "https://reouverture.example/a.js" in r.journal["demandes"]
    assert "reouverture.example" not in r.out and "_clck" not in r.out
    # PA8 : ni envoi de formulaire, ni ajout au panier (un clic ailleurs que sur le refus serait une requête non prévue).
    assert r.journal["envois"] == [] and not any("/cart/" in u for u in r.journal["demandes"])


@navigateur
def test_PA_sortie_texte():
    r = lancer("quatre-pages", *RAPIDE)
    for ligne in ("[avant_consentement] requete connect.facebook.net : Meta Pixel (tiers) [accueil, collection]",
                  "[avant_consentement] cookie _ttp (.exemple.test) : TikTok Pixel (tiers) [fiche produit]",
                  "[apres_refus] cookie _ga (.exemple.test) : Google Analytics (tiers) [panier]",
                  f"[page] panier {PANIER} : fait, avant consentement : 0 traceur(s) et 1 tiers à identifier, "
                  "après refus : 1 traceur(s) et 0 tiers à identifier"):
        assert ligne + "\n" in r.out, ligne


# ---------- PA3 : page sans objet ----------

@navigateur
def test_PA3_sans_collection_ni_fiche_constats_sans_code_2():
    r, data = scan("sans-collection-ni-produit")
    assert r.code == 0 and data["erreurs"] == []
    assert pages(data) == [("accueil", URL, "fait", None), ("collection", None, "sans_objet", None),
                           ("produit", None, "sans_objet", None), ("panier", PANIER, "fait", None)]
    assert {c["texte"] for c in data["constats"]} == {"aucune collection trouvée", "aucune fiche produit trouvée"}
    assert data["resume"]["par_page"]["produit"] == {"avant_consentement": None, "apres_refus": None}
    assert nb_demandes(r, URL + "collections/all") == 1


def test_PA3_ces_constats_ne_cachent_pas_les_autres():
    from scanner_boutique.classement import code_sortie
    vide, refus = {"code": "aucun_produit", "texte": ""}, {"code": "refus_absent_premier_niveau", "texte": ""}
    assert code_sortie([], [], [vide]) == 0 and code_sortie([], [], [vide, refus]) == 1
    assert code_sortie([{"categorie": "tiers"}], [], [vide]) == 1


# ---------- PA4 (modifié le 28/12, choix de Yann) : une page autre que l'accueil ne se charge pas, la visite continue ----------

def non_visitee(texte):
    return {"code": "page_non_visitee", "texte": texte}


@navigateur
@pytest.mark.parametrize("boutique,options,en_echec,constat,raison", [
    ("fiche-bloquee", ["--delai", "2"], "produit", "fiche produit non visitée", "délai dépassé"),
    ("fiche-404", [], "produit", "fiche produit non visitée", "page introuvable ou en erreur (HTTP 404)"),
    ("collection-defi", [], "collection", "collection non visitée", "accès refusé par la boutique")])
def test_PA4_page_en_echec_les_autres_sont_vues_sans_nouvelle_tentative(tmp_path, boutique, options, en_echec, constat, raison):
    cible = tmp_path / "rapport"
    r, data = scan(boutique, *options, "--rapport", str(cible), "--client", "C", "--boutique", "B")
    assert r.code == 1 and data["erreurs"] == []  # le code suit la trouvaille de l'accueil
    assert data["constats"] == [non_visitee(f"{constat} : {raison}")]
    statuts = [(p["role"], p["statut"], p.get("raison")) for p in data["pages_visitees"]]
    assert statuts == [(role, "echec", raison) if role == en_echec else (role, "fait", None) for role in ROLES]
    assert trouvailles(data) == {"connect.facebook.net": ["accueil"]}
    assert data["resume"]["par_page"][en_echec] == {"avant_consentement": None, "apres_refus": None}
    assert all(nb_demandes(r, u) <= 1 for u in r.journal["demandes"])
    assert cible.exists()


@navigateur
def test_PA4_panier_refuse_le_refus_et_la_suite_se_font_sans_lui():
    r, data = scan("panier-refuse")
    raison = "accès refusé par la boutique"
    assert r.code == 1 and data["erreurs"] == [] and data["constats"] == [non_visitee(f"panier non visité : {raison}")]
    assert [(p["statut"], p.get("raison")) for p in data["pages_visitees"]] == [("fait", None)] * 3 + [("echec", raison)]
    assert data["phases"]["apres_refus"]["statut"] == "fait"
    assert trouvailles(data) == {"connect.facebook.net": ["accueil"]} and trouvailles(data, "apres_refus") == {"_ttp": ["produit"]}
    # Accueil : avant, réouverture pour refuser, après. Le panier refusé n'est jamais redemandé.
    assert nb_demandes(r, URL) == 3 and nb_demandes(r, URL + "products/creme") == 2 and nb_demandes(r, PANIER) == 1
    assert data["resume"]["par_page"]["panier"] == {"avant_consentement": None, "apres_refus": None}
    assert f"[constat] panier non visité : {raison}\n" in lancer("panier-refuse", *RAPIDE).out


@navigateur
def test_PA4_echec_apres_le_refus_les_pages_suivantes_sont_revues():
    r, data = scan("fiche-bloquee-apres-refus", "--delai", "2")
    raison = "après le refus : délai dépassé"
    assert r.code == 1 and data["erreurs"] == []
    assert data["constats"] == [non_visitee(f"fiche produit non visitée : {raison}")]
    assert [(p["role"], p["statut"], p.get("raison")) for p in data["pages_visitees"]] == [
        ("accueil", "fait", None), ("collection", "fait", None), ("produit", "echec", raison), ("panier", "fait", None)]
    assert trouvailles(data) == trouvailles(data, "apres_refus") == {"_fbp": ["accueil"]}
    par_page = data["resume"]["par_page"]
    assert par_page["produit"] == {"avant_consentement": compte(0), "apres_refus": None}
    assert par_page["panier"] == {"avant_consentement": compte(0), "apres_refus": compte(0)}


def test_PA4_une_page_non_visitee_ne_donne_pas_le_code_1_et_empeche_de_conclure_a_l_absence_de_bandeau():
    from scanner_boutique.classement import ECHEC, Observation, Page, construire_scan
    def scan_(statut, requetes):
        fiche = Page("produit", URL + "products/a", statut, "délai dépassé" if statut == ECHEC else "")
        return construire_scan(URL, "FR", DATE, Observation(url_finale=URL, requetes=requetes, demande_par_shopify=False,
                                                            pages=[Page("accueil", URL), fiche]))
    seul = scan_(ECHEC, [])
    assert seul["code_sortie"] == 0 and [c["code"] for c in seul["constats"]] == ["page_non_visitee"]
    tiers = ["https://inconnu.example/a.js"]
    assert [c["code"] for c in scan_(ECHEC, tiers)["constats"]] == ["page_non_visitee"]
    assert [c["code"] for c in scan_("fait", tiers)["constats"]] == ["aucun_bandeau_pays"]


@navigateur
def test_region_hors_du_pays_les_autres_pages_ne_sont_pas_visitees():
    r, data = scan("region-refus", "--pays", "FR")
    ecart = "région mesurée MQ, pays déclaré FR"
    assert r.code == 2 and data["erreurs"] == [ecart]
    assert [(p["statut"], p.get("raison")) for p in data["pages_visitees"]] == [("fait", None)] + [("echec", ecart)] * 3


# ---------- PA5 : pages imposées ----------

@navigateur
def test_PA5_les_pages_imposees_remplacent_les_liens():
    autres, savon = URL + "collections/autres", URL + "products/savon"
    r, data = scan("quatre-pages", "--page-collection", autres, "--page-produit", savon + "#avis")
    assert [p["adresse"] for p in data["pages_visitees"]] == [URL, autres, savon, PANIER]
    assert nb_demandes(r, COLLECTION) == nb_demandes(r, FICHE) == 0 and r.code == 1


@pytest.mark.parametrize("option", ["--page-collection", "--page-produit"])
@pytest.mark.parametrize("adresse,raison", [
    ("https://autre.example/products/x", "cette page n'est pas sur le domaine de la boutique"),
    ("https://exemple.test.evil.example/x", "cette page n'est pas sur le domaine de la boutique"),
    ("/products/x", "adresse invalide"), ("ftp://exemple.test/x", "adresse invalide"), ("", "adresse invalide")])
def test_PA5_adresse_refusee_code_2_sans_navigateur(monkeypatch, capsys, option, adresse, raison):
    from scanner_boutique import cli
    from scanner_boutique import navigateur as nav

    def interdit(*args, **kwargs):
        raise AssertionError("un navigateur a été ouvert")

    monkeypatch.setattr(nav, "observer", interdit)
    assert cli.main([URL, option, adresse, "--json", "--date", DATE]) == 2
    sortie = capsys.readouterr()
    assert json.loads(sortie.out)["erreurs"] == [f"{option} : {raison}"] and sortie.err == f"erreur : {option} : {raison}\n"


def test_PA5_www_est_le_meme_domaine():
    from scanner_boutique.pages import refus_adresse
    assert refus_adresse("https://www.exemple.test/", "https://exemple.test/products/x") is None


# ---------- PA6 et refus ----------

@navigateur
def test_PA6_bandeau_seulement_sur_la_fiche_refus_sur_cette_page():
    r, data = scan("bandeau-sur-la-fiche")
    fiche = URL + "products/creme"
    assert data["bandeau"]["page"] == "produit" and data["bandeau"]["type"] == "onetrust" and data["erreurs"] == []
    assert nb_demandes(r, URL) == 2 and nb_demandes(r, fiche) == 3  # c'est la fiche qui est rouverte pour refuser
    assert trouvailles(data, "apres_refus") == {"_ttp": ["produit"]}
    assert "[bandeau] onetrust, refus au premier niveau : oui, page : fiche produit " in lancer("bandeau-sur-la-fiche", *RAPIDE).out


@navigateur
def test_PA6_bandeau_seulement_sur_le_panier_aucune_reouverture():
    r, data = scan("bandeau-sur-le-panier")
    assert data["bandeau"]["page"] == "panier" and data["erreurs"] == []
    assert nb_demandes(r, URL) == nb_demandes(r, PANIER) == 2  # le panier est encore affiché : on y clique tout de suite
    assert trouvailles(data, "apres_refus") == {"_ttp": ["panier"]}


@navigateur
def test_bandeau_qui_revient_sur_une_autre_page_jamais_d_accusation():
    r, data = scan("bandeau-revient-au-panier")
    raison = "choix non conservé après effacement (bandeau réaffiché)"
    assert r.code == 2 and data["erreurs"] == [raison]
    assert data["phases"]["apres_refus"] == {"statut": "impossible", "raison": raison, "trouvailles": [], "hotes_contactes": []}


@navigateur
def test_bandeau_absent_a_la_reouverture_code_2_trouvailles_gardees():
    r, data = scan("bandeau-perdu")
    assert r.code == 2 and data["erreurs"] == ["le bandeau n'est pas revenu quand sa page a été rouverte pour refuser"]
    assert trouvailles(data) == {"connect.facebook.net": ["accueil"]} and nb_demandes(r, URL) == 2


# ---------- P1 : choix des pages ; P2 : durées ----------

HOTES = {"exemple.test"}


def choisir(role, *liens, imposees=None):
    from scanner_boutique.pages import choisir as choisir_
    return choisir_(role, "https://www.exemple.test/fr", list(liens), HOTES, imposees or {})


@pytest.mark.parametrize("role,liens,adresse", [
    ("collection", [URL + "collections", URL + "collections/a", URL + "collections/b"], URL + "collections/a"),
    ("collection", [URL + "collections/a/tag", URL + "fr-ca/collections/b/"], URL + "fr-ca/collections/b/"),
    ("collection", ["https://autre.example/collections/a", "https://www.exemple.test/collections/b"],
     "https://www.exemple.test/collections/b"),
    ("produit", [URL + "collections/a", URL + "products/b.json", URL + "products/c?variant=1#avis"], URL + "products/c"),
    ("produit", [URL + "collections/a/products/b", URL + "products/c"], URL + "collections/a/products/b"),
    ("produit", ["javascript:void(0)", "mailto:a@exemple.test", "https://[", URL + "PRODUCTS/d"], URL + "PRODUCTS/d")])
def test_P1_premier_lien_de_chaque_type_dans_l_ordre(role, liens, adresse):
    choix = choisir(role, *liens)
    assert choix.adresse == adresse and choix.supposee is False


def test_P1_sans_lien():
    collection = choisir("collection", URL + "pages/a")
    assert collection.adresse == "https://www.exemple.test/collections/all" and collection.supposee is True
    assert choisir("produit", URL + "pages/a") is None
    assert choisir("panier").adresse == "https://www.exemple.test/cart"
    assert choisir("produit", URL + "products/a", imposees={"produit": URL + "products/b"}).adresse == URL + "products/b"


def test_P2_durees_reelles():
    from scanner_boutique import cli
    from scanner_boutique.pages import durees
    args = cli.parser().parse_args([URL])
    assert durees(args.observation, args.observation_courte) == {"accueil": 30, "collection": 15, "produit": 30, "panier": 15}
    args = cli.parser().parse_args([URL, "--observation-courte", "8"])
    assert durees(args.observation, args.observation_courte) == {"accueil": 30, "collection": 8, "produit": 30, "panier": 8}


@navigateur
def test_P2_un_appel_tardif_n_est_vu_que_sur_la_page_observee_plus_longtemps():
    _, data = scan("appel-tardif", "--observation", "3", "--observation-courte", "0.5")
    assert trouvailles(data) == {"connect.facebook.net": ["accueil", "produit"]}
