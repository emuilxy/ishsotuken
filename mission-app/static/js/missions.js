/**
 * missions.js — ホーム画面（今日のミッション一覧）
 */

function renderHome() {
  const today = new Date().toLocaleDateString("ja-JP", {
    year: "numeric", month: "long", day: "numeric", weekday: "short",
  });

  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <span class="page-title">🏠 今日のミッション</span>
      </div>
      <div class="card-sub" style="margin-bottom:16px;">${today}</div>
      <div id="missions-list"><div class="spinner"></div></div>
    </div>
  `;

  loadTodayMissions();
}

async function loadTodayMissions() {
  const listEl = document.getElementById("missions-list");
  const { ok, data } = await api("/missions/today");

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">ミッションの取得に失敗しました。</p>`;
    return;
  }

  if (data.length === 0) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">🎯</div>
        <p>今日のミッションはまだありません。<br>「目標」タブから目標を追加しよう！</p>
      </div>`;
    return;
  }

  listEl.innerHTML = data.map((m) => renderMissionCard(m)).join("");
  attachMissionEvents();
}

function renderMissionCard(m) {
  const completed = m.is_completed === 1 || m.is_completed === true;
  return `
    <div class="card mission-card ${completed ? "completed" : ""}" id="mission-${m.id}">
      <div class="mission-goal-label">目標：${escapeHtml(m.goal_title)}</div>
      <div class="mission-content">${escapeHtml(m.content)}</div>
      ${completed
        ? `<div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
             <span style="color:var(--color-success); font-weight:600;">✅ 達成済み</span>
             <button class="btn btn-outline share-btn" style="width:auto; padding:6px 14px; font-size:0.8rem;"
               data-id="${m.id}" data-content="${escapeHtml(m.content)}">
               📤 共有する
             </button>
           </div>`
        : `<div style="display:flex; gap:8px; flex-wrap:wrap;">
             <button class="btn btn-primary complete-btn" style="flex:1;" data-id="${m.id}">
               達成した！ 🎉
             </button>
             <button class="btn btn-outline regenerate-btn" style="width:auto; padding:12px 14px; font-size:0.85rem;"
               data-goal-id="${m.goal_id}" data-mission-id="${m.id}" title="ミッションを作り直す">
               🔄
             </button>
           </div>`
      }
    </div>
  `;
}

/** ミッション一覧内のボタンイベントをまとめて設定する */
function attachMissionEvents() {
  // 達成ボタン
  document.querySelectorAll(".complete-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleComplete(Number(btn.dataset.id)));
  });

  // 共有ボタン
  document.querySelectorAll(".share-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      renderPostForm(Number(btn.dataset.id), btn.dataset.content);
    });
  });

  // 再生成ボタン
  document.querySelectorAll(".regenerate-btn").forEach((btn) => {
    btn.addEventListener("click", () =>
      handleRegenerate(Number(btn.dataset.goalId), Number(btn.dataset.missionId))
    );
  });
}

async function handleComplete(missionId) {
  const btn = document.querySelector(`.complete-btn[data-id="${missionId}"]`);
  if (btn) { btn.disabled = true; btn.textContent = "記録中..."; }

  const { ok, data } = await api(`/missions/${missionId}/complete`, { method: "POST" });

  if (ok) {
    const streakMsg = data.streak > 1 ? ` 🔥 ${data.streak}日連続！` : "";
    showToast(`ミッション達成！🎉${streakMsg}`, "success");

    // カードを達成済み状態に書き換える
    const card = document.getElementById(`mission-${missionId}`);
    if (card) {
      const content    = card.querySelector(".mission-content").textContent;
      const goalLabel  = card.querySelector(".mission-goal-label").textContent.replace("目標：", "");
      card.outerHTML   = renderMissionCard({
        id: missionId,
        goal_title:   goalLabel,
        content,
        is_completed: 1,
      });
      // 書き換え後に共有ボタンのイベントを再設定
      const newShare = document.querySelector(`.share-btn[data-id="${missionId}"]`);
      if (newShare) {
        newShare.addEventListener("click", () => renderPostForm(missionId, content));
      }
    }
  } else {
    showToast(data.error || "達成記録に失敗しました。", "error");
    if (btn) { btn.disabled = false; btn.textContent = "達成した！ 🎉"; }
  }
}

async function handleRegenerate(goalId, missionId) {
  const btn = document.querySelector(`.regenerate-btn[data-mission-id="${missionId}"]`);
  if (btn) { btn.disabled = true; btn.textContent = "⏳"; }

  const { ok, data } = await api(`/missions/${goalId}/regenerate`, { method: "POST" });

  if (ok) {
    showToast("ミッションを作り直しました！", "success");
    // ホーム画面全体を再読み込みして新しいミッションを表示
    loadTodayMissions();
  } else {
    showToast(data.error || "再生成に失敗しました。", "error");
    if (btn) { btn.disabled = false; btn.textContent = "🔄"; }
  }
}
