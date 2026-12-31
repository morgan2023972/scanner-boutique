"""Vidéo du rapport client : ffmpeg vient d'un paquet facultatif (extra « video »), le scan n'en dépend pas."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _toml(nom):
    return tomllib.loads((ROOT / nom).read_text(encoding="utf-8"))


def test_ffmpeg_est_un_extra_facultatif():
    projet = _toml("pyproject.toml")["project"]
    assert any(d.startswith("imageio-ffmpeg") for d in projet["optional-dependencies"]["video"])
    assert not any("ffmpeg" in d for d in projet["dependencies"])


def test_la_ci_installe_ffmpeg():
    assert any(d.startswith("imageio-ffmpeg") for d in _toml("factory.toml")["tests"]["dependances_dev"])


def test_la_page_et_les_polices_sont_installees_avec_le_paquet():
    donnees = _toml("pyproject.toml")["tool"]["setuptools"]["package-data"]["scanner_boutique.video"]
    assert set(donnees) == {"*.html", "*.svg", "polices/*.woff2"}
