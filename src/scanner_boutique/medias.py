"""Contenu des images, polices et vidéos : retiré à l'enregistrement, remplacé au rejeu par un petit fichier valide.

Une image garde ses dimensions : réduite à un point, elle ferait remonter le bas de la page et déclencherait des
chargements « à la vue » que la vraie visite n'a pas eus. Elle devient un PNG uni, que Chromium affiche quel que soit le
type annoncé (JPEG, WebP, AVIF). Les SVG, du texte léger, et les très petits contenus (pixels de mesure) sont gardés.
"""
import base64
import re
import struct
import zlib

GARDE = 1024  # octets : en dessous, le contenu ne pèse rien et reste tel quel
TYPES_RETIRES = {"image", "font", "media"}  # types de ressource donnés par Playwright
MIME_RETIRES = re.compile(r"(image|font|video|audio)/", re.I)
COTE_MAX = 20000  # pixels : au-delà, dimensions tenues pour fausses

# Police à deux glyphes (fontTools), vidéos d'une image noire de 16 x 16 (ffmpeg), un échantillon de silence.
WOFF2 = (
    "d09GMgABAAAAAADsAAoAAAAAAjwAAACjAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAABmAANAoUNAE2AiQDCAsGAAQgBTwHIBulARieBc45rraQHF"
    "tjQ/4WUTaYs3eHeIUB/xiDRXgEymJq6iqUa5NaampIHkjtRoDC+pL/4TgecK1KxJhMlWSICbABB0HJdKPOMzkYMcBNhW3zbVBonLTgZGyMEey3"
    "zbIAKDAIGgMYEDo5W19AED7y50d/dP/Adxe9YFloBULvd+RFfi0BAFRe+EdQWkABAGBcBUQQUCJaZolSjwqfx93DXQMAAAA=")
WOFF = (
    "d09GRgABAAAAAAIUAAoAAAAAAjwAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAABPUy8yAAABZAAAACIAAABgQRdA22NtYXAAAAGQAAAAKQAAADQADA"
    "BzZ2x5ZgAAAcQAAAAUAAAAFBcTOkloZWFkAAAA9AAAADYAAAA2Lc+DiWhoZWEAAAEsAAAAHgAAACQDKwMaaG10eAAAAYgAAAAIAAAACALuAABs"
    "b2NhAAABvAAAAAYAAAAGAAoACm1heHAAAAFMAAAAFgAAACAABAAFbmFtZQAAAdgAAAAtAAAAPACbXshwb3N0AAACCAAAAAwAAAAgAAMAAAABAA"
    "AAAQAAjAHbGV8PPPUAAwPoAAAAAOdYIVAAAAAA51ghUAAAAAAACQAJAAAAAwACAAAAAAAAeJxjYGRgYFb4b8HAwPgFiF8zcDIARVAAEwBUygNJ"
    "AAB4nGNgZGBgYGJgZgDRIBYaAAAA+QAKAAB4nGNgZixnnMDAysDCQBgwInPsgQBIKQAhLgCUAQCPvAJzAAAB9AAAAPoAAHicY2BgYGJgYGAGYh"
    "EgyQimWRgUgDQLEIL4Cv//Q8j/D8F8BgBP4gZ8AAAAAAAACgAKAAAAAQAAAAAACQAJAAIAADE1FwkJCXicY2BgYGEwY2BkAAFGMA1hM4F5zAyM"
    "LJxAmgkIIWwQiyUsiCGMIQgAFkEBwgAAAHicY2BmwAsAAH0ABA==")
TTF = (
    "AAEAAAAKAIAAAwAgT1MvMkEXQNsAAAEoAAAAYGNtYXAADABzAAABkAAAADRnbHlmFxM6SQAAAcwAAAAUaGVhZC3Pg4kAAACsAAAANmhoZWEDKw"
    "MaAAAA5AAAACRobXR4Au4AAAAAAYgAAAAIbG9jYQAKAAoAAAHEAAAABm1heHAABAAFAAABCAAAACBuYW1lAJteyAAAAeAAAAA8cG9zdAADAAAA"
    "AAIcAAAAIAABAAAAAQAAjAHbGV8PPPUAAwPoAAAAAOdYIVAAAAAA51ghUAAAAAAACQAJAAAAAwACAAAAAAAAAAEAAAMg/zgAAAH0AAAB6wAJAA"
    "EAAAAAAAAAAAAAAAAAAAACAAEAAAACAAMAAQAAAAAAAgAAAAAAAAAAAAAAAAAAAAAAAwF3AZAABQAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAPz8/PwAAACAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAAB9AAAAPoAAAAAAAIAAAADAAAAFA"
    "ADAAEAAAAUAAQAIAAAAAQABAABAAAAIP//AAAAIP///+EAAQAAAAAAAAAKAAoAAAABAAAAAAAJAAkAAgAAMTUXCQkJAAAABAA2AAEAAAAAAAEA"
    "AQAAAAEAAAAAAAIAAQABAAMAAQQJAAEAAgACAAMAAQQJAAIAAgAEVlIAVgBSAAMAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
WEBM = (
    "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAAGkEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZUrmtTrIHGTb"
    "uMU6uEElTDZ1OsggEMTbuMU6uEHFO7a1OsggGO7AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmoCrXsYMPQkBNgIRMYXZmV0GETGF2ZkSJiECPQAAAAAAAFl"
    "Sua8GuAQAAAAAAADjXgQFzxYgAAAAAAAAAAZyBACK1nIN1bmSIgQCGhVZfVlA4g4EBI+ODhDuaygDgibCBELqBEJqBAhJUw2fQc3PNY8CLY8WI"
    "AAAAAAAAAAFnyJhFo4dFTkNPREVSRIeLTGF2YyBsaWJ2cHhnyKFFo4hEVVJBVElPTkSHkzAwOjAwOjAxLjAwMDAwMDAwMAAfQ7Z1qOeBAKOjgQ"
    "AAgBACAJ0BKhAAEAAARwiFhYiZhIgCAgAMDWAA/v+rUIAcU7trkbuPs4EAt4r3gQHxggFh8IED")
MP4 = (
    "AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAAIZnJlZQAAAs1tZGF0AAACrQYF//+p3EXpvebZSLeWLNgg2SPu73gyNjQgLSBjb3"
    "JlIDE2NCByMzEwOCAzMWUxOWY5IC0gSC4yNjQvTVBFRy00IEFWQyBjb2RlYyAtIENvcHlsZWZ0IDIwMDMtMjAyMyAtIGh0dHA6Ly93d3cudmlk"
    "ZW9sYW4ub3JnL3gyNjQuaHRtbCAtIG9wdGlvbnM6IGNhYmFjPTEgcmVmPTMgZGVibG9jaz0xOjA6MCBhbmFseXNlPTB4MzoweDExMyBtZT1oZX"
    "ggc3VibWU9NyBwc3k9MSBwc3lfcmQ9MS4wMDowLjAwIG1peGVkX3JlZj0xIG1lX3JhbmdlPTE2IGNocm9tYV9tZT0xIHRyZWxsaXM9MSA4eDhk"
    "Y3Q9MSBjcW09MCBkZWFkem9uZT0yMSwxMSBmYXN0X3Bza2lwPTEgY2hyb21hX3FwX29mZnNldD0tMiB0aHJlYWRzPTEgbG9va2FoZWFkX3Rocm"
    "VhZHM9MSBzbGljZWRfdGhyZWFkcz0wIG5yPTAgZGVjaW1hdGU9MSBpbnRlcmxhY2VkPTAgYmx1cmF5X2NvbXBhdD0wIGNvbnN0cmFpbmVkX2lu"
    "dHJhPTAgYmZyYW1lcz0zIGJfcHlyYW1pZD0yIGJfYWRhcHQ9MSBiX2JpYXM9MCBkaXJlY3Q9MSB3ZWlnaHRiPTEgb3Blbl9nb3A9MCB3ZWlnaH"
    "RwPTIga2V5aW50PTI1MCBrZXlpbnRfbWluPTEgc2NlbmVjdXQ9NDAgaW50cmFfcmVmcmVzaD0wIHJjX2xvb2thaGVhZD00MCByYz1jcmYgbWJ0"
    "cmVlPTEgY3JmPTIzLjAgcWNvbXA9MC42MCBxcG1pbj0wIHFwbWF4PTY5IHFwc3RlcD00IGlwX3JhdGlvPTEuNDAgYXE9MToxLjAwAIAAAAAQZY"
    "iEABX//vfJ78Cm69vfgQAAAvBtb292AAAAbG12aGQAAAAAAAAAAAAAAAAAAAPoAAAD6AABAAABAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAA"
    "AAEAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAAACP3RyYWsAAABcdGtoZAAAAAMAAAAAAAAAAAAAAAEAAA"
    "AAAAAD6AAAAAAAAAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAEAAAAAAEAAAABAAAAAAACRlZHRzAAAAHGVsc3QA"
    "AAAAAAAAAQAAA+gAAAAAAAEAAAAAAbdtZGlhAAAAIG1kaGQAAAAAAAAAAAAAAAAAAEAAAABAAFXEAAAAAAAtaGRscgAAAAAAAAAAdmlkZQAAAA"
    "AAAAAAAAAAAFZpZGVvSGFuZGxlcgAAAAFibWluZgAAABR2bWhkAAAAAQAAAAAAAAAAAAAAJGRpbmYAAAAcZHJlZgAAAAAAAAABAAAADHVybCAA"
    "AAABAAABInN0YmwAAAC+c3RzZAAAAAAAAAABAAAArmF2YzEAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAEAAQAEgAAABIAAAAAAAAAAEMTGF2Yy"
    "BsaWJ4MjY0AAAAAAAAAAAAAAAAAAAAAAAAAAAY//8AAAA0YXZjQwFkAAr/4QAXZ2QACqzZXsBEAAADAAQAAAMACDxIllgBAAZo6+PLIsD9+PgA"
    "AAAAEHBhc3AAAAABAAAAAQAAABRidHJ0AAAAAAAAFigAABYoAAAAGHN0dHMAAAAAAAAAAQAAAAEAAEAAAAAAHHN0c2MAAAAAAAAAAQAAAAEAAA"
    "ABAAAAAQAAABRzdHN6AAAAAAAAAsUAAAABAAAAFHN0Y28AAAAAAAAAAQAAADAAAAA9dWR0YQAAADVtZXRhAAAAAAAAACFoZGxyAAAAAAAAAABt"
    "ZGlyYXBwbAAAAAAAAAAAAAAAAAhpbHN0")
WAV = b"RIFF\x26\0\0\0WAVEfmt \x10\0\0\0\x01\0\x01\0\x40\x1f\0\0\x80\x3e\0\0\x02\0\x10\0data\x02\0\0\0\0\0"


def a_retirer(type_ressource, mime, taille):
    if taille <= GARDE or "svg" in mime.lower():
        return False
    return type_ressource in TYPES_RETIRES or bool(MIME_RETIRES.match(mime))


# ---------- dimensions d'une image, lues dans son en-tête ----------

def _jpeg(o):
    i = 2
    while i + 9 < len(o):
        if o[i] != 0xFF:
            return None
        marque, longueur = o[i + 1], int.from_bytes(o[i + 2:i + 4], "big")
        if marque == 0xFF:  # octet de remplissage
            i += 1
        elif 0xC0 <= marque <= 0xCF and marque not in (0xC4, 0xC8, 0xCC):
            hauteur, largeur = struct.unpack(">HH", o[i + 5:i + 9])
            return largeur, hauteur
        else:
            i += 2 + longueur
    return None


def _webp(o):
    genre = o[12:16] if len(o) >= 30 or o[12:16] == b"VP8L" and len(o) >= 25 else b""
    if genre == b"VP8X":
        return int.from_bytes(o[24:27], "little") + 1, int.from_bytes(o[27:30], "little") + 1
    if genre == b"VP8L":
        bits = int.from_bytes(o[21:25], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if genre == b"VP8 ":
        largeur, hauteur = struct.unpack("<HH", o[26:30])
        return largeur & 0x3FFF, hauteur & 0x3FFF
    return None


def _avif(o):
    tailles = [struct.unpack(">II", o[m.end() + 4:m.end() + 12]) for m in re.finditer(b"ispe", o[:4096])
               if m.end() + 12 <= len(o)]
    return max(tailles, default=None)  # l'image entière, pas l'une de ses tuiles


def dimensions(octets):
    """(largeur, hauteur) d'un PNG, GIF, JPEG, WebP ou AVIF ; None si l'en-tête n'est pas reconnu."""
    try:
        if octets.startswith(b"\x89PNG\r\n\x1a\n"):
            taille = struct.unpack(">II", octets[16:24])
        elif octets.startswith((b"GIF87a", b"GIF89a")):
            taille = struct.unpack("<HH", octets[6:10])
        elif octets.startswith(b"\xff\xd8"):
            taille = _jpeg(octets)
        elif octets.startswith(b"RIFF") and octets[8:12] == b"WEBP":
            taille = _webp(octets)
        elif octets[4:8] == b"ftyp":
            taille = _avif(octets)
        else:
            taille = None
    except struct.error:
        return None
    return taille if taille and all(0 < cote <= COTE_MAX for cote in taille) else None


# ---------- petits fichiers de remplacement ----------

def _png(largeur, hauteur):
    def bloc(nom, donnees):
        return struct.pack(">I", len(donnees)) + nom + donnees + struct.pack(">I", zlib.crc32(nom + donnees))

    lignes = bytes(1 + (largeur + 7) // 8) * hauteur  # un bit par pixel, tout noir
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", largeur, hauteur, 1, 0, 0, 0, 0))
            + bloc(b"IDAT", zlib.compress(lignes, 9)) + bloc(b"IEND", b""))


def remplacant(type_ressource, mime, taille):
    """Petit fichier valide pour ce type. `taille` : dimensions de l'image d'origine, ou None."""
    mime = mime.lower()
    if type_ressource == "font" or mime.startswith("font/"):
        return base64.b64decode(WOFF2 if "woff2" in mime else WOFF if "woff" in mime else TTF)
    if mime.startswith("audio/"):
        return WAV
    if type_ressource == "media" or mime.startswith("video/"):
        return base64.b64decode(WEBM if "webm" in mime else MP4)
    return _png(*(taille or (1, 1)))
