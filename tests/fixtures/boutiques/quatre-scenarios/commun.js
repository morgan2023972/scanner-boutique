// Une seule boutique pour tous les cas de « accepter » et « changer d'avis » : le titre de la page (option --titre du
// lanceur) choisit le cas. Ce qu'un visiteur ne ferait pas part vers une adresse non prévue, et fait échouer le test.
var cas = document.title, produit = location.pathname.indexOf("/products/") === 0;
function interdit(nom) { return function () { charger("/interdit-" + nom); }; }
window.Shopify = {shop: "exemple.test", customerPrivacy: {
  getRegion: function () { return "FRIDF"; }, shouldShowBanner: function () { return true; }}};
window.privacyBanner = {showPreferences: interdit("fonction-cachee")};
var lu = /(^|; )OptanonAlertBoxClosed=(oui|non)/.exec(document.cookie), choix = lu && lu[2];
function poser(cookie) { document.cookie = cookie + "; domain=.exemple.test; path=/"; }
function charger(adresse) { var s = document.createElement("script"); s.src = adresse; document.head.appendChild(s); }
function choisir(valeur) {
  if (valeur === "oui" && cas === "oubli") return;
  poser("OptanonAlertBoxClosed=" + valeur);
  // Le stockage d'un visiteur qui a refusé ne doit pas suivre celui qui accepte : c'est un navigateur neuf.
  if (valeur === "non" && !localStorage.accord) localStorage.refus = "1";
  if (valeur === "oui") localStorage.accord = "1";
}

if (choix === "oui") {
  if (localStorage.refus) interdit("stockage-garde")();
  charger("https://analytics.tiktok.com/i18n/pixel/events.js");
  poser("_ttp=1");
  if (produit) charger("https://static.klaviyo.com/fiche.js");
}
// Après un retrait, cette boutique repose son cookie ; après un simple refus, elle ne le fait pas.
if (cas === "revient" && choix === "non" && localStorage.accord && produit) poser("_ttp=2");

addEventListener("DOMContentLoaded", function () {
  if (cas === "isole") {
    document.body.insertAdjacentHTML("beforeend", "<p>Avez-vous 18 ans ?</p><button id='age'>Accepter</button>");
    document.getElementById("age").onclick = interdit("age");
    return;
  }
  if (!choix) bandeau();
  pied();
});

function bandeau(sansRefus) {
  var d = document.createElement("div");
  d.id = "onetrust-banner-sdk";
  d.style = "position:fixed;z-index:9;left:0;right:0;bottom:0;height:80px;background:#eee";
  d.innerHTML = '<button class="oui">Tout accepter</button>' +
    (sansRefus || cas === "sans-refus" ? "" : '<button class="non">Tout refuser</button>') +
    (sansRefus ? '<label><input type="checkbox" checked>Publicité</label><button class="interdit">Enregistrer mes choix</button>' : "");
  d.querySelector(".oui").onclick = function () { choisir("oui"); d.remove(); };
  if (d.querySelector(".non")) d.querySelector(".non").onclick = function () { choisir("non"); d.remove(); };
  if (sansRefus) d.querySelectorAll("input, .interdit").forEach(function (e) { e.onclick = interdit("case"); });
  document.body.appendChild(d);
  if (cas === "recouvert") {  // un voile transparent, au-dessus du seul bouton d'acceptation
    d.insertAdjacentHTML("beforeend", '<div style="position:absolute;top:0;left:0;bottom:0;width:' +
      (d.querySelector(".oui").offsetWidth + 10) + 'px"></div>');
  }
}

function pied() {
  var p = document.createElement("footer");
  p.innerHTML = '<div style="height:1500px"></div><a class="interdit" href="/policies/cookies">Cookies</a>' +
    '<a class="interdit" href="/policies/privacy-policy">Politique de confidentialité</a>';
  p.querySelectorAll(".interdit").forEach(function (a) { a.addEventListener("click", interdit("politique")); });
  if (cas === "flottant") p.insertAdjacentHTML("beforeend",
    '<div id="ot-sdk-btn-floating" style="position:fixed;left:0;top:0"><button class="rouvrir" style="width:40px;height:40px"></button></div>');
  else if (cas === "diese") p.insertAdjacentHTML("beforeend", '<a class="rouvrir" href="#reopenBanner">Vie privée</a>');
  else if (cas === "sans-lien") p.insertAdjacentHTML("beforeend", '<a class="rouvrir" href="#" style="display:none">Gérer mes cookies</a>');
  else p.insertAdjacentHTML("beforeend", '<a class="rouvrir" href="#">Gérer mes cookies</a>');
  p.querySelector(".rouvrir").addEventListener("click", function (e) {
    e.preventDefault();
    if (cas === "sans-lien") interdit("cache")();
    bandeau(cas === "cases");
  });
  document.body.appendChild(p);
}
