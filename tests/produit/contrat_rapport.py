"""Règles de tests/fixtures/contrat-rapport-v1/CONTRAT.md (format rapport-v1), réécrites ici pour les tests.

Volontairement indépendantes du produit : le rapport.json écrit par le scanner est jugé par ces règles, pas par son
propre code. `valider(dossier)` retourne la liste des violations (vide : le dossier respecte le contrat).
"""
import json
from pathlib import Path

CODES = (0, 1, 2)


def nom_simple(nom):
    """Nom de fichier du même dossier : ni « / », ni « \\ », ni « .. », ni « : », ni chemin absolu."""
    return (isinstance(nom, str) and nom != "" and not any(c in nom for c in ("/", "\\", ":"))
            and ".." not in nom and not Path(nom).is_absolute())


def code_global(rapport):
    """Le pire des codes des sources : 2 l'emporte sur 1, qui l'emporte sur 0."""
    return max(s["code_sortie"] for s in rapport["sources"])


def valider(dossier):
    d = Path(dossier)
    try:
        rapport = json.loads((d / "rapport.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError) as e:
        return [f"rapport.json illisible : {e}"]
    if not isinstance(rapport, dict):
        return ["rapport.json n'est pas un objet"]
    erreurs = []
    if rapport.get("format") != "rapport-v1":
        erreurs.append("format : rapport-v1 attendu")
    for cle in ("client", "boutique", "date"):
        if not isinstance(rapport.get(cle), str):
            erreurs.append(f"{cle} : chaîne attendue")
    sources = rapport.get("sources")
    if not isinstance(sources, list) or not sources:
        return erreurs + ["sources : liste non vide attendue"]
    types = []
    for i, s in enumerate(sources):
        if not isinstance(s, dict):
            erreurs.append(f"sources[{i}] : objet attendu")
            continue
        type_ = s.get("type")
        if not isinstance(type_, str) or not type_:
            erreurs.append(f"sources[{i}].type : chaîne non vide attendue")
        else:
            types.append(type_)
        if not isinstance(s.get("version_outil"), str):
            erreurs.append(f"sources[{i}].version_outil : chaîne attendue")
        code = s.get("code_sortie")
        if type(code) is not int or code not in CODES:  # ni texte, ni décimal, ni booléen
            erreurs.append(f"sources[{i}].code_sortie : 0, 1 ou 2 (entier) attendu")
        fichier = s.get("fichier")
        if not nom_simple(fichier):
            erreurs.append(f"sources[{i}].fichier : nom simple attendu")
        elif not (d / fichier).is_file():
            erreurs.append(f"sources[{i}].fichier : {fichier} absent du dossier")
        elif type_ == "dynamique":
            try:
                if not isinstance(json.loads((d / fichier).read_bytes().decode("utf-8")), dict):
                    erreurs.append(f"{fichier} : objet JSON attendu")
            except ValueError:
                erreurs.append(f"{fichier} : JSON illisible")
        if type_ == "statique" and not isinstance(s.get("theme"), str):
            erreurs.append(f"sources[{i}].theme : chaîne attendue")
        if type_ == "dynamique":
            for cle in ("url", "pays"):
                if not isinstance(s.get(cle), str):
                    erreurs.append(f"sources[{i}].{cle} : chaîne attendue")
    if len(types) != len(set(types)):
        erreurs.append("au plus une source par type")
    return erreurs
