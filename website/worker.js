const scope = new URL(self.registration.scope);
const prefix = 'ricettario:' + scope.pathname + ':';
const cacheName = prefix + '__VERSION__';
const files = __FILES__;
const urls = new Map(files.map(([path, hash]) => [new URL(path, scope).href, hash]));

async function verify() {
  if (!(await caches.has(cacheName))) return false;
  const cache = await caches.open(cacheName);
  const keys = new Set((await cache.keys()).map(request => request.url));
  return [...urls.keys()].every(url => keys.has(url));
}

self.addEventListener('install', event => {
  event.waitUntil((async () => {
    try {
      const cache = await caches.open(cacheName);
      for (const [url, expected] of urls) {
        const response = await fetch(url, { cache: 'reload', redirect: 'error' });
        if (!response.ok) throw new Error('Could not cache ' + url);
        const bytes = await response.clone().arrayBuffer();
        const digest = await crypto.subtle.digest('SHA-256', bytes);
        const hash = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
        if (hash !== expected) throw new Error('Asset changed during download: ' + url);
        await cache.put(url, response);
      }
      if (!(await verify())) throw new Error('Cookbook cache is incomplete');
    } catch (error) {
      await caches.delete(cacheName);
      throw error;
    }
  })());
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    if (!(await verify())) return;
    await self.clients.claim();
    for (const key of await caches.keys()) {
      if (key !== cacheName && key.startsWith(prefix)) await caches.delete(key);
    }
  })());
});

self.addEventListener('message', event => {
  if (event.data?.type !== 'offline-status' || !event.ports[0]) return;
  event.waitUntil(verify().catch(() => false).then(complete => event.ports[0].postMessage({ complete })));
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== scope.origin ||
      !url.pathname.startsWith(scope.pathname)) return;
  url.search = '';
  if (event.request.mode === 'navigate') {
    if (url.pathname.endsWith('/index.html')) url.pathname = url.pathname.slice(0, -10);
    if (!urls.has(url.href) && urls.has(url.href + '/')) url.pathname += '/';
  }
  if (!urls.has(url.href)) return;
  event.respondWith((async () => {
    try {
      const cache = await caches.open(cacheName);
      const cached = await cache.match(url.href);
      if (cached) return cached;
    } catch {
      // If the browser clears or blocks storage, use the normal network path.
    }
    return fetch(event.request);
  })());
});
