/**
 * posts.js — 共有フィード画面・投稿作成
 */

// 現在のフィードフィルター状態（"all" or "following"）
let feedFilter = "all";

// ===== フィード画面 =====
function renderFeed() {
  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <span class="page-title">🌟 みんなの達成</span>
      </div>

      <!-- フィルタータブ -->
      <div class="feed-tabs">
        <button class="feed-tab ${feedFilter === "all" ? "active" : ""}" data-filter="all">
          全員
        </button>
        <button class="feed-tab ${feedFilter === "following" ? "active" : ""}" data-filter="following">
          フォロー中
        </button>
      </div>

      <div id="feed-list"><div class="spinner"></div></div>
    </div>
  `;

  // タブのイベント設定
  document.querySelectorAll(".feed-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      feedFilter = tab.dataset.filter;
      document.querySelectorAll(".feed-tab").forEach((t) =>
        t.classList.toggle("active", t.dataset.filter === feedFilter)
      );
      document.getElementById("feed-list").innerHTML = `<div class="spinner"></div>`;
      loadFeed();
    });
  });

  loadFeed();
}

async function loadFeed(isRetry = false) {
  const listEl = document.getElementById("feed-list");
  if (!listEl) return;
  const url = feedFilter === "following" ? "/posts?filter=following" : "/posts";
  let { ok, status, data } = await api(url);

  // デプロイ切替やDBスリープ復帰による一時エラー時は1回だけ自動リトライする
  if (!ok && !isRetry && (status === 0 || status >= 500)) {
    await new Promise((r) => setTimeout(r, 900));
    ({ ok, status, data } = await api(url));
  }

  if (!ok) {
    const detail = (data && data.error) ? `（${escapeHtml(data.error)}）` : (status ? `（HTTP ${status}）` : "");
    listEl.innerHTML = `
      <div class="card text-center">
        <p class="error-msg">フィードの取得に失敗しました。${detail}</p>
        <button class="btn btn-outline btn-sm mt-8" id="retry-feed-btn">🔄 再読み込み</button>
      </div>`;
    const retryBtn = document.getElementById("retry-feed-btn");
    if (retryBtn) {
      retryBtn.addEventListener("click", () => {
        listEl.innerHTML = `<div class="spinner"></div>`;
        loadFeed(true);
      });
    }
    return;
  }

  if (data.length === 0) {
    const msg = feedFilter === "following"
      ? "フォロー中のユーザーの投稿がありません。<br>「フォロー管理」からユーザーを追加しよう！"
      : "まだ投稿がありません。<br>ミッションを達成して共有しよう！";
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🌟</div>
        <p>${msg}</p>
      </div>`;
    return;
  }

  listEl.innerHTML = data.map((p) => renderPostCard(p)).join("");

  listEl.querySelectorAll(".reaction-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleReact(Number(btn.dataset.id)));
  });

  listEl.querySelectorAll(".post-own-delete-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleDeletePost(Number(btn.dataset.id)));
  });

  listEl.querySelectorAll(".post-report-btn").forEach((btn) => {
    btn.addEventListener("click", () => openReportDialog(Number(btn.dataset.id)));
  });
}

function renderPostCard(p) {
  const imageHtml = p.image_path
    ? `<img class="post-image" src="/static/${escapeHtml(p.image_path)}" alt="投稿画像" />`
    : "";

  const reactedClass = p.reacted_by_me ? "reacted" : "";
  const isMyPost = App.currentUser && p.user_id === App.currentUser.user_id;
  const subActionHtml = isMyPost
    ? `<button class="post-delete-btn post-own-delete-btn" data-id="${p.id}" title="投稿を削除">🗑️ 削除</button>`
    : `<button class="post-delete-btn post-report-btn" data-id="${p.id}" title="不適切な投稿を通報">🚩 通報</button>`;

  return `
    <div class="card post-card" id="post-${p.id}">
      <div class="post-meta">
        <strong>${escapeHtml(p.username)}</strong>
        が「${escapeHtml(p.goal_title)}」のミッションを達成！
        <span style="float:right;">${formatDate(p.created_at)}</span>
      </div>
      <div class="mission-content" style="background:var(--color-green-bg); color:var(--color-green-text); font-weight:600; padding:10px; border-radius:8px;">
        ✅ ${escapeHtml(p.mission_content)}
      </div>
      ${imageHtml}
      ${p.comment ? `<div style="margin-top:8px; font-size:0.95rem;">${escapeHtml(p.comment)}</div>` : ""}
      <div class="post-actions">
        <button class="reaction-btn ${reactedClass}" data-id="${p.id}">
          ❤️ <span class="reaction-count">${p.reaction_count}</span>
        </button>
        ${subActionHtml}
      </div>
    </div>
  `;
}

function openReportDialog(postId) {
  const overlay = document.createElement("div");
  overlay.className = "dialog-overlay";
  overlay.innerHTML = `
    <div class="dialog-box">
      <div class="dialog-title">🚩 投稿を通報する</div>
      <div class="dialog-msg" style="margin-bottom:12px;">
        不適切な画像・コメントを見つけた場合、運営管理者へ通知します。
      </div>
      <div class="form-group" style="margin-bottom:10px;">
        <label for="report-reason-select">通報理由</label>
        <select id="report-reason-select" style="width:100%; padding:10px; border:1.5px solid var(--color-border); border-radius:8px; background:var(--color-surface); color:var(--color-text); font-size:0.92rem;">
          <option value="不適切な画像・表現">不適切な画像・表現</option>
          <option value="スパム・宣伝">スパム・宣伝</option>
          <option value="誹謗中傷・迷惑行為">誹謗中傷・迷惑行為</option>
          <option value="個人情報・プライバシー侵害">個人情報・プライバシー侵害</option>
          <option value="その他">その他</option>
        </select>
      </div>
      <div class="form-group" style="margin-bottom:16px;">
        <label for="report-reason-detail">補足（任意・60文字以内）</label>
        <input type="text" id="report-reason-detail" maxlength="60" placeholder="詳細があれば入力..." />
      </div>
      <div class="dialog-actions">
        <button class="btn btn-outline" id="report-cancel-btn">キャンセル</button>
        <button class="btn btn-primary" id="report-submit-btn">通報する</button>
      </div>
    </div>
  `;
  document.body.appendChild(overlay);

  overlay.querySelector("#report-cancel-btn").addEventListener("click", () => overlay.remove());
  overlay.querySelector("#report-submit-btn").addEventListener("click", async () => {
    const category = overlay.querySelector("#report-reason-select").value;
    const detail   = overlay.querySelector("#report-reason-detail").value.trim();
    const reason   = detail ? `${category}（${detail}）` : category;
    const submitBtn = overlay.querySelector("#report-submit-btn");
    submitBtn.disabled = true;

    const { ok, data } = await api(`/posts/${postId}/report`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
    overlay.remove();
    if (ok) {
      showToast(data.message || "通報を送信しました。", "success");
    } else {
      showToast(data.error || "通報の送信に失敗しました。", "error");
    }
  });
}

async function handleDeletePost(postId) {
  const confirmed = await showConfirm(
    "投稿を削除しますか？",
    "この投稿と添付画像は完全に削除されます。この操作は取り消せません。"
  );
  if (!confirmed) return;

  const { ok, data } = await api(`/posts/${postId}`, { method: "DELETE" });
  if (ok) {
    showToast("投稿を削除しました。");
    const card = document.getElementById(`post-${postId}`);
    if (card) card.remove();

    const listEl = document.getElementById("feed-list");
    if (listEl && listEl.children.length === 0) {
      const msg = feedFilter === "following"
        ? "フォロー中のユーザーの投稿がありません。<br>「フォロー管理」からユーザーを追加しよう！"
        : "まだ投稿がありません。<br>ミッションを達成して共有しよう！";
      listEl.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🌟</div>
          <p>${msg}</p>
        </div>`;
    }
  } else {
    showToast(data.error || "削除に失敗しました。", "error");
  }
}

async function handleReact(postId) {
  const { ok, data } = await api(`/posts/${postId}/react`, { method: "POST" });
  if (!ok) return;

  // ボタンの見た目と件数をその場で更新する
  const btn = document.querySelector(`.reaction-btn[data-id="${postId}"]`);
  if (btn) {
    btn.classList.toggle("reacted", data.reacted);
    btn.querySelector(".reaction-count").textContent = data.count;
  }
}

// ===== 投稿作成フォーム =====
/**
 * 投稿作成フォームを #app に表示する。
 * ホーム画面で「達成した！」ボタンを押したときに呼ばれる。
 * @param {number} missionId
 * @param {string} missionContent
 */
function renderPostForm(missionId, missionContent, backPage = "home") {
  App.currentPage = "post-form";
  const backLabel = backPage === "history" ? "共有せずに履歴へ戻る" : "共有せずにホームへ戻る";
  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <button class="btn btn-outline" id="back-btn" style="width:auto; padding:6px 14px;">← 戻る</button>
        <span class="page-title">📤 達成を共有</span>
      </div>

      <div class="card" style="background:var(--color-green-bg);">
        <div class="card-sub" style="color:var(--color-green-text); font-weight:700;">達成したミッション</div>
        <div class="mission-content" style="margin-top:4px; color:var(--color-green-text); font-weight:600;">✅ ${escapeHtml(missionContent)}</div>
      </div>

      <div class="card">
        <div class="form-group">
          <label for="post-comment">コメント（任意・200文字以内）</label>
          <textarea id="post-comment" placeholder="感想やひとことを書こう..." maxlength="200"></textarea>
        </div>
        <div class="form-group">
          <label for="post-image">画像（任意・8MB以内 / アニメ画像は静止画化されます）</label>
          <input type="file" id="post-image" accept="image/*" />
          <div id="image-preview" style="margin-top:8px;"></div>
        </div>
        <div class="card-sub" style="font-size:0.78rem; margin-bottom:8px;">
          ※ 投稿すると目標タイトル・達成ミッション・コメント・添付画像が全ログインユーザーの「みんな」フィードに公開されます。
        </div>
        <div id="post-error" class="error-msg"></div>
        <button class="btn btn-primary" id="post-btn">投稿する 🌟</button>
        <button class="btn btn-outline mt-8" id="skip-share-btn">${backLabel}</button>
      </div>
    </div>
  `;

  document.getElementById("back-btn").addEventListener("click", () => navigate(backPage));
  document.getElementById("skip-share-btn").addEventListener("click", () => navigate(backPage));
  document.getElementById("post-btn").addEventListener("click", () => handleCreatePost(missionId));

  // 画像選択時にプレビューを表示する
  document.getElementById("post-image").addEventListener("change", (e) => {
    const file    = e.target.files[0];
    const preview = document.getElementById("image-preview");
    if (!file) { preview.innerHTML = ""; return; }
    const reader  = new FileReader();
    reader.onload = (ev) => {
      preview.innerHTML = `<img src="${ev.target.result}" alt="プレビュー"
        style="width:100%; max-height:200px; object-fit:cover; border-radius:8px;" />`;
    };
    reader.readAsDataURL(file);
  });
}

async function handleCreatePost(missionId) {
  const comment  = document.getElementById("post-comment").value.trim();
  const imageEl  = document.getElementById("post-image");
  const errorEl  = document.getElementById("post-error");
  const btn      = document.getElementById("post-btn");

  errorEl.textContent = "";
  btn.disabled = true;
  btn.textContent = "投稿中...";

  const formData = new FormData();
  formData.append("mission_id", missionId);
  formData.append("comment", comment);
  if (imageEl.files[0]) {
    formData.append("image", imageEl.files[0]);
  }

  const { ok, data } = await api("/posts", {
    method: "POST",
    body: formData,
  });

  if (ok) {
    showToast("投稿しました！🌟", "success");
    navigate("feed");
  } else {
    errorEl.textContent = data.error || "投稿に失敗しました。";
    btn.disabled = false;
    btn.textContent = "投稿する 🌟";
  }
}

// ===== ユーティリティ =====
/**
 * ISO日時文字列を "M月D日 HH:MM" 形式に変換する。
 * @param {string} dateStr
 * @returns {string}
 */
function formatDate(dateStr) {
  if (!dateStr) return "";
  const d = new Date(dateStr);
  return `${d.getMonth() + 1}月${d.getDate()}日 ${String(d.getHours()).padStart(2,"0")}:${String(d.getMinutes()).padStart(2,"0")}`;
}
