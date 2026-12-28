"""V3.0 : classement des observations en trouvailles (fonctions pures, sans navigateur).

`Observation` est ce que le navigateur relève ; `construire_scan` en fait le scan.json de la V3.0. Ces tests couvrent
les règles de domaine, de cookies, de tri et d'accès que les boutiques factices ne peuvent pas toutes provoquer.
"""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from scanner_boutique.classement import (Observation, code_sortie, construire_scan,  # noqa: E402
                                         echec_scan, verifier_acces)

URL = "https://exemple.test/"
DATE = "2026-12-22T10:00:00"
MSG_REFUS = "accès refusé par la boutique"


def construire(url=URL, pays="", **kw):
    return construire_scan(url, pays, DATE, Observation(**kw))


def avant(scan):
    return scan["phases"]["avant_consentement"]


def tiers(scan):
    return [(t["type"], t.get("hote") or t["nom"], t["traceur"]) for t in avant(scan)["trouvailles"]]


# ---------- forme de scan.json (V3.0) ----------

def test_forme_du_scan_v30():
    scan = construire(shopify=True, region="FRIDF")
    assert list(scan) == ["url", "pays", "date", "acces", "plateforme", "region_mesuree",
                          "pages_visitees", "bandeau", "constats", "phases", "pixels", "resume", "erreurs", "code_sortie"]
    assert scan["url"] == URL and scan["date"] == DATE and scan["pays"] == ""
    assert scan["acces"] == "public"
    assert scan["plateforme"] == "shopify" and scan["region_mesuree"] == "FRIDF"
    assert scan["bandeau"] == {"statut": "fait", "detecte": False, "type": None, "refus_premier_niveau": None,
                               "demande_par_shopify": None, "page": None}
    assert scan["pages_visitees"] == [{"role": "accueil", "adresse": URL, "statut": "fait"}]
    assert scan["constats"] == [] and scan["erreurs"] == [] and scan["code_sortie"] == 0
    assert scan["pixels"] == {"statut": "sans_objet", "raison": "prévu en V3.2", "liste": []}
    assert list(scan["phases"]) == ["avant_consentement", "apres_refus"]
    assert scan["phases"]["apres_refus"] == {
        "statut": "impossible", "raison": "aucun bandeau détecté depuis la localisation déclarée", "trouvailles": [],
        "hotes_contactes": []}
    assert scan["resume"] == {"avant_consentement": {"traceurs_reconnus": 0, "tiers_a_identifier": 0},
                              "apres_refus": None,
                              "par_page": {"accueil": {"avant_consentement": {"traceurs_reconnus": 0, "tiers_a_identifier": 0},
                                                       "apres_refus": None}}}
    assert list(avant(scan)) == ["statut", "trouvailles", "hotes_contactes", "cookies_shopify", "cookies_autres"]
    assert avant(scan)["statut"] == "fait"


def test_plateforme_et_pays():
    assert construire(shopify=True)["plateforme"] == "shopify"
    assert construire(shopify=False)["plateforme"] == "inconnue"
    assert construire(pays="MQ")["pays"] == "MQ"


# ---------- accès : refus, boutique protégée, statuts ----------

REFUS = [
    ({"statut": 401}, MSG_REFUS), ({"statut": 403}, MSG_REFUS), ({"statut": 429}, MSG_REFUS),
    ({"titre": "Just a moment..."}, MSG_REFUS), ({"titre": "ATTENTION REQUIRED! | Cloudflare"}, MSG_REFUS),
    ({"titre": "Access Denied"}, MSG_REFUS), ({"titre": "Please Verify You Are Human"}, MSG_REFUS),
    ({"titre": "hCaptcha challenge"}, MSG_REFUS),
    ({"url_finale": "https://exemple.test/password"}, "boutique protégée"),
    ({"url_finale": "https://exemple.test/password?return_to=%2F"}, "boutique protégée"),
]


@pytest.mark.parametrize("kw,message", REFUS)
def test_acces_refuse_ou_protege_code_2_sans_trouvaille(kw, message):
    requetes = ["https://connect.facebook.net/fr_FR/fbevents.js"]
    assert verifier_acces(Observation(**kw)) == message
    scan = construire(requetes=requetes, cookies=[{"name": "_fbp", "domain": ".exemple.test"}], **kw)
    assert scan["code_sortie"] == 2 and scan["erreurs"] == [message]  # 2 prime sur 1 : ici aucune trouvaille inventée
    assert avant(scan)["statut"] == "echec" and avant(scan)["trouvailles"] == []


def test_statut_serveur_autre_que_refus_est_injoignable():
    message = verifier_acces(Observation(statut=500))
    assert message.startswith("boutique injoignable")
    assert verifier_acces(Observation(statut=404)).startswith("boutique injoignable")
    assert verifier_acces(Observation(statut=200, titre="Boutique de test")) is None


def test_echec_scan():
    scan = echec_scan(URL, "FR", DATE, "délai dépassé")
    assert scan["code_sortie"] == 2 and scan["erreurs"] == ["délai dépassé"]
    assert scan["acces"] is None  # la boutique n'a pas été ouverte
    assert scan["pays"] == "FR" and scan["plateforme"] == "" and scan["region_mesuree"] == ""
    assert avant(scan) == {"statut": "echec", "trouvailles": [], "hotes_contactes": [], "cookies_shopify": [],
                           "cookies_autres": []}
    assert scan["phases"]["apres_refus"] == {"statut": "impossible", "raison": "délai dépassé", "trouvailles": [],
                                             "hotes_contactes": []}
    assert scan["bandeau"] == {"statut": "impossible", "raison": "délai dépassé", "detecte": None, "type": None,
                               "refus_premier_niveau": None, "demande_par_shopify": None, "page": None}
    assert scan["pages_visitees"] == []  # aucune page n'a pu être observée
    assert scan["resume"] == {"avant_consentement": None, "apres_refus": None, "par_page": {}} and scan["constats"] == []
    assert list(scan) == list(construire())


# ---------- codes ----------

def test_code_sortie():
    tiers_ = [{"categorie": "tiers"}]
    autres = [{"categorie": "cmp"}, {"categorie": "bibliotheque_cdn"}]
    assert code_sortie([], []) == 0 and code_sortie(autres, []) == 0
    assert code_sortie(tiers_ + autres, []) == 1
    assert code_sortie(tiers_, ["délai dépassé"]) == 2 and code_sortie([], ["boutique protégée"]) == 2


# ---------- domaine de la boutique ----------

def hotes_tiers(**kw):
    return [t for t in avant(construire(**kw))["trouvailles"] if t["type"] == "requete"]


def test_domaine_de_la_boutique_et_sous_domaines_ne_sont_pas_des_tiers():
    scan = construire(requetes=["https://exemple.test/a.js", "https://www.exemple.test/b.js",
                                "https://cdn.exemple.test:8443/c.js", "HTTPS://EXEMPLE.TEST/d.js"])
    assert avant(scan)["trouvailles"] == [] and scan["code_sortie"] == 0
    assert avant(scan)["hotes_contactes"] == ["cdn.exemple.test", "exemple.test", "www.exemple.test"]


@pytest.mark.parametrize("hote", ["exemple.test.evil.example", "notexemple.test", "exemple.test.example"])
def test_un_hote_qui_ressemble_a_la_boutique_est_un_tiers(hote):
    trouvailles = hotes_tiers(requetes=[f"https://{hote}/x.js"])
    assert [(t["hote"], t["traceur"], t["categorie"]) for t in trouvailles] == [(hote, "tiers non identifié", "tiers")]


def test_www_de_l_url_saisie_et_hote_final_apres_redirection():
    assert hotes_tiers(url="https://www.exemple.test/", requetes=["https://exemple.test/a.js"]) == []
    final = "https://www.boutique-finale.test/"
    assert hotes_tiers(url_finale=final, requetes=["https://www.boutique-finale.test/a.js",
                                                  "https://cdn.boutique-finale.test/b.js"]) == []


# ---------- requêtes : classement, une trouvaille par hôte, url minimale ----------

def test_categories_des_requetes():
    scan = construire(requetes=[
        "https://cdn.shopify.com/a.js", "https://checkout.shopifycloud.com/b.js", "https://shop.app/c.js",
        "https://code.jquery.com/jquery.min.js", "https://cdn.cookielaw.org/otSDKStub.js",
        "https://connect.facebook.net/fr_FR/fbevents.js", "https://tracker.inconnu.example/t.js"])
    par_hote = {t["hote"]: (t["traceur"], t["categorie"]) for t in avant(scan)["trouvailles"]}
    assert par_hote == {
        "code.jquery.com": ("jQuery", "bibliotheque_cdn"), "cdn.cookielaw.org": ("OneTrust", "cmp"),
        "connect.facebook.net": ("Meta Pixel", "tiers"), "tracker.inconnu.example": ("tiers non identifié", "tiers")}
    assert scan["code_sortie"] == 1
    assert avant(scan)["hotes_contactes"] == sorted(
        ["cdn.shopify.com", "checkout.shopifycloud.com", "shop.app", "code.jquery.com", "cdn.cookielaw.org",
         "connect.facebook.net", "tracker.inconnu.example"])


def test_une_trouvaille_par_hote_avec_la_plus_petite_url_sans_requete():
    scan = construire(requetes=["https://connect.facebook.net/tr/z.js?id=1&x=1",
                                "https://connect.facebook.net/en_US/fbevents.js?v=2",
                                "https://connect.facebook.net/en_US/fbevents.js?v=1"])
    assert avant(scan)["trouvailles"] == [{"type": "requete", "hote": "connect.facebook.net",
                                          "url": "https://connect.facebook.net/en_US/fbevents.js",
                                          "traceur": "Meta Pixel", "categorie": "tiers", "pages": ["accueil"]}]


def test_sans_trouvaille_cmp_ou_cdn_le_code_reste_0():
    scan = construire(requetes=["https://code.jquery.com/j.js", "https://cdn.cookielaw.org/o.js"])
    assert scan["code_sortie"] == 0 and {t["categorie"] for t in avant(scan)["trouvailles"]} == {
        "bibliotheque_cdn", "cmp"}


# ---------- cookies ----------

def cookies(*couples):
    return [{"name": n, "domain": d} for n, d in couples]


def test_cookie_de_catalogue_nomme_son_traceur_meme_sur_un_domaine_tiers():
    scan = construire(cookies=cookies(("_fbp", ".exemple.test"), ("_ga_ABC123XYZ", ".exemple.test"),
                                      ("__kla_id", ".tracker.inconnu.example")))
    assert avant(scan)["trouvailles"] == [
        {"type": "cookie", "nom": "__kla_id", "domaine": ".tracker.inconnu.example", "traceur": "Klaviyo",
         "categorie": "tiers", "pages": ["accueil"]},
        {"type": "cookie", "nom": "_fbp", "domaine": ".exemple.test", "traceur": "Meta Pixel", "categorie": "tiers",
         "pages": ["accueil"]},
        {"type": "cookie", "nom": "_ga_ABC123XYZ", "domaine": ".exemple.test", "traceur": "Google Analytics",
         "categorie": "tiers", "pages": ["accueil"]}]
    assert scan["code_sortie"] == 1


def test_cookie_inconnu_sur_domaine_tiers_est_un_tiers_non_identifie():
    scan = construire(cookies=cookies(("uid", ".tracker.inconnu.example")))
    assert avant(scan)["trouvailles"] == [{"type": "cookie", "nom": "uid", "domaine": ".tracker.inconnu.example",
                                          "traceur": "tiers non identifié", "categorie": "tiers", "pages": ["accueil"]}]
    assert scan["code_sortie"] == 1


def test_cookie_inconnu_de_la_boutique_va_dans_cookies_autres_sans_code_1():
    scan = construire(cookies=cookies(("theme_pref", ".exemple.test"), ("_gat", "exemple.test"),
                                      ("x", ".www.exemple.test")))
    assert avant(scan)["trouvailles"] == [] and scan["code_sortie"] == 0
    assert avant(scan)["cookies_autres"] == [{"nom": "_gat", "domaine": "exemple.test"},
                                             {"nom": "theme_pref", "domaine": ".exemple.test"},
                                             {"nom": "x", "domaine": ".www.exemple.test"}]


def test_cookies_shopify_listes_a_part_sans_code_1():
    noms = ["_shopify_y", "_shop_app_cart", "cart", "cart_currency", "localization", "_tracking_consent"]
    scan = construire(cookies=cookies(*[(n, ".exemple.test") for n in noms]))
    assert avant(scan)["trouvailles"] == [] and avant(scan)["cookies_autres"] == [] and scan["code_sortie"] == 0
    assert [c["nom"] for c in avant(scan)["cookies_shopify"]] == sorted(noms)
    assert all(c["domaine"] == ".exemple.test" for c in avant(scan)["cookies_shopify"])


# ---------- déterminisme : tri indépendant de l'ordre d'arrivée ----------

def test_sortie_independante_de_l_ordre_d_arrivee_et_triee():
    requetes = ["https://static.klaviyo.com/k.js", "https://bat.bing.com/bat.js", "https://connect.facebook.net/f.js",
                "https://cdn.shopify.com/t.js", "https://code.jquery.com/j.js"]
    cks = cookies(("_ga", ".exemple.test"), ("theme_pref", ".exemple.test"), ("_fbp", ".exemple.test"),
                  ("cart", ".exemple.test"), ("_clck", ".exemple.test"))
    a = construire(requetes=requetes, cookies=cks)
    b = construire(requetes=requetes[::-1], cookies=cks[::-1])
    assert a == b
    assert tiers(a) == [("cookie", "_clck", "Microsoft Clarity"), ("cookie", "_fbp", "Meta Pixel"),
                        ("cookie", "_ga", "Google Analytics"), ("requete", "bat.bing.com", "Microsoft Ads"),
                        ("requete", "code.jquery.com", "jQuery"), ("requete", "connect.facebook.net", "Meta Pixel"),
                        ("requete", "static.klaviyo.com", "Klaviyo")]
    assert avant(a)["hotes_contactes"] == sorted(avant(a)["hotes_contactes"])
