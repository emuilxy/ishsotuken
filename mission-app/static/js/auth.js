/**
 * auth.js — ログイン・新規登録画面
 */

// ===== ログイン画面 =====
function renderLogin() {
  document.getElementById("app").innerHTML = `
    <div class="auth-page">
      <div class="auth-logo">
        <div class="logo-icon">🎯</div>
        <h1>Steply</h1>
        <p>毎日一つの小さな「できた」を作ろう</p>
      </div>

      <div class="card">
        <div class="form-group">
          <label for="login-email">メールアドレス</label>
          <input type="email" id="login-email" placeholder="example@mail.com" />
        </div>
        <div class="form-group">
          <label for="login-password">パスワード</label>
          <input type="password" id="login-password" placeholder="パスワードを入力" />
        </div>
        <div id="login-error" class="error-msg"></div>
        <button class="btn btn-primary mt-8" id="login-btn">ログイン</button>
      </div>

      <p class="auth-switch">
        アカウントをお持ちでない方は
        <a id="go-register">新規登録</a>
      </p>
    </div>
  `;

  document.getElementById("login-btn").addEventListener("click", handleLogin);
  document.getElementById("go-register").addEventListener("click", () => navigate("register"));

  // Enter キーでもログインできるようにする
  ["login-email", "login-password"].forEach((id) => {
    document.getElementById(id).addEventListener("keydown", (e) => {
      if (e.key === "Enter") handleLogin();
    });
  });
}

async function handleLogin() {
  const email    = document.getElementById("login-email").value.trim();
  const password = document.getElementById("login-password").value.trim();
  const errorEl  = document.getElementById("login-error");
  const btn      = document.getElementById("login-btn");

  errorEl.textContent = "";
  if (!email || !password) {
    errorEl.textContent = "メールアドレスとパスワードを入力してください。";
    return;
  }

  btn.disabled = true;
  btn.textContent = "ログイン中...";

  try {
    const { ok, data } = await api("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });

    if (ok) {
      App.currentUser = {
        user_id:  data.user_id,
        username: data.username,
        is_admin: Boolean(data.is_admin),
      };
      showNav(true);
      showToast("ログインしました！", "success");
      navigate("home");
    } else {
      errorEl.textContent = data.error || "ログインに失敗しました。";
    }
  } catch (err) {
    errorEl.textContent = "通信エラーが発生しました。もう一度お試しください。";
  } finally {
    btn.disabled = false;
    btn.textContent = "ログイン";
  }
}

// ===== 新規登録画面 =====
function renderRegister() {
  document.getElementById("app").innerHTML = `
    <div class="auth-page">
      <div class="auth-logo">
        <div class="logo-icon">🎯</div>
        <h1>新規登録</h1>
        <p>アカウントを作成してはじめよう</p>
      </div>

      <div class="card">
        <div class="form-group">
          <label for="reg-username">ユーザー名（30文字以内）</label>
          <input type="text" id="reg-username" placeholder="表示名" maxlength="30" />
        </div>
        <div class="form-group">
          <label for="reg-email">メールアドレス</label>
          <input type="email" id="reg-email" placeholder="example@mail.com" maxlength="254" />
        </div>
        <div class="form-group">
          <label for="reg-password">パスワード（8文字以上）</label>
          <input type="password" id="reg-password" placeholder="8文字以上" minlength="8" maxlength="128" />
        </div>
        <div id="reg-error" class="error-msg"></div>
        <button class="btn btn-primary mt-8" id="reg-btn">登録する</button>
      </div>

      <p class="auth-switch">
        すでにアカウントをお持ちの方は
        <a id="go-login">ログイン</a>
      </p>
    </div>
  `;

  document.getElementById("reg-btn").addEventListener("click", handleRegister);
  document.getElementById("go-login").addEventListener("click", () => navigate("login"));
}

async function handleRegister() {
  const username = document.getElementById("reg-username").value.trim();
  const email    = document.getElementById("reg-email").value.trim();
  const password = document.getElementById("reg-password").value.trim();
  const errorEl  = document.getElementById("reg-error");
  const btn      = document.getElementById("reg-btn");

  errorEl.textContent = "";
  if (!username || !email || !password) {
    errorEl.textContent = "全ての項目を入力してください。";
    return;
  }

  btn.disabled = true;
  btn.textContent = "登録中...";

  try {
    const { ok, data } = await api("/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, email, password }),
    });

    if (ok) {
      App.currentUser = {
        user_id:  data.user_id,
        username: data.username,
        is_admin: Boolean(data.is_admin),
      };
      showNav(true);
      showToast("登録が完了しました！", "success");
      navigate("home");
    } else {
      errorEl.textContent = data.error || "登録に失敗しました。";
    }
  } catch (err) {
    errorEl.textContent = "通信エラーが発生しました。もう一度お試しください。";
  } finally {
    btn.disabled = false;
    btn.textContent = "登録する";
  }
}

// ===== プロフィール画面（管理者ボタン・ログアウト・退会含む） =====
function renderProfile() {
  const user = App.currentUser;
  const adminBadgeHtml = user.is_admin
    ? `<div style="margin-top:6px;"><span class="badge-admin">🛡️ 管理者アカウント</span></div>`
    : "";
  const adminBtnHtml = user.is_admin
    ? `<button class="btn btn-primary" id="admin-panel-btn" style="margin-bottom:12px;">🛡️ 管理者ダッシュボードを開く</button>`
    : "";

  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <span class="page-title">👤 プロフィール</span>
      </div>

      <div class="card text-center" style="margin-bottom:16px;">
        <div style="font-size:3rem; margin-bottom:8px;">👤</div>
        <div style="font-size:1.2rem; font-weight:700;">${escapeHtml(user.username)}</div>
        ${adminBadgeHtml}
      </div>

      <div class="profile-stats" id="profile-stats">
        <div class="stat-card">
          <div class="stat-value" id="stat-total" style="color:var(--color-green-text);">—</div>
          <div class="stat-label" style="color:var(--color-green-text); font-weight:600;">総達成数</div>
        </div>
        <div class="stat-card">
          <div class="stat-value" id="stat-streak" style="color:var(--color-yellow-text);">—</div>
          <div class="stat-label" style="color:var(--color-yellow-text); font-weight:600;">🔥 連続達成日数</div>
        </div>
      </div>

      ${adminBtnHtml}
      <button class="btn btn-outline" id="follow-manage-btn">👥 フォロー管理</button>
      <button class="btn btn-outline mt-16" id="logout-btn">ログアウト</button>
      <button class="btn btn-danger mt-16" id="delete-account-btn" style="opacity:0.9;">退会（アカウント削除）</button>
    </div>
  `;

  if (user.is_admin) {
    document.getElementById("admin-panel-btn").addEventListener("click", () => navigate("admin"));
  }
  document.getElementById("follow-manage-btn").addEventListener("click", () => navigate("follow"));
  document.getElementById("logout-btn").addEventListener("click", handleLogout);
  document.getElementById("delete-account-btn").addEventListener("click", handleDeleteAccount);
  loadProfileStats();
}

async function loadProfileStats() {
  const { ok, data } = await api("/missions/history");
  if (!ok) return;
  // ページ遷移で要素が消えている場合は何もしない
  const totalEl  = document.getElementById("stat-total");
  const streakEl = document.getElementById("stat-streak");
  if (!totalEl || !streakEl) return;
  totalEl.textContent  = data.missions.length;
  streakEl.textContent = data.streak;
}

async function handleLogout() {
  await api("/auth/logout", { method: "POST" });
  App.currentUser = null;
  showNav(false);
  showToast("ログアウトしました。");
  navigate("login");
}

async function handleDeleteAccount() {
  const confirmed = await showConfirm(
    "本当に退会しますか？",
    "アカウント・目標・達成履歴・投稿・画像がすべて完全に削除されます。この操作は取り消せません。"
  );
  if (!confirmed) return;

  const { ok, data } = await api("/auth/account", { method: "DELETE" });
  if (ok) {
    App.currentUser = null;
    showNav(false);
    showToast("退会が完了しました。ご利用ありがとうございました。", "success");
    navigate("login");
  } else {
    showToast(data.error || "退会処理に失敗しました。", "error");
  }
}

// ===== ユーティリティ =====
// escapeHtml() は app.js で定義済み
