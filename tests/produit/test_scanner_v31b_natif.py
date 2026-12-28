"""V3.1b SC1 : bandeau natif de Shopify reconnu par ses ids, puis protocole de refus. R1 et R2 de la relecture."""
import sys
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, nb_demandes, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"


def cookies(data, phase):
    return [(t["nom"], t["categorie"]) for t in data["phases"][phase]["trouvailles"] if t["type"] == "cookie"]


@navigateur
@pytest.mark.parametrize("boutique", ["natif-en", "natif-de"])
def test_SC1_bandeau_natif_reconnu_puis_refus_dans_toutes_les_langues(boutique):
    r, data = scan(boutique, "--pays", "FR")
    assert data["bandeau"] == {"statut": "fait", "detecte": True, "type": "shopify_natif", "refus_premier_niveau": True,
                               "demande_par_shopify": True, "page": "accueil"}
    assert cookies(data, "avant_consentement") == [("_fbp", "tiers")]
    apres = data["phases"]["apres_refus"]
    assert apres["statut"] == "fait" and apres["trouvailles"] == [] and data["constats"] == data["erreurs"] == []
    assert apres["cookies_shopify"] == []  # _shopify_cmp est le choix gardé, pas un cookie reposé
    assert r.code == 1 and nb_demandes(r, URL) == 3


@navigateur
def test_SC1_bandeau_natif_sans_refus_constat():
    r, data = scan("natif-sans-refus")
    assert data["bandeau"]["type"] == "shopify_natif" and data["bandeau"]["refus_premier_niveau"] is False
    assert [c["code"] for c in data["constats"]] == ["refus_absent_premier_niveau"] and r.code == 1
    assert nb_demandes(r, URL) == 1


@navigateur
def test_SC1_sortie_texte():
    r = lancer("natif-en", *RAPIDE)
    assert "[bandeau] shopify_natif, refus au premier niveau : oui, page : accueil (demandé par Shopify : oui)\n" in r.out


def bouton(id_, texte, visible=True, conteneur="shopify-pc__banner"):
    return {"id": id_, "texte": texte, "visible": visible, "conteneur": conteneur}


@pytest.mark.parametrize("boutons,refus,place", [
    ([bouton("shopify-pc__banner__btn-accept", "Oui"), bouton("shopify-pc__banner__btn-decline", "Nee")], True, (0, 1)),
    ([bouton("shopify-pc__banner__btn-decline", "Nee", visible=False)], False, None),
    ([bouton("shopify-pc__banner__btn-manage-prefs", "Voorkeuren")], False, None)])
def test_SC1_jugement_par_id_bouton_visible_seulement(boutons, refus, place):
    from scanner_boutique.bandeau import Bandeau, juger
    releves = [{"conteneurs": ["shopify-pc__banner"], "boutons": boutons}]
    assert juger(releves) == (Bandeau(True, "shopify_natif", refus), place)


def test_SC1_un_id_voisin_ne_suffit_pas():
    from scanner_boutique.bandeau import Bandeau, juger
    voisin = bouton("mon-shopify-pc__banner__btn-decline", "Nee", conteneur=None)
    assert juger([{"conteneurs": [], "boutons": [voisin]}]) == (Bandeau(), None)


# ---------- R1 : traceurs distincts ; R2 : libellés ----------

def construire(**kw):
    from scanner_boutique.classement import Observation, construire_scan
    return construire_scan(URL, "", "d", Observation(**kw))


def cookies_poses(*noms):
    return [{"name": n, "domain": ".exemple.test"} for n in noms]


def test_R1_un_traceur_vu_par_deux_cookies_et_un_hote_compte_une_fois():
    data = construire(requetes=["https://www.google-analytics.com/g", "https://un.example/a", "https://deux.example/b"],
                      cookies=cookies_poses("_ga", "_ga_ABC", "_fbp"))
    assert data["resume"]["avant_consentement"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 2}


def test_R1_la_ligne_apres_refus_compte_toujours_des_cookies():
    from scanner_boutique.bandeau import Bandeau
    from scanner_boutique.classement import Observation
    from scanner_boutique.cli import rendre_texte
    data = construire(bandeau=Bandeau(True, "onetrust", True),
                      apres=Observation(cookies=cookies_poses("_ga", "_ga_ABC", "_fbp")))
    assert data["resume"]["apres_refus"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 0}
    assert "[apres_refus] fait : 3 cookie(s) tiers reposé(s), 0 hôte(s) contacté(s) pour information\n" in rendre_texte(data)


@pytest.mark.parametrize("texte", ["Rejeter tous les cookies", "Refuser tous", "Nécessaires uniquement",
                                   "Utiliser uniquement les cookies nécessaires", "Decline"])
def test_R2_libelles_de_refus_ajoutes(texte):
    from scanner_boutique import catalogue
    assert catalogue.est_libelle_refus(texte) and not catalogue.est_libelle_acceptation(texte)
