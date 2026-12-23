"""Visites enregistrées écrites à la main (HAR) : aide des tests, ce n'est pas un test.

Les boutiques factices ne peuvent pas répondre par un 3xx (voir boutiques.py) : redirections, cookies multiples,
réponses en base64 ou absentes sont donc éprouvées par des HAR construits ici, rejoués hors ligne.
"""
import base64
import json
from datetime import datetime, timedelta, timezone

DEBUT = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
RECHARGEMENT = DEBUT + timedelta(seconds=60)
HTML = ("content-type", "text/html; charset=utf-8")
JS = ("content-type", "application/javascript")


def entree(url, corps="", *entetes, statut=200, methode="GET", secondes=0, binaire=False):
    """Une requête et sa réponse ; `secondes` après le début (60 et plus : après le rechargement)."""
    contenu = {"size": len(corps), "mimeType": "x"}
    if binaire:
        contenu.update(text=base64.b64encode(corps.encode("utf-8")).decode("ascii"), encoding="base64")
    elif corps:
        contenu["text"] = corps
    lieu = next((v for n, v in entetes if n.lower() == "location"), "")
    return {"startedDateTime": (DEBUT + timedelta(seconds=secondes)).isoformat().replace("+00:00", "Z"), "time": 1,
            "request": {"method": methode, "url": url, "httpVersion": "HTTP/1.1", "headers": [], "cookies": [],
                        "queryString": [], "headersSize": -1, "bodySize": 0},
            "response": {"status": statut, "statusText": "", "httpVersion": "HTTP/1.1", "cookies": [],
                         "headers": [{"name": n, "value": v} for n, v in entetes], "content": contenu,
                         "redirectURL": lieu, "headersSize": -1, "bodySize": -1},
            "cache": {}, "timings": {"send": 0, "wait": 0, "receive": 0}}


def har(*entrees, url="https://exemple.test/", rechargement=RECHARGEMENT):
    log = {"version": "1.2", "creator": {"name": "test", "version": "0"}, "entries": list(entrees)}
    if url is not None:
        log["_scanner_boutique"] = {"url": url, "rechargement": rechargement.isoformat() if rechargement else None}
    return {"log": log}


def ecrire(chemin, contenu):
    chemin.write_bytes(json.dumps(contenu, ensure_ascii=False).encode("utf-8"))
    return chemin
