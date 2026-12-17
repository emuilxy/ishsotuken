/**
 * admin.js — 管理者専用ダッシュボード（統計・通報管理・全投稿管理・ユーザー管理）
 */

let adminActiveTab = "reports";
let adminPostQuery = "";
let adminUserQuery = "";

function renderAdmin() {
  if (!App.currentUser || !App.currentUser.is_admin) {
    showToast("管理者権限が必要です。", "error");
    navigate("home");
    return;
  }

  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <button class="btn btn-outline btn-sm" id="admin-back-btn">← 戻る</button>
        <span class="page-title">🛡️ 管理者ダッシュボード</span>
      </div>

      <!-- 全体統計サマリー -->
      <div id="admin-summary-area"><div class="spinner"></div></div>

      <!-- 管理タブ切替 -->
      <div class="feed-tabs mt-16">
        <button class="feed-tab ${adminActiveTab === "reports" ? "active" : ""}" data-tab="reports" id="tab-admin-reports">
          🚩 通報管理
        </button>
        <button class="feed-tab ${adminActiveTab === "posts" ? "active" : ""}" data-tab="posts" id="tab-admin-posts">
          📝 全投稿
        </button>
        <button class="feed-tab ${adminActiveTab === "users" ? "active" : ""}" data-tab="users" id="tab-admin-users">
          👥 ユーザー
        </button>
      </div>

      <div id="admin-tab-content"><div class="spinner"></div></div>
    </div>
  `;

  document.getElementById("admin-back-btn").addEventListener("click", () => navigate("profile"));

  document.querySelectorAll(".feed-tab[data-tab]").forEach((tab) => {
    tab.addEventListener("click", () => {
      adminActiveTab = tab.dataset.tab;
      document.querySelectorAll(".feed-tab[data-tab]").forEach((t) =>
        t.classList.toggle("active", t.dataset.tab === adminActiveTab)
      );
      loadAdminActiveTab();
    });
  });

  loadAdminSummary();
  loadAdminActiveTab();
}

async function loadAdminSummary() {
  const area = document.getElementById("admin-summary-area");
  if (!area) return;

  const { ok, status, data } = await api("/admin/summary");
  if (!ok) {
    if (status === 403) {
      App.currentUser.is_admin = false;
      showToast("管理者権限がありません。", "error");
      navigate("home");
      return;
    }
    area.innerHTML = `<p class="error-msg">統計情報の取得に失敗しました。</p>`;
    return;
  }

  const mb = (data.total_image_bytes / (1024 * 1024)).toFixed(1);
  const reportAlertClass = data.open_reports_count > 0 ? "has-alert" : "";

  const reportTabBtn = document.getElementById("tab-admin-reports");
  if (reportTabBtn) {
    reportTabBtn.textContent = data.open_reports_count > 0
      ? `🚩 通報 (${data.open_reports_count})`
      : "🚩 通報管理";
  }

  area.innerHTML = `
    <div class="admin-stats-grid">
      <div class="admin-stat-box">
        <div class="admin-stat-val" style="color:var(--color-primary-dk);">${data.total_users}</div>
        <div class="admin-stat-lbl">👥 総ユーザー（管理者 ${data.admin_users}）</div>
      </div>
      <div class="admin-stat-box ${reportAlertClass}">
        <div class="admin-stat-val" style="color:${data.open_reports_count > 0 ? "var(--color-error)" : "var(--color-green-text)"};">
          ${data.open_reports_count}
        </div>
        <div class="admin-stat-lbl">🚩 未対応の通報</div>
      </div>
      <div class="admin-stat-box">
        <div class="admin-stat-val" style="color:var(--color-green-text);">${data.total_completed_missions}</div>
        <div class="admin-stat-lbl">✅ 総達成ミッション</div>
      </div>
      <div class="admin-stat-box">
        <div class="admin-stat-val" style="color:var(--color-yellow-text);">${data.active_goals} / ${data.total_goals}</div>
        <div class="admin-stat-lbl">🎯 進行中 / 総目標数</div>
      </div>
      <div class="admin-stat-box">
        <div class="admin-stat-val" style="color:var(--color-primary);">${data.total_posts}</div>
        <div class="admin-stat-lbl">🌟 投稿数（画像 ${mb}MB）</div>
      </div>
      <div class="admin-stat-box">
        <div class="admin-stat-val" style="color:var(--color-yellow-text);">${data.today_ai_generations}</div>
        <div class="admin-stat-lbl">🤖 本日のAI生成（再生成 ${data.today_ai_regenerations}）</div>
      </div>
    </div>
  `;
}

function loadAdminActiveTab() {
  const container = document.getElementById("admin-tab-content");
  if (!container) return;
  container.innerHTML = `<div class="spinner"></div>`;

  if (adminActiveTab === "reports") {
    loadAdminReports(container);
  } else if (adminActiveTab === "posts") {
    renderAdminPostsTab(container);
  } else if (adminActiveTab === "users") {
    renderAdminUsersTab(container);
  }
}

// ===== ① 通報管理タブ =====
async function loadAdminReports(container) {
  const { ok, data } = await api("/admin/reports");
  if (!ok) {
    container.innerHTML = `<p class="error-msg">通報一覧の取得に失敗しました。</p>`;
    return;
  }

  if (data.length === 0) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">✅</div>
        <p>現在、未対応の通報はありません。</p>
      </div>`;
    return;
  }

  container.innerHTML = data.map((p) => {
    const imageHtml = p.image_path
      ? `<img class="post-image" src="/static/${escapeHtml(p.image_path)}" alt="投稿画像" />`
      : "";
    const reasonsHtml = (p.reports || []).map((r) => `
      <div class="report-reason-item">
        <strong>${escapeHtml(r.reporter_username)}</strong>：${escapeHtml(r.reason)}
        <span class="card-sub" style="font-size:0.74rem; margin-left:6px;">(${escapeHtml((r.created_at || "").slice(5, 16))})</span>
      </div>
    `).join("");

    return `
      <div class="card post-card" id="admin-report-card-${p.id}" style="border-left:4px solid var(--color-error);">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
          <span class="badge-report">🚩 通報 ${p.report_count}件</span>
          <span class="card-sub" style="font-size:0.78rem;">投稿ID: #${p.id}</span>
        </div>
        <div class="post-meta">
          投稿者：<strong>${escapeHtml(p.author_username)}</strong>（${escapeHtml(p.author_email)}）
          <br>目標：${escapeHtml(p.goal_title)} ｜ ${escapeHtml((p.created_at || "").slice(0, 16))}
        </div>
        <div class="mission-content" style="background:var(--color-green-bg); color:var(--color-green-text); font-weight:600; padding:8px 10px; border-radius:8px;">
          ✅ ${escapeHtml(p.mission_content)}
        </div>
        ${imageHtml}
        ${p.comment ? `<div style="margin-top:6px; font-size:0.92rem;">${escapeHtml(p.comment)}</div>` : ""}

        <div class="report-reasons-box">
          <div style="font-size:0.78rem; font-weight:700; color:var(--color-error); margin-bottom:4px;">届いている通報理由：</div>
          ${reasonsHtml}
        </div>

        <div class="action-row" style="margin-top:10px;">
          <button class="btn btn-outline btn-sm admin-dismiss-report-btn" data-id="${p.id}">
            ✔ 問題なし（却下）
          </button>
          <button class="btn btn-danger btn-sm admin-force-del-post-btn" data-id="${p.id}" style="margin-left:auto;">
            🗑️ 投稿・画像を強制削除
          </button>
        </div>
      </div>
    `;
  }).join("");

  container.querySelectorAll(".admin-dismiss-report-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleDismissReports(Number(btn.dataset.id)));
  });
  container.querySelectorAll(".admin-force-del-post-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleAdminDeletePost(Number(btn.dataset.id)));
  });
}

async function handleDismissReports(postId) {
  const { ok, data } = await api(`/admin/posts/${postId}/dismiss-reports`, { method: "POST" });
  if (ok) {
    showToast(data.message || "通報を却下しました。", "success");
    loadAdminSummary();
    loadAdminActiveTab();
  } else {
    showToast(data.error || "操作に失敗しました。", "error");
  }
}

async function handleAdminDeletePost(postId) {
  const confirmed = await showConfirm(
    "管理者権限でこの投稿を削除しますか？",
    "投稿本文・添付画像・リアクション・関連通報がすべて完全に削除されます。",
    "強制削除する"
  );
  if (!confirmed) return;

  const { ok, data } = await api(`/admin/posts/${postId}`, { method: "DELETE" });
  if (ok) {
    showToast(data.message || "投稿を削除しました。", "success");
    loadAdminSummary();
    loadAdminActiveTab();
  } else {
    showToast(data.error || "削除に失敗しました。", "error");
  }
}

// ===== ② 全投稿管理タブ =====
function renderAdminPostsTab(container) {
  container.innerHTML = `
    <div class="card">
      <div style="display:flex; gap:8px;">
        <input type="text" id="admin-post-search" value="${escapeHtml(adminPostQuery)}" maxlength="50"
          placeholder="ユーザー名・目標・コメントで検索..."
          style="flex:1; padding:9px 12px; border:1.5px solid var(--color-border); border-radius:8px; font-size:0.92rem;" />
        <button class="btn btn-primary btn-sm" id="admin-post-search-btn">検索</button>
      </div>
    </div>
    <div id="admin-posts-list"><div class="spinner"></div></div>
  `;

  const input = document.getElementById("admin-post-search");
  const trigger = () => {
    adminPostQuery = input.value.trim();
    fetchAdminPostsList();
  };
  document.getElementById("admin-post-search-btn").addEventListener("click", trigger);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") trigger(); });

  fetchAdminPostsList();
}

async function fetchAdminPostsList() {
  const listEl = document.getElementById("admin-posts-list");
  if (!listEl) return;
  listEl.innerHTML = `<div class="spinner"></div>`;

  const url = adminPostQuery
    ? `/admin/posts?q=${encodeURIComponent(adminPostQuery)}`
    : "/admin/posts";
  const { ok, data } = await api(url);

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">投稿一覧の取得に失敗しました。</p>`;
    return;
  }
  if (data.length === 0) {
    listEl.innerHTML = `<div class="empty-state"><p>該当する投稿がありません。</p></div>`;
    return;
  }

  listEl.innerHTML = data.map((p) => {
    const imageHtml = p.image_path
      ? `<img class="post-image" src="/static/${escapeHtml(p.image_path)}" alt="投稿画像" />`
      : "";
    const repBadge = p.open_report_count > 0
      ? `<span class="badge-report" style="margin-left:6px;">🚩 通報 ${p.open_report_count}</span>`
      : "";

    return `
      <div class="card post-card">
        <div class="post-meta">
          <strong>${escapeHtml(p.username)}</strong>（${escapeHtml(p.email)}）${repBadge}
          <span style="float:right;">${escapeHtml((p.created_at || "").slice(0, 16))}</span>
        </div>
        <div class="card-sub" style="margin-bottom:4px;">目標：${escapeHtml(p.goal_title)}</div>
        <div class="mission-content" style="background:var(--color-green-bg); color:var(--color-green-text); font-weight:600; padding:8px 10px; border-radius:8px;">
          ✅ ${escapeHtml(p.mission_content)}
        </div>
        ${imageHtml}
        ${p.comment ? `<div style="margin-top:6px; font-size:0.92rem;">${escapeHtml(p.comment)}</div>` : ""}
        <div class="post-actions">
          <span class="card-sub">❤️ ${p.reaction_count} ｜ ID: #${p.id}</span>
          <button class="btn btn-danger btn-sm admin-force-del-post-btn" data-id="${p.id}">🗑️ 強制削除</button>
        </div>
      </div>
    `;
  }).join("");

  listEl.querySelectorAll(".admin-force-del-post-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleAdminDeletePost(Number(btn.dataset.id)));
  });
}

// ===== ③ ユーザー管理タブ =====
function renderAdminUsersTab(container) {
  container.innerHTML = `
    <div class="card">
      <div style="display:flex; gap:8px;">
        <input type="text" id="admin-user-search" value="${escapeHtml(adminUserQuery)}" maxlength="50"
          placeholder="ユーザー名・メールアドレスで検索..."
          style="flex:1; padding:9px 12px; border:1.5px solid var(--color-border); border-radius:8px; font-size:0.92rem;" />
        <button class="btn btn-primary btn-sm" id="admin-user-search-btn">検索</button>
      </div>
    </div>
    <div id="admin-users-list"><div class="spinner"></div></div>
  `;

  const input = document.getElementById("admin-user-search");
  const trigger = () => {
    adminUserQuery = input.value.trim();
    fetchAdminUsersList();
  };
  document.getElementById("admin-user-search-btn").addEventListener("click", trigger);
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") trigger(); });

  fetchAdminUsersList();
}

async function fetchAdminUsersList() {
  const listEl = document.getElementById("admin-users-list");
  if (!listEl) return;
  listEl.innerHTML = `<div class="spinner"></div>`;

  const url = adminUserQuery
    ? `/admin/users?q=${encodeURIComponent(adminUserQuery)}`
    : "/admin/users";
  const { ok, data } = await api(url);

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">ユーザー一覧の取得に失敗しました。</p>`;
    return;
  }
  if (data.length === 0) {
    listEl.innerHTML = `<div class="empty-state"><p>該当するユーザーがいません。</p></div>`;
    return;
  }

  const myId = App.currentUser ? App.currentUser.user_id : null;

  listEl.innerHTML = data.map((u) => {
    const isSelf = u.id === myId;
    const roleBadge = u.is_env_admin
      ? `<span class="badge-admin">🛡️ 固定管理者</span>`
      : (u.is_admin ? `<span class="badge-admin">🛡️ 管理者</span>` : "");

    const controlsHtml = (isSelf || u.is_env_admin)
      ? `<span class="card-sub" style="font-size:0.78rem;">${isSelf ? "（ログイン中の自分）" : "（ADMIN_EMAILS 保護対象）"}</span>`
      : `
        <div class="action-row" style="margin-top:8px;">
          <button class="btn btn-outline btn-sm admin-toggle-role-btn" data-id="${u.id}">
            ${u.is_admin ? "管理者権限を解除" : "🛡️ 管理者にする"}
          </button>
          <button class="btn btn-danger btn-sm admin-force-del-user-btn" data-id="${u.id}" data-name="${escapeHtml(u.username)}" style="margin-left:auto;">
            🗑️ アカウント強制削除
          </button>
        </div>
      `;

    return `
      <div class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
          <div>
            <strong>${escapeHtml(u.username)}</strong> ${roleBadge}
            <div class="card-sub" style="font-size:0.8rem;">${escapeHtml(u.email)}</div>
          </div>
          <span class="card-sub" style="font-size:0.76rem;">ID: #${u.id} ｜ 登録: ${escapeHtml((u.created_at || "").slice(0, 10))}</span>
        </div>
        <div class="card-sub" style="margin-top:6px; font-size:0.82rem; color:var(--color-green-text); font-weight:600;">
          🎯 目標 ${u.goal_count}件 ／ ✅ 達成 ${u.completed_count}件 ／ 🌟 投稿 ${u.post_count}件
        </div>
        ${controlsHtml}
      </div>
    `;
  }).join("");

  listEl.querySelectorAll(".admin-toggle-role-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleToggleUserAdmin(Number(btn.dataset.id)));
  });
  listEl.querySelectorAll(".admin-force-del-user-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleAdminDeleteUser(Number(btn.dataset.id), btn.dataset.name));
  });
}

async function handleToggleUserAdmin(targetId) {
  const { ok, data } = await api(`/admin/users/${targetId}/toggle-admin`, { method: "POST" });
  if (ok) {
    showToast(data.message, "success");
    loadAdminSummary();
    fetchAdminUsersList();
  } else {
    showToast(data.error || "権限変更に失敗しました。", "error");
  }
}

async function handleAdminDeleteUser(targetId, username) {
  const confirmed = await showConfirm(
    `「${username}」を強制削除しますか？`,
    "このユーザーのアカウント・目標・達成履歴・投稿・画像がすべて完全に削除されます。取り消せません。",
    "強制削除する"
  );
  if (!confirmed) return;

  const { ok, data } = await api(`/admin/users/${targetId}`, { method: "DELETE" });
  if (ok) {
    showToast(data.message || "ユーザーを削除しました。", "success");
    loadAdminSummary();
    fetchAdminUsersList();
  } else {
    showToast(data.error || "ユーザー削除に失敗しました。", "error");
  }
}
