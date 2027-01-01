"""Ajout au panier : trouver le bouton de la fiche produit, cliquer une fois, attendre la confirmation de la boutique.

Seul le premier formulaire `/cart/add` qui a un bouton d'envoi visible est jugé : les suivants ajoutent d'autres produits. Les
boutons d'achat immédiat sont écartés. Le clic est un vrai clic, jamais forcé : si un bandeau recouvre le bouton, un visiteur
ne pourrait pas cliquer non plus.
"""
import re
from urllib.parse import urlsplit

DELAI_CLIC = 5.0  # secondes pour que le clic aboutisse
ENVOI = re.compile(r"(/[^/]+)?/cart/add(\.js)?/?", re.I)

AUCUN_BOUTON = "aucun bouton d'ajout reconnu"
INDISPONIBLE = "produit épuisé ou option à choisir"
RECOUVERT = "bouton recouvert"
CLIC_IMPOSSIBLE = "le clic sur l'ajout a échoué"
SANS_REPONSE = "aucune réponse de la boutique à l'ajout"
VERS_LE_PAIEMENT = "le clic mène au paiement"

# Retourne le bouton, ou la raison de son absence : 'aucun', 'indisponible'.
CHERCHER = r"""() => {
  const visible = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden';
  const achat = (b) => b.name === 'checkout' || b.hasAttribute('formaction')
    || b.closest('.shopify-payment-button, [data-shopify="payment-button"], shopify-accelerated-checkout') !== null;
  for (const f of document.querySelectorAll('form[action]')) {
    let vers;
    try { vers = new URL(f.getAttribute('action'), location.href); } catch (e) { continue; }
    if (vers.origin !== location.origin || !/^(\/[^/]+)?\/cart\/add(\.js)?\/?$/i.test(vers.pathname)) continue;
    const envois = [...document.querySelectorAll('button, input[type=submit], input[type=image]')]
      .filter((b) => b.form === f && (b.type === 'submit' || b.type === 'image') && visible(b));
    if (!envois.length) continue;
    const ajouts = envois.filter((b) => !achat(b));
    if (!ajouts.length) return 'aucun';
    const bouton = ajouts.find((b) => b.name === 'add') || ajouts[0];
    const id = f.elements.namedItem('id');
    const sans_option = id !== null && 'value' in id && !id.value;
    if (bouton.disabled || bouton.getAttribute('aria-disabled') === 'true' || sans_option || !f.checkValidity()) return 'indisponible';
    return bouton;
  }
  return 'aucun';
}"""
# Amène le bouton au milieu de l'écran et dit s'il y est vraiment cliquable.
DEGAGER = """(b) => {
  b.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
  const r = b.getBoundingClientRect();
  const dessus = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  return b.contains(dessus);
}"""


def chercher(page):
    """(bouton, None), ou (None, raison)."""
    poignee = page.evaluate_handle(CHERCHER)
    bouton = poignee.as_element()
    if bouton is not None:
        return bouton, None
    return None, INDISPONIBLE if poignee.json_value() == "indisponible" else AUCUN_BOUTON


def est_envoi(requete):
    """Vrai pour la demande d'ajout faite par la fiche, quel que soit le thème (formulaire ou script)."""
    return requete.method.upper() == "POST" and ENVOI.fullmatch(urlsplit(requete.url).path) is not None


def juger(statuts):
    """Raison de l'échec d'après les réponses reçues à l'ajout, ou None : une seule réponse sans erreur suffit."""
    if any(s < 400 for s in statuts):
        return None
    return f"ajout refusé par la boutique (HTTP {statuts[-1]})" if statuts else SANS_REPONSE
