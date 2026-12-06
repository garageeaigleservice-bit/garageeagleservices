/* EAGLE SERVICES — service worker : coque applicative en cache (les données API restent toujours en réseau) */
const V = 'eagle-shell-v3';
const SHELL = ['/', '/static/css/app.css', '/static/js/core.js', '/static/js/charts.js', '/static/js/ui.js', '/static/js/pages_a.js', '/static/js/pages_b.js',
  '/static/js/pages_c.js', '/static/js/pages_d.js', '/static/js/pages_e.js', '/static/js/app.js', '/static/img/logo.png', '/static/img/logo-192.png', '/manifest.webmanifest'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(V).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== V).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  if (u.pathname.startsWith('/api/') || u.pathname.startsWith('/files/') || u.pathname.startsWith('/s/') || u.pathname.startsWith('/v/')) return; // jamais en cache
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const c = r.clone(); caches.open(V).then((x) => x.put(e.request, c)); } return r; }).catch(() => caches.match(e.request, { ignoreSearch: true }).then((m) => m || caches.match('/'))));
});
