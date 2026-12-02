from __future__ import annotations

ADMIN_PAGE = r"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<link rel="icon" type="image/png" href="/icon_app.png"/>
<title>EdgeRec Admin — Quản trị Hệ thống</title>
<style>
  :root {
    --bg: #080a0f;
    --sidebar: #0c0f17;
    --panel: #111520;
    --card: #161b29;
    --card-2: #1c2233;
    --border: rgba(255, 255, 255, 0.08);
    --border-strong: rgba(52, 211, 153, 0.35);
    --text: #f8fafc;
    --text-2: #cbd5e1;
    --muted: #94a3b8;
    --mint: #34d399;
    --mint-soft: rgba(52, 211, 153, 0.14);
    --gold: #f59e0b;
    --gold-soft: rgba(245, 158, 11, 0.14);
    --crimson: #ef4444;
    --crimson-soft: rgba(239, 68, 68, 0.14);
    --blue: #3b82f6;
    --blue-soft: rgba(59, 130, 246, 0.14);
    --font: "Plus Jakarta Sans", "Be Vietnam Pro", "Segoe UI", system-ui, sans-serif;
    --mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Consolas, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; font-family: var(--font); color: var(--text);
    background: radial-gradient(circle at 85% 0%, rgba(52,211,153,0.08), transparent 45%), var(--bg);
    min-height: 100vh; display: flex;
  }
  .sidebar {
    width: 248px; flex-shrink: 0; background: var(--sidebar);
    border-right: 1px solid var(--border); padding: 18px 14px;
    display: flex; flex-direction: column; gap: 18px; position: sticky; top: 0; height: 100vh;
  }
  .brand { display: flex; align-items: center; gap: 10px; padding: 4px 8px; }
  .brand img { width: 34px; height: 34px; border-radius: 9px; object-fit: cover; border: 1px solid var(--border); }
  .brand-title { font-weight: 800; font-size: 17px; letter-spacing: -0.3px; }
  .brand-sub { font-size: 11px; color: var(--muted); }
  .menu-label { font-size: 10.5px; letter-spacing: 0.9px; color: var(--muted); text-transform: uppercase; padding: 0 10px; margin-bottom: 6px; }
  .nav-list { display: flex; flex-direction: column; gap: 4px; }
  .nav-btn {
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    width: 100%; border: 1px solid transparent; background: transparent; color: var(--text-2);
    padding: 10px 12px; border-radius: 10px; font: inherit; font-size: 13.5px; font-weight: 600;
    cursor: pointer; transition: all .15s ease; text-align: left;
  }
  .nav-btn:hover { background: var(--card); color: var(--text); }
  .nav-btn.active { background: var(--mint-soft); color: var(--mint); border-color: var(--border-strong); }
  .nav-badge {
    font-family: var(--mono); font-size: 11px; padding: 2px 7px; border-radius: 999px;
    background: rgba(255,255,255,0.08); color: var(--text-2);
  }
  .nav-badge.warn { background: var(--gold-soft); color: var(--gold); }
  .nav-badge.danger { background: var(--crimson-soft); color: #fca5a5; }
  .sidebar-footer { margin-top: auto; border-top: 1px solid var(--border); padding-top: 14px; display: flex; flex-direction: column; gap: 8px; }
  .realtime-pill {
    display: inline-flex; align-items: center; gap: 7px; font-size: 12px; color: var(--mint);
    background: var(--mint-soft); border: 1px solid var(--border-strong); border-radius: 999px;
    padding: 6px 11px;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--mint); box-shadow: 0 0 8px var(--mint); }
  .main { flex: 1; min-width: 0; padding: 22px 28px 64px; }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    flex-wrap: wrap; margin-bottom: 22px;
  }
  .topbar h1 { margin: 0; font-size: 24px; font-weight: 800; letter-spacing: -0.4px; }
  .topbar-sub { color: var(--muted); font-size: 13px; margin-top: 2px; }
  .search-box {
    display: flex; align-items: center; gap: 8px; background: var(--panel);
    border: 1px solid var(--border); border-radius: 999px; padding: 0 14px; height: 40px; min-width: 260px;
  }
  .search-box input {
    background: transparent; border: none; outline: none; color: var(--text); font: inherit; font-size: 13px; width: 100%;
  }
  .kpi-grid {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
    gap: 14px; margin-bottom: 20px;
  }
  .kpi {
    background: var(--panel); border: 1px solid var(--border); border-radius: 16px;
    padding: 16px 18px;
  }
  .kpi-label { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
  .kpi-val { font-size: 26px; font-weight: 800; font-family: var(--mono); }
  .kpi-sub { font-size: 11.5px; color: var(--text-2); margin-top: 4px; }
  .panel {
    background: var(--panel); border: 1px solid var(--border); border-radius: 18px;
    padding: 18px; margin-bottom: 18px;
  }
  .panel-head {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    flex-wrap: wrap; margin-bottom: 14px;
  }
  .panel-head h2, .panel-head h3 { margin: 0; font-size: 17px; font-weight: 750; }
  .controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  input, select, textarea {
    background: var(--card); border: 1px solid var(--border); color: var(--text);
    border-radius: 10px; padding: 9px 12px; font: inherit; font-size: 13px;
  }
  textarea { min-height: 84px; resize: vertical; width: 100%; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    border-radius: 10px; border: 1px solid var(--border); background: var(--card); color: var(--text);
    padding: 8px 13px; font: inherit; font-size: 12.5px; font-weight: 650; cursor: pointer;
    transition: all .14s ease; text-decoration: none;
  }
  .btn:hover { background: var(--card-2); border-color: rgba(255,255,255,0.22); }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn.mint { background: var(--mint); color: #052e16; border-color: transparent; }
  .btn.mint:hover { filter: brightness(1.06); }
  .btn.danger { background: var(--crimson-soft); color: #fecaca; border-color: rgba(239,68,68,0.4); }
  .btn.warn { background: var(--gold-soft); color: #fde68a; border-color: rgba(245,158,11,0.4); }
  .btn.blue { background: var(--blue-soft); color: #bfdbfe; border-color: rgba(59,130,246,0.4); }
  .pill {
    display: inline-flex; align-items: center; gap: 4px; padding: 3px 9px; border-radius: 999px;
    font-size: 11px; font-weight: 700; border: 1px solid transparent;
  }
  .pill.pending, .pill.open { background: var(--gold-soft); color: #fcd34d; border-color: rgba(245,158,11,0.35); }
  .pill.approved, .pill.active, .pill.resolved, .pill.visible { background: var(--mint-soft); color: #6ee7b7; border-color: rgba(52,211,153,0.35); }
  .pill.rejected, .pill.blocked, .pill.hidden { background: var(--crimson-soft); color: #fca5a5; border-color: rgba(239,68,68,0.35); }
  .pill.dismissed { background: rgba(148,163,184,0.14); color: var(--muted); border-color: var(--border); }
  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { text-align: left; color: var(--muted); font-weight: 600; font-size: 11.5px; text-transform: uppercase; letter-spacing: 0.4px; padding: 10px 10px; border-bottom: 1px solid var(--border); }
  td { padding: 11px 10px; border-bottom: 1px solid rgba(255,255,255,0.05); vertical-align: middle; }
  tr:hover td { background: rgba(255,255,255,0.02); }
  .thumb { width: 42px; height: 62px; border-radius: 7px; object-fit: cover; background: var(--card); border: 1px solid var(--border); display: block; }
  .filmstrip { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 8px; margin-bottom: 16px; }
  .strip-card {
    width: 126px; flex-shrink: 0; background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; overflow: hidden; cursor: pointer; transition: transform .16s ease, border-color .16s ease;
  }
  .strip-card:hover { transform: translateY(-3px); border-color: var(--mint); }
  .strip-card.selected { border-color: var(--mint); box-shadow: 0 0 0 1px var(--mint); }
  .strip-card img { width: 100%; aspect-ratio: 2/3; object-fit: cover; display: block; }
  .strip-title { padding: 7px 8px; font-size: 11.5px; font-weight: 650; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .mono { font-family: var(--mono); }
  .muted { color: var(--muted); font-size: 12px; }
  dialog {
    background: var(--panel); color: var(--text); border: 1px solid var(--border-strong);
    border-radius: 18px; padding: 20px; width: min(680px, calc(100vw - 24px));
    box-shadow: 0 24px 64px rgba(0,0,0,0.8);
  }
  dialog::backdrop { background: rgba(0,0,0,0.72); backdrop-filter: blur(4px); }
  .form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 12px 0; }
  .form-grid .full { grid-column: 1 / -1; }
  label.field { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--text-2); }
  .toast {
    position: fixed; right: 20px; bottom: 20px; z-index: 90;
    background: #131c26; border: 1px solid var(--mint); color: var(--text);
    padding: 11px 16px; border-radius: 12px; font-size: 13px;
    opacity: 0; pointer-events: none; transform: translateY(8px); transition: all .2s ease;
  }
  .toast.show { opacity: 1; transform: translateY(0); }
  @media (max-width: 880px) {
    body { flex-direction: column; }
    .sidebar { width: 100%; height: auto; position: static; }
    .form-grid { grid-template-columns: 1fr; }
  }
</style>
</head>
<body>
<aside class="sidebar">
  <div class="brand">
    <img src="/icon_app.png" alt="EdgeRec" onerror="this.style.display='none'"/>
    <div>
      <div class="brand-title">EdgeRec Admin</div>
      <div class="brand-sub">Quản trị kho phim &amp; thiết bị</div>
    </div>
  </div>
  <div>
    <div class="menu-label">Quản lý</div>
    <div class="nav-list">
      <button class="nav-btn active" data-sec="dashboard"><span>Dashboard</span><span class="nav-badge" id="bDash">•</span></button>
      <button class="nav-btn" data-sec="movies"><span>Movie Management</span><span class="nav-badge" id="bMovies">0</span></button>
      <button class="nav-btn" data-sec="contributions"><span>Contribution Management</span><span class="nav-badge warn" id="bContrib">0</span></button>
      <button class="nav-btn" data-sec="users"><span>User Management</span><span class="nav-badge" id="bUsers">0</span></button>
      <button class="nav-btn" data-sec="reports"><span>Reports</span><span class="nav-badge danger" id="bReports">0</span></button>
    </div>
  </div>
  <div class="sidebar-footer">
    <div class="realtime-pill"><span class="dot"></span><span id="flBgBadge">FL nền: Đang hoạt động</span></div>
    <a class="btn" href="/" target="_blank">Mở giao diện người dùng</a>
  </div>
</aside>

<main class="main">
  <div class="topbar">
    <div>
      <h1 id="pageTitle">Dashboard</h1>
      <div class="topbar-sub" id="pageSub">Tổng quan người dùng thiết bị, kho phim, đóng góp và báo cáo</div>
    </div>
    <div class="controls">
      <div class="search-box">
        <input id="globalSearch" placeholder="Tìm nhanh phim, thiết bị, báo cáo..."/>
      </div>
      <button class="btn" id="refreshBtn">Làm mới</button>
    </div>
  </div>
  <div id="content">Đang tải dữ liệu quản trị...</div>
</main>

<dialog id="adminModal"><div id="modalBody"></div></dialog>
<div class="toast" id="toast"></div>

<script>
const $ = s => document.querySelector(s);
let SEC = "dashboard";
let DATA = null;
let MOVIES = { items: [], total: 0, offset: 0, limit: 24 };
let MOVIE_FILTER = "all";
let SELECTED_MOVIE = null;
let CONTRIB_FILTER = "pending";
let REPORT_FILTER = "open";
let Q = "";

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
}
function fmtTime(ms) {
  if (!ms) return "—";
  try { return new Date(Number(ms)).toLocaleString("vi-VN"); } catch { return "—"; }
}
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 2600);
}

async function api(url, opts = {}) {
  const res = await fetch(url, { cache: "no-store", ...opts });
  const json = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(json.error || "Không thể xử lý yêu cầu lúc này.");
  return json;
}

document.querySelectorAll(".nav-btn").forEach(btn => {
  btn.onclick = () => {
    SEC = btn.dataset.sec;
    document.querySelectorAll(".nav-btn").forEach(x => x.classList.toggle("active", x.dataset.sec === SEC));
    render();
  };
});

$("#refreshBtn").onclick = () => loadAll();
$("#globalSearch").onkeydown = e => {
  if (e.key === "Enter") {
    Q = e.target.value.trim();
    if (SEC === "movies") loadMovies(0);
    else render();
  }
};

async function loadAll() {
  try {
    DATA = await api("/api/admin/overview");
    $("#bMovies").textContent = DATA.catalog.visibleMovies;
    $("#bContrib").textContent = DATA.summary.pendingContributions;
    $("#bUsers").textContent = DATA.summary.totalUsers;
    $("#bReports").textContent = DATA.summary.openReports;
    $("#flBgBadge").textContent = DATA.flBackgroundStatus || "FL nền: Tự động";
    await loadMovies(0, false);
    render();
  } catch (e) {
    toast(e.message);
  }
}

async function loadMovies(offset = 0, doRender = true) {
  const qs = new URLSearchParams({
    q: Q,
    filter: MOVIE_FILTER,
    offset: String(offset),
    limit: String(MOVIES.limit),
  });
  MOVIES = await api("/api/admin/movies?" + qs.toString());
  if (!SELECTED_MOVIE && MOVIES.items.length) SELECTED_MOVIE = MOVIES.items[0];
  if (doRender) render();
}

function setHeader(title, sub) {
  $("#pageTitle").textContent = title;
  $("#pageSub").textContent = sub;
}

function renderDashboard() {
  setHeader("Dashboard", "Thống kê người dùng thiết bị, kho phim, lượt đóng góp và báo cáo");
  const s = DATA.summary;
  const c = DATA.catalog;
  const pendingList = (DATA.contributions || []).filter(x => x.status === "pending").slice(0, 8);
  return `
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Người dùng (Thiết bị)</div><div class="kpi-val">${s.totalUsers}</div><div class="kpi-sub">${s.activeUsers} hoạt động · ${s.blockedUsers} bị khóa</div></div>
      <div class="kpi"><div class="kpi-label">Kho phim EdgeRec</div><div class="kpi-val" style="color:var(--mint);">${c.visibleMovies}</div><div class="kpi-sub">${c.hiddenMovies} đang ẩn · ${c.contributedMovies} từ đóng góp</div></div>
      <div class="kpi"><div class="kpi-label">Đóng góp chờ duyệt</div><div class="kpi-val" style="color:var(--gold);">${s.pendingContributions}</div><div class="kpi-sub">${s.approvedContributions} đã duyệt · ${s.rejectedContributions} từ chối</div></div>
      <div class="kpi"><div class="kpi-label">Báo cáo chưa xử lý</div><div class="kpi-val" style="color:#fca5a5;">${s.openReports}</div><div class="kpi-sub">Tổng ${s.totalReports} báo cáo</div></div>
    </div>
    <div class="panel">
      <div class="panel-head">
        <h3>Hàng đợi đóng góp phim gần nhất</h3>
        <button class="btn" onclick="jumpSec('contributions')">Xem tất cả</button>
      </div>
      ${pendingList.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Poster</th><th>Phim</th><th>Thiết bị gửi</th><th>Trạng thái</th><th>Cảnh báo</th><th>Thao tác</th></tr></thead>
        <tbody>${pendingList.map(x => `<tr>
          <td>${x.poster_url ? `<img class="thumb" src="${esc(x.poster_url)}"/>` : `<div class="thumb"></div>`}</td>
          <td><strong>${esc(x.local_title || x.title)}</strong><div class="muted">${esc(x.title)} · TMDB #${x.tmdb_id}</div></td>
          <td>${esc(x.device_name)}<div class="muted mono">${esc(x.device_id)}</div></td>
          <td><span class="pill pending">Chờ duyệt</span></td>
          <td>${x.duplicate_warning ? `<span class="pill rejected">${esc(x.duplicate_warning)}</span>` : `<span class="pill approved">Hợp lệ</span>`}</td>
          <td class="controls">
            <button class="btn mint" onclick="approveContrib(${x.id})">Duyệt</button>
            <button class="btn danger" onclick="rejectContrib(${x.id})">Từ chối</button>
          </td>
        </tr>`).join("")}</tbody></table></div>` : `<div class="muted">Hiện không có phim nào đang chờ duyệt.</div>`}
    </div>`;
}

function renderMovies() {
  setHeader("Movie Management", "Xem, thêm, sửa, ẩn hoặc xóa phim trong catalog chung");
  const sel = SELECTED_MOVIE;
  const strip = MOVIES.items.slice(0, 12).map(m => `
    <div class="strip-card ${sel && sel.movieId === m.movieId ? "selected" : ""}" onclick="selectMovie(${m.movieId})">
      ${m.posterUrl ? `<img src="${esc(m.posterUrl)}"/>` : `<div style="aspect-ratio:2/3;background:#1c2233;"></div>`}
      <div class="strip-title">${esc(m.localTitle || m.title)}</div>
    </div>`).join("");

  const detailCard = sel ? `
    <div class="panel">
      <div class="panel-head">
        <h3>Chi tiết phim đang chọn</h3>
        <div class="controls">
          <button class="btn blue" onclick="openEditMovieModal(${sel.movieId})">Sửa thông tin</button>
          <button class="btn warn" onclick="toggleHideMovie(${sel.movieId}, ${!sel.hidden})">${sel.hidden ? "Hiện lại phim" : "Ẩn phim"}</button>
          <button class="btn danger" onclick="deleteMovie(${sel.movieId})">Xóa phim</button>
        </div>
      </div>
      <div style="display:flex;gap:16px;flex-wrap:wrap;">
        ${sel.posterUrl ? `<img src="${esc(sel.posterUrl)}" style="width:110px;aspect-ratio:2/3;border-radius:10px;object-fit:cover;"/>` : ""}
        <div style="flex:1;min-width:240px;">
          <div style="font-size:19px;font-weight:800;margin-bottom:4px;">${esc(sel.localTitle || sel.title)}</div>
          <div class="muted" style="margin-bottom:8px;">Dataset: <span class="mono">${esc(sel.title)}</span> · Năm: ${sel.year || "—"} · TMDB ★ ${Number(sel.voteAverage || 0).toFixed(1)}</div>
          <div style="margin-bottom:8px;">${(sel.genres || []).map(g => `<span class="pill approved" style="margin-right:4px;">${esc(g)}</span>`).join("")}
            ${sel.hidden ? `<span class="pill hidden">Đang ẩn</span>` : `<span class="pill visible">Đang hiển thị</span>`}
          </div>
          <p style="font-size:13px;line-height:1.55;color:var(--text-2);margin:6px 0;">${esc(sel.overview || "Chưa có mô tả.")}</p>
          ${sel.trailerUrl ? `<a class="btn" href="${esc(sel.trailerUrl)}" target="_blank">Xem Trailer YouTube</a>` : `<span class="muted">Chưa có link trailer trực tiếp</span>`}
        </div>
      </div>
    </div>` : "";

  return `
    <div class="filmstrip">${strip}</div>
    ${detailCard}
    <div class="panel">
      <div class="panel-head">
        <div class="controls">
          <select id="movieFilterSel">
            <option value="all" ${MOVIE_FILTER === "all" ? "selected" : ""}>Tất cả phim (${MOVIES.total})</option>
            <option value="visible" ${MOVIE_FILTER === "visible" ? "selected" : ""}>Đang hiển thị</option>
            <option value="hidden" ${MOVIE_FILTER === "hidden" ? "selected" : ""}>Đang ẩn</option>
            <option value="contributed" ${MOVIE_FILTER === "contributed" ? "selected" : ""}>Phim đóng góp</option>
          </select>
        </div>
        <div class="controls">
          <button class="btn mint" onclick="openAddMovieModal()">+ Thêm phim mới</button>
        </div>
      </div>
      <div class="table-wrap"><table>
        <thead><tr><th>Poster</th><th>ID</th><th>Tên phim</th><th>Thể loại</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
        <tbody>${MOVIES.items.map(m => `<tr>
          <td>${m.posterUrl ? `<img class="thumb" src="${esc(m.posterUrl)}"/>` : `<div class="thumb"></div>`}</td>
          <td class="mono">#${m.movieId}</td>
          <td><strong>${esc(m.localTitle || m.title)}</strong><div class="muted">${esc(m.title)}</div></td>
          <td class="muted">${esc((m.genres || []).join(", "))}</td>
          <td>${m.hidden ? `<span class="pill hidden">Đang ẩn</span>` : `<span class="pill visible">Hiển thị</span>`}</td>
          <td class="controls">
            <button class="btn" onclick="selectMovie(${m.movieId})">Xem</button>
            <button class="btn blue" onclick="openEditMovieModal(${m.movieId})">Sửa</button>
            <button class="btn warn" onclick="toggleHideMovie(${m.movieId}, ${!m.hidden})">${m.hidden ? "Hiện" : "Ẩn"}</button>
            <button class="btn danger" onclick="deleteMovie(${m.movieId})">Xóa</button>
          </td>
        </tr>`).join("")}</tbody>
      </table></div>
      <div class="controls" style="justify-content:space-between;margin-top:12px;">
        <span class="muted">Hiển thị ${MOVIES.offset + 1}–${Math.min(MOVIES.offset + MOVIES.items.length, MOVIES.total)} / ${MOVIES.total}</span>
        <div class="controls">
          <button class="btn" ${MOVIES.offset <= 0 ? "disabled" : ""} onclick="loadMovies(${Math.max(0, MOVIES.offset - MOVIES.limit)})">Trang trước</button>
          <button class="btn" ${MOVIES.offset + MOVIES.items.length >= MOVIES.total ? "disabled" : ""} onclick="loadMovies(${MOVIES.offset + MOVIES.limit})">Trang sau</button>
        </div>
      </div>
    </div>`;
}

function renderContributions() {
  setHeader("Contribution Management", "Duyệt hoặc từ chối phim người dùng đóng góp từ ứng dụng");
  let list = DATA.contributions || [];
  if (CONTRIB_FILTER !== "all") list = list.filter(x => x.status === CONTRIB_FILTER);
  if (Q) {
    const ql = Q.toLowerCase();
    list = list.filter(x =>
      (x.title || "").toLowerCase().includes(ql) ||
      (x.local_title || "").toLowerCase().includes(ql) ||
      (x.device_name || "").toLowerCase().includes(ql)
    );
  }
  return `
    <div class="panel">
      <div class="panel-head">
        <div class="controls">
          <button class="btn ${CONTRIB_FILTER === "pending" ? "mint" : ""}" onclick="CONTRIB_FILTER='pending';render()">Chờ duyệt</button>
          <button class="btn ${CONTRIB_FILTER === "approved" ? "mint" : ""}" onclick="CONTRIB_FILTER='approved';render()">Đã duyệt</button>
          <button class="btn ${CONTRIB_FILTER === "rejected" ? "mint" : ""}" onclick="CONTRIB_FILTER='rejected';render()">Đã từ chối</button>
          <button class="btn ${CONTRIB_FILTER === "all" ? "mint" : ""}" onclick="CONTRIB_FILTER='all';render()">Tất cả</button>
        </div>
      </div>
      ${list.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Poster</th><th>Thông tin phim</th><th>Thiết bị gửi</th><th>Trùng lặp</th><th>Trạng thái</th><th>Thời gian</th><th>Thao tác</th></tr></thead>
        <tbody>${list.map(x => `<tr>
          <td>${x.poster_url ? `<img class="thumb" src="${esc(x.poster_url)}"/>` : `<div class="thumb"></div>`}</td>
          <td>
            <strong>${esc(x.local_title || x.title)}</strong>
            <div class="muted">${esc(x.title)} · TMDB #${x.tmdb_id} · ★ ${Number(x.vote_average || 0).toFixed(1)}</div>
            <div class="muted" style="max-width:340px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${esc(x.overview || "")}</div>
          </td>
          <td>${esc(x.device_name)}<div class="muted mono">${esc(x.device_id)}</div></td>
          <td>${x.duplicate_warning ? `<span class="pill rejected">${esc(x.duplicate_warning)}</span>` : `<span class="pill approved">Không trùng</span>`}</td>
          <td><span class="pill ${x.status}">${x.status === "pending" ? "Chờ duyệt" : x.status === "approved" ? "Đã duyệt" : "Từ chối"}</span></td>
          <td class="muted">${fmtTime(x.created_at)}</td>
          <td class="controls">
            <button class="btn" onclick="inspectContrib(${x.id})">Chi tiết</button>
            ${x.status === "pending" ? `
              <button class="btn mint" onclick="approveContrib(${x.id})">Duyệt</button>
              <button class="btn danger" onclick="rejectContrib(${x.id})">Từ chối</button>
            ` : ""}
          </td>
        </tr>`).join("")}</tbody></table></div>` : `<div class="muted">Không có yêu cầu đóng góp nào trong mục này.</div>`}
    </div>`;
}

function renderUsers() {
  setHeader("User Management", "Quản lý người dùng theo tên thiết bị");
  let users = DATA.users || [];
  if (Q) {
    const ql = Q.toLowerCase();
    users = users.filter(u =>
      (u.device_name || "").toLowerCase().includes(ql) ||
      (u.device_id || "").toLowerCase().includes(ql)
    );
  }
  return `
    <div class="panel">
      <div class="panel-head"><h3>Danh sách thiết bị (${users.length})</h3></div>
      ${users.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Tên thiết bị</th><th>Device ID</th><th>Nền tảng</th><th>Tương tác</th><th>Đóng góp</th><th>FL nền</th><th>Hoạt động cuối</th><th>Trạng thái</th><th>Thao tác</th></tr></thead>
        <tbody>${users.map(u => `<tr>
          <td><strong>${esc(u.device_name)}</strong></td>
          <td class="mono muted">${esc(u.device_id)}</td>
          <td><span class="pill blue">${esc(u.platform)}</span></td>
          <td class="mono">${u.interactions_count}</td>
          <td class="mono">${u.contributions_count}</td>
          <td class="mono">${u.fl_rounds}</td>
          <td class="muted">${fmtTime(u.last_seen)}</td>
          <td><span class="pill ${u.status}">${u.status === "active" ? "Hoạt động" : "Bị khóa"}</span></td>
          <td class="controls">
            <button class="btn" onclick="renameUser('${esc(u.device_id)}', '${esc(u.device_name)}')">Đổi tên</button>
            <button class="btn ${u.status === "active" ? "danger" : "mint"}" onclick="toggleUserBlock('${esc(u.device_id)}', '${u.status === "active" ? "blocked" : "active"}')">${u.status === "active" ? "Khóa" : "Mở khóa"}</button>
          </td>
        </tr>`).join("")}</tbody></table></div>` : `<div class="muted">Chưa có thiết bị nào kết nối.</div>`}
    </div>`;
}

function renderReports() {
  setHeader("Reports", "Xử lý báo cáo phim sai thông tin, hỏng trailer/poster hoặc trùng lặp");
  let reps = DATA.reports || [];
  if (REPORT_FILTER !== "all") reps = reps.filter(r => r.status === REPORT_FILTER);
  return `
    <div class="panel">
      <div class="panel-head">
        <div class="controls">
          <button class="btn ${REPORT_FILTER === "open" ? "mint" : ""}" onclick="REPORT_FILTER='open';render()">Chưa xử lý</button>
          <button class="btn ${REPORT_FILTER === "resolved" ? "mint" : ""}" onclick="REPORT_FILTER='resolved';render()">Đã xử lý</button>
          <button class="btn ${REPORT_FILTER === "dismissed" ? "mint" : ""}" onclick="REPORT_FILTER='dismissed';render()">Bỏ qua</button>
          <button class="btn ${REPORT_FILTER === "all" ? "mint" : ""}" onclick="REPORT_FILTER='all';render()">Tất cả</button>
        </div>
      </div>
      ${reps.length ? `<div class="table-wrap"><table>
        <thead><tr><th>Phim bị báo cáo</th><th>Loại lỗi</th><th>Mô tả</th><th>Thiết bị gửi</th><th>Trạng thái</th><th>Thời gian</th><th>Thao tác</th></tr></thead>
        <tbody>${reps.map(r => `<tr>
          <td><strong>${esc(r.movie_title)}</strong><div class="muted mono">ID #${r.movie_id}</div></td>
          <td><span class="pill warn">${esc(r.report_type)}</span></td>
          <td>${esc(r.description || "—")}</td>
          <td>${esc(r.device_name)}<div class="muted mono">${esc(r.device_id)}</div></td>
          <td><span class="pill ${r.status}">${r.status === "open" ? "Chờ xử lý" : r.status === "resolved" ? "Đã xử lý" : "Bỏ qua"}</span></td>
          <td class="muted">${fmtTime(r.created_at)}</td>
          <td class="controls">
            <button class="btn blue" onclick="openEditMovieModal(${r.movie_id})">Sửa phim</button>
            <button class="btn mint" onclick="resolveRep(${r.id}, 'resolved')">Đã xử lý</button>
            <button class="btn" onclick="resolveRep(${r.id}, 'dismissed')">Bỏ qua</button>
          </td>
        </tr>`).join("")}</tbody></table></div>` : `<div class="muted">Không có báo cáo nào trong mục này.</div>`}
    </div>`;
}

function render() {
  if (!DATA) return;
  const el = $("#content");
  if (SEC === "dashboard") el.innerHTML = renderDashboard();
  else if (SEC === "movies") {
    el.innerHTML = renderMovies();
    if ($("#movieFilterSel")) {
      $("#movieFilterSel").onchange = e => { MOVIE_FILTER = e.target.value; loadMovies(0); };
    }
  } else if (SEC === "contributions") el.innerHTML = renderContributions();
  else if (SEC === "users") el.innerHTML = renderUsers();
  else el.innerHTML = renderReports();
}

window.jumpSec = s => {
  SEC = s;
  document.querySelectorAll(".nav-btn").forEach(x => x.classList.toggle("active", x.dataset.sec === SEC));
  render();
};

window.selectMovie = id => {
  SELECTED_MOVIE = MOVIES.items.find(m => m.movieId === id) || SELECTED_MOVIE;
  render();
};

window.approveContrib = async id => {
  try {
    const res = await api(`/api/admin/contributions/${id}/approve`, { method: "POST", headers: {"Content-Type":"application/json"}, body: "{}" });
    toast(res.message || "Đã duyệt phim vào catalog chung.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.rejectContrib = async id => {
  const note = prompt("Lý do từ chối (tùy chọn):", "Phim trùng lặp hoặc thông tin chưa phù hợp") ?? "";
  try {
    await api(`/api/admin/contributions/${id}/reject`, {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ note }),
    });
    toast("Đã từ chối yêu cầu đóng góp.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.inspectContrib = id => {
  const x = (DATA.contributions || []).find(c => c.id === id);
  if (!x) return;
  $("#modalBody").innerHTML = `
    <h3 style="margin-top:0;">Chi tiết phim đóng góp</h3>
    <div style="display:flex;gap:14px;flex-wrap:wrap;">
      ${x.poster_url ? `<img src="${esc(x.poster_url)}" style="width:110px;aspect-ratio:2/3;border-radius:10px;object-fit:cover;"/>` : ""}
      <div style="flex:1;min-width:220px;">
        <div><strong>${esc(x.local_title || x.title)}</strong></div>
        <div class="muted">${esc(x.title)} · TMDB #${x.tmdb_id} · Năm ${x.year || "—"}</div>
        <div style="margin:6px 0;">${(x.genres || []).map(g => `<span class="pill approved">${esc(g)}</span>`).join(" ")}</div>
        <p style="font-size:13px;line-height:1.5;color:var(--text-2);">${esc(x.overview || "Chưa có mô tả.")}</p>
        ${x.trailer_url ? `<a class="btn" href="${esc(x.trailer_url)}" target="_blank">Mở Trailer YouTube</a>` : ""}
      </div>
    </div>
    <div class="controls" style="justify-content:flex-end;margin-top:16px;">
      ${x.status === "pending" ? `<button class="btn mint" onclick="closeModal();approveContrib(${x.id})">Duyệt &amp; Thêm vào Catalog</button>` : ""}
      <button class="btn" onclick="closeModal()">Đóng</button>
    </div>`;
  $("#adminModal").showModal();
};

window.closeModal = () => $("#adminModal").close();

window.openAddMovieModal = () => {
  $("#modalBody").innerHTML = `
    <h3 style="margin-top:0;">Thêm phim mới vào Catalog</h3>
    <div class="controls" style="margin-bottom:10px;">
      <input id="tmdbQuickQ" placeholder="Tìm nhanh trên TMDB theo tên..." style="flex:1;"/>
      <button class="btn blue" id="tmdbQuickBtn">Tìm TMDB</button>
    </div>
    <div id="tmdbQuickList" class="controls" style="margin-bottom:10px;"></div>
    <div class="form-grid">
      <label class="field">Tên gốc (Dataset) *<input id="mTitle"/></label>
      <label class="field">Tên tiếng Việt<input id="mLocal"/></label>
      <label class="field">Năm phát hành<input id="mYear" type="number"/></label>
      <label class="field">Thể loại (phân cách dấu phẩy)<input id="mGenres" value="Drama"/></label>
      <label class="field full">Poster URL<input id="mPoster"/></label>
      <label class="field full">Trailer YouTube URL<input id="mTrailer"/></label>
      <label class="field full">Mô tả<textarea id="mOverview"></textarea></label>
    </div>
    <div class="controls" style="justify-content:flex-end;">
      <button class="btn" onclick="closeModal()">Hủy</button>
      <button class="btn mint" id="saveNewMovieBtn">Lưu vào Catalog</button>
    </div>`;
  $("#tmdbQuickBtn").onclick = async () => {
    const q = $("#tmdbQuickQ").value.trim();
    if (!q) return;
    try {
      const res = await api("/api/contribute/search?q=" + encodeURIComponent(q));
      $("#tmdbQuickList").innerHTML = (res.results || []).slice(0, 5).map(c =>
        `<button class="btn" onclick="fillFromTmdb(${c.tmdbId})">${esc(c.localTitle || c.originalTitle)} (${c.year || "—"})</button>`
      ).join("") || `<span class="muted">Không thấy kết quả TMDB.</span>`;
    } catch (e) { toast(e.message); }
  };
  $("#saveNewMovieBtn").onclick = async () => {
    try {
      await api("/api/admin/movies", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({
          title: $("#mTitle").value,
          localTitle: $("#mLocal").value,
          year: Number($("#mYear").value) || null,
          genres: $("#mGenres").value.split(",").map(s => s.trim()).filter(Boolean),
          posterUrl: $("#mPoster").value,
          trailerUrl: $("#mTrailer").value,
          overview: $("#mOverview").value,
        }),
      });
      closeModal();
      toast("Đã thêm phim mới vào catalog.");
      await loadAll();
    } catch (e) { toast(e.message); }
  };
  $("#adminModal").showModal();
};

window.fillFromTmdb = async tmdbId => {
  try {
    const res = await api("/api/contribute/preview", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ tmdbId }),
    });
    const m = res.movie;
    if (!m) return;
    $("#mTitle").value = m.title || "";
    $("#mLocal").value = m.localTitle || "";
    $("#mYear").value = m.year || "";
    $("#mGenres").value = (m.genres || []).join(", ");
    $("#mPoster").value = m.posterUrl || "";
    $("#mTrailer").value = m.trailerUrl || "";
    $("#mOverview").value = m.overview || "";
  } catch (e) { toast(e.message); }
};

window.openEditMovieModal = async movieId => {
  let m = MOVIES.items.find(x => x.movieId === movieId);
  if (!m) {
    m = await api(`/api/movie?id=${movieId}`).catch(() => null);
  }
  if (!m) { toast("Không tìm thấy phim để sửa."); return; }
  $("#modalBody").innerHTML = `
    <h3 style="margin-top:0;">Chỉnh sửa phim #${m.movieId}</h3>
    <div class="form-grid">
      <label class="field">Tên gốc (Dataset)<input id="eTitle" value="${esc(m.title)}"/></label>
      <label class="field">Tên tiếng Việt<input id="eLocal" value="${esc(m.localTitle || "")}"/></label>
      <label class="field">Năm phát hành<input id="eYear" type="number" value="${m.year || ""}"/></label>
      <label class="field">Thể loại (dấu phẩy)<input id="eGenres" value="${esc((m.genres || []).join(", "))}"/></label>
      <label class="field full">Poster URL<input id="ePoster" value="${esc(m.posterUrl || "")}"/></label>
      <label class="field full">Trailer YouTube URL<input id="eTrailer" value="${esc(m.trailerUrl || "")}"/></label>
      <label class="field full">Mô tả<textarea id="eOverview">${esc(m.overview || "")}</textarea></label>
    </div>
    <div class="controls" style="justify-content:flex-end;">
      <button class="btn" onclick="closeModal()">Hủy</button>
      <button class="btn mint" id="saveEditBtn">Lưu thay đổi</button>
    </div>`;
  $("#saveEditBtn").onclick = async () => {
    try {
      await api(`/api/admin/movies/${m.movieId}`, {
        method: "PUT", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({
          title: $("#eTitle").value,
          localTitle: $("#eLocal").value,
          year: Number($("#eYear").value) || null,
          genres: $("#eGenres").value.split(",").map(s => s.trim()).filter(Boolean),
          posterUrl: $("#ePoster").value,
          trailerUrl: $("#eTrailer").value,
          overview: $("#eOverview").value,
        }),
      });
      closeModal();
      toast("Đã cập nhật thông tin phim.");
      await loadAll();
    } catch (e) { toast(e.message); }
  };
  $("#adminModal").showModal();
};

window.toggleHideMovie = async (movieId, hidden) => {
  try {
    await api(`/api/admin/movies/${movieId}/visibility`, {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ hidden }),
    });
    toast(hidden ? "Đã ẩn phim khỏi catalog." : "Đã hiển thị lại phim.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.deleteMovie = async movieId => {
  if (!confirm("Bạn chắc chắn muốn xóa phim này khỏi catalog?")) return;
  try {
    await api(`/api/admin/movies/${movieId}`, { method: "DELETE" });
    if (SELECTED_MOVIE && SELECTED_MOVIE.movieId === movieId) SELECTED_MOVIE = null;
    toast("Đã xóa phim khỏi catalog.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.renameUser = async (deviceId, oldName) => {
  const next = prompt("Tên thiết bị mới:", oldName);
  if (!next || !next.trim()) return;
  try {
    await api(`/api/admin/users/${encodeURIComponent(deviceId)}`, {
      method: "PUT", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ deviceName: next.trim() }),
    });
    toast("Đã cập nhật tên thiết bị.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.toggleUserBlock = async (deviceId, status) => {
  try {
    await api(`/api/admin/users/${encodeURIComponent(deviceId)}`, {
      method: "PUT", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ status }),
    });
    toast(status === "blocked" ? "Đã khóa thiết bị." : "Đã mở khóa thiết bị.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

window.resolveRep = async (id, status) => {
  try {
    await api(`/api/admin/reports/${id}`, {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({ status }),
    });
    toast("Đã cập nhật trạng thái báo cáo.");
    await loadAll();
  } catch (e) { toast(e.message); }
};

loadAll();
setInterval(() => {
  const dlg = document.querySelector("#adminModal");
  if (!dlg || !dlg.open) {
    loadAll();
  }
}, 5000);
</script>
</body>
</html>
"""
