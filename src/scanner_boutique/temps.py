"""Ce qui change d'une visite à l'autre : naturel en direct, fixé au rejeu.

En direct, ce module ne sert pas : l'heure, le hasard et l'ordre des réponses restent naturels.

Au rejeu, `VisiteRejouee` fixe trois choses, et laisse le navigateur vivre à son rythme (minuteurs, écran, ouvriers) :
- le hasard : ARGUMENTS (Math.random, partout) et FIGER (Math.random et crypto, dans les cadres) ;
- l'ordre : les réponses sont servies une par une, dans l'ordre des demandes ;
- la date : chaque page part de l'instant où elle a été ouverte à l'enregistrement, puis son heure avance normalement, à la
  seconde près. Le temps passé d'une page à l'autre est donc celui de l'enregistrement, quelle que soit la durée du rejeu.
"""
import re
import time
from collections import Counter

from scanner_boutique import rejeu

ARGUMENTS = ["--js-flags=--random-seed=1"]
EN_ORDRE = {"document", "script", "stylesheet", "xhr", "fetch"}  # une image, une police ou une vidéo n'exécute rien
BLOCAGE = 0.03  # au-delà, une requête XHR synchrone en file bloque peut-être la page : elle passe devant
PATIENCE = 1.0  # secondes laissées à une réponse pour arriver avant de servir la suivante
RAISON = re.compile(r"net::ERR_[A-Z_]+|csp|mixed-content|origin")  # raisons écrites par le navigateur : aucune adresse
ETAT = """() => ({elements: document.querySelectorAll('*').length, scripts: document.scripts.length,
  octets: document.documentElement.outerHTML.length, pret: document.readyState, vide: location.href === 'about:blank'})"""
ARRET = 2.0  # secondes laissées à la réponse en cours pour s'arrêter, à la fermeture
CALME = 1.5  # secondes sans demande ni réponse avant de quitter une page : la durée d'observation peut tomber entre deux

# ECART : millisecondes entre l'heure réelle et celle des pages. Chromium juge l'expiration des cookies à l'heure réelle :
# un cookie posé par script pour 30 minutes doit en garder 30.
# Un script d'initialisation ne se retire pas : à chaque page, REGLER s'ajoute aux précédents et le dernier l'emporte. Il passe
# par un symbole, que l'énumération des noms de la fenêtre ne montre pas.
REGLER = "window[Symbol.for('scanner-boutique')]?.(ECART);"
FIGER = r"""((ecart) => {
  // Un tirage dépend de la ligne de code qui le demande et de son rang, pas de ce que font les autres scripts.
  const suites = new Map();
  const tirer = () => {
    const limite = Error.stackTraceLimit, preparer = Error.prepareStackTrace;
    Error.stackTraceLimit = 3;
    Error.prepareStackTrace = undefined;
    const lieu = String(new Error().stack).split('\n').slice(3).join().replace(/blob:[^)]*?[0-9a-f-]{36}/g, '');
    Error.stackTraceLimit = limite;
    Error.prepareStackTrace = preparer;
    let e = suites.get(lieu);
    if (e === undefined) { e = 7; for (let i = 0; i < lieu.length; i++) e = (e * 31 + lieu.charCodeAt(i)) % 2147483647; }
    e = (e * 48271) % 2147483647 || 1;
    suites.set(lieu, e);
    return e;
  };
  const octets = (a, e) => {
    const v = new Uint8Array(a.buffer, a.byteOffset, a.byteLength);
    for (let i = 0; i < v.length; i++) { e = (e * 48271) % 2147483647; v[i] = e >> 8 & 255; }
    return a;
  };
  Math.random = function random() { return tirer() / 2147483647; };
  Crypto.prototype.getRandomValues = function getRandomValues(a) { return octets(a, tirer()); };
  if (Crypto.prototype.randomUUID) Crypto.prototype.randomUUID = function randomUUID() {
    const v = octets(new Uint8Array(32), tirer());
    return '10000000-1000-4000-8000-100000000000'.replace(/[018]/g, (c, i) => (+c ^ v[i % 32] & 15 >> +c / 4).toString(16));
  };

  Object.defineProperty(window, Symbol.for('scanner-boutique'), {value: (nouveau) => { ecart = nouveau; }});
  const D = Date, reelle = D.now;
  // À la seconde près : un script qui choisit selon la milliseconde ferait un choix différent à chaque rejeu.
  D.now = function now() { return Math.floor((reelle() - ecart) / 1000) * 1000; };
  const duree = Performance.prototype.now;
  Performance.prototype.now = function now() { return Math.floor(duree.call(this) / 100) * 100; };
  window.Date = new Proxy(D, {
    construct: (_, a, cible) => Reflect.construct(D, a.length ? a : [D.now()], cible),
    apply: () => new D(D.now()).toString(),
  });
  D.prototype.constructor = window.Date;
  const cookie = Object.getOwnPropertyDescriptor(Document.prototype, 'cookie');
  Object.defineProperty(Document.prototype, 'cookie', {...cookie, set(texte) {
    cookie.set.call(this, String(texte).replace(/(;\s*expires\s*=)([^;]*)/i, (tout, nom, date) => {
      const t = D.parse(date.trim().replace(/-/g, ' '));
      return isNaN(t) ? tout : nom + new D(t + ecart).toUTCString();
    }));
  }});
  if (window.CookieStore) {
    const poser = CookieStore.prototype.set;
    CookieStore.prototype.set = function set(...a) {
      if (a.length === 1 && a[0] && a[0].expires != null) a[0] = {...a[0], expires: +a[0].expires + ecart};
      return poser.apply(this, a);
    };
  }
})(ECART);"""


class ComptesDePage:
    """Ce qui s'est passé au rejeu pendant qu'une page était ouverte : des nombres par type de requête, jamais d'adresse."""

    def __init__(self, moment, role):
        self.moment, self.role, self.debut = moment, role, time.monotonic()
        self.demandes = []  # (secondes depuis l'ouverture, type) de chaque demande
        self.sorts = {}  # réponse donnée -> nombre par type
        self.autres = Counter()  # requêtes « other » : à quoi le navigateur les destine
        self.absentes = Counter()  # nombre de demandes par adresse absente : seuls les nombres sont montrés
        self.laissees, self.apres_depart = Counter(), Counter()
        self.impatiences = Counter()
        self.emises, self.echecs = Counter(), Counter()  # ce que le navigateur dit de lui-même
        self.documents = []  # réponse enregistrée servie à chaque document : statut, type, taille, page d'origine
        self.etat = None
        self.file_max = 0
        self.fin = None  # secondes entre l'ouverture et le départ

    def demander(self, requete):
        type_ = requete.resource_type
        if self.fin is not None:
            self.apres_depart[type_] += 1
            return
        self.demandes.append((time.monotonic() - self.debut, type_))
        if type_ == "other":  # en-têtes « sec- » : écrits par le navigateur, aucun script ne peut y mettre de contenu
            entetes = requete.headers
            self.autres[entetes.get("sec-purpose") or entetes.get("sec-fetch-dest")
                        or "non précisé"] += 1

    def noter(self, requete, sort):
        self.sorts.setdefault(sort, Counter())[requete.resource_type] += 1
        if sort in rejeu.SANS_REPONSE:
            self.absentes[requete.method, requete.url] += 1

    def quitter(self, file):
        self.laissees.update(route.request.resource_type for route in file)
        self.fin = time.monotonic() - self.debut

    def bilan(self):
        fin = self.fin if self.fin is not None else time.monotonic() - self.debut
        return {"moment": self.moment, "page": self.role, "duree_s": round(fin, 1),
                "demandees": _par_type(type_ for _, type_ in self.demandes),
                "derniere_demande_s": round(self.demandes[-1][0], 1) if self.demandes else None,
                "demandees_dans_la_derniere_seconde": _par_type(t for quand, t in self.demandes if quand > fin - 1),
                "demandees_apres_le_depart": _par_type(self.apres_depart.elements()),
                "reponses": {sort: _par_type(types.elements()) for sort, types in sorted(self.sorts.items())},
                "autres": dict(sorted(self.autres.items())),
                "adresses_absentes": len(self.absentes),
                "absente_la_plus_demandee": max(self.absentes.values(), default=0),
                "laissees_en_file": _par_type(self.laissees.elements()), "file_max": self.file_max,
                "impatiences": _par_type(self.impatiences.elements()),
                "emises_par_le_navigateur": _par_type(self.emises.elements()), "echecs": _par_type(self.echecs.elements()),
                "documents_servis": self.documents, "etat": self.etat}


def _prechargement(requete):
    """Vrai si le navigateur demande ce fichier d'avance, pour une page suivante (en-tête qu'aucun script ne peut écrire)."""
    return requete.headers.get("sec-purpose", "").startswith("prefetch")


def _par_type(types):
    return dict(sorted(Counter(types).items()))


class VisiteRejouee:
    """Sert les réponses enregistrées une par une. Les compteurs se partagent sans montrer la visite."""

    def __init__(self, contexte, page, visite):
        from playwright.sync_api import Error
        self._Erreur = Error
        self._page, self._visite = page, visite
        self._file, self._en_vol = [], set()  # demandes à servir, réponses en cours d'arrivée
        self._laissees = []  # demandes encore en file au moment de quitter chaque page
        self._pages = []  # ComptesDePage de chaque page ouverte
        self._en_attente = []  # préchargements laissés sans réponse jusqu'à la fermeture
        self._sert = self._ferme = False
        self._activite = time.monotonic()  # dernière demande ou réponse, préchargements exceptés
        self._arrivees = self._erreurs = self._impatiences = 0
        self._terminees = set()
        self._annulees = 0  # demandes annulées par la page avant d'être servies
        self._servies = Counter()
        self._debut = time.monotonic()
        self._contexte = contexte
        contexte.add_init_script(FIGER.replace("ECART", self._ecart(visite.instant)))
        contexte.route("**/*", self._recevoir)
        contexte.on("requestfinished", self._finie)
        contexte.on("requestfailed", self._finie)
        contexte.on("request", self._emise)
        contexte.on("requestfailed", self._echouee)
        page.on("framenavigated", self._document_arrive)
        page.on("pageerror", self._erreur_de_script)

    @staticmethod
    def _ecart(instant):
        """Millisecondes à retirer à l'heure réelle pour qu'il soit `instant`, à la seconde entière : la seconde change alors
        au même moment de la page à chaque rejeu."""
        return str(round((time.time() - int(instant.timestamp())) * 1000))

    def ouvrir_la_page(self, moment, role):
        self._pages.append(ComptesDePage(moment, role))
        if (instant := self._visite.ouverture(moment, role)):
            self._contexte.add_init_script(REGLER.replace("ECART", self._ecart(instant)))

    def changer_d_etape(self, moment, role):
        """L'ajout au panier se fait sur la page affichée : rien n'est abandonné, mais les comptes repartent de zéro."""
        self._pages[-1].quitter([])
        self.ouvrir_la_page(moment, role)

    def quitter_la_page(self):
        """Abandonne les demandes encore en file : servies plus tard, elles prendraient les réponses de la page suivante."""
        self._laissees.append(len(self._file))
        self._pages[-1].quitter(self._file)
        while self._file:
            self._file.pop(0).abort("failed")

    def fermer(self):
        """À appeler avant de fermer le contexte : plus rien n'est servi, et aucune demande ne reste suspendue. Playwright
        écrirait sinon une trace d'erreur pour chacune."""
        self._ferme = True
        limite = time.monotonic() + ARRET
        try:
            while self._sert and time.monotonic() < limite:
                self._page.wait_for_timeout(5)  # laisse finir la réponse en cours
        except self._Erreur:
            pass  # page déjà fermée : la réponse en cours s'arrête d'elle-même (voir _recevoir)
        for route in [*self._file, *self._en_attente]:
            self._abandonner(route)
        self._file.clear()

    def _abandonner(self, route):
        try:
            route.abort("failed")
        except self._Erreur:
            pass  # sa page n'existe plus

    def attendre_le_calme(self, duree):
        """Prolonge l'observation, au plus de `duree` secondes, tant que des demandes s'enchaînent."""
        fin, calme = time.monotonic() + duree, min(CALME, duree)
        while time.monotonic() < min(fin, self._activite + calme):
            self._page.wait_for_timeout(50)

    def _finie(self, requete):  # Playwright 1.63 refuse une méthode native (set.discard) comme gestionnaire
        self._en_vol.discard(requete)
        self._terminees.add(requete)
        # Page rechargée ou cadre retiré : une demande annulée dans la file ne finirait jamais et ferait attendre les autres.
        for route in [r for r in self._file if r.request == requete]:
            self._file.remove(route)
            self._annulees += 1
            self._abandonner(route)

    def _emise(self, requete):
        if self._pages:
            self._pages[-1].emises[requete.resource_type] += 1

    def _echouee(self, requete):
        if self._pages:
            raison = str(requete.failure or "")
            self._pages[-1].echecs[raison if RAISON.fullmatch(raison) else "autre"] += 1

    def noter_l_etat_de_la_page(self):
        """Ce que contient la page affichée, en nombres : pour comprendre un bandeau qui ne revient pas."""
        try:
            self._pages[-1].etat = self._page.evaluate(ETAT)
        except self._Erreur:
            pass

    def _document_arrive(self, _):
        self._arrivees += 1

    def _erreur_de_script(self, _):
        self._erreurs += 1

    def _recevoir(self, route):
        """Une demande arrive ; si aucune autre n'est en train d'être servie, celle-ci vide la file."""
        self._servies[route.request.resource_type] += 1
        if self._ferme:
            return self._abandonner(route)
        if route.request in self._terminees:  # annulée avant même d'arriver ici
            self._annulees += 1
            return self._abandonner(route)
        self._file.append(route)
        self._pages[-1].demander(route.request)
        self._pages[-1].file_max = max(self._pages[-1].file_max, len(self._file))
        if self._sert:
            return
        self._sert = True
        try:
            while self._file and not self._ferme:
                self._servir(self._file.pop(0))
        except self._Erreur:
            if not self._ferme and not self._page.is_closed():
                raise
        finally:
            self._sert = False

    def _repondre(self, route):
        avance = _prechargement(route.request)
        requete = route.request
        sort = self._visite.servir(route, avance)
        self._pages[-1].noter(requete, sort)
        if requete.is_navigation_request() and self._visite.derniere:
            self._pages[-1].documents.append(self._visite.derniere)
        if avance and sort in rejeu.SANS_REPONSE:
            self._en_attente.append(route)
        if not avance:
            self._activite = time.monotonic()

    def _servir(self, route):
        requete, arrivees = route.request, self._arrivees
        if requete.resource_type not in EN_ORDRE:
            return self._repondre(route)
        self._en_vol.add(requete)
        self._repondre(route)
        document, depart = requete.is_navigation_request(), time.monotonic()
        # Un document n'est « fini » qu'une fois ses scripts chargés : son arrivée suffit.
        while requete in self._en_vol and not self._ferme and not (document and self._arrivees > arrivees):
            attente = time.monotonic() - depart
            if attente > PATIENCE:
                self._impatiences += 1
                self._pages[-1].impatiences[requete.resource_type] += 1
                break
            if attente > BLOCAGE and (xhr := next((r for r in self._file if r.request.resource_type == "xhr"), None)):
                self._file.remove(xhr)
                self._repondre(xhr)
            self._page.wait_for_timeout(1)

    def diagnostic(self):
        return {"duree_s": round(time.monotonic() - self._debut, 1), "servies": dict(sorted(self._servies.items())),
                "servies_par_repli": self._visite.replis,
                "absentes_de_l_enregistrement": self._visite.absentes, "en_file": len(self._file),
                "annulees_en_file": self._annulees,
                "laissees_en_file_par_page": self._laissees,
                "jamais_finies": dict(sorted(Counter(r.resource_type for r in self._en_vol).items())),
                "impatiences": self._impatiences, "documents_arrives": self._arrivees, "cadres": len(self._page.frames),
                "ouvriers_actifs": len(self._page.workers), "erreurs_de_script": self._erreurs,
                "par_page": [{**page.bilan(), **self._visite.enregistrees(page.moment, page.role)} for page in self._pages]}
