"""V3.1a SG3 : --enregistrer et --rejouer.

Un rejeu tourne avec le Routeur de la boutique vide `rejeu-garde` : toute requête qui échapperait au rejeu lui arriverait,
serait notée « non prévue » et ferait échouer `scan()`.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import hars
from boutiques import DATE, scan
from hars import HTML, JS, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"


def rejouer(chemin, *args):
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), *args)
    assert r.journal["demandes"] == []  # rien n'atteint le Routeur : le rejeu répond ou abandonne lui-même
    return r, data


def avant(data):
    return data["phases"]["avant_consentement"]


def interdire_navigateur(monkeypatch):
    from scanner_boutique import navigateur as nav

    def interdit(*args, **kwargs):
        raise AssertionError("un navigateur a été ouvert")

    monkeypatch.setattr(nav, "observer", interdit)


# ---------- SG3a, SG3b, SG3d : aller-retour des boutiques factices ----------

@navigateur
@pytest.mark.parametrize("boutique,options", [
    ("refus-respecte", ["--pays", "FR"]), ("refus-ignore", []), ("hotes-apres-refus", []), ("sans-refus", []),
    ("bandeau-iframe", []), ("region-refus", ["--pays", "FR"]), ("cookies-script", [])])
def test_SG3_visite_enregistree_puis_rejouee_a_l_identique(tmp_path, boutique, options):
    chemin = tmp_path / "visite.har"
    direct, _ = scan(boutique, *options, "--enregistrer", str(chemin))
    assert direct.out == scan(boutique, *options)[0].out  # enregistrer ne change pas le résultat
    un, deux = rejouer(chemin, *options)[0], rejouer(chemin, *options)[0]
    assert un.out.encode("utf-8") == deux.out.encode("utf-8")
    assert un.out == direct.out and un.code == direct.code and un.err == direct.err


@navigateur
def test_SG3a_le_har_contient_les_trois_ouvertures_de_l_accueil_et_l_url_saisie(tmp_path):
    chemin = tmp_path / "visite.har"
    scan("refus-ignore", "--enregistrer", str(chemin))
    log = json.loads(chemin.read_bytes().decode("utf-8"))["log"]
    pages = [e for e in log["entries"] if e["request"]["url"] == URL]
    # Avant, réouverture pour refuser, après. Le même document n'est écrit qu'une fois ; les suivants y renvoient.
    assert len(pages) == 3 and "Bandeau OneTrust" in pages[0]["response"]["content"]["text"]
    premier = log["entries"].index(pages[0])
    assert [p["response"]["content"]["_scanner_boutique"] for p in pages[1:]] == [{"identique_a": premier}] * 2
    assert log["_scanner_boutique"]["url"] == URL and log["_scanner_boutique"]["rechargement"]


@navigateur
def test_SG3a_une_visite_en_echec_est_quand_meme_enregistree(tmp_path):
    chemin = tmp_path / "visite.har"
    r, _ = scan("defi", "--enregistrer", str(chemin), titre="Just a moment...")
    assert r.code == 2 and chemin.is_file()
    r, data = rejouer(chemin)
    assert r.code == 2 and data["erreurs"] == ["accès refusé par la boutique"]


# ---------- SG3a : ce qui manque au HAR est abandonné ----------

@navigateur
def test_SG3a_requete_absente_du_har_abandonnee_et_rejeux_identiques(tmp_path):
    page = ('<script>window.Shopify = {};</script><script src="https://absent.example/a.js"></script>'
            '<script src="https://sans-reponse.example/b.js"></script>'
            '<script>document.cookie = "apres=1; domain=.exemple.test; path=/";'
            'try { new WebSocket("wss://prise.example/"); } catch (e) {}</script>')
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, page, HTML),
                                            entree("https://sans-reponse.example/b.js", statut=-1)))
    (r1, data), (r2, _) = rejouer(chemin), rejouer(chemin)
    assert r1.out.encode("utf-8") == r2.out.encode("utf-8") and r1.code == 1
    # La boutique a bien tenté de les joindre : les hôtes sont listés, mais aucune réponse n'a été inventée.
    assert avant(data)["hotes_contactes"] == ["absent.example", "exemple.test", "sans-reponse.example"]
    assert [c["nom"] for c in avant(data)["cookies_autres"]] == ["apres"]  # la page a continué


@navigateur
def test_SG3a_adresse_absente_du_har_boutique_injoignable(tmp_path):
    chemin = ecrire(tmp_path / "v.har", har(entree("https://autre.test/", "x", HTML), url="https://autre.test/"))
    r, data = rejouer(chemin)
    assert r.code == 2 and data["erreurs"] == ["boutique injoignable"] and data["url"] == URL


def test_SG3a_chromium_est_lance_sans_resolution_de_nom_ni_proxy_en_rejeu():
    from scanner_boutique import rejeu
    assert "--host-resolver-rules=MAP * ~NOTFOUND" in rejeu.ARGUMENTS_HORS_LIGNE
    assert "--no-proxy-server" in rejeu.ARGUMENTS_HORS_LIGNE


# ---------- fidélité : redirections, cookies multiples, deux réponses pour la même URL ----------

@navigateur
def test_rejeu_redirections_suivies_dans_le_har_et_sauts_comptes(tmp_path):
    page = ('<script>window.Shopify = {};</script><script src="https://un.example/a.js"></script>'
            '<iframe src="https://cadre.example/x"></iframe>')
    chemin = ecrire(tmp_path / "v.har", har(
        entree(URL, "", ("Location", "https://www.exemple.test/fr"), statut=301),
        entree("https://www.exemple.test/fr", page, HTML, ("Set-Cookie", "theme=1; Path=/"),
               ("Set-Cookie", "_ga=GA1; Path=/; Domain=exemple.test")),
        entree("https://un.example/a.js", "", ("location", "https://deux.example/b.js"), statut=302),
        entree("https://deux.example/b.js", 'document.cookie = "venu_de_deux=1; path=/";', JS, binaire=True),
        entree("https://cadre.example/x", "", ("location", "/y"), statut=302),
        entree("https://cadre.example/y", '<script src="https://trois.example/c.js"></script>', HTML),
        entree("https://trois.example/c.js", "", JS), neutres="https://www.exemple.test/"))
    r, data = rejouer(chemin)
    assert r.code == 1 and data["erreurs"] == [] and data["url"] == URL
    assert avant(data)["hotes_contactes"] == ["cadre.example", "deux.example", "exemple.test", "trois.example",
                                             "un.example", "www.exemple.test"]
    assert [t["nom"] for t in avant(data)["trouvailles"] if t["type"] == "cookie"] == ["_ga"]
    assert [c["nom"] for c in avant(data)["cookies_autres"]] == ["theme", "venu_de_deux"]


@navigateur
def test_rejeu_le_rechargement_recoit_la_deuxieme_reponse(tmp_path):
    premiere = '<div id="onetrust-banner-sdk"><button>Tout refuser</button></div>'
    seconde = '<script>document.cookie = "_fbp=1; domain=.exemple.test; path=/";</script>'
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, premiere, HTML), entree(URL, seconde, HTML, secondes=61)))
    r, data = rejouer(chemin)
    assert r.code == 1 and data["bandeau"]["type"] == "onetrust" and avant(data)["trouvailles"] == []
    assert [t["nom"] for t in data["phases"]["apres_refus"]["trouvailles"]] == ["_fbp"]


class FausseRoute:
    def __init__(self, url, methode="GET"):
        self.request = type("FausseRequete", (), {"url": url, "method": methode,
                                                  "is_navigation_request": lambda self: False})()
        self.reponse = None

    def abort(self, code="failed"):
        self.reponse = "abandon"

    def fulfill(self, **kwargs):
        self.reponse = kwargs


def servir(rejeu, url, methode="GET"):
    route = FausseRoute(url, methode)
    rejeu.servir(route)
    return route.reponse


def test_rejeu_nieme_reponse_puis_la_derniere_methode_et_fragment(tmp_path):
    from scanner_boutique import rejeu
    u = "https://a.example/x?i=1"
    visite = rejeu.lire(ecrire(tmp_path / "v.har", har(entree(u, "un", JS), entree(u, "deux", JS),
                                                       entree(u, "post", JS, methode="POST"))))
    assert [servir(visite, u + "#f")["body"] for _ in range(3)] == [b"un", b"deux", b"deux"]
    assert servir(visite, u, "POST")["body"] == b"post"
    assert servir(visite, "https://a.example/x?i=2") == servir(visite, "https://a.example/x") == "abandon"


def test_rejeu_304_sert_la_reponse_complete_et_retire_les_entetes_de_transport(tmp_path):
    from scanner_boutique import rejeu
    u = "https://a.example/x.js"
    visite = rejeu.lire(ecrire(tmp_path / "v.har", har(
        entree(u, "plein", JS, ("Content-Encoding", "gzip"), ("Content-Length", "3")),
        entree(u, statut=304, secondes=61))))
    visite.recharger()
    assert servir(visite, u) == {"status": 200, "headers": {"content-type": "application/javascript"}, "body": b"plein"}


def test_rejeu_boucle_de_redirections_abandonnee(tmp_path):
    from scanner_boutique import rejeu
    u = "https://a.example/x"
    visite = rejeu.lire(ecrire(tmp_path / "v.har", har(entree(u, "", ("location", u), statut=302))))
    assert servir(visite, u) == "abandon"


@pytest.mark.parametrize("cookie,attendu", [
    ("a=1; Expires=Tue, 22 Dec 2026 10:30:00 GMT; Path=/", "a=1; Expires=Fri, 01 Jan 2027 10:30:00 GMT; Path=/"),
    ("a=1; expires=Tue, 22-Dec-2026 10:30:00 GMT", "a=1; Expires=Fri, 01 Jan 2027 10:30:00 GMT"),
    ("a=1; Max-Age=1800; Path=/", "a=1; Max-Age=1800; Path=/"), ("a=1; Expires=jamais", "a=1; Expires=jamais"),
    ("expires=1; Path=/", "expires=1; Path=/")])
def test_rejeu_expiration_decalee_de_l_ecart_avec_l_enregistrement(cookie, attendu):
    from scanner_boutique import rejeu
    assert rejeu.decaler_expiration(cookie, hars.DEBUT, hars.DEBUT + timedelta(days=10)) == attendu


@navigateur
def test_rejeu_un_cookie_de_30_minutes_vit_encore_dans_un_vieil_enregistrement(tmp_path):
    vieux = har(entree(URL, "x", HTML, ("Set-Cookie", "_ga=1; Path=/; Expires=Wed, 01 Jan 2020 10:30:00 GMT"),
                       ("Set-Cookie", "parti=1; Path=/; Expires=Wed, 01 Jan 2020 09:00:00 GMT")), rechargement=None)
    vieux["log"]["entries"][0]["startedDateTime"] = "2020-01-01T10:00:00.000Z"
    _, data = rejouer(ecrire(tmp_path / "v.har", vieux))
    assert [t["nom"] for t in avant(data)["trouvailles"]] == ["_ga"] and avant(data)["cookies_autres"] == []


# ---------- SG3c et arguments : code 2 sans navigateur ----------

HARS_INVALIDES = {
    "absent": None, "vide": b"", "pas du json": b"<html>", "json sans log": b"{}", "liste": b"[]",
    "sans entrees": json.dumps(har()).encode(), "entree sans reponse": b'{"log": {"entries": [{"request": {}}]}}',
    "binaire": b"\xff\xfe\x00PK"}


@pytest.mark.parametrize("nom", sorted(HARS_INVALIDES))
@pytest.mark.parametrize("url", [[], [URL]])
def test_SG3c_har_inutilisable_code_2_sans_navigateur(monkeypatch, capsys, tmp_path, nom, url):
    from scanner_boutique import cli
    interdire_navigateur(monkeypatch)
    chemin = tmp_path / "v.har"
    if HARS_INVALIDES[nom] is not None:
        chemin.write_bytes(HARS_INVALIDES[nom])
    assert cli.main([*url, "--rejouer", str(chemin), "--json", "--date", DATE]) == 2
    sortie = capsys.readouterr()
    data = json.loads(sortie.out)
    assert data["code_sortie"] == 2 and data["erreurs"][0].startswith("HAR ")
    assert sortie.err == f"erreur : {data['erreurs'][0]}\n"


def test_SG3c_un_dossier_n_est_pas_un_har(monkeypatch, capsys, tmp_path):
    from scanner_boutique import cli
    interdire_navigateur(monkeypatch)
    assert cli.main(["--rejouer", str(tmp_path)]) == 2 and capsys.readouterr().err.startswith("erreur : HAR ")


@pytest.mark.parametrize("url_du_har", ["https://exemple.test/", None])
def test_rejouer_sans_url_la_lit_dans_le_har(monkeypatch, capsys, tmp_path, url_du_har):
    from scanner_boutique import cli
    from scanner_boutique import navigateur as nav
    from scanner_boutique.classement import Observation
    vues = []

    def observer(url, *args, **kwargs):
        vues.append((url, kwargs["rejouer"].url, kwargs["enregistrer"]))
        return Observation()

    monkeypatch.setattr(nav, "observer", observer)
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, "x", HTML), url=url_du_har))
    assert cli.main(["--rejouer", str(chemin), "--json", "--date", DATE]) == 0
    assert vues == [(URL, URL, None)] and json.loads(capsys.readouterr().out)["url"] == URL


@pytest.mark.parametrize("cas", ["existe", "dossier absent", "extension"])
def test_enregistrer_destination_refusee_code_2_sans_navigateur(monkeypatch, capsys, tmp_path, cas):
    from scanner_boutique import cli
    interdire_navigateur(monkeypatch)
    chemin = {"existe": tmp_path / "v.har", "dossier absent": tmp_path / "non" / "v.har",
              "extension": tmp_path / "v.zip"}[cas]
    if cas == "existe":
        chemin.write_bytes(b"precieux")
    assert cli.main([URL, "--enregistrer", str(chemin)]) == 2
    assert capsys.readouterr().err.startswith("erreur : enregistrement impossible : ")
    assert [p.name for p in tmp_path.iterdir()] == (["v.har"] if cas == "existe" else [])
    assert cas != "existe" or chemin.read_bytes() == b"precieux"


@pytest.mark.parametrize("args", [[], [URL, "--enregistrer", "a.har", "--rejouer", "b.har"]])
def test_arguments_incompatibles_code_2(monkeypatch, capsys, args):
    from scanner_boutique import cli
    interdire_navigateur(monkeypatch)
    assert cli.main(args) == 2 and capsys.readouterr().out == ""


def test_le_bloc_ajoute_au_har_date_le_rechargement_en_utc(tmp_path):
    from scanner_boutique import rejeu
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, "un", HTML), entree(URL, "deux", HTML, secondes=61), url=None))
    rejeu.completer(chemin, URL, datetime(2026, 12, 22, 10, 1, tzinfo=timezone.utc))
    visite = rejeu.lire(chemin)
    assert visite.url == URL and servir(visite, URL)["body"] == servir(visite, URL)["body"] == b"un"
    visite.recharger()
    assert servir(visite, URL)["body"] == b"deux"
