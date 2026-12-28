"""V3.0 SB : phase avant consentement, sur des boutiques factices servies par interception (Chromium)."""
import pytest

from boutiques import DATE, RAPIDE, lancer, scan

pytestmark = pytest.mark.navigateur

TRACEURS_COOKIES = {
    "_fbp": "Meta Pixel", "_ga": "Google Analytics", "_ga_ABC123XYZ": "Google Analytics", "_gcl_au": "Google Ads",
    "_ttp": "TikTok Pixel", "_uetvid": "Microsoft Ads", "_uetsid": "Microsoft Ads", "_clck": "Microsoft Clarity",
    "_clsk": "Microsoft Clarity", "_cs_c": "Contentsquare", "__kla_id": "Klaviyo"}
CMP = {"cdn.cookielaw.org": "OneTrust", "consent.cookiebot.com": "Cookiebot", "sdk.privacy-center.org": "Didomi",
       "app.usercentrics.eu": "Usercentrics", "cdn.iubenda.com": "iubenda"}
COOKIES_SHOPIFY = {"_shopify_y", "_shopify_s", "_shop_app_cart", "cart", "cart_currency", "localization",
                   "_tracking_consent"}


def avant(data):
    return data["phases"]["avant_consentement"]


def requetes(data):
    return {t["hote"]: t for t in avant(data)["trouvailles"] if t["type"] == "requete"}


def cookies(data):
    return {t["nom"]: t for t in avant(data)["trouvailles"] if t["type"] == "cookie"}


def test_SB1_requete_vers_meta_pixel_code_1():
    r, data = scan("meta-requete")
    assert r.code == 1 and data["code_sortie"] == 1
    assert avant(data)["trouvailles"] == [{
        "type": "requete", "hote": "connect.facebook.net", "url": "https://connect.facebook.net/fr_FR/fbevents.js",
        "traceur": "Meta Pixel", "categorie": "tiers", "pages": ["accueil"]}]
    assert avant(data)["statut"] == "fait"


def test_SB2_cookies_poses_par_script_nommes_par_le_catalogue_sans_requete_tierce():
    r, data = scan("cookies-script")
    assert r.code == 1
    trouves = {nom: (t["traceur"], t["categorie"], t["domaine"]) for nom, t in cookies(data).items()}
    assert trouves == {nom: (traceur, "tiers", ".exemple.test") for nom, traceur in TRACEURS_COOKIES.items()}
    assert requetes(data) == {}  # aucune requête vers un éditeur : seuls les cookies disent le traceur
    assert avant(data)["hotes_contactes"] == ["exemple.test"]


def test_SB2_bis_requetes_des_iframes_dont_le_bac_a_sable_d_un_pixel_sont_captees():
    r, data = scan("iframes")
    assert r.code == 1
    trouves = {h: (t["traceur"], t["categorie"]) for h, t in requetes(data).items()}
    assert trouves == {"bat.bing.com": ("Microsoft Ads", "tiers"),
                       "analytics.tiktok.com": ("TikTok Pixel", "tiers")}


def test_SB3_hotes_shopify_boutique_cdn_et_cmp_ne_sont_pas_des_tiers():
    r, data = scan("shopify-cmp-cdn")
    assert r.code == 0, r.err
    assert {t["categorie"] for t in avant(data)["trouvailles"]} == {"bibliotheque_cdn", "cmp"}
    trouves = {h: (t["traceur"], t["categorie"]) for h, t in requetes(data).items()}
    assert trouves == {"code.jquery.com": ("jQuery", "bibliotheque_cdn"),
                       **{h: (nom, "cmp") for h, nom in CMP.items()}}
    hotes = set(avant(data)["hotes_contactes"])
    assert {"cdn.shopify.com", "checkout.shopifycloud.com", "shop.app", "monorail-edge.shopifysvc.com",
            "exemple.test"} <= hotes
    assert avant(data)["cookies_shopify"] == [] and avant(data)["cookies_autres"] == []


def test_SB4_hote_absent_du_catalogue_est_un_tiers_non_identifie():
    r, data = scan("hote-inconnu")
    assert r.code == 1
    assert requetes(data)["tracker.inconnu.example"]["traceur"] == "tiers non identifié"
    assert requetes(data)["tracker.inconnu.example"]["categorie"] == "tiers"
    # Le cookie posé par la réponse de cet hôte est lui aussi un tiers non identifié, nommé sur son domaine.
    assert cookies(data)["uid"]["traceur"] == "tiers non identifié"
    assert cookies(data)["uid"]["domaine"].lstrip(".") == "tracker.inconnu.example"


def test_SB5_cookies_propres_a_shopify_listes_a_part_sans_code_1():
    r, data = scan("cookies-shopify")
    assert r.code == 0, r.err
    noms = [c["nom"] for c in avant(data)["cookies_shopify"]]
    assert set(noms) == COOKIES_SHOPIFY and noms == sorted(noms)
    assert all(c["domaine"] == ".exemple.test" for c in avant(data)["cookies_shopify"])
    assert avant(data)["trouvailles"] == []
    assert avant(data)["cookies_autres"] == [{"nom": "theme_pref", "domaine": ".exemple.test"}]


def test_SB6_deux_lancements_donnent_des_scan_json_identiques_octet_pour_octet():
    (r1, d1), (r2, d2) = scan("riche"), scan("riche")
    assert r1.code == r2.code == 1
    assert r1.out == r2.out and r1.out.encode("utf-8") == r2.out.encode("utf-8")
    assert r1.out.endswith("\n") and "\r" not in r1.out and d1["date"] == DATE
    trouvailles = avant(d1)["trouvailles"]
    cles = [(t["type"], t.get("hote") or t["nom"], t.get("domaine", "")) for t in trouvailles]
    assert cles == sorted(cles)
    assert avant(d1)["hotes_contactes"] == sorted(set(avant(d1)["hotes_contactes"]))
    assert {t["traceur"] for t in trouvailles} >= {"Meta Pixel", "Klaviyo", "Google Tag Manager", "Microsoft Ads",
                                                  "tiers non identifié", "OneTrust", "jQuery"}


def test_SB6_riche_cookies_classes_a_leur_place():
    _, data = scan("riche")
    assert {n: t["traceur"] for n, t in cookies(data).items()} == {
        "_fbp": "Meta Pixel", "_ga": "Google Analytics", "_clck": "Microsoft Clarity", "__kla_id": "Klaviyo"}
    assert [c["nom"] for c in avant(data)["cookies_shopify"]] == ["_shopify_y", "cart"]
    assert [c["nom"] for c in avant(data)["cookies_autres"]] == ["theme_pref"]


def test_SB7_pays_de_l_option_et_region_mesuree_par_shopify():
    _, data = scan("region", "--pays", "MQ")
    assert data["pays"] == "MQ" and data["region_mesuree"] == "MQ"
    _, data = scan("riche", "--pays", "FR")
    assert data["pays"] == "FR" and data["region_mesuree"] == "FRIDF"  # la région vient de Shopify, pas de --pays


def test_SB7_pays_et_region_vides_par_defaut():
    _, data = scan("sans-tiers")
    assert data["pays"] == "" and data["region_mesuree"] == ""
    _, data = scan("region")
    assert data["pays"] == "" and data["region_mesuree"] == "MQ"


def test_SB_date_par_defaut_est_celle_du_lancement():
    r = lancer("sans-tiers", "--json", "--observation", "0.5", "--delai", "10")
    import json
    date = json.loads(r.out)["date"]
    assert len(date) == 19 and date[4] == "-" and date[10] == "T" and "+" not in date and "Z" not in date
    assert RAPIDE[1] == DATE
