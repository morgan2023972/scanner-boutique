# CLAUDE.md

Deux parties : la section **Noyau** vient du kit factory et ne se modifie jamais (son empreinte est dans
`factory.lock`, `scripts/verifier.py` refuse toute différence) ; la section **Produit** est propre au produit.

<!-- noyau:debut -->
## Noyau, ne pas modifier

### Méthode

- Plan d'abord : rien n'est codé avant validation.
- Tests commités AVANT l'implémentation, dans un commit séparé dont le message commence par `tests:`.
- Après ce commit, ne jamais modifier `tests/` ; si un test semble faux, s'arrêter et le signaler.
- Compte rendu : hash des commits, `git diff --stat`, sortie de tests jamais reformulée.
- Toute limite connue va dans « Limites connues » du README.
- La référence de `scripts/verifier.py` est toujours le dernier commit `tests:`, jamais un commit d'implémentation.
- Un test ne suppose jamais un ordre que le critère ne fixe pas.
- Un test qui compare une sortie fixe son encodage et ses fins de ligne, y compris l'encodage de sortie d'un sous-processus Python (`PYTHONUTF8=1`).
- Un test d'étape de workflow exécute son bloc `run:` sous le shell de GitHub (`bash --noprofile --norc -eo pipefail`) avec de faux outils en tête du PATH, pas seulement sa logique Python.
- Aucun accès réseau dans les tests, sauf ceux marqués `reseau` ou `reseau_externe`.
- La sortie JSON du produit est déterministe (les scénarios cachés la comparent à l'identique, ordre des listes compris).

### Usine

- `factory.toml` est la seule chose qu'un produit adapte. Une clé obligatoire absente donne le code 2, jamais une valeur par défaut.
- `factory.lock`, `factory.toml`, `.github/`, `scripts/`, `.claude/` et `pyproject.toml` sont toujours protégés : ils ne changent que dans un commit `tests:` et jamais dans une PR.
- Installe le hook avec `python scripts/installer_hook.py` avant de travailler. Ne jamais contourner le hook (`--no-verify` interdit).
- Le hook ne lance que les tests de la version et le noyau de tests. Ne jamais lancer la suite complète en local : la CI la lance ; un push rouge se corrige par un nouveau commit, jamais par un contournement.
- Un message de commit ne contient jamais un mot-clé de fermeture (close, fix, resolve et leurs formes) suivi d'un numéro d'issue réel : GitHub fermerait l'issue au push sur la branche par défaut ; le hook refuse un tel message. Dans un exemple de test, utiliser 99999 ou 0.
- Codes de sortie des scripts de l'usine : 0 conforme ; 1 écart (noyau modifié, périmètre violé, tests rouges, scénario en échec) ; 2 contrôle impossible (configuration absente ou invalide, référence introuvable). Le 2 prime sur le 1.

### Agent dans la CI (`factory.yml`)

- Le label `factory` posé par le propriétaire du dépôt vaut validation du plan : ne pose aucune question.
- La branche `factory/issue-<n>` est créée par le workflow depuis `main` à jour, et tu es déjà dessus : ne crée ni ne change de branche. Pousse uniquement cette branche, jamais `main`.
- Lance une seule commande par appel Bash, sous la forme exacte autorisée : sans `|`, `;`, `&&`, boucle ni variable shell. La sortie d'une commande se lit en entier, jamais filtrée par grep ou head.
- Commande refusée : essaie la forme exacte autorisée. Si une commande nécessaire reste refusée, commente l'issue en citant la commande refusée, puis pose `bloqué`. Ne termine jamais par un simple texte.
- Fichiers de tests et données de test s'écrivent avec l'outil Write, jamais par un script, un heredoc ou un générateur.
- Une PR « Closes #n » : des commits `tests:` puis des commits `feat:`. Seuls les chemins de `[chemins].pr_autorises` passent le check `garde-chemins`.
- Le corps de la PR s'écrit avec l'outil Write dans `pr-body.md`, puis `gh pr create --head factory/issue-<n> --fill-first --body-file pr-body.md`, exactement ; ensuite `gh pr merge --auto --rebase factory/issue-<n>`, exactement. Ne jamais ajouter `pr-body.md` à un commit.
- Aucun message de commit ne contient de mot-clé de fermeture suivi d'un numéro : seul `pr-body.md` porte « Closes #n ».
- Le workflow a déjà lancé `installer_hook` : ne le relance pas. Pas de suite complète en local : la CI de la PR la lance.
- Issue impossible : commente l'issue avec la raison, pose le label `bloqué`, n'ouvre aucune PR. Ne termine jamais en silence.
- Les consignes métier (sources, fixtures, recette) sont dans `.claude/consignes-factory.md`.
<!-- noyau:fin -->

## Produit

`scanner-boutique` : visite quatre pages d'une boutique (accueil, collection, fiche produit, panier) dans Chromium
(Playwright) et relève ce qui part vers des tiers (requêtes et cookies) avant tout consentement, 
après un refus (« refuser, effacer, recharger »), puis, dans un navigateur neuf, après une acceptation et après un changement d'avis. Sortie texte ou JSON (`scan.json`), rapport `rapport-v1` commun avec l'analyseur de thème, visites enregistrées (`--enregistrer`) et
rejouées hors ligne à l'identique (`--rejouer`). V3.1 : bandeaux connus et bandeau natif Shopify ; l'inventaire des
pixels Shopify vient en V3.2.

### Commandes

- Tests : `python -m pytest -v` (les tests marqués `navigateur` ouvrent Chromium : `python -m playwright install chromium`)
- Lancement sans installation : `PYTHONPATH=src python -m scanner_boutique <url> [--json] [--pays P] [--rapport DOSSIER --client C --boutique B]`
- Lancement installé : `pip install .` puis `scanner-boutique <url> [--json] ...`

### Contraintes techniques

- Python 3.11+ ; Playwright est la seule dépendance d'exécution (exception à « bibliothèque standard uniquement ») ;
  pytest en dépendance de dev.
- Aucun test n'accède au réseau : chaque test intercepte toutes les requêtes du contexte (`context.route("**/*")`) sur
  une boutique factice de `tests/fixtures/boutiques/` ; une requête non prévue fait échouer le test.
- Pas de contournement d'un anti-robot (ni faux agent utilisateur, ni captcha) ; une seule visite, sans nouvelle tentative ;
  après un refus, un rechargement de l'accueil, puis la collection, la fiche produit et le panier, chacune ouverte une fois.
  Pour refuser, la page du bandeau est rouverte une fois ; rien n'y est relevé. Les seuls clics sont celui du refus et celui de l'ajout au panier
  (un par phase, à la fin de la fiche, jamais retenté ; aucun avec `--sans-ajout`, ni après l'accord ou le retrait), celui de l'acceptation et
  celui qui rouvre les réglages des cookies (aucun avec `--sans-acceptation`) ; jamais le paiement ni l'achat immédiat. Pour changer
  d'avis, seulement ce qu'un visiteur voit, jamais une fonction cachée de la boutique.
- `--boutique-protegee` sert uniquement à la boutique de développement de l'utilisateur : ne jamais demander son
  mot de passe à un client.
- On attend `domcontentloaded` (jamais `load`), puis une observation de 30 s (accueil, fiche) ou de 15 s
  (collection, ajout au panier, panier) ; document prêt en 45 s au plus.
- Sortie déterministe : trouvailles triées, seule date = le champ `date` (`--date` pour les tests).

### Codes de sortie

- 0 : rien à signaler
- 1 : au moins une trouvaille `tiers` (celles d'après l'acceptation ne comptent pas)
- 2 : analyse impossible ou incomplète (URL invalide, boutique injoignable, délai dépassé, accès refusé, boutique
  protégée, rapport inutilisable) ; il prime sur 1
- Une page en échec, hors accueil, n'arrête pas la visite : constat « <page> non visitée : <raison> », sans code 1 ni 2

### Catalogue

- Hôtes, cookies, CDN, CMP et hôtes Shopify sont dans `src/scanner_boutique/catalogue.py`. Tout traceur nommé a une
  ligne de source officielle dans le tableau « Sources du catalogue » du README ; sans source lue, il est reporté et dit.
- Les scénarios cachés sont des visites enregistrées depuis la France (`entree/visite.har`), rejouées par
  `[scenarios].commande`. Le code du témoin `exemple` (`src/exemple/`) reste jusqu'au Kit 1.1 : des tests de l'usine le lancent.
