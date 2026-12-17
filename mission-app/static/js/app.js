/**
 * app.js — アプリ全体の共通処理・画面ルーティング
 *
 * 画面は #app の中に innerHTML で差し替えることで実現する（SPA方式）。
 * ボトムナビゲーションのタブ切り替えで各ページ関数を呼ぶ。
 */

// ===== 状態管理 =====
const App = {
  currentUser: null,   // { user_id, username } または null
  currentPage: null,   // 現在表示中のページ名
};

// ===== ユーティリティ =====

/**
 * XSS対策: HTML 特殊文字をエスケープする。
 * app.js で定義することで全JSファイルから使えるようにする。
 * @param {string} str
 * @returns {string}
 */
function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// ===== API ヘルパー =====

/**
 * JSON を送受信するシンプルな fetch ラッパー。
 * - X-Requested-With ヘッダで CSRF 対策（カスタムヘッダ検証）
 * - 401 受信時は自動でログイン画面へ遷移
 * - オフライン等で fetch 自体が失敗した場合もエラーオブジェクトを返す
 * @param {string} url
 * @param {object} options fetch オプション（省略可）
 * @returns {Promise<{ok: boolean, status: number, data: any}>}
 */
async function api(url, options = {}) {
  const defaults = {
    headers: {
      "Content-Type": "application/json",
      "X-Requested-With": "XMLHttpRequest",   // CSRF対策：カスタムヘッダ
    },
    credentials: "same-origin",
  };

  // multipart/form-data のときは Content-Type を自動設定させるために除去する
  // ただし X-Requested-With は残す
  if (options.body instanceof FormData) {
    delete defaults.headers["Content-Type"];
  }

  // options.headers がある場合はマージする（上書きではなく結合）
  const mergedHeaders = { ...defaults.headers, ...(options.headers || {}) };
  const fetchOptions  = { ...defaults, ...options, headers: mergedHeaders };

  try {
    const res  = await fetch(url, fetchOptions);
    const data = await res.json().catch(() => ({}));

    // 認証切れ（セッション期限切れ等）の場合はログイン画面へ
    if (res.status === 401 && !url.startsWith("/auth/")) {
      App.currentUser = null;
      showNav(false);
      navigate("login");
      return { ok: false, status: 401, data: { error: "セッションが切れました。再ログインしてください。" } };
    }

    return { ok: res.ok, status: res.status, data };

  } catch (err) {
    // オフライン・ネットワーク切断時
    console.warn("通信エラー:", err);
    showToast("通信に失敗しました。接続を確認してください。", "error");
    return { ok: false, status: 0, data: { error: "通信に失敗しました。" } };
  }
}

// ===== トースト通知 =====

/**
 * 画面下部にトースト通知を表示する。
 * @param {string} message 表示するメッセージ
 * @param {'success'|'error'|''} type スタイル種別
 */
function showToast(message, type = "") {
  const toast = document.getElementById("toast");
  toast.textContent = message;
  toast.className   = `toast ${type}`;
  toast.classList.remove("hidden");
  setTimeout(() => toast.classList.add("hidden"), 2500);
}

// ===== ページ描画 =====

/**
 * 指定したページ名の描画関数を呼ぶ。
 * @param {string} page ページ名（home / goals / history / feed / profile / login / register）
 */
function navigate(page) {
  App.currentPage = page;

  // ナビゲーションのアクティブ状態を更新
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.page === page);
  });

  // 各ページ描画関数を呼ぶ（各 JS ファイルで定義）
  switch (page) {
    case "home":     renderHome();     break;
    case "goals":    renderGoals();    break;
    case "history":  renderHistory();  break;
    case "feed":     renderFeed();     break;
    case "profile":  renderProfile();  break;
    case "follow":   renderFollow();   break;
    case "admin":    renderAdmin();    break;
    case "login":    renderLogin();    break;
    case "register": renderRegister(); break;
    default:         renderHome();
  }
}

// ===== ボトムナビゲーション =====
document.getElementById("bottom-nav").addEventListener("click", (e) => {
  const btn = e.target.closest(".nav-btn");
  if (!btn) return;
  navigate(btn.dataset.page);
});

// ===== 初期化 =====

/**
 * アプリ起動時の処理。ログイン状態を確認して適切な画面を表示する。
 */
async function initApp() {
  const { ok, data } = await api("/auth/me");
  if (ok && data.logged_in) {
    App.currentUser = {
      user_id:  data.user_id,
      username: data.username,
      is_admin: Boolean(data.is_admin),
    };
    showNav(true);
    navigate("home");
  } else {
    showNav(false);
    navigate("login");
  }
}

/**
 * ボトムナビゲーションの表示・非表示を切り替える。
 * @param {boolean} show 表示する場合 true
 */
function showNav(show) {
  const nav = document.getElementById("bottom-nav");
  if (show) {
    nav.classList.remove("hidden");
  } else {
    nav.classList.add("hidden");
  }
}

// PWA の Service Worker を登録する（updateViaCache: "none" で常に最新SWを確認）
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" }).catch((err) => {
      console.warn("Service Worker 登録失敗:", err);
    });
  });
}

// アプリ起動
initApp();

// ===== カスタム確認ダイアログ =====

/**
 * ネイティブの confirm() の代わりに使うカスタムダイアログ。
 * @param {string} title    タイトル
 * @param {string} message  本文
 * @param {string} okLabel  OKボタンのラベル（デフォルト：「削除する」）
 * @returns {Promise<boolean>} OKなら true、キャンセルなら false
 */
function showConfirm(title, message, okLabel = "削除する") {
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "dialog-overlay";
    overlay.innerHTML = `
      <div class="dialog-box">
        <div class="dialog-title">${escapeHtml(title)}</div>
        <div class="dialog-msg">${escapeHtml(message)}</div>
        <div class="dialog-actions">
          <button class="btn btn-outline" id="dialog-cancel">キャンセル</button>
          <button class="btn btn-danger" id="dialog-ok" style="background:var(--color-error);color:#fff;border:none;">
            ${escapeHtml(okLabel)}
          </button>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    overlay.querySelector("#dialog-ok").addEventListener("click", () => {
      overlay.remove();
      resolve(true);
    });
    overlay.querySelector("#dialog-cancel").addEventListener("click", () => {
      overlay.remove();
      resolve(false);
    });
  });
}