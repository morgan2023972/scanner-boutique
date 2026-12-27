"""V3.1b : règles SG1 et SG2 étendues aux fichiers v31b, sources, usage limité et limites dans le README."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31b_*.py"))
APPELS_NAVIGATEUR = {"lancer", "lancer_brut", "scan"}


def section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return m.group(1)


def test_SG1_aucun_test_n_ouvre_le_reseau_ni_playwright_directement():
    assert len(FICHIERS) == 4
    for f in FICHIERS:
        texte = f.read_bytes().decode("utf-8")
        assert not re.search(r"^\s*(import|from)\s+(urllib\.request|requests|socket|http|playwright)\b", texte, re.M), f.name
        assert ("sync_" + "playwright") not in texte and ("lanceur" + ".py") not in texte, f.name


def test_SG2_tout_test_qui_ouvre_chromium_porte_le_marqueur_navigateur():
    sans_marqueur = []
    for f in FICHIERS:
        arbre = ast.parse(f.read_bytes().decode("utf-8"))
        for fonction in (n for n in ast.walk(arbre) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")):
            ouvre = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in APPELS_NAVIGATEUR
                        for n in ast.walk(fonction))
            if ouvre and not any("navigateur" in ast.unparse(d) for d in fonction.decorator_list):
                sans_marqueur.append(f"{f.name}::{fonction.name}")
    assert sans_marqueur == []


def test_readme_sources_du_bandeau_natif_et_des_cookies_d_acces():
    sources = section("Sources du catalogue")
    ligne = next(l for l in sources.splitlines() if l.startswith("| Bandeau natif Shopify |"))
    for attendu in ("27/12/2026", "`shopify-pc__banner`", "`shopify-pc__banner__btn-decline`",
                    "`shopify-pc__banner__btn-accept`"):
        assert attendu in ligne, attendu
    assert "`storefront_digest`" in sources and "`_shopify_essential`" in sources and "storefront-session.ts" in sources


def test_readme_usage_limite_du_mot_de_passe_et_commande_powershell():
    utilisation = section("Utilisation")
    for attendu in ("--boutique-protegee", "SCANNER_MOT_DE_PASSE", "SCANNER_BOUTIQUE_DEV", "Read-Host",
                    "Remove-Item Env:SCANNER_MOT_DE_PASSE", "ne jamais demander son mot de passe à un client",
                    '"acces"', "mot_de_passe", "shopify_natif", "traceurs distincts"):
        assert attendu in utilisation, attendu


def test_readme_limites():
    limites = section("Limites connues")
    for attendu in ("_shopify_essential", "boutique de développement", "captcha"):
        assert attendu in limites, attendu
