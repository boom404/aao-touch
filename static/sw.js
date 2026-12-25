/* aao-touch service worker — makes the touch deck installable and lets the app shell
 * load even when the PC backend is briefly unreachable.
 *
 * Strategy: network-first for same-origin GETs (so CSS/JS/profile edits show on reload
 * whenever the PC is reachable), falling back to the cached copy when the network fails.
 * The live data path is the WebSocket (/ws) — not HTTP — so it is untouched by this SW.
 *
 * Bump CACHE_VERSION whenever the shell files below change to evict the old cache.
 */
"use strict";

const CACHE_VERSION = "aao-touch-v11";
const SHELL = [
  "/",
  "/static/index.html",
  "/static/app.js",
  "/static/styles.css",
  "/manifest.webmanifest",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
  "/static/icons/icon-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE_VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  // Only handle same-origin HTTP GETs; leave WebSocket, POSTs and cross-origin alone.
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  event.respondWith(
    fetch(req)
      .then((response) => {
        // Refresh the cached copy on every successful fetch (best-effort).
        if (response && response.ok) {
          const clone = response.clone();
          caches.open(CACHE_VERSION).then((cache) => cache.put(req, clone));
        }
        return response;
      })
      .catch(() =>
        caches.match(req).then((cached) => cached || caches.match("/static/index.html"))
      )
  );
});
