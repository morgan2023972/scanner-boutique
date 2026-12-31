"""scanner-boutique video <donnees.json> <sortie.mp4> [--voix DOSSIER]
scanner-boutique video <donnees.json> --images DOSSIER

Vidéo du rapport client, fabriquée en local à partir des données video-v1 ; aucun accès au réseau.
Codes : 0 vidéo écrite ; 2 vidéo impossible (une vidéo précédente reste intacte).
"""
import argparse
from pathlib import Path

from scanner_boutique.video import donnees, fabrication, scenario

FICTIF = "ESSAI, DONNÉES FICTIVES"


def parser():
    ap = argparse.ArgumentParser(prog="scanner-boutique video", description="Fabrique la vidéo du rapport client (MP4).")
    ap.add_argument("donnees", help="données video-v1 (JSON)")
    ap.add_argument("sortie", nargs="?", help="vidéo à écrire (.mp4)")
    ap.add_argument("--voix", metavar="DOSSIER", help="phrases enregistrées, une par fichier <clé>.wav (48 kHz, mono, 16 bits)")
    ap.add_argument("--images", metavar="DOSSIER", help="écrit une image de contrôle par plan au lieu de la vidéo")
    return ap


def executer(argv, ecrire, avertir, erreur):
    """Code de sortie ; `ecrire`, `avertir` et `erreur` sont les sorties de cli.py."""
    ap = parser()
    try:
        args = ap.parse_args(argv)
        if (args.sortie is None) == (args.images is None):
            ap.error("donnez la vidéo à écrire, ou --images DOSSIER")
        if args.sortie and Path(args.sortie).suffix.lower() != ".mp4":
            ap.error("la vidéo à écrire doit finir par .mp4")
    except SystemExit as sortie:
        return sortie.code if isinstance(sortie.code, int) else 2
    try:
        d = donnees.lire(args.donnees)
        plans = scenario.plans(d)
        coin = FICTIF if d["fictif"] else ""
        if args.images:
            trop = fabrication.images(plans, coin, args.images)
            ecrire(f"{Path(args.images).name} : {len(plans)} images\n")
        else:
            if not Path(args.sortie).parent.is_dir():
                return erreur(f"dossier introuvable pour {Path(args.sortie).name}")
            fabrication.ffmpeg()
            bande = None
            if args.voix:
                voulues = [p["cle"] for p in plans]
                bande, manquantes = fabrication.poser_voix(plans, args.voix)
                if manquantes:
                    avertir("voix incomplète, sous-titres seuls. Il manque : " + ", ".join(manquantes))
                for voulue, p in zip(voulues, plans):
                    if p["cle"] != voulue:
                        avertir(f"phrase {voulue} pas encore enregistrée, remplacée par {p['cle']}")
            duree, trop = fabrication.fabriquer(plans, coin, args.sortie, bande)
            secondes = f"{duree:.1f}".replace(".", ",")
            ecrire(f"{Path(args.sortie).name} : {secondes} s, {len(plans)} plans, "
                   + ("avec la voix\n" if bande else "sous-titres seuls\n"))
        if trop:
            avertir("texte qui déborde : " + " ; ".join(trop))
        return 0
    except (donnees.DonneesInvalides, fabrication.ErreurVideo) as e:
        return erreur(str(e))
    except KeyboardInterrupt:
        return erreur("vidéo interrompue")
