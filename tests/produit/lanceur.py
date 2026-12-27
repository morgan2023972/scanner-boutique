"""Lance scanner_boutique.cli.main contre une boutique factice (aide des tests, ce n'est pas un test).

Usage : python lanceur.py <boutique> <journal.json> [--statut N] [--titre T] -- <arguments du scanner>
L'URL de départ est celle de routes.json. Les contextes du navigateur passent par le Routeur de boutiques.py ;
le journal (demandes, requêtes non prévues, contexte intercepté ou non) est écrit à la fin, même en cas d'erreur.
"""
import argparse
import json
import sys
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI), str(ICI.parents[1] / "src")]

from boutiques import Routeur  # noqa: E402


def main(argv):
    i = argv.index("--")
    ap = argparse.ArgumentParser()
    ap.add_argument("boutique")
    ap.add_argument("journal")
    ap.add_argument("--statut", type=int)
    ap.add_argument("--titre")
    options = ap.parse_args(argv[:i])
    routeur = Routeur(options.boutique, statut=options.statut, titre=options.titre)
    code = 99
    try:
        from scanner_boutique import cli
        code = cli.main([routeur.url, *argv[i + 1:]], preparer_contexte=routeur.installer)
    finally:
        Path(options.journal).write_bytes(json.dumps(
            {"demandes": routeur.demandes, "non_prevues": routeur.non_prevues, "envois": routeur.envois,
             "installe": routeur.installe},
            ensure_ascii=False).encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
