"""V3.1e : catalogue complété (15 traceurs de l'analyseur, compléments de Google et de Clarity) et deux défauts sur Shopify.

Les numéros sont ceux des critères V3.1e. Fonctions pures, sauf `test_1_7_…`, qui ouvre une boutique factice.
"""
import ast
import re
import sys
from pathlib import Path

import pytest

from boutiques import scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from scanner_boutique import catalogue  # noqa: E402
from scanner_boutique.bandeau import Bandeau  # noqa: E402
from scanner_boutique.classement import Observation, Page, construire_scan  # noqa: E402

URL, DATE, BOUTIQUE = "https://exemple.test/", "2026-12-30T10:00:00", ".exemple.test"
INCONNU = "tiers non identifié"
STATISTIQUES, MARKETING = "Shopify (statistiques)", "Shopify (marketing)"

HOTES = {
    # 2 : les six traceurs manquants
    "s.pinimg.com": "Pinterest", "ct.pinterest.com": "Pinterest",
    "sc-static.net": "Snapchat Pixel", "tr.snapchat.com": "Snapchat Pixel",
    "www.redditstatic.com": "Reddit Pixel", "alb.reddit.com": "Reddit Pixel",
    "cdn.taboola.com": "Taboola Pixel", "trc.taboola.com": "Taboola Pixel",
    "dynamic.criteo.com": "Criteo OneTag", "static.criteo.net": "Criteo OneTag",
    "static.hotjar.com": "Hotjar", "metrics.hotjar.io": "Hotjar",
    # 3 : les traceurs reconnus en partie
    "www.clarity.ms": "Microsoft Clarity", "k.clarity.ms": "Microsoft Clarity",
    "analytics.google.com": "Google Analytics", "region1.analytics.google.com": "Google Analytics",
    "pagead2.googlesyndication.com": "Google Ads",
}
# Cookies posés au nom de la boutique.
COOKIES = {
    "_pin_unauth": "Pinterest", "_epik": "Pinterest", "_derived_epik": "Pinterest", "_pinterest_ct_ua": "Pinterest",
    "_scid": "Snapchat Pixel", "_scid_r": "Snapchat Pixel", "_sctr": "Snapchat Pixel",
    "_rdt_uuid": "Reddit Pixel",
    "t_gid": "Taboola Pixel", "trc_cookie_storage": "Taboola Pixel",
    "cto_bundle": "Criteo OneTag",
    "_hjSessionUser_1234567": "Hotjar", "_hjSession_1234567": "Hotjar",
    "FPID": "Google Analytics", "FPLC": "Google Analytics",
    "FPAU": "Google Ads", "FPGSID": "Google Ads", "FPGCLAW": "Google Ads",
    "_shopify_analytics": STATISTIQUES, "_shop_app_analytics": STATISTIQUES, "_shopify_marketing": MARKETING,
}
QUINZE = {"Meta Pixel", "Google Analytics", "Google Ads", "Google Tag Manager", "TikTok Pixel", "Microsoft Ads",
          "Microsoft Clarity", "Contentsquare", "Klaviyo", "Pinterest", "Snapchat Pixel", "Reddit Pixel", "Taboola Pixel",
          "Criteo OneTag", "Hotjar"}
NON_PUBLIQUE = "non publique (compte requis)"
# Éléments marqués d'un astérisque dans les critères, sans page de l'éditeur qui les confirme (4.2).
SANS_CONFIRMATION = ["tr.snapchat.com", "_scid_r", "alb.reddit.com", "_rdt_uuid", "criteo.net", "cto_bundle", "hotjar.com",
                     "hotjar.io", "_hjSessionUser_", "_hjSession_", "analytics.google.com"]


def cookies(*noms, domaine=BOUTIQUE):
    return [{"name": n, "domain": domaine} for n in noms]


def construire(**kw):
    return construire_scan(URL, "", DATE, Observation(**kw))


def phase(data, nom="avant_consentement"):
    return data["phases"][nom]


def nommees(data, nom="avant_consentement"):
    return {t.get("hote") or t["nom"]: (t["traceur"], t["categorie"]) for t in phase(data, nom)["trouvailles"]}


def section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return m.group(1)


# ---------- 1 : les deux défauts sur Shopify ----------

@pytest.mark.parametrize("hote", ["extensions.shopifycdn.com", "fonts.shopifycdn.com", "forms.shopifyapps.com"])
def test_1_1_hote_de_shopify_liste_sans_trouvaille(hote):
    data = construire(requetes=[f"https://{hote}/a.js"])
    assert phase(data)["hotes_contactes"] == [hote]
    assert phase(data)["trouvailles"] == [] and data["code_sortie"] == 0


@pytest.mark.parametrize("hote", ["notshopifycdn.com", "shopifycdn.com.evil.example", "notforms.shopifyapps.com.evil.example"])
def test_1_2_hote_qui_ressemble_a_shopify_reste_un_tiers(hote):
    data = construire(requetes=[f"https://{hote}/a.js"])
    assert nommees(data) == {hote: (INCONNU, "tiers")} and data["code_sortie"] == 1


@pytest.mark.parametrize("nom,traceur", [("_shopify_analytics", STATISTIQUES), ("_shop_app_analytics", STATISTIQUES),
                                         ("_shopify_marketing", MARKETING)])
def test_1_3_cookie_de_mesure_de_shopify_trouvaille_avec_sa_page(nom, traceur):
    fiche = Page("produit", URL + "products/a", avant=Observation(cookies=cookies("cart", nom)))
    data = construire(cookies=cookies("cart"), pages=[Page("accueil", URL), fiche])
    assert phase(data)["trouvailles"] == [{"type": "cookie", "nom": nom, "domaine": BOUTIQUE, "traceur": traceur,
                                          "categorie": "tiers", "pages": ["produit"]}]
    assert phase(data)["cookies_shopify"] == [{"nom": "cart", "domaine": BOUTIQUE}] and data["code_sortie"] == 1
    assert not catalogue.est_cookie_shopify(nom)


@pytest.mark.parametrize("nom,traceur", [("_shopify_analytics", STATISTIQUES), ("_shopify_marketing", MARKETING)])
def test_1_4_cookie_de_mesure_de_shopify_repose_apres_le_refus(nom, traceur):
    data = construire(bandeau=Bandeau(True, "shopify_natif", True),
                      apres=Observation(cookies=cookies(nom, "_shopify_cmp", "_shopify_essential")))
    assert phase(data)["trouvailles"] == []
    assert nommees(data, "apres_refus") == {nom: (traceur, "tiers")} and data["code_sortie"] == 1
    assert phase(data, "apres_refus")["cookies_shopify"] == [{"nom": "_shopify_essential", "domaine": BOUTIQUE}]


def test_1_5_cookies_necessaires_et_anciens_cookies_sans_alerte():
    noms = ["_shopify_essential", "_shopify_cmp", "_shop_app_essential", "cart", "cart_currency", "localization",
            "_shopify_y", "_shopify_s"]
    data = construire(cookies=cookies(*noms))
    assert phase(data)["trouvailles"] == [] and phase(data)["cookies_autres"] == [] and data["code_sortie"] == 0
    assert {c["nom"] for c in phase(data)["cookies_shopify"]} == set(noms)


@pytest.mark.parametrize("nom", ["_shopify_analytics_test", "_shopify_marketing2", "_shop_app_analytics_"])
def test_1_6_nom_proche_non_signale(nom):
    data = construire(cookies=cookies(nom))
    assert phase(data)["trouvailles"] == [] and data["code_sortie"] == 0
    assert catalogue.traceur_pour_cookie(nom) is None


@pytest.mark.navigateur
def test_1_7_sans_bandeau_en_france_code_1_et_constat():
    r, data = scan("shopify-statistiques", "--pays", "FR")
    assert r.code == 1 and data["erreurs"] == []
    assert [c["texte"] for c in data["constats"] if c["code"] == "aucun_bandeau_pays"] == ["aucun bandeau pour ce pays"]
    assert nommees(data) == {"_shopify_analytics": (STATISTIQUES, "tiers"), "_shopify_marketing": (MARKETING, "tiers")}
    assert all(t["pages"] == ["accueil"] for t in phase(data)["trouvailles"])
    assert {c["nom"] for c in phase(data)["cookies_shopify"]} == {"_shopify_essential", "_shopify_y", "_shopify_analytics_test"}
    assert "extensions.shopifycdn.com" in phase(data)["hotes_contactes"]
    assert data["resume"]["avant_consentement"] == {"traceurs_reconnus": 2, "tiers_a_identifier": 0}


# ---------- 2 et 3 : les traceurs ----------

def test_2_les_quinze_traceurs_de_l_analyseur_et_les_deux_de_shopify():
    assert catalogue.noms_traceurs() >= QUINZE | {STATISTIQUES, MARKETING}


@pytest.mark.parametrize("hote,traceur", sorted(HOTES.items()))
def test_2_1_et_3_1_adresse_nommee_code_1(hote, traceur):
    data = construire(requetes=[f"https://{hote}/a.js"])
    assert nommees(data) == {hote: (traceur, "tiers")} and data["code_sortie"] == 1


@pytest.mark.parametrize("nom,traceur", sorted(COOKIES.items()))
def test_2_2_et_3_1_cookie_de_la_boutique_nomme_code_1(nom, traceur):
    data = construire(cookies=cookies(nom))
    assert nommees(data) == {nom: (traceur, "tiers")} and data["code_sortie"] == 1
    assert phase(data)["cookies_autres"] == []


def test_2_3_un_traceur_vu_par_son_adresse_et_ses_cookies_compte_une_fois():
    adresses = ["https://s.pinimg.com/ct/core.js", "https://ct.pinterest.com/v3/"]
    fiche = Page("produit", URL + "products/a",
                 avant=Observation(requetes=adresses, cookies=cookies("_pin_unauth", "_derived_epik")))
    data = construire(requetes=adresses, cookies=cookies("_pin_unauth"), pages=[Page("accueil", URL), fiche])
    assert len(phase(data)["trouvailles"]) == 4
    assert data["resume"]["avant_consentement"] == {"traceurs_reconnus": 1, "tiers_a_identifier": 0}


@pytest.mark.parametrize("hote", ["www.pinterest.com", "i.pinimg.com", "www.reddit.com", "www.snapchat.com",  # 2.4
                                  "www.google.com", "www.google.fr",  # 3.3
                                  "googlesyndication.com.evil.example", "notcriteo.com", "notclarity.ms"])
def test_2_4_et_3_3_adresse_qui_reste_non_identifiee(hote):
    data = construire(requetes=[f"https://{hote}/a.js"])
    assert nommees(data) == {hote: (INCONNU, "tiers")} and data["code_sortie"] == 1


@pytest.mark.parametrize("nom", ["uid", "_hjautre", "_hjSession_", "_hjSessionUser_", "_scid_rx", "fpid",  # 2.5
                                 "IDE", "test_cookie"])  # 3.2
def test_2_5_et_3_2_cookie_de_la_boutique_attribue_a_personne(nom):
    data = construire(cookies=cookies(nom))
    assert phase(data)["trouvailles"] == [] and data["code_sortie"] == 0
    assert phase(data)["cookies_autres"] == [{"nom": nom, "domaine": BOUTIQUE}]


@pytest.mark.parametrize("nom", ["IDE", "test_cookie"])
@pytest.mark.parametrize("domaine,traceur", [(".doubleclick.net", "Google Ads"), ("doubleclick.net", "Google Ads"),
                                             ("ad.doubleclick.net", "Google Ads"), (".DoubleClick.net", "Google Ads"),
                                             (".notdoubleclick.net", INCONNU), (".doubleclick.net.evil.example", INCONNU)])
def test_3_1_IDE_et_test_cookie_sur_doubleclick_seulement(nom, domaine, traceur):
    data = construire(cookies=cookies(nom, domaine=domaine))
    assert nommees(data) == {nom: (traceur, "tiers")} and data["code_sortie"] == 1


def test_3_4_MUID_partage_par_clarity_et_microsoft_ads_reste_non_identifie():
    data = construire(cookies=cookies("MUID", domaine=".bing.com"))
    assert nommees(data) == {"MUID": (INCONNU, "tiers")} and data["code_sortie"] == 1


# ---------- 4 : sources ----------

def sans_source(noms):
    """Traceurs sans ligne de source valable : une seule ligne, une adresse https ; Hotjar seul peut porter NON_PUBLIQUE."""
    lignes = [l.split("|") for l in section("Sources du catalogue").splitlines() if l.startswith("|")]
    fautifs = []
    for nom in sorted(noms):
        sources = [l[2].strip() for l in lignes if l[1].strip() == nom]
        valable = len(sources) == 1 and (re.search(r"https://\S+", sources[0])
                                         or (nom == "Hotjar" and sources[0] == NON_PUBLIQUE))
        if not valable:
            fautifs.append(nom)
    return fautifs


def test_4_1_chaque_traceur_du_catalogue_a_une_ligne_de_source():
    assert sans_source(catalogue.noms_traceurs()) == []


def test_4_3_un_traceur_ajoute_sans_ligne_de_source_est_nomme(monkeypatch):
    monkeypatch.setitem(catalogue.TRACEURS_HOTES, "zorblax.example", "Zorblax Pixel")
    assert sans_source(catalogue.noms_traceurs()) == ["Zorblax Pixel"]


def test_4_2_ce_que_la_page_lue_ne_confirme_pas_est_dit():
    m = re.search(r"\*\*Dans le catalogue sans confirmation par la page lue\*\*.*?(?=\n\n|\Z)", section("Sources du catalogue"),
                  re.S)
    assert m
    assert [e for e in [*SANS_CONFIRMATION, "_uetvid", "analytics.tiktok.com"] if f"`{e}" not in m.group(0)] == []


def test_readme_ne_dit_plus_reportes_les_elements_ajoutes():
    m = re.search(r"\*\*Reportés faute de source officielle lisible\*\*.*?(?=\n- |\Z)", section("Limites connues"), re.S)
    assert m
    assert [e for e in ("FPID", "FPLC", "analytics.google.com", "Clarity") if e in m.group(0)] == []


# ---------- 5 : ce qui ne bouge pas ----------

def test_5_1_forme_des_trouvailles_inchangee():
    data = construire(requetes=["https://s.pinimg.com/ct/core.js"], cookies=cookies("_shopify_analytics"))
    assert [sorted(t) for t in phase(data)["trouvailles"]] == [
        ["categorie", "domaine", "nom", "pages", "traceur", "type"], ["categorie", "hote", "pages", "traceur", "type", "url"]]
    assert {t["categorie"] for t in phase(data)["trouvailles"]} == {"tiers"}


def test_5_2_visite_refusee_aucun_traceur_invente():
    data = construire(statut=403, requetes=["https://s.pinimg.com/ct/core.js"], cookies=cookies("_shopify_analytics", "FPID"))
    assert data["code_sortie"] == 2 and phase(data)["trouvailles"] == []


# ---------- règles SG1 et SG2 étendues à ce fichier ----------

def test_SG_ni_reseau_ni_playwright_direct_et_marqueur_navigateur():
    fichiers = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31e_*.py"))
    assert fichiers == [Path(__file__).resolve()]
    texte = fichiers[0].read_bytes().decode("utf-8")
    assert not re.search(r"^\s*(import|from)\s+(urllib\.request|requests|socket|http|playwright)\b", texte, re.M)
    sans_marqueur = [f.name for f in ast.walk(ast.parse(texte)) if isinstance(f, ast.FunctionDef) and f.name.startswith("test_")
                     and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "scan" for n in ast.walk(f))
                     and not any("navigateur" in ast.unparse(d) for d in f.decorator_list)]
    assert sans_marqueur == []
