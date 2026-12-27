"""V3.1c : règles SG1 et SG2 étendues aux fichiers v31c, rejeu et limites dans le README."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31c_*.py"))
APPELS_NAVIGATEUR = {"scan", "rejouer", "trois_fois", "enregistrer_protegee"}


def section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return re.sub(r"\s+", " ", m.group(1))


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


def test_readme_rejeu():
    utilisation = section("Utilisation")
    for attendu in ("Au rejeu seulement", "le hasard", "dans l'ordre des demandes", "à la seconde près",
                    "--diagnostic-rejeu", "sans adresse ni contenu", ".har.partiel", "le même chemin"):
        assert attendu in utilisation, attendu


def test_readme_limites():
    limites = section("Limites connues")
    for attendu in ("juste à la fin de l'observation", "selon la seconde en cours", "dans un Worker", "très chargé"):
        assert attendu in limites, attendu
    assert "L'heure des scripts est celle du rejeu" not in limites
