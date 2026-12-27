"""V3.0 SG : aucun accès réseau dans les tests, marqueur `navigateur`, configuration du produit dans le kit.

SG1 : tout contexte du navigateur est intercepté par le Routeur de boutiques.py ; une requête hors routes.json est
abandonnée, notée, et `lancer()` échoue. SG2 : les tests qui ouvrent Chromium portent le marqueur `navigateur`
(déclaré dans tests/conftest.py) ; la CI installe Chromium par factory.toml ([tests].installations).
"""
import ast
import json
import re
import sys
import tomllib
from pathlib import Path

import pytest

import boutiques
from boutiques import RAPIDE, Routeur, lancer, lancer_brut

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

FICHIERS = sorted((ROOT / "tests" / "produit").glob("test_scanner_v30_*.py"))
APPELS_NAVIGATEUR = {"lancer", "lancer_brut", "scan"}
URL_HORS_ROUTES = "https://hors-routes.example/pixel.gif"


def lire(rel):
    return (ROOT / rel).read_bytes().decode("utf-8")


# ---------- SG1 ----------

class FausseRoute:
    def __init__(self, url):
        self.request = type("FausseRequete", (), {"url": url})()
        self.appels = []

    def abort(self, code="failed"):
        self.appels.append(("abort", code))

    def fulfill(self, **kwargs):
        self.appels.append(("fulfill", kwargs["status"] if "status" in kwargs else 200))


def test_SG1_le_routeur_abandonne_et_note_une_url_hors_routes_json():
    routeur = Routeur("non-prevue-sandbox")
    inconnue = FausseRoute(URL_HORS_ROUTES)
    routeur.gerer(inconnue)
    assert inconnue.appels == [("abort", "failed")] and routeur.non_prevues == [URL_HORS_ROUTES]
    connue = FausseRoute("https://exemple.test/")
    routeur.gerer(connue)
    assert connue.appels == [("fulfill", 200)] and routeur.non_prevues == [URL_HORS_ROUTES]


@pytest.mark.navigateur
def test_SG1_iframe_de_bac_a_sable_hors_routes_json_est_notee_et_lancer_echoue():
    r = lancer_brut("non-prevue-sandbox", "--json", *RAPIDE)
    assert r.journal["non_prevues"] == [URL_HORS_ROUTES]
    assert r.journal["installe"] is True
    assert any("/sandbox/modern/" in u for u in r.journal["demandes"])  # la demande vient bien de l'iframe
    with pytest.raises(AssertionError, match="requête non prévue : " + re.escape(URL_HORS_ROUTES)):
        lancer("non-prevue-sandbox", "--json", *RAPIDE)


def test_SG1_une_boutique_factice_ne_redirige_jamais_par_un_3xx(tmp_path, monkeypatch):
    # Playwright n'intercepte pas la requête qui suit un 3xx servi par une route : elle partirait sur le réseau.
    (tmp_path / "redirige").mkdir()
    (tmp_path / "redirige" / "routes.json").write_bytes(json.dumps(
        {"url": "https://exemple.test/", "routes": {"https://exemple.test/": {"statut": 302, "location": "/p"}}}
    ).encode("utf-8"))
    monkeypatch.setattr(boutiques, "BOUTIQUES", tmp_path)
    with pytest.raises(ValueError, match="3xx"):
        Routeur("redirige")


def test_SG1_aucun_test_n_ouvre_le_reseau_ni_playwright_directement():
    assert FICHIERS
    for f in FICHIERS:
        texte = f.read_bytes().decode("utf-8")
        assert not re.search(r"^\s*(import|from)\s+(urllib|requests|socket|http|playwright)\b", texte, re.M), f.name
        # Tout passe par boutiques.py. Les mots interdits sont construits ici pour que ce fichier ne se condamne pas.
        assert ("sync_" + "playwright") not in texte and ("lanceur" + ".py") not in texte, f.name
    assert 'context.route("**/*"' in (ROOT / "tests" / "produit" / "boutiques.py").read_bytes().decode("utf-8")


# ---------- SG2 ----------

def test_SG2_tout_test_qui_ouvre_chromium_porte_le_marqueur_navigateur():
    sans_marqueur = []
    for f in FICHIERS:
        arbre = ast.parse(f.read_bytes().decode("utf-8"))
        module_marque = any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "pytestmark" for t in n.targets)
                            and "navigateur" in ast.unparse(n.value) for n in arbre.body)
        for fonction in (n for n in ast.walk(arbre) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")):
            ouvre = any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in APPELS_NAVIGATEUR
                        for n in ast.walk(fonction))
            marque = module_marque or any("navigateur" in ast.unparse(d) for d in fonction.decorator_list)
            if ouvre and not marque:
                sans_marqueur.append(f"{f.name}::{fonction.name}")
    assert sans_marqueur == []


def test_SG2_marqueur_navigateur_declare_dans_conftest():
    assert re.search(r'addinivalue_line\("markers",\s*"navigateur:', lire("tests/conftest.py"))


def test_SG2_playwright_seule_dependance_d_execution_et_point_d_entree():
    projet = tomllib.loads(lire("pyproject.toml"))["project"]
    assert len(projet["dependencies"]) == 1 and re.match(r"playwright\b", projet["dependencies"][0])
    assert projet["name"] == "scanner-boutique" and projet["requires-python"] == ">=3.11"
    assert projet["scripts"]["scanner-boutique"] == "scanner_boutique.cli:main"
    assert projet["scripts"]["exemple"] == "exemple.cli:main"  # le témoin reste, avec ses scénarios, jusqu'en V3.1
    assert any(d.startswith("pytest-xdist") for d in projet["optional-dependencies"]["dev"])


def test_SG2_la_ci_installe_chromium_par_factory_toml():
    config = tomllib.loads(lire("factory.toml"))
    assert "python -m playwright install --with-deps chromium" in config["tests"]["installations"]
    assert "playwright" in config["tests"]["dependances_dev"]
    assert config["scenarios"]["commande"] == ["python", "-m", "scanner_boutique", "--rejouer", "{entree}/visite.har", "--pays", "FR", "--json", "--date", "2026-01-01T00:00:00"]  # V3.1 : visites enregistrées


# ---------- documentation : README et CLAUDE.md (partie Produit) ----------

def test_readme_decrit_le_scanner_et_l_exception_playwright():
    t = lire("README.md")
    for attendu in ("scanner-boutique", "--rapport", "--observation", "--delai", "rapport-v1", "scan.json",
                    "avant_consentement"):
        assert attendu in t, attendu
    limites = re.search(r"^## Limites connues\n(.*?)(?=^## |\Z)", t, re.M | re.S).group(1)
    assert "Playwright" in limites and "bibliothèque standard" in limites


def test_claude_md_partie_produit_decrit_le_scanner_sans_toucher_le_noyau():
    t = lire("CLAUDE.md")
    produit = t.split("<!-- noyau:fin -->", 1)[1]
    for attendu in ("scanner-boutique", "python -m pytest -v", "python -m scanner_boutique", "Playwright",
                    "catalogue.py", "Codes de sortie"):
        assert attendu in produit, attendu
    assert "`exemple` : produit témoin du kit" not in produit
    assert t.count("<!-- noyau:debut -->") == 1 and t.count("<!-- noyau:fin -->") == 1
