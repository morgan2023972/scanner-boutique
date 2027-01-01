"""Les quatre pages d'une visite : choix des adresses, sans navigateur.

Une collection et une fiche produit sont prises dans les liens des pages déjà vues, le premier de chaque type dans l'ordre
du document. Le panier s'ouvre par son adresse. L'ajout au panier (ajout.py) est une étape, sur la fiche produit, et non une page.
"""
import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

ACCUEIL, COLLECTION, PRODUIT, PANIER = ROLES = ("accueil", "collection", "produit", "panier")  # ordre de la visite
AJOUT = "ajout"
ETAPES = (ACCUEIL, COLLECTION, PRODUIT, AJOUT, PANIER)  # ordre d'une visite avec ajout au panier
LIBELLES = {ACCUEIL: "accueil", COLLECTION: "collection", PRODUIT: "fiche produit", AJOUT: "ajout au panier", PANIER: "panier"}

# Préfixe de langue facultatif (/fr, /fr-ca). Un nom sans point : « /products/x.json » n'est pas une page.
LANGUE = r"(?:/[a-z]{2}(?:-[a-z]{2,4})?)?"
CHEMINS = {COLLECTION: re.compile(LANGUE + r"/collections/[^/.]+/?", re.I),
           PRODUIT: re.compile(LANGUE + r"(?:/collections/[^/.]+)?/products/[^/.]+/?", re.I)}
PAIEMENT, HOTES_PAIEMENT = re.compile(LANGUE + r"/checkouts?(/.*)?", re.I), ("shop.app", "checkout.shopify.com")
TOUTES_LES_COLLECTIONS, CHEMIN_PANIER = "/collections/all", "/cart"


@dataclass(frozen=True)
class Choix:
    """Adresse d'une page à ouvrir. `supposee` : aucun lien ne la donne, son absence (404) n'est pas un échec."""
    adresse: str
    supposee: bool = False


def durees(observation, courte=None):
    """Secondes d'observation par rôle : la collection et le panier, `courte`, par défaut la moitié des deux autres."""
    courte = observation / 2 if courte is None else courte
    return {ACCUEIL: observation, COLLECTION: courte, PRODUIT: observation, PANIER: courte}


def duree_ajout(durees_):
    """L'ajout au panier s'observe aussi longtemps que le panier."""
    return durees_[PANIER]


def hote(url):
    """Hôte en minuscules, sans « www. » ; vide si l'adresse n'est pas une adresse http(s)."""
    try:
        morceaux = urlsplit(url)
        nom = (morceaux.hostname or "").lower() if morceaux.scheme in ("http", "https") else ""
    except ValueError:
        return ""
    return nom.removeprefix("www.")


def est_paiement(url):
    return hote(url) in HOTES_PAIEMENT or bool(PAIEMENT.fullmatch(urlsplit(url).path))


def premier_lien(liens, role, hotes):
    """Premier lien de ce type vers la boutique, sans sa partie « ?… » (elle change d'une visite à l'autre), ou None."""
    for lien in liens:
        if hote(lien) in hotes and CHEMINS[role].fullmatch((s := urlsplit(lien)).path):
            return f"{s.scheme}://{s.netloc}{s.path}"
    return None


def choisir(role, base, liens, hotes, imposees):
    """Adresse à ouvrir pour ce rôle (Choix), ou None. `liens` : ceux des pages déjà vues, dans l'ordre de la visite."""
    if imposees.get(role):
        return Choix(imposees[role])
    if role == PANIER:
        return Choix(urljoin(base, CHEMIN_PANIER))
    if (lien := premier_lien(liens, role, hotes)):
        return Choix(lien)
    return Choix(urljoin(base, TOUTES_LES_COLLECTIONS), supposee=True) if role == COLLECTION else None


def refus_adresse(url, adresse):
    """Pourquoi `adresse` ne peut pas être imposée pour la boutique `url`, ou None."""
    if not hote(adresse):
        return "adresse invalide"
    return None if hote(adresse) == hote(url) else "cette page n'est pas sur le domaine de la boutique"
