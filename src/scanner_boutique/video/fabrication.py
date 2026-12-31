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
    """Écrit `sortie` d'un seul coup, à la fin ; renvoie (durée, textes qui débordent)."""
    programme, sortie = ffmpeg(), Path(sortie)
    partiel = sortie.with_name(f".{sortie.stem}.partiel.mp4")
    try:
        with tempfile.TemporaryDirectory() as travail, open(Path(travail) / "ffmpeg.txt", "w+b") as journal:
            son = []
            if bande:
                voix = Path(travail) / "voix.wav"
                with wave.open(str(voix), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(CADENCE)
                    w.writeframes(bande)
                son = ["-i", str(voix), "-c:a", "aac", "-b:a", "128k"]
            # Peu de fils et peu d'images d'avance : 230 Mo au lieu de 570 pour ffmpeg, sur un PC qui en manque.
            commande = [programme, "-y", "-loglevel", "error", "-f", "image2pipe", "-threads", "1", "-c:v", "mjpeg",
                        "-framerate", str(IPS), "-i", "-", *son, "-vf", "scale=in_range=pc:out_range=tv,format=yuv420p", "-c:v", "libx264",
                        "-crf", "20", "-preset", "veryfast", "-threads", "2", "-rc-lookahead", "5",
                        "-filter_threads", "1", "-movflags", "+faststart", str(partiel)]
            with _page(plans, coin) as (page, duree, trop):
                assemblage = subprocess.Popen(commande, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=journal)
                try:
                    _dessiner(page, duree, assemblage.stdin)
                    assemblage.stdin.close()
                    code = assemblage.wait()
                except (BrokenPipeError, OSError):  # ffmpeg s'est arrêté : son message dit pourquoi
                    code = assemblage.wait() or 1
                finally:
                    if assemblage.poll() is None:
                        assemblage.kill()
                        assemblage.wait()
            if code:
                journal.seek(0)
                message = (journal.read().decode("utf-8", "replace").strip().splitlines() or ["aucun message"])[-1]
                raise ErreurVideo(f"ffmpeg a échoué : {message}")
            partiel.replace(sortie)
    except OSError as e:
        raise ErreurVideo(f"écriture impossible : {sortie.name} ({e.strerror or e})") from None
    finally:
        partiel.unlink(missing_ok=True)
    return duree, trop


def _dessiner(page, duree, flux):
    """Envoie chaque image à ffmpeg ; une image identique à la précédente n'est pas redessinée."""
    precedente = image = None
    for n in range(round(duree * IPS)):
        signature = page.evaluate("t => rendre(t)", n / IPS)
        if signature != precedente:
            image, precedente = page.screenshot(type="jpeg", quality=95), signature
        flux.write(image)
