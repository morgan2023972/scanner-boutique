"""Le seul module qui pilote Chromium (Playwright, importé à l'appel).

Une seule visite, aucune nouvelle tentative, aucun contournement (agent utilisateur d'origine, pas de captcha).
On attend `domcontentloaded` (l'événement `load` peut ne jamais arriver : flux ouverts), puis une observation de durée
fixe. Les requêtes sont captées au niveau du contexte (pages, iframes, bacs à sable des pixels), les cookies aussi.
Si un bandeau offre un refus visible, protocole « refuser, effacer, recharger » : clic, effacement de tous les cookies
sauf ceux du choix, retour sur la même page, nouvelle observation.
Toute impossibilité d'accès devient une ErreurAcces dont le message est celui du scan.
"""
from datetime import datetime, timezone
from urllib.parse import urldefrag

from scanner_boutique import catalogue, classement, rejeu
from scanner_boutique.bandeau import chercher
from scanner_boutique.classement import Observation

DELAI_CLIC = 5.0  # secondes pour que le clic de refus aboutisse
PAUSE_APRES_CLIC = 3.0  # secondes laissées à la CMP pour écrire le choix (au plus la durée d'observation)
PAUSE_AVANT_EFFACEMENT = 0.5  # secondes sur une page vide : les dernières réponses de la page quittée arrivent
LOCALES = {"FR": "fr-FR"}  # pays déclaré -> langue du navigateur : une CMP choisit ses libellés d'après elle

CLIC_IMPOSSIBLE = "le clic sur le refus a échoué"
CHOIX_PERDU = "choix non conservé après effacement (bandeau réaffiché)"
RECHARGEMENT = "échec du rechargement après refus"

LIRE_PAGE = """() => {
  let region = '', demande = null;
  const p = window.Shopify && window.Shopify.customerPrivacy;
  try {
    const r = p.getRegion();
    region = typeof r === 'string' ? r : '';
  } catch (e) { region = ''; }
  try {
    const d = p.shouldShowBanner();
    demande = typeof d === 'boolean' ? d : null;
  } catch (e) { demande = null; }
  return {titre: document.title || '', url: location.href, region: region, demande: demande,
          shopify: typeof window.Shopify !== 'undefined'};
}"""


class ErreurAcces(Exception):
    """Analyse impossible : le message devient l'erreur du scan (code 2)."""


def observer(url, delai, duree_observation, preparer_contexte=None, *, pays="", attente_bandeau=5.0, enregistrer=None,
             rejouer=None):
    """Visite `url` ; durées en secondes ; `preparer_contexte(context)` sert aux tests.

    `enregistrer` : chemin du HAR à écrire ; `rejouer` : Rejeu à la place du réseau.
    """
    try:
        from playwright.sync_api import Error as ErreurPlaywright
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ErreurAcces("Playwright absent (pip install playwright)") from None
    try:
        with sync_playwright() as p:
            try:
                chromium = p.chromium.launch(args=rejeu.ARGUMENTS_HORS_LIGNE if rejouer else [])
            except ErreurPlaywright:
                raise ErreurAcces("Chromium absent (python -m playwright install chromium)") from None
            try:
                options = {"service_workers": "block"}
                if (locale := LOCALES.get(pays.upper())):
                    options["locale"] = locale
                if enregistrer:
                    options.update(record_har_path=enregistrer, record_har_content="embed")
                contexte = chromium.new_context(**options)
                if preparer_contexte is not None:
                    preparer_contexte(contexte)
                if rejouer:
                    contexte.route("**/*", rejouer.servir)
                visite = _Visite(contexte, delai, duree_observation, rejouer)
                try:
                    return visite.faire(url, pays, attente_bandeau)
                finally:
                    if enregistrer:
                        contexte.close()  # c'est la fermeture du contexte qui écrit le HAR
                        rejeu.completer(enregistrer, url, visite.rechargement)
            finally:
                chromium.close()
    except ErreurPlaywright as e:
        raise ErreurAcces("navigateur indisponible : " + str(e).splitlines()[0]) from None
    except rejeu.ErreurHar as e:
        raise ErreurAcces(str(e)) from None


class _Visite:
    def __init__(self, contexte, delai, duree_observation, rejouer):
        from playwright.sync_api import Error, TimeoutError
        self.Erreur, self.Delai = Error, TimeoutError
        self.contexte, self.delai, self.duree, self.rejouer = contexte, delai, duree_observation, rejouer
        self.rechargement = None
        self.requetes = []
        contexte.on("request", lambda requete: self.requetes.append(requete.url))
        self.page = contexte.new_page()

    def faire(self, url, pays, attente_bandeau):
        observation = self._charger(url)
        if classement.verifier_acces(observation) or classement.ecart_region(pays, observation.region):
            return observation
        observation.bandeau, refus = chercher(self.page, attente_bandeau, self.Erreur)
        if refus is not None:
            self._refuser(observation, refus)
        return observation

    def _charger(self, url):
        """Une navigation puis l'observation ; ne relève que les requêtes parties depuis cet appel."""
        self.requetes.clear()
        if self.rejouer:
            self.rejouer.sauts.clear()
            url = self.rejouer.arrivee(url)
        try:
            reponse = self.page.goto(url, wait_until="domcontentloaded", timeout=self.delai * 1000)
        except self.Delai:
            raise ErreurAcces("délai dépassé") from None
        except self.Erreur:
            raise ErreurAcces("boutique injoignable") from None
        statut = reponse.status if reponse is not None else None
        if statut is None or statut < 400:
            self.page.wait_for_timeout(self.duree * 1000)
        try:
            lu = self.page.evaluate(LIRE_PAGE)
        except self.Erreur:
            lu = {"titre": "", "url": self.page.url, "region": "", "demande": None, "shopify": False}
        sauts = self.rejouer.sauts if self.rejouer else []
        return Observation(statut=statut, url_finale=lu["url"], titre=lu["titre"], requetes=[*self.requetes, *sauts],
                           cookies=self.contexte.cookies(), region=lu["region"], shopify=lu["shopify"],
                           demande_par_shopify=lu["demande"])

    def _refuser(self, observation, refus):
        """Refuser, effacer, recharger : remplit `observation.apres`, ou `echec_refus` si l'une des étapes échoue."""
        try:
            refus.click(timeout=DELAI_CLIC * 1000)
        except self.Erreur:
            observation.echec_refus = CLIC_IMPOSSIBLE
            return
        try:
            self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)
            # Page vide avant d'effacer : un script de la page quittée ne peut plus reposer de cookie.
            self.page.goto("about:blank")
            self.page.wait_for_timeout(PAUSE_AVANT_EFFACEMENT * 1000)
            choix = [c for c in self.contexte.cookies() if c["name"] in catalogue.COOKIES_DE_CHOIX]
            self.contexte.clear_cookies()
            if choix:
                self.contexte.add_cookies(choix)
            self.rechargement = datetime.now(timezone.utc)
            if self.rejouer:
                self.rejouer.recharger()
            apres = self._charger(urldefrag(observation.url_finale).url)
            if (message := classement.verifier_acces(apres)):
                raise ErreurAcces(message)
            if chercher(self.page, 0, self.Erreur)[0].refus_premier_niveau:
                observation.echec_refus = CHOIX_PERDU
                return
        except ErreurAcces as e:
            observation.echec_refus = f"{RECHARGEMENT} : {e}"
            return
        except self.Erreur as e:
            observation.echec_refus = f"{RECHARGEMENT} : {str(e).splitlines()[0]}"
            return
        observation.apres = apres
