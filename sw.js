// huji-bus service worker: makes the site installable as an app and lets it open without a connection.
// The network comes first, so a new version or timetable shows up right away. If the network is down,
// or slower than 3 seconds (a bus stop with bad reception), the saved copy answers instead.
const CACHE = 'huji-bus-v3';
const SHELL = [
  './', 'index.html', 'manifest.webmanifest', 'favicon.svg',
  'js/app.js', 'js/engine.js', 'js/schedule.js', 'js/routes.js', 'wasm/sort.wasm', 'data/trips.json', 'data/timetable.bin',
  'vendor/gsap.min.js', 'vendor/pixi.min.mjs', 'vendor/pixi-filters.mjs',
  'icons/icon-192.png', 'icons/icon-512.png', 'icons/icon-maskable-512.png', 'icons/apple-touch-icon.png'
];
const FONT_HOSTS = ['fonts.googleapis.com', 'fonts.gstatic.com'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', (e) => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin && !FONT_HOSTS.includes(url.host)) return;
  e.respondWith(answer(e, req, url));
});

async function answer(e, req, url) {
  const cache = await caches.open(CACHE);
  const hit = await cache.match(req, { ignoreSearch: url.origin === self.location.origin })
    || (req.mode === 'navigate' ? await cache.match('index.html') : undefined);
  // font files never change, so the saved copy is enough
  if (hit && url.host === 'fonts.gstatic.com') return hit;
  const net = fetch(req).then((res) => {
    if (res.ok) cache.put(req, res.clone());
    return res;
  });
  e.waitUntil(net.catch(() => {}));
  if (!hit) return net;
  const slow = new Promise((r) => setTimeout(() => r(hit), 3000));
  return Promise.race([net.catch(() => hit), slow]);
}
