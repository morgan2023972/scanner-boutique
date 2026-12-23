"""Le seul module qui pilote Chromium (Playwright, importé à l'appel).

Une seule navigation, aucune nouvelle tentative, aucun contournement (agent utilisateur d'origine, pas de captcha).
On attend `domcontentloaded` (l'événement `load` peut ne jamais arriver : flux ouverts), puis une observation de durée
fixe. Les requêtes sont captées au niveau du contexte (pages, iframes, bacs à sable des pixels), les cookies aussi.
Toute impossibilité devient une ErreurAcces dont le message est celui du scan.
"""
from scanner_boutique.classement import Observation

LIRE_PAGE = """() => {
  let region = '';
  try {
    const s = window.Shopify;
    if (s && s.customerPrivacy && typeof s.customerPrivacy.getRegion === 'function') {
      const r = s.customerPrivacy.getRegion();
      region = typeof r === 'string' ? r : '';
    }
  } catch (e) { region = ''; }
  return {titre: document.title || '', url: location.href, region: region, shopify: typeof window.Shopify !== 'undefined'};
}"""


class ErreurAcces(Exception):
    """Analyse impossible : le message devient l'erreur du scan (code 2)."""


def observer(url, delai, duree_observation, preparer_contexte=None):
    """Visite `url` ; `delai` et `duree_observation` en secondes ; `preparer_contexte(context)` sert aux tests."""
    try:
        from playwright.sync_api import Error as ErreurPlaywright
        from playwright.sync_api import TimeoutError as DelaiPlaywright
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ErreurAcces("Playwright absent (pip install playwright)") from None
    requetes = []
    try:
        with sync_playwright() as p:
            try:
                chromium = p.chromium.launch()
            except ErreurPlaywright:
                raise ErreurAcces("Chromium absent (python -m playwright install chromium)") from None
            try:
                contexte = chromium.new_context(service_workers="block")
                if preparer_contexte is not None:
                    preparer_contexte(contexte)
                contexte.on("request", lambda requete: requetes.append(requete.url))
                page = contexte.new_page()
                try:
                    reponse = page.goto(url, wait_until="domcontentloaded", timeout=delai * 1000)
                except DelaiPlaywright:
                    raise ErreurAcces("délai dépassé") from None
                except ErreurPlaywright:
                    raise ErreurAcces("boutique injoignable") from None
                statut = reponse.status if reponse is not None else None
                if statut is None or statut < 400:
                    page.wait_for_timeout(duree_observation * 1000)
                try:
                    lu = page.evaluate(LIRE_PAGE)
                except ErreurPlaywright:
                    lu = {"titre": "", "url": page.url, "region": "", "shopify": False}
                return Observation(statut=statut, url_finale=lu["url"], titre=lu["titre"], requetes=requetes,
                                   cookies=contexte.cookies(), region=lu["region"], shopify=lu["shopify"])
            finally:
                chromium.close()
    except ErreurPlaywright as e:
        raise ErreurAcces("navigateur indisponible : " + str(e).splitlines()[0]) from None
