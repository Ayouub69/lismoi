/* Service worker Lis-moi : coquille de l'application en cache, audios hors ligne avec prise en charge des requetes Range. */
const SHELL_CACHE = "lismoi-shell-v1";
const MEDIA_CACHE = "lismoi-media-v1";
const SHELL = ["/", "/static/app.js", "/static/style.css", "/manifest.webmanifest", "/static/icons/icon-192.png", "/static/icons/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("lismoi-shell-") && k !== SHELL_CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

async function rangeResponse(request, cached) {
  const range = request.headers.get("range");
  const blob = await cached.blob();
  const size = blob.size;
  if (!range) {
    return new Response(blob, { status: 200, headers: { "Content-Type": "audio/mpeg", "Content-Length": String(size), "Accept-Ranges": "bytes" } });
  }
  const match = /bytes=(\d*)-(\d*)/.exec(range);
  let start = match && match[1] ? parseInt(match[1], 10) : 0;
  let end = match && match[2] ? parseInt(match[2], 10) : size - 1;
  if (match && !match[1] && match[2]) { start = Math.max(0, size - parseInt(match[2], 10)); end = size - 1; }
  end = Math.min(end, size - 1);
  if (start > end || start >= size) {
    return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${size}` } });
  }
  return new Response(blob.slice(start, end + 1), {
    status: 206,
    headers: {
      "Content-Type": "audio/mpeg",
      "Content-Length": String(end - start + 1),
      "Content-Range": `bytes ${start}-${end}/${size}`,
      "Accept-Ranges": "bytes",
    },
  });
}

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/media/")) {
    event.respondWith((async () => {
      const cache = await caches.open(MEDIA_CACHE);
      const cached = await cache.match(url.pathname);
      if (cached) return rangeResponse(event.request, cached);
      return fetch(event.request);
    })());
    return;
  }

  if (url.pathname.startsWith("/api/")) return;

  if (event.request.mode === "navigate" || SHELL.includes(url.pathname)) {
    event.respondWith((async () => {
      try {
        const fresh = await fetch(event.request);
        if (fresh.ok) { const cache = await caches.open(SHELL_CACHE); cache.put(event.request.mode === "navigate" ? "/" : url.pathname, fresh.clone()); }
        return fresh;
      } catch {
        const cache = await caches.open(SHELL_CACHE);
        return (await cache.match(event.request.mode === "navigate" ? "/" : url.pathname)) || Response.error();
      }
    })());
  }
});
