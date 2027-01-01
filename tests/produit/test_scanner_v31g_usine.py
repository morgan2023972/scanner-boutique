"""V3.1g : règles SG1 et SG2 étendues aux fichiers v31g, textes du README et de CLAUDE.md."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31g_*.py"))
APPELS_NAVIGATEUR = {"lancer", "visiter", "rejouer", "enregistrer"}


def lire(nom):
    return re.sub(r"\s+", " ", (ROOT / nom).read_bytes().decode("utf-8"))


def test_SG1_aucun_test_n_ouvre_le_reseau_ni_playwright_directement():
    assert len(FICHIERS) == 2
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


def test_readme_dit_les_deux_scenarios_et_leurs_limites():
    utilisation, limites = lire("README.md").split("## Utilisation", 1)[1].split("## Limites connues", 1)
    for attendu in ("--sans-acceptation", "apres_acceptation", "apres_retrait", "cookies_restants", "pages_non_vues",
                    "aucun_moyen_changer_avis", "refus global absent des réglages", "navigateur neuf"):
        assert attendu in utilisation, attendu
    for attendu in ("décocher des cases", "cherché sur l'accueil seulement", "n'est pas refait après l'accord",
                    "compte comme une vraie visite"):
        assert attendu in limites, attendu
    assert "pas de phase « accepter »" not in limites


def test_les_identifiants_de_reouverture_ont_leur_source():
    from scanner_boutique import catalogue
    assert catalogue.REGLAGES_IDS == {"ot-sdk-btn-floating"} and catalogue.REGLAGES_ANCRES == {"#reopenBanner"}
    sources = lire("README.md").split("## Sources du catalogue", 1)[1]
    for nom in (*catalogue.REGLAGES_IDS, *catalogue.REGLAGES_ANCRES):
        assert f"`{nom}`" in sources


def test_regle_de_CLAUDE_md():
    produit = lire("CLAUDE.md").split("## Produit", 1)[1]
    assert "celui de l'acceptation" in produit and "celui qui rouvre les réglages" in produit
    assert "jamais une fonction cachée de la boutique" in produit
