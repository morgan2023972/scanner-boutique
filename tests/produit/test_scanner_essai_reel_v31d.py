"""V3.1d PB1 : causes d'écart entre rejeux trouvées sur la première vraie visite de quatre pages (28/12/2026)."""
import json
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from boutiques import scan
from hars import DEBUT, HTML, JS, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
CHARGER = ("function L(u, f) { const s = document.createElement('script'); s.src = 'https://' + u; s.async = true;"
           " if (f) s.onload = s.onerror = f; document.head.appendChild(s); }\n")


def page(script):
    return f"<!doctype html><title>b</title><body><script>{CHARGER}{script}</script>"


def corps_perdu(entree_, taille=-1, transfert=None):
    """Réponse reçue dont le navigateur n'a pas pu rendre le corps, telle que Playwright l'écrit."""
    entree_["response"]["content"] = {"size": taille, "mimeType": "x"}
    if transfert is not None:
        entree_["response"]["_transferSize"] = transfert
    return entree_


def trois_fois(chemin, *args):
    sorties = [scan("rejeu-garde", "--rejouer", str(chemin), *args) for _ in range(3)]
    assert all(r.journal["demandes"] == [] for r, _ in sorties)
    assert len({(r.code, r.out.encode("utf-8")) for r, _ in sorties}) == 1
    return sorties[0]


def contactes(data):
    return data["phases"]["avant_consentement"]["hotes_contactes"]


def visite(tmp_path, *entrees):
    return ecrire(tmp_path / "v.har", har(*entrees, rechargement=None))


# ---------- une page qui se recharge seule ----------

@navigateur
def test_panier_qui_se_recharge_trois_rejeux_identiques_et_fideles_au_direct(tmp_path):
    chemin = tmp_path / "v.har"
    direct, data = scan("panier-recharge", "--enregistrer", str(chemin))
    assert {"connect.facebook.net", "inconnu.example"} <= set(contactes(data))
    r, _ = trois_fois(chemin)
    assert r.out == direct.out and r.code == direct.code


@navigateur
@pytest.mark.parametrize("taille, transfert", [(-1, None), (0, 0)], ids=["page-rechargee", "prechargement-du-cache"])
def test_un_corps_perdu_est_repris_d_une_autre_reponse_de_la_meme_adresse(tmp_path, taille, transfert):
    script = "https://servi.example/a.js"
    chemin = visite(tmp_path, entree(URL, page("L('servi.example/a.js');"), HTML),
                    corps_perdu(entree(script, "", JS), taille, transfert),
                    entree(script, "L('vu.example/a.js');", JS, secondes=1))
    assert "vu.example" in contactes(trois_fois(chemin)[1])


@navigateur
def test_un_corps_vraiment_vide_reste_vide(tmp_path):
    script = "https://servi.example/a.js"
    chemin = visite(tmp_path, entree(URL, page("L('servi.example/a.js');"), HTML), entree(script, "", JS),
                    entree(script, "L('jamais.example/a.js');", JS, secondes=1))
    assert "jamais.example" not in contactes(trois_fois(chemin)[1])


@navigateur
def test_une_demande_interrompue_par_le_rechargement_recoit_la_reponse_suivante_de_la_page(tmp_path):
    script = "https://servi.example/a.js"
    chemin = visite(tmp_path, entree(URL, page("L('servi.example/a.js');"), HTML), entree(script, statut=-1),
                    entree(script, "L('vu.example/a.js');", JS, secondes=1))
    assert "vu.example" in contactes(trois_fois(chemin)[1])


# ---------- préchargements ----------

@navigateur
def test_un_prechargement_absent_de_l_enregistrement_ne_fait_pas_avancer_la_page(tmp_path):
    """À l'enregistrement, la page a été quittée avant : la suite de la chaîne n'a jamais été demandée."""
    chaine = """function P(i) { const l = document.createElement('link'); l.rel = 'prefetch';
      l.href = 'https://avance.example/' + i + '.js'; l.onload = l.onerror = () => { L('apres' + i + '.example/a.js'); P(i + 1); };
      document.head.appendChild(l); } P(0);"""
    chemin = visite(tmp_path, entree(URL, page(chaine), HTML), entree("https://avance.example/0.js", "0", JS))
    hotes = contactes(trois_fois(chemin)[1])
    assert "apres0.example" in hotes and "apres1.example" not in hotes


# ---------- fin de l'observation ----------

@navigateur
def test_la_page_n_est_pas_quittee_au_milieu_d_un_enchainement(tmp_path):
    """Chaque script demande le suivant après 0,15 s : la durée (0,5 s) tombe entre deux demandes."""
    maillons = [entree(f"https://maillon{i}.example/a.js",
                       f"setTimeout(() => L('maillon{i + 1}.example/a.js'), 150);",
                       JS) for i in range(5)]
    chemin = visite(tmp_path, entree(URL, page("L('maillon0.example/a.js');"), HTML), *maillons)
    assert "maillon5.example" in contactes(trois_fois(chemin)[1])


@navigateur
def test_une_page_qui_n_arrete_jamais_de_demander_est_quittee(tmp_path):
    sans_fin = "let i = 0; setInterval(() => L('servi.example/a.js?i=' + i++), 100);"
    chemin = visite(tmp_path, entree(URL, page(sans_fin), HTML), entree("https://servi.example/a.js", "", JS))
    r, data = scan("rejeu-garde", "--rejouer", str(chemin))
    assert [p["statut"] for p in data["pages_visitees"]] == ["fait"] * 4 and "servi.example" in contactes(data)


# ---------- diagnostic ----------

@navigateur
def test_diagnostic_page_par_page_sans_adresse(tmp_path):
    script = "https://servi.example/a.js"
    chemin = visite(tmp_path, entree(URL, page("L('servi.example/a.js'); L('absent.example/a.js');"), HTML),
                    entree(script, "", JS), entree(script, "", JS, secondes=1))
    r, _ = scan("rejeu-garde", "--rejouer", str(chemin), "--diagnostic-rejeu")
    accueil, *suite = json.loads(r.err.removeprefix("diagnostic du rejeu : "))["par_page"]
    assert [p["page"] for p in suite] == ["collection", "produit", "panier"]
    assert accueil["page"] == "accueil" and accueil["demandees"] == {"document": 1, "script": 2}
    assert accueil["reponses"]["absente"] == {"script": 1} and accueil["adresses_absentes"] == 1
    assert not any(mot in r.err for mot in ("example", "exemple", "http"))


# ---------- fermeture : aucune trace Python sur la sortie d'erreur ----------

@navigateur
def test_delai_depasse_pendant_que_des_reponses_arrivent_code_2_sans_trace_python(tmp_path):
    """Neuf scripts bloquants de 0,45 s dépassent le délai d'une seconde : des demandes sont en file à la fermeture."""
    script = ("document.write('<script src=https://lent.example/a.js><\\/script>'.repeat(9));"
              "for (let i = 0; i < 6; i++) L('servi' + i + '.example/a.js');")
    lent = "{ const debut = performance.now(); while (performance.now() - debut < 450); }"
    chemin = visite(tmp_path, entree(URL, page(script), HTML), entree("https://lent.example/a.js", lent, JS),
                    *[entree(f"https://servi{i}.example/a.js", lent, JS) for i in range(6)])
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), "--delai", "1")
    assert r.code == 2 and data["erreurs"] == ["délai dépassé"]
    assert r.err == "erreur : délai dépassé\n"


@navigateur
def test_un_prechargement_en_attente_ne_laisse_aucune_trace_python(tmp_path):
    chaine = ("const l = document.createElement('link'); l.rel = 'prefetch'; l.href = 'https://avance.example/a.js';"
              " document.head.appendChild(l);")
    r, _ = scan("rejeu-garde", "--rejouer", str(visite(tmp_path, entree(URL, page(chaine), HTML))))
    assert r.code == 1 and r.err == ""


# ---------- demandes annulées par la page avant d'être servies ----------

def diagnostic(r):
    return json.loads(next(l for l in r.err.splitlines() if l.startswith("diagnostic")).removeprefix("diagnostic du rejeu : "))


@navigateur
def test_des_demandes_annulees_dans_la_file_ne_font_pas_attendre_les_suivantes(tmp_path):
    """Un cadre demande vingt scripts puis est retiré : aucun ne finira, aucun ne doit être attendu."""
    interieur = ("for (let i = 0; i < 20; i++) { const s = document.createElement(\\\"script\\\");"
                 " s.src = \\\"https://annule.example/\\\" + i + \\\".js\\\"; document.head.append(s); }")
    cadre = ("const f = document.createElement('iframe'); document.body.append(f); const d = f.contentDocument;"
             f" d.open(); d.write(\"<script>{interieur}<\\/script>\"); d.close();"
             " setTimeout(() => { f.remove(); L('vu.example/a.js'); }, 0);")
    chemin = visite(tmp_path, entree(URL, page(cadre), HTML),
                    *[entree(f"https://annule.example/{i}.js", ";", JS) for i in range(20)])
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), "--diagnostic-rejeu")
    compteurs = diagnostic(r)
    assert "vu.example" in contactes(data)
    assert compteurs["impatiences"] <= 1 and compteurs["annulees_en_file"] > 0


@navigateur
def test_bandeau_non_revenu_le_diagnostic_decrit_la_page_rouverte_sans_adresse(tmp_path):
    bandeau = "<div id='onetrust-banner-sdk'><button>Tout refuser</button></div>"
    ouvertures = [("avant", "accueil"), ("avant", "collection"), ("avant", "produit"), ("avant", "panier"), ("refus", "accueil")]
    chemins = ["", "collections/a", "products/b", "cart", ""]
    contenu = har(*[entree(URL + c, "<!doctype html><title>b</title>" + (bandeau if i == 0 else "<p>rien"), HTML, secondes=10 * i + 1)
                    for i, c in enumerate(chemins)], rechargement=None, neutres=None)
    contenu["log"]["_scanner_boutique"].update(
        ouvertures=[{"moment": m, "role": r, "instant": (DEBUT + timedelta(seconds=10 * i)).isoformat()}
                    for i, (m, r) in enumerate(ouvertures)],
        pages={r: {"adresse": URL + c, "supposee": False} for (_, r), c in list(zip(ouvertures, chemins))[1:4]})
    r, _ = scan("rejeu-garde", "--rejouer", str(ecrire(tmp_path / "v.har", contenu)), "--diagnostic-rejeu")
    assert r.code == 2 and "le bandeau n'est pas revenu" in r.err
    compteurs = diagnostic(r)
    refus = compteurs["par_page"][-1]
    servi, = refus["documents_servis"]
    assert refus["moment"] == "refus" and servi["statut"] == 200 and servi["page"] == "refus accueil" and servi["octets"] > 0
    assert refus["etat"]["vide"] is False and refus["etat"]["scripts"] == 0 and refus["etat"]["elements"] > 3
    assert refus["emises_par_le_navigateur"] == {"document": 1} and refus["echecs"] == {}
    assert not any(mot in json.dumps(compteurs) for mot in ("example", "exemple", "http"))


# ---------- réponse revalidée : le navigateur la note en 200, avec les seuls en-têtes de la réponse 304 ----------

BANDEAU = ("<div id='onetrust-banner-sdk'><button onclick=\"document.cookie='OptanonConsent=1; path=/';"
           "this.parentNode.remove()\">Tout refuser</button></div>")
OUVERTURES = [("avant", "accueil"), ("avant", "collection"), ("avant", "produit"), ("avant", "panier"), ("refus", "accueil"),
              ("apres", "accueil"), ("apres", "collection"), ("apres", "produit"), ("apres", "panier")]
CHEMINS = {"accueil": "", "collection": "collections/a", "produit": "products/b", "panier": "cart"}


def revalidee(entree_, identique_a, mime="text/html"):
    entree_["response"]["content"] = {"size": 9, "mimeType": mime, "_scanner_boutique": {"identique_a": identique_a}}
    return entree_


@navigateur
def test_page_du_bandeau_revalidee_le_refus_aboutit(tmp_path):
    """Seul le premier accueil a un corps et un content-type ; les suivants reprennent son corps (identique_a).
    « nosniff » interdit au navigateur de deviner le type : sans content-type, la page serait affichée comme du texte."""
    accueil = page("if (!document.cookie.includes('Optanon')) document.body.insertAdjacentHTML('beforeend', "
                   + json.dumps(BANDEAU + "é") + "); L('tiers.example/a.js');")
    entrees = []
    for i, (moment, role) in enumerate(OUVERTURES):
        url, secondes = URL + CHEMINS[role], 10 * i + 1
        if role == "accueil":
            entrees.append(entree(url, accueil, HTML) if i == 0 else
                           revalidee(entree(url, "", ("x-content-type-options", "nosniff"), secondes=secondes), 0))
        else:
            entrees.append(entree(url, "<!doctype html><title>b</title>", HTML, secondes=secondes))
    contenu = har(*entrees, rechargement=DEBUT + timedelta(seconds=50), neutres=None)
    contenu["log"]["_scanner_boutique"].update(
        ouvertures=[{"moment": m, "role": r, "instant": (DEBUT + timedelta(seconds=10 * i)).isoformat()}
                    for i, (m, r) in enumerate(OUVERTURES)],
        pages={r: {"adresse": URL + c, "supposee": False} for r, c in CHEMINS.items() if c})
    r, data = trois_fois(ecrire(tmp_path / "v.har", contenu))
    assert r.code == 1 and data["erreurs"] == [] and data["phases"]["apres_refus"]["statut"] == "fait"
    assert "tiers.example" in data["phases"]["apres_refus"]["hotes_contactes"]


def entetes_servis(tmp_path, *entrees):
    from scanner_boutique import rejeu
    visite_ = rejeu.lire(visite(tmp_path, *entrees))
    servis = []
    requete = SimpleNamespace(method="GET", url="https://cdn.example/a.js", is_navigation_request=lambda: False)
    route = SimpleNamespace(request=requete, fulfill=lambda **k: servis.append(k), abort=lambda *_: servis.append(None))
    for _ in entrees:
        visite_.servir(route)
    return servis


def test_une_reponse_revalidee_reprend_les_entetes_de_la_reponse_complete(tmp_path):
    u = "https://cdn.example/a.js"
    premiere = entree(u, "1", JS, ("access-control-allow-origin", "*"), ("set-cookie", "a=1"), ("etag", "un"),
                      ("content-encoding", "br"))
    servis = entetes_servis(tmp_path, premiere, revalidee(entree(u, "", ("etag", "deux")), 0, "application/javascript"))
    assert servis[1]["body"] == b"1"
    # Ni cookie reposé, ni encodage : le corps du HAR est déjà décodé. L'en-tête reçu à la revalidation l'emporte.
    assert servis[1]["headers"] == {"content-type": "application/javascript", "access-control-allow-origin": "*",
                                    "etag": "deux"}


@pytest.mark.parametrize("mime, attendu", [("text/html", "text/html; charset=utf-8"), ("image/png", "image/png"),
                                           ("text/css; charset=iso-8859-1", "text/css; charset=utf-8"),
                                           ("x-unknown", None), ("", None)])
def test_sans_autre_reponse_le_type_vient_du_mimetype_du_har(tmp_path, mime, attendu):
    seule = entree("https://cdn.example/a.js", "é")
    seule["response"]["content"]["mimeType"] = mime
    servi, = entetes_servis(tmp_path, seule)
    assert servi["headers"].get("content-type") == attendu


# ---------- panier derrière la vérification de Shopify : redirections, puis en-têtes répétés joints par un saut de ligne ----------

LIENS = ("link", "<https://cdn.example/a.css>; rel=preload\n<https://cdn.example>; rel=preconnect")
DEFI = "cart?__shopify_bv_challenge=abcdefgh1234"


def visite_datee(tmp_path, ouvertures, *entrees):
    contenu = har(*entrees, rechargement=None, neutres=None)
    contenu["log"]["_scanner_boutique"].update(
        ouvertures=[{"moment": m, "role": r, "instant": (DEBUT + timedelta(seconds=10 * i)).isoformat()}
                    for i, (m, r) in enumerate(ouvertures)],
        pages={r: {"adresse": URL + c, "supposee": False} for r, c in CHEMINS.items() if c})
    return ecrire(tmp_path / "v.har", contenu)


def panier_verifie(tmp_path, *fin, accueil="<!doctype html><title>b</title>"):
    """Les trois premières pages, puis le panier : 302 vers la vérification, 307 vers le panier, et `fin`."""
    trois = [entree(URL + CHEMINS[r], accueil if r == "accueil" else "<!doctype html><title>b</title>", HTML, secondes=10 * i + 1)
             for i, r in enumerate(("accueil", "collection", "produit"))]
    aller = entree(URL + "cart", "", ("location", "/" + DEFI), statut=302, secondes=31)
    retour = entree(URL + DEFI, "", ("location", URL + "cart"), statut=307, secondes=32)
    return visite_datee(tmp_path, OUVERTURES[:4], *trois, aller, retour, *fin)


@navigateur
def test_panier_verifie_puis_servi_se_termine(tmp_path):
    chemin = panier_verifie(tmp_path, entree(URL + "cart", page("L('panier.example/a.js');"), HTML, LIENS, secondes=33))
    r, data = trois_fois(chemin, "--delai", "4")
    assert r.code == 1 and data["erreurs"] == [] and [p["statut"] for p in data["pages_visitees"]] == ["fait"] * 4
    assert "panier.example" in contactes(data)


@navigateur
def test_panier_verifie_puis_refuse_dit_acces_refuse_comme_en_direct(tmp_path):
    chemin = panier_verifie(tmp_path, entree(URL + "cart", "", ("location", "/" + DEFI), statut=302, secondes=33),
                            entree(URL + DEFI, "<!doctype html><title>b</title>", HTML, LIENS, statut=403, secondes=34))
    r, data = trois_fois(chemin, "--delai", "4")
    assert r.code == 0 and data["erreurs"] == []
    assert data["constats"] == [{"code": "page_non_visitee", "texte": "panier non visité : accès refusé par la boutique"}]


def test_aucun_en_tete_refuse_par_le_navigateur_n_est_servi(tmp_path):
    """Chromium refuse toute la réponse pour un seul en-tête invalide, sans que Playwright le dise."""
    servi, = entetes_servis(tmp_path, entree("https://cdn.example/a.js", "1", JS, LIENS, ("vary", "a"), ("vary", "b\n c"),
                                             ("x-retour", "a\r\nb"), ("x-nul", "a\0b"), ("", "x"), ("x espace", "x"),
                                             ("set-cookie", "a=1\nb=2")))
    assert servi["headers"] == {"content-type": "application/javascript", "link": LIENS[1].replace("\n", ", "),
                                "vary": "a, b, c", "x-retour": "a, b", "x-nul": "ab", "set-cookie": "a=1\nb=2"}


# ---------- page en échec : même résultat en direct et au rejeu ; visite arrêtée trop tôt ----------

@navigateur
def test_panier_refuse_trois_rejeux_identiques_au_direct(tmp_path):
    chemin = tmp_path / "v.har"
    direct, data = scan("panier-refuse", "--enregistrer", str(chemin))
    assert data["phases"]["apres_refus"]["statut"] == "fait"
    r, _ = trois_fois(chemin)
    assert r.out == direct.out and r.code == direct.code


@navigateur
def test_visite_arretee_avant_le_refus_code_2_sans_phase_inventee(tmp_path):
    """Avant ce changement, un panier refusé arrêtait la visite : le HAR n'a rien d'après, il faut le réenregistrer."""
    chemin = panier_verifie(tmp_path, entree(URL + "cart", "<!doctype html><title>b</title>", HTML, statut=403, secondes=33),
                            accueil="<!doctype html><title>b</title>" + BANDEAU)
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), "--delai", "4")
    raison = "échec de la réouverture de la page du bandeau : page absente de l'enregistrement"
    assert r.code == 2 and data["erreurs"] == [raison]
    assert data["phases"]["apres_refus"] == {"statut": "impossible", "raison": raison, "trouvailles": [], "hotes_contactes": []}


# ---------- une fenêtre qui s'ouvre selon le temps passé depuis une page précédente ----------

@navigateur
def test_au_rejeu_chaque_page_part_de_l_heure_de_son_ouverture_enregistree(tmp_path):
    """Pages ouvertes à 0, 40, 65 et 95 s à l'enregistrement, à une ou deux secondes l'une de l'autre au rejeu.
    Les scripts, dans la page comme dans un cadre, doivent lire l'écart enregistré, à la seconde près."""
    script = ("const t = Date.now(), d = +new Date(), p = localStorage.t; localStorage.t = t;"
              " if (p) { L('ecart' + Math.round((t - p) / 1000) + '.example/a.js'); L('date' + Math.round((d - p) / 1000) + '.example/a.js'); }"
              " const f = document.createElement('iframe'); f.srcdoc = '<script>parent.C(Date.now())<\\/script>';"
              " window.C = (c) => { if (p) L('cadre' + Math.round((c - p) / 1000) + '.example/a.js'); }; document.body.append(f);")
    debuts = (0, 40, 65, 95)
    contenu = har(*[entree(URL + CHEMINS[r], page(script), HTML, secondes=s + 1) for s, (_, r) in zip(debuts, OUVERTURES)],
                  rechargement=None, neutres=None)
    contenu["log"]["_scanner_boutique"].update(
        ouvertures=[{"moment": m, "role": r, "instant": (DEBUT + timedelta(seconds=s, milliseconds=900)).isoformat()}
                    for s, (m, r) in zip(debuts, OUVERTURES)],
        pages={r: {"adresse": URL + c, "supposee": False} for r, c in CHEMINS.items() if c})
    r, data = scan("rejeu-garde", "--rejouer", str(ecrire(tmp_path / "v.har", contenu)))
    hotes = contactes(data)
    for nom in ("ecart", "date", "cadre"):
        lus = sorted(int(h.removeprefix(nom).removesuffix(".example")) for h in hotes if h.startswith(nom))
        # Une seconde de marge : sur un ordinateur chargé, la page peut lire l'heure une seconde après son ouverture.
        assert len(lus) == 3 and all(abs(lu - attendu) <= 1 for lu, attendu in zip(lus, (25, 30, 40))), (nom, lus)
