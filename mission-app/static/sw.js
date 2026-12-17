/**
 * sw.js — Service Worker（PWA対応）
 *
 * 戦略：
 *   - HTMLページ (/) はネットワーク優先。オフライン時はキャッシュを返す。
 *   - CSS / JS などの静的アセットはキャッシュ優先。
 *   - API リクエスト (/auth, /goals, /missions, /posts) はキャッシュしない。
 */

const CACHE_NAME = "steply-app-v12";

// インストール時にキャッシュするファイル（アプリシェル）
const APP_SHELL = [
  "/",
  "/static/index.html",
  "/static/manifest.json",
];

// ===== インストール =====
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(APP_SHELL))
  );
  // 新しい SW をすぐにアクティブにする
  self.skipWaiting();
});

// ===== アクティベート =====
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        // 古いバージョンのキャッシュを削除する
        keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

// ===== フェッチ =====
self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // API リクエストおよびユーザーアップロード画像はキャッシュせずにネットワークへ
  if (
    url.pathname.startsWith("/auth") ||
    url.pathname.startsWith("/goals") ||
    url.pathname.startsWith("/missions") ||
    url.pathname.startsWith("/posts") ||
    url.pathname.startsWith("/follows") ||
    url.pathname.startsWith("/admin") ||
    url.pathname.startsWith("/static/uploads/")
  ) {
    return; // デフォルトのネットワークリクエストに任せる
  }

  // HTML・CSS・JS はネットワーク優先（常に最新版を取得し、オフライン時のみキャッシュ）
  const acceptHeader = request.headers.get("accept") || "";
  if (
    request.mode === "navigate" ||
    acceptHeader.includes("text/html") ||
    url.pathname.endsWith(".js") ||
    url.pathname.endsWith(".css")
  ) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.status === 200 && response.type === "basic") {
            const clone = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
          }
          return response;
        })
        .catch(() => caches.match(request).then((c) => c || (acceptHeader.includes("text/html") ? caches.match("/") : undefined)))
    );
    return;
  }

  // 画像・アイコン等はキャッシュ優先、なければネットワーク
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        if (response && response.status === 200 && response.type === "basic") {
          const clone = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
        }
        return response;
      });
    })
  );
});
