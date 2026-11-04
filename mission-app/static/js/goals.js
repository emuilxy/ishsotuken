/**
 * goals.js — 目標一覧・登録・削除画面
 */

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
  const { ok, data } = await api("/goals");

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">目標の取得に失敗しました。</p>`;
    return;
  }

  if (data.length === 0) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🎯</div>
        <p>目標がまだありません。<br>上のフォームから追加しましょう！</p>
      </div>`;
    return;
  }

  listEl.innerHTML = data.map((g) => `
    <div class="card" id="goal-card-${g.id}">
      <div style="display:flex; justify-content:space-between; align-items:flex-start;">
        <div>
          <div class="card-title">${escapeHtml(g.title)}</div>
          ${g.description ? `<div class="card-sub">${escapeHtml(g.description)}</div>` : ""}
          <div class="card-sub" style="margin-top:4px;">登録日：${g.created_at.slice(0,10)}</div>
        </div>
        <button class="btn btn-danger" data-id="${g.id}">削除</button>
      </div>
    </div>
  `).join("");

  // 削除ボタンのイベントを設定
  listEl.querySelectorAll(".btn-danger").forEach((btn) => {
    btn.addEventListener("click", () => handleDeleteGoal(Number(btn.dataset.id)));
  });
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
    "関連するミッションも全て削除されます。この操作は取り消せません。"
  );
  if (!confirmed) return;

  const { ok, data } = await api(`/goals/${goalId}`, { method: "DELETE" });

  if (ok) {
    showToast("目標を削除しました。");
    const card = document.getElementById(`goal-card-${goalId}`);
    if (card) card.remove();

    // 残り0件なら空状態を表示
    const listEl = document.getElementById("goals-list");
    if (listEl && listEl.children.length === 0) {
      listEl.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">🎯</div>
          <p>目標がまだありません。<br>上のフォームから追加しましょう！</p>
        </div>`;
    }
  } else {
    showToast(data.error || "削除に失敗しました。", "error");
  }
}
