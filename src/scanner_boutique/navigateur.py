"""Le seul module qui pilote Chromium (Playwright, importé à l'appel).

Une seule visite, aucune nouvelle tentative, aucun contournement (agent utilisateur d'origine, pas de captcha).
On attend `domcontentloaded` (l'événement `load` peut ne jamais arriver : flux ouverts), puis une observation de durée
fixe. Les requêtes sont captées au niveau du contexte (pages, iframes, bacs à sable des pixels), les cookies aussi.
Si un bandeau offre un refus visible, protocole « refuser, effacer, recharger » : clic, effacement de tous les cookies
sauf ceux du choix, retour sur la même page, nouvelle observation.
Boutique protégée de l'utilisateur (`mot_de_passe` fourni) : la page de mot de passe est remplie dans un contexte à part,
jamais enregistré ; la visite repart dans un contexte neuf qui ne reçoit que le cookie d'accès.
Toute impossibilité d'accès devient une ErreurAcces dont le message est celui du scan.
"""
from datetime import datetime, timezone
from urllib.parse import urldefrag, urlsplit

from scanner_boutique import catalogue, classement, rejeu, temps
from scanner_boutique.bandeau import chercher
from scanner_boutique.classement import Observation

DELAI_CLIC = 5.0  # secondes pour que le clic de refus aboutisse
PAUSE_APRES_CLIC = 3.0  # secondes laissées à la CMP pour écrire le choix (au plus la durée d'observation)
PAUSE_AVANT_EFFACEMENT = 0.5  # secondes sur une page vide : les dernières réponses de la page quittée arrivent
LOCALES = {"FR": "fr-FR"}  # pays déclaré -> langue du navigateur : une CMP choisit ses libellés d'après elle

CLIC_IMPOSSIBLE = "le clic sur le refus a échoué"
CHOIX_PERDU = "choix non conservé après effacement (bandeau réaffiché)"
RECHARGEMENT = "échec du rechargement après refus"

MOT_DE_PASSE_REFUSE = "mot de passe refusé par la boutique"
FORMULAIRE_ABSENT = "formulaire de mot de passe introuvable"
SAISIE_IMPOSSIBLE = "la saisie du mot de passe a échoué"
TROP_D_ESSAIS = "trop d'essais de mot de passe, réessayer plus tard"
ACCES_PERDU = "accès non conservé après le mot de passe"
AUTRE_ADRESSE = "mot de passe non envoyé : la page de mot de passe est sur une autre adresse"
ATTENTE_ACCES = 5.0  # secondes pour quitter la page de mot de passe une fois le formulaire envoyé

# Forme documentée du formulaire « storefront_password » : https://shopify.dev/docs/api/liquid/tags/form
FORMULAIRE = "document.querySelector('form input[type=password][name=password]')"
FORMULAIRE_PRET = "() => { const champ = " + FORMULAIRE + """;
  if (!champ) return false;
  const f = champ.form, vers = new URL(f.getAttribute('action') || location.href, location.href);
  return vers.origin === location.origin && (f.getAttribute('method') || '').toLowerCase() === 'post';
}"""
# Envoi par script : un thème comme Dawn garde ce formulaire dans une fenêtre repliée.
ENVOYER = "(secret) => { const champ = " + FORMULAIRE + """;
  champ.value = secret; HTMLFormElement.prototype.submit.call(champ.form); }"""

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
             rejouer=None, mot_de_passe=None, diagnostic=None):
    """Visite `url` ; durées en secondes ; `preparer_contexte(context)` sert aux tests.

    `enregistrer` : chemin du HAR à écrire ; `rejouer` : Rejeu à la place du réseau.
    `diagnostic` : fonction qui reçoit les compteurs du rejeu, même s'il échoue.
    `mot_de_passe` : seulement pour la boutique de développement de l'utilisateur ; utilisé si `url` mène à /password.
    """
    try:
        from playwright.sync_api import Error as ErreurPlaywright
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ErreurAcces("Playwright absent (pip install playwright)") from None
    try:
        with sync_playwright() as p:
            try:
                chromium = p.chromium.launch(args=[*rejeu.ARGUMENTS_HORS_LIGNE, *temps.ARGUMENTS] if rejouer else [])
            except ErreurPlaywright:
                raise ErreurAcces("Chromium absent (python -m playwright install chromium)") from None
            try:
                options = {"service_workers": "block"}
                if (locale := LOCALES.get(pays.upper())):
                    options["locale"] = locale

                def ouvrir(**plus):
                    contexte = chromium.new_context(**options, **plus)
                    if preparer_contexte is not None:
                        preparer_contexte(contexte)
                    return contexte

                def visiter(cookies_acces=()):
                    brut = rejeu.brouillon(enregistrer) if enregistrer else None
                    contexte = ouvrir(**({"record_har_path": brut, "record_har_content": "embed"}
                                         if enregistrer else {}))
                    if cookies_acces:
                        contexte.add_cookies(cookies_acces)
                    visite = _Visite(contexte, delai, duree_observation, rejouer, mot_de_passe is not None,
                                     classement.ACCES_MOT_DE_PASSE if cookies_acces else classement.ACCES_PUBLIC)
                    try:
                        return visite.faire(url, pays, attente_bandeau)
                    finally:
                        if diagnostic is not None and rejouer:
                            diagnostic(visite.rejeu.diagnostic())
                        contexte.close()  # c'est la fermeture du contexte qui écrit le HAR
                        if enregistrer:
                            rejeu.completer(brut, url, visite.rechargement, cookies_acces)
                            rejeu.publier(brut, enregistrer)

                observation = visiter(rejouer.cookies_acces if rejouer else ())
                if mot_de_passe is None or classement.verifier_acces(observation) != classement.PROTEGEE:
                    return observation
                cookies_acces = _entrer(ouvrir(), url, observation.url_finale, mot_de_passe, delai)
                observation = visiter(cookies_acces)  # le HAR de cette visite remplace celui de la page de mot de passe
                if classement.verifier_acces(observation) == classement.PROTEGEE:
                    raise ErreurAcces(ACCES_PERDU)
                return observation
            finally:
                chromium.close()
    except ErreurPlaywright as e:
        raise ErreurAcces("navigateur indisponible : " + str(e).splitlines()[0]) from None
    except rejeu.ErreurHar as e:
        raise ErreurAcces(str(e)) from None


def _entrer(contexte, url, page_mot_de_passe, mot_de_passe, delai):
    """Envoie le mot de passe une seule fois et retourne les cookies d'accès. Aucun message ne contient le mot de passe."""
    from playwright.sync_api import Error, TimeoutError
    page = contexte.new_page()
    try:
        page.goto(page_mot_de_passe, wait_until="domcontentloaded", timeout=delai * 1000)
        ici = urlsplit(page.url)
        if ici.scheme != "https" or ici.hostname != urlsplit(url).hostname:
            raise ErreurAcces(AUTRE_ADRESSE)
        if not page.evaluate(FORMULAIRE_PRET):
            raise ErreurAcces(FORMULAIRE_ABSENT)
        with page.expect_navigation(wait_until="commit", timeout=delai * 1000) as navigation:
            page.evaluate(ENVOYER, mot_de_passe)
        reponse = navigation.value
        if reponse is not None and reponse.status == 429:
            raise ErreurAcces(TROP_D_ESSAIS)
        try:
            page.wait_for_url(lambda u: not classement.est_page_mot_de_passe(u), wait_until="commit",
                              timeout=ATTENTE_ACCES * 1000)
        except TimeoutError:
            raise ErreurAcces(MOT_DE_PASSE_REFUSE) from None
        cookies = [c for c in contexte.cookies() if c["name"] in catalogue.COOKIES_ACCES]
    except Error:
        raise ErreurAcces(SAISIE_IMPOSSIBLE) from None
    finally:
        contexte.close()
    if not cookies:
        raise ErreurAcces(ACCES_PERDU)
    return cookies


class _Visite:
    def __init__(self, contexte, delai, duree_observation, rejouer, abreger_mot_de_passe, acces):
        from playwright.sync_api import Error, TimeoutError
        self.Erreur, self.Delai = Error, TimeoutError
        self.contexte, self.delai, self.duree, self.rejouer = contexte, delai, duree_observation, rejouer
        self.abreger_mot_de_passe, self.acces = abreger_mot_de_passe, acces
        self.rechargement = None
        self.requetes = []
        contexte.on("request", lambda requete: self.requetes.append(requete.url))
        self.page = contexte.new_page()
        self.rejeu = temps.VisiteRejouee(contexte, self.page, rejouer) if rejouer else None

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
        # Rien à observer sur la page de mot de passe si on va la remplir.
        remplir = self.abreger_mot_de_passe and classement.est_page_mot_de_passe(self.page.url)
        if (statut is None or statut < 400) and not remplir:
            self.page.wait_for_timeout(self.duree * 1000)
        try:
            lu = self.page.evaluate(LIRE_PAGE)
        except self.Erreur:
            lu = {"titre": "", "url": self.page.url, "region": "", "demande": None, "shopify": False}
        sauts = self.rejouer.sauts if self.rejouer else []
        return Observation(statut=statut, url_finale=lu["url"], titre=lu["titre"], requetes=[*self.requetes, *sauts],
                           cookies=self.contexte.cookies(), region=lu["region"], shopify=lu["shopify"],
                           demande_par_shopify=lu["demande"], acces=self.acces)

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
            choix = [c for c in self.contexte.cookies() if c["name"] in classement.cookies_gardes(self.acces)]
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
