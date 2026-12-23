// Keeps one small page on the device (a "service worker"). Opening InsightHub while it is closed then shows
// how to start it, instead of the browser's error page. Everything else always comes fresh from InsightHub.

const FILES = ['off.html', 'js/off.js', 'app.css', 'fonts/figtree-latin.woff2', 'fonts/pixelify-latin.woff2'];
const keep = async () => (await caches.open('insighthub-off')).addAll(FILES);

addEventListener('install', (event) => event.waitUntil(keep()));

addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET' || new URL(request.url).pathname.startsWith('/api/')) return;
  const opens = request.mode === 'navigate';
  if (opens) event.waitUntil(keep().catch(() => {})); // the newest copy, if InsightHub answers
  event.respondWith(fetch(request).catch(async () => (await caches.match(opens ? 'off.html' : request)) ?? Response.error()));
});
