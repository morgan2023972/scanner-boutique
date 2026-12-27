"""V3.1c : une visite enregistrée se rejoue à l'identique ; en direct, l'heure et le hasard restent naturels.

Les visites rejouées sont des HAR écrits à la main (hars.py) dont les pages dépendent de tout ce qui varie d'un rejeu à
l'autre : hasard, milliseconde, ordre des réponses, minuteurs, cadres, ouvriers (Worker), images de l'écran.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

from boutiques import Routeur, scan
from hars import DEBUT, HTML, JS, ecrire, entree, har

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

navigateur = pytest.mark.navigateur
URL = "https://exemple.test/"
CHARGER = ("function L(u, f) { const s = document.createElement('script'); s.src = 'https://' + u; s.async = true;"
           " if (f) s.onload = s.onerror = f; document.head.appendChild(s); }\n")


def page(script, corps=""):
    return f"<!doctype html><title>b</title><body>{corps}<script>window.Shopify = {{}};\n{CHARGER}{script}</script>"


def rejouer(chemin, *args):
    r, data = scan("rejeu-garde", "--rejouer", str(chemin), *args)
    assert r.journal["demandes"] == []
    return r, data


def trois_fois(chemin, *args):
    """Trois rejeux, comparés à l'octet ; retourne le résultat et scan.json."""
    sorties = [rejouer(chemin, *args) for _ in range(3)]
    assert len({(r.code, r.out.encode("utf-8"), r.err) for r, _ in sorties}) == 1
    return sorties[0]


def avant(data):
    return data["phases"]["avant_consentement"]


def autres(phase):
    return [c["nom"] for c in phase["cookies_autres"]]


# ---------- nominal : trois rejeux identiques ----------

def visite_variable():
    """Chaque hôte `*-oui.example` n'est demandé que selon un tirage, une heure ou une course."""
    principal = page("""
for (let i = 0; i < 12; i++) if (Math.random() < 0.5) L('tirage' + i + '-oui.example/a.js');
L('chemin.example/' + Math.random().toString(36).slice(2) + '/' + Date.now() + '.js');
if (crypto.randomUUID().charCodeAt(0) % 2) L('uuid-oui.example/a.js');
if (crypto.getRandomValues(new Uint8Array(1))[0] < 128) L('octet-oui.example/a.js');
if (Date.now() % 2) L('milliseconde-oui.example/a.js');
if (Math.floor(performance.now()) % 2) L('duree-oui.example/a.js');
for (let i = 0; i < 10; i++) L('course.example/' + i + '.js');
let n = 0; (function suite() { if (n < 40) L('chaine.example/c' + n++ + '.js', () => setTimeout(suite, 5)); })();
setTimeout(() => L('tard.example/a.js'), 480);
requestAnimationFrame(() => { if (Math.random() < 0.5) L('image-oui.example/a.js'); });
requestIdleCallback(() => { if (Math.random() < 0.5) L('repos-oui.example/a.js'); });
addEventListener('message', (e) => L('message-' + e.data + '.example/a.js'));
new Worker(URL.createObjectURL(new Blob(['postMessage(Math.random() < 0.5)']))).onmessage =
  (e) => L('ouvrier-' + e.data + '.example/a.js');
""", '<iframe src="https://cadre.example/x"></iframe><iframe sandbox="allow-scripts" src="https://exemple.test/bac"></iframe>')
    cadre = page("if (Math.random() < 0.5) L('NOM-oui.example/a.js');"
                 "setTimeout(() => parent.postMessage('NOM-' + (Math.random() < 0.5), '*'), 20);")
    entrees = [entree(URL, principal, HTML), entree("https://cadre.example/x", cadre.replace("NOM", "cadre"), HTML),
               entree("https://exemple.test/bac", cadre.replace("NOM", "bac"), HTML)]
    entrees += [entree(f"https://course.example/{i}.js",
                       f"if (!window.gagnant) {{ window.gagnant = 1; document.cookie = 'gagnant{i}=1; path=/'; }}"
                       f"if (Math.random() < 0.5) L('suite{i}-oui.example/a.js');", JS) for i in range(10)]
    entrees += [entree(f"https://chaine.example/c{i}.js", f"document.cookie = 'maillon{i}=1; path=/';" if i % 5 == 0 else "", JS)
                for i in range(40)]
    return har(*entrees, rechargement=None)


@navigateur
def test_nominal_trois_rejeux_identiques_malgre_heure_hasard_et_courses(tmp_path):
    r, data = trois_fois(ecrire(tmp_path / "v.har", visite_variable()), "--observation", "4")
    hotes = avant(data)["hotes_contactes"]
    assert r.code == 1 and data["erreurs"] == []
    # La visite n'est pas figée en étant vidée : chaîne, courses, cadres et ouvrier ont bien tourné.
    assert {"chaine.example", "chemin.example", "course.example", "cadre.example", "tard.example"} <= set(hotes)
    assert any(h.startswith("ouvrier-") for h in hotes) and any(h.startswith("message-bac-") for h in hotes)
    tirages = [h for h in hotes if h.startswith(("tirage", "suite"))]
    assert 0 < len(tirages) < 22  # le hasard est fixé, pas supprimé


@navigateur
@pytest.mark.lent
def test_nominal_rejeux_identiques_processeurs_occupes(tmp_path):
    chemin = ecrire(tmp_path / "v.har", visite_variable())
    calme = rejouer(chemin, "--observation", "8")[0].out
    occupes = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range((os.cpu_count() or 2) + 1)]
    try:
        assert rejouer(chemin, "--observation", "8")[0].out.encode("utf-8") == calme.encode("utf-8")
    finally:
        for p in occupes:
            p.kill()
            p.wait()


@navigateur
def test_nominal_bandeau_anime_refus_et_rechargement_identiques(tmp_path):
    premiere = page("""
setTimeout(() => {
  const d = document.createElement('div');
  d.id = 'onetrust-banner-sdk';
  d.innerHTML = '<button>Tout refuser</button>';
  d.firstChild.onclick = () => { document.cookie = 'OptanonConsent=1; path=/; max-age=9999'; d.remove(); };
  document.body.appendChild(d);
}, 200);
""", "<style>@keyframes a { from { opacity: 0 } to { opacity: 1 } }"
     "#onetrust-banner-sdk { position: fixed; bottom: 0; width: 100%; height: 80px; animation: a .4s }</style>")
    seconde = page("for (let i = 0; i < 12; i++) if (Math.random() < 0.5) document.cookie = 'repose' + i + '=1; path=/';"
                   "document.cookie = '_fbp=1; domain=.exemple.test; path=/';")
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, premiere, HTML), entree(URL, seconde, HTML, secondes=61)))
    r, data = trois_fois(chemin, "--observation", "1")
    apres = data["phases"]["apres_refus"]
    assert r.code == 1 and data["bandeau"]["type"] == "onetrust" and apres["statut"] == "fait"
    assert [t["nom"] for t in apres["trouvailles"]] == ["_fbp"] and 0 < len(autres(apres)) < 12


@navigateur
def test_le_rejeu_garde_le_bandeau_les_constats_et_le_code_du_direct(tmp_path):
    chemin = tmp_path / "v.har"
    options = ["--pays", "FR", "--observation", "4"]
    direct, data = scan("scripts-tardifs", *options, "--enregistrer", str(chemin))
    assert direct.code == 1 and data["bandeau"]["type"] == "onetrust" and data["bandeau"]["demande_par_shopify"] is True
    assert [c["code"] for c in data["constats"]] == ["refus_absent_premier_niveau"] and len(avant(data)["trouvailles"]) == 6
    r, _ = trois_fois(chemin, *options)
    assert (r.code, r.out, r.err) == (direct.code, direct.out, direct.err)


# ---------- l'heure du rejeu est celle de l'enregistrement ----------

@navigateur
def test_l_heure_des_pages_est_celle_de_l_enregistrement(tmp_path):
    script = "const h = new Date().toISOString().slice(0, 16).replace(/\\D/g, '_'); document.cookie = NOM + h + '=1; path=/';"
    chemin = ecrire(tmp_path / "v.har", har(
        entree(URL, page(script.replace("NOM", "'page_'")), HTML), rechargement=None))
    _, data = rejouer(chemin)
    assert autres(avant(data)) == ["page_" + re.sub(r"\D", "_", DEBUT.isoformat()[:16])]


@navigateur
def test_un_cookie_pose_par_script_dans_un_vieil_enregistrement_garde_sa_duree(tmp_path):
    vieux = har(entree(URL, page("""
const poser = (nom, ms) => { document.cookie = nom + '=1; path=/; expires=' + new Date(Date.now() + ms).toUTCString(); };
poser('_ga', 18e5);
poser('parti', 18e5); poser('parti', -1000);
document.cookie = 'efface=1; path=/'; document.cookie = 'efface=; path=/; expires=Thu, 01 Jan 1970 00:00:00 GMT';
"""), HTML), rechargement=None)
    vieux["log"]["entries"][0]["startedDateTime"] = "2020-01-01T10:00:00.000Z"
    _, data = rejouer(ecrire(tmp_path / "v.har", vieux))
    assert [t["nom"] for t in avant(data)["trouvailles"]] == ["_ga"] and autres(avant(data)) == []


# ---------- une adresse qui change à chaque visite retrouve sa réponse ----------

@navigateur
def test_un_pixel_dont_l_adresse_porte_l_heure_repose_ses_cookies_au_rejeu(tmp_path):
    adresse = "'exemple.test/pixel.js?t=' + Date.now() + '&r=' + Math.random()"
    pixel = entree(URL + "pixel.js?t=1&r=0.5", "L('suite.example/a.js');", JS, ("set-cookie", "_ga=1; Path=/"))
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, page(f"L({adresse});"), HTML), pixel, rechargement=None))
    r, data = trois_fois(chemin)
    assert [t["nom"] for t in avant(data)["trouvailles"] if t["type"] == "cookie"] == ["_ga"]
    assert "suite.example" in avant(data)["hotes_contactes"] and r.code == 1


def visite(*entrees):
    from scanner_boutique import rejeu
    return rejeu.lire(ecrire(entrees[0], har(*entrees[1:])))


def corps(visite_, url, methode="GET"):
    reponse = visite_._suivante(methode, url)
    return reponse and reponse["corps"].decode("utf-8")


def test_repli_l_adresse_exacte_d_abord_puis_la_nieme_reponse_du_meme_chemin(tmp_path):
    v = visite(tmp_path / "v.har", entree(URL, "x", HTML), entree("https://p.example/t?a=1", "un"),
               entree("https://p.example/t?a=2", "deux"), entree("https://p.example/t?a=3", "trois"))
    assert corps(v, "https://p.example/t?a=3") == "trois" and v.replis == 0
    assert [corps(v, f"https://p.example/t?h=179793362{i}") for i in range(4)] == ["un", "deux", "trois", "trois"]
    assert v.replis == 4


def test_repli_ni_autre_hote_ni_autre_chemin_ni_autre_methode_ni_autre_contenu(tmp_path):
    v = visite(tmp_path / "v.har", entree(URL, "x", HTML), entree("https://p.example/t?a=1", "un"))
    assert [corps(v, "https://q.example/t?a=1797933627"), corps(v, "https://p.example/t/u?a=1797933627"),
            corps(v, "https://p.example/t?a=1797933627", "POST"), corps(v, "https://p.example/t?a=2"),
            corps(v, "https://p.example/t")] == [None] * 5 and v.replis == 0


def test_repli_avant_le_refus_jamais_une_reponse_d_apres(tmp_path):
    v = visite(tmp_path / "v.har", entree(URL, "x", HTML), entree("https://p.example/t?a=1", "apres", secondes=61))
    assert corps(v, "https://p.example/t?a=1797933627") is None
    v.recharger()
    assert corps(v, "https://p.example/t?a=1797933627") == "apres"


# ---------- servir une réponse à la fois ne bloque pas la page ----------

@navigateur
def test_requete_synchrone_attente_active_et_ouvrier_occupe_ne_bloquent_pas(tmp_path):
    script = """
for (let i = 0; i < 5; i++) L('avant' + i + '.example/a.js');
const x = new XMLHttpRequest(); x.open('GET', '/synchrone', false); x.send();
if (x.responseText === 'ok') L('synchrone.example/a.js');
const fin = Date.now() + 50; while (Date.now() < fin); while (new Date() < fin + 50); L('active.example/a.js');
new Worker(URL.createObjectURL(new Blob(['let n = 0; for (let i = 0; i < 2e9; i++) n += i;']))); L('occupe.example/a.js');
"""
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, page(script), HTML), entree(URL + "synchrone", "ok", HTML),
                                            rechargement=None))
    _, data = rejouer(chemin)
    assert {"synchrone.example", "active.example", "occupe.example"} <= set(avant(data)["hotes_contactes"])


@navigateur
def test_un_script_charge_a_la_vue_de_son_element_l_est_au_rejeu(tmp_path):
    script = """
for (const nom of ['vu', 'loin', 'cache']) new IntersectionObserver((e, o) => {
  if (e.some((x) => x.isIntersecting)) { o.disconnect(); L(nom + '.example/a.js'); }
}).observe(document.getElementById(nom));
"""
    corps = '<p id="vu">a</p><p id="cache" style="display: none">b</p><p id="loin" style="margin-top: 9000px">c</p>'
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, page(script, corps), HTML), rechargement=None))
    _, data = trois_fois(chemin)
    assert avant(data)["hotes_contactes"] == ["exemple.test", "vu.example"]


# ---------- diagnostic : des compteurs, jamais de contenu ----------

@navigateur
def test_diagnostic_compteurs_sans_adresse_et_sortie_inchangee(tmp_path):
    script = "L('servi.example/a.js'); L('servi.example/a.js?t=1797933627'); L('absent.example/a.js'); throw new Error('secret');"
    chemin = ecrire(tmp_path / "v.har", har(entree(URL, page(script), HTML), entree("https://servi.example/a.js", "", JS),
                                            rechargement=None))
    sans, avec = rejouer(chemin)[0], rejouer(chemin, "--diagnostic-rejeu")[0]
    assert avec.out == sans.out and avec.code == sans.code and sans.err == ""
    ligne, = avec.err.splitlines()
    compteurs = json.loads(ligne.removeprefix("diagnostic du rejeu : "))
    assert compteurs["servies"] == {"document": 1, "script": 3} and compteurs["absentes_de_l_enregistrement"] == 1
    assert compteurs["servies_par_repli"] == 1 and compteurs["erreurs_de_script"] == 1
    assert not any(mot in ligne for mot in ("example", "exemple", "http", "secret"))


def test_diagnostic_sans_rejouer_code_2(capsys):
    from scanner_boutique import cli
    assert cli.main([URL, "--diagnostic-rejeu"]) == 2 and capsys.readouterr().out == ""


# ---------- négatif : en direct et à l'enregistrement, rien n'est figé ----------

@navigateur
@pytest.mark.parametrize("enregistrer", [False, True])
def test_negatif_en_direct_l_heure_et_le_hasard_restent_naturels(tmp_path, enregistrer):
    tirages, debut = [], time.time()
    for i in range(2):
        options = ["--enregistrer", str(tmp_path / f"v{i}.har")] if enregistrer else []
        noms = autres(avant(scan("temps-naturel", *options)[1]))
        par_genre = dict(nom.split("_", 1) for nom in noms)
        assert par_genre["natives"] == "oui"
        assert debut - 1 <= int(par_genre["heure"]) / 1000 <= time.time() + 1
        tirages.append((par_genre["math"], par_genre["crypto"]))
    assert tirages[0][0] != tirages[1][0] and tirages[0][1] != tirages[1][1]


def test_negatif_les_arguments_du_rejeu_ne_servent_qu_au_rejeu(monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    from scanner_boutique import navigateur as nav
    from scanner_boutique import rejeu
    vus = []

    class Arret(playwright.Error):
        pass

    def lancer(self, args=None, **kwargs):
        vus.append(args)
        raise Arret("stop")

    monkeypatch.setattr(playwright.BrowserType, "launch", lancer)
    visite = rejeu.Rejeu(URL, [(("GET", URL), rejeu._reponse(entree(URL, "x", HTML)))])
    for rejouer_ in (None, visite):
        with pytest.raises(nav.ErreurAcces):
            nav.observer(URL, 1, 0, rejouer=rejouer_)
    assert vus[0] == [] and set(rejeu.ARGUMENTS_HORS_LIGNE) < set(vus[1])


# ---------- R1 : le HAR brut n'existe jamais sous le nom final ----------

def enregistrer_protegee(chemin):
    from scanner_boutique import navigateur as nav
    routeur = Routeur("protegee")
    return nav.observer(routeur.url, 10, 0.2, routeur.installer, attente_bandeau=0.2, enregistrer=chemin,
                        mot_de_passe=routeur.routes["POST https://exemple.test/password"]["mot_de_passe"])


@navigateur
def test_R1_le_nom_final_n_apparait_qu_une_fois_le_fichier_complete_et_masque(tmp_path, monkeypatch):
    from scanner_boutique import rejeu
    chemin, completer, vus = tmp_path / "v.har", rejeu.completer, []

    def espion(brut, *args):
        # Le brut est dans le même dossier (remplacement atomique), sous un autre nom.
        assert Path(brut).parent == tmp_path and Path(brut) != chemin and Path(brut).is_file()
        vus.append(b"jeton-9f3c" in Path(brut).read_bytes())
        assert not chemin.exists() or b"jeton-9f3c" not in chemin.read_bytes()
        completer(brut, *args)
        assert b"jeton-9f3c" not in Path(brut).read_bytes()

    monkeypatch.setattr(rejeu, "completer", espion)
    assert enregistrer_protegee(chemin).acces == "mot_de_passe"
    assert vus[-1] is True and [p.name for p in tmp_path.iterdir()] == ["v.har"]
    log = json.loads(chemin.read_bytes().decode("utf-8"))["log"]
    assert log["_scanner_boutique"]["url"] == URL and b"jeton-9f3c" not in chemin.read_bytes()


@navigateur
def test_R1_echec_du_masquage_le_jeton_ne_reste_dans_aucun_fichier(tmp_path, monkeypatch):
    from scanner_boutique import navigateur as nav
    from scanner_boutique import rejeu

    def casse(har_):
        raise ValueError("masquage impossible")

    monkeypatch.setattr(rejeu, "_masquer", casse)
    with pytest.raises(nav.ErreurAcces, match="enregistrement impossible"):
        enregistrer_protegee(tmp_path / "v.har")
    assert not any(b"jeton-9f3c" in p.read_bytes() for p in tmp_path.iterdir())
