"""V3.0 RC : contrat rapport.json (format rapport-v1) partagé avec l'analyseur de thème.

RC6 : tests/fixtures/contrat-rapport-v1/ est la copie à l'identique des 8 fichiers de l'analyseur (commit 18524de) ;
leurs empreintes SHA-256 sont vérifiées ici et, du côté de l'analyseur, par les mêmes valeurs. Le rapport.json écrit
par le scanner est jugé par les règles de CONTRAT.md réécrites dans contrat_rapport.py, pas par le code du produit.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

from boutiques import DATE, scan
from contrat_rapport import code_global, valider

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

REF = ROOT / "tests" / "fixtures" / "contrat-rapport-v1"
URL = "https://exemple.test/"
navigateur = pytest.mark.navigateur
HASHES = {
    "CONTRAT.md": "440085e567498ff5074e169f9bfb3d62481e5d132f77d44b53cd872e172f4f12",
    "statique/rapport.json": "03d9f29e1c8e0e1bc3a79d80a59bf1ed0f9b1d00847bd25777867ce7af2e64f6",
    "statique/analyse.json": "738ae0861118dda4967d2e073f7aa7450bb561b1244e1b88a0e07bff28526a90",
    "dynamique/rapport.json": "933b097ddb74572146c56f4474037037947bb6d491045b7613e6fe2fa747d4d8",
    "dynamique/scan.json": "46d72cf485e3c012c9fa7420625c4f9351b1bd0e8126451ea147513482a8c5d9",
    "fusionne/rapport.json": "9aeb93757328f0cd1cefdf358c9976f02fc4d160073fb8041aeeab759ad8fce9",
    "fusionne/analyse.json": "738ae0861118dda4967d2e073f7aa7450bb561b1244e1b88a0e07bff28526a90",
    "fusionne/scan.json": "46d72cf485e3c012c9fa7420625c4f9351b1bd0e8126451ea147513482a8c5d9",
}
SOURCE_DYNAMIQUE = {"type": "dynamique", "version_outil": "0.1.0", "url": "https://exemple.fr/", "pays": "FR",
                    "code_sortie": 1, "fichier": "scan.json"}


def instantane(dossier):
    """Octets de chaque fichier du dossier (None s'il n'existe pas) : preuve que rien n'a été écrit."""
    d = Path(dossier)
    if not d.exists():
        return None
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*")) if p.is_file()}


def sans_navigateur(monkeypatch):
    from scanner_boutique import navigateur as nav

    def interdit(*args, **kwargs):
        raise AssertionError("un navigateur a été ouvert")

    monkeypatch.setattr(nav, "observer", interdit)


# ---------- RC6 : les fixtures du contrat et les règles ----------

@pytest.mark.parametrize("rel,empreinte", sorted(HASHES.items()))
def test_RC6_empreintes_sha256_des_fixtures(rel, empreinte):
    assert hashlib.sha256((REF / rel).read_bytes()).hexdigest() == empreinte


def test_RC6_les_trois_dossiers_de_reference_respectent_les_regles():
    for dossier in ("statique", "dynamique", "fusionne"):
        assert valider(REF / dossier) == [], dossier
    assert code_global(json.loads((REF / "fusionne" / "rapport.json").read_bytes())) == 1


def test_RC6_un_type_inconnu_n_est_pas_une_erreur_de_forme(tmp_path):
    d = tmp_path / "r"
    shutil.copytree(REF / "fusionne", d)
    rapport = json.loads((d / "rapport.json").read_bytes())
    rapport["sources"].append({"type": "autre", "version_outil": "1", "code_sortie": 0, "fichier": "analyse.json"})
    (d / "rapport.json").write_bytes(json.dumps(rapport).encode("utf-8"))
    assert valider(d) == []


def modifier(f):
    def faire(rapport):
        f(rapport)
        return rapport
    return faire


MUTATIONS = {
    "format": modifier(lambda r: r.update(format="rapport-v2")),
    "date absente": modifier(lambda r: r.pop("date")),
    "sources vides": modifier(lambda r: r.update(sources=[])),
    "code texte": modifier(lambda r: r["sources"][1].update(code_sortie="1")),
    "code décimal": modifier(lambda r: r["sources"][1].update(code_sortie=1.0)),
    "code booléen": modifier(lambda r: r["sources"][1].update(code_sortie=True)),
    "code hors 0 1 2": modifier(lambda r: r["sources"][1].update(code_sortie=3)),
    "fichier remontant": modifier(lambda r: r["sources"][1].update(fichier="../scan.json")),
    "fichier dans un sous-dossier": modifier(lambda r: r["sources"][1].update(fichier="a/scan.json")),
    "fichier avec antislash": modifier(lambda r: r["sources"][1].update(fichier="a\\scan.json")),
    "fichier avec deux-points": modifier(lambda r: r["sources"][1].update(fichier="C:scan.json")),
    "fichier absolu": modifier(lambda r: r["sources"][1].update(fichier="/scan.json")),
    "pays absent": modifier(lambda r: r["sources"][1].pop("pays")),
    "deux sources dynamiques": modifier(lambda r: r["sources"].append(dict(r["sources"][1]))),
}


@pytest.mark.parametrize("nom", sorted(MUTATIONS))
def test_RC6_les_regles_refusent_un_rapport_qui_viole_le_contrat(tmp_path, nom):
    d = tmp_path / "r"
    shutil.copytree(REF / "fusionne", d)
    rapport = MUTATIONS[nom](json.loads((d / "rapport.json").read_bytes()))
    (d / "rapport.json").write_bytes(json.dumps(rapport).encode("utf-8"))
    assert valider(d) != []


# ---------- RC1 : dossier neuf ----------

def attendu_rc1(version):
    return {"format": "rapport-v1", "client": "Client Exemple", "boutique": "exemple.fr", "date": DATE,
            "sources": [{"type": "dynamique", "version_outil": version, "url": "https://exemple.fr/", "pays": "FR",
                         "code_sortie": 1, "fichier": "scan.json"}]}


@navigateur
def test_RC1_dossier_neuf_contient_rapport_json_et_scan_json(tmp_path):
    from scanner_boutique import __version__
    cible = tmp_path / "rapport"
    r, data = scan("riche", "--rapport", str(cible), "--client", "Client Exemple", "--boutique", "exemple.fr",
                   "--pays", "FR")
    assert r.code == 1, r.err
    assert sorted(p.name for p in cible.iterdir()) == ["rapport.json", "scan.json"]
    assert valider(cible) == []
    brut = (cible / "rapport.json").read_bytes()
    rapport = json.loads(brut.decode("utf-8"))
    assert rapport == attendu_rc1(__version__) and code_global(rapport) == 1
    assert list(rapport["sources"][0]) == ["type", "version_outil", "url", "pays", "code_sortie", "fichier"]
    assert brut == (json.dumps(rapport, ensure_ascii=False, indent=2) + "\n").encode("utf-8")  # UTF-8, LF, 2 espaces
    assert (cible / "scan.json").read_bytes() == r.out.encode("utf-8") and data["pays"] == "FR"


@navigateur
def test_RC1_dossier_existant_vide_et_sortie_texte(tmp_path):
    from boutiques import RAPIDE, lancer
    cible = tmp_path / "rapport"
    cible.mkdir()
    r = lancer("riche", *RAPIDE, "--rapport", str(cible), "--client", "Client Exemple", "--boutique", "exemple.fr")
    assert r.code == 1 and r.out.startswith("[avant_consentement]")
    assert sorted(p.name for p in cible.iterdir()) == ["rapport.json", "scan.json"] and valider(cible) == []
    assert json.loads((cible / "rapport.json").read_bytes())["sources"][0]["pays"] == ""


def test_RC1_la_version_de_l_outil_est_celle_du_paquet():
    import tomllib
    from scanner_boutique import __version__
    assert __version__ == tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


# ---------- RC2 : rapport déjà créé par l'analyseur ----------

@navigateur
def test_RC2_ajoute_sa_source_sans_toucher_la_source_statique_ni_analyse_json(tmp_path):
    cible = tmp_path / "rapport"
    shutil.copytree(REF / "statique", cible)
    analyse = (cible / "analyse.json").read_bytes()
    r, _ = scan("riche", "--rapport", str(cible), "--pays", "FR")
    assert r.code == 1, r.err
    assert (cible / "rapport.json").read_bytes() == (REF / "fusionne" / "rapport.json").read_bytes()
    assert (cible / "analyse.json").read_bytes() == analyse == (REF / "statique" / "analyse.json").read_bytes()
    assert (cible / "scan.json").read_bytes() == r.out.encode("utf-8")
    assert sorted(p.name for p in cible.iterdir()) == ["analyse.json", "rapport.json", "scan.json"]
    assert valider(cible) == []


@navigateur
def test_RC2_client_et_boutique_identiques_a_ceux_du_rapport_sont_acceptes(tmp_path):
    cible = tmp_path / "rapport"
    shutil.copytree(REF / "statique", cible)
    r, _ = scan("riche", "--rapport", str(cible), "--pays", "FR", "--client", "Client Exemple", "--boutique",
                "exemple.fr")
    assert r.code == 1, r.err
    assert (cible / "rapport.json").read_bytes() == (REF / "fusionne" / "rapport.json").read_bytes()


# ---------- RC3 : refus avant tout navigateur, rien n'est écrit ----------

def _copie(source, *retirer):
    def faire(d):
        shutil.copytree(REF / source, d)
        for nom in retirer:
            (d / nom).unlink()
    return faire


def _statique_modifie(f):
    def faire(d):
        shutil.copytree(REF / "statique", d)
        rapport = json.loads((d / "rapport.json").read_bytes())
        f(rapport)
        (d / "rapport.json").write_bytes((json.dumps(rapport, indent=2) + "\n").encode("utf-8"))
    return faire


def _illisible(d):
    d.mkdir()
    (d / "rapport.json").write_bytes(b"{pas du json")


def _scan_existant(d):
    shutil.copytree(REF / "statique", d)
    (d / "scan.json").write_bytes(b"{}\n")


# nom du cas : (préparation du dossier, arguments en plus)
CAS_RC3 = {
    "rapport.json illisible": (_illisible, []),
    "autre format": (_statique_modifie(lambda r: r.update(format="rapport-v2")), []),
    "contrat violé (code en texte)": (_statique_modifie(lambda r: r["sources"][0].update(code_sortie="1")), []),
    "source dynamique déjà présente": (_copie("fusionne", "scan.json"), []),
    "scan.json déjà présent": (_scan_existant, []),
    "client différent": (_copie("statique"), ["--client", "Autre client"]),
    "boutique différente": (_copie("statique"), ["--boutique", "autre.fr"]),
    "dossier neuf sans --client ni --boutique": (lambda d: None, []),
    "dossier neuf sans --boutique": (lambda d: None, ["--client", "Client Exemple"]),
}


@pytest.mark.parametrize("nom", sorted(CAS_RC3))
def test_RC3_rapport_inutilisable_code_2_et_rien_n_est_ecrit(monkeypatch, capsys, tmp_path, nom):
    from scanner_boutique import cli
    sans_navigateur(monkeypatch)
    preparer, extra = CAS_RC3[nom]
    cible = tmp_path / "rapport"
    preparer(cible)
    avant = instantane(cible)
    assert cli.main([URL, "--rapport", str(cible), "--date", DATE, *extra]) == 2
    assert instantane(cible) == avant  # octets et liste des fichiers inchangés (ou dossier toujours absent)
    assert capsys.readouterr().err.startswith("erreur : ")


# ---------- R3 : échec d'accès avec --rapport, rien n'est écrit ----------

@navigateur
@pytest.mark.parametrize("boutique,options,etat", [
    ("injoignable", {}, "statique"), ("password", {}, "vide"),
    ("http-statut", {"statut": 403}, "absent"), ("defi", {"titre": "Just a moment..."}, "statique")])
def test_R3_echec_d_acces_n_ecrit_rien_dans_le_dossier_de_rapport(tmp_path, boutique, options, etat):
    cible = tmp_path / "rapport"
    if etat == "statique":
        shutil.copytree(REF / "statique", cible)
    elif etat == "vide":
        cible.mkdir()
    avant = instantane(cible)
    extra = [] if etat == "statique" else ["--client", "Client Exemple", "--boutique", "exemple.fr"]
    r, data = scan(boutique, "--rapport", str(cible), *extra, **options)
    assert r.code == 2 and r.err.startswith("erreur : ") and data["code_sortie"] == 2
    assert instantane(cible) == avant  # ni scan.json ni source ajoutée ; dossier absent : toujours absent
