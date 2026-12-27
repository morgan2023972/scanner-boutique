"""V3.1a : règles SG1 et SG2 étendues aux fichiers v31, sources et limites dans le README."""
import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31_*.py"))
APPELS_NAVIGATEUR = {"lancer", "lancer_brut", "scan", "rejouer"}


def section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return m.group(1)


def test_SG1_aucun_test_n_ouvre_le_reseau_ni_playwright_directement():
    assert len(FICHIERS) >= 5
    for f in FICHIERS:
        texte = f.read_bytes().decode("utf-8")
        assert not re.search(r"^\s*(import|from)\s+(urllib|requests|socket|http|playwright)\b", texte, re.M), f.name
        assert ("sync_" + "playwright") not in texte and ("lanceur" + ".py") not in texte, f.name


def test_SG2_tout_test_qui_ouvre_chromium_porte_le_marqueur_navigateur():
    sans_marqueur = []
    for f in FICHIERS:
        arbre = ast.parse(f.read_bytes().decode("utf-8"))
        module_marque = any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "pytestmark" for t in n.targets)
                            and "navigateur" in ast.unparse(n.value) for n in arbre.body)
        for fonction in (n for n in ast.walk(arbre) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")):
            ouvre = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in APPELS_NAVIGATEUR
                        for n in ast.walk(fonction))
            if ouvre and not module_marque and not any("navigateur" in ast.unparse(d) for d in fonction.decorator_list):
                sans_marqueur.append(f"{f.name}::{fonction.name}")
    assert sans_marqueur == []


def test_les_scenarios_caches_rejouent_une_visite_enregistree():
    # V3.1 (bascule après la V3.1c) : un scénario = entree/visite.har, rejoué hors ligne, pays et date fixés.
    config = tomllib.loads((ROOT / "factory.toml").read_bytes().decode("utf-8"))
    assert config["scenarios"]["commande"] == ["python", "-m", "scanner_boutique", "--rejouer", "{entree}/visite.har", "--pays", "FR", "--json", "--date", "2026-01-01T00:00:00"]
    # Les scénarios lancent Chromium : leur installation l'installe (le job scenarios n'exécute que cette ligne).
    assert config["scenarios"]["installation"] == "pip install . && python -m playwright install --with-deps chromium"


def test_la_partie_produit_de_claude_md_ne_parle_plus_du_temoin_en_scenarios():
    produit = (ROOT / "CLAUDE.md").read_bytes().decode("utf-8").split("<!-- noyau:fin -->", 1)[1]
    assert "ses deux scénarios cachés restent jusqu'en V3.1" not in produit
    assert "--rejouer" in produit and "--boutique-protegee" in produit


@pytest.mark.parametrize("cmp_,id_,cookies", [
    ("OneTrust", "onetrust-banner-sdk", ["OptanonConsent", "OptanonAlertBoxClosed"]),
    ("Cookiebot", "CybotCookiebotDialog", ["CookieConsent"]), ("Pandectes", "pandectes-banner", ["_pandectes_gdpr"])])
def test_chaque_bandeau_et_cookie_de_choix_a_sa_source(cmp_, id_, cookies):
    from scanner_boutique import catalogue
    assert catalogue.BANDEAUX[id_] == cmp_.lower()
    assert all(catalogue.CMP_COOKIES[c] == cmp_ for c in cookies)
    lignes = [l for l in section("Sources du catalogue").splitlines() if l.startswith("|") and l.split("|")[1].strip() == cmp_]
    assert len(lignes) == 1 and "https://" in lignes[0]
    assert all(f"`{nom}`" in lignes[0] for nom in (id_, *cookies))


def test_readme_decrit_les_options_et_les_limites():
    utilisation = section("Utilisation")
    for attendu in ("--enregistrer", "--rejouer", "--attente-bandeau", "apres_refus", "refus_absent_premier_niveau",
                    "aucun_bandeau_pays", "traceurs_reconnus"):
        assert attendu in utilisation, attendu
    limites = section("Limites connues")
    for attendu in ("Didomi", "_shopify_cmp", "second niveau", "« accepter »", "HAR", "stockage local"):
        assert attendu in limites, attendu
