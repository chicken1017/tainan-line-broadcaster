const CACHE = "tainan-line-v1";
const SHELL = ["/pwa/offline.html", "/pwa/icon-192.png", "/pwa/icon-512.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

// 只處理頁面導覽：離線時顯示提示頁；API / WebSocket / 串流一律走網路
self.addEventListener("fetch", (e) => {
  if (e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).catch(() => caches.match("/pwa/offline.html")));
  }
});
