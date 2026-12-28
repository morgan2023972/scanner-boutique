"""Ce qui change d'une visite à l'autre : naturel en direct, fixé au rejeu.

En direct, ce module ne sert pas : l'heure, le hasard et l'ordre des réponses restent naturels.

Au rejeu, `VisiteRejouee` fixe trois choses, et laisse le navigateur vivre à son rythme (minuteurs, écran, ouvriers) :
- le hasard : ARGUMENTS (Math.random, partout) et FIGER (Math.random et crypto, dans les cadres) ;
- l'ordre : les réponses sont servies une par une, dans l'ordre des demandes ;
- la date : les pages partent de l'instant de l'enregistrement, puis leur heure avance normalement, à la seconde près.
"""
import time
from collections import Counter

ARGUMENTS = ["--js-flags=--random-seed=1"]
EN_ORDRE = {"document", "script", "stylesheet", "xhr", "fetch"}  # une image, une police ou une vidéo n'exécute rien
BLOCAGE = 0.03  # au-delà, une requête XHR synchrone en file bloque peut-être la page : elle passe devant
PATIENCE = 0.25  # secondes laissées à une réponse pour arriver avant de servir la suivante

# ECART : millisecondes entre l'heure réelle et celle des pages. Chromium juge l'expiration des cookies à l'heure réelle :
# un cookie posé par script pour 30 minutes doit en garder 30.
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


class VisiteRejouee:
    """Sert les réponses enregistrées une par une. Les compteurs se partagent sans montrer la visite."""

    def __init__(self, contexte, page, visite):
        self._page, self._visite = page, visite
        self._file, self._en_vol = [], set()  # demandes à servir, réponses en cours d'arrivée
        self._laissees = []  # demandes encore en file au moment de quitter chaque page
        self._sert = False
        self._arrivees = self._erreurs = self._impatiences = 0
        self._servies = Counter()
        self._debut = time.monotonic()
        ecart = round((time.time() - int(visite.instant.timestamp())) * 1000)
        contexte.add_init_script(FIGER.replace("ECART", str(ecart)))
        contexte.route("**/*", self._recevoir)
        contexte.on("requestfinished", self._finie)
        contexte.on("requestfailed", self._finie)
        page.on("framenavigated", self._document_arrive)
        page.on("pageerror", self._erreur_de_script)

    def quitter_la_page(self):
        """Abandonne les demandes encore en file : servies plus tard, elles prendraient les réponses de la page suivante."""
        self._laissees.append(len(self._file))
        while self._file:
            self._file.pop(0).abort("failed")

    def _finie(self, requete):  # Playwright 1.63 refuse une méthode native (set.discard) comme gestionnaire
        self._en_vol.discard(requete)

    def _document_arrive(self, _):
        self._arrivees += 1

    def _erreur_de_script(self, _):
        self._erreurs += 1

    def _recevoir(self, route):
        """Une demande arrive ; si aucune autre n'est en train d'être servie, celle-ci vide la file."""
        self._servies[route.request.resource_type] += 1
        self._file.append(route)
        if self._sert:
            return
        self._sert = True
        try:
            while self._file:
                self._servir(self._file.pop(0))
        finally:
            self._sert = False

    def _servir(self, route):
        requete, arrivees = route.request, self._arrivees
        if requete.resource_type not in EN_ORDRE:
            return self._visite.servir(route)
        self._en_vol.add(requete)
        self._visite.servir(route)
        document, depart = requete.is_navigation_request(), time.monotonic()
        # Un document n'est « fini » qu'une fois ses scripts chargés : son arrivée suffit.
        while requete in self._en_vol and not (document and self._arrivees > arrivees):
            attente = time.monotonic() - depart
            if attente > PATIENCE:
                self._impatiences += 1
                break
            if attente > BLOCAGE and (xhr := next((r for r in self._file if r.request.resource_type == "xhr"), None)):
                self._file.remove(xhr)
                self._visite.servir(xhr)
            self._page.wait_for_timeout(1)

    def diagnostic(self):
        return {"duree_s": round(time.monotonic() - self._debut, 1), "servies": dict(sorted(self._servies.items())),
                "servies_par_repli": self._visite.replis,
                "absentes_de_l_enregistrement": self._visite.absentes, "en_file": len(self._file),
                "laissees_en_file_par_page": self._laissees,
                "jamais_finies": dict(sorted(Counter(r.resource_type for r in self._en_vol).items())),
                "impatiences": self._impatiences, "documents_arrives": self._arrivees, "cadres": len(self._page.frames),
                "ouvriers_actifs": len(self._page.workers), "erreurs_de_script": self._erreurs}
