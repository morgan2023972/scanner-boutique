"""Lecture et contrôle des données video-v1 (tests/fixtures/contrat-video-v1/CONTRAT.md)."""
import json
from pathlib import Path

CLES = ("schema", "boutique", "date", "fictif", "verifications", "pages", "avant", "apres_refus", "autres_a_corriger",
        "a_confirmer", "bandeau_a_confirmer", "a_identifier")


class DonneesInvalides(ValueError):
    pass


def _exiger(condition, message):
    if not condition:
        raise DonneesInvalides(message)


def _objet(valeur, nom, cles, facultatives=()):
    _exiger(isinstance(valeur, dict), f"{nom} : objet attendu")
    if manquantes := [c for c in cles if c not in valeur]:
        raise DonneesInvalides(f"{nom} : clé manquante {', '.join(manquantes)}")
    if inconnues := sorted(set(valeur) - set(cles) - set(facultatives)):
        raise DonneesInvalides(f"{nom} : clé inconnue {', '.join(inconnues)}")


def _texte(valeur, nom):
    _exiger(isinstance(valeur, str) and valeur.strip(), f"{nom} : texte attendu")


def _nombre(valeur, nom, minimum=0):
    _exiger(type(valeur) is int and valeur >= minimum, f"{nom} : nombre entier attendu ({minimum} au moins)")


def _liste(valeur, nom):
    _exiger(isinstance(valeur, list), f"{nom} : liste attendue")
    return valeur


def verifier(d):
    """Lève DonneesInvalides si `d` ne respecte pas le contrat ; une clé inconnue est refusée (note interne comprise)."""
    _objet(d, "données", CLES)
    _exiger(d["schema"] == "video-v1", "schema : video-v1 attendu")
    _texte(d["boutique"], "boutique")
    _texte(d["date"], "date")
    for cle in ("fictif", "bandeau_a_confirmer"):
        _exiger(isinstance(d[cle], bool), f"{cle} : true ou false attendu")
    for cle in ("autres_a_corriger", "a_confirmer", "a_identifier"):
        _nombre(d[cle], cle)
    faits = d["verifications"]
    _objet(faits, "verifications", ("theme", "avant", "refus"))
    for cle, valeurs in (("theme", ("fait", "partiel", "non_fait")), ("avant", ("fait", "non_fait")),
                         ("refus", ("fait", "non_fait"))):
        _exiger(faits[cle] in valeurs, f"verifications.{cle} : {', '.join(valeurs)} attendu")
    _exiger(faits["refus"] != "fait" or faits["avant"] == "fait", "verifications.refus : fait sans visite avant l'accord")
    for outil in _liste(d["avant"], "avant"):
        _objet(outil, "avant", ("nom", "description"))
        _texte(outil["nom"], "avant.nom")
        _exiger(isinstance(outil["description"], str), "avant.description : texte attendu")
    if faits["avant"] == "fait":
        _objet(d["pages"], "pages", ("visitees", "non_visitees"), ("ajout",))
        _exiger(d["pages"].get("ajout", True) is True, "pages.ajout : true attendu, ou clé absente")
        _nombre(d["pages"]["visitees"], "pages.visitees", 1)
        for nom in _liste(d["pages"]["non_visitees"], "pages.non_visitees"):
            _texte(nom, "pages.non_visitees")
    else:
        _exiger(d["pages"] is None, "pages : null attendu sans visite")
    if faits["refus"] == "fait":
        apres = d["apres_refus"]
        _objet(apres, "apres_refus", ("reviennent", "contactes", "services"))
        for nom in _liste(apres["reviennent"], "apres_refus.reviennent"):
            _texte(nom, "apres_refus.reviennent")
        _nombre(apres["contactes"], "apres_refus.contactes")
        _nombre(apres["services"], "apres_refus.services")
    else:
        _exiger(d["apres_refus"] is None, "apres_refus : null attendu si le refus n'a pas été testé")


def lire(chemin):
    """Données contrôlées ; DonneesInvalides nomme le fichier."""
    chemin = Path(chemin)
    try:
        d = json.loads(chemin.read_text(encoding="utf-8"))
        verifier(d)
    except OSError as e:
        raise DonneesInvalides(f"{chemin.name} illisible : {e.strerror or e}") from None
    except DonneesInvalides as e:
        raise DonneesInvalides(f"{chemin.name} invalide : {e}") from None
    except (ValueError, RecursionError):
        raise DonneesInvalides(f"{chemin.name} illisible : JSON en UTF-8 attendu") from None
    return d
