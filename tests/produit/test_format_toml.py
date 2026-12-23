"""Recette « ajouter un format » : TOML (.toml) reconnu par le produit témoin `exemple`.

Étant donné un dossier avec des fichiers .toml (casse quelconque), quand on lance `python -m exemple <dossier> --json`,
alors ils sont listés au format « TOML » et le code est 0.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def lancer(*args):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    p = subprocess.run([sys.executable, "-m", "exemple", *map(str, args)], capture_output=True, env=env)
    return p.returncode, p.stdout.decode("utf-8").replace("\r\n", "\n")


def test_toml_reconnu_code_0(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    for nom in ("a.toml", "B.TOML"):
        (d / nom).write_bytes(b'cle = "valeur"\n')
    code, out = lancer(d, "--json")
    assert code == 0
    data = json.loads(out)
    assert {(f["fichier"], f["format"]) for f in data["fichiers"]} == {("a.toml", "TOML"), ("B.TOML", "TOML")}
