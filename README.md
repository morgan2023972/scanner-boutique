# scanner-boutique

Outil séparé de l'analyseur de thème (`morgan2023972/analyseur-statique-theme-shopify`) : le scanner **visite** quatre
pages d'une boutique (accueil, collection, fiche produit, panier avec un article) dans Chromium piloté par Playwright et relève ce qui part vers des tiers : phase **avant consentement**,
**bandeau** (natif de Shopify compris), phase **après refus**, puis, dans un navigateur neuf, **après acceptation** et **après retrait** (le visiteur change d'avis). Sortie texte et JSON, écriture dans un dossier de
rapport commun avec l'analyseur, enregistrement et rejeu hors ligne d'une visite. L'inventaire des pixels Shopify arrive
en V3.2.

## Utilisation

```
scanner-boutique <url> [--json] [--pays P] [--date D] [--delai S] [--observation S]
                       [--observation-courte S] [--page-collection URL] [--page-produit URL]
                       [--sans-ajout] [--sans-acceptation] [--attente-bandeau S] [--rapport DOSSIER --client C --boutique B]
                       [--boutique-protegee] [--enregistrer FICHIER.har | --rejouer FICHIER.har]
```

Sans installation : `PYTHONPATH=src python -m scanner_boutique <url> ...` ; installé : `pip install .` puis
`scanner-boutique <url> ...` (Chromium : `python -m playwright install chromium`).

- Une seule visite, sans nouvelle tentative ni contournement : pas de faux agent utilisateur, pas de captcha. Les pages ne
  sont revues que si un bouton de refus a été cliqué.
- On attend `domcontentloaded`, jamais `load` (qui peut ne jamais arriver : flux ouverts). `--delai` (45 s par défaut)
  borne l'attente du document ; `--observation` (30 s par défaut) fixe l'observation qui suit sur l'accueil et la
  fiche produit ; `--observation-courte` (par défaut la moitié, soit 15 s) celle de la collection, de l'ajout au
  panier et du panier. Les tests les réduisent. Une visite avec refus dure environ 4 min ; avec
  « accepter » et « changer d'avis », 8 à 9 min (estimation).
- Les requêtes et les cookies sont captés au niveau du **contexte** du navigateur : iframes et bacs à sable des pixels
  Shopify compris. Un traceur est aussi nommé **par son nom de cookie**, même sans requête vers l'éditeur.
- Un hôte est « de la boutique » s'il est l'hôte saisi (sans `www.`), l'hôte final, ou l'un de leurs sous-domaines.
- `--pays` est enregistré tel quel (vide par défaut). `region_mesuree` est `Shopify.customerPrivacy.getRegion()`, vide si absent.
  Si la région mesurée n'est pas dans le pays déclaré (`MQ` pour `FR`), aucun clic n'a lieu et le code est 2 : le bandeau
  vu d'ailleurs ne dit rien. Avec `--pays FR`, le navigateur est en français (`fr-FR`), car une CMP choisit ses libellés
  d'après lui ; sinon il garde sa langue par défaut.
- Sortie texte par défaut (une ligne par trouvaille, les autres cookies de la boutique, puis un résumé) ; `--json` écrit
  `scan.json` sur la sortie standard. UTF-8, fins de ligne LF. La seule date est le champ `date` (`--date` pour les tests).

### Les quatre pages

Accueil, collection, fiche produit, panier : toujours dans cet ordre, dans le même onglet, chacune ouverte par son adresse. Les
seuls clics sont ceux du choix sur le bandeau (refuser, accepter, rouvrir les réglages) et celui de l'ajout au panier.

- La collection et la fiche sont les premiers liens `/collections/<nom>` et `/products/<nom>` du document, sur le domaine de la
  boutique (avec ou sans `www.`, préfixe de langue et `/collections/<nom>/products/<nom>` admis), sans leur partie « ?… ». La
  fiche est cherchée sur l'accueil, puis sur la collection. Sans lien de collection, `/collections/all` est essayée.
- `--page-collection` et `--page-produit` imposent une adresse complète. Invalide ou d'un autre domaine : code 2 avant toute visite.
- Page introuvable faute de lien (ou `/collections/all` en 404) : statut `sans_objet` et constat « aucune collection trouvée » ou
  « aucune fiche produit trouvée ». Ces deux constats ne donnent pas le code 1.
- L'accueil qui ne se charge pas (délai, erreur HTTP, défi anti-robot) arrête la visite : code 2. Une autre page dans ce cas ne
  l'arrête pas : elle est en `echec` avec sa raison, un constat le dit (« panier non visité : accès refusé par la boutique »), et les
  autres pages, le refus et le rechargement se font sans elle. Ce constat ne donne pas le code 1. Aucune nouvelle tentative.

### L'ajout au panier

À la fin de la fiche produit, un seul clic sur son bouton d'ajout, puis l'observation courte, puis le panier, rempli. Après le refus,
le panier a été vidé avec les cookies : l'ajout est refait une fois. Ce qui part au clic est relevé à l'étape `ajout`.

- Le bouton est celui d'envoi du premier formulaire visible qui mène à `/cart/add`, avec l'option déjà sélectionnée. Les boutons d'achat
  immédiat (Shop Pay, PayPal, « Acheter maintenant ») ne sont jamais cliqués, le paiement n'est jamais ouvert : si le clic y mène, la
  page est quittée aussitôt et l'ajout est en `echec`.
- L'ajout est `fait` seulement si la boutique répond sans erreur à la demande d'ajout. Sinon le panier est vu vide, et le constat
  `ajout_non_fait` donne la raison, sans code 1 ni 2, sans nouvel essai. `sans_objet` : « produit épuisé ou option à choisir », « aucun
  bouton d'ajout reconnu », pas de fiche produit. `echec` : « bouton recouvert », ajout refusé ou sans réponse.
- Un bandeau qui recouvre le bouton n'est pas fermé et le clic n'est pas forcé ; l'ajout est quand même tenté après le refus.
- `--sans-ajout` : aucun clic d'ajout, panier vide, comme avant la V3.1f. Au rejeu, c'est la visite enregistrée qui en décide : une
  visite d'avant la V3.1f se rejoue sans ajout.

### Le bandeau

Le bandeau est cherché sur l'accueil, puis sur chaque page suivante tant qu'aucun n'a été vu : après l'observation, puis
pendant `--attente-bandeau` (5 s par défaut), dans tous les cadres et les
racines fantômes ouvertes. C'est soit un conteneur de CMP connu (id exact) dont un contenu est visible, soit un bouton
visible dont le texte **entier** est un libellé de refus ou d'acceptation des listes fermées de `catalogue.py` (casse,
espaces et flèche finale ignorés) : le `type` est alors `inconnu`. Les boutons du bandeau natif de Shopify sont reconnus à
leur id, quelle que soit la langue de la boutique. Le mot « banner » ou « cookie » ne suffit jamais. Un
refus présent mais caché ne compte pas comme un refus au premier niveau.

### Après le refus : refuser, effacer, recharger

Le refus vient après les quatre pages. Si un refus est visible, la page du bandeau est rouverte, le temps de cliquer (sauf si
c'est le panier, encore affiché) : rien de ce qui s'y passe n'est relevé. Puis : clic, effacement de tous les cookies sauf ceux du choix (`_shopify_cmp`, `_tracking_consent`,
`OptanonConsent`, `OptanonAlertBoxClosed`, `CookieConsent`, `_pandectes_gdpr`), et les quatre pages sont
revues dans le même ordre, avec les mêmes durées. Un cookie de traceur **reposé** est une trouvaille de la phase `apres_refus` (code 1). Les hôtes
encore contactés sont listés pour information, sans code 1. Si le bandeau revient avec son refus, sur n'importe quelle page, la boutique a oublié
le choix (cookie d'une CMP inconnue, effacé avec le reste) : la phase est `impossible`, code 2, jamais une accusation.

### Accepter, puis changer d'avis

Une fois le refus fini, et si un bandeau a été vu, la visite reprend dans un navigateur neuf : ni cookie, ni stockage, ni cache des
phases d'avant (seul l'accès à une boutique protégée est gardé). Rien n'y est ajouté au panier.

1. **Accepter** : la page du bandeau est ouverte, un clic sur son bouton d'acceptation, puis les quatre pages sont revues. La phase
   `apres_acceptation` est un inventaire des outils que le bandeau retenait : elle ne donne jamais le code 1.
2. **Changer d'avis** : sur l'accueil, un clic sur ce qui rouvre les réglages des cookies, puis un clic sur le refus. Les cookies de
   traceurs encore présents sont notés dans `cookies_restants`, pour information. Tous les cookies sont ensuite effacés sauf ceux du
   choix, et les quatre pages sont revues : un cookie de traceur reposé est une trouvaille de `apres_retrait` (code 1).

- Le scanner n'utilise que ce qu'un visiteur voit, jamais une fonction cachée de la boutique. Le lien est reconnu à un identifiant
  documenté (OneTrust, Pandectes) ou à son texte entier (« Gérer mes cookies », « Cookie preferences »… : `LIBELLES_REGLAGES` de
  `catalogue.py`). Un lien qui mène à une autre page, comme une politique de cookies, ne compte pas.
- Un bouton « Accepter » seul, sans bandeau connu ni refus affiché, n'est pas cliqué : il peut porter sur l'âge ou sur des conditions.
  « Tout accepter » ou « Accepter les cookies » suffisent.
- Une phase qui n'a pas pu être faite est `impossible` avec sa raison, sans code 1 ni 2, et les phases d'avant sont gardées : aucun
  bandeau, bouton d'acceptation non reconnu, clic en échec, choix non conservé, « refus global absent des réglages » (aucune case n'est
  décochée). Si rien ne permet de changer d'avis, le constat `aucun_moyen_changer_avis` le dit, « à vérifier », sans code 1.
  Sans acceptation, le retrait est impossible pour la même raison.
- `--sans-acceptation` : la visite s'arrête après le refus, comme avant la V3.1g. Au rejeu, c'est la visite enregistrée qui en décide ;
  un enregistrement interrompu pendant l'un de ces scénarios donne le code 2.

### Sa boutique de développement, protégée par mot de passe

Shopify impose un mot de passe aux boutiques de développement. `--boutique-protegee` permet de visiter **la sienne**.
**Règle : ne jamais demander son mot de passe à un client.** Une boutique cliente se visite en ligne, sans cette option ;
tant qu'elle est protégée, on analyse son thème et la visite attend la mise en ligne.

L'hôte et le mot de passe viennent de deux variables d'environnement, jamais d'un argument. Dans PowerShell, `Read-Host`
demande le mot de passe sans le laisser dans l'historique des commandes (il s'affiche pendant la saisie) :

```powershell
$env:SCANNER_BOUTIQUE_DEV = "ma-boutique-dev.myshopify.com"
$env:SCANNER_MOT_DE_PASSE = Read-Host "Mot de passe de ma boutique de développement"
scanner-boutique https://ma-boutique-dev.myshopify.com/ --boutique-protegee --pays FR
Remove-Item Env:SCANNER_MOT_DE_PASSE
```

- L'adresse saisie doit avoir **exactement** l'hôte de `SCANNER_BOUTIQUE_DEV` ; sinon code 2, sans navigateur. Sans l'option, les
  variables ne font rien. Si la boutique n'est pas protégée, l'option ne change rien.
- La page de mot de passe est remplie une seule fois, dans un contexte de navigateur à part, jamais enregistré. La visite
  part ensuite d'un contexte neuf qui ne reçoit que le cookie d'accès (`_shopify_essential`, `storefront_digest`). Ce cookie
  survit à l'effacement après refus et ne compte pas comme reposé.
- Le mot de passe n'est écrit ni dans le HAR, ni dans `scan.json`, ni dans les messages. La valeur du cookie d'accès, qui ouvre
  la boutique, est masquée dans le HAR ; il se rejoue sans mot de passe.
- `"acces"` vaut `mot_de_passe` dans `scan.json`, et une ligne `[acces]` le dit en sortie texte : cette boutique n'est pas en ligne.
- Mot de passe absent, faux, formulaire introuvable, trop d'essais ou accès perdu : code 2, avec un message pour chaque cas.

### Enregistrer et rejouer

`--enregistrer visite.har` écrit la visite complète (les quatre scénarios) dans un seul fichier, sans
jamais écraser un fichier.
`--rejouer visite.har` la rejoue **hors ligne**, sans adresse à donner (elle est dans le fichier) : chaque requête reçoit la
réponse enregistrée, une requête absente du fichier est abandonnée, et Chromium est lancé sans résolution de nom ni
proxy. Donner au rejeu le même `--pays` qu'à l'enregistrement. Un rejeu dure aussi longtemps que la visite.

Deux rejeux donnent le même `scan.json` à l'octet (avec `--date`), aux limites près dites dans « Limites connues ».
**Au rejeu seulement**, ce qui varie d'une visite à l'autre est fixé ; en direct, tout reste naturel :

- chaque page reçoit les réponses enregistrées pour elle, à défaut celles d'une page précédente, jamais d'une page suivante ;
- le hasard (`Math.random`, `crypto`) donne toujours les mêmes tirages ;
- les réponses sont servies une par une, dans l'ordre des demandes ;
- l'heure de chaque page part de celle de son ouverture à l'enregistrement et avance à la seconde près : le temps passé d'une page
  à l'autre reste celui de l'enregistrement (une fenêtre peut s'ouvrir d'après lui) ;
- une réponse dont le corps n'a pas pu être enregistré (page qui se recharge seule, préchargement tiré du cache) reprend celui
  reçu une autre fois à la même adresse ; une réponse revalidée (« non modifié ») reprend de même ses en-têtes manquants, dont
  son type ; un préchargement jamais reçu reste en attente au lieu d'échouer ;
- une page n'est quittée qu'après 1,5 s sans demande, au plus le double de sa durée d'observation ;
- une adresse qui porte une heure ou un tirage après le « ? » reçoit la réponse enregistrée pour le même chemin ;
- un en-tête de réponse répété, noté sur plusieurs lignes, est servi en une seule valeur : Chromium refuserait toute la réponse.

Les adresses des pages sont dans le fichier : `--page-collection` et `--page-produit` ne vont pas avec `--rejouer`. Une visite de
la V3.1, qui n'a que l'accueil, se rejoue encore, mais les autres pages sont en `echec` et le code est 2 (« visite incomplète »). De
même, une visite enregistrée qui s'est arrêtée avant le refus donne le code 2 : elle est à réenregistrer.

Le fichier est **allégé**, car GitHub refuse plus de 100 Mo (au-delà de 90 Mo, un avertissement s'affiche) :

- un corps de plus de 1 Ko qui revient (un script commun aux quatre pages) n'est écrit qu'une fois ;
- le contenu des images, polices, vidéos et sons de plus de 1 Ko n'est pas gardé, SVG excepté. Au rejeu, chacun reçoit un petit
  fichier valide ; une image devient un PNG uni aux dimensions d'origine, pour que la mise en page ne bouge pas.

`--diagnostic-rejeu` ajoute sur la sortie d'erreur les compteurs du rejeu (requêtes servies, servies par le même chemin,
absentes…), au total puis page par page (`par_page` : par type de requête, ce qui a été demandé, ce qui a manqué, ce que
l'enregistrement contient et que le rejeu n'a jamais demandé), sans adresse ni contenu : ils se partagent sans montrer la
visite.

Pendant l'enregistrement, le fichier s'appelle `visite.har.partiel` ; il prend son nom une fois complet et masqué. Un fichier
`.partiel` qui reste vient d'un arrêt brutal : **il n'est pas masqué, le supprimer.** Les dates d'expiration des cookies
sont décalées, pour qu'une vieille visite se rejoue comme au premier jour. Fichier absent, illisible ou qui n'est pas un
HAR : code 2, sans navigateur. **Un HAR contient les cookies et
le contenu de la visite : le garder dans un endroit privé.**

### Codes de sortie

| Code | Sens |
|---|---|
| 0 | rien à signaler |
| 1 | au moins une trouvaille de catégorie `tiers` avant consentement, après refus ou après retrait, ou un constat (hors page sans objet ou non visitée) |
| 2 | analyse impossible ou incomplète ; il prime sur 1 : URL invalide, boutique injoignable, délai dépassé, accès refusé par la boutique (401, 403, 429 ou page de défi anti-robot, sans nouvelle tentative), boutique protégée (`/password`) ou mot de passe inutilisable, rapport ou HAR inutilisable, page imposée d'un autre domaine, région mesurée hors du pays déclaré, visite enregistrée incomplète, clic de refus ou rechargement en échec, bandeau absent à la réouverture, choix non conservé. Dans les six derniers cas, les trouvailles d'avant consentement restent affichées |

### scan.json (V3.1d)

```json
{
  "url": "https://exemple.fr/", "pays": "FR", "date": "2026-12-22T10:00:00", "acces": "public",
  "plateforme": "shopify",
  "region_mesuree": "FRIDF",
  "pages_visitees": [
    {"role": "accueil", "adresse": "https://exemple.fr/", "statut": "fait"},
    {"role": "collection", "adresse": "https://exemple.fr/collections/soins", "statut": "fait"},
    {"role": "produit", "adresse": null, "statut": "sans_objet"},
    {"role": "ajout", "adresse": null, "statut": "sans_objet", "raison": "aucune fiche produit"},
    {"role": "panier", "adresse": "https://exemple.fr/cart", "statut": "fait",
     "rempli": {"avant_consentement": false, "apres_refus": false}}
  ],
  "bandeau": {"statut": "fait", "detecte": true, "type": "onetrust", "refus_premier_niveau": true,
              "demande_par_shopify": true, "page": "accueil"},
  "constats": [{"code": "aucun_produit", "texte": "aucune fiche produit trouvée"}],
  "phases": {
    "avant_consentement": {
      "statut": "fait",
      "trouvailles": [
        {"type": "cookie", "nom": "_fbp", "domaine": ".exemple.fr", "traceur": "Meta Pixel", "categorie": "tiers",
         "pages": ["accueil"]},
        {"type": "requete", "hote": "connect.facebook.net", "url": "https://connect.facebook.net/fr_FR/fbevents.js",
         "traceur": "Meta Pixel", "categorie": "tiers", "pages": ["accueil", "collection"]}
      ],
      "hotes_contactes": ["cdn.shopify.com", "connect.facebook.net", "exemple.fr"],
      "cookies_shopify": [{"nom": "cart", "domaine": ".exemple.fr"}],
      "cookies_autres": [{"nom": "theme_pref", "domaine": ".exemple.fr"}]
    },
    "apres_refus": {
      "statut": "fait",
      "trouvailles": [
        {"type": "cookie", "nom": "_fbp", "domaine": ".exemple.fr", "traceur": "Meta Pixel", "categorie": "tiers",
         "pages": ["panier"]}
      ],
      "hotes_contactes": ["cdn.shopify.com", "connect.facebook.net", "exemple.fr"],
      "cookies_shopify": [], "cookies_autres": []
    }
  },
  "pixels": {"statut": "sans_objet", "raison": "prévu en V3.2", "liste": []},
  "resume": {
    "avant_consentement": {"traceurs_reconnus": 1, "tiers_a_identifier": 0},
    "apres_refus": {"traceurs_reconnus": 1, "tiers_a_identifier": 0},
    "par_page": {
      "accueil": {"avant_consentement": {"traceurs_reconnus": 1, "tiers_a_identifier": 0},
                  "apres_refus": {"traceurs_reconnus": 0, "tiers_a_identifier": 0}},
      "collection": {"avant_consentement": {"traceurs_reconnus": 1, "tiers_a_identifier": 0},
                     "apres_refus": {"traceurs_reconnus": 0, "tiers_a_identifier": 0}},
      "produit": {"avant_consentement": null, "apres_refus": null},
      "ajout": {"avant_consentement": null, "apres_refus": null},
      "panier": {"avant_consentement": {"traceurs_reconnus": 0, "tiers_a_identifier": 0},
                 "apres_refus": {"traceurs_reconnus": 1, "tiers_a_identifier": 0}}
    }
  },
  "erreurs": [],
  "code_sortie": 1
}
```

- `pages_visitees` : une entrée par page, dans l'ordre de la visite ; `statut` vaut `fait`, `sans_objet` ou `echec`, avec une `raison` en
  cas d'échec. La liste est vide si l'accueil lui-même n'a pas pu être observé. `bandeau.page` dit où le bandeau a été vu.
  Avec l'ajout au panier, une étape `ajout` suit la fiche (même adresse), et le panier porte `"rempli"` : un article y avait-il été mis, pour
  chaque phase (`null` si la phase n'a pas eu lieu).
- `pages` d'une trouvaille, dans l'ordre de la visite : pour une requête, toutes les pages où l'hôte a été contacté ; pour un cookie, la
  page où il est apparu (il reste ensuite présent sur les suivantes).
- `categorie` : `tiers` (code 1), `cmp` (gestionnaire de consentement connu) ou `bibliotheque_cdn` (bibliothèque sur un
  CDN public : listée pour information). Un hôte absent du catalogue est un `tiers` nommé « tiers non identifié ».
- Une trouvaille par hôte (`url` : la plus petite URL de cet hôte, sans chaîne de requête). Tri par (type, hôte ou nom,
  domaine) ; `hotes_contactes` triés. Les cookies propres à Shopify vont dans `cookies_shopify`, sans code 1,
  sauf ceux de mesure et de publicité (`_shopify_analytics`, `_shop_app_analytics`, `_shopify_marketing`), qui sont des `tiers`
  nommés « Shopify (statistiques) » et « Shopify (marketing) », code 1 ; un cookie
  inconnu sur le domaine de la boutique va dans `cookies_autres` (affiché en sortie texte, sans code 1) ; un cookie
  inconnu sur un domaine tiers est un `tiers` « tiers non identifié ».
- `acces` : `public`, `mot_de_passe` (voir plus haut), ou `null` si la boutique n'a pas pu être visitée.
- `bandeau.type` : `shopify_natif`, `onetrust`, `pandectes`, `cookiebot` ou `inconnu` ; `demande_par_shopify` est la réponse de
  `Shopify.customerPrivacy.shouldShowBanner()`, `null` si elle n'est pas disponible.
- `apres_acceptation` et `apres_retrait` suivent dans `phases` si la visite comprend ces scénarios, avec la même forme, plus : `clics`
  (nombre de clics pour faire ce choix), `pages_non_vues` (`role` et `raison` d'une page en échec dans ce scénario seulement ;
  `pages_visitees` n'en change pas) et, pour le retrait, `cookies_restants` (`nom`, `domaine`, `traceur`). `resume` et `par_page` gagnent
  les deux mêmes clés.
- `constats` : `aucune_collection`, `aucun_produit`, `page_non_visitee`, `ajout_non_fait` et `aucun_moyen_changer_avis` (sans code 1), `refus_absent_premier_niveau` (bandeau sans refus visible, à vérifier) et `aucun_bandeau_pays` (Shopify ne
  demande pas de bandeau, aucun n'est affiché, et des tiers se chargent), chacun `{"code": ..., "texte": ...}`.
- `resume` : `traceurs_reconnus` compte les traceurs distincts nommés par le catalogue (Meta Pixel vu par un cookie et une
  requête = 1) ; `tiers_a_identifier` compte les trouvailles sans nom. `par_page` donne le même compte page par page. Une phase
  non mesurée vaut `null`, jamais 0. Un cookie de choix est une trouvaille `cmp` ; le résumé texte compte des CMP distinctes.
- `apres_refus` et `bandeau` valent `{"statut": "impossible", "raison": ...}` quand ils n'ont pas pu être mesurés (aucun bandeau, pas de
  refus visible, région, échec).
- Analyse impossible : `avant_consentement.statut` vaut `echec`, aucune trouvaille n'est inventée, `erreurs` porte le
  message, `plateforme` et `region_mesuree` sont vides, code 2. Sans `--json`, le message va seulement sur la sortie
  d'erreur (`erreur : <message>`).

### Rapport partagé avec l'analyseur (`--rapport`)

`--rapport <dossier> --client X --boutique Y` écrit `scan.json` et ajoute une source `dynamique` à `rapport.json`
(format `rapport-v1`, règles de `tests/fixtures/contrat-rapport-v1/CONTRAT.md`, copie à l'identique des fixtures de
l'analyseur, empreintes SHA-256 vérifiées par les tests).

- Dossier neuf (absent ou vide) : `--client` et `--boutique` sont obligatoires ; `rapport.json` et `scan.json` sont créés.
- Dossier déjà créé par l'analyseur (source `statique`) : la source est **ajoutée** ; la source statique et `analyse.json`
  gardent leurs octets. `--client` et `--boutique` sont facultatifs, mais refusés s'ils diffèrent du rapport.
- Code 2 et **rien n'est écrit** si `rapport.json` est illisible, d'un autre format ou contraire au contrat, s'il contient
  déjà une source `dynamique`, si `scan.json` existe déjà, ou si le scan échoue (code 2 : ni `scan.json` ni source).
  Le dossier est contrôlé avant l'ouverture du navigateur.

## Vidéo du rapport client

```
scanner-boutique video <donnees.json> <sortie.mp4> [--voix DOSSIER]
scanner-boutique video <donnees.json> --images DOSSIER
```

Fabrique une vidéo MP4 (H.264, 1920×1080, 25 images par seconde) qui résume le rapport d'un client, en une minute à une minute
trente. L'interface des rapports de l'analyseur prépare les données et lance cette commande ; le format est `video-v1`
(`tests/fixtures/contrat-video-v1/CONTRAT.md`, copié à l'identique dans les deux dépôts).

- Installation : `pip install ".[video]"` ajoute `imageio-ffmpeg`, qui contient ffmpeg. Le scan n'en a pas besoin.
- Tout se passe sur l'ordinateur : Chromium dessine `video/page.html` réseau coupé, se ferme, puis ffmpeg assemble les images.
- Les phrases dites sont fixes (`PHRASES` de `video/scenario.py`) ; ce qui est propre au client est seulement affiché. La voix
  s'enregistre donc une seule fois : un fichier `<clé>.wav` par phrase (48 kHz, mono, 16 bits). **Elle n'est pas dans ce
  dépôt** : c'est une donnée personnelle. Sans `--voix`, ou s'il manque une phrase (elle est nommée), la vidéo n'a que
  ses sous-titres.
- Si seul le thème n'a pas été analysé (un prospect), la vidéo dit la phrase `verifie_prospect`. Tant qu'elle n'est pas
  enregistrée, la phrase générale `verifie_partiel` la remplace, et c'est signalé.
- La vidéo ne dit jamais plus que le rapport : une vérification non faite est montrée « Non vérifié », une page non
  visitée est nommée, et la coche n'apparaît que s'il ne reste rien à signaler.
- Codes : 0 vidéo écrite ; 2 vidéo impossible (données illisibles, aucune vérification aboutie, ffmpeg ou Chromium absent,
  interruption). Le fichier n'est remplacé qu'à la fin : une vidéo précédente reste intacte.
- `--images` écrit une image de contrôle par plan, sans ffmpeg.

## Tests hors ligne : les boutiques factices

Aucun test n'accède au réseau. Chaque boutique de `tests/fixtures/boutiques/<nom>/` a un `routes.json` ; le Routeur de
`tests/produit/boutiques.py` intercepte `context.route("**/*")` (pages, iframes, bacs à sable `web-pixel-sandbox`). Une
requête hors `routes.json` est abandonnée, notée, et fait échouer `lancer()`. Playwright n'intercepte pas la requête qui
suit un 3xx servi par une route : une boutique factice redirige donc côté client (`/password`), le Routeur refuse tout
3xx et note toute requête née d'une redirection. Les redirections sont donc éprouvées par des HAR écrits à la main
(`tests/produit/hars.py`), rejoués sous la garde de la boutique vide `rejeu-garde`. Les tests qui ouvrent Chromium portent le marqueur `navigateur`.

## Sources du catalogue

Pages officielles de l'éditeur lues le 23/12/2026 avec `scripts/lire_page.py`, sauf celles de la V3.1e (voir sous le tableau) ;
« date » est celle que la page affiche. Le catalogue est dans `src/scanner_boutique/catalogue.py`.

| Traceur ou CMP | Source officielle | Date de la page | Confirmé par la page |
|---|---|---|---|
| Meta Pixel | https://developers.facebook.com/documentation/ads-commerce/conversions-api/parameters/fbp-and-fbc ; https://developers.facebook.com/documentation/meta-pixel/get-started | aucune | cookie `_fbp` ; `connect.facebook.net`, `www.facebook.com` |
| Google Analytics | https://support.google.com/analytics/answer/11397207?hl=en ; https://developers.google.com/tag-platform/security/guides/csp | CSP : 2026-12-08 | cookies `_ga`, `_ga_<id>` ; `*.google-analytics.com` ; V3.1e : cookies `FPID`, `FPLC` (page de la ligne Google Ads) |
| Google Ads | https://business.safety.google/adscookies ; https://developers.google.com/tag-platform/security/guides/csp | aucune ; 2026-12-08 | cookie `_gcl_au` ; `googleadservices.com`, `doubleclick.net` ; V3.1e : cookies `FPAU`, `FPGSID`, `FPGCLAW`, et `IDE`, `test_cookie` sur `doubleclick.net` ; `pagead2.googlesyndication.com` (seconde page) |
| Google Tag Manager | https://developers.google.com/tag-platform/security/guides/csp | 2026-12-08 | `www.googletagmanager.com` |
| TikTok Pixel | https://ads.tiktok.com/help/article/using-cookies-with-tiktok-pixel | juillet 2025 | cookie `_ttp` |
| Microsoft Ads | https://learn.microsoft.com/en-us/advertising/msa-help/hlp_ba_proc_uetv2addtag | 2026-12-22 | `bat.bing.com` |
| Microsoft Clarity | https://learn.microsoft.com/en-us/clarity/setup-and-installation/cookie-list ; https://learn.microsoft.com/en-us/clarity/setup-and-installation/clarity-csp | 2026-10-16 ; 2025-08-13 | cookies `_clck`, `_clsk` ; V3.1e : `*.clarity.ms` |
| Contentsquare | https://docs.contentsquare.com/en/web/cookies ; https://docs.contentsquare.com/en/web/content-security-policy | 2026-11-06 ; 2026-12-06 | cookie `_cs_c` ; `*.contentsquare.net`, `*.contentsquare.com` |
| Klaviyo | https://help.klaviyo.com/hc/en-us/articles/360034666712 ; https://developers.klaviyo.com/.well-known/skills/klaviyo-vercel-shop/references/csp.md | 2026-10-26 (cookies) | cookie `__kla_id` ; `static.klaviyo.com`, `a.klaviyo.com` |
| Pinterest | https://help.pinterest.com/en/business/article/install-the-base-code ; https://help.pinterest.com/en-gb/business/article/pinterest-tag-parameters-and-cookies | aucune ; aucune | `s.pinimg.com`, `ct.pinterest.com` ; cookies `_pin_unauth`, `_epik`, `_derived_epik`, `_pinterest_ct_ua` |
| Snapchat Pixel | https://developers.snap.com/marketing-api/Conversions-API/Parameters ; https://www.snap.com/privacy/cookie-information ; https://developers.snap.com/marketing-api/Ads-API/snap-pixel | aucune ; 2026-08-14 ; aucune | cookies `_scid`, `_sctr` ; `sc-static.net` |
| Reddit Pixel | https://business.reddithelp.com/s/article/manual-conversion-events-with-the-reddit-pixel ; https://business.reddithelp.com/s/article/cookies-and-the-reddit-pixel | non relues | `redditstatic.com` (première page, voir plus bas) |
| Taboola Pixel | https://developers.taboola.com/pixel/docs/add-the-base-pixel-manually ; https://policies.taboola.com/en/cookie-policy/ | non relue ; 2026-10-07 | cookies `t_gid`, `trc_cookie_storage` (seconde page) ; `cdn.taboola.com` (première page, voir plus bas) |
| Criteo OneTag | https://developers.criteo.com/retailer-integration/docs/onetag | aucune | `dynamic.criteo.com` |
| Hotjar | non publique (compte requis) | sans objet | rien : voir « sans confirmation » |
| Shopify (statistiques) | https://www.shopify.com/legal/cookies | 2026-12-14 | cookies `_shopify_analytics`, `_shop_app_analytics` (catégorie « analytics ») |
| Shopify (marketing) | https://www.shopify.com/legal/cookies | 2026-12-14 | cookie `_shopify_marketing` (catégorie « marketing ») |
| OneTrust | https://developer.onetrust.com/onetrust/docs/content-security-policy-cdn ; https://my.onetrust.com/articles/en_US/Knowledge/UUID-2dc719a8-4be5-8d16-1dc8-c7b4147b88e0 ; https://developer.onetrust.com/onetrust/docs/common-custom-css | aucune ; aucune ; 2025-12-15 | `cdn.cookielaw.org`, `*onetrust.com` ; cookies `OptanonConsent`, `OptanonAlertBoxClosed` ; bandeau `onetrust-banner-sdk` ; V3.1g : bouton flottant des réglages `ot-sdk-btn-floating` (troisième page) |
| Cookiebot | https://support.cookiebot.com/hc/en-us/articles/360018907220-What-is-Content-Security-Protocol ; https://support.cookiebot.com/hc/en-us/articles/360003782654-Logging-and-demonstration-of-user-consents ; https://support.cookiebot.com/hc/en-us/articles/360003922714-Overriding-styles-for-the-cookie-banner-with-an-external-stylesheet | non lue ; 2023-03-08 ; 2025-03-14 | `consent.cookiebot.com`, `consentcdn.cookiebot.com` ; cookie `CookieConsent` ; bandeau `CybotCookiebotDialog` |
| Pandectes | https://help.pandectes.io/en/article/logging-and-demonstration-of-user-consents-1s3wdys/ ; https://help.pandectes.io/en/article/custom-styling-with-css-legacy-banner-1qt8dtl/ ; https://help.pandectes.io/en/article/how-to-re-open-the-banner-with-menu-link-1pp5oaj | 15/10/2025 ; 05/10/2026 ; 05/10/2026 | cookie `_pandectes_gdpr` ; bandeau `pandectes-banner` (« Legacy Banner ») ; V3.1g : lien de réouverture `#reopenBanner` |
| Bandeau natif Shopify | aucune page officielle ne donne ces ids : relevé du 27/12/2026 sur une boutique de développement | 27/12/2026 | bandeau `shopify-pc__banner` ; boutons `shopify-pc__banner__btn-decline`, `shopify-pc__banner__btn-accept` |
| Didomi | https://developers.didomi.io/cmp/web-sdk/getting-started | aucune | `sdk.privacy-center.org`, `api.privacy-center.org` |
| Usercentrics | https://support.usercentrics.com/hc/en-us/articles/17328859437852-Which-Usercentrics-domains-do-I-need-to-define-if-I-use-Content-Security-Policy-CSP | 2026-08-11 | `app.usercentrics.eu`, `*.usercentrics.eu` |
| iubenda | https://www.iubenda.com/en/help/12260 | 2026-11-30 | `cdn.iubenda.com`, `*.iubenda.com` |

Les pages des cookies de choix et des bandeaux (OneTrust, Cookiebot, Pandectes) ont été lues le 23/12/2026 par un outil de
lecture web et non par `scripts/lire_page.py`, ces hôtes n'étant pas joignables depuis l'environnement de codage : à relire
avec `lire_page.py`. `shouldShowBanner()` et `getRegion()` : https://shopify.dev/docs/api/customer-privacy.

**Sources de la V3.1g (01/01/2027).** Les deux pages sur la réouverture du bandeau ont été lues par un outil de lecture web **qui résume**, le
réseau de l'environnement de codage refusant ces hôtes : à relire avec `lire_page.py`. Cookiebot et Shopify ne donnent aucun identifiant
pour leur bouton de réouverture : seul son texte le fait reconnaître.

**Sources de la V3.1e (30/12/2026).** Les pages de Pinterest et de Snap ont été lues avec `scripts/lire_page.py`. Celles de
Google, de Microsoft Clarity, de Criteo et de Shopify, et la politique de cookies de Taboola, ont été lues par un outil de lecture
web **qui résume**, le réseau de l'environnement de codage refusant ces hôtes : à relire avec `lire_page.py`. Pas relus :

- `redditstatic.com` : les pages de Reddit sont vides sans navigateur, et `--navigateur` ne charge aucune page dans cet environnement ;
- `cdn.taboola.com` : l'adresse de la page « add-the-base-pixel-manually » n'a rendu que l'accueil de la documentation.
  Ces deux pages sont les sources de ces hôtes dans le README de l'analyseur de thème .

Hôtes de Shopify ajoutés en V3.1e : https://help.shopify.com/en/manual/sell-in-person/shopify-pos/setting-up-your-network-for-shopify-pos
(aucune date, lue par le même outil qui résume) cite `extensions.shopifycdn.com` et `shopifyapps.com` parmi les domaines à
autoriser. Elle ne cite pas `fonts.shopifycdn.com`, qui vient des critères. Seul `forms.shopifyapps.com` est au catalogue.

Cookies propres à Shopify : https://www.shopify.com/legal/cookies (« Last updated: December 14, 2026 ») confirme `cart`,
`cart_currency`, `localization` et les familles `_shopify_*` et `_shop_app_*`. `_tracking_consent` vient du critère SB5 ;
la page ne le cite pas.

Cookies d'accès à une boutique protégée, `_shopify_essential` et `storefront_digest` : le code de Shopify CLI
(https://github.com/Shopify/cli, `packages/theme/src/cli/utilities/theme-environment/storefront-session.ts`, lu le 27/12/2026)
gère les deux noms. Formulaire de mot de passe : https://shopify.dev/docs/api/liquid/tags/form (`storefront_password`).

**Dans le catalogue sans confirmation par la page lue** (le critère d'acceptation les impose ou l'usage les justifie) :
les cookies `_uetvid` et `_uetsid` (Microsoft Ads) et l'hôte `analytics.tiktok.com` (TikTok Pixel) ; depuis la V3.1e, les hôtes
`analytics.google.com` (Google Analytics : la page ne cite que `*.google.com`), `tr.snapchat.com` (Snapchat Pixel), `alb.reddit.com`
(Reddit Pixel), `criteo.net` (Criteo OneTag), `hotjar.com` et `hotjar.io` (Hotjar), et les cookies `_scid_r` (Snapchat Pixel),
`_rdt_uuid` (Reddit Pixel), `cto_bundle` (Criteo OneTag), `_hjSessionUser_<id>` et `_hjSession_<id>` (Hotjar).

## Le kit factory

Le dépôt a été amorcé par le kit de démarrage de la méthode « dark factory » (`morgan2023972/factory-kit`) : une usine
logicielle où un agent transforme une issue en pull request fusionnée seule, sous des garde-fous que l'agent ne peut
pas modifier. Le kit est tiré de l'analyseur statique de thème Shopify, où la méthode a atteint le niveau 5 ; il n'en
reprend que la partie générique, paramétrée par un seul fichier, `factory.toml`. Les sections qui suivent décrivent le
kit ; le produit témoin `exemple` y reste jusqu'en V3.1.

## Contenu

| Partie | Fichiers | Rôle |
|---|---|---|
| Noyau figé | `scripts/verifier.py`, `scripts/usine_config.py`, `scripts/controle_message.py`, `scripts/installer_hook.py`, `scripts/hook_tests_ajouter.py`, `scripts/scenarios.py`, `scripts/amorcer.py`, `scripts/audit_usine.py`, `.github/workflows/*.yml`, `.claude/settings.json`, section Noyau de `CLAUDE.md` | Garde-fous. Empreintes dans `factory.lock` |
| Paramètres | `factory.toml` | La seule chose qu'un produit adapte |
| Couche adaptable | `scripts/lire_page.py`, `.claude/consignes-factory.md`, `.claude/skills/ajouter-un-element/` (gabarit) | Outils et consignes métier du produit |
| Produit témoin | `src/exemple/`, `tests/produit/` | Une CLI qui reconnaît le format des fichiers d'un dossier |
| Tests de l'usine | `tests/usine/` | Portés de l'analyseur et généralisés, plus les critères du kit |

Produit témoin : `PYTHONPATH=src python -m exemple <dossier> [--json]`. Codes : 0 tous les formats reconnus,
1 au moins un format inconnu, 2 dossier absent ou illisible. Sortie JSON triée et déterministe.
Formats reconnus : CSV, JSON, Markdown, Texte, TOML et YAML (`src/exemple/formats.py`).

## Méthode

1. Plan d'abord, validé par une personne.
2. Tests commités avant l'implémentation, dans un commit `tests:` séparé ; après lui, `tests/` ne change plus.
3. Implémentation dans des commits `feat:` qui ne touchent que les chemins `[chemins].autorises`.
4. Le vérificateur juge le périmètre depuis le dernier commit `tests:` (la référence), le noyau figé, puis lance pytest.
5. En CI, une PR doit contenir des commits `tests:` puis des commits `feat:`, sans fusion ni chemin interdit.

### Vérificateur (`scripts/verifier.py [<commit_tests>] [--sans-reseau] [--rapide] [--pr BASE] [--hook]`)

Ordre des contrôles : `factory.toml` lisible et complet (sinon code 2), noyau commité conforme à `factory.lock`
(sinon code 1 « noyau modifié : <fichier> »), règles de PR avec `--pr`, périmètre des commits depuis la référence,
puis pytest (en parallèle avec pytest-xdist s'il est installé). La sortie de pytest est affichée en direct et écrite
telle quelle dans `resultat-tests.txt`. Avec `--pr BASE`, la configuration est lue dans le `factory.toml` **de la
base** : une PR ne choisit pas ses propres règles. Codes : 0 vert ; 1 noyau modifié, périmètre violé ou tests
rouges ; 2 contrôle impossible.

### Hook git

`python scripts/installer_hook.py` installe un hook `commit-msg` :

- tout message est refusé s'il contient un mot-clé de fermeture GitHub suivi d'un vrai numéro d'issue
  (`scripts/controle_message.py` ; 0 et 99999 sont des numéros de test) ;
- un commit de recette (`[recette].prefixe`, par défaut `tests: ajouter <Nom>`) n'est accepté que si le fichier de
  tests `[recette].fichier` existe et qu'aucun test n'est vert ; la sortie brute de pytest est recopiée dans le
  message, mots-clés de fermeture neutralisés ;
- un commit non `tests:` lance `scripts/verifier.py --hook` : tests de la version (fichiers `tests/**/test_*.py` des
  commits `tests:` qui finissent à la référence) et noyau de tests (`[tests].noyau`), sans les tests `reseau` ni
  `lent`. Le hook affiche la « durée totale du hook ». La suite complète tourne en CI.

### CI GitHub

| Workflow | Déclencheur | Rôle |
|---|---|---|
| `verifier.yml` (check `verifier`) | push et PR vers `main` | Installe `[tests].dependances_dev`, puis `verifier.py` ; sur une PR, le `verifier.py` et le `factory.toml` de la base avec `--pr` |
| `garde-chemins.yml` (check `garde-chemins`) | `pull_request_target` vers `main` | Liste blanche `[chemins].pr_autorises` lue dans le `factory.toml` de la base par l'API, sans checkout du code de la PR |
| `scenarios.yml` (check `scenarios-caches`) | push et PR vers `main` | Scénarios cachés ; sur une PR, scripts et `factory.toml` de la base. Désactivable seulement explicitement |
| `factory.yml` | label `factory` posé par le propriétaire sur une issue ouverte | Agent : branche `factory/issue-<n>`, commits `tests:` puis `feat:`, PR, auto-merge ; sinon commentaire et label `bloqué` ; étape Bilan si l'agent finit sans résultat |
| `windows.yml` | push sur `main` | Tests sous Windows, informatif, si `[windows].actif = true` |

## factory.toml

La seule chose qu'un produit adapte. Fichier protégé. Une clé **obligatoire** absente ou mal typée donne le code 2
avec un message qui la nomme (`factory.toml : clé manquante [chemins].pr_autorises`) ; jamais de valeur par défaut.
Une entrée finissant par `/` est un préfixe de dossier, sinon un nom exact.

### `[chemins]` (obligatoire)

- `proteges` : chemins qui ne changent que dans un commit `tests:` (un fichier non suivi sous l'un d'eux est refusé).
- `autorises` : seuls chemins qu'un commit non `tests:` peut toucher.
- `pr_autorises` : liste blanche de `garde-chemins` pour une PR.
- `interdits_pr` : chemins qu'aucun commit d'une PR ne peut toucher, même `tests:`.

**Minimum imposé par le noyau**, quoi que dise `factory.toml` : `factory.toml`, `factory.lock`, `.github/`,
`scripts/`, `.claude/` et `pyproject.toml` sont toujours ajoutés à `proteges` et à `interdits_pr`, jamais autorisés
hors commit `tests:`, et toujours refusés par `garde-chemins`. La configuration ne peut pas se déprotéger elle-même.

### `[tests]` (obligatoire)

- `noyau` : fichiers de tests lancés par le hook en plus des tests de la version.
- `dependances_dev` : paquets installés par `pip` en CI (`python scripts/usine_config.py installer`).
- `installations` (facultatif) : commandes shell lancées après `pip` (par exemple l'installation d'un navigateur).

### `[scenarios]` (obligatoire)

- `actif` : `true` ou `false`.
- Si `actif = false` : `raison` (obligatoire), affichée par le job `scenarios-caches`, qui reste vert.
- Si `actif = true` : `depot` (`propriétaire/<nom>-scenarios-caches`, privé, cloné avec le secret
  `SCENARIOS_TOKEN`), `commande` (liste ; `{entree}` est remplacé par le chemin du dossier `entree/` du scénario ;
  `python` en premier élément désigne l'interpréteur courant), `installation` (facultatif, par exemple `pip install .`).

Un scénario = `scenarios/<nom>/entree/` + `scenarios/<nom>/attendu.json` (`{"code_sortie": 0|1|2, "sortie": <JSON>}`).
Le JSON de la sortie standard est comparé à l'identique (ordre des listes compris, types distingués). Seul
« `<nom>` OK / ÉCHEC » est affiché. Codes : 0 conformes ou désactivés ; 1 un ÉCHEC ; 2 exécution impossible.

### `[recette]` (facultatif)

- `prefixe` : début du sujet d'un commit de recette (commence par `tests:`).
- `fichier` : fichier de tests exigé, avec `{slug}` (nom en minuscules sans espaces).

### `[windows]` (facultatif)

- `actif` : `true` pour lancer `windows.yml` (défaut `false`). Le kit l'active : ses tests d'amorçage tournent aussi
  sous Windows (job informatif, non requis).
- `installations` : commandes lancées par `cmd` à la place de `[tests].installations` sous Windows, où `bash`
  désigne celui de WSL, absent du runner (facultatif, défaut : aucune). Le kit n'en a pas : le job Windows exclut
  les tests navigateur et PDF.

### `[kit]` (facultatif)

- `modele` : adresse git du dépôt modèle, clonée par `scripts/amorcer.py` (obligatoire si la section est présente).
  Un produit amorcé la garde : elle servira aux mises à jour du kit.

## factory.lock

Version du kit et SHA-256 de chaque fichier du noyau figé, plus la section entre `<!-- noyau:debut -->` et
`<!-- noyau:fin -->` de `CLAUDE.md` (entrée `CLAUDE.md#noyau`). `verifier.py` compare le **contenu commité** (index
git, donc sans conversion de fin de ligne à l'extraction) à ces empreintes : un seul espace ajouté donne
« noyau modifié : <fichier> », code 1, même dans un commit `tests:`. Lock absent, illisible ou incomplet : code 2.
Le mainteneur du kit régénère le lock avec `python scripts/usine_config.py lock`, dans un commit `tests:`.
`scripts/lire_page.py` et `.claude/consignes-factory.md` sont hors lock : couche adaptable, mais protégée.

## Créer un produit avec le kit

Sur le PC de Yann, dans PowerShell (`git`, `gh` et Python 3.11+ installés). Une seule fois : `gh auth login`, puis
`gh auth setup-git` pour que `git push` utilise le compte de `gh`.

```powershell
cd "$env:USERPROFILE\Documents"
gh repo clone morgan2023972/factory-kit
cd factory-kit
python scripts/amorcer.py <nom> --description "Ce que fait le produit"
```

`amorcer.py` contrôle tout avant d'agir (`gh` présent et connecté, nom libre, dossier local absent) : sinon code 2
et rien n'est créé. Puis il crée le dépôt public `<nom>` et y pousse l'historique du kit (le vérificateur y trouve sa
référence `tests:`), crée le dépôt privé `<nom>-scenarios-caches` avec les scénarios du témoin, active les scénarios
dans `factory.toml` (commit `tests: amorçage <nom>`), pose les labels `factory` et `bloqué`, règle la fusion (rebase
seul, auto-merge, branches fusionnées supprimées) et protège `main` (checks requis `verifier`, `scenarios-caches`,
`garde-chemins`, historique linéaire). Le clone est créé à côté (`--dossier` pour un autre endroit), hook installé.
Si une étape échoue : la sortie dit ce qui est fait et ce qui reste ; corriger, puis relancer avec `--reprendre`
(rien n'est dupliqué).

Il reste à faire à la main, liens affichés en fin de sortie :

1. Secret `SCENARIOS_TOKEN` : jeton à accès fin, lecture seule (Contents: read) sur `<nom>-scenarios-caches`. Tant
   qu'il manque, `scenarios-caches` est rouge sur `main` : rouge attendu, pas une panne.
2. Secret `CLAUDE_CODE_OAUTH_TOKEN` (agent de `factory.yml`).
3. Policy Actions qui autorise `pull_request_target` pour `.github/workflows/garde-chemins.yml` (Settings › Actions ›
   Policies) : sans elle, `garde-chemins` finit en `startup_failure`.
4. App Claude GitHub installée sur le nouveau dépôt.
5. Dans le clone : `python scripts/audit_usine.py`. Il ne fait que lire et nomme chaque manque (code 1). Il répond 0
   quand tout est en place, après une première PR de contrôle (`tests:` puis `feat:`), que l'on fusionne avec
   « Rebase and merge » : `garde-chemins` doit avoir tourné au moins une fois.

Recette jetable avant le premier vrai produit : `python scripts/amorcer.py kit-essai-1`, puis
`python scripts/audit_usine.py proprietaire/kit-essai-1` (code 1 attendu, avec exactement les étapes manuelles
ci-dessus), puis supprimer les deux dépôts d'essai (`kit-essai-1` et `kit-essai-1-scenarios-caches`) et le dossier
local. Cela éprouve les vraies réponses de `gh`, que les tests du kit simulent.

Le produit témoin (`src/exemple/`, `tests/produit/`) reste dans le nouveau dépôt : la première version du vrai
produit le remplace dans ses propres commits `tests:` puis `feat:` (et adapte `[scenarios].commande`).

## Tests

`python -m pytest -v`. Marqueurs : `lent` (dépôts git temporaires, hook), `scenarios`, `navigateur` (lire_page.py et scanner de boutique) et `pdf`
(ignorés hors CI sans Playwright ou pypdf, en échec en CI s'ils manquent), `reseau`, `reseau_externe`.
Aucun test ne touche le réseau.

## Limites connues

- Seul un produit Python + pytest est éprouvé. `factory.toml` ne prévoit pas encore d'autre commande de tests.
- `amorcer.py` et `audit_usine.py` ne sont éprouvés que par un faux gh (dépôts git locaux) tant que la recette
  jetable `kit-essai-1` n'a pas tourné sur le PC de Yann : le format réel des réponses de `gh` n'est pas encore prouvé.
- `amorcer.py` pousse avec les identifiants git du PC : sans `gh auth setup-git` (ou un gestionnaire d'identifiants),
  le push échoue et l'amorçage s'arrête (reprise avec `--reprendre`).
- Les secrets, la policy Actions et l'app Claude restent manuels ; `audit_usine.py` contrôle les secrets par leur nom et
  la policy par le dernier run de `garde-chemins`, pas l'app Claude.
- Le produit témoin reste dans un produit amorcé jusqu'à sa première version ; `[scenarios].commande` vise le témoin.
- Le job Windows (informatif) lance toute la suite sauf réseau, navigateur et PDF : un échec propre à Windows ne bloque
  rien mais se voit sur `main`. Les tests d'installation des scénarios (par `bash`) n'y tournent pas : le job
  `scenarios-caches` ne tourne que sous Ubuntu.
- La branche par défaut est `main`, en dur dans les workflows (un déclencheur ne peut pas lire `factory.toml`).
- **La première PR du kit** (amorçage) : `main` ne contient encore aucun noyau, donc l'étape `--pr` de `verifier`
  (verifier.py de la base absent) et `scenarios-caches` (scripts de la base absents) sont rouges, et `garde-chemins`
  ne tourne pas. Elle est jugée sur la suite complète ; la preuve vient du run vert sur `main` après fusion, puis
  d'une PR de contrôle qui passe et d'une PR qui touche `scripts/` et doit être bloquée.
- `garde-chemins` (`pull_request_target`) ne démarre pas dans un dépôt public tant qu'une Actions policy du dépôt
  n'autorise pas cet événement (blocage par défaut de GitHub depuis le 02/12/2026) : le run finit en `startup_failure`,
  sans job. Réglage à poser à la main (Settings › Actions › Policies) : `amorcer.py` le liste, `audit_usine.py` le contrôle.
- Une évolution de l'usine (`factory.toml`, `scripts/`, `.github/`…) passe par un commit `tests:` dans une PR que
  `verifier --pr` et `garde-chemins` refusent toujours : le propriétaire la fusionne à la main, en rebase.
- `factory.yml` n'a pas encore tourné en réel dans le kit (secret `CLAUDE_CODE_OAUTH_TOKEN` et labels à poser).
- Le hook ne lance que les tests de la version et le noyau de tests : il ne garantit plus que toute la suite est verte.
  Un test hors sélection cassé passe le hook et ne se voit qu'en CI ; un administrateur peut fusionner malgré un check
  rouge si la protection de `main` ne s'applique pas aux administrateurs.
- `--jq` n'est pas exécuté par les faux `gh` des tests : les filtres jq des workflows ne sont vérifiés qu'en réel.
- `scripts/lire_page.py` ne lit pas les pages derrière une connexion, et un 401/403 reste un échec.
- Les scénarios comparent le JSON à l'identique : un produit dont la sortie n'est pas déterministe échoue.
- **Scanner de boutique** : Playwright est la seule dépendance d'exécution, une exception à la règle
  « bibliothèque standard uniquement » (le test `test_U1` du kit exige exactement cette dépendance). Les scénarios
  cachés sont des visites enregistrées depuis la France le 27/12/2026 et rejouées hors ligne (`--rejouer`, date fixe) :
  ils figent ce que le scanner voit de ces visites, pas l'état actuel des boutiques. Le code du témoin `exemple` reste
  jusqu'au Kit 1.1. L'inventaire des pixels est prévu en V3.2
  (`sans_objet` dans `scan.json`).
- **Bandeau** : un bandeau dont ni l'id ni aucun libellé de bouton n'est dans les listes n'est pas vu ; à l'inverse, un bouton
  « Accepter » sans rapport avec les cookies (conditions, âge) peut passer pour un bandeau `inconnu`, d'où « à vérifier ».
  Un bouton fait d'un simple `div` et une racine fantôme fermée ne sont pas vus. Le bandeau de
  Didomi (sa documentation donne l'id de tout son module, pas du bandeau) et la nouvelle version de Pandectes
  (`pandectes-cmp`) sortent `inconnu`. Un refus au second niveau (« Je choisis », puis « Refuser ») n'est pas tenté.
- **« accepter » et « changer d'avis »** : le lien pour changer d'avis est cherché sur l'accueil seulement, par une liste fermée de textes ;
  un lien que la boutique n'affiche qu'ailleurs, ou sous un autre nom, donne un constat « à vérifier ». Un retrait qui demande de
  décocher des cases, ou un bouton « Retirer mon consentement » sans refus ensuite, n'est pas testé. L'ajout au panier n'est pas refait après l'accord
  ni après le retrait. L'accord donné par le scanner compte comme une vraie visite dans les statistiques de la boutique. Éprouvé sur
  des boutiques factices seulement : le texte du lien de Shopify et sa fenêtre de préférences restent à relever sur une vraie boutique.
- **Après refus** : seuls les cookies sont effacés, pas le stockage local : un traceur qui y garde
  son identifiant peut reposer son cookie, ce qui reste un cookie reposé. Une CMP hors liste qui garde son choix dans un
  cookie donne `impossible`. `_tracking_consent` vient du critère SD : la page Shopify des cookies ne le cite pas (elle cite
  `_shopify_cmp`).
- **Bandeau natif de Shopify et boutique de développement** : éprouvés sur des boutiques factices seulement. Restent à vérifier
  sur une vraie boutique de développement le maintien du choix après effacement et le nom du cookie d'accès
  (`_shopify_essential` ou `storefront_digest`) ; si Shopify en change, le scan s'arrête en code 2. Une page de mot de passe
  avec captcha donne aussi le code 2. Le journal de débogage de Playwright (variable `DEBUG`) peut montrer le mot de passe.
- **Pages** : un cookie est attribué à la page où il est apparu ; s'il est reposé à l'identique sur une autre, rien ne le dit. Une page
  qui redirige ailleurs sur la boutique (un `/cart` renvoyé vers l'accueil) compte comme `fait`. Un bandeau affiché une seule fois par
  visiteur ne revient pas à la réouverture : code 2.
- **Page non visitée** : ce qu'elle contacte n'est pas relevé, donc un code 0 ne dit rien d'elle ; le constat le rappelle. Un cookie
  qu'elle a posé avant d'échouer est attribué à la page suivante. Au rejeu, un « délai dépassé » de la visite en direct peut
  devenir « page injoignable ».
- **Rejeu allégé** : un script qui lit le contenu d'une image, d'une police ou d'une vidéo (et pas seulement ses dimensions) voit le petit
  fichier de remplacement. Les images de dimensions illisibles deviennent un point.
- **Heure au rejeu** : si une page reste ouverte plus longtemps qu'à l'enregistrement, l'heure recule un peu à l'ouverture de la
  suivante, qui part toujours de l'heure enregistrée.
- **Rejeu d'un HAR** : une adresse qui porte une heure ou un tirage dans son chemin (avant le « ? »), ou une valeur courte
  différente après, n'est pas retrouvée, donc abandonnée ; un cookie posé par une réponse de redirection ou « non modifié »
  (304) n'est pas reposé, ni celui d'un script dont le déclencheur dépend d'une requête abandonnée : après refus, un
  cookie reposé en direct peut donc manquer au rejeu.
  Le rejeu peut donc voir un peu moins que la visite en direct. Peuvent encore varier d'un rejeu à l'autre : ce qui tombe
  juste à la fin de l'observation, un script qui choisit selon la seconde en cours, et l'heure lue dans un Worker (celle
  du rejeu), une page qui ne cesse jamais de demander. Sur un ordinateur très chargé, une réponse lente à arriver peut changer l'ordre.
- **Rejeu comparé au direct** : sur les vraies visites de quatre pages (28 et 29/12/2026), le code est le même. Une visite avec refus
  est rejouée sans aucune différence ; sur deux autres, deux ou trois trouvailles diffèrent (un script qui prend un autre chemin,
  deux cookies de régie posés par une redirection).
- **Reportés faute de source officielle lisible** : les hôtes de Pandectes et de Consentmo (aucune page de l'éditeur ne
  les donne). Un tel hôte reste signalé en code 1 comme « tiers non identifié ». Les cookies Shopify autres que ceux de la
  page officielle (`cart_sig`, `keep_alive`…) sont listés dans `cookies_autres`.
- **Laissés sans nom exprès** (« tiers non identifié », code 1) : `www.google.com` et ses équivalents nationaux, qui servent à la
  publicité mais aussi au contrôle anti-robot ; `www.pinterest.com`, `i.pinimg.com` et `www.reddit.com`, contactés par un bouton de
  partage, une image ou un message intégré ; le cookie `MUID` de `bing.com`, partagé par Microsoft Clarity et Microsoft
  Advertising. `IDE` et `test_cookie` ne sont attribués à Google que sur `doubleclick.net`. À l'inverse, `redditstatic.com` est
  nommé « Reddit Pixel » même si c'est un message Reddit intégré, et non le pixel, qui le contacte.
- Le domaine de la boutique est l'hôte saisi (sans `www.`), l'hôte final et leurs sous-domaines, sans liste publique des
  suffixes : sur `boutique.exemple.fr`, un script servi par `cdn.exemple.fr` est signalé comme tiers non identifié.
- Les bibliothèques sur CDN public (`bibliotheque_cdn`) sont listées pour information : l'adresse IP du visiteur part
  quand même vers ces hôtes. Chromium tourne sans en-tête, avec son agent utilisateur d'origine : une boutique qui le
  refuse donne le code 2, sans contournement. Les WebSocket et les service workers ne sont pas observés (bloqués).
- Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier, après y avoir ajouté un article, sans passer
  commande. Les traceurs qui ne se déclenchent qu'au paiement, dans le compte client ou sur d'autres pages ne sont pas couverts.
- **Ajout au panier** : Un seul produit est essayé, avec l'option déjà sélectionnée. Un thème qui n'utilise pas un formulaire `/cart/add`
  n'est pas reconnu. Les ajouts (deux par visite) sont visibles dans les statistiques de la boutique. Un clic sans réponse à temps est dit
  en échec, et ce qu'il a déclenché n'est pas relevé. Si l'envoi du formulaire ouvre lui-même le panier, ce qui part de cette page est
  compté à l'étape `ajout`.
- Sans ajout (`--sans-ajout`, ou ajout impossible) : Le diagnostic visite la page d'accueil, une collection, une fiche produit et le panier vide, sans rien ajouter au panier ni passer
  commande. Les traceurs qui ne se déclenchent qu'au paiement, après un ajout au panier, dans le compte client ou sur d'autres
  pages ne sont pas couverts. Ce qui ne part qu'après un autre clic, ou après plus de 30 s (15 s sur la collection, l'ajout et le
  panier), n'est pas vu. Une seule collection et une seule fiche sont vues : un traceur propre à une autre n'apparaît pas. L'observation
  de 30 s vient de listes d'hôtes stables entre 30 et 60 s sur 7 boutiques mesurées les 19 et 22/12.
- **Vidéo** : trois outils sont montrés au plus, le reste est renvoyé au rapport. Un nom d'outil trop long est coupé par « … ». Si la
  commande est tuée sans pouvoir se terminer, un fichier `.<nom>.partiel.mp4` reste à côté de la vidéo ; la suivante le remplace.
  La fabrication demande environ 450 Mo de mémoire libre ; sur un ordinateur qui en a moins, elle devient très lente.
  Le job Windows ne fabrique pas de vidéo (il n'a pas Chromium) : elle est éprouvée sous Linux en CI.
- Playwright n'intercepte pas la requête qui suit un 3xx servi par une route : les boutiques factices ne simulent pas de
  redirection serveur (celle de `/password` est faite côté client) ; la détection de `/password` lit l'URL finale après
  l'observation.

## Origine

Noyau extrait de `analyseur-statique-theme-shopify` (V2.11.1), sans modification de ce dépôt, qui reste la source.
Critères du Kit 1.0 : FA (contenu et paramétrage), FB (amorçage et audit, Kit 1.0b), FC (noyau figé), FD (tests du kit),
FE (recette sur un premier produit, à venir).
