/**
 * goals.js — 目標一覧・登録・編集・アーカイブ・削除画面
 */

let cachedGoals = [];

function renderGoals() {
  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <span class="page-title">🎯 目標</span>
      </div>

      <!-- 目標登録フォーム -->
      <div class="card">
        <div class="card-title">新しい目標を登録する</div>
        <div class="form-group mt-8">
          <label for="goal-title">目標タイトル</label>
          <input type="text" id="goal-title" placeholder="例：毎日英語を勉強する" maxlength="50" />
        </div>
        <div class="form-group">
          <label for="goal-desc">詳細（任意）</label>
          <textarea id="goal-desc" placeholder="例：TOEICで700点を目指したい" maxlength="200"></textarea>
        </div>
        <div class="card-sub" style="font-size:0.78rem; margin-bottom:8px;">
          ※ 進行中の目標は最大10件まで登録できます。入力した目標および直近の履歴はミッション生成のため Google Gemini API へ送信されます。
        </div>
        <div id="goal-error" class="error-msg"></div>
        <button class="btn btn-primary" id="add-goal-btn">登録してミッションを生成 🤖</button>
      </div>

      <!-- 目標一覧 -->
      <div class="card-title mt-16">登録済みの目標</div>
      <div id="goals-list"><div class="spinner"></div></div>
    </div>
  `;

  document.getElementById("add-goal-btn").addEventListener("click", handleAddGoal);
  loadGoals();
}

async function loadGoals() {
  const listEl = document.getElementById("goals-list");
  if (!listEl) return;
  const { ok, data } = await api("/goals");

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">目標の取得に失敗しました。</p>`;
    return;
  }

  cachedGoals = data;
  renderGoalsList();
}

function renderGoalsList() {
  const listEl = document.getElementById("goals-list");
  if (!listEl) return;

  if (cachedGoals.length === 0) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🎯</div>
        <p>目標がまだありません。<br>上のフォームから追加しましょう！</p>
      </div>`;
    return;
  }

  listEl.innerHTML = cachedGoals.map((g) => renderGoalCard(g)).join("");

  listEl.querySelectorAll(".goal-edit-btn").forEach((btn) => {
    btn.addEventListener("click", () => openGoalEdit(Number(btn.dataset.id)));
  });

  listEl.querySelectorAll(".goal-archive-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleToggleArchive(Number(btn.dataset.id)));
  });

  listEl.querySelectorAll(".goal-delete-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleDeleteGoal(Number(btn.dataset.id)));
  });
}

function renderGoalCard(g) {
  const isArchived = g.is_archived === 1 || g.is_archived === true;
  return `
    <div class="card goal-card ${isArchived ? "archived" : ""}" id="goal-card-${g.id}">
      ${isArchived ? `<span class="badge-archived">📦 アーカイブ済み（ミッション停止中）</span>` : ""}
      <div class="card-title">${escapeHtml(g.title)}</div>
      ${g.description ? `<div class="card-sub">${escapeHtml(g.description)}</div>` : ""}
      <div class="card-sub" style="margin-top:4px;">登録日：${(g.created_at || "").slice(0, 10)}</div>

      <div id="goal-edit-area-${g.id}"></div>

      <div class="action-row">
        <button class="btn btn-outline btn-sm goal-edit-btn" data-id="${g.id}">✏️ 編集</button>
        <button class="btn btn-outline btn-sm goal-archive-btn" data-id="${g.id}">
          ${isArchived ? "🔄 再開する" : "📦 休止・完了"}
        </button>
        <button class="btn btn-danger btn-sm goal-delete-btn" data-id="${g.id}" style="margin-left:auto;">🗑️ 削除</button>
      </div>
    </div>
  `;
}

function openGoalEdit(goalId) {
  const goal = cachedGoals.find((g) => g.id === goalId);
  const area = document.getElementById(`goal-edit-area-${goalId}`);
  if (!goal || !area) return;

  if (area.innerHTML.trim() !== "") {
    area.innerHTML = "";
    return;
  }

  area.innerHTML = `
    <div class="inline-edit-box">
      <input type="text" id="edit-goal-title-${goalId}" value="${escapeHtml(goal.title)}" maxlength="50" placeholder="目標タイトル" />
      <textarea id="edit-goal-desc-${goalId}" maxlength="200" placeholder="詳細（任意）">${escapeHtml(goal.description || "")}</textarea>
      <div style="display:flex; gap:8px;">
        <button class="btn btn-primary btn-sm" id="save-goal-${goalId}">保存する</button>
        <button class="btn btn-outline btn-sm" id="cancel-goal-${goalId}">キャンセル</button>
      </div>
    </div>
  `;

  document.getElementById(`save-goal-${goalId}`).addEventListener("click", () => handleSaveGoalEdit(goalId));
  document.getElementById(`cancel-goal-${goalId}`).addEventListener("click", () => {
    area.innerHTML = "";
  });
}

async function handleSaveGoalEdit(goalId) {
  const titleEl = document.getElementById(`edit-goal-title-${goalId}`);
  const descEl  = document.getElementById(`edit-goal-desc-${goalId}`);
  const title   = titleEl.value.trim();
  const desc    = descEl.value.trim();

  if (!title) {
    showToast("目標タイトルを入力してください。", "error");
    return;
  }

  const { ok, data } = await api(`/goals/${goalId}`, {
    method: "PUT",
    body: JSON.stringify({ title, description: desc }),
  });

  if (ok) {
    showToast("目標を更新しました！", "success");
    loadGoals();
  } else {
    showToast(data.error || "更新に失敗しました。", "error");
  }
}

async function handleToggleArchive(goalId) {
  const { ok, data } = await api(`/goals/${goalId}/archive`, {
    method: "POST",
    body: JSON.stringify({}),
  });

  if (ok) {
    showToast(data.message, "success");
    loadGoals();
  } else {
    showToast(data.error || "変更に失敗しました。", "error");
  }
}

async function handleAddGoal() {
  const title = document.getElementById("goal-title").value.trim();
  const desc  = document.getElementById("goal-desc").value.trim();
  const errorEl = document.getElementById("goal-error");
  const btn   = document.getElementById("add-goal-btn");

  errorEl.textContent = "";
  if (!title) {
    errorEl.textContent = "目標タイトルを入力してください。";
    return;
  }

  btn.disabled = true;
  btn.textContent = "AIがミッションを生成中... 🤖";

  const { ok, data } = await api("/goals", {
    method: "POST",
    body: JSON.stringify({ title, description: desc }),
  });

  btn.disabled = false;
  btn.textContent = "登録してミッションを生成 🤖";

  if (ok) {
    document.getElementById("goal-title").value = "";
    document.getElementById("goal-desc").value  = "";
    showToast("目標を登録しました！ホームでミッションを確認しよう 🎯", "success");
    loadGoals();
  } else {
    errorEl.textContent = data.error || "登録に失敗しました。";
  }
}

async function handleDeleteGoal(goalId) {
  const confirmed = await showConfirm(
    "目標を削除しますか？",
    "過去の達成記録や投稿も全て削除されます。記録を残したい場合は「休止・完了」をお使いください。"
  );
  if (!confirmed) return;

  const { ok, data } = await api(`/goals/${goalId}`, { method: "DELETE" });

  if (ok) {
    showToast("目標を削除しました。");
    cachedGoals = cachedGoals.filter((g) => g.id !== goalId);
    renderGoalsList();
  } else {
    showToast(data.error || "削除に失敗しました。", "error");
  }
}
