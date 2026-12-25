/* Service Worker da Bancada Comentada — Modo Offline Completo (Cache API) */
const CACHE_NAME = "bancada-luchm-offline-v1";
const CORE_SHELL = [
  "./",
  "./index.html",
  "./manifest.webmanifest",
  "./icons/icon-192.png",
  "./icons/icon-512.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE_SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Ignorar queries timestamp de cache-busting para servir sempre o arquivo cacheado offline
  const normalizedUrl = url.origin + url.pathname;
  const isDataOrMedia = /\.(json|mp3|txt|epub)$/i.test(url.pathname);

  if (isDataOrMedia) {
    // Network-first quando online, fallback instantâneo para o cache offline
    event.respondWith(
      fetch(req)
        .then((resp) => {
          if (resp && resp.ok && resp.status === 200) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(normalizedUrl, copy));
          }
          return resp;
        })
        .catch(() => caches.match(normalizedUrl).then((r) => r || caches.match(req)))
    );
    return;
  }

  // App shell: stale-while-revalidate / cache fallback
  event.respondWith(
    caches.match(normalizedUrl).then((cached) => {
      const fetchPromise = fetch(req)
        .then((resp) => {
          if (resp && resp.ok && resp.status === 200) {
            const copy = resp.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(normalizedUrl, copy));
          }
          return resp;
        })
        .catch(() => cached);
      return cached || fetchPromise;
    })
  );
});
