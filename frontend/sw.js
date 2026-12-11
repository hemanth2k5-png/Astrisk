// Offline shell. Network first, so a new release is picked up as soon as the
// phone is online; the cache is only a fallback for no-signal moments.
// API and sign-in calls (other origins) are never cached, and neither is config.json (the app keeps
// its own copy). The index page stands in only for page loads, never for a script or data file.
const CACHE = 'astrisk-shell-v8';
const SHELL = [
  './', 'index.html', 'css/app.css', 'manifest.webmanifest',
  'js/app.js', 'js/api.js', 'js/auth.js', 'js/errors.js', 'js/drafts.js', 'js/money.js', 'js/share.js', 'js/ui.js',
  'js/views/login.js', 'js/views/history.js', 'js/views/form.js', 'js/views/detail.js', 'js/views/call.js',
  'js/views/admin/shell.js', 'js/views/admin/bills.js', 'js/views/admin/summary.js', 'js/views/admin/export.js',
  'js/views/admin/workers.js', 'js/views/admin/enrol.js',
  'icons/icon.svg',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.endsWith('/config.json')) return;
  event.respondWith(
    fetch(request)
      .then((res) => {
        if (res.ok) {
          const copy = res.clone();
          caches.open(CACHE).then((c) => c.put(request, copy));
        }
        return res;
      })
      .catch(() =>
        caches.match(request).then((hit) => hit || (request.mode === 'navigate' ? caches.match('index.html') : Response.error())),
      ),
  );
});
