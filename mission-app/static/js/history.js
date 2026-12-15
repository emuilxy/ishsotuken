/**
 * history.js — 達成履歴画面（streak表示・達成カレンダー付き）
 */

let historyMissionsCache = [];
let historyDateCounts    = {};
let calYear  = new Date().getFullYear();
let calMonth = new Date().getMonth(); // 0-indexed (0 = 1月)

function renderHistory() {
  const now = new Date();
  calYear  = now.getFullYear();
  calMonth = now.getMonth();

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

  historyMissionsCache = missions;
  const grouped = groupByDate(missions);
  historyDateCounts = {};
  Object.entries(grouped).forEach(([d, ms]) => {
    historyDateCounts[d] = ms.length;
  });

  // streakと達成件数のサマリーカード
  const summary = `
    <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:12px;">
      <div class="card" style="text-align:center; background:var(--color-success); color:#fff; margin-bottom:0; border:none;">
        <div style="font-size:2rem; font-weight:800;">${missions.length}</div>
        <div style="font-size:0.85rem;">総達成数</div>
      </div>
      <div class="card" style="text-align:center; background:linear-gradient(135deg, var(--color-accent), var(--color-primary)); color:#fff; margin-bottom:0; border:none;">
        <div style="font-size:2rem; font-weight:800;">🔥 ${streak}</div>
        <div style="font-size:0.85rem;">連続達成日数</div>
      </div>
    </div>`;

  // 月間達成カレンダー（コンテナ）
  const calendarContainer = `<div class="card" id="history-calendar-card"></div>`;

  // 日付ごとのリスト
  const items = Object.entries(grouped).map(([date, ms]) => `
    <div id="history-date-${date}" class="card-title mt-16" style="color:var(--color-yellow-text); font-size:0.92rem; font-weight:700;">
      📅 ${date}（${ms.length}件）
    </div>
    ${ms.map((m) => `
      <div class="card mission-card completed" id="history-mission-${m.id}">
        <div class="mission-goal-label">目標：${escapeHtml(m.goal_title)}</div>
        <div class="mission-content">${escapeHtml(m.content)}</div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-top:6px;">
          <div class="card-sub" style="color:var(--color-green-text); font-weight:600;">
            ✅ ${m.completed_at ? m.completed_at.slice(11, 16) + " に達成" : "達成済み"}
          </div>
          ${m.has_post
            ? `<span class="card-sub" style="font-size:0.8rem; color:var(--color-yellow-text); font-weight:600;">🌟 共有済み</span>`
            : `<button class="btn btn-outline btn-sm history-share-btn" data-id="${m.id}">📤 共有</button>`
          }
        </div>
      </div>
    `).join("")}
  `).join("");

  listEl.innerHTML = summary + calendarContainer + items;
  listEl.querySelectorAll(".history-share-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const mid = Number(btn.dataset.id);
      const found = historyMissionsCache.find((x) => x.id === mid);
      if (found) {
        renderPostForm(mid, found.content, "history");
      }
    });
  });
  renderCalendarCard();
}

function renderCalendarCard() {
  const calEl = document.getElementById("history-calendar-card");
  if (!calEl) return;

  const firstDay = new Date(calYear, calMonth, 1).getDay(); // 0(日)〜6(土)
  const lastDate = new Date(calYear, calMonth + 1, 0).getDate();

  const today = new Date();
  const todayStr = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;

  let monthDoneDays = 0;
  let cellsHtml = "";

  // 月初までの空白セル
  for (let i = 0; i < firstDay; i++) {
    cellsHtml += `<div class="calendar-day empty"></div>`;
  }

  for (let d = 1; d <= lastDate; d++) {
    const dateStr = `${calYear}-${String(calMonth + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    const count = historyDateCounts[dateStr] || 0;
    if (count > 0) monthDoneDays++;

    let levelClass = "";
    let stampHtml  = `<span class="calendar-stamp" style="opacity:0;">·</span>`;
    if (count === 1) {
      levelClass = "level-1";
      stampHtml  = `<span class="calendar-stamp">✅</span>`;
    } else if (count === 2) {
      levelClass = "level-2";
      stampHtml  = `<span class="calendar-stamp">🌟2</span>`;
    } else if (count >= 3) {
      levelClass = "level-3";
      stampHtml  = `<span class="calendar-stamp">🔥${count}</span>`;
    }

    const todayClass = dateStr === todayStr ? "is-today" : "";
    const dataAttr   = count > 0 ? `data-date="${dateStr}" title="${dateStr}: ${count}件達成"` : "";

    cellsHtml += `
      <div class="calendar-day ${levelClass} ${todayClass}" ${dataAttr}>
        <span>${d}</span>
        ${stampHtml}
      </div>
    `;
  }

  calEl.innerHTML = `
    <div class="calendar-header">
      <button class="calendar-nav-btn" id="cal-prev-btn">◀</button>
      <div style="text-align:center;">
        <div style="font-weight:700; font-size:1rem;">📅 ${calYear}年 ${calMonth + 1}月</div>
        <div class="card-sub" style="font-size:0.75rem;">今月の達成日数：${monthDoneDays}日</div>
      </div>
      <button class="calendar-nav-btn" id="cal-next-btn">▶</button>
    </div>
    <div class="calendar-weekdays">
      <div>日</div><div>月</div><div>火</div><div>水</div><div>木</div><div>金</div><div>土</div>
    </div>
    <div class="calendar-grid">
      ${cellsHtml}
    </div>
  `;

  document.getElementById("cal-prev-btn").addEventListener("click", () => {
    calMonth--;
    if (calMonth < 0) { calMonth = 11; calYear--; }
    renderCalendarCard();
  });

  document.getElementById("cal-next-btn").addEventListener("click", () => {
    calMonth++;
    if (calMonth > 11) { calMonth = 0; calYear++; }
    renderCalendarCard();
  });

  // スタンプのある日付をタップしたら該当日の履歴へスクロール
  calEl.querySelectorAll(".calendar-day[data-date]").forEach((cell) => {
    cell.addEventListener("click", () => {
      const target = document.getElementById(`history-date-${cell.dataset.date}`);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  });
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
