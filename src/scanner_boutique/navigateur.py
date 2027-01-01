"""Le seul module qui pilote Chromium (Playwright, importé à l'appel).

Une seule visite de quatre pages (accueil, collection, fiche produit, panier), aucune nouvelle tentative, aucun
contournement (agent utilisateur d'origine, pas de captcha). Chaque page s'ouvre par son adresse, dans le même onglet ; si
l'accueil échoue, la visite s'arrête ; une autre page en échec est dite, et la visite continue sans elle.
Les seuls clics sont ceux du choix (refus, acceptation, réouverture des réglages) et celui de l'ajout au panier, à la fin de la
fiche produit (ajout.py) ; jamais le paiement.
On attend `domcontentloaded` (l'événement `load` peut ne jamais arriver : flux ouverts), puis une observation de durée
fixe. Les requêtes sont captées au niveau du contexte (pages, iframes, bacs à sable des pixels), les cookies aussi.
Si un bandeau offre un refus visible, protocole « refuser, effacer, recharger », une fois les quatre pages vues : la page
du bandeau est rouverte le temps du clic (rien n'y est relevé), tous les cookies sont effacés sauf ceux du choix, puis les
quatre pages sont revues.
Puis, si `accepter`, dans un navigateur neuf (ni cookie, ni stockage, ni cache) : « accepter », les quatre pages ; « changer
d'avis » par ce qu'un visiteur voit sur l'accueil, refus, effacement sauf le choix, les quatre pages. Rien n'y est ajouté au
panier, et leur échec ne change rien aux phases d'avant.
Boutique protégée de l'utilisateur (`mot_de_passe` fourni) : la page de mot de passe est remplie dans un contexte à part,
jamais enregistré ; la visite repart dans un contexte neuf qui ne reçoit que le cookie d'accès.
Toute impossibilité d'accès devient une ErreurAcces dont le message est celui du scan.
"""
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urldefrag, urlsplit

from scanner_boutique import ajout, catalogue, classement, rejeu, temps
from scanner_boutique.bandeau import chercher, chercher_acceptation, chercher_reglages
from scanner_boutique.classement import Observation, Page, Scenario
from scanner_boutique.pages import ACCUEIL, AJOUT, ETAPES, PRODUIT, ROLES, choisir, duree_ajout, durees, est_paiement, hote

DELAI_CLIC = 5.0  # secondes pour que le clic de refus aboutisse
PAUSE_APRES_CLIC = 3.0  # secondes laissées à la CMP pour écrire le choix (au plus la durée d'observation)
PAS_AJOUT = 0.1  # secondes entre deux contrôles de l'adresse après l'ajout au panier
PAUSE_ENTRE_PAGES = 0.5  # secondes sur une page vide : les dernières réponses de la page quittée arrivent
LOCALES = {"FR": "fr-FR"}  # pays déclaré -> langue du navigateur : une CMP choisit ses libellés d'après elle

CLIC_IMPOSSIBLE = "le clic sur le refus a échoué"
CHOIX_PERDU = "choix non conservé après effacement (bandeau réaffiché)"
RECHARGEMENT = "échec du rechargement après refus"
REOUVERTURE = "échec de la réouverture de la page du bandeau"
BANDEAU_PERDU = "le bandeau n'est pas revenu quand sa page a été rouverte pour refuser"
ACCEPTATION_ABSENTE = "bouton d'acceptation non reconnu avec certitude"
CLIC_ACCEPTATION = "le clic sur l'acceptation a échoué"
ACCORD_PERDU = "choix non conservé après l'acceptation (bandeau réaffiché)"
CLIC_REGLAGES = "le clic qui rouvre les réglages a échoué"
SANS_REFUS_GLOBAL = "refus global absent des réglages"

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
  const liens = [...document.querySelectorAll('a[href]')].map((a) => String(a.href));
  return {titre: document.title || '', url: location.href, region: region, demande: demande, liens: liens,
          shopify: typeof window.Shopify !== 'undefined'};
}"""


class ErreurAcces(Exception):
    """Page impossible à voir : pour l'accueil, le message devient l'erreur du scan (code 2)."""


class HorsEnregistrement(ErreurAcces):
    """Rejeu : l'enregistrement s'est arrêté avant cette page. Ce n'est pas la boutique qui a échoué."""


class _SansObjet(Exception):
    """Aucun article ne peut être ajouté depuis cette fiche : ce n'est pas un échec."""


def observer(url, delai, duree_observation, preparer_contexte=None, *, pays="", attente_bandeau=5.0, enregistrer=None,
             rejouer=None, mot_de_passe=None, diagnostic=None, imposees=None, observation_courte=None, avertir=None,
             ajouter=False, accepter=False):
    """Visite `url` ; durées en secondes ; `preparer_contexte(context)` sert aux tests.

    `enregistrer` : chemin du HAR à écrire ; `rejouer` : Rejeu à la place du réseau.
    `imposees` : {rôle: adresse} des pages choisies par l'utilisateur. `observation_courte` : durée pour la collection et
    le panier (défaut : la moitié). `avertir` : fonction qui reçoit un message sans effet sur le résultat.
    `ajouter` : ajoute un article au panier, avant le choix puis après le refus ; au rejeu, c'est la visite qui en décide.
    `accepter` : ajoute « accepter » et « changer d'avis », dans un navigateur neuf ; au rejeu, de même.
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
                    def commencer(chemin_har):
                        contexte = ouvrir(**({"record_har_path": chemin_har, "record_har_content": "embed"}
                                             if enregistrer else {}))
                        if cookies_acces:
                            contexte.add_cookies(cookies_acces)
                        return _Visite(contexte, delai, durees(duree_observation, observation_courte), rejouer,
                                       mot_de_passe is not None,
                                       classement.ACCES_MOT_DE_PASSE if cookies_acces else classement.ACCES_PUBLIC,
                                       rejouer.ajout if rejouer else ajouter)

                    def finir(visite):
                        if diagnostic is not None and rejouer:
                            diagnostic(visite.rejeu.diagnostic())
                        if rejouer:
                            visite.rejeu.fermer()
                        visite.contexte.close()  # c'est la fermeture du contexte qui écrit le HAR

                    brut = rejeu.brouillon(enregistrer) if enregistrer else None
                    avec_acceptation, suite = rejouer.acceptation if rejouer else accepter, None
                    visite = commencer(brut)
                    try:
                        try:
                            observation = visite.faire(url, pays, attente_bandeau, imposees or {})
                        finally:
                            finir(visite)
                        if avec_acceptation and not classement.verifier_acces(observation):
                            raison = classement.raison_sans_choix(observation, pays)
                            observation.acceptation, observation.retrait = Scenario(raison), Scenario(raison)
                            if not raison:
                                neuve = commencer(rejeu.brouillon_suite(enregistrer) if enregistrer else None)
                                suite = rejeu.brouillon_suite(enregistrer) if enregistrer else None
                                neuve.ouvertures = visite.ouvertures
                                try:
                                    neuve.accepter_puis_retirer(observation, attente_bandeau)
                                finally:
                                    finir(neuve)
                        return observation
                    finally:
                        if enregistrer:
                            rejeu.completer(brut, url, visite.rechargement, cookies_acces, visite.ouvertures, visite.choix,
                                            visite.ajouter, avec_acceptation, suite)
                            rejeu.publier(brut, enregistrer)
                            poids = Path(enregistrer).stat().st_size
                            if poids > rejeu.POIDS_MAX and avertir is not None:
                                avertir(f"visite enregistrée de {poids / 10**6:.0f} Mo : GitHub refuse un fichier de "
                                        "plus de 100 Mo")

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
    def __init__(self, contexte, delai, durees_, rejouer, abreger_mot_de_passe, acces, ajouter=False):
        from playwright.sync_api import Error, TimeoutError
        self.Erreur, self.Delai = Error, TimeoutError
        self.contexte, self.delai, self.rejouer = contexte, delai, rejouer
        self.durees, self.duree = durees_, durees_[ACCUEIL]
        self.abreger_mot_de_passe, self.acces = abreger_mot_de_passe, acces
        self.ajouter, self.etapes = ajouter, ETAPES if ajouter else ROLES
        self.reponses_ajout = []  # statuts des réponses de la boutique à l'ajout en cours
        self.rechargement = None
        self.ouvertures = []  # (moment, rôle, instant) de chaque page ouverte : le rejeu range les réponses d'après elles
        self.choix = {}  # adresse retenue par rôle : le rejeu ouvre les mêmes pages
        self.derniere = None  # observation de la page affichée
        self.requetes = []
        contexte.on("request", lambda requete: self.requetes.append(requete.url))
        contexte.on("response", self._noter_reponse)
        self.page = contexte.new_page()
        self.rejeu = temps.VisiteRejouee(contexte, self.page, rejouer) if rejouer else None

    def faire(self, url, pays, attente_bandeau, imposees):
        observation = self._observer("avant", ACCUEIL, url)
        if classement.verifier_acces(observation):
            return observation
        observation.pages = [Page(ACCUEIL, url)]
        if (ecart := classement.ecart_region(pays, observation.region)):
            self._abandonner(observation.pages, ecart)
            return observation
        observation.bandeau, _ = chercher(self.page, attente_bandeau, self.Erreur)
        self._voir_les_autres_pages(url, observation, attente_bandeau, imposees)
        if any(page.hors_enregistrement for page in observation.pages):
            return observation
        if observation.bandeau.refus_premier_niveau:
            self._refuser(observation, attente_bandeau)
        return observation

    def _noter_reponse(self, reponse):
        if ajout.est_envoi(reponse.request):
            self.reponses_ajout.append(reponse.status)

    # ---------- avant tout choix ----------

    def _voir_les_autres_pages(self, url, observation, attente_bandeau, imposees):
        pages, liens = observation.pages, list(observation.liens)
        hotes = {hote(url), hote(observation.url_finale)} - {""}
        for role in self.etapes[1:]:
            if role == AJOUT:
                if self._ajouter_avant(pages):
                    continue
                self._abandonner(pages, classement.NON_VISITEE)
                return
            if self.rejouer and role in self.rejouer.choix:
                choix = self.rejouer.choix[role]
            else:
                choix = choisir(role, observation.url_finale, liens, hotes, imposees)
            self.choix[role] = choix
            page = Page(role, choix and choix.adresse)
            pages.append(page)
            if choix is None:
                page.statut = classement.SANS_OBJET
                continue
            try:
                vue = self._observer("avant", role, choix.adresse)
                if choix.supposee and vue.statut == 404:
                    page.adresse, page.statut = None, classement.SANS_OBJET
                    continue
                self._juger(vue)
            except HorsEnregistrement as e:
                page.echouer(str(e))
                page.hors_enregistrement = True
                self._abandonner(pages, classement.NON_VISITEE)
                return
            except ErreurAcces as e:
                page.echouer(str(e))
                continue
            page.avant = vue
            liens += vue.liens
            if not observation.bandeau.detecte:
                observation.bandeau, _ = chercher(self.page, attente_bandeau, self.Erreur)
                observation.page_du_bandeau = role

    def _abandonner(self, pages, raison):
        pages += [Page(role, None, classement.ECHEC, raison) for role in self.etapes[len(pages):]]

    # ---------- ajouter au panier ----------

    def _ajouter_avant(self, pages):
        """Ajoute la page « ajout » à la visite. Faux si l'enregistrement rejoué s'arrête avant elle."""
        fiche = next(p for p in pages if p.role == PRODUIT)
        page = Page(AJOUT, fiche.adresse)
        pages.append(page)
        if fiche.statut != classement.FAIT:
            page.statut = classement.SANS_OBJET
            page.raison = classement.SANS_FICHE if fiche.statut == classement.SANS_OBJET else classement.FICHE_NON_VISITEE
            return True
        try:
            page.avant = self._ajouter("avant")
        except _SansObjet as e:
            page.statut, page.raison = classement.SANS_OBJET, str(e)
        except ErreurAcces as e:
            page.echouer(str(e))
            page.hors_enregistrement = isinstance(e, HorsEnregistrement)
        return not page.hors_enregistrement

    def _ajouter(self, moment):
        """Un clic sur le bouton de la fiche affichée, jamais retenté, puis l'observation de ce qu'il déclenche."""
        try:
            bouton, raison = ajout.chercher(self.page)
        except self.Erreur:
            raise ErreurAcces(ajout.CLIC_IMPOSSIBLE) from None
        if bouton is None:
            raise _SansObjet(raison)
        if self.rejouer and not self.rejouer.a_ouvert(moment, AJOUT):
            raise HorsEnregistrement("étape absente de l'enregistrement")
        if self.derniere is not None:  # les cookies posés jusqu'ici sont ceux de la fiche
            self.derniere.cookies += self.contexte.cookies()
            self.derniere = None
        self.requetes.clear()
        self.reponses_ajout.clear()
        self.ouvertures.append((moment, AJOUT, datetime.now(timezone.utc)))
        if self.rejouer:
            self.rejouer.ouvrir(moment, AJOUT)
            self.rejeu.changer_d_etape(moment, AJOUT)
            self.rejouer.sauts.clear()
        try:
            if not bouton.evaluate(ajout.DEGAGER):
                raise ErreurAcces(ajout.RECOUVERT)
            bouton.click(timeout=ajout.DELAI_CLIC * 1000)
        except self.Erreur:
            raise ErreurAcces(ajout.CLIC_IMPOSSIBLE) from None
        self._observer_l_ajout()
        if (raison := ajout.juger(self.reponses_ajout)):
            raise ErreurAcces(raison)
        sauts = self.rejouer.sauts if self.rejouer else []
        self.derniere = Observation(url_finale=self.page.url, requetes=[*self.requetes, *sauts],
                                    cookies=self.contexte.cookies(), acces=self.acces)
        return self.derniere

    def _observer_l_ajout(self):
        """Attend la durée d'observation ; une page de paiement est quittée aussitôt."""
        fin = time.monotonic() + duree_ajout(self.durees)
        while (reste := fin - time.monotonic()) > 0:
            self._quitter_le_paiement()
            self.page.wait_for_timeout(min(PAS_AJOUT, reste) * 1000)
        if self.rejeu:
            self.rejeu.attendre_le_calme(duree_ajout(self.durees))
        self._quitter_le_paiement()

    def _quitter_le_paiement(self):
        if est_paiement(self.page.url):
            self._quitter()
            raise ErreurAcces(ajout.VERS_LE_PAIEMENT)

    @staticmethod
    def _juger(vue):
        """Une page de la boutique, hors accueil, doit être servie et ne pas être un défi anti-robot."""
        if vue.statut is not None and vue.statut >= 400 and vue.statut not in classement.STATUTS_REFUS:
            raise ErreurAcces(f"page introuvable ou en erreur (HTTP {vue.statut})")
        if (message := classement.verifier_acces(vue)):
            raise ErreurAcces(message)

    # ---------- ouvrir et observer une page ----------

    def _quitter(self):
        """Page vide : les scripts de la page quittée s'arrêtent, ses derniers cookies lui sont encore attribués."""
        if self.page.url == "about:blank":
            return
        if self.rejeu:
            self.rejeu.quitter_la_page()
        self.page.goto("about:blank")
        self.page.wait_for_timeout(PAUSE_ENTRE_PAGES * 1000)
        if self.derniere is not None:
            self.derniere.cookies += self.contexte.cookies()
            self.derniere = None

    def _ouvrir(self, moment, role, url):
        """Une navigation, jamais retentée. Retourne le statut HTTP ; les requêtes et les sauts repartent de zéro."""
        self._quitter()
        self.requetes.clear()
        self.ouvertures.append((moment, role, datetime.now(timezone.utc)))
        if self.rejouer:
            if not self.rejouer.a_ouvert(moment, role):
                raise HorsEnregistrement("page absente de l'enregistrement")
            self.rejouer.ouvrir(moment, role)
            self.rejeu.ouvrir_la_page(moment, role)
            self.rejouer.sauts.clear()
            url = self.rejouer.arrivee(url)
        try:
            reponse = self.page.goto(url, wait_until="domcontentloaded", timeout=self.delai * 1000)
        except self.Delai:
            raise ErreurAcces("délai dépassé") from None
        except self.Erreur:
            if role != ACCUEIL and self.rejouer and not self.rejouer.contient(url):
                raise HorsEnregistrement("page injoignable") from None
            raise ErreurAcces("boutique injoignable" if role == ACCUEIL else "page injoignable") from None
        return reponse.status if reponse is not None else None

    def _observer(self, moment, role, url):
        """Ouvre une page puis l'observe ; ne relève que les requêtes parties depuis cet appel."""
        statut = self._ouvrir(moment, role, url)
        # Rien à observer sur la page de mot de passe si on va la remplir.
        remplir = self.abreger_mot_de_passe and classement.est_page_mot_de_passe(self.page.url)
        if (statut is None or statut < 400) and not remplir:
            self.page.wait_for_timeout(self.durees[role] * 1000)
            if self.rejeu:
                self.rejeu.attendre_le_calme(self.durees[role])
        try:
            lu = self.page.evaluate(LIRE_PAGE)
        except self.Erreur:
            lu = {"titre": "", "url": self.page.url, "region": "", "demande": None, "shopify": False, "liens": []}
        sauts = self.rejouer.sauts if self.rejouer else []
        self.derniere = Observation(
            statut=statut, url_finale=lu["url"], titre=lu["titre"], requetes=[*self.requetes, *sauts],
            cookies=self.contexte.cookies(), region=lu["region"], shopify=lu["shopify"], demande_par_shopify=lu["demande"],
            acces=self.acces, liens=lu["liens"])
        return self.derniere

    # ---------- refuser, effacer, recharger ----------

    def _refuser(self, observation, attente_bandeau):
        """Remplit `apres` pour chaque page, ou `echec_refus` si le refus ou le rechargement de l'accueil échoue."""
        try:
            self._cliquer(observation, attente_bandeau)
        except ErreurAcces as e:
            observation.echec_refus = str(e)
            return
        try:
            self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)
            # Page vide avant d'effacer : un script de la page quittée ne peut plus reposer de cookie.
            self._quitter()
            self._garder_le_choix()
            self.rechargement = datetime.now(timezone.utc)
            if self.rejouer:
                self.rejouer.recharger()
        except self.Erreur as e:
            observation.echec_refus = f"{RECHARGEMENT} : {str(e).splitlines()[0]}"
            return
        self._revoir_les_pages(observation)

    def _cliquer(self, observation, attente_bandeau):
        """Clique sur le refus, sur la page où le bandeau est apparu : rouverte, sauf si elle est encore affichée."""
        role = observation.page_du_bandeau
        page = next(p for p in observation.pages if p.role == role)
        self.derniere = None  # ce qui suit le clic n'appartient plus à la phase avant consentement
        if role != self.ouvertures[-1][1]:
            self._quitter()
            try:
                self._ouvrir("refus", role, urldefrag(observation.url_finale).url if role == ACCUEIL else page.adresse)
            except ErreurAcces as e:
                raise ErreurAcces(f"{REOUVERTURE} : {e}") from None
            chercher(self.page, self.duree + attente_bandeau, self.Erreur)
            self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)  # la CMP finit de s'installer
        refus = chercher(self.page, attente_bandeau, self.Erreur)[1]
        if refus is None:
            if self.rejeu:
                self.rejeu.noter_l_etat_de_la_page()
            raise ErreurAcces(BANDEAU_PERDU)
        try:
            refus.click(timeout=DELAI_CLIC * 1000)
        except self.Erreur:
            raise ErreurAcces(CLIC_IMPOSSIBLE) from None

    def _revoir_les_pages(self, observation):
        """Les mêmes pages, dans le même ordre. Une page en échec est dite, les suivantes sont revues ; sans
        l'accueil, ou si l'enregistrement rejoué s'arrête là, la visite s'arrête aussi."""
        a_revoir = [page for page in observation.pages if page.statut == classement.FAIT
                    or (page.role == AJOUT and page.raison == ajout.RECOUVERT)]  # le refus a pu dégager le bouton
        for rang, page in enumerate(a_revoir):
            accueil = page.role == ACCUEIL
            if page.role == AJOUT:
                if self._ajouter_apres(page, observation.pages):
                    continue
                for suivante in a_revoir[rang + 1:]:
                    suivante.echouer(classement.APRES_LE_REFUS + classement.NON_VISITEE)
                return
            try:
                vue = self._observer("apres", page.role,
                                     urldefrag(observation.url_finale).url if accueil else page.adresse)
                self._juger(vue)
                revenu = chercher(self.page, 0, self.Erreur)[0].refus_premier_niveau
            except (ErreurAcces, self.Erreur) as e:
                message = str(e).splitlines()[0]
                page.echouer(classement.APRES_LE_REFUS + message)
                page.hors_enregistrement = isinstance(e, HorsEnregistrement)
                if not accueil and not page.hors_enregistrement:
                    continue
                for suivante in a_revoir[rang + 1:]:
                    suivante.echouer(classement.APRES_LE_REFUS + classement.NON_VISITEE)
                if accueil:
                    observation.echec_refus = f"{RECHARGEMENT} : {message}"
                return
            if revenu:  # la boutique a oublié le choix : rien de ce qui suit le refus ne peut lui être reproché
                observation.echec_refus, observation.apres = CHOIX_PERDU, None
                for vue_ in observation.pages:
                    vue_.apres = None
                return
            if accueil:
                observation.apres = vue
            else:
                page.apres = vue

    def _ajouter_apres(self, page, pages):
        """Refait l'ajout après le refus. La raison d'un échec d'avant le choix reste. Faux si l'enregistrement s'arrête là."""
        fiche = next(p for p in pages if p.role == PRODUIT)
        try:
            if fiche.apres is None:
                raise ErreurAcces(classement.FICHE_NON_VISITEE)
            page.apres = self._ajouter("apres")
        except (ErreurAcces, _SansObjet) as e:
            if page.statut == classement.FAIT:
                page.echouer(classement.APRES_LE_REFUS + str(e))
            page.hors_enregistrement = isinstance(e, HorsEnregistrement)
        return not page.hors_enregistrement

    # ---------- accepter, puis changer d'avis (navigateur neuf) ----------

    def accepter_puis_retirer(self, observation, attente_bandeau):
        """Remplit `acceptation` et `retrait`. Un échec n'est dit que dans ces deux scénarios."""
        accepte, retrait = observation.acceptation, observation.retrait
        role = observation.page_du_bandeau
        accueil = urldefrag(observation.url_finale).url
        adresse = accueil if role == ACCUEIL else next(p.adresse for p in observation.pages if p.role == role)
        pages = [(p.role, accueil if p.role == ACCUEIL else p.adresse) for p in observation.pages
                 if p.role == ACCUEIL or (p.role != AJOUT and p.avant is not None)]
        self._tenter(accepte, lambda: self._accepter(accepte, role, adresse, pages, attente_bandeau))
        if accepte.raison:
            retrait.raison = accepte.raison
            return
        self._tenter(retrait, lambda: self._retirer(retrait, accueil, pages, attente_bandeau))

    def _tenter(self, scenario, faire):
        try:
            faire()
        except (ErreurAcces, self.Erreur) as e:
            scenario.raison = str(e).splitlines()[0]
            scenario.hors_enregistrement = isinstance(e, HorsEnregistrement)

    def _cliquer_sur(self, element, echec):
        try:
            element.click(timeout=DELAI_CLIC * 1000)
        except self.Erreur:
            raise ErreurAcces(echec) from None

    def _accepter(self, scenario, role, adresse, pages, attente_bandeau):
        self._ouvrir("accepter", role, adresse)
        chercher_acceptation(self.page, self.duree + attente_bandeau, self.Erreur)
        self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)  # la CMP finit de s'installer
        bouton = chercher_acceptation(self.page, attente_bandeau, self.Erreur)
        if bouton is None:
            raise ErreurAcces(ACCEPTATION_ABSENTE)
        self._cliquer_sur(bouton, CLIC_ACCEPTATION)
        scenario.clics = 1
        self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)
        self._parcourir(scenario, "accepte", pages, ACCORD_PERDU,
                        lambda: chercher_acceptation(self.page, 0, self.Erreur) is not None)

    def _retirer(self, scenario, accueil, pages, attente_bandeau):
        """Rouvre les réglages comme le ferait un visiteur, refuse, note les cookies qui restent, efface, revoit les pages."""
        self._ouvrir("retirer", ACCUEIL, accueil)
        self.page.wait_for_timeout(self.duree * 1000)
        reglages = chercher_reglages(self.page, attente_bandeau, self.Erreur)
        if reglages is None:
            scenario.sans_moyen = True
            raise ErreurAcces(classement.SANS_MOYEN)
        self._cliquer_sur(reglages, CLIC_REGLAGES)
        refus = chercher(self.page, self.duree + attente_bandeau, self.Erreur)[1]
        if refus is None:
            raise ErreurAcces(SANS_REFUS_GLOBAL)
        self._cliquer_sur(refus, CLIC_IMPOSSIBLE)
        scenario.clics = 2
        self.page.wait_for_timeout(min(PAUSE_APRES_CLIC, self.duree) * 1000)
        self._quitter()
        scenario.cookies_restants = self._garder_le_choix()
        self._parcourir(scenario, "retire", pages, CHOIX_PERDU,
                        lambda: chercher(self.page, 0, self.Erreur)[0].refus_premier_niveau)

    def _garder_le_choix(self):
        """Efface tous les cookies sauf ceux du choix et de l'accès. Retourne ceux qui étaient là."""
        cookies = self.contexte.cookies()
        choix = [c for c in cookies if c["name"] in classement.cookies_gardes(self.acces)]
        self.contexte.clear_cookies()
        if choix:
            self.contexte.add_cookies(choix)
        return cookies

    def _parcourir(self, scenario, moment, pages, oubli, bandeau_revenu):
        """Revoit les pages. Une page en échec est dite ; sans l'accueil, ou si le bandeau revient, le scénario est impossible."""
        for role, adresse in pages:
            try:
                vue = self._observer(moment, role, adresse)
                self._juger(vue)
                revenu = bandeau_revenu()
            except HorsEnregistrement:
                raise
            except (ErreurAcces, self.Erreur) as e:
                if role == ACCUEIL:
                    raise
                scenario.pages_non_vues.append((role, str(e).splitlines()[0]))
                continue
            if revenu:
                raise ErreurAcces(oubli)
            scenario.vues.append((role, vue))
        self._quitter()  # les derniers cookies de la dernière page lui sont encore attribués
