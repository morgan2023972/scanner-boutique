"""V3.0 : catalogues (hôtes, noms de cookies, Shopify, CDN, CMP) et leurs sources dans le README (sans navigateur).

Les noms de traceurs et de CMP sont ceux du catalogue ; chaque traceur nommé a une ligne de source (URL https de
l'éditeur) dans la section « Sources du catalogue » du README. Ce qui n'a pas de source lue est reporté et dit.
"""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from scanner_boutique import catalogue  # noqa: E402

TRACEURS = {"Meta Pixel", "Google Analytics", "Google Ads", "Google Tag Manager", "TikTok Pixel", "Microsoft Ads",
            "Microsoft Clarity", "Contentsquare", "Klaviyo"}
COOKIES = {"_fbp": "Meta Pixel", "_ga": "Google Analytics", "_ga_ABC123XYZ": "Google Analytics",
           "_gcl_au": "Google Ads", "_ttp": "TikTok Pixel", "_uetvid": "Microsoft Ads", "_uetsid": "Microsoft Ads",
           "_clck": "Microsoft Clarity", "_clsk": "Microsoft Clarity", "_cs_c": "Contentsquare",
           "__kla_id": "Klaviyo"}
HOTES = {"connect.facebook.net": "Meta Pixel", "www.facebook.com": "Meta Pixel",
         "www.googletagmanager.com": "Google Tag Manager", "www.google-analytics.com": "Google Analytics",
         "region1.google-analytics.com": "Google Analytics", "www.googleadservices.com": "Google Ads",
         "googleads.g.doubleclick.net": "Google Ads", "analytics.tiktok.com": "TikTok Pixel",
         "bat.bing.com": "Microsoft Ads", "t.contentsquare.net": "Contentsquare", "static.klaviyo.com": "Klaviyo",
         "a.klaviyo.com": "Klaviyo"}
CMP = {"cdn.cookielaw.org": "OneTrust", "privacyportal.onetrust.com": "OneTrust", "consent.cookiebot.com": "Cookiebot",
       "sdk.privacy-center.org": "Didomi", "app.usercentrics.eu": "Usercentrics", "cdn.iubenda.com": "iubenda"}
CDN = {"code.jquery.com": "jQuery", "cdnjs.cloudflare.com": "cdnjs", "cdn.jsdelivr.net": "jsDelivr",
       "unpkg.com": "unpkg", "ajax.googleapis.com": "Google Hosted Libraries",
       "fonts.googleapis.com": "Google Fonts", "fonts.gstatic.com": "Google Fonts"}
HOTES_SHOPIFY = ["cdn.shopify.com", "checkout.shopifycloud.com", "monorail-edge.shopifysvc.com", "shop.app",
                 "exemple.myshopify.com", "cdn.shopifycdn.net", "www.shopify.com"]


def readme_section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, f"section « {titre} » absente du README"
    return m.group(1)


@pytest.mark.parametrize("cookie,traceur", sorted(COOKIES.items()))
def test_catalogue_des_noms_de_cookies(cookie, traceur):
    assert catalogue.traceur_pour_cookie(cookie) == traceur


@pytest.mark.parametrize("cookie", ["_gat", "_gaxyz", "ga", "_fbc_inconnu", "theme_pref", "FPID", "FPLC", "uid"])
def test_cookie_hors_catalogue(cookie):
    assert catalogue.traceur_pour_cookie(cookie) is None


@pytest.mark.parametrize("hote,traceur", sorted(HOTES.items()))
def test_catalogue_des_hotes_de_traceurs(hote, traceur):
    assert catalogue.traceur_pour_hote(hote) == traceur
    assert catalogue.traceur_pour_hote(hote.upper()) == traceur


@pytest.mark.parametrize("hote", ["exemple.test", "notfacebook.com", "facebook.com.evil.example", "inconnu.example"])
def test_hote_hors_catalogue_ou_hors_frontiere_de_domaine(hote):
    assert catalogue.traceur_pour_hote(hote) is None


@pytest.mark.parametrize("hote,nom", sorted(CMP.items()))
def test_catalogue_des_cmp(hote, nom):
    assert catalogue.cmp_pour_hote(hote) == nom and catalogue.traceur_pour_hote(hote) is None


@pytest.mark.parametrize("hote,nom", sorted(CDN.items()))
def test_catalogue_des_cdn_publics(hote, nom):
    assert catalogue.cdn_pour_hote(hote) == nom and catalogue.traceur_pour_hote(hote) is None


@pytest.mark.parametrize("hote", HOTES_SHOPIFY)
def test_hotes_shopify(hote):
    assert catalogue.est_hote_shopify(hote)
    assert catalogue.traceur_pour_hote(hote) is None and catalogue.cmp_pour_hote(hote) is None


def test_hote_non_shopify():
    assert not catalogue.est_hote_shopify("exemple.test") and not catalogue.est_hote_shopify("notshopify.com")


@pytest.mark.parametrize("cookie", ["_shopify_y", "_shopify_s", "_shopify_sa_p", "_shop_app_cart", "cart",
                                    "cart_currency", "localization", "_tracking_consent"])
def test_cookies_shopify(cookie):
    assert catalogue.est_cookie_shopify(cookie) and catalogue.traceur_pour_cookie(cookie) is None


@pytest.mark.parametrize("cookie", ["carte", "theme_pref", "_fbp", "shopify_y"])
def test_cookies_non_shopify(cookie):
    assert not catalogue.est_cookie_shopify(cookie)


def test_noms_de_traceurs_du_catalogue():
    assert catalogue.noms_traceurs() == TRACEURS


def test_marqueurs_anti_robot():
    for marqueur in ("just a moment", "attention required", "access denied", "verify you are human", "captcha"):
        assert marqueur in catalogue.MARQUEURS_ANTIROBOT
    assert all(m == m.lower() for m in catalogue.MARQUEURS_ANTIROBOT)


def test_suffixes_en_minuscules_et_sans_doublon_entre_categories():
    cles = [list(catalogue.TRACEURS_HOTES), list(catalogue.CMP), list(catalogue.CDN_PUBLICS),
            list(catalogue.HOTES_SHOPIFY)]
    toutes = [c for liste in cles for c in liste]
    assert all(c == c.lower() and not c.startswith(".") for c in toutes)
    assert len(toutes) == len(set(toutes))


# ---------- sources dans le README ----------

def lignes_sources():
    return [l for l in readme_section("Sources du catalogue").splitlines() if l.startswith("|")]


@pytest.mark.parametrize("traceur", sorted(TRACEURS))
def test_chaque_traceur_nomme_a_une_ligne_de_source_https(traceur):
    lignes = [l for l in lignes_sources() if l.split("|")[1].strip() == traceur]
    assert len(lignes) == 1, f"une ligne de source attendue pour {traceur}"
    assert re.search(r"https://\S+", lignes[0])


@pytest.mark.parametrize("cmp_", ["OneTrust", "Cookiebot", "Didomi", "Usercentrics", "iubenda"])
def test_chaque_cmp_a_une_ligne_de_source_https(cmp_):
    lignes = [l for l in lignes_sources() if l.split("|")[1].strip() == cmp_]
    assert len(lignes) == 1 and re.search(r"https://\S+", lignes[0])


def test_ce_qui_n_a_pas_de_source_lue_est_reporte_et_dit():
    limites = readme_section("Limites connues")
    for reporte in ("FPID", "FPLC", "Pandectes", "Consentmo"):
        assert reporte in limites, f"« {reporte} » doit figurer comme reporté dans « Limites connues »"
    assert catalogue.traceur_pour_cookie("FPID") is None and catalogue.traceur_pour_cookie("FPLC") is None
