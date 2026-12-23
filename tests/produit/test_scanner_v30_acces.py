"""V3.0 SA : lancement et accès. Les tests qui ouvrent Chromium portent le marqueur `navigateur` ; SA2 n'en ouvre
aucun (le navigateur est remplacé par une fonction qui échoue) et tourne donc partout."""
import json
import sys
from pathlib import Path

import pytest

from boutiques import RAPIDE, lancer, nb_demandes, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
MSG_REFUS = "accès refusé par la boutique"


def sans_navigateur(monkeypatch):
    """Remplace navigateur.observer : tout appel fait échouer le test (aucun navigateur ne doit s'ouvrir)."""
    from scanner_boutique import navigateur as nav

    def interdit(*args, **kwargs):
        raise AssertionError("un navigateur a été ouvert")

    monkeypatch.setattr(nav, "observer", interdit)


# ---------- SA1 ----------

@navigateur
def test_SA1_boutique_sans_tiers_code_0():
    r, data = scan("sans-tiers")
    assert r.code == 0, r.err
    avant = data["phases"]["avant_consentement"]
    assert avant["statut"] == "fait" and avant["trouvailles"] == []
    refus = data["phases"]["apres_refus"]
    assert refus["statut"] == "impossible" and refus["raison"] == "aucun bandeau détecté depuis la localisation déclarée"
    assert data["code_sortie"] == 0 and data["erreurs"] == [] and data["plateforme"] == "shopify"
    assert data["url"] == URL
    assert {"cdn.shopify.com", "exemple.test", "shop.app"} <= set(avant["hotes_contactes"])


def test_delais_par_defaut_45_s_et_observation_30_s():
    from scanner_boutique import cli
    args = cli.parser().parse_args([URL])
    assert args.delai == 45 and args.observation == 30 and args.pays == "" and args.json is False


# ---------- SA2 : URL invalide, aucun navigateur ----------

URLS_INVALIDES = ["ftp://exemple.test/", "C:\\boutique\\index.html", "/tmp/boutique", "exemple.test", "https://",
                  "du texte", "file:///tmp/x.html", "http:///x", ""]


@pytest.mark.parametrize("url", URLS_INVALIDES)
def test_SA2_url_invalide_code_2_sans_navigateur(monkeypatch, capsys, url):
    from scanner_boutique import cli
    sans_navigateur(monkeypatch)
    assert cli.main([url, "--date", "2026-12-22T10:00:00"]) == 2
    sortie = capsys.readouterr()
    assert sortie.out == "" and sortie.err == "erreur : URL invalide\n"


@pytest.mark.parametrize("url", ["ftp://exemple.test/", "exemple.test"])
def test_SA2_url_invalide_en_json_dit_l_echec_sans_trouvaille(monkeypatch, capsys, url):
    from scanner_boutique import cli
    sans_navigateur(monkeypatch)
    assert cli.main([url, "--json", "--date", "2026-12-22T10:00:00"]) == 2
    sortie = capsys.readouterr()
    data = json.loads(sortie.out)
    assert data["url"] == url and data["erreurs"] == ["URL invalide"] and data["code_sortie"] == 2
    assert data["phases"]["avant_consentement"]["statut"] == "echec"
    assert data["phases"]["avant_consentement"]["trouvailles"] == []
    assert sortie.err == "erreur : URL invalide\n"


def test_SA2_le_module_se_lance_et_rend_2():
    import os
    import subprocess
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
    p = subprocess.run([sys.executable, "-m", "scanner_boutique", "ftp://exemple.test/"], capture_output=True, env=env)
    assert p.returncode == 2 and p.stdout == b"" and p.stderr.decode("utf-8").strip() == "erreur : URL invalide"


# ---------- SA3 : injoignable, délai dépassé, load jamais attendu ----------

@navigateur
def test_SA3_boutique_injoignable_code_2_sans_trouvaille():
    r, data = scan("injoignable")
    assert r.code == 2 and r.err == "erreur : boutique injoignable\n"
    assert data["erreurs"] == ["boutique injoignable"] and data["code_sortie"] == 2
    avant = data["phases"]["avant_consentement"]
    assert avant["statut"] == "echec" and avant["trouvailles"] == []


@navigateur
def test_SA3_document_pas_pret_dans_le_delai_code_2():
    r, data = scan("dcl-bloque", "--delai", "1")
    assert r.code == 2 and r.err == "erreur : délai dépassé\n"
    assert data["erreurs"] == ["délai dépassé"] and data["phases"]["avant_consentement"]["trouvailles"] == []


@navigateur
def test_SA3_l_evenement_load_n_est_jamais_attendu_et_l_observation_suit_domcontentloaded():
    # L'image ne répond jamais : load n'arrive pas. L'appel tiers à 300 ms n'est capté que si l'observation continue.
    r, data = scan("load-jamais", "--observation", "1.2")
    assert r.code == 1, r.err
    trouvailles = data["phases"]["avant_consentement"]["trouvailles"]
    assert [(t["type"], t["hote"], t["traceur"]) for t in trouvailles] == [("requete", "connect.facebook.net", "Meta Pixel")]


# ---------- SA4 : refus, défi anti-robot, aucune nouvelle tentative ----------

@navigateur
@pytest.mark.parametrize("statut", [401, 403, 429])
def test_SA4_statut_de_refus_code_2_sans_nouvelle_tentative(statut):
    r, data = scan("http-statut", statut=statut)
    assert r.code == 2 and r.err == f"erreur : {MSG_REFUS}\n"
    assert data["erreurs"] == [MSG_REFUS] and data["phases"]["avant_consentement"]["trouvailles"] == []
    assert nb_demandes(r, URL) == 1


@navigateur
@pytest.mark.parametrize("titre", ["Just a moment...", "Attention Required! | Cloudflare", "ACCESS DENIED",
                                   "Please verify you are human", "Captcha"])
def test_SA4_page_de_defi_code_2_sans_nouvelle_tentative(titre):
    r, data = scan("defi", titre=titre)
    assert r.code == 2 and r.err == f"erreur : {MSG_REFUS}\n"
    assert data["erreurs"] == [MSG_REFUS] and nb_demandes(r, URL) == 1


@navigateur
def test_SA4_un_statut_serveur_est_une_boutique_injoignable():
    r, data = scan("http-statut", statut=500)
    assert r.code == 2 and data["erreurs"][0].startswith("boutique injoignable") and nb_demandes(r, URL) == 1


# ---------- SA5 : boutique protégée ----------

@navigateur
def test_SA5_boutique_protegee_par_mot_de_passe_code_2():
    r, data = scan("password")
    assert r.code == 2 and r.err == "erreur : boutique protégée\n"
    assert data["erreurs"] == ["boutique protégée"] and data["phases"]["avant_consentement"]["trouvailles"] == []


@navigateur
def test_options_de_duree_reglables_pour_la_suite():
    # Les durées de test (RAPIDE) suffisent : une boutique saine rend 0 en moins de 30 s d'observation.
    assert RAPIDE[RAPIDE.index("--observation") + 1] == "0.5"
    r = lancer("sans-tiers", *RAPIDE)
    assert r.code == 0 and r.out.endswith("\n")
