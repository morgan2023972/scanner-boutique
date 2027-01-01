"""Bandeau de consentement : trouver le bandeau, ses boutons de refus et d'acceptation, et ce qui le rouvre, dans tous les
cadres de la page.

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

VISIBLE = """
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    if (!el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true})) return false;
    if (r.right <= 0 || r.left >= innerWidth || r.bottom + scrollY <= 0) return false;
    for (let e = el; e; e = e.parentElement || (e.getRootNode() instanceof ShadowRoot ? e.getRootNode().host : null)) {
      if (getComputedStyle(e).position === 'fixed') return r.bottom > 0 && r.top < innerHeight;
    }
    return true;
  };"""

RELEVER = """(ids) => {
  const conteneurs = {}, boutons = [], infos = [];""" + VISIBLE + """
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

# Liens et boutons qui peuvent rouvrir les réglages. `autre_page` : le lien quitte la page (une politique de cookies).
RELEVER_REGLAGES = """(ids) => {
  const boutons = [], infos = [];""" + VISIBLE + """
  const ici = location.origin + location.pathname + location.search;
  const ailleurs = (el) => {
    if (el.tagName !== 'A' || !el.hasAttribute('href')) return false;
    try {
      const vers = new URL(el.getAttribute('href'), location.href);
      return /^https?:$/.test(vers.protocol) && vers.origin + vers.pathname + vers.search !== ici;
    } catch (e) { return true; }
  };
  const parcourir = (racine, dans) => {
    for (const el of racine.children) {
      const identifie = dans || ids.includes(el.id);
      if (el.matches('button, a, [role=button], input[type=button]')) {
        const texte = ((el.tagName === 'INPUT' ? el.value : el.innerText) || el.getAttribute('aria-label') || '').trim();
        boutons.push(el);
        infos.push({texte: texte.length <= 80 ? texte : '', ancre: el.hash || '', identifie: identifie,
                    visible: visible(el), autre_page: ailleurs(el)});
      }
      if (el.shadowRoot) parcourir(el.shadowRoot, identifie);
      parcourir(el, identifie);
    }
  };
  if (document.documentElement) parcourir(document.documentElement, false);
  return {boutons: boutons, releve: {reglages: infos}};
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


def placer_acceptation(releves):
    """(numéro du cadre, numéro du bouton) de l'acceptation, ou None. Un « Accepter » seul ne suffit pas : il faut un bandeau
    connu, un refus affiché, ou un texte qui parle de « tout » ou des cookies."""
    visibles = [(b, i, j) for i, r in enumerate(releves) for j, b in enumerate(r["boutons"]) if b["visible"]]
    refus = any(catalogue.est_bouton_refus(b["id"], b["texte"]) for b, _, _ in visibles)
    places = [(b["conteneur"] is None, i, j) for b, i, j in visibles
              if catalogue.est_bouton_acceptation(b["id"], b["texte"])
              and (b["conteneur"] is not None or refus or catalogue.est_acceptation_sure(b["id"], b["texte"]))]
    return min(places)[1:] if places else None


def placer_reglages(releves):
    """(numéro du cadre, numéro du lien) de ce qui rouvre les réglages : identifiant documenté d'abord, sinon texte connu."""
    places = []
    for i, releve in enumerate(releves):
        for j, lien in enumerate(releve["reglages"]):
            connu = lien["identifie"] or lien["ancre"] in catalogue.REGLAGES_ANCRES
            if lien["visible"] and not lien["autre_page"] and (connu or catalogue.est_libelle_reglages(lien["texte"])):
                places.append((not connu, i, j))
    return min(places)[1:] if places else None


def _affiche(cadre):
    """Le cadre et ses parents sont affichés dans la page (une iframe cachée ne sait pas qu'elle l'est)."""
    while cadre.parent_frame is not None:
        if not cadre.frame_element().is_visible():
            return False
        cadre = cadre.parent_frame
    return True


def _relever(page, erreur, script=RELEVER, ids=tuple(catalogue.BANDEAUX)):
    prises, releves = [], []
    for cadre in page.frames:
        try:
            if not _affiche(cadre):
                continue
            prise = cadre.evaluate_handle(script, list(ids))
            releve = prise.evaluate("r => r.releve")
        except erreur:  # cadre détaché ou en cours de navigation : il sera relu au tour suivant
            continue
        prises.append(prise)
        releves.append(releve)
    return prises, releves


def chercher(page, attente, erreur):
    """Cherche pendant `attente` secondes au plus, jusqu'à un refus visible. Retourne (Bandeau, élément du refus ou None)."""
    return _chercher(page, attente, erreur, juger)


def chercher_acceptation(page, attente, erreur):
    """Le bouton d'acceptation visible, ou None au bout de `attente` secondes."""
    return _chercher(page, attente, erreur, lambda releves: (None, placer_acceptation(releves)))[1]


def chercher_reglages(page, attente, erreur):
    """Le lien ou le bouton visible qui rouvre les réglages des cookies, ou None au bout de `attente` secondes."""
    return _chercher(page, attente, erreur, lambda releves: (None, placer_reglages(releves)),
                     RELEVER_REGLAGES, catalogue.REGLAGES_IDS)[1]


def _chercher(page, attente, erreur, juger_, *quoi):
    fin = time.monotonic() + attente
    while True:
        prises, releves = _relever(page, erreur, *quoi)
        jugement, place = juger_(releves)
        if place is not None:
            try:
                element = prises[place[0]].evaluate_handle("(r, j) => r.boutons[j]", place[1]).as_element()
                return jugement, element
            except erreur:
                pass  # le cadre vient de changer : on relit
        if time.monotonic() >= fin:
            return jugement, None
        page.wait_for_timeout(INTERVALLE * 1000)
