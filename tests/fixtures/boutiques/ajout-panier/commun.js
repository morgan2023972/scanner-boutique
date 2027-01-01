// Une seule boutique pour tous les cas de l'ajout au panier : le titre de la page (option --titre du lanceur) choisit le cas.
var cas = document.title, produit = location.pathname.indexOf("/products/") === 0;
window.Shopify = {shop: "exemple.test", customerPrivacy: {
  getRegion: function () { return "FRIDF"; }, shouldShowBanner: function () { return true; }}};
var choix = /(^|; )OptanonAlertBoxClosed=/.test(document.cookie), plein = /(^|; )cart=/.test(document.cookie);
function poser(cookie) { document.cookie = cookie + "; domain=.exemple.test; path=/"; }
function charger(adresse) { var s = document.createElement("script"); s.src = adresse; document.head.appendChild(s); }

// Ce que fait la boutique une fois l'article ajouté.
function ajoute() {
  document.cookie = "cart=c1; path=/";  // posé par script : un HAR de boutique factice ne garde pas les Set-Cookie
  if (!choix) charger("https://analytics.tiktok.com/i18n/pixel/events.js");
  if (!choix || cas === "repose") poser("_ttp=1");
}
function envoyer(e, formulaire) {
  if (cas === "classique") return;  // envoi ordinaire : la boutique répond par une page qui mène au panier
  e.preventDefault();
  if (cas === "muet") return;
  if (cas === "paiement") { location.href = "/checkout"; return; }
  var adresse = cas === "refuse" || (cas === "rate-apres" && choix) ? "/fr/cart/add.js" : "/cart/add.js";
  fetch(adresse, {method: "POST", body: new URLSearchParams(new FormData(formulaire))})
    .then(function (r) { if (r.ok) ajoute(); });
}

addEventListener("DOMContentLoaded", function () {
  var panier = location.pathname === "/cart";
  document.body.insertAdjacentHTML("beforeend", panier ? (plein ? "<h1>1 article</h1>" : "<h1>Panier vide</h1>") : "");
  if (panier && plein && !choix) charger("https://static.klaviyo.com/panier.js");
  if (produit) fiche();
  if (choix) return;
  var d = document.createElement("div");
  d.id = "onetrust-banner-sdk";
  d.style = "position:fixed;z-index:9;left:0;right:0;bottom:0;background:#eee;" + (cas === "recouvert" ? "top:0" : "height:80px");
  d.innerHTML = '<button id="non">Tout refuser</button>';
  d.firstChild.onclick = function () { poser("OptanonAlertBoxClosed=oui"); d.remove(); };
  document.body.appendChild(d);
});

function fiche() {
  var etat = cas === "epuise" ? " disabled" : "";
  var choisir = cas === "option" ? '<option value="">Choisir</option>' : "";
  var bouton = cas === "sans-bouton" ? "" : '<button type="submit" name="add"' + etat + "><span>Ajouter au panier</span></button>";
  document.body.insertAdjacentHTML("beforeend",
    '<form action="/search"><button>Rechercher</button></form>' +
    '<form action="/cart/add" method="post" hidden><button name="add">Autre, caché</button></form>' +
    '<div style="height:1500px"></div>' +
    '<form id="principal" action="/cart/add" method="post">' +
    '<select name="id" required>' + choisir + '<option value="41">S</option><option value="42" ' +
    (choisir ? "" : "selected") + '>M</option></select>' +
    '<div class="shopify-payment-button"><button type="submit" class="interdit">Acheter maintenant</button></div>' +
    '<button type="submit" name="checkout" class="interdit">PayPal</button>' +
    '<button type="button" class="interdit">Ajouter aux favoris</button>' + bouton + "</form>" +
    '<form action="/cart/add" method="post"><input type="hidden" name="id" value="99">' +
    '<button name="add" class="interdit">Ajouter aussi</button></form><div style="height:1500px"></div>');
  // Tout autre clic que celui du bouton d'ajout part vers une adresse non prévue, qui fait échouer le test.
  document.querySelectorAll(".interdit").forEach(function (b) {
    b.addEventListener("click", function () { charger("/clic-interdit"); });
  });
  var f = document.getElementById("principal");
  f.addEventListener("submit", function (e) { envoyer(e, f); });
}
