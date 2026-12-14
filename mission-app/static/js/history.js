/**
 * history.js — 達成履歴画面（streak表示付き）
 */

function renderHistory() {
  document.getElementById("app").innerHTML = `
    <div class="page">
      <div class="page-header">
        <span class="page-title">📋 達成履歴</span>
      </div>
      <div id="history-list"><div class="spinner"></div></div>
    </div>
  `;

  loadHistory();
}

async function loadHistory() {
  const listEl = document.getElementById("history-list");
  if (!listEl) return;
  const { ok, data } = await api("/missions/history");

  if (!ok) {
    listEl.innerHTML = `<p class="error-msg">履歴の取得に失敗しました。</p>`;
    return;
  }

  // 古いキャッシュ（配列形式）と新しい形式（{missions, streak}）の両方に対応する
  const missions = Array.isArray(data) ? data : data.missions;
  const streak   = Array.isArray(data) ? 0   : data.streak;

  if (missions.length === 0) {
    listEl.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">📋</div>
        <p>まだ達成記録がありません。<br>ホームでミッションをクリアしよう！</p>
      </div>`;
    return;
  }

  // streakと達成件数のサマリーカード
  const summary = `
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:8px;">
      <div class="card" style="text-align:center; background:var(--color-primary); color:#fff;">
        <div style="font-size:2rem; font-weight:800;">${missions.length}</div>
        <div style="font-size:0.85rem;">総達成数</div>
      </div>
      <div class="card" style="text-align:center; background:var(--color-accent); color:#fff;">
        <div style="font-size:2rem; font-weight:800;">🔥 ${streak}</div>
        <div style="font-size:0.85rem;">連続達成日数</div>
      </div>
    </div>`;

  // 日付でグループ化
  const grouped = groupByDate(missions);

  const items = Object.entries(grouped).map(([date, ms]) => `
    <div class="card-title mt-16" style="color:var(--color-text-sub); font-size:0.9rem;">
      📅 ${date}
    </div>
    ${ms.map((m) => `
      <div class="card mission-card completed">
        <div class="mission-goal-label">目標：${escapeHtml(m.goal_title)}</div>
        <div class="mission-content">${escapeHtml(m.content)}</div>
        <div class="card-sub" style="margin-top:6px;">
          ✅ ${m.completed_at ? m.completed_at.slice(11, 16) + " に達成" : "達成済み"}
        </div>
      </div>
    `).join("")}
  `).join("");

  listEl.innerHTML = summary + items;
}

/**
 * ミッション配列を達成日（YYYY-MM-DD）でグループ化する。
 * @param {Array} missions
 * @returns {Object} { "2024-01-01": [...], ... }
 */
function groupByDate(missions) {
  return missions.reduce((acc, m) => {
    const date = (m.completed_at || m.date || "").slice(0, 10);
    if (!acc[date]) acc[date] = [];
    acc[date].push(m);
    return acc;
  }, {});
}
