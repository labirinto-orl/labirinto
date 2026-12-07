/* Service worker do Labirinto: abre rápido e funciona sem internet. VERSAO é trocada a cada build. */
const VERSAO = "5ecef9d4dd";
const CACHE = "labirinto-" + VERSAO;
const BASICO = ["./", "index.html", "busca.html", "salvos.html", "agenda.html", "sobre.html", "offline.html",
  "assets/app.css", "assets/app.js", "busca.json", "manifest.webmanifest", "icons/icon-192.png", "icons/favicon.svg"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(BASICO)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k.startsWith("labirinto-") && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (req.mode === "navigate") {  // páginas: rede primeiro, cache como reserva
    e.respondWith(fetch(req).then(r => { const copia = r.clone(); caches.open(CACHE).then(c => c.put(req, copia)); return r; })
      .catch(() => caches.match(req).then(r => r || caches.match("offline.html"))));
    return;
  }
  if (url.origin === location.origin || url.host.endsWith("fonts.gstatic.com") || url.host.endsWith("fonts.googleapis.com")) {
    e.respondWith(caches.match(req).then(cacheado => {
      const rede = fetch(req).then(r => { if (r.ok || r.type === "opaque") { const copia = r.clone(); caches.open(CACHE).then(c => c.put(req, copia)); } return r; }).catch(() => cacheado);
      return cacheado || rede;
    }));
  }
});
