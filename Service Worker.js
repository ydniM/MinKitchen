// Always loads the newest files, and keeps a copy of each one for when there's no connection
// (or a very slow one, or GitHub answers with an error). The kitchen itself is never in here: Kitchen.js looks after that.
const FILES = ['./', 'Kitchen.css', 'Kitchen.js', 'QR Code.js', 'Food.svg', 'Sansita.woff2', 'Hanken Grotesk.woff2',
  'Manifest.json', 'Icon-192.png', 'Icon-512.png'];
self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(caches.open('minkitchen').then((saved) => saved.addAll(FILES.map((f) => new Request(f, { cache: 'no-cache' })))));
});
self.addEventListener('activate', (event) => event.waitUntil(Promise.all([self.clients.claim(),
  caches.open('minkitchen').then((saved) => saved.delete('Vollkorn.woff2'))])));
self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET' || !request.url.startsWith(self.registration.scope)) return;
  const url = request.url.split('#')[0];
  const fresh = (async () => {
    // Asks GitHub whether the file changed, instead of reusing a copy up to 10 minutes old.
    const answer = await fetch(url, { cache: 'no-cache', redirect: request.redirect });
    if (answer.ok) await (await caches.open('minkitchen')).put(url, answer.clone());
    return answer;
  })();
  event.waitUntil(fresh.catch(() => {}));
  event.respondWith((async () => {
    let answer;
    const slow = new Promise((resolve) => setTimeout(resolve, 5000));
    try {
      answer = await Promise.race([fresh, slow]);
      if (answer && answer.ok) return answer;
    } catch (error) { /* no connection */ }
    return await (await caches.open('minkitchen')).match(url, { ignoreSearch: true }) || answer || fresh;
  })());
});
// Finishes a save for a window that's closing.
self.addEventListener('message', (event) => event.waitUntil(fetch(event.data.url, event.data.options).catch(() => {})));
