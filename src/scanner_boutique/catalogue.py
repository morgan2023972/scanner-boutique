"""Catalogues : hôtes et cookies de traceurs, hôtes et cookies de Shopify, CDN publics, CMP, marqueurs anti-robot.

Une clé d'hôte est un suffixe de domaine, en minuscules : `facebook.com` couvre `www.facebook.com`, jamais
`notfacebook.com` ni `facebook.com.evil.example`. Les sources de chaque traceur et de chaque CMP sont dans le
tableau « Sources du catalogue » du README ; ce qui n'a pas de source lue y est dit (limites connues).
"""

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
}
# préfixe de nom de cookie -> traceur (`_ga_<identifiant du flux>`)
TRACEURS_COOKIES_PREFIXES = {"_ga_": "Google Analytics"}

# Hôtes de Shopify : listés (hotes_contactes), jamais signalés.
HOTES_SHOPIFY = ("shopify.com", "shopifycloud.com", "shopifysvc.com", "shopifycdn.net", "shop.app", "myshopify.com")

# Cookies propres à Shopify : noms exacts, puis préfixes. Source : https://www.shopify.com/legal/cookies (lue le
# 23/12/2026, « Last updated: December 14, 2026 ») pour cart, cart_currency, localization et les familles `_shopify_*`
# et `_shop_app_*` ; `_tracking_consent` vient du critère SB5, que cette page ne cite pas. Un autre cookie Shopify
# tombe dans `cookies_autres` tant qu'il n'a pas de source.
COOKIES_SHOPIFY = frozenset({"cart", "cart_currency", "localization", "_tracking_consent"})
COOKIES_SHOPIFY_PREFIXES = ("_shopify_", "_shop_app_")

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


def cdn_pour_hote(hote):
    return _par_suffixe(hote, CDN_PUBLICS)


def est_hote_shopify(hote):
    return _par_suffixe(hote, dict.fromkeys(HOTES_SHOPIFY, True)) is True


def traceur_pour_cookie(nom):
    if nom in TRACEURS_COOKIES:
        return TRACEURS_COOKIES[nom]
    for prefixe, traceur in TRACEURS_COOKIES_PREFIXES.items():
        if nom.startswith(prefixe) and len(nom) > len(prefixe):
            return traceur
    return None


def est_cookie_shopify(nom):
    return nom in COOKIES_SHOPIFY or nom.startswith(COOKIES_SHOPIFY_PREFIXES)


def noms_traceurs():
    return set(TRACEURS_HOTES.values()) | set(TRACEURS_COOKIES.values()) | set(TRACEURS_COOKIES_PREFIXES.values())
