"""Bandeau de consentement : trouver le bandeau et son bouton de refus, dans tous les cadres de la page.

Le relevé (JavaScript, sans rien modifier dans la page) descend dans les racines fantômes ouvertes. Le jugement est en
Python, sans navigateur : un bandeau est un conteneur de CMP connu (id exact) dont un contenu est visible, ou à défaut
un bouton visible dont le texte entier est un libellé de refus ou d'acceptation. Les boutons du bandeau natif de Shopify
sont reconnus à leur id, dans toutes les langues. Un mot « banner » ou « cookie » dans une
classe ou un texte ne fait jamais un bandeau.
"""
import time
from dataclasses import dataclass

from scanner_boutique import catalogue

INTERVALLE = 0.25  # secondes entre deux recherches

RELEVER = """(ids) => {
  const conteneurs = {}, boutons = [], infos = [];
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
    if (r.right <= 0 || r.left >= innerWidth || r.bottom + scrollY <= 0) return false;
    for (let e = el; e; e = e.parentElement || (e.getRootNode() instanceof ShadowRoot ? e.getRootNode().host : null)) {
      if (getComputedStyle(e).position === 'fixed') return r.bottom > 0 && r.top < innerHeight;
    }
    return true;
  };
  const parcourir = (racine, dans) => {
    for (const el of racine.children) {
      const ici = ids.includes(el.id) ? el.id : dans;
      if (ici && !conteneurs[ici] && visible(el)) conteneurs[ici] = true;
      if (el.matches('button, a, [role=button], input[type=button], input[type=submit]')) {
        const texte = el.tagName === 'INPUT' ? el.value : (el.innerText || el.textContent || '');
        if (texte.trim() !== '' && texte.length <= 80) {
          boutons.push(el);
          infos.push({id: el.id, texte: texte, visible: visible(el), conteneur: ici});
        }
      }
      if (el.shadowRoot) parcourir(el.shadowRoot, ici);
      parcourir(el, ici);
    }
  };
  if (document.documentElement) parcourir(document.documentElement, null);
  return {boutons: boutons, releve: {conteneurs: Object.keys(conteneurs), boutons: infos}};
}"""


@dataclass
class Bandeau:
    detecte: bool = False
    type: str | None = None
    refus_premier_niveau: bool | None = None


def juger(releves):
    """Juge les relevés des cadres affichés. Retourne (Bandeau, (numéro du cadre, numéro du bouton) du refus ou None)."""
    presents = {c for releve in releves for c in releve["conteneurs"]}
    type_ = next((nom for id_, nom in catalogue.BANDEAUX.items() if id_ in presents), None)
    refus, accepte = [], False
    for i, releve in enumerate(releves):
        for j, bouton in enumerate(releve["boutons"]):
            if not bouton["visible"]:
                continue
            if catalogue.est_bouton_refus(bouton["id"], bouton["texte"]):
                refus.append((bouton["conteneur"] is None, i, j))  # d'abord un bouton du bandeau identifié
            elif catalogue.est_bouton_acceptation(bouton["id"], bouton["texte"]):
                accepte = True
    if type_ is None and not refus and not accepte:
        return Bandeau(), None
    return Bandeau(True, type_ or "inconnu", bool(refus)), (min(refus)[1:] if refus else None)


def _affiche(cadre):
    """Le cadre et ses parents sont affichés dans la page (une iframe cachée ne sait pas qu'elle l'est)."""
    while cadre.parent_frame is not None:
        if not cadre.frame_element().is_visible():
            return False
        cadre = cadre.parent_frame
    return True


def _relever(page, erreur):
    prises, releves = [], []
    for cadre in page.frames:
        try:
            if not _affiche(cadre):
                continue
            prise = cadre.evaluate_handle(RELEVER, list(catalogue.BANDEAUX))
            releve = prise.evaluate("r => r.releve")
        except erreur:  # cadre détaché ou en cours de navigation : il sera relu au tour suivant
            continue
        prises.append(prise)
        releves.append(releve)
    return prises, releves


def chercher(page, attente, erreur):
    """Cherche pendant `attente` secondes au plus, jusqu'à un refus visible. Retourne (Bandeau, élément du refus ou None)."""
    fin = time.monotonic() + attente
    while True:
        prises, releves = _relever(page, erreur)
        bandeau, place = juger(releves)
        if place is not None:
            try:
                element = prises[place[0]].evaluate_handle("(r, j) => r.boutons[j]", place[1]).as_element()
                return bandeau, element
            except erreur:
                pass  # le cadre vient de changer : on relit
        if time.monotonic() >= fin:
            return bandeau, None
        page.wait_for_timeout(INTERVALLE * 1000)
