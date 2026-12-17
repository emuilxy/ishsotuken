/**
 * follow.js — ユーザー検索・フォロー管理画面
 */

function renderFollow() {
  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <button class="btn btn-outline" id="back-btn" style="width:auto; padding:6px 14px;">← 戻る</button>
        <span class="page-title">👥 フォロー管理</span>
      </div>

      <!-- ユーザー検索 -->
      <div class="card">
        <div class="card-title">ユーザーを検索する</div>
        <div class="follow-search-bar">
          <input type="text" id="search-input" class="follow-search-input"
            placeholder="ユーザー名を入力..." maxlength="30" />
          <button type="button" class="btn btn-primary follow-search-submit" id="search-btn">検索</button>
        </div>
        <div id="search-results" class="follow-search-results"></div>
      </div>

      <!-- フォロー中一覧 -->
      <div class="card-title mt-16">フォロー中</div>
      <div id="following-list"><div class="spinner"></div></div>
    </div>
  `;

  document.getElementById("back-btn").addEventListener("click", () => navigate("profile"));
  document.getElementById("search-btn").addEventListener("click", handleSearch);
  document.getElementById("search-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") handleSearch();
  });

  loadFollowing();
}

async function handleSearch() {
  const query    = document.getElementById("search-input").value.trim();
  const resultEl = document.getElementById("search-results");

  if (!query) {
    resultEl.innerHTML = "";
    return;
  }

  resultEl.innerHTML = `<div class="spinner"></div>`;

  const { ok, data } = await api(`/follows/search?q=${encodeURIComponent(query)}`);

  if (!ok) {
    resultEl.innerHTML = `<p class="error-msg">検索に失敗しました。</p>`;
    return;
  }

  if (data.length === 0) {
    resultEl.innerHTML = `<p class="card-sub" style="text-align:center; padding:12px;">
      「${escapeHtml(query)}」に一致するユーザーが見つかりません。</p>`;
    return;
  }

  resultEl.innerHTML = `
    <div class="follow-result-header">検索結果（${data.length}件）</div>
    <div class="user-list">
      ${data.map((u) => renderUserRow(u, "search")).join("")}
    </div>
  `;
  attachFollowEvents(resultEl);
}

async function loadFollowing() {
  const listEl = document.getElementById("following-list");
  const { ok, data } = await api("/follows/following");

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">フォロー一覧の取得に失敗しました。</p>`;
    return;
  }

  if (data.length === 0) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">👥</div>
        <p>まだ誰もフォローしていません。<br>上の検索からユーザーを探そう！</p>
      </div>`;
    return;
  }

  // フォロー中一覧はすべて is_following=true
  listEl.innerHTML = `
    <div class="user-list">
      ${data.map((u) => renderUserRow(
        { id: u.id, username: u.username, is_following: true }, "following"
      )).join("")}
    </div>
  `;
  attachFollowEvents(listEl);
}

/**
 * ユーザー行のHTMLを生成する。
 * @param {{id, username, is_following}} user
 * @param {string} context "search" or "following"
 */
function renderUserRow(user, context) {
  const isFollowing = Boolean(user.is_following);
  const btnClass = isFollowing
    ? "btn follow-btn is-following"
    : "btn follow-btn is-not-following";
  const btnLabel = isFollowing ? "フォロー解除" : "＋ フォローする";
  const statusBadge = (context === "search" && isFollowing)
    ? `<span class="user-follow-badge">フォロー中</span>`
    : "";

  return `
    <div class="user-row ${context === "following" ? "user-row-card" : "user-row-search"}"
         id="user-row-${context}-${user.id}" data-context="${context}">
      <div class="user-info">
        <span class="user-avatar" aria-hidden="true">👤</span>
        <div class="user-meta">
          <span class="user-name">${escapeHtml(user.username)}</span>
          ${statusBadge}
        </div>
      </div>
      <button type="button" class="${btnClass}" data-id="${user.id}" data-following="${isFollowing}">
        ${btnLabel}
      </button>
    </div>
  `;
}

/** フォロー／解除ボタンのイベントをまとめて設定する */
function attachFollowEvents(container) {
  container.querySelectorAll(".follow-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleToggleFollow(btn));
  });
}

async function handleToggleFollow(btn) {
  const targetId    = Number(btn.dataset.id);
  const isFollowing = btn.dataset.following === "true";
  btn.disabled = true;

  const { ok, data } = await api(`/follows/${targetId}`, {
    method: isFollowing ? "DELETE" : "POST",
  });

  if (!ok) {
    showToast(data.error || "操作に失敗しました。", "error");
    btn.disabled = false;
    return;
  }

  // 検索結果内に同じユーザーの行があれば状態・バッジを同期更新する
  const nowFollowing = !isFollowing;
  document.querySelectorAll(`.follow-btn[data-id="${targetId}"]`).forEach((targetBtn) => {
    targetBtn.dataset.following = String(nowFollowing);
    targetBtn.textContent       = nowFollowing ? "フォロー解除" : "＋ フォローする";
    targetBtn.className         = nowFollowing
      ? "btn follow-btn is-following"
      : "btn follow-btn is-not-following";
    targetBtn.disabled = false;

    const row = targetBtn.closest(".user-row");
    if (row && row.dataset.context === "search") {
      const meta = row.querySelector(".user-meta");
      const existingBadge = meta && meta.querySelector(".user-follow-badge");
      if (nowFollowing && meta && !existingBadge) {
        const badge = document.createElement("span");
        badge.className = "user-follow-badge";
        badge.textContent = "フォロー中";
        meta.appendChild(badge);
      } else if (!nowFollowing && existingBadge) {
        existingBadge.remove();
      }
    }
  });

  showToast(nowFollowing ? "フォローしました！" : "フォロー解除しました。", "success");

  // フォロー中一覧を再読み込みする
  loadFollowing();
}
