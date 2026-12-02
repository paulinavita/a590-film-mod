// Offline cache so the app works at the wedding with no signal.
const CACHE = 'canonmod-v2';
const FILES = [
  './', 'index.html', 'css/style.css', 'recipes.json', 'manifest.webmanifest',
  'js/main.js', 'js/render.js', 'js/film.js', 'js/exif.js', 'js/roll.js',
  'frames/wedding.png', 'frames/wedding-simple.png',
];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((keys) =>
    Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
});
// network first (so edits show up), cache as fallback when offline
self.addEventListener('fetch', (e) => {
  e.respondWith(
    fetch(e.request)
      .then((res) => {
        const copy = res.clone();   // clone now, before the page consumes the body
        if (e.request.method === 'GET' && res.ok) caches.open(CACHE).then((c) => c.put(e.request, copy));
        return res;
      })
      .catch(() => caches.match(e.request)),
  );
});
