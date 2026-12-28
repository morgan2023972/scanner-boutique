"""V3.1d PB : l'enregistrement couvre les quatre pages, allégé, et se rejoue à l'identique."""
import json
import struct
import sys
import zlib
from datetime import timedelta
from pathlib import Path

import pytest

from boutiques import Routeur, gif, scan
from hars import DEBUT, HTML, JS, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
CLE = "_scanner_boutique"


def rejouer(chemin, *args):
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), *args)
    assert r.journal["demandes"] == []
    return r, data


def trois_fois(chemin, *args):
    sorties = [rejouer(chemin, *args) for _ in range(3)]
    assert len({(r.code, r.out.encode("utf-8"), r.err) for r, _ in sorties}) == 1
    return sorties[0]


def lire(chemin):
    return json.loads(chemin.read_bytes().decode("utf-8"))["log"]


def statuts(data):
    return [(p["role"], p["statut"]) for p in data["pages_visitees"]]


# ---------- PB1 : un seul HAR, trois rejeux identiques, fidèles au direct ----------

@navigateur
@pytest.mark.parametrize("boutique", ["quatre-pages", "sans-collection-ni-produit", "fiche-404", "bandeau-sur-la-fiche"])
def test_PB1_trois_rejeux_identiques_et_fideles_au_direct(tmp_path, boutique):
    chemin = tmp_path / "v.har"
    direct, _ = scan(boutique, "--enregistrer", str(chemin))
    r, _ = trois_fois(chemin)
    assert r.out == direct.out and r.code == direct.code and r.err == direct.err


def visite_au_hasard():
    """Quatre pages dont les demandes dépendent de l'heure, du hasard et de l'ordre des réponses."""
    charger = ("function L(u) { const s = document.createElement('script'); s.src = 'https://' + u; s.async = true;"
               " document.head.appendChild(s); }\n")

    def page(nom, corps=""):
        return (f"<!doctype html><title>{nom}</title><body>{corps}<script>{charger}"
                f"for (let i = 0; i < 8; i++) if (Math.random() < 0.5) L('{nom}' + i + '-oui.example/a.js');"
                f"for (let i = 0; i < 6; i++) L('course.example/' + i + '.js');"
                f"L('mesure.example/t?h=' + Date.now() + '&r=' + Math.random());"
                f"if (Date.now() % 2) L('{nom}-impair.example/a.js');</script>")

    bandeau = ("<div id='onetrust-banner-sdk'><button onclick=\"document.cookie='OptanonConsent=1; path=/';"
               "this.parentNode.remove()\">Tout refuser</button></div>")
    liens = "<a href='/collections/a'>a</a><a href='/products/b'>b</a>"
    chemins = {"accueil": "", "collection": "collections/a", "produit": "products/b", "panier": "cart"}
    entrees = []
    for debut, apres in ((0, False), (60, True)):
        for i, (nom, chemin) in enumerate(chemins.items()):
            corps = (liens + ("" if apres else bandeau)) if nom == "accueil" else ""
            entrees.append(entree(URL + chemin, page(nom, corps), HTML, secondes=debut + i))
            # La même adresse de mesure pose un cookie différent sur chaque page.
            entrees.append(entree("https://mesure.example/t?h=1", f"document.cookie='mesure_{nom}{int(apres)}=1; path=/';", JS,
                                  secondes=debut + i))
        entrees += [entree(f"https://course.example/{i}.js", "if (!window.gagnant) { window.gagnant = 1;"
                           f" document.cookie = 'gagnant{i}=1; path=/'; }}", JS, secondes=debut) for i in range(6)]
    return har(*entrees, neutres=None)


@navigateur
def test_PB1_trois_rejeux_identiques_malgre_heure_hasard_et_courses(tmp_path):
    r, data = trois_fois(ecrire(tmp_path / "v.har", visite_au_hasard()), "--observation", "2")
    assert r.code == 1 and statuts(data) == [(role, "fait") for role in ("accueil", "collection", "produit", "panier")]
    tirages = [h for h in data["phases"]["avant_consentement"]["hotes_contactes"] if h.endswith("-oui.example")]
    assert 0 < len(tirages) < 32  # le hasard est fixé, pas supprimé
    assert data["phases"]["apres_refus"]["statut"] == "fait"


@navigateur
def test_diagnostic_dit_combien_de_demandes_attendaient_en_quittant_chaque_page(tmp_path):
    r, _ = rejouer(ecrire(tmp_path / "v.har", har(entree(URL, "x", HTML), rechargement=None)), "--diagnostic-rejeu")
    compteurs = json.loads(r.err.removeprefix("diagnostic du rejeu : "))
    assert compteurs["laissees_en_file_par_page"] == [0, 0, 0]  # le panier, dernière page, n'est pas quitté


@navigateur
def test_PB1_le_har_dit_chaque_ouverture_et_les_adresses_retenues(tmp_path):
    chemin = tmp_path / "v.har"
    scan("quatre-pages", "--enregistrer", str(chemin))
    assert [p.name for p in tmp_path.iterdir()] == ["v.har"]  # le fichier partiel a pris son nom
    bloc = lire(chemin)[CLE]
    quatre = ["accueil", "collection", "produit", "panier"]
    assert [(o["moment"], o["role"]) for o in bloc["ouvertures"]] == [
        *(("avant", role) for role in quatre), ("refus", "accueil"), *(("apres", role) for role in quatre)]
    assert bloc["pages"]["produit"] == {"adresse": URL + "fr/collections/soins/products/creme", "supposee": False}


@navigateur
def test_PB1_le_rejeu_ouvre_les_pages_enregistrees_meme_si_les_liens_changent(tmp_path):
    chemin = ecrire(tmp_path / "v.har", har(
        entree(URL, "<a href='/products/autre'>x</a>", HTML), entree(URL + "products/choisie", "x", HTML, secondes=31),
        rechargement=None))
    contenu = json.loads(chemin.read_bytes())
    contenu["log"][CLE].update(
        ouvertures=[{"moment": "avant", "role": "accueil", "instant": DEBUT.isoformat()}],
        pages={"produit": {"adresse": URL + "products/choisie", "supposee": False}})
    _, data = rejouer(ecrire(chemin, contenu))
    assert data["pages_visitees"][2]["adresse"] == URL + "products/choisie" and data["erreurs"] == []


@pytest.mark.parametrize("option", ["--page-collection", "--page-produit"])
def test_PB1_pages_imposees_refusees_avec_rejouer(capsys, option):
    from scanner_boutique import cli
    assert cli.main(["--rejouer", "v.har", option, URL + "products/x"]) == 2 and capsys.readouterr().out == ""


# ---------- chaque page reçoit ses propres réponses ----------

def visite_en_deux_pages(tmp_path, *entrees):
    from scanner_boutique import rejeu
    contenu = har(entree(URL, "x", HTML), *entrees, neutres=None)
    contenu["log"][CLE]["ouvertures"] = [
        {"moment": moment, "role": role, "instant": (DEBUT + timedelta(seconds=s)).isoformat()}
        for moment, role, s in (("avant", "accueil", 0), ("avant", "collection", 20), ("apres", "accueil", 60))]
    return rejeu.lire(ecrire(tmp_path / "v.har", contenu))


def corps(visite, url):
    reponse = visite._suivante("GET", url)
    return reponse and reponse["corps"].decode("utf-8")


def test_rejeu_une_demande_de_plus_sur_une_page_ne_decale_pas_les_suivantes(tmp_path):
    u = "https://a.example/x"
    visite = visite_en_deux_pages(tmp_path, entree(u, "accueil", secondes=1), entree(u, "collection", secondes=21),
                                  entree(u, "apres", secondes=61))
    visite.ouvrir("avant", "accueil")
    assert [corps(visite, u) for _ in range(3)] == ["accueil"] * 3
    visite.ouvrir("avant", "collection")
    assert corps(visite, u) == "collection"
    visite.ouvrir("apres", "accueil")
    assert corps(visite, u) == "apres"


def test_rejeu_une_page_ne_recoit_jamais_la_reponse_d_une_page_suivante(tmp_path):
    u, commun = "https://a.example/x", "https://a.example/commun.js"
    visite = visite_en_deux_pages(tmp_path, entree(commun, "commun", secondes=1), entree(u, "collection", secondes=21))
    visite.ouvrir("avant", "accueil")
    assert corps(visite, u) is None
    visite.ouvrir("avant", "collection")
    assert corps(visite, u) == "collection" and corps(visite, commun) == "commun"  # déjà en cache à l'enregistrement


# ---------- PB2 : HAR de la V3.1, accueil seul ----------

@navigateur
def test_PB2_un_har_de_l_accueil_seul_donne_echec_et_code_2_sans_plantage(tmp_path):
    accueil = '<script src="https://connect.facebook.net/f.js"></script><a href="/collections/a">a</a>'
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, accueil, HTML), neutres=None))
    r, data = trois_fois(chemin)
    assert r.code == 2 and statuts(data) == [("accueil", "fait")] + [(p, "echec") for p in ("collection", "produit", "panier")]
    assert data["erreurs"] == ["visite incomplète : collection : page injoignable"]
    assert [t["hote"] for t in data["phases"]["avant_consentement"]["trouvailles"]] == ["connect.facebook.net"]


@pytest.mark.parametrize("bloc", [
    {"ouvertures": [{"moment": "avant"}]}, {"ouvertures": [{"moment": "avant", "role": "accueil", "instant": "hier"}]},
    {"pages": {"produit": {}}}, {"pages": ["produit"]}])
def test_un_bloc_abime_donne_le_code_2_sans_navigateur(tmp_path, capsys, bloc):
    from scanner_boutique import cli
    contenu = har(entree(URL, "x", HTML))
    contenu["log"][CLE].update(bloc)
    assert cli.main(["--rejouer", str(ecrire(tmp_path / "v.har", contenu))]) == 2
    assert capsys.readouterr().err.startswith("erreur : HAR invalide")


def test_un_renvoi_vers_un_corps_absent_donne_le_code_2(tmp_path):
    from scanner_boutique import rejeu
    contenu = har(entree(URL, "x", HTML), neutres=None)
    contenu["log"]["entries"][0]["response"]["content"] = {CLE: {"identique_a": 7}}
    with pytest.raises(rejeu.ErreurHar, match="HAR invalide"):
        rejeu.lire(ecrire(tmp_path / "v.har", contenu))


# ---------- PB3 : contenu retiré, corps écrits une seule fois ----------

def enregistrer(boutique, chemin, monkeypatch, **options):
    """Enregistre dans ce processus ; retourne le poids du HAR écrit par Playwright, avant allègement."""
    from scanner_boutique import navigateur as nav
    from scanner_boutique import rejeu
    completer, poids = rejeu.completer, []

    def espion(brut, *args):
        poids.append(Path(brut).stat().st_size)
        completer(brut, *args)

    monkeypatch.setattr(rejeu, "completer", espion)
    routeur = Routeur(boutique)
    nav.observer(routeur.url, 10, 0.3, routeur.installer, attente_bandeau=0.3, enregistrer=chemin, **options)
    assert routeur.non_prevues == []
    return poids[-1]


@navigateur
def test_PB3_le_har_pese_moins_que_la_meme_visite_avec_images(tmp_path, monkeypatch):
    chemin = tmp_path / "v.har"
    avec_images = enregistrer("quatre-pages", chemin, monkeypatch)
    assert avec_images > 2 * 200000 > 4 * chemin.stat().st_size
    entrees = lire(chemin)["entries"]
    images = [e for e in entrees if e["request"]["url"].endswith("grande.gif")]
    assert images and all(e["response"]["status"] == 200 and "text" not in e["response"]["content"] for e in images)
    assert images[0]["response"]["content"][CLE] == {"retire": "image", "dimensions": [600, 3000]}
    communs = [e for e in entrees if e["request"]["url"].endswith("commun.js")]
    assert len(communs) == 9 and sum("text" in e["response"]["content"] for e in communs) == 1


@navigateur
def test_PB3_avertissement_si_le_har_depasse_90_mo(tmp_path, monkeypatch):
    from scanner_boutique import rejeu
    messages = []
    assert rejeu.POIDS_MAX == 90 * 10**6
    enregistrer("sans-tiers", tmp_path / "leger.har", monkeypatch, avertir=messages.append)
    assert messages == []
    monkeypatch.setattr(rejeu, "POIDS_MAX", 100)
    enregistrer("sans-tiers", tmp_path / "lourd.har", monkeypatch, avertir=messages.append)
    assert len(messages) == 1 and "100 Mo" in messages[0]


def test_PB3_corps_identiques_et_masquage_du_cookie_d_acces(tmp_path):
    from scanner_boutique import rejeu
    gros, u = "a" * 5000, "https://a.example/"
    entrees = [entree(u + str(i), gros, JS, ("set-cookie", "storefront_digest=abc123; Path=/")) for i in range(3)]
    chemin = ecrire(tmp_path / "v.har", har(*entrees, entree(u + "autre", "b" * 5000, JS), neutres=None))
    rejeu.completer(chemin, URL, None, [{"name": "storefront_digest", "value": "abc123", "domain": "a.example", "path": "/"}])
    brut = chemin.read_bytes().decode("utf-8")
    assert "abc123" not in brut and brut.count(gros) == 1
    visite = rejeu.lire(chemin)
    assert [corps(visite, u + nom) for nom in ("0", "1", "2", "autre")] == [gros] * 3 + ["b" * 5000]


def test_PB3_petits_contenus_et_svg_sont_gardes(tmp_path):
    from scanner_boutique import rejeu
    svg, pixel = "<svg xmlns='http://www.w3.org/2000/svg'>" + " " * 3000 + "</svg>", "GIF89a"
    entrees = [entree(URL + "a.svg", svg), entree(URL + "p.gif", pixel)]
    for e, mime in zip(entrees, ("image/svg+xml", "image/gif")):
        e["_resourceType"], e["response"]["content"]["mimeType"] = "image", mime
    chemin = ecrire(tmp_path / "v.har", har(*entrees, neutres=None))
    rejeu.completer(chemin, URL, None)
    visite = rejeu.lire(chemin)
    assert corps(visite, URL + "a.svg") == svg and corps(visite, URL + "p.gif") == pixel


# ---------- petits fichiers de remplacement ----------

def png(largeur, hauteur):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", largeur, hauteur)


IMAGES = {
    "png": png(300, 200),
    "gif": gif(300, 200, 2000),
    "jpeg": b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc2\x00\x11\x08" + struct.pack(">HH", 200, 300) + b"\x03" + bytes(12),
    "webp simple": b"RIFF\0\0\0\0WEBPVP8 \0\0\0\0\0\0\0\x9d\x01\x2a" + struct.pack("<HH", 300, 200),
    "webp sans perte": b"RIFF\0\0\0\0WEBPVP8L\0\0\0\0\x2f" + (299 | 199 << 14).to_bytes(4, "little"),
    "webp etendu": b"RIFF\0\0\0\0WEBPVP8X\x0a\0\0\0\x10\0\0\0" + (299).to_bytes(3, "little") + (199).to_bytes(3, "little"),
    "avif": b"\0\0\0\x1cftypavif" + bytes(16) + b"\0\0\0\x14ispe\0\0\0\0" + struct.pack(">II", 300, 200)}


@pytest.mark.parametrize("nom", sorted(IMAGES))
def test_dimensions_lues_dans_l_en_tete(nom):
    from scanner_boutique import medias
    assert tuple(medias.dimensions(IMAGES[nom])) == (300, 200)


@pytest.mark.parametrize("octets", [b"", b"GIF89a", b"\xff\xd8\xff", b"RIFF\0\0\0\0WEBPVP8X", b"du texte", png(0, 5), png(10**6, 5),
                                    b"\0\0\0\x1cftypavif"])
def test_dimensions_illisibles(octets):
    from scanner_boutique import medias
    assert medias.dimensions(octets) is None


def test_une_image_retiree_devient_un_png_valide_de_memes_dimensions():
    from scanner_boutique import medias
    octets = medias.remplacant("image", "image/webp", (3000, 2000))
    assert medias.dimensions(octets) == (3000, 2000) and len(octets) < 2000
    debut = octets.index(b"IDAT") + 4
    longueur = struct.unpack(">I", octets[debut - 8:debut - 4])[0]
    assert len(zlib.decompress(octets[debut:debut + longueur])) == 2000 * (1 + 3000 // 8)
    assert medias.dimensions(medias.remplacant("image", "image/jpeg", None)) == (1, 1)


@navigateur
def test_chromium_accepte_chaque_fichier_de_remplacement(tmp_path):
    """Un HAR allégé dont la page note, par un cookie, ce qui s'est vraiment chargé."""
    medias = {"i.jpg": ("image", "image/jpeg"), "i.webp": ("image", "image/webp"), "i.avif": ("image", "image/avif"),
              "p.woff2": ("font", "font/woff2"), "p.woff": ("font", "font/woff"), "p.ttf": ("font", "font/ttf"),
              "v.webm": ("media", "video/webm"), "s.mp3": ("media", "audio/mpeg")}
    page = """<!doctype html><title>x</title><script>
const noter = (nom) => { document.cookie = nom.replace('.', '_') + '=1; path=/'; };
for (const nom of ['i.jpg', 'i.webp', 'i.avif']) {
  const i = new Image(); i.onload = () => { if (i.naturalWidth === 640 && i.naturalHeight === 480) noter(nom); }; i.src = nom;
}
for (const nom of ['p.woff2', 'p.woff', 'p.ttf']) new FontFace('F' + nom[3], 'url(' + nom + ')').load().then(() => noter(nom));
for (const [genre, nom] of [['video', 'v.webm'], ['audio', 's.mp3']]) {
  const m = document.createElement(genre); m.onloadedmetadata = () => noter(nom); m.preload = 'auto'; m.src = nom;
}
</script>"""
    entrees = [entree(URL, page, HTML)]
    for nom, (genre, mime) in medias.items():
        # Une vidéo arrive souvent par morceaux (206) : le petit fichier, lui, est servi en entier.
        partiel = [("content-range", "bytes 0-9/999999"), ("accept-ranges", "bytes")] if genre == "media" else []
        e = entree(URL + nom, "", ("content-type", mime), *partiel, statut=206 if partiel else 200)
        e["response"]["content"] = {"size": 99999, "mimeType": mime,
                                    CLE: {"retire": genre, "dimensions": [640, 480] if genre == "image" else None}}
        entrees.append(e)
    r, data = rejouer(ecrire(tmp_path / "v.har", har(*entrees, rechargement=None)), "--observation", "2")
    charges = [c["nom"] for c in data["phases"]["avant_consentement"]["cookies_autres"]]
    assert charges == sorted(nom.replace(".", "_") for nom in medias)
