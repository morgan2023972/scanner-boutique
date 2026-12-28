"""V3.1b : boutique de développement protégée, ouverte avec le mot de passe de l'utilisateur."""
import base64
import json
import sys
from pathlib import Path
from urllib.parse import quote, quote_plus

import pytest

from boutiques import DATE, RAPIDE, lancer, lancer_brut, nb_demandes, scan

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL, MDP = "https://exemple.test/", 'S3cret&é+ x%/"9'  # le même que dans protegee/routes.json
JETON = "jeton-9f3c"  # valeur du cookie d'accès posé par la boutique factice
OPTION = "--boutique-protegee"
VARIABLES = {"SCANNER_BOUTIQUE_DEV": "exemple.test", "SCANNER_MOT_DE_PASSE": MDP}


def ecritures(secret):
    formes = {secret, quote(secret), quote(secret, safe=""), quote_plus(secret), json.dumps(secret)[1:-1],
              json.dumps(secret, ensure_ascii=False)[1:-1], base64.b64encode(secret.encode()).decode()}
    return [f.encode("utf-8") for f in formes]


def echec(r, data, message):
    assert r.code == 2 and data["erreurs"] == [message] and r.err == f"erreur : {message}\n"
    assert data["phases"]["avant_consentement"]["trouvailles"] == [] and data["acces"] is None


# ---------- nominal ----------

@navigateur
def test_nominal_visite_complete_y_compris_apres_refus():
    r, data = scan("protegee", OPTION, "--pays", "FR", variables=VARIABLES)
    assert r.code == 1 and data["erreurs"] == [] and data["acces"] == "mot_de_passe"
    assert data["bandeau"]["type"] == "shopify_natif" and data["region_mesuree"] == "FRIDF"
    avant, apres = data["phases"]["avant_consentement"], data["phases"]["apres_refus"]
    # _ttp, posé par la page de mot de passe, n'est pas là : la visite est celle d'un visiteur neuf.
    assert [t.get("nom") or t["hote"] for t in avant["trouvailles"]] == ["_fbp", "connect.facebook.net"]
    assert avant["cookies_shopify"] == [{"nom": "_shopify_essential", "domaine": "exemple.test"}]
    # Le cookie d'accès survit à l'effacement (sinon : retour à /password) et n'est pas compté comme reposé.
    assert apres == {"statut": "fait", "trouvailles": [], "hotes_contactes": ["exemple.test"], "cookies_shopify": [],
                     "cookies_autres": []}
    assert len(r.journal["envois"]) == 1 and r.journal["envois"][0][0] == URL + "password"


@navigateur
def test_nominal_le_texte_dit_que_la_boutique_n_est_pas_en_ligne():
    r = lancer("protegee", *RAPIDE, OPTION, variables=VARIABLES)
    assert r.code == 1 and r.err == ""
    assert r.out.startswith("[acces] boutique protégée, ouverte avec son mot de passe : elle n'est pas en ligne\n")


# ---------- négatif ----------

@navigateur
def test_negatif_boutique_sans_protection_rien_ne_change():
    avec, data = scan("refus-ignore", OPTION, variables=VARIABLES)
    sans, _ = scan("refus-ignore")
    assert avec.out == sans.out and avec.code == sans.code and avec.err == sans.err and data["acces"] == "public"
    assert avec.journal["demandes"] == sans.journal["demandes"] and avec.journal["envois"] == []


@navigateur
def test_negatif_les_variables_sans_l_option_ne_font_rien():
    r, data = scan("protegee", variables=VARIABLES)
    echec(r, data, "boutique protégée")
    assert r.journal["envois"] == []


# ---------- échec ----------

@navigateur
def test_echec_mot_de_passe_faux_un_seul_envoi():
    r, data = scan("protegee", OPTION, variables={**VARIABLES, "SCANNER_MOT_DE_PASSE": "faux"})
    echec(r, data, "mot de passe refusé par la boutique")
    assert len(r.journal["envois"]) == 1


@navigateur
@pytest.mark.parametrize("boutique,message,envois", [
    ("protegee-sans-formulaire", "formulaire de mot de passe introuvable", 0),
    ("protegee-formulaire-ailleurs", "formulaire de mot de passe introuvable", 0),
    ("protegee-trop-d-essais", "trop d'essais de mot de passe, réessayer plus tard", 1),
    ("protegee-acces-perdu", "accès non conservé après le mot de passe", 1)])
def test_echec_page_inattendue(boutique, message, envois):
    r, data = scan(boutique, OPTION, variables=VARIABLES)
    echec(r, data, message)
    assert len(r.journal["envois"]) == envois


@pytest.mark.navigateur
@pytest.mark.parametrize("hote", ["autre.test", "www.exemple.test", "exemple.test.evil.example", "test"])
def test_echec_autre_boutique_le_mot_de_passe_ne_part_jamais(hote):
    r = lancer_brut("protegee", "--json", *RAPIDE, OPTION, variables={**VARIABLES, "SCANNER_BOUTIQUE_DEV": hote})
    echec(r, json.loads(r.out), "mot de passe non utilisé : l'adresse n'est pas celle de SCANNER_BOUTIQUE_DEV")
    assert r.journal["envois"] == r.journal["demandes"] == [] and not r.journal["installe"]  # aucun navigateur


@pytest.mark.parametrize("variables,message", [
    ({"SCANNER_BOUTIQUE_DEV": "exemple.test"}, "mot de passe absent : définir la variable SCANNER_MOT_DE_PASSE"),
    ({"SCANNER_BOUTIQUE_DEV": "exemple.test", "SCANNER_MOT_DE_PASSE": ""},
     "mot de passe absent : définir la variable SCANNER_MOT_DE_PASSE"),
    ({"SCANNER_MOT_DE_PASSE": MDP}, "boutique de développement absente : définir la variable SCANNER_BOUTIQUE_DEV")])
def test_echec_variable_absente_sans_navigateur(monkeypatch, capsys, variables, message):
    from scanner_boutique import cli
    from scanner_boutique import navigateur as nav

    def interdit(*args, **kwargs):
        raise AssertionError("un navigateur a été ouvert")

    monkeypatch.setattr(nav, "observer", interdit)
    for nom in VARIABLES:
        monkeypatch.delenv(nom, raising=False)
    for nom, valeur in variables.items():
        monkeypatch.setenv(nom, valeur)
    assert cli.main([URL, OPTION, "--date", DATE]) == 2
    sortie = capsys.readouterr()
    assert sortie.out == "" and sortie.err == f"erreur : {message}\n"


def test_echec_l_option_ne_va_pas_avec_rejouer(capsys):
    from scanner_boutique import cli
    assert cli.main(["--rejouer", "v.har", OPTION]) == 2 and capsys.readouterr().out == ""


def test_aucune_option_ne_prend_le_mot_de_passe_en_argument(capsys):
    from scanner_boutique import cli
    assert cli.main([URL, OPTION, "secret"]) == 2
    assert cli.main([URL, "--mot-de-passe", "secret"]) == 2


# ---------- sécurité ----------

@navigateur
@pytest.mark.parametrize("mot_de_passe,code", [(MDP, 1), ("Faux" + MDP, 2)])
def test_securite_le_mot_de_passe_n_est_dans_aucun_fichier_ni_sortie(tmp_path, mot_de_passe, code):
    r, _ = scan("protegee", OPTION, "--enregistrer", str(tmp_path / "v.har"), "--rapport", str(tmp_path / "rapport"),
                "--client", "Moi", "--boutique", "exemple.test",
                variables={**VARIABLES, "SCANNER_MOT_DE_PASSE": mot_de_passe})
    assert r.code == code and r.journal["envois"]
    fichiers = [p for p in tmp_path.rglob("*") if p.is_file()]
    assert len(fichiers) == (3 if code == 1 else 1)  # HAR, puis scan.json et rapport.json si le scan aboutit
    for contenu in [r.out.encode("utf-8"), r.err.encode("utf-8"), *(p.read_bytes() for p in fichiers)]:
        assert not any(forme in contenu for forme in ecritures(mot_de_passe))


@navigateur
def test_securite_le_har_masque_le_cookie_d_acces_et_se_rejoue_sans_mot_de_passe(tmp_path):
    chemin = tmp_path / "v.har"
    direct, _ = scan("protegee", OPTION, "--enregistrer", str(chemin), variables=VARIABLES)
    brut = chemin.read_bytes()
    assert JETON.encode() not in brut and b"_shopify_essential" in brut
    adresses = [e["request"]["url"] for e in json.loads(brut)["log"]["entries"]]
    assert adresses.count(URL) == 3 and URL + "password" not in adresses  # la visite autorisée, rien d'autre
    for _ in range(2):
        rejeu, data = scan("rejeu-garde", "--rejouer", str(chemin))
        assert rejeu.journal["demandes"] == [] and rejeu.out == direct.out and rejeu.code == direct.code
        assert data["acces"] == "mot_de_passe"


def test_securite_masquage_des_entetes_et_des_listes_de_cookies(tmp_path):
    from datetime import datetime, timezone

    from hars import HTML, ecrire, entree, har
    from scanner_boutique import rejeu
    e = entree(URL, "x", HTML, ("Set-Cookie", "storefront_digest=abc123; Path=/; HttpOnly"),
               ("set-cookie", "panier=1; Path=/\n_shopify_essential=abc123; Path=/"))
    e["request"]["headers"] = [{"name": "Cookie", "value": "a=1; storefront_digest=abc123; _shopify_essential=abc123"}]
    e["request"]["cookies"] = [{"name": "storefront_digest", "value": "abc123"}, {"name": "a", "value": "1"}]
    acces = [{"name": "storefront_digest", "value": "abc123", "domain": "exemple.test", "path": "/"}]
    chemin = ecrire(tmp_path / "v.har", har(e))
    rejeu.completer(chemin, URL, datetime(2026, 12, 22, tzinfo=timezone.utc), acces)
    texte = chemin.read_bytes().decode("utf-8")
    assert "abc123" not in texte and "panier=1; Path=/" in texte and "a=1; storefront_digest=" in texte
    chemin = ecrire(tmp_path / "public.har", har(e))
    rejeu.completer(chemin, URL, None)
    assert "abc123" in chemin.read_bytes().decode("utf-8")  # boutique publique : le HAR reste fidèle


def test_securite_un_har_impossible_a_masquer_est_supprime(tmp_path):
    from scanner_boutique import rejeu
    chemin = tmp_path / "v.har"
    chemin.write_bytes(b"{ abc123")
    with pytest.raises(rejeu.ErreurHar):
        rejeu.completer(chemin, URL, None, [{"name": "storefront_digest", "domain": "exemple.test", "path": "/"}])
    assert not chemin.exists()


def test_cookies_d_acces_gardes_seulement_apres_un_mot_de_passe():
    from scanner_boutique import catalogue
    from scanner_boutique.classement import cookies_gardes
    assert catalogue.COOKIES_ACCES == {"storefront_digest", "_shopify_essential"}
    assert cookies_gardes("public") == catalogue.COOKIES_DE_CHOIX
    assert cookies_gardes("mot_de_passe") == catalogue.COOKIES_DE_CHOIX | catalogue.COOKIES_ACCES


@navigateur
def test_boutique_publique_le_cookie_essentiel_de_shopify_reste_efface():
    r, data = scan("protegee", variables={})
    assert r.code == 2 and nb_demandes(r, URL) == 1 and data["erreurs"] == ["boutique protégée"]
