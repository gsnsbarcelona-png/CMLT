// Service worker minimo: hace la app instalable (PWA) y permite abrir la
// interfaz sin conexion. Solo toca la interfaz (SHELL); la API, las imagenes
// y /login van siempre directos al servidor.
//
// - La cache lleva la version del commit (el servidor la sustituye al servir
//   /sw.js), asi cada despliegue instala una cache nueva y borra la vieja.
// - La cache solo se llena al instalar: nunca se mezcla un index.html de un
//   despliegue con un app.js de otro dentro de la cache.
// - Si la pagina se abrio desde la cache (red lenta: Render durmiendo, >3 s),
//   el resto de la interfaz de esa carga tambien sale de la cache, para no
//   combinar un index.html viejo con un app.js nuevo.
// - Un 5xx del servidor no reemplaza a la copia buena: se usa la cacheada.
const CACHE = "tweet-automation-__APP_VERSION__";
const NETWORK_TIMEOUT_MS = 3000;
const SHELL = ["/", "/static/app.js", "/static/styles.css", "/static/manifest.webmanifest"];

let pageFromCache = false;

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(SHELL.map((path) => new Request(path, { cache: "reload" }))))
      .catch(() => {}) // sin sesión "/" redirige a /login: no bloquea la instalación
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  // Al cerrar sesion la app pide borrar la copia de la interfaz.
  if (event.data === "clear-cache") {
    event.waitUntil(caches.keys().then((keys) => Promise.all(keys.map((k) => caches.delete(k)))));
  }
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin || !SHELL.includes(url.pathname)) {
    return;
  }
  event.respondWith(serve(event.request, url.pathname));
});

function fromNetwork(request) {
  // cache: "no-cache" evita que la cache HTTP del navegador sirva un app.js viejo.
  return fetch(request, { cache: "no-cache" }).then((res) => {
    if (!res.ok || res.redirected) throw new Error("respuesta no usable");
    return res;
  });
}

async function serve(request, path) {
  const cached = await caches.match(path);
  if (!cached) return fetch(request);

  if (request.mode !== "navigate") {
    if (pageFromCache) return cached;
    return fromNetwork(request).catch(() => cached);
  }

  // Navegacion: red primero, pero sin esperar mas de NETWORK_TIMEOUT_MS.
  // Un redirect (sesion caducada -> /login) se respeta tal cual; en una
  // navegacion llega como "opaqueredirect" y el navegador lo sigue.
  const network = fetch(request, { cache: "no-cache" });
  const timeout = new Promise((resolve) => setTimeout(() => resolve(null), NETWORK_TIMEOUT_MS));
  const first = await Promise.race([network.catch(() => null), timeout]);
  if (first && (first.ok || first.redirected || first.type === "opaqueredirect")) {
    pageFromCache = false;
    return first;
  }
  pageFromCache = true;
  return cached;
}
