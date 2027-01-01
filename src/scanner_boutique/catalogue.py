"""Catalogues : hôtes et cookies de traceurs, hôtes et cookies de Shopify, CDN publics, CMP (hôtes, cookies de choix,
bandeaux et leurs boutons), libellés des boutons de refus et d'acceptation, marqueurs anti-robot.

Une clé d'hôte est un suffixe de domaine, en minuscules : `facebook.com` couvre `www.facebook.com`, jamais
`notfacebook.com` ni `facebook.com.evil.example`. Les sources de chaque traceur et de chaque CMP sont dans le
tableau « Sources du catalogue » du README ; ce qui n'a pas de source lue y est dit (limites connues).
"""
import unicodedata

# hôte (suffixe) -> traceur
TRACEURS_HOTES = {
    "connect.facebook.net": "Meta Pixel",
    "facebook.com": "Meta Pixel",
    "googletagmanager.com": "Google Tag Manager",
    "google-analytics.com": "Google Analytics",
    "googleadservices.com": "Google Ads",
    "doubleclick.net": "Google Ads",
    "analytics.tiktok.com": "TikTok Pixel",
    "bat.bing.com": "Microsoft Ads",
    "contentsquare.net": "Contentsquare",
    "contentsquare.com": "Contentsquare",
    "klaviyo.com": "Klaviyo",
    "clarity.ms": "Microsoft Clarity",
    "analytics.google.com": "Google Analytics",
    "pagead2.googlesyndication.com": "Google Ads",
    # Pinterest et Reddit : jamais le domaine entier, que contactent aussi un bouton de partage ou un message intégré.
    "s.pinimg.com": "Pinterest",
    "ct.pinterest.com": "Pinterest",
    "sc-static.net": "Snapchat Pixel",
    "tr.snapchat.com": "Snapchat Pixel",
    "redditstatic.com": "Reddit Pixel",
    "alb.reddit.com": "Reddit Pixel",
    "taboola.com": "Taboola Pixel",
    "criteo.com": "Criteo OneTag",
    "criteo.net": "Criteo OneTag",
    "hotjar.com": "Hotjar",
    "hotjar.io": "Hotjar",
}

# nom de cookie exact -> traceur
TRACEURS_COOKIES = {
    "_fbp": "Meta Pixel",
    "_ga": "Google Analytics",
    "_gcl_au": "Google Ads",
    "_ttp": "TikTok Pixel",
    "_uetvid": "Microsoft Ads",
    "_uetsid": "Microsoft Ads",
    "_clck": "Microsoft Clarity",
    "_clsk": "Microsoft Clarity",
    "_cs_c": "Contentsquare",
    "__kla_id": "Klaviyo",
    "FPID": "Google Analytics",
    "FPLC": "Google Analytics",
    "FPAU": "Google Ads",
    "FPGSID": "Google Ads",
    "FPGCLAW": "Google Ads",
    "_pin_unauth": "Pinterest",
    "_epik": "Pinterest",
    "_derived_epik": "Pinterest",
    "_pinterest_ct_ua": "Pinterest",
    "_scid": "Snapchat Pixel",
    "_scid_r": "Snapchat Pixel",
    "_sctr": "Snapchat Pixel",
    "_rdt_uuid": "Reddit Pixel",
    "t_gid": "Taboola Pixel",
    "trc_cookie_storage": "Taboola Pixel",
    "cto_bundle": "Criteo OneTag",
    # Mesure et publicité de Shopify : soumises au consentement, donc signalées comme celles d'un tiers.
    "_shopify_analytics": "Shopify (statistiques)",
    "_shop_app_analytics": "Shopify (statistiques)",
    "_shopify_marketing": "Shopify (marketing)",
}
# préfixe de nom de cookie -> traceur (`_ga_<identifiant du flux>`, `_hjSession_<identifiant du site>`)
TRACEURS_COOKIES_PREFIXES = {"_ga_": "Google Analytics", "_hjSessionUser_": "Hotjar", "_hjSession_": "Hotjar"}
# domaine (suffixe) -> noms de cookies trop courants pour être attribués ailleurs que sur ce domaine
TRACEURS_COOKIES_PAR_DOMAINE = {"doubleclick.net": {"IDE": "Google Ads", "test_cookie": "Google Ads"}}

# Hôtes de Shopify : listés (hotes_contactes), jamais signalés.
HOTES_SHOPIFY = ("shopify.com", "shopifycloud.com", "shopifysvc.com", "shopifycdn.net", "shopifycdn.com",
                 "forms.shopifyapps.com", "shop.app", "myshopify.com")

# Cookies propres à Shopify : noms exacts, puis préfixes. Source : https://www.shopify.com/legal/cookies (lue le
# 23/12/2026, « Last updated: December 14, 2026 ») pour cart, cart_currency, localization et les familles `_shopify_*`
# et `_shop_app_*` ; `_tracking_consent` vient du critère SB5, que cette page ne cite pas. Un autre cookie Shopify
# tombe dans `cookies_autres` tant qu'il n'a pas de source. Un nom de ces familles présent dans TRACEURS_COOKIES (mesure,
# marketing) est un traceur, pas un cookie neutre.
COOKIES_SHOPIFY = frozenset({"cart", "cart_currency", "localization", "_tracking_consent"})
COOKIES_SHOPIFY_PREFIXES = ("_shopify_", "_shop_app_")

# Cookies qui ouvrent une boutique protégée une fois le mot de passe accepté. Le code de Shopify CLI
# (packages/theme/src/cli/utilities/theme-environment/storefront-session.ts, lu le 27/12/2026) gère les deux noms.
COOKIES_ACCES = frozenset({"storefront_digest", "_shopify_essential"})

# Bibliothèques servies par un CDN public : listées pour information (l'adresse IP part quand même).
CDN_PUBLICS = {
    "code.jquery.com": "jQuery",
    "cdnjs.cloudflare.com": "cdnjs",
    "cdn.jsdelivr.net": "jsDelivr",
    "unpkg.com": "unpkg",
    "ajax.googleapis.com": "Google Hosted Libraries",
    "fonts.googleapis.com": "Google Fonts",
    "fonts.gstatic.com": "Google Fonts",
}

# Gestionnaires de consentement (CMP) : hôte (suffixe) -> nom.
CMP = {
    "cookielaw.org": "OneTrust",
    "onetrust.com": "OneTrust",
    "cookiebot.com": "Cookiebot",
    "privacy-center.org": "Didomi",
    "usercentrics.eu": "Usercentrics",
    "iubenda.com": "iubenda",
}

# Cookie où une CMP mémorise le choix du visiteur (nom exact) -> nom de la CMP.
CMP_COOKIES = {
    "OptanonConsent": "OneTrust",
    "OptanonAlertBoxClosed": "OneTrust",
    "CookieConsent": "Cookiebot",
    "_pandectes_gdpr": "Pandectes",
}

# Cookies de choix gardés par le protocole « refuser, effacer, recharger » : tous les autres sont effacés.
COOKIES_DE_CHOIX = frozenset({"_shopify_cmp", "_tracking_consent", *CMP_COOKIES})

# id du conteneur du bandeau -> type écrit dans scan.json.
BANDEAUX = {
    "onetrust-banner-sdk": "onetrust",
    "pandectes-banner": "pandectes",
    "CybotCookiebotDialog": "cookiebot",
    "shopify-pc__banner": "shopify_natif",
}

# id exact d'un bouton de bandeau : reconnu quelle que soit la langue de la boutique.
BOUTONS_REFUS = frozenset({"shopify-pc__banner__btn-decline"})
BOUTONS_ACCEPTATION = frozenset({"shopify-pc__banner__btn-accept"})

# Libellés comparés au texte ENTIER d'un bouton, une fois normalisé (normaliser_libelle).
LIBELLES_REFUS = frozenset({
    "refuser", "tout refuser", "refuser tout", "je refuse", "refuser les cookies", "refuser tous les cookies",
    "refuser tous", "refuser et continuer", "continuer sans accepter", "rejeter", "tout rejeter", "rejeter tout",
    "rejeter tous les cookies", "cookies nécessaires uniquement", "nécessaires uniquement",
    "uniquement les cookies nécessaires", "utiliser uniquement les cookies nécessaires",
    "reject", "reject all", "reject cookies", "reject all cookies", "decline", "decline all", "decline cookies",
    "deny", "deny all", "refuse", "refuse all", "continue without accepting",
    "necessary cookies only", "only necessary cookies", "use necessary cookies only",
})
LIBELLES_ACCEPTATION = frozenset({
    "accepter", "tout accepter", "accepter tout", "j'accepte", "accepter les cookies", "accepter tous les cookies",
    "accepter et fermer", "accepter et continuer", "tout autoriser", "autoriser tous les cookies",
    "accept", "accept all", "accept cookies", "accept all cookies", "i accept",
    "allow all", "allow cookies", "allow all cookies",
})

# Acceptation dont le texte suffit : il parle de « tout » ou des cookies. « Accepter » seul peut viser l'âge ou des conditions.
MOTS_ACCEPTATION_SURE = frozenset({"tout", "tous", "all", "cookies"})

# Ce qui rouvre les réglages des cookies : identifiants documentés (sources dans le README), ou texte entier, normalisé.
REGLAGES_IDS = frozenset({"ot-sdk-btn-floating"})  # le bouton est à l'intérieur
REGLAGES_ANCRES = frozenset({"#reopenBanner"})
LIBELLES_REGLAGES = frozenset({
    "cookies", "gérer mes cookies", "gérer les cookies", "gérer vos cookies", "gérer mes préférences de cookies",
    "gestion des cookies", "gestion de vos cookies", "module de gestion des cookies", "préférences de cookies",
    "préférences cookies", "préférences des cookies", "préférences en matière de cookies", "préférences relatives aux cookies",
    "mes préférences cookies", "mes préférences de cookies", "vos préférences de cookies", "paramètres des cookies",
    "paramètres de cookies", "paramètres cookies", "paramètres relatifs aux cookies", "paramétrer les cookies",
    "paramétrer mes cookies", "réglages des cookies", "réglages cookies", "personnaliser les cookies",
    "modifier mes préférences de cookies", "modifier vos préférences de cookies", "modifier mes choix de cookies",
    "modifier mon consentement", "modifier votre consentement", "gérer mon consentement", "gérer le consentement",
    "préférences de confidentialité", "paramètres de confidentialité",
    "cookie preferences", "cookies preferences", "cookie settings", "cookies settings", "manage cookies",
    "manage my cookies", "manage cookie preferences", "manage cookie settings", "change cookie preferences",
    "change cookie settings", "change your consent", "manage consent", "consent preferences", "privacy preferences",
    "privacy settings",
})

# Un titre de page qui contient l'un de ces textes (casse ignorée) est une page de défi anti-robot.
MARQUEURS_ANTIROBOT = ("just a moment", "attention required", "access denied", "verify you are human", "captcha")


def _par_suffixe(hote, table):
    hote = hote.lower()
    for suffixe, valeur in table.items():
        if hote == suffixe or hote.endswith("." + suffixe):
            return valeur
    return None


def traceur_pour_hote(hote):
    return _par_suffixe(hote, TRACEURS_HOTES)


def cmp_pour_hote(hote):
    return _par_suffixe(hote, CMP)


def cmp_pour_cookie(nom):
    return CMP_COOKIES.get(nom)


def normaliser_libelle(texte):
    """Casse, espaces, apostrophe typographique et signes en bout de texte (flèche, croix) ne comptent pas."""
    texte = " ".join(unicodedata.normalize("NFC", texte).replace("\u2019", "'").lower().split())
    debut, fin = 0, len(texte)
    while debut < fin and not texte[debut].isalnum():
        debut += 1
    while fin > debut and not texte[fin - 1].isalnum():
        fin -= 1
    return texte[debut:fin]


def est_libelle_refus(texte):
    return normaliser_libelle(texte) in LIBELLES_REFUS


def est_libelle_acceptation(texte):
    return normaliser_libelle(texte) in LIBELLES_ACCEPTATION


def est_bouton_refus(id_, texte):
    return id_ in BOUTONS_REFUS or est_libelle_refus(texte)


def est_bouton_acceptation(id_, texte):
    return id_ in BOUTONS_ACCEPTATION or est_libelle_acceptation(texte)


def est_acceptation_sure(id_, texte):
    """Vrai si ce bouton d'acceptation parle des cookies à lui seul, sans rien savoir de ce qui l'entoure."""
    return id_ in BOUTONS_ACCEPTATION or not MOTS_ACCEPTATION_SURE.isdisjoint(normaliser_libelle(texte).split())


def est_libelle_reglages(texte):
    return normaliser_libelle(texte) in LIBELLES_REGLAGES


def cdn_pour_hote(hote):
    return _par_suffixe(hote, CDN_PUBLICS)


def est_hote_shopify(hote):
    return _par_suffixe(hote, dict.fromkeys(HOTES_SHOPIFY, True)) is True


def traceur_pour_cookie(nom, domaine=""):
    """`domaine` : celui du cookie (avec ou sans point initial) ; il ne sert qu'aux noms trop courants."""
    if nom in TRACEURS_COOKIES:
        return TRACEURS_COOKIES[nom]
    if (connu := (_par_suffixe(domaine.lstrip("."), TRACEURS_COOKIES_PAR_DOMAINE) or {}).get(nom)):
        return connu
    for prefixe, traceur in TRACEURS_COOKIES_PREFIXES.items():
        if nom.startswith(prefixe) and len(nom) > len(prefixe):
            return traceur
    return None


def est_cookie_shopify(nom):
    if nom in TRACEURS_COOKIES:
        return False
    return nom in COOKIES_SHOPIFY or nom in COOKIES_ACCES or nom.startswith(COOKIES_SHOPIFY_PREFIXES)


def noms_traceurs():
    par_domaine = {nom for noms in TRACEURS_COOKIES_PAR_DOMAINE.values() for nom in noms.values()}
    return {*TRACEURS_HOTES.values(), *TRACEURS_COOKIES.values(), *TRACEURS_COOKIES_PREFIXES.values(), *par_domaine}
