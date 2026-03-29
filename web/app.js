/**
 * Polymarket Bot — Dashboard Frontend
 * Polls /api/v1/dashboard/ every 5s and updates the DOM.
 */

const API_BASE = "/api/v1";
const REFRESH_INTERVAL_MS = 5000;

let _loopRunning = false;
let _refreshTimer = null;
let _progressTimer = null;
let _progressStart = null;

// ──────────────────────────────────────────────────────────────────────────────
// Bootstrap
// ──────────────────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  fetchDashboard();
  startRefreshCycle();
});

function startRefreshCycle() {
  if (_refreshTimer) clearInterval(_refreshTimer);
  _refreshTimer = setInterval(fetchDashboard, REFRESH_INTERVAL_MS);
  animateRefreshBar();
}

function animateRefreshBar() {
  if (_progressTimer) clearInterval(_progressTimer);
  _progressStart = Date.now();
  const bar = document.getElementById("refresh-progress");

  _progressTimer = setInterval(() => {
    const elapsed = Date.now() - _progressStart;
    const pct = Math.min((elapsed / REFRESH_INTERVAL_MS) * 100, 100);
    bar.style.width = pct + "%";
    if (pct >= 100) {
      _progressStart = Date.now();
    }
  }, 50);
}

// ──────────────────────────────────────────────────────────────────────────────
// Data Fetch
// ──────────────────────────────────────────────────────────────────────────────
async function fetchDashboard() {
  try {
    const res = await fetch(`${API_BASE}/dashboard/`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    renderDashboard(data);
    document.getElementById("last-updated").textContent =
      "Updated " + new Date().toLocaleTimeString();
  } catch (err) {
    showToast("Dashboard fetch failed: " + err.message, "error");
  }
}

// ──────────────────────────────────────────────────────────────────────────────
// Render
// ──────────────────────────────────────────────────────────────────────────────
function renderDashboard(d) {
  renderFlags(d.system_flags || {});
  renderLoopStats(d.loop_stats || {});
  renderTrackerStats(d.tracker_stats || {});
  renderRegistry(d.registry_summary || {});
  renderPositionsSummary(d.positions_summary || {});
  renderOrdersSummary(d.orders_summary || {});
  renderSignals(d.recent_signals || []);
  renderOpenPositions(d.open_positions || []);
  renderRecentOrders(d.recent_orders || []);
  renderInterventions(d.recent_interventions || []);
  renderMarketList(d.registry_summary || {});
}

// System flags
function renderFlags(flags) {
  const safeMode = flags.safe_mode || false;
  const exitOnly = flags.exit_only_mode || false;

  // Header badge
  const badge = document.getElementById("system-mode-badge");
  if (safeMode) {
    badge.textContent = "PAUSED";
    badge.className = "pill pill-red";
    document.getElementById("btn-pause").style.display = "none";
    document.getElementById("btn-resume").style.display = "";
  } else if (exitOnly) {
    badge.textContent = "EXIT ONLY";
    badge.className = "pill pill-yellow";
    document.getElementById("btn-pause").style.display = "";
    document.getElementById("btn-resume").style.display = "none";
  } else {
    badge.textContent = "LIVE";
    badge.className = "pill pill-green";
    document.getElementById("btn-pause").style.display = "";
    document.getElementById("btn-resume").style.display = "none";
  }

  // Flag pills
  document.getElementById("flag-safe-mode").innerHTML =
    "Safe Mode: " + pill(safeMode ? "ON" : "OFF", safeMode ? "red" : "green");
  document.getElementById("flag-exit-only").innerHTML =
    "Exit Only: " + pill(exitOnly ? "ON" : "OFF", exitOnly ? "yellow" : "green");
}

// Loop stats
function renderLoopStats(s) {
  _loopRunning = s.is_running || false;
  const statusText = _loopRunning ? "Running" : "Stopped";
  const statusColor = _loopRunning ? "green" : "red";
  document.getElementById("stat-loop-status").innerHTML = pill(statusText, statusColor);
  document.getElementById("stat-loop-ticks").textContent = fmt(s.tick_count);
  document.getElementById("btn-toggle-loop").textContent = _loopRunning ? "Stop Loop" : "Start Loop";
  document.getElementById("btn-toggle-loop").className = _loopRunning
    ? "btn btn-warning btn-sm"
    : "btn btn-success btn-sm";
}

// Tracker stats
function renderTrackerStats(s) {
  document.getElementById("stat-tracker-ticks").textContent = fmt(s.tick_count);
  const storm = s.error_storm_active || false;
  document.getElementById("stat-error-storm").innerHTML = pill(
    storm ? "ACTIVE" : "None",
    storm ? "red" : "green"
  );
}

// Registry summary
function renderRegistry(r) {
  document.getElementById("stat-total-markets").textContent = fmt(r.total || 0);
  document.getElementById("stat-tradeable").textContent = fmt(r.tradeable || 0);
  document.getElementById("stat-blacklisted").textContent = fmt(r.blacklisted || 0);
  document.getElementById("stat-stale").textContent = fmt(r.stale || 0);
}

// Positions summary
function renderPositionsSummary(p) {
  document.getElementById("stat-open-positions").textContent = fmt(p.open_count || 0);
  const todayPnl = p.today_pnl || 0;
  const el = document.getElementById("stat-today-pnl");
  el.textContent = fmtUsd(todayPnl);
  el.className = "stat-value " + pnlClass(todayPnl);

  const realized = p.total_realized_pnl || 0;
  const realEl = document.getElementById("stat-total-realized");
  realEl.textContent = fmtUsd(realized);
  realEl.className = "stat-value " + pnlClass(realized);

  const wr = p.win_rate || 0;
  document.getElementById("stat-win-rate").textContent = (wr * 100).toFixed(1) + "%";
}

// Orders summary
function renderOrdersSummary(o) {
  document.getElementById("stat-today-orders").textContent = fmt(o.total || 0);
  const fr = o.fill_rate || 0;
  document.getElementById("stat-fill-rate").textContent = (fr * 100).toFixed(1) + "%";
  document.getElementById("stat-simulated-orders").textContent = fmt(o.simulated || 0);
}

// Recent signals table
function renderSignals(signals) {
  const tbody = document.getElementById("signals-tbody");
  if (!signals.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="text-muted text-center">No signals yet</td></tr>';
    return;
  }
  tbody.innerHTML = signals.map(s => `
    <tr>
      <td class="text-truncate" title="${esc(s.market_id || "")}">${esc(shortSlug(s.market_id || ""))}</td>
      <td>${signalPill(s.signal_type)}</td>
      <td>${fmtPct(s.confidence)}</td>
      <td class="text-muted">${fmtTime(s.created_at)}</td>
    </tr>
  `).join("");
}

// Open positions table
function renderOpenPositions(positions) {
  const tbody = document.getElementById("positions-tbody");
  if (!positions.length) {
    tbody.innerHTML = '<tr><td colspan="5" class="text-muted text-center">No open positions</td></tr>';
    return;
  }
  tbody.innerHTML = positions.map(p => {
    const pnl = p.unrealized_pnl || 0;
    return `
      <tr>
        <td class="text-truncate" title="${esc(p.market_id || "")}">${esc(shortSlug(p.market_id || ""))}</td>
        <td>${sidePill(p.side)}</td>
        <td>${fmtPrice(p.entry_price)}</td>
        <td>${fmtPrice(p.current_price)}</td>
        <td class="${pnlClass(pnl)}">${fmtUsd(pnl)}</td>
      </tr>
    `;
  }).join("");
}

// Recent orders table
function renderRecentOrders(orders) {
  const tbody = document.getElementById("orders-tbody");
  if (!orders.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="text-muted text-center">No orders yet</td></tr>';
    return;
  }
  tbody.innerHTML = orders.map(o => `
    <tr>
      <td class="text-truncate text-mono" title="${esc(o.client_order_id || "")}">${esc(shortId(o.client_order_id || ""))}</td>
      <td class="text-truncate" title="${esc(o.market_id || "")}">${esc(shortSlug(o.market_id || ""))}</td>
      <td>${sidePill(o.side)}</td>
      <td>${fmtPrice(o.price)}</td>
      <td>${fmtUsd(o.size_usdc)}</td>
      <td>${statusPill(o.status)}</td>
      <td>${o.is_simulated ? pill("SIM", "blue") : pill("LIVE", "green")}</td>
      <td class="text-muted">${fmtTime(o.created_at)}</td>
    </tr>
  `).join("");
}

// Interventions table
function renderInterventions(items) {
  const tbody = document.getElementById("interventions-tbody");
  if (!items.length) {
    tbody.innerHTML = '<tr><td colspan="4" class="text-muted text-center">No interventions</td></tr>';
    return;
  }
  tbody.innerHTML = items.map(i => `
    <tr>
      <td>${pill(esc(i.intervention_type || ""), "blue")}</td>
      <td>${esc(i.target_market_id || i.target || "—")}</td>
      <td class="text-truncate" title="${esc(i.reason || "")}">${esc(i.reason || "—")}</td>
      <td class="text-muted">${fmtTime(i.created_at)}</td>
    </tr>
  `).join("");
}

// Market list cards
function renderMarketList(r) {
  const list = document.getElementById("market-list");
  const markets = r.markets || [];
  document.getElementById("market-count").textContent =
    markets.length ? `(${markets.length})` : "";

  if (!markets.length) {
    list.innerHTML = '<div class="text-muted text-center" style="padding:24px">No markets loaded</div>';
    return;
  }

  list.innerHTML = markets.map(m => {
    const isBlacklisted = m.is_blacklisted || false;
    const isTradeable = m.is_tradeable || false;
    const yesPrice = m.yes_price != null ? m.yes_price : null;
    const noPrice = m.no_price != null ? m.no_price : null;

    return `
      <div class="market-item ${isBlacklisted ? "market-blacklisted" : ""}">
        <div class="market-item-header">
          <span class="market-item-slug" title="${esc(m.market_id || "")}">${esc(shortSlug(m.slug || m.market_id || ""))}</span>
          <div class="market-item-badges">
            ${isTradeable ? pill("tradeable", "green") : ""}
            ${isBlacklisted ? pill("blacklisted", "red") : ""}
            ${!isTradeable && !isBlacklisted ? pill("inactive", "muted") : ""}
          </div>
        </div>
        <div class="market-item-prices">
          ${yesPrice != null ? `<span class="price-yes">YES ${fmtPrice(yesPrice)}</span>` : ""}
          ${noPrice != null ? `<span class="price-no">NO ${fmtPrice(noPrice)}</span>` : ""}
        </div>
        <div class="market-item-actions">
          ${!isBlacklisted
            ? `<button class="btn btn-danger btn-xs" onclick="blacklistMarket('${esc(m.slug || m.market_id || "")}')">Blacklist</button>`
            : `<button class="btn btn-success btn-xs" onclick="whitelistMarket('${esc(m.slug || m.market_id || "")}')">Whitelist</button>`
          }
        </div>
      </div>
    `;
  }).join("");
}

// ──────────────────────────────────────────────────────────────────────────────
// Actions
// ──────────────────────────────────────────────────────────────────────────────
async function toggleLoop() {
  const url = _loopRunning
    ? `${API_BASE}/trading/stop`
    : `${API_BASE}/trading/start`;
  await postAction(url, {}, _loopRunning ? "Loop stopped" : "Loop started");
  await fetchDashboard();
}

async function pauseSystem() {
  await postAction(`${API_BASE}/interventions/pause`, { reason: "Manual pause via dashboard" }, "System paused");
  await fetchDashboard();
}

async function resumeSystem() {
  await postAction(`${API_BASE}/interventions/resume`, { reason: "Manual resume via dashboard" }, "System resumed");
  await fetchDashboard();
}

async function emergencyStop() {
  if (!confirm("Emergency stop will close ALL simulated positions. Continue?")) return;
  await postAction(`${API_BASE}/interventions/emergency-stop`, { reason: "Emergency stop via dashboard" }, "Emergency stop executed");
  await fetchDashboard();
}

async function blacklistMarket(slug) {
  if (!slug) return;
  await postAction(`${API_BASE}/interventions/blacklist/${encodeURIComponent(slug)}`, { reason: "Blacklisted via dashboard" }, `Blacklisted: ${slug}`);
  await fetchDashboard();
}

async function whitelistMarket(slug) {
  if (!slug) return;
  await postAction(`${API_BASE}/interventions/whitelist/${encodeURIComponent(slug)}`, { reason: "Whitelisted via dashboard" }, `Whitelisted: ${slug}`);
  await fetchDashboard();
}

async function postAction(url, body, successMsg) {
  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    showToast(successMsg, "success");
  } catch (err) {
    showToast("Action failed: " + err.message, "error");
  }
}

// ──────────────────────────────────────────────────────────────────────────────
// Toast
// ──────────────────────────────────────────────────────────────────────────────
function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.textContent = message;
  container.appendChild(toast);
  // Trigger animation
  requestAnimationFrame(() => toast.classList.add("toast-visible"));
  setTimeout(() => {
    toast.classList.remove("toast-visible");
    setTimeout(() => toast.remove(), 400);
  }, 3500);
}

// ──────────────────────────────────────────────────────────────────────────────
// Helpers
// ──────────────────────────────────────────────────────────────────────────────
function esc(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmt(n) {
  if (n == null) return "--";
  return Number(n).toLocaleString();
}

function fmtUsd(n) {
  if (n == null) return "--";
  const v = Number(n);
  return (v >= 0 ? "+" : "") + "$" + Math.abs(v).toFixed(2);
}

function fmtPrice(n) {
  if (n == null) return "--";
  return "$" + Number(n).toFixed(3);
}

function fmtPct(n) {
  if (n == null) return "--";
  return (Number(n) * 100).toFixed(1) + "%";
}

function fmtTime(iso) {
  if (!iso) return "--";
  try {
    return new Date(iso).toLocaleTimeString();
  } catch {
    return iso;
  }
}

function pnlClass(v) {
  if (v > 0) return "pnl-positive";
  if (v < 0) return "pnl-negative";
  return "";
}

function shortSlug(s) {
  if (!s) return "";
  if (s.length <= 30) return s;
  return s.slice(0, 28) + "…";
}

function shortId(s) {
  if (!s) return "";
  if (s.length <= 20) return s;
  return s.slice(0, 8) + "…" + s.slice(-6);
}

function pill(text, color) {
  return `<span class="pill pill-${color}">${text}</span>`;
}

function sidePill(side) {
  if (!side) return "--";
  const s = String(side).toUpperCase();
  return s === "BUY" ? pill("BUY", "green") : pill("SELL", "red");
}

function statusPill(status) {
  if (!status) return "--";
  const s = String(status).toLowerCase();
  const colorMap = { filled: "green", pending: "yellow", failed: "red", cancelled: "muted" };
  return pill(s.toUpperCase(), colorMap[s] || "muted");
}

function signalPill(type) {
  if (!type) return "--";
  const s = String(type).toUpperCase();
  const colorMap = { BUY: "green", SELL: "red", HOLD: "muted", NO_TRADE: "muted" };
  return pill(s, colorMap[s] || "blue");
}
