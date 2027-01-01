"""Vidéo du rapport client (`scanner-boutique video`) : critères VA (nominal), VB (négatif), VC (échec) et contrat video-v1."""
import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import signal
import struct
import subprocess
import sys
import time
import wave
from html import unescape
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTRAT = ROOT / "tests" / "fixtures" / "contrat-video-v1"
sys.path.insert(0, str(ROOT / "src"))

EMPREINTES = {
    "CONTRAT.md": "ce37ccd1a06baa1405bd1004ea89ad13b8510b89d42c48ce9b3d2ac019af2279",
    "encore-contactes.json": "b546a0cbf1745e16bbf0ce05538f01d5a624209fb1a07f18f71059d0c9659186",
    "nominal.json": "8a7f6d674e4ced9f8e62763bf76c7ee04e7026f9acbddba19d20309c1b8b3046",
    "page-absente.json": "fe3390142557e0725bfd08d585e0f13d641cfecead39ca9fdb36491b1b819bd7",
    "rien-trouve.json": "795c09dfbfea4b1baf5f8082dd12ad4d10b2633c44fe7e969be8a0735fba6b2e",
    "theme-seul.json": "7d06b0b2c998c6bc02d71c3f26bed5de748b7ab75b00e82566522bc8d5d32492",
}
EXEMPLES = [n for n in EMPREINTES if n.endswith(".json")]
PD1 = ("Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier vide, sans rien ajouter au "
       "panier ni passer commande. Les traceurs qui ne se déclenchent qu'au paiement, après un ajout au panier, dans le "
       "compte client ou sur d'autres pages ne sont pas couverts.")
INTERDITS = ("conforme", "conformité", "illégal", "conseil juridique", "infraction", "amende", "sanction", "customer privacy",
             "consent mode", "événements clients", "liquid", "snippet", "code source")
CLES_VOIX = ("ouverture", "verifie", "verifie_partiel", "verifie_prospect", "nombre", "nombre_zero", "nombre_theme",
             "nombre_zero_theme", "nombre_confirmer", "liste", "liste_un", "refus", "refus_zero", "pourquoi", "pourquoi_refus", "changer", "suite",
             "suite_zero", "portee")
SANS_FFMPEG = importlib.util.find_spec("imageio_ffmpeg") is None and os.environ.get("GITHUB_ACTIONS") != "true"
ffmpeg_requis = pytest.mark.skipif(SANS_FFMPEG, reason="imageio-ffmpeg absent : tests lancés en CI")


# ---------- aides ----------

def exemple(nom="nominal.json", **changements):
    d = json.loads((CONTRAT / nom).read_text(encoding="utf-8"))
    d.update(copy.deepcopy(changements))
    return d


def outils(n):
    return [{"nom": f"Outil {i}", "description": f"Description {i}."} for i in range(1, n + 1)]


def les_plans(d):
    from scanner_boutique.video import donnees, scenario
    donnees.verifier(d)
    return scenario.plans(d)


def texte(plan):
    brut = unescape(re.sub(r"<[^>]+>", " ", plan["html"]))
    return re.sub(r"\s+", " ", brut.replace("\u00a0", " ").replace("’", "'")).strip()


def par_cle(d):
    return {p["cle"]: p for p in les_plans(d)}


def coche(plan):
    return "coche" in plan["html"]


def video(*args, dossier, avant=(), **env):
    r = subprocess.run([sys.executable, *avant, "-m", "scanner_boutique", "video", *map(str, args)], cwd=dossier,
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=300,
                       env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1", **env})
    return r.returncode, r.stdout.decode("utf-8"), r.stderr.decode("utf-8")


def ecrire(dossier, d, nom="donnees.json"):
    (dossier / nom).write_bytes(json.dumps(d, ensure_ascii=False).encode("utf-8"))
    return dossier / nom


def voix(dossier, cles=CLES_VOIX, secondes=3.0):
    dossier.mkdir()
    n = round(48000 * secondes)
    son = b"".join(struct.pack("<h", round(6000 * math.sin(i / 20))) for i in range(n))
    for cle in cles:
        with wave.open(str(dossier / f"{cle}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(son)
    return dossier


def fiche_technique(mp4):
    import imageio_ffmpeg
    r = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-hide_banner", "-i", str(mp4)], capture_output=True)
    t = r.stderr.decode("utf-8", "replace")
    h, m, s = re.search(r"Duration: (\d+):(\d+):([\d.]+)", t).groups()
    return t, int(h) * 3600 + int(m) * 60 + float(s)


# ---------- contrat video-v1 ----------

def test_contrat_empreintes_identiques_dans_les_deux_depots():
    assert {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in CONTRAT.iterdir()} == EMPREINTES


@pytest.mark.parametrize("nom", EXEMPLES)
def test_contrat_chaque_exemple_est_accepte(nom):
    assert les_plans(exemple(nom))


@pytest.mark.parametrize("changement", [
    {"schema": "video-v2"}, {"boutique": ""}, {"boutique": 3}, {"date": None}, {"fictif": "oui"}, {"a_confirmer": -1},
    {"a_identifier": True}, {"a_identifier": "2"}, {"avant": [{"nom": "X"}]}, {"avant": {}}, {"bandeau_a_confirmer": 1},
    {"verifications": {"theme": "fait", "avant": "fait"}},
    {"verifications": {"theme": "oui", "avant": "fait", "refus": "fait"}},
    {"apres_refus": None}, {"apres_refus": ["Pixel Meta"]}, {"pages": None}, {"pages": {"visitees": 0, "non_visitees": []}},
    {"pages": {"visitees": 3, "non_visitees": "collection"}},
    {"verifications": {"theme": "fait", "avant": "non_fait", "refus": "fait"}},
    {"note_interne": "à ne pas montrer"}])  # VB6 : une clé inconnue est refusée
def test_contrat_donnees_refusees(changement):
    from scanner_boutique.video import donnees
    with pytest.raises(donnees.DonneesInvalides):
        donnees.verifier(exemple(**changement))


@pytest.mark.parametrize("cle", ["pages", "autres_a_corriger", "apres_refus", "schema"])
def test_contrat_cle_manquante_refusee(cle):
    from scanner_boutique.video import donnees
    d = exemple()
    del d[cle]
    with pytest.raises(donnees.DonneesInvalides, match=cle):
        donnees.verifier(d)


# ---------- VA : nominal ----------

def test_VA1_les_neuf_plans_dans_l_ordre_et_leurs_nombres():
    suite = les_plans(exemple())
    assert [p["cle"] for p in suite] == ["ouverture", "verifie", "nombre", "liste", "refus", "pourquoi", "changer", "suite",
                                         "portee"]
    p = {q["cle"]: texte(q) for q in suite}
    assert "atelier-rive-claire.example" in p["ouverture"] and "22 décembre 2026" in p["ouverture"]
    assert "4 outils de suivi se déclenchent" in p["nombre"]
    assert "2 services à identifier" in p["nombre"] and "1 point à confirmer" in p["nombre"]
    assert "Pixel Meta" in p["refus"] and "Google Analytics" in p["refus"] and "TikTok" not in p["refus"]


def test_VA1_VA3_durees_sans_voix():
    def duree(nom):
        return sum(p["duree"] for p in les_plans(exemple(nom)))
    assert 60 <= duree("nominal.json") <= 90 and 60 <= duree("page-absente.json") <= 90
    assert 40 <= duree("rien-trouve.json") <= 60


def test_VA2_l_ordre_recu_est_garde():
    t = texte(par_cle(exemple())["liste"])
    assert t.index("Pixel Meta") < t.index("Pixel TikTok") < t.index("Google Analytics")
    assert "Klaviyo" not in t and "et 1 autre dans votre rapport" in t


def test_VA3_rien_trouve():
    p = par_cle(exemple("rien-trouve.json"))
    assert list(p) == ["ouverture", "verifie", "nombre_zero", "refus_zero", "suite_zero", "portee"]
    assert p["nombre_zero"]["dit"].startswith("Dans ce que j’ai pu vérifier")
    assert coche(p["nombre_zero"]) and coche(p["refus_zero"])
    assert PD1 in texte(p["portee"])


@pytest.mark.parametrize("n, attendu, liste, suite", [
    (1, "1 outil de suivi se déclenche", "liste_un", None), (2, "2 outils de suivi se déclenchent", "liste", None),
    (3, "3 outils de suivi se déclenchent", "liste", None),
    (4, "4 outils de suivi se déclenchent", "liste", "et 1 autre dans votre rapport"),
    (12, "12 outils de suivi se déclenchent", "liste", "et 9 autres dans votre rapport")])
def test_VA5_accords_et_trois_outils_au_plus(n, attendu, liste, suite):
    p = par_cle(exemple(avant=outils(n), apres_refus={"reviennent": [], "contactes": 0, "services": 0}))
    assert (attendu + " ") in texte(p["nombre"]) + " "
    t = texte(p[liste])
    assert len(re.findall(r"Outil \d", t)) == min(n, 3)
    assert (suite in t) if suite else ("dans votre rapport" not in t)


def test_VA5_accords_apres_un_refus():
    def refus(noms, contactes=0, services=0):
        d = exemple(apres_refus={"reviennent": noms, "contactes": contactes, "services": services})
        return texte(par_cle(d)["refus" if noms else "refus_zero"])
    t = refus(["A1", "A2", "A3", "A4", "A5"], contactes=1)
    assert "A3" in t and "A4" not in t and "et 2 autres" in t and "1 autre outil est encore contacté, sans cookie" in t
    assert "2 autres outils sont encore contactés, sans cookie" in refus(["A1"], contactes=2)
    assert "1 service à identifier reste actif" in refus(["A1"], services=1)
    assert "2 services à identifier restent actifs" in refus([], services=2)


def test_theme_seul_ce_que_le_code_prevoit():
    p = par_cle(exemple("theme-seul.json"))
    assert list(p) == ["ouverture", "verifie_partiel", "nombre_theme", "liste_un", "pourquoi", "changer", "suite", "portee"]
    assert "1 outil de suivi prévu" in texte(p["nombre_theme"]) and "2 points à confirmer" in texte(p["nombre_theme"])
    assert "Le diagnostic visite" not in texte(p["portee"]) and "le code du thème" in texte(p["portee"])


def test_retour_seulement_apres_un_refus():
    d = exemple(avant=[], apres_refus={"reviennent": ["Pixel Meta"], "contactes": 0, "services": 0}, a_confirmer=0,
                a_identifier=0)
    assert [p["cle"] for p in les_plans(d)] == ["ouverture", "verifie", "nombre_zero", "refus", "pourquoi_refus", "changer",
                                               "suite", "portee"]


# ---------- encore contactés, page absente, autres points (ajouts du 31/12) ----------

def test_encore_contactes_sans_cookie_une_ligne_et_pas_de_coche():
    p = par_cle(exemple("encore-contactes.json"))
    assert "2 outils sont encore contactés, sans cookie" in texte(p["refus_zero"])
    assert not coche(p["refus_zero"])
    d = exemple("encore-contactes.json", apres_refus={"reviennent": [], "contactes": 1, "services": 0})
    assert "1 outil est encore contacté, sans cookie" in texte(par_cle(d)["refus_zero"])


def test_service_a_identifier_encore_actif_pas_de_coche():
    d = exemple("rien-trouve.json", a_identifier=1, apres_refus={"reviennent": [], "contactes": 0, "services": 1})
    p = par_cle(d)
    assert not coche(p["refus_zero"]) and "1 service à identifier reste actif" in texte(p["refus_zero"])


def test_page_absente_jamais_dite_visitee():
    p = par_cle(exemple("page-absente.json"))
    assert "Vérifié sur 3 pages" in texte(p["verifie_prospect"]) and "4 pages" not in " ".join(map(texte, p.values()))
    t = texte(p["portee"])
    assert PD1 in t and t.endswith("Page non visitée cette fois : collection.")
    d = exemple(pages={"visitees": 1, "non_visitees": ["collection", "fiche produit", "panier vide"]})
    p = par_cle(d)
    assert "Vérifié sur 1 page " in texte(p["verifie"]) + " "
    assert "Pages non visitées cette fois : collection, fiche produit, panier vide." in texte(p["portee"])


def test_autre_point_a_corriger_jamais_tu():
    d = exemple("rien-trouve.json", autres_a_corriger=1)
    p = par_cle(d)
    assert "1 autre point à corriger" in texte(p["nombre_zero"]) and not coche(p["nombre_zero"])
    assert "suite" in p and "suite_zero" not in p and "pourquoi" not in p


def test_theme_lu_en_partie():
    d = exemple(verifications={"theme": "partiel", "avant": "fait", "refus": "fait"})
    assert "Vérifié en partie" in texte(par_cle(d)["verifie_partiel"])


# ---------- VP : phrase réservée au prospect, dont seul le thème n'a pas été analysé (31/12) ----------

PROSPECT = ("J'ai visité votre boutique comme un client. Le code de votre thème n'a pas été analysé : il me faudrait votre "
            "accord pour y accéder.")


def prospect(**changements):
    return exemple(verifications={"theme": "non_fait", "avant": "fait", "refus": "fait"}, **changements)


def dite(plan):
    return plan["dit"].replace("\u00a0", " ").replace("’", "'")


def test_VP1_seul_le_theme_manque():
    p = par_cle(prospect())
    assert dite(p["verifie_prospect"]) == PROSPECT
    assert "verifie" not in p and "verifie_partiel" not in p
    assert texte(p["verifie_prospect"]).count("Non vérifié") == 1


@pytest.mark.parametrize("theme, avant, refus", [
    ("non_fait", "fait", "non_fait"), ("partiel", "fait", "fait"), ("fait", "fait", "non_fait"),
    ("fait", "non_fait", "non_fait")])
def test_VP2_les_autres_cas_gardent_la_phrase_generale(theme, avant, refus):
    d = exemple(verifications={"theme": theme, "avant": avant, "refus": refus})
    if refus == "non_fait":
        d["apres_refus"] = None
    if avant == "non_fait":
        d["pages"] = None
    p = par_cle(d)
    assert "verifie_partiel" in p and "verifie_prospect" not in p and "verifie" not in p


def poser(plans, sons):
    from scanner_boutique.video import fabrication
    return fabrication.poser_voix(plans, sons)


def test_VP3_phrase_enregistree_elle_est_dite(tmp_path):
    plans = les_plans(prospect())
    bande, manquantes = poser(plans, voix(tmp_path / "voix", secondes=0.1))
    assert bande and manquantes == [] and dite(plans[1]) == PROSPECT


def test_VP3_phrase_pas_encore_enregistree_la_phrase_generale_la_remplace(tmp_path):
    from scanner_boutique.video import scenario
    plans = les_plans(prospect())
    sons = voix(tmp_path / "voix", [c for c in CLES_VOIX if c != "verifie_prospect"], secondes=0.1)
    bande, manquantes = poser(plans, sons)
    assert bande and manquantes == []
    assert dite(plans[1]) == scenario.PHRASES["verifie_partiel"]  # le sous-titre suit toujours la voix


def test_VP4_ni_la_phrase_ni_son_remplacement(tmp_path):
    plans = les_plans(prospect())
    sons = voix(tmp_path / "voix", [c for c in CLES_VOIX if not c.startswith("verifie_")], secondes=0.1)
    assert poser(plans, sons) == (None, ["verifie_prospect"])
    assert dite(plans[1]) == PROSPECT


def test_VP4_une_autre_phrase_manque_sous_titres_seuls(tmp_path):
    plans = les_plans(prospect())
    sons = voix(tmp_path / "voix", [c for c in CLES_VOIX if c not in ("verifie_prospect", "portee")], secondes=0.1)
    assert poser(plans, sons) == (None, ["portee"])
    assert dite(plans[1]) == PROSPECT


@pytest.mark.navigateur
@ffmpeg_requis
def test_VP3_le_remplacement_est_signale(tmp_path):
    sons = voix(tmp_path / "voix", [c for c in CLES_VOIX if c != "verifie_prospect"], secondes=0.1)
    code, sortie, erreurs = video(ecrire(tmp_path, prospect()), "video.mp4", "--voix", sons, dossier=tmp_path)
    assert code == 0 and "avec la voix" in sortie
    assert "verifie_prospect" in erreurs and "sous-titres seuls" not in erreurs


# ---------- VB : négatif ----------

def test_VB1_verification_non_faite():
    d = exemple(verifications={"theme": "fait", "avant": "fait", "refus": "non_fait"}, apres_refus=None)
    p = par_cle(d)
    assert texte(p["verifie_partiel"]).count("Non vérifié") == 1
    assert "refus" not in p and "refus_zero" not in p


def test_VB2_zero_outil_mais_un_service_a_identifier():
    p = par_cle(exemple("rien-trouve.json", a_identifier=1))
    assert "1 service à identifier" in texte(p["nombre_zero"]) and not coche(p["nombre_zero"])


def test_VB2_points_a_confirmer_bandeau_cite_seulement_si_c_est_lui():
    d = exemple("theme-seul.json", avant=[])
    p = par_cle(d)
    assert "nombre_zero_theme" in p and not coche(p["nombre_zero_theme"])
    assert "2 points à confirmer" in texte(p["nombre_zero_theme"])
    assert "nombre_confirmer" in par_cle({**d, "bandeau_a_confirmer": True})


def test_VB3_aucun_terme_interdit():
    from scanner_boutique.video import scenario
    assert tuple(scenario.PHRASES) == CLES_VOIX
    tout = list(scenario.PHRASES.values())
    for nom in EXEMPLES:
        for p in les_plans(exemple(nom)):
            tout += [texte(p), p["dit"]]
    for t in tout:
        for mot in INTERDITS:
            assert mot not in t.lower(), t


def test_VB4_la_page_ne_connait_aucune_adresse_exterieure():
    dossier = ROOT / "src" / "scanner_boutique" / "video"
    page = (dossier / "page.html").read_text(encoding="utf-8")
    assert "http" not in page and "url(polices/" in page
    for nom in re.findall(r"url\((polices/[^)]+)\)", page):
        assert (dossier / nom).is_file()


def test_VB5_un_nom_hostile_reste_du_texte():
    mechant = "<script>alert(1)</script><img src=x>"
    d = exemple(boutique=mechant, date=mechant, avant=[{"nom": mechant, "description": mechant}],
                pages={"visitees": 3, "non_visitees": [mechant]},
                apres_refus={"reviennent": [mechant], "contactes": 0, "services": 0})
    for p in les_plans(d):
        assert "<script" not in p["html"] and "<img src=x" not in p["html"]


@pytest.mark.navigateur
@pytest.mark.parametrize("nom, changements", [
    ("nominal.json", {}), ("page-absente.json", {}),
    ("nominal.json", {"boutique": "b" * 60, "avant": [{"nom": "W" * 60, "description": "Mot long " * 20}] * 12,
                      "apres_refus": {"reviennent": ["W" * 60] * 5, "contactes": 3, "services": 2}, "autres_a_corriger": 2,
                      "pages": {"visitees": 1, "non_visitees": ["collection", "fiche produit", "panier vide"]}})])
def test_VB5_rien_ne_deborde(tmp_path, nom, changements):
    code, sortie, erreurs = video(ecrire(tmp_path, exemple(nom, **changements)), "--images", "vues", dossier=tmp_path)
    assert (code, erreurs) == (0, "")
    vues = sorted(f.name for f in (tmp_path / "vues").iterdir())
    assert vues[0] == "00-ouverture.jpg" and vues[-1] == "08-portee.jpg" and len(vues) == 9


# ---------- vraie vidéo ----------

@pytest.mark.navigateur
@ffmpeg_requis
def test_VA1_VA4_VB4_video_avec_voix_reseau_coupe(tmp_path):
    donnees = ecrire(tmp_path, exemple())
    sons = voix(tmp_path / "voix", secondes=6.0)
    code, sortie, erreurs = video(donnees, "video.mp4", "--voix", sons, dossier=tmp_path,
                                  HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9")
    assert (code, erreurs) == (0, "")
    t, duree = fiche_technique(tmp_path / "video.mp4")
    assert "Video: h264" in t and "1920x1080" in t and "yuv420p" in t and "25 fps" in t and "Audio: aac" in t
    assert 60 <= duree <= 90
    assert re.fullmatch(r"video\.mp4 : \d+,\d s, 9 plans, avec la voix\n", sortie)
    assert sorted(f.name for f in tmp_path.iterdir()) == ["donnees.json", "video.mp4", "voix"]


@pytest.mark.navigateur
@ffmpeg_requis
def test_VC3_enregistrement_manquant_sous_titres_seuls(tmp_path):
    sons = voix(tmp_path / "voix", [c for c in CLES_VOIX if c != "refus_zero"], secondes=0.1)
    (sons / "portee.wav").write_bytes(b"pas un son")
    code, sortie, erreurs = video(ecrire(tmp_path, exemple("rien-trouve.json")), "video.mp4", "--voix", sons, dossier=tmp_path)
    assert code == 0 and "sous-titres seuls" in sortie
    assert "voix incomplète" in erreurs and "refus_zero" in erreurs and "portee" in erreurs and "ouverture" not in erreurs
    t, duree = fiche_technique(tmp_path / "video.mp4")
    assert "Audio" not in t and 40 <= duree <= 60


MESURE = r"""
import resource, subprocess, sys
from contextlib import contextmanager
from scanner_boutique.video import fabrication

image = subprocess.run([fabrication.ffmpeg(), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=1920x1080", "-frames:v",
                        "1", "-f", "mjpeg", "-"], stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout

class Page:
    def evaluate(self, _, instant):
        return instant

    def screenshot(self, **_):
        return image

@contextmanager
def page(plans, coin):
    yield Page(), 12, []

fabrication._page = page
fabrication.fabriquer([], "", sys.argv[1])
print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024)
"""


@ffmpeg_requis
@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="mémoire mesurée sous Linux seulement")
def test_VA5_ffmpeg_reste_sobre_en_memoire(tmp_path):
    """Un ordinateur de bureau a parfois peu de mémoire libre : ffmpeg, sans Chromium, tient en moins de 350 Mo."""
    r = subprocess.run([sys.executable, "-c", MESURE, "video.mp4"], cwd=tmp_path, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=120,
                       env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"})
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert (tmp_path / "video.mp4").is_file()
    assert int(r.stdout) < 350


# ---------- VC : échec ----------

def test_VC1_aucune_verification_aboutie(tmp_path):
    d = exemple("theme-seul.json", verifications={"theme": "non_fait", "avant": "non_fait", "refus": "non_fait"}, avant=[])
    code, sortie, erreurs = video(ecrire(tmp_path, d), "video.mp4", dossier=tmp_path)
    assert code == 2 and sortie == "" and "aucune vérification n'a abouti" in erreurs
    assert not (tmp_path / "video.mp4").exists()


@pytest.mark.parametrize("contenu", [None, b"{", b"\xff\xfe", b"[]", b'{"schema": "video-v1"}'])
def test_VC2_donnees_illisibles(tmp_path, contenu):
    if contenu is not None:
        (tmp_path / "donnees.json").write_bytes(contenu)
    (tmp_path / "video.mp4").write_bytes(b"ancienne")
    code, sortie, erreurs = video("donnees.json", "video.mp4", dossier=tmp_path)
    assert code == 2 and "donnees.json" in erreurs and "Traceback" not in erreurs
    assert (tmp_path / "video.mp4").read_bytes() == b"ancienne"


@pytest.mark.parametrize("args", [[], ["donnees.json"], ["donnees.json", "video.avi"], ["donnees.json", "absent/video.mp4"]])
def test_arguments_refuses(tmp_path, args):
    ecrire(tmp_path, exemple())
    code, _, erreurs = video(*args, dossier=tmp_path)
    assert code == 2 and erreurs and "Traceback" not in erreurs


def test_VC4_ffmpeg_absent(tmp_path):
    faux = tmp_path / "faux"
    faux.mkdir()
    (faux / "imageio_ffmpeg.py").write_bytes(b"raise ImportError('absent')\n")
    (tmp_path / "video.mp4").write_bytes(b"ancienne")
    code, _, erreurs = video(ecrire(tmp_path, exemple()), "video.mp4", dossier=tmp_path,
                             PYTHONPATH=os.pathsep.join([str(faux), str(ROOT / "src")]))
    assert code == 2 and "ffmpeg absent" in erreurs and "[video]" in erreurs
    assert (tmp_path / "video.mp4").read_bytes() == b"ancienne"


@pytest.mark.navigateur
def test_VC4_ffmpeg_en_echec(tmp_path):
    faux = tmp_path / "faux"
    faux.mkdir()
    (faux / "imageio_ffmpeg.py").write_bytes(
        b"import sys\ndef get_ffmpeg_exe():\n    return sys.executable\n")  # Python refuse les options de ffmpeg
    (tmp_path / "video.mp4").write_bytes(b"ancienne")
    code, _, erreurs = video(ecrire(tmp_path, exemple("rien-trouve.json")), "video.mp4", dossier=tmp_path,
                             PYTHONPATH=os.pathsep.join([str(faux), str(ROOT / "src")]))
    assert code == 2 and "ffmpeg" in erreurs and "Traceback" not in erreurs
    assert (tmp_path / "video.mp4").read_bytes() == b"ancienne"
    assert sorted(f.name for f in tmp_path.iterdir()) == ["donnees.json", "faux", "video.mp4"]


@pytest.mark.navigateur
@ffmpeg_requis
@pytest.mark.skipif(os.name == "nt", reason="interruption envoyée par un signal POSIX")
def test_VC4_interruption(tmp_path):
    (tmp_path / "video.mp4").write_bytes(b"ancienne")
    p = subprocess.Popen([sys.executable, "-m", "scanner_boutique", "video", str(ecrire(tmp_path, exemple())), "video.mp4"],
                         cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"})
    limite = time.monotonic() + 60
    while not list(tmp_path.glob("*partiel*")) and time.monotonic() < limite:
        time.sleep(0.1)
    p.send_signal(signal.SIGINT)
    _, erreurs = p.communicate(timeout=60)
    assert p.returncode == 2 and "interrompue" in erreurs.decode("utf-8")
    assert (tmp_path / "video.mp4").read_bytes() == b"ancienne"
    assert sorted(f.name for f in tmp_path.iterdir()) == ["donnees.json", "video.mp4"]


# ---------- installation et README ----------

def test_la_page_est_un_fichier_du_paquet():
    dossier = ROOT / "src" / "scanner_boutique" / "video"
    for nom in ("page.html", "logo.svg"):
        assert (dossier / nom).is_file()
    assert len(list((dossier / "polices").glob("*.woff2"))) == 4


def test_aucun_enregistrement_de_voix_dans_le_depot():
    suivis = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    assert not re.search(r"\.(wav|m4a|mp3|mp4)$", suivis, re.M | re.I)


def test_README_explique_la_video():
    t = re.sub(r"\s+", " ", (ROOT / "README.md").read_text(encoding="utf-8"))
    for extrait in ("scanner-boutique video <donnees.json> <sortie.mp4> [--voix DOSSIER]", 'pip install ".[video]"',
                    "contrat-video-v1", "**Vidéo**"):
        assert extrait in t, extrait
