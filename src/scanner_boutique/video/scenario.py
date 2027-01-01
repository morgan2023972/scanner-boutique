"""Choisit les plans de la vidéo d'après les données video-v1, sans rien recalculer.

Les phrases dites (`dit`) sont fixes : elles s'enregistrent une seule fois. Tout ce qui est propre à un client
(boutique, nombres, noms d'outils) est seulement affiché.
"""
from html import escape

from .donnees import DonneesInvalides

VISIBLES = 3  # outils montrés à l'écran ; le reste est renvoyé au rapport
VERIFICATIONS = (
    ("theme", "Le code de votre thème"),
    ("avant", "Ce qui part à l'arrivée d'un visiteur"),
    ("refus", "Ce qui reste actif après un refus"),
)

PHRASES = {
    "ouverture": "Voici, en une minute, le résultat du diagnostic cookies et traceurs de votre boutique.",
    "verifie": "J'ai vérifié trois choses : le code de votre thème, ce qui part quand un visiteur arrive, et ce qui "
               "reste actif quand il refuse les cookies.",
    "verifie_partiel": "Cette fois, toutes les vérifications n'ont pas été faites. Celles qui manquent sont indiquées à "
                       "l'écran, et je n'en tire aucune conclusion.",
    "verifie_prospect": "J'ai visité votre boutique comme un client. Le code de votre thème n'a pas été analysé : il me "
                        "faudrait votre accord pour y accéder.",
    "nombre": "Voici le nombre d'outils de suivi qui se déclenchent avant que le visiteur ait donné son accord.",
    "nombre_zero": "Dans ce que j'ai pu vérifier, aucun outil de suivi ne se déclenche avant l'accord du visiteur.",
    "nombre_theme": "D'après le code de votre thème, voici le nombre d'outils de suivi prévus pour se déclencher avant "
                    "l'accord du visiteur.",
    "nombre_zero_theme": "D'après le code de votre thème, aucun outil de suivi n'est prévu pour se déclencher avant "
                         "l'accord du visiteur.",
    "nombre_confirmer": "Des outils de suivi semblent bloqués par votre bandeau cookies. Ce point reste à confirmer.",
    "liste": "Les voici, en commençant par les plus prioritaires. La liste complète est dans votre rapport.",
    "liste_un": "Le voici. Le détail est dans votre rapport.",
    "refus": "J'ai ensuite refusé les cookies, puis rechargé la page. Malgré ce refus, des cookies de suivi "
             "sont déposés à nouveau.",
    "refus_zero": "J'ai ensuite refusé les cookies, puis rechargé la page. Aucun cookie de suivi reconnu n'est "
                  "réapparu.",
    "pourquoi": "Pourquoi c'est un risque : le suivi commence dès l'arrivée du visiteur, alors que son accord doit "
                "être demandé avant.",
    "pourquoi_refus": "Pourquoi c'est un risque : le visiteur a refusé, et des cookies de suivi sont pourtant déposés.",
    "changer": "Ce qui doit changer : le suivi doit attendre que le visiteur ait accepté. Sans accord, aucun suivi "
               "ne doit commencer.",
    "suite": "Je peux prendre ces corrections en charge, puis vérifier qu'elles fonctionnent. Il vous suffit de "
             "répondre au message qui accompagne votre rapport.",
    "suite_zero": "Une nouvelle application ou un nouveau thème peut changer ce résultat. Refaire le point après "
                  "chaque changement reste utile.",
    "portee": "Ce diagnostic est technique et ne constitue pas un avis juridique. Ses limites sont écrites dans "
              "votre rapport.",
}

# Phrase dite à la place d'une autre tant que celle-ci n'est pas enregistrée.
REMPLACANTES = {"verifie_prospect": "verifie_partiel"}

# Phrase PD1 du scanner (V3.1d), reprise mot pour mot par le rapport et la vidéo.
LIMITE_VISITE = (
    "Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier vide, sans rien ajouter au "
    "panier ni passer commande. Les traceurs qui ne se déclenchent qu'au paiement, après un ajout au panier, dans le "
    "compte client ou sur d'autres pages ne sont pas couverts.")

# La même, après un ajout au panier réussi (AD4, V3.1f).
LIMITE_VISITE_AJOUT = (
    "Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier, après y avoir ajouté un "
    "article, sans passer commande. Les traceurs qui ne se déclenchent qu'au paiement, dans le compte client ou sur "
    "d'autres pages ne sont pas couverts.")

COCHE = '<svg class="ic lagon coche" viewBox="0 0 24 24"><path d="M4 12.5l5.5 5.5L20 7"/></svg>'
TIRET = '<svg class="ic" viewBox="0 0 24 24"><path d="M5 12h14"/></svg>'


def _typographie(texte):
    """Apostrophes courbes et espaces insécables devant la ponctuation double."""
    texte = texte.replace("&#x27;", "’").replace("'", "’")
    for signe in ":;?!":
        texte = texte.replace(f" {signe}", f"\u00a0{signe}")
    return texte


def _a(instant, contenu, classe=""):
    """Élément qui apparaît `instant` secondes après le début du plan."""
    return f'<div class="a {classe}" data-a="{instant}">{contenu}</div>'


def _frise(titre, etapes, debut):
    pas = "".join(f'<span class="{classe}">{texte}</span>' for texte, classe in etapes)
    return _a(debut, f'<p class="mono">{titre}</p><div class="frise">{pas}</div>', "ligne")


def _duree(phrase):
    """Temps de lecture du sous-titre, quand il n'y a pas de voix."""
    return round(max(5.0, len(phrase) / 16 + 1.5), 1)


def _accorder(n, singulier, pluriel):
    return singulier if n == 1 else pluriel


def _compte(n, singulier, pluriel):
    return f"{n} {_accorder(n, singulier, pluriel)}"


def _en_plus(d):
    """Ligne des points qui ne sont pas comptés comme outils de suivi, ou rien."""
    points = [_compte(d[cle], un, plusieurs) for cle, un, plusieurs in (
        ("autres_a_corriger", "autre point à corriger", "autres points à corriger"),
        ("a_confirmer", "point à confirmer", "points à confirmer"),
        ("a_identifier", "service à identifier", "services à identifier")) if d[cle]]
    return _a(2.2, "À part : " + ", ".join(points), "sous") if points else ""


def _encore_actifs(apres):
    """Ce qui reste contacté après le refus sans déposer de cookie reconnu, ou rien : jamais tu, jamais coché."""
    autre = "autre " if apres["reviennent"] else ""
    autres = "autres " if apres["reviennent"] else ""
    lignes = []
    if n := apres["contactes"]:
        lignes.append(_compte(n, f"{autre}outil est encore contacté, sans cookie",
                              f"{autres}outils sont encore contactés, sans cookie"))
    if n := apres["services"]:
        lignes.append(_compte(n, "service à identifier reste actif", "services à identifier restent actifs"))
    return _a(4.4, "<br>".join(lignes), "sous") if lignes else ""


def _verifications(d):
    """Les trois cartes de « Ce que j'ai vérifié »."""
    cartes = ""
    for rang, (cle, texte) in enumerate(VERIFICATIONS):
        etat = d["verifications"][cle]
        if etat == "non_fait":
            mention = f"{TIRET}Non vérifié"
        elif etat == "partiel":
            mention = f"{TIRET}Vérifié en partie"
        elif cle == "avant":
            mention = f"{COCHE}Vérifié sur " + _compte(d["pages"]["visitees"], "page", "pages")
        else:
            mention = f"{COCHE}Vérifié"
        cartes += _a(0.8 + rang * 1.6, f'<h3>{texte}</h3><p class="etat">{mention}</p>',
                     "carte absente" if etat == "non_fait" else "carte")
    return f'<div class="cartes">{cartes}</div>'


def _limites(d):
    if d["pages"] is None:
        return "Limites : le code du thème ne montre pas ce qui est installé ailleurs dans Shopify."
    absentes = d["pages"]["non_visitees"]
    limite = LIMITE_VISITE_AJOUT if d["pages"].get("ajout") else LIMITE_VISITE
    if not absentes:
        return limite
    debut = "Page non visitée" if len(absentes) == 1 else "Pages non visitées"
    return f"{limite}<br>{debut} cette fois : {escape(', '.join(absentes))}."


def _cle_verifie(faits):
    """La phrase qui correspond à ce qui a été vérifié."""
    if all(etat == "fait" for etat in faits.values()):
        return "verifie"
    if faits == {"theme": "non_fait", "avant": "fait", "refus": "fait"}:
        return "verifie_prospect"  # boutique visitée en entier, sans accès au thème
    return "verifie_partiel"


def remplacer(plan):
    """Donne au plan sa phrase remplaçante ; le sous-titre suit toujours la voix."""
    plan["cle"] = REMPLACANTES[plan["cle"]]
    plan["dit"] = _typographie(PHRASES[plan["cle"]])


def plans(d):
    """Liste ordonnée de plans : {cle, dit, html, duree, lecture} ; `d` a passé donnees.verifier."""
    faits = d["verifications"]
    if faits["theme"] == "non_fait" and faits["avant"] == "non_fait":
        raise DonneesInvalides("aucune vérification n'a abouti : pas de vidéo")
    avant, apres, theme_seul = d["avant"], d["apres_refus"], faits["avant"] != "fait"
    reviennent = apres["reviennent"] if apres else []
    en_plus = _en_plus(d)
    sortie = []

    def plan(cle, html, lecture=0):
        sortie.append({"cle": cle, "dit": _typographie(PHRASES[cle]), "html": _typographie(html),
                       "duree": max(_duree(PHRASES[cle]), lecture), "lecture": lecture})

    plan("ouverture",
         _a(0.2, "[ DIAGNOSTIC COOKIES ET TRACEURS ]", "mono")
         + _a(0.5, f'<h1>{escape(d["boutique"])}</h1>')
         + _a(1.0, f'<p class="sous">Analyse du {escape(d["date"])}</p>'))
    plan(_cle_verifie(faits),
         _a(0.2, "<h2>Ce que j'ai vérifié</h2>") + _verifications(d))

    if avant:
        n = len(avant)
        verbe = _accorder(n, "prévu", "prévus") if theme_seul else _accorder(n, "se déclenche", "se déclenchent")
        plan("nombre_theme" if theme_seul else "nombre",
             _a(0.2, "[ AVANT L'ACCORD DU VISITEUR ]", "mono")
             + f'<div class="compte">{_a(0.5, str(n), "chiffre")}'
             + _a(1.0, f'<h2>{_accorder(n, "outil", "outils")} de suivi<br>{verbe}</h2>') + "</div>" + en_plus)
        lignes = "".join(
            _a(0.8 + rang * 1.2, f'<h3>{escape(o["nom"])}</h3><p>{escape(o["description"])}</p>', "outil")
            for rang, o in enumerate(avant[:VISIBLES]))
        if n > VISIBLES:
            lignes += _a(0.8 + VISIBLES * 1.2, f"et {_compte(n - VISIBLES, 'autre', 'autres')} dans votre rapport", "reste")
        plan("liste" if n > 1 else "liste_un",
             f'<div class="feuille">{_a(0.3, "[ DÉTECTION ]", "mono")}{lignes}</div>')
    elif d["a_confirmer"] and d["bandeau_a_confirmer"]:
        plan("nombre_confirmer",
             _a(0.2, "[ À CONFIRMER ]", "mono") + _a(0.5, "<h2>Probablement bloqué<br>par votre bandeau</h2>") + en_plus)
    else:
        plan("nombre_zero_theme" if theme_seul else "nombre_zero",
             _a(0.2, "[ AVANT L'ACCORD DU VISITEUR ]", "mono")
             + f'<div class="compte">{"" if en_plus else _a(0.5, COCHE, "grande")}'
             + _a(0.9, f'<h2>Aucun outil de suivi<br>{"prévu" if theme_seul else "ne se déclenche"}</h2>') + "</div>"
             + en_plus)

    if reviennent:
        noms = "".join(f'<span class="pastille">{escape(nom)}</span>' for nom in reviennent[:VISIBLES])
        if len(reviennent) > VISIBLES:
            noms += f'<span class="suite">et {_compte(len(reviennent) - VISIBLES, "autre", "autres")}</span>'
        plan("refus",
             _a(0.2, "[ APRÈS UN REFUS ]", "mono") + _a(0.6, "<h2>Des cookies de suivi reviennent</h2>")
             + _a(3.6, noms, "pastilles") + _encore_actifs(apres))
    elif apres:
        actifs = _encore_actifs(apres)
        plan("refus_zero",
             _a(0.2, "[ APRÈS UN REFUS ]", "mono")
             + f'<div class="compte">{"" if actifs else _a(3.0, COCHE, "grande")}'
             + _a(3.2, "<h2>Aucun cookie de suivi<br>reconnu ne revient</h2>") + "</div>" + actifs)

    if avant or reviennent:
        if avant:
            aujourdhui = (("Le visiteur arrive", ""), ("Le suivi commence", "fort"), ("Il fait son choix", ""))
            attendue = (("Le visiteur arrive", ""), ("Il fait son choix", "fort"), ("Suivi, s'il accepte", ""))
        else:
            aujourdhui = (("Le visiteur arrive", ""), ("Il refuse", ""), ("Des cookies reviennent", "fort"))
            attendue = (("Le visiteur arrive", ""), ("Il refuse", ""), ("Aucun suivi", "fort"))
        plan("pourquoi" if avant else "pourquoi_refus",
             _a(0.2, "<h2>Pourquoi c'est un risque</h2>") + _frise("[ AUJOURD'HUI ]", aujourdhui, 0.9))
        plan("changer", _a(0.2, "<h2>Ce qui doit changer</h2>") + _frise("[ AUJOURD'HUI ]", aujourdhui, 0)
             + _frise("[ ATTENDU ]", attendue, 0.9))
    if avant or reviennent or d["autres_a_corriger"]:
        plan("suite",
             _a(0.2, "<h2>La prochaine étape</h2>")
             + _a(0.9, "<b>1</b> Vous répondez au message", "etape")
             + _a(2.3, "<b>2</b> Je corrige", "etape")
             + _a(3.7, "<b>3</b> Je vérifie que cela fonctionne", "etape"))
    else:
        plan("suite_zero", _a(0.2, "<h2>Et ensuite ?</h2>")
             + _a(0.9, '<p class="sous">Refaire le point après une nouvelle application ou un nouveau thème.</p>'))

    limites = _limites(d)
    plan("portee",
         _a(0.2, '<img class="logo" src="logo.svg" alt="Amer Web">')
         + _a(0.6, '<p class="sous">L\'analyse qui fait le point sur votre boutique</p>')
         + _a(1.4, limites, "limite"),
         lecture=round(1.4 + len(limites) / 18, 1))
    return sortie
