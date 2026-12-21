/* 굿바이 2026 · 웰컴 2027 — Service Worker (PWA + Web Push) */
var CACHE_NAME = "welcome-2027-v1";
var CORE_ASSETS = [
  "./",
  "./index.html",
  "./manifest.json",
  "./icon-192.png",
  "./icon-512.png",
  "./apple-touch-icon.png"
];

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(function (cache) {
        return Promise.all(CORE_ASSETS.map(function (url) {
          return cache.add(url).catch(function () {});
        }));
      })
      .then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys()
      .then(function (keys) {
        return Promise.all(keys.filter(function (k) { return k !== CACHE_NAME; }).map(function (k) {
          return caches.delete(k);
        }));
      })
      .then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (event) {
  var req = event.request;
  if (req.method !== "GET") return;
  var url;
  try { url = new URL(req.url); } catch (e) { return; }
  // API 요청은 캐시 금지 — 항상 네트워크로 그대로 보낸다.
  if (url.pathname.indexOf("/api/") === 0 || url.origin !== self.location.origin) return;

  event.respondWith(
    fetch(req)
      .then(function (res) {
        if (res && res.ok && res.type === "basic") {
          var copy = res.clone();
          caches.open(CACHE_NAME).then(function (cache) { cache.put(req, copy); }).catch(function () {});
        }
        return res;
      })
      .catch(function () {
        return caches.match(req).then(function (hit) {
          if (hit) return hit;
          if (req.mode === "navigate") return caches.match("./index.html");
          return Response.error();
        });
      })
  );
});

self.addEventListener("push", function (event) {
  var data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    var text = "";
    try { text = event.data ? event.data.text() : ""; } catch (e2) {}
    data = { title: "🎆 새 메시지가 도착했어요!", body: text };
  }
  var title = data.title || "🎆 새 메시지가 도착했어요!";
  var options = {
    body: data.body || "누군가 내 2026·2027 타임캡슐에 한마디를 남겼어요 · 1월 1일 0시에 열려요!",
    icon: data.icon || "./icon-192.png",
    badge: "./icon-192.png",
    tag: data.tag || "welcome-2027",
    renotify: true,
    data: { url: data.url || "./" }
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", function (event) {
  event.notification.close();
  var target = (event.notification.data && event.notification.data.url) || "./";
  event.waitUntil(
    (function () {
      var targetUrl;
      try { targetUrl = new URL(target, self.location.origin).href; } catch (e) { targetUrl = self.location.origin + "/"; }
      var baseUrl = targetUrl.split("?")[0];
      return self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(function (winList) {
        for (var i = 0; i < winList.length; i++) {
          var client = winList[i];
          if (client.url === targetUrl || client.url.split("?")[0] === baseUrl) {
            return Promise.resolve()
              .then(function () {
                if ("navigate" in client) return client.navigate(targetUrl).catch(function () {});
              })
              .then(function () {
                if ("focus" in client) return client.focus().catch(function () {});
              });
          }
        }
        if (self.clients.openWindow) return self.clients.openWindow(targetUrl);
      });
    })()
  );
});
