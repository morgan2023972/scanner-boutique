"""V3.1d : règles SG1 et SG2 étendues aux fichiers v31d, textes validés du README et de CLAUDE.md (PD1, PD2)."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31d_*.py"))
APPELS_NAVIGATEUR = {"lancer", "lancer_brut", "scan", "rejouer", "trois_fois", "enregistrer"}
PD1 = ("Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier vide, sans rien ajouter au "
       "panier ni passer commande. Les traceurs qui ne se déclenchent qu'au paiement, après un ajout au panier, dans le "
       "compte client ou sur d'autres pages ne sont pas couverts.")
PD2 = ("après un refus, un rechargement de l'accueil, puis la collection, la fiche produit et le panier, chacune ouverte "
       "une fois")


def lire(nom):
    return re.sub(r"\s+", " ", (ROOT / nom).read_bytes().decode("utf-8"))


def section(titre):
    texte = (ROOT / "README.md").read_bytes().decode("utf-8")
    m = re.search(rf"^## {re.escape(titre)}\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    assert m, titre
    return re.sub(r"\s+", " ", m.group(1))


def test_SG1_aucun_test_n_ouvre_le_reseau_ni_playwright_directement():
    assert len(FICHIERS) == 3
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


def test_PD1_phrase_reprise_par_le_rapport_et_la_video():
    limites = section("Limites connues")
    assert PD1 in limites and "Une seule page est visitée" not in limites


def test_PD2_regle_de_CLAUDE_md():
    produit = lire("CLAUDE.md").split("## Produit", 1)[1]
    assert PD2 in produit and "un seul rechargement" not in produit


def test_readme_options_et_format():
    utilisation = section("Utilisation")
    for attendu in ("--page-collection", "--page-produit", "--observation-courte", "pages_visitees", "par_page", "sans_objet",
                    "aucune fiche produit trouvée", "visite incomplète", "90 Mo", "où il est apparu", "rouverte"):
        assert attendu in utilisation, attendu
