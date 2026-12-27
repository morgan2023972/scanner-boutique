"""V3.1b R3 : au rejeu, une réponse enregistrée après le refus ne sert jamais avant lui."""
import sys
from pathlib import Path

from hars import JS, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
U = "https://a.example/x.js"


def lire(tmp_path, *entrees):
    from scanner_boutique import rejeu
    return rejeu.lire(ecrire(tmp_path / "v.har", har(*entrees)))


class FausseRoute:
    def __init__(self, url):
        self.request = type("FausseRequete", (), {"url": url, "method": "GET",
                                                  "is_navigation_request": lambda self: False})()
        self.reponse = None

    def abort(self, code="failed"):
        self.reponse = "abandon"

    def fulfill(self, **kwargs):
        self.reponse = kwargs


def servir(visite):
    route = FausseRoute(U)
    visite.servir(route)
    return route.reponse if route.reponse == "abandon" else route.reponse["body"]


def test_R3_avant_le_refus_une_reponse_d_apres_n_est_pas_servie(tmp_path):
    visite = lire(tmp_path, entree("https://a.example/", "x", JS), entree(U, "apres", JS, secondes=61))
    assert servir(visite) == "abandon"
    visite.recharger()
    assert servir(visite) == b"apres"


def test_R3_apres_le_refus_une_reponse_d_avant_sert_encore(tmp_path):
    visite = lire(tmp_path, entree(U, "avant", JS))
    visite.recharger()
    assert servir(visite) == b"avant"


def test_R3_un_304_d_avant_ne_recoit_pas_le_corps_d_apres(tmp_path):
    visite = lire(tmp_path, entree(U, statut=304), entree(U, "apres", JS, secondes=61))
    assert servir(visite) == b""
