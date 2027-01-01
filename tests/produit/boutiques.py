"""Boutiques factices du scanner : aide des tests (ce n'est pas un test).

Une boutique = un dossier tests/fixtures/boutiques/<nom>/ avec routes.json :
  {"url": <page de départ>, "routes": {<url sans requête>: <spec>}, "vides": [<url>, ...]}
Une spec est {"fichier": "page.html"} (page du dossier), {"statut": 302, "location": <url>}, {"corps": "...",
"type": "...", "entetes": {...}}, {"gif": [largeur, hauteur], "poids": octets} (image valide, alourdie), {"action": "abandon"} (connexion refusée) ou {"action": "attendre"} (jamais de
réponse). Une clé « POST <url> » répond à un envoi de formulaire ; {"mot_de_passe": <attendu>, "bon": <spec>,
"faux": <spec>} y juge le champ `password`. Les envois sont notés dans `envois`. Les « vides » répondent 200 avec un corps vide. Tout le reste est une requête non prévue : abandonnée,
notée dans `non_prevues`, et `lancer()` échoue (SG1). Aucun test ne touche le réseau : le Routeur intercepte
`context.route("**/*")`, donc les requêtes des pages, des iframes et des bacs à sable.
Une visite ouvre quatre pages. Une boutique dont routes.json ne cite ni collection, ni fiche produit, ni panier reçoit
des pages neutres (PAGES_NEUTRES) : elles n'appellent aucun tiers et ne posent aucun cookie.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

RACINE = Path(__file__).resolve().parents[2]
BOUTIQUES = RACINE / "tests" / "fixtures" / "boutiques"
LANCEUR = Path(__file__).with_name("lanceur.py")
TYPES = {".html": "text/html; charset=utf-8", ".js": "application/javascript", ".css": "text/css",
         ".gif": "image/gif"}
DATE = "2026-12-22T10:00:00"
# Durées de test : le document a 10 s (45 s en production), l'observation dure 0,5 s (30 s en production), le bandeau est
# cherché pendant 0,5 s après elle (5 s en production). Sans ajout au panier ni
# acceptation : ils ont leurs propres tests (V3.1f, V3.1g).
RAPIDE = ["--date", DATE, "--observation", "0.5", "--delai", "10", "--attente-bandeau", "0.5", "--sans-ajout",
          "--sans-acceptation"]


# Aucun lien sur l'accueil : la collection est donc /collections/all, et la fiche est trouvée sur la collection.
PAGES_NEUTRES = {
    "collections/all": '<!doctype html><title>Collection</title><a href="/products/neutre">Produit</a>',
    "products/neutre": "<!doctype html><title>Produit</title>",
    "cart": "<!doctype html><title>Panier vide</title>"}


def sans_requete(url):
    s = urlsplit(url)
    return f"{s.scheme}://{s.netloc}{s.path}"


def gif(largeur, hauteur, poids):
    """GIF valide de ces dimensions, complété après sa marque de fin jusqu'à `poids` octets."""
    octets = (b"GIF89a" + largeur.to_bytes(2, "little") + hauteur.to_bytes(2, "little") + b"\x80\0\0\0\0\0\xff\xff\xff"
              b",\0\0\0\0\x01\0\x01\0\0\x02\x02D\x01\0;")
    return octets + bytes(range(256)) * ((poids - len(octets)) // 256 + 1)


class Routeur:
    def __init__(self, nom, statut=None, titre=None):
        self.dossier = BOUTIQUES / nom
        data = json.loads((self.dossier / "routes.json").read_bytes().decode("utf-8"))
        self.url = data["url"]
        self.routes = dict(data.get("routes", {}))
        for url in data.get("vides", []):
            self.routes[url] = {}
        origine = "{0.scheme}://{0.netloc}/".format(urlsplit(self.url))
        if not any(r.startswith(tuple(origine + c for c in ("collections/", "products/", "cart"))) for r in self.routes):
            self.routes.update({origine + chemin: {"corps": corps, "type": TYPES[".html"]}
                                for chemin, corps in PAGES_NEUTRES.items()})
        # Playwright n'intercepte pas la requête qui suit une réponse 3xx servie par fulfill : elle partirait sur le
        # vrai réseau. Une boutique factice redirige donc côté client (location.replace), jamais par un 3xx.
        for url, spec in self.routes.items():
            if "location" in spec or 300 <= spec.get("statut", 200) < 400:
                raise ValueError(f"{nom} : redirection 3xx interdite dans routes.json ({url})")
        self.statut = statut
        self.titre = titre
        self.demandes = []
        self.non_prevues = []
        self.envois = []
        self.installe = False

    def installer(self, context):
        self.installe = True
        context.route("**/*", self.gerer)
        context.on("request", self.verifier_redirection)

    def verifier_redirection(self, requete):
        # Filet : une requête née d'une redirection côté serveur n'est pas routée, donc partirait sur le réseau.
        if requete.redirected_from is not None:
            self.non_prevues.append(requete.url + " (redirection non interceptée)")

    def gerer(self, route):
        url = route.request.url
        cle = sans_requete(url)
        self.demandes.append(url)
        envoi = getattr(route.request, "method", "GET") == "POST"
        if envoi:
            self.envois.append([cle, route.request.post_data or ""])
        spec = self.routes.get(f"POST {cle}") if envoi else None
        spec = self.routes.get(cle) if spec is None else spec
        if spec is not None and "mot_de_passe" in spec:
            recu = parse_qs(self.envois[-1][1]).get("password")
            spec = spec["bon"] if recu == [spec["mot_de_passe"]] else spec["faux"]
        if spec is None:
            if cle.endswith("/favicon.ico"):
                return route.fulfill(status=204)
            self.non_prevues.append(url)
            return route.abort("failed")
        action = spec.get("action")
        if action == "attendre":
            return  # jamais de réponse
        if action == "abandon":
            return route.abort("connectionrefused")
        statut = spec.get("statut", 200)
        if cle == sans_requete(self.url) and self.statut is not None:
            statut = self.statut
        entetes = dict(spec.get("entetes", {}))
        if "location" in spec:
            entetes["location"] = spec["location"]
        if "gif" in spec:
            corps, type_ = gif(*spec["gif"], spec["poids"]), "image/gif"
        elif "fichier" in spec:
            corps = (self.dossier / spec["fichier"]).read_bytes().decode("utf-8")
            if self.titre is not None:
                corps = corps.replace("{{TITRE}}", self.titre)
            type_ = spec.get("type", TYPES[".html"])
        else:
            corps = spec.get("corps", "")
            type_ = spec.get("type") or TYPES.get(Path(urlsplit(url).path).suffix, "text/plain")
        route.fulfill(status=statut, headers={"content-type": type_, **entetes}, body=corps)


class Resultat(NamedTuple):
    code: int
    out: str
    err: str
    journal: dict


def lancer_brut(boutique, *args, statut=None, titre=None, variables=None):
    """Lance le scanner (sous-processus, PYTHONUTF8=1) contre la boutique factice. Ne juge pas le journal.

    `variables` : variables d'environnement du scanner ; celles du poste (SCANNER_*) sont retirées."""
    with tempfile.TemporaryDirectory() as tmp:
        journal = Path(tmp) / "journal.json"
        cmd = [sys.executable, str(LANCEUR), boutique, str(journal)]
        if statut is not None:
            cmd += ["--statut", str(statut)]
        if titre is not None:
            cmd += ["--titre", titre]
        cmd += ["--", *map(str, args)]
        poste = {k: v for k, v in os.environ.items() if not k.upper().startswith("SCANNER_")}
        env = {**poste, **(variables or {}), "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
        p = subprocess.run(cmd, capture_output=True, env=env, timeout=180)
        if journal.exists():
            donnees = json.loads(journal.read_bytes().decode("utf-8"))
        else:
            donnees = {"demandes": [], "non_prevues": [], "envois": [], "installe": False}
    assert b"\r" not in p.stdout, "fins de ligne CRLF sur la sortie standard (LF attendu)"
    return Resultat(p.returncode, p.stdout.decode("utf-8"), p.stderr.decode("utf-8").replace("\r\n", "\n"), donnees)


def lancer(boutique, *args, statut=None, titre=None, variables=None):
    """Comme lancer_brut, mais échoue si une requête n'était pas prévue ou si le contexte n'a pas été intercepté."""
    r = lancer_brut(boutique, *args, statut=statut, titre=titre, variables=variables)
    if r.journal["non_prevues"]:
        raise AssertionError("requête non prévue : " + ", ".join(r.journal["non_prevues"]))
    if not r.journal["installe"]:
        raise AssertionError("le contexte du navigateur n'a pas été intercepté (preparer_contexte non appelé)")
    return r


def scan(boutique, *args, statut=None, titre=None, variables=None):
    """Lance avec --json et les durées de test ; retourne (résultat, scan.json décodé)."""
    r = lancer(boutique, "--json", *RAPIDE, *args, statut=statut, titre=titre, variables=variables)
    return r, json.loads(r.out)


def nb_demandes(resultat, url):
    return sum(1 for u in resultat.journal["demandes"] if sans_requete(u) == sans_requete(url))
