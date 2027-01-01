"""V3.1f : règles SG1 et SG2 étendues aux fichiers v31f, textes validés du README, de CLAUDE.md et de la vidéo (AD4)."""
import ast
import copy
import json
import re
import sys
from html import unescape
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v31f_*.py"))
APPELS_NAVIGATEUR = {"lancer", "visiter", "rejouer", "enregistrer"}
AVEC_AJOUT = ("Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier, après y avoir ajouté "
              "un article, sans passer commande. Les traceurs qui ne se déclenchent qu'au paiement, dans le compte client ou "
              "sur d'autres pages ne sont pas couverts.")
SANS_AJOUT = "et le panier vide, sans rien ajouter au panier ni passer commande."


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


def test_readme_dit_l_ajout_et_ses_limites():
    texte = lire("README.md")
    utilisation, limites = texte.split("## Utilisation", 1)[1].split("## Limites connues", 1)
    for attendu in ("--sans-ajout", "ajout_non_fait", '"rempli"', "bouton recouvert", "environ 4 min"):
        assert attendu in utilisation, attendu
    for attendu in (AVEC_AJOUT, "statistiques de la boutique", "`/cart/add`", "Un seul produit est essayé"):
        assert attendu in limites, attendu
    assert "rien n'est ajouté au panier" not in texte


def test_regle_de_CLAUDE_md():
    produit = lire("CLAUDE.md").split("## Produit", 1)[1]
    assert "Les seuls clics sont celui du refus et celui de l'ajout au panier" in produit
    assert "jamais le paiement" in produit and "Le seul clic est celui du refus" not in produit


# ---------- AD4 : la vidéo ----------

def nominal(**pages):
    d = json.loads((ROOT / "tests" / "fixtures" / "contrat-video-v1" / "nominal.json").read_bytes())
    d = copy.deepcopy(d)
    d["pages"].update(pages)
    return d


def portee(d):
    from scanner_boutique.video import donnees, scenario
    donnees.verifier(d)
    plan = next(p for p in scenario.plans(d) if p["cle"] == "portee")
    return re.sub(r"<[^>]+>|\s+", " ", unescape(plan["html"]).replace("’", "'").replace("\u00a0", " "))


def test_AD4_la_video_dit_l_ajout_seulement_s_il_a_eu_lieu():
    assert AVEC_AJOUT in portee(nominal(ajout=True)) and SANS_AJOUT not in portee(nominal(ajout=True))
    assert SANS_AJOUT in portee(nominal()) and "après y avoir ajouté" not in portee(nominal())


@pytest.mark.parametrize("valeur", [False, 1, "oui", None])
def test_AD4_ajout_est_vrai_ou_absent(valeur):
    from scanner_boutique.video.donnees import DonneesInvalides, verifier
    with pytest.raises(DonneesInvalides, match="pages.ajout"):
        verifier(nominal(ajout=valeur))
