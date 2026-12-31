"""Dessine les plans dans Chromium, hors ligne, et les assemble en MP4 (H.264, AAC) avec la voix si elle est complète."""
import subprocess
import tempfile
import wave
from contextlib import contextmanager
from pathlib import Path

from scanner_boutique.video import scenario

ICI = Path(__file__).resolve().parent
IPS = 25  # images par seconde
CADENCE = 48000  # voix : 48 kHz, mono, 16 bits
AVANT, APRES = 0.5, 0.8  # silence autour de chaque phrase, en secondes
FFMPEG_ABSENT = 'ffmpeg absent : pip install ".[video]"'


class ErreurVideo(Exception):
    """La vidéo ne peut pas être fabriquée ; rien n'est écrit à la place de la précédente."""


def ffmpeg():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise ErreurVideo(FFMPEG_ABSENT) from None


# ---------- voix ----------

def _son(fichier):
    """Échantillons d'une phrase, ou None si l'enregistrement est absent, illisible ou d'un autre format."""
    try:
        with wave.open(str(fichier)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (CADENCE, 1, 2):
                return None
            return w.readframes(w.getnframes()) or None
    except (OSError, EOFError, wave.Error):
        return None


def poser_voix(plans, dossier):
    """(bande son, []) en calant la durée de chaque plan sur sa phrase, ou (None, phrases manquantes) : tout ou rien.

    Une phrase pas encore enregistrée peut avoir une remplaçante, seulement si la voix est alors complète."""
    def lire(cle):
        return _son(Path(dossier) / f"{cle}.wav")

    sons = {p["cle"]: lire(p["cle"]) for p in plans}
    remplaces = []
    for p in plans:
        autre = scenario.REMPLACANTES.get(p["cle"])
        if autre and sons[p["cle"]] is None and (son := lire(autre)):
            del sons[p["cle"]]
            sons[autre] = son
            remplaces.append(p)
    if manquantes := [cle for cle, son in sons.items() if son is None]:
        return None, manquantes
    for p in remplaces:
        scenario.remplacer(p)
    bande = bytearray()
    for p in plans:
        son = sons[p["cle"]]
        parle = len(son) / 2 / CADENCE
        # Durée arrondie à une image entière : son et image ne se décalent jamais.
        p["duree"] = round(max(5.4, AVANT + parle + APRES, p["lecture"]) * IPS) / IPS
        bande += bytes(2 * round(AVANT * CADENCE)) + son
        bande += bytes(2 * round((p["duree"] - AVANT) * CADENCE) - len(son))
    return bytes(bande), []


# ---------- dessin ----------

@contextmanager
def _page(plans, coin):
    """(page prête à dessiner, durée totale, textes qui débordent). Le réseau est coupé : seuls des fichiers sont lus."""
    try:
        from playwright.sync_api import Error as ErreurPlaywright
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ErreurVideo("Playwright absent (pip install playwright)") from None
    try:
        with sync_playwright() as p:
            try:
                chromium = p.chromium.launch(handle_sigint=False)  # une interruption passe par Python, qui nettoie
            except ErreurPlaywright:
                raise ErreurVideo("Chromium absent (python -m playwright install chromium)") from None
            try:
                page = chromium.new_page(viewport={"width": 1920, "height": 1080}, offline=True)
                page.goto((ICI / "page.html").as_uri())
                duree = page.evaluate("([plans, coin]) => preparer(plans, coin)", [plans, coin])
                yield page, duree, page.evaluate("debordements()")
            finally:
                chromium.close()
    except ErreurPlaywright as e:
        raise ErreurVideo(f"dessin de la vidéo impossible : {str(e).splitlines()[0]}") from None


def images(plans, coin, dossier):
    """Une image de contrôle par plan, à la fin du plan ; renvoie les textes qui débordent."""
    dossier = Path(dossier)
    try:
        dossier.mkdir(exist_ok=True)
        with _page(plans, coin) as (page, _, trop):
            debut = 0
            for rang, p in enumerate(plans):
                page.evaluate("t => { rendre(t) }", debut + p["duree"] - 0.4)
                page.screenshot(path=dossier / f"{rang:02}-{p['cle']}.jpg", type="jpeg", quality=80)
                debut += p["duree"]
    except OSError as e:
        raise ErreurVideo(f"écriture impossible dans {dossier.name} ({e.strerror or e})") from None
    return trop


def fabriquer(plans, coin, sortie, bande=None):
    """Écrit `sortie` d'un seul coup, à la fin ; renvoie (durée, textes qui débordent).

    Chromium dessine tout, se ferme, puis ffmpeg assemble : jamais les deux en mémoire en même temps."""
    programme, sortie = ffmpeg(), Path(sortie)
    partiel = sortie.with_name(f".{sortie.stem}.partiel.mp4")
    try:
        with tempfile.TemporaryDirectory() as travail:
            travail = Path(travail)
            son = []
            if bande:
                with wave.open(str(travail / "voix.wav"), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(CADENCE)
                    w.writeframes(bande)
                son = ["-i", str(travail / "voix.wav"), "-c:a", "aac", "-b:a", "128k"]
            with _page(plans, coin) as (page, duree, trop):
                liste, total = _dessiner(page, duree, travail)
            # Peu de fils et peu d'images d'avance : ffmpeg tient en 240 Mo.
            _assembler([programme, "-y", "-loglevel", "error", "-threads", "1", "-f", "concat", "-i", str(liste), *son,
                        "-vf", f"scale=in_range=pc:out_range=tv,format=yuv420p,fps={IPS}", "-frames:v", str(total),
                        "-c:v", "libx264", "-crf", "20", "-preset", "veryfast", "-threads", "2", "-rc-lookahead", "5",
                        "-filter_threads", "1", "-movflags", "+faststart", str(partiel)], travail / "ffmpeg.txt")
            partiel.replace(sortie)
    except OSError as e:
        raise ErreurVideo(f"écriture impossible : {sortie.name} ({e.strerror or e})") from None
    finally:
        partiel.unlink(missing_ok=True)
    return duree, trop


def _dessiner(page, duree, dossier):
    """Écrit chaque image différente une seule fois ; renvoie (liste pour ffmpeg avec leurs durées, nombre d'images)."""
    total, precedente, images = round(duree * IPS), None, []
    for n in range(total):
        signature = page.evaluate("t => rendre(t)", n / IPS)
        if signature != precedente:
            nom, precedente = f"{len(images):05}.jpg", signature
            (dossier / nom).write_bytes(page.screenshot(type="jpeg", quality=95))
            images.append([nom, 0])
        images[-1][1] += 1
    lignes = ["ffconcat version 1.0", *(f"file {nom}\nduration {fois / IPS:.2f}" for nom, fois in images)]
    lignes.append(f"file {images[-1][0]}")  # sans ce rappel, ffmpeg oublie la durée de la dernière image
    liste = dossier / "images.txt"
    liste.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return liste, total


def _assembler(commande, journal):
    with open(journal, "w+b") as messages:
        assemblage = subprocess.Popen(commande, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=messages)
        try:
            code = assemblage.wait()
        finally:
            if assemblage.poll() is None:
                assemblage.kill()
                assemblage.wait()
        if code:
            messages.seek(0)
            message = (messages.read().decode("utf-8", "replace").strip().splitlines() or ["aucun message"])[-1]
            raise ErreurVideo(f"ffmpeg a échoué : {message}")
