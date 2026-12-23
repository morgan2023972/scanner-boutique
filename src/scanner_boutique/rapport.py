"""Dossier de rapport commun avec l'analyseur de thème (format rapport-v1, voir CONTRAT.md des fixtures).

`preparer` juge le dossier AVANT tout navigateur (RC3) ; `ecrire` ajoute la source « dynamique » et scan.json, sans
jamais toucher les autres fichiers (analyse.json, source statique : leurs octets restent identiques).
Écriture : UTF-8 sans BOM, LF, JSON indenté de 2 espaces, saut de ligne final.
"""
import json
import os
from pathlib import Path

from scanner_boutique import __version__

FORMAT = "rapport-v1"
FICHIER_RAPPORT = "rapport.json"
FICHIER_SCAN = "scan.json"


class ErreurRapport(Exception):
    """Dossier de rapport inutilisable : rien n'est écrit, code 2."""


def serialiser(donnees):
    return (json.dumps(donnees, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _nom_simple(nom):
    return (isinstance(nom, str) and nom != "" and not any(c in nom for c in ("/", "\\", ":"))
            and ".." not in nom and not Path(nom).is_absolute())


def _lire_valide(dossier):
    """rapport.json existant, validé selon les règles du contrat. Lève ErreurRapport."""
    try:
        rapport = json.loads((dossier / FICHIER_RAPPORT).read_bytes().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise ErreurRapport(f"{FICHIER_RAPPORT} illisible : {e}") from None
    if not isinstance(rapport, dict):
        raise ErreurRapport(f"{FICHIER_RAPPORT} n'est pas un objet JSON")
    if rapport.get("format") != FORMAT:
        raise ErreurRapport(f"{FICHIER_RAPPORT} : format {rapport.get('format')!r} au lieu de {FORMAT!r}")
    for cle in ("client", "boutique", "date"):
        if not isinstance(rapport.get(cle), str):
            raise ErreurRapport(f"{FICHIER_RAPPORT} : « {cle} » doit être une chaîne")
    sources = rapport.get("sources")
    if not isinstance(sources, list) or not sources or not all(isinstance(s, dict) for s in sources):
        raise ErreurRapport(f"{FICHIER_RAPPORT} : « sources » doit être une liste non vide d'objets")
    for source in sources:
        if not isinstance(source.get("type"), str) or not source["type"]:
            raise ErreurRapport(f"{FICHIER_RAPPORT} : une source sans « type »")
        if not isinstance(source.get("version_outil"), str):
            raise ErreurRapport(f"{FICHIER_RAPPORT} : « version_outil » doit être une chaîne")
        code = source.get("code_sortie")
        if type(code) is not int or code not in (0, 1, 2):
            raise ErreurRapport(f"{FICHIER_RAPPORT} : « code_sortie » doit être l'entier 0, 1 ou 2")
        fichier = source.get("fichier")
        if not _nom_simple(fichier):
            raise ErreurRapport(f"{FICHIER_RAPPORT} : « fichier » doit être un nom simple ({fichier!r})")
        if not (dossier / fichier).is_file():
            raise ErreurRapport(f"{FICHIER_RAPPORT} : {fichier} est absent du dossier")
        if source["type"] == "statique" and not isinstance(source.get("theme"), str):
            raise ErreurRapport(f"{FICHIER_RAPPORT} : « theme » doit être une chaîne")
        if source["type"] == "dynamique":
            for cle in ("url", "pays"):
                if not isinstance(source.get(cle), str):
                    raise ErreurRapport(f"{FICHIER_RAPPORT} : « {cle} » doit être une chaîne")
    types = [s["type"] for s in sources]
    if len(types) != len(set(types)):
        raise ErreurRapport(f"{FICHIER_RAPPORT} : plus d'une source du même type")
    return rapport


def preparer(dossier, client, boutique):
    """Contrôle le dossier avant le scan. Retourne le rapport existant, ou None pour un dossier neuf."""
    dossier = Path(dossier)
    if dossier.exists() and not dossier.is_dir():
        raise ErreurRapport(f"{dossier} n'est pas un dossier")
    if (dossier / FICHIER_SCAN).exists():
        raise ErreurRapport(f"{FICHIER_SCAN} existe déjà dans {dossier} (il n'est jamais écrasé)")
    if (dossier / FICHIER_RAPPORT).exists():
        existant = _lire_valide(dossier)
        if any(s["type"] == "dynamique" for s in existant["sources"]):
            raise ErreurRapport(f"{FICHIER_RAPPORT} contient déjà une source dynamique")
        if client is not None and client != existant["client"]:
            raise ErreurRapport(f"--client {client!r} diffère du client du rapport ({existant['client']!r})")
        if boutique is not None and boutique != existant["boutique"]:
            raise ErreurRapport(f"--boutique {boutique!r} diffère de la boutique du rapport ({existant['boutique']!r})")
        return existant
    if not client or not boutique:
        raise ErreurRapport("--client et --boutique sont obligatoires pour un nouveau rapport")
    return None


def _ecrire_atomique(chemin, octets):
    temporaire = chemin.with_name(chemin.name + ".tmp")
    temporaire.write_bytes(octets)
    os.replace(temporaire, chemin)


def ecrire(dossier, existant, scan_octets, scan, client, boutique):
    """Écrit scan.json puis rapport.json (le rapport ne désigne jamais un fichier absent). Lève ErreurRapport."""
    dossier = Path(dossier)
    source = {"type": "dynamique", "version_outil": __version__, "url": scan["url"], "pays": scan["pays"],
              "code_sortie": scan["code_sortie"], "fichier": FICHIER_SCAN}
    if existant is None:
        rapport = {"format": FORMAT, "client": client, "boutique": boutique, "date": scan["date"],
                   "sources": [source]}
    else:
        rapport = {**existant, "sources": [*existant["sources"], source]}
    ecrit = []
    try:
        dossier.mkdir(parents=True, exist_ok=True)
        for nom, octets in ((FICHIER_SCAN, scan_octets), (FICHIER_RAPPORT, serialiser(rapport))):
            _ecrire_atomique(dossier / nom, octets)
            ecrit.append(nom)
    except OSError as e:
        if FICHIER_SCAN in ecrit and FICHIER_RAPPORT not in ecrit:
            (dossier / FICHIER_SCAN).unlink(missing_ok=True)  # pas de scan.json orphelin sans rapport.json
        raise ErreurRapport(f"écriture impossible dans {dossier} : {e}") from None
