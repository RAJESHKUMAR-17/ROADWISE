/**
 * Shared ROADWISE frontend utilities, RBAC auth/session manager, role-aware navbar & profile badge,
 * authenticated PDF downloader, CSV exporter, and home/about loaders.
 */

const API_BASE = (() => {
  const custom = localStorage.getItem("urban_risk_api_base");
  if (custom) return custom.replace(/\/+$/, "");
  const { protocol, hostname, port } = window.location;
  if (protocol.startsWith("http") && (port === "8000" || port === "")) {
    return window.location.origin;
  }
  if (protocol.startsWith("http") && hostname) {
    return `${protocol}//${hostname}:8000`;
  }
  return "http://127.0.0.1:8000";
})();

const TOKEN_STORAGE_KEY = "roadwise_access_token";
const USER_STORAGE_KEY = "roadwise_user_profile";
const PUBLIC_PAGES = new Set(["home", "about", "login", "register", "prediction"]);

let currentAuthUser = null;
let authProbePromise = null;

function getStoredToken() {
  return localStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function saveAuthSession(token, user) {
  if (token) localStorage.setItem(TOKEN_STORAGE_KEY, token);
  if (user) {
    localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
    currentAuthUser = user;
  }
}

function clearAuthSession() {
  localStorage.removeItem(TOKEN_STORAGE_KEY);
  localStorage.removeItem(USER_STORAGE_KEY);
  currentAuthUser = null;
  authProbePromise = null;
}

const BRAND_SHIELD_SVG = `
  <svg width="32" height="32" viewBox="0 0 32 32" fill="none" aria-hidden="true">
    <path d="M16 2L4.5 6.5V15.4C4.5 22.8 9.4 29.2 16 30.8C22.6 29.2 27.5 22.8 27.5 15.4V6.5L16 2Z" fill="#1e294b"/>
    <path d="M9.5 26L13.2 8.5" stroke="rgba(248,250,252,0.24)" stroke-width="1.2" stroke-linecap="round"/>
    <path d="M22.5 26L18.8 8.5" stroke="rgba(248,250,252,0.24)" stroke-width="1.2" stroke-linecap="round"/>
    <path d="M16 7.5V11.5M16 14.5V18.5M16 21.5V25" stroke="#f06449" stroke-width="2.2" stroke-linecap="round"/>
  </svg>
`;

async function apiFetch(path, options = {}) {
  const url = `${API_BASE}${path}`;
  const tok = getStoredToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (tok && !headers.Authorization) {
    headers.Authorization = `Bearer ${tok}`;
  }

  const resp = await fetch(url, {
    credentials: "include",
    ...options,
    headers,
  });

  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (errBody.detail) {
        detail = Array.isArray(errBody.detail)
          ? errBody.detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
          : String(errBody.detail);
      }
    } catch (_) {}
    const err = new Error(detail);
    err.status = resp.status;
    throw err;
  }
  return resp.json();
}

async function downloadProtectedPdf(pdfPath, filename = "ROADWISE_Risk_Report.pdf") {
  const tok = getStoredToken();
  const headers = {};
  if (tok) headers.Authorization = `Bearer ${tok}`;

  const resp = await fetch(`${API_BASE}${pdfPath}`, {
    credentials: "include",
    headers,
  });
  if (!resp.ok) {
    let msg = `PDF download failed (HTTP ${resp.status})`;
    try {
      const err = await resp.json();
      if (err.detail) msg = String(err.detail);
    } catch (_) {}
    alert(msg);
    return;
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

async function logoutUser() {
  try {
    await apiFetch("/api/auth/logout", { method: "POST" });
  } catch (_) {}
  clearAuthSession();
  window.location.href = "login.html?reason=logged_out";
}

function getNavItemsForUser(user) {
  if (!user) {
    return [
      { id: "home", label: "Home", href: "index.html" },
      { id: "prediction", label: "Predict Risk", href: "prediction.html" },
      { id: "register", label: "Register", href: "register.html" },
      { id: "login", label: "Sign In", href: "login.html" },
      { id: "about", label: "About", href: "about.html" },
    ];
  }
  if (user.role === "general_public") {
    return [
      { id: "public-dashboard", label: "My Dashboard", href: "public-dashboard.html" },
      { id: "prediction", label: "Predict Risk", href: "prediction.html" },
      { id: "history", label: "My History", href: "history.html" },
    ];
  }
  if (user.role === "traffic_police") {
    return [
      { id: "police-dashboard", label: "Police Dashboard", href: "police-dashboard.html" },
      { id: "prediction", label: "Predict Risk", href: "prediction.html" },
      { id: "analytics", label: "Risk Map", href: "analytics.html" },
      { id: "clusters", label: "Clusters", href: "clusters.html" },
      { id: "reports", label: "Reports", href: "reports.html" },
      { id: "history", label: "History", href: "history.html" },
    ];
  }
  if (user.role === "emergency_services") {
    return [
      { id: "ems-dashboard", label: "EMS Dashboard", href: "ems-dashboard.html" },
      { id: "prediction", label: "Predict Risk", href: "prediction.html" },
      { id: "analytics", label: "Risk Map", href: "analytics.html" },
      { id: "clusters", label: "Clusters", href: "clusters.html" },
      { id: "reports", label: "Reports", href: "reports.html" },
      { id: "history", label: "History", href: "history.html" },
    ];
  }
  if (user.role === "administrator") {
    return [
      { id: "admin-dashboard", label: "Admin Console", href: "admin-dashboard.html" },
      { id: "prediction", label: "Predict Risk", href: "prediction.html" },
      { id: "analytics", label: "Risk Map", href: "analytics.html" },
      { id: "clusters", label: "Clusters", href: "clusters.html" },
      { id: "reports", label: "Reports", href: "reports.html" },
      { id: "history", label: "History", href: "history.html" },
    ];
  }
  return [];
}

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtNum(val) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return Number(val).toLocaleString("en-US");
}

function fmtPct(val, decimals = 1) {
  if (val === null || val === undefined || Number.isNaN(Number(val))) return "—";
  return `${Number(val).toFixed(decimals)}%`;
}

function fmtCounty(county) {
  const s = String(county || "").trim();
  if (!s) return "";
  if (/\b(county|city|parish|borough|municipality)\b/i.test(s)) return s;
  return `${s} County`;
}

function riskBadgeHtml(level) {
  const upper = String(level || "").toUpperCase();
  let cls = "badge";
  if (upper.includes("HIGH") || upper.includes("INCREASES")) cls = "badge-high";
  else if (upper.includes("MEDIUM")) cls = "badge-medium";
  else if (upper.includes("LOW")) cls = "badge-low";
  else if (upper.includes("BEST")) cls = "badge-coral";
  return `<span class="badge ${cls}">${escapeHtml(level)}</span>`;
}

function downloadCsvFile(filename, headers, rows) {
  const escapeCell = (v) => {
    const str = v === null || v === undefined ? "" : String(v);
    if (/[",\n]/.test(str)) return `"${str.replace(/"/g, '""')}"`;
    return str;
  };
  const csvLines = [
    headers.map(escapeCell).join(","),
    ...rows.map((r) => r.map(escapeCell).join(",")),
  ];
  const blob = new Blob([csvLines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(link.href);
}

function renderShell(activePage, user = null) {
  const navItems = getNavItemsForUser(user);
  const navEl = document.getElementById("navbar-root");
  if (navEl) {
    const linksHtml = navItems
      .map(
        (item) =>
          `<a href="${item.href}" class="${item.id === activePage ? "active" : ""}">${item.label}</a>`
      )
      .join("");

    const rolePillClass = user?.role === "traffic_police" ? "police" : "";
    const actionsHtml = user
      ? `
        <span class="profile-chip" id="user-profile-chip" title="${escapeHtml(user.email)}">
          <span class="profile-name-hide-sm"><strong>${escapeHtml(user.full_name)}</strong></span>
          <span class="profile-role-pill ${rolePillClass}">${escapeHtml(user.role_display)}</span>
        </span>
        <button type="button" id="nav-logout-btn" class="btn btn-outline btn-sm">Logout</button>
      `
      : `
        <span class="status-pill" id="api-status-pill" title="FastAPI, MySQL & ML pipeline status">
          <span class="status-dot"></span>
          <span id="api-status-text">Checking API...</span>
        </span>
        <a href="login.html" class="btn btn-coral btn-sm">Sign In</a>
      `;

    const mobileAuthFooter = user
      ? `
        <div class="profile-chip" style="justify-content:space-between; width:100%;">
          <strong>${escapeHtml(user.full_name)}</strong>
          <span class="profile-role-pill ${rolePillClass}">${escapeHtml(user.role_display)}</span>
        </div>
        <button type="button" id="mobile-logout-btn" class="btn btn-coral" style="width:100%;">Logout</button>
      `
      : `
        <span class="status-pill" id="mobile-status-pill" style="justify-content:center;">
          <span class="status-dot"></span>
          <span id="mobile-status-text">Checking API...</span>
        </span>
        <a href="login.html" class="btn btn-coral" style="width:100%;">Sign In</a>
      `;

    navEl.innerHTML = `
      <header class="navbar">
        <div class="nav-container">
          <a href="${user ? escapeHtml(user.dashboard_url) : "index.html"}" class="brand">
            ${BRAND_SHIELD_SVG}
            <span class="brand-text">
              <span class="brand-title">URBAN<span>RISK</span></span>
              <span class="brand-sub">ROADWISE · Traffic Police &amp; Emergency Services</span>
            </span>
          </a>

          <nav class="nav-links" aria-label="Primary navigation">${linksHtml}</nav>

          <div class="nav-actions">
            ${actionsHtml}
            <button type="button" class="nav-toggle" id="nav-toggle-btn" aria-label="Open menu">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <line x1="3" y1="6" x2="21" y2="6"></line>
                <line x1="3" y1="12" x2="21" y2="12"></line>
                <line x1="3" y1="18" x2="21" y2="18"></line>
              </svg>
            </button>
          </div>
        </div>
      </header>

      <div class="drawer-backdrop" id="drawer-backdrop"></div>
      <aside class="mobile-drawer" id="mobile-drawer" aria-label="Mobile navigation">
        <div style="display:flex; justify-content:space-between; align-items:center; padding-bottom:0.75rem; border-bottom:1px solid var(--border);">
          <strong style="font-size:0.95rem; color:var(--primary);">Navigate</strong>
          <button type="button" class="btn btn-outline btn-sm" id="drawer-close-btn">Close</button>
        </div>
        <div class="drawer-links">${linksHtml}</div>
        <div style="margin-top:auto; display:flex; flex-direction:column; gap:0.65rem;">
          ${mobileAuthFooter}
        </div>
      </aside>
    `;

    const toggleBtn = document.getElementById("nav-toggle-btn");
    const closeBtn = document.getElementById("drawer-close-btn");
    const backdrop = document.getElementById("drawer-backdrop");
    const drawer = document.getElementById("mobile-drawer");

    const closeDrawer = () => {
      drawer?.classList.remove("open");
      backdrop?.classList.remove("open");
    };
    toggleBtn?.addEventListener("click", () => {
      drawer?.classList.add("open");
      backdrop?.classList.add("open");
    });
    closeBtn?.addEventListener("click", closeDrawer);
    backdrop?.addEventListener("click", closeDrawer);

    document.getElementById("nav-logout-btn")?.addEventListener("click", logoutUser);
    document.getElementById("mobile-logout-btn")?.addEventListener("click", logoutUser);
  }

  const footerEl = document.getElementById("footer-root");
  if (footerEl) {
    const footerNav = navItems
      .map((item) => `<a href="${item.href}">${item.label}</a>`)
      .join("");

    footerEl.innerHTML = `
      <footer class="footer-wrap">
        <div class="road-dash" style="opacity:0.85;"></div>
        <div class="footer-inner">
          <div>
            <div style="display:flex; align-items:center; gap:0.6rem; margin-bottom:0.85rem;">
              ${BRAND_SHIELD_SVG}
              <div>
                <div style="font-weight:800; letter-spacing:0.08em; font-size:1rem;">URBAN<span style="color:var(--coral);">RISK</span></div>
                <div style="font-size:0.72rem; color:var(--on-dark-muted);">ROADWISE Role-Based Urban Risk Platform</div>
              </div>
            </div>
            <p style="font-size:0.86rem; color:var(--on-dark-muted); max-width:360px;">
              Decision-support platform for Traffic Police and Emergency Services analyzing
              US Accidents (<code>sobhanmoosavi/us-accidents</code>) with Role-Based Access Control.
            </p>
          </div>

          <div>
            <div class="footer-heading">Navigate</div>
            <div class="footer-links">${footerNav}</div>
          </div>

          <div>
            <div class="footer-heading">Security &amp; Methodology</div>
            <p style="font-size:0.84rem; color:var(--on-dark-muted);">
              Protected by Argon2id credential verification, signed expiring JWT tokens, server-enforced roles,
              Scikit-learn Severity 1&ndash;4 modeling, ReportLab PDFs, and MySQL 8.0 persistence.
            </p>
          </div>
        </div>
        <div class="footer-bottom">
          <span>ROADWISE &middot; Integrated Urban Risk Analytics System &middot; US Accidents</span>
          <span>FastAPI &middot; MySQL 8.0 &middot; RBAC Auth &middot; Scikit-learn &middot; Chart.js &middot; Leaflet.js</span>
        </div>
      </footer>
    `;
  }
}

async function resolveCurrentUser() {
  if (authProbePromise) return authProbePromise;
  authProbePromise = (async () => {
    try {
      const user = await apiFetch("/api/auth/me");
      currentAuthUser = user;
      localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(user));
      return user;
    } catch (_) {
      clearAuthSession();
      return null;
    }
  })();
  return authProbePromise;
}

function renderAccessBlockedCard(title, message, ctaHref, ctaLabel) {
  const mainEl = document.querySelector("main.container");
  if (!mainEl) return;
  mainEl.innerHTML = `
    <section class="surface auth-gate-card">
      <div class="eyebrow" style="margin-bottom:0.5rem;">Access Control Enforced</div>
      <h2 style="font-size:1.45rem; margin-bottom:0.65rem;">${escapeHtml(title)}</h2>
      <p style="font-size:0.92rem; color:var(--muted-foreground); margin-bottom:1.35rem;">
        ${escapeHtml(message)}
      </p>
      <div style="display:flex; gap:0.75rem; justify-content:center; flex-wrap:wrap;">
        <a href="${escapeHtml(ctaHref)}" class="btn btn-coral">${escapeHtml(ctaLabel)}</a>
        <a href="index.html" class="btn btn-outline">Back to Home</a>
      </div>
    </section>
  `;
}

async function initPageAuth(page, options = {}) {
  const { publicPage = PUBLIC_PAGES.has(page), requiredRole = null, allowedRoles = null } = options;
  const user = await resolveCurrentUser();
  renderShell(page, user);
  checkApiHealth();

  if (publicPage) {
    return user;
  }

  if (!user) {
    renderAccessBlockedCard(
      "Authentication Required",
      "You are not signed in or your session has expired. Please authenticate with a ROADWISE account.",
      `login.html?reason=auth_required&next=${encodeURIComponent(window.location.pathname.split("/").pop() || "index.html")}`,
      "Go to Sign In →"
    );
    setTimeout(() => {
      const file = window.location.pathname.split("/").pop() || "index.html";
      window.location.replace(`login.html?reason=auth_required&next=${encodeURIComponent(file)}`);
    }, 80);
    return null;
  }

  const permitted = allowedRoles || (requiredRole ? [requiredRole] : null);
  if (permitted && !permitted.includes(user.role)) {
    const labelMap = {
      general_public: "General Public",
      traffic_police: "Traffic Police",
      emergency_services: "Emergency Services",
      administrator: "Administrator",
    };
    const allowedText = permitted.map((r) => labelMap[r] || r).join(", ");
    renderAccessBlockedCard(
      "Unauthorized Role Access (403)",
      `Your account role (${user.role_display}) is not authorized to view this page (restricted to: ${allowedText}).`,
      user.dashboard_url,
      `Open ${user.role_display} Dashboard →`
    );
    return null;
  }

  return user;
}

async function checkApiHealth() {
  const pills = [
    { pill: document.getElementById("api-status-pill"), text: document.getElementById("api-status-text") },
    { pill: document.getElementById("mobile-status-pill"), text: document.getElementById("mobile-status-text") },
    { pill: document.getElementById("page-status-pill"), text: document.getElementById("page-status-text") },
  ];

  try {
    const health = await apiFetch("/api/health");
    const online = health.status === "healthy";
    const dbName = health.database_backend ? ` · ${health.database_backend}` : "";
    pills.forEach(({ pill, text }) => {
      if (!pill || !text) return;
      pill.classList.remove("offline");
      pill.classList.add(online ? "online" : "offline");
      text.textContent = online ? `Backend online${dbName}` : "Backend degraded";
    });
    return health;
  } catch (_) {
    pills.forEach(({ pill, text }) => {
      if (!pill || !text) return;
      pill.classList.remove("online");
      pill.classList.add("offline");
      text.textContent = "Backend offline";
    });
    return null;
  }
}

async function loadHomeDashboard(user) {
  const errBox = document.getElementById("home-error");
  try {
    if (!user || user.role === "general_public") {
      const pub = await apiFetch("/api/public-summary");
      document.getElementById("kpi-total-records").textContent = fmtNum(pub.full_valid_rows);
      document.getElementById("kpi-total-note").textContent =
        `Across ${pub.unique_states || 49} US states · ${fmtNum(pub.modeling_sample_rows)} ML sample`;
      document.getElementById("kpi-severity-rate").textContent = fmtPct(pub.full_high_severity_pct, 2);
      document.getElementById("kpi-severity-note").textContent = user
        ? "Check your personal dashboard for predictions"
        : "Try Guest Prediction or sign in";
      document.getElementById("kpi-best-model").textContent = (pub.best_model_name || "Random Forest").replace(" Classifier", "");
      document.getElementById("kpi-best-metrics").textContent = user
        ? "Operational reports reserved for officers/admins"
        : "Powers live 2-input severity predictions";
      document.getElementById("kpi-clusters").textContent = fmtNum(pub.n_clusters);
      document.getElementById("kpi-clusters-note").textContent = "K-Means crash risk profiles";
      document.getElementById("kpi-high-priority").textContent = fmtNum(pub.total_hotspots);
      document.getElementById("kpi-priority-note").textContent = "US spatial crash hotspots";
      return;
    }

    const [analytics, comp, clusters] = await Promise.all([
      apiFetch("/api/analytics"),
      apiFetch("/api/model-comparison"),
      apiFetch("/api/clusters"),
    ]);

    const ov = analytics.overview || {};
    const bestModel = (comp.models || []).find((m) => m.is_best_model) || (comp.models || [])[0];

    document.getElementById("kpi-total-records").textContent = fmtNum(ov.full_valid_rows);
    document.getElementById("kpi-total-note").textContent =
      `Across ${ov.unique_states || 49} US states · ${fmtNum(ov.modeling_sample_rows)} ML sample`;

    document.getElementById("kpi-severity-rate").textContent = fmtPct(ov.full_high_severity_pct, 2);
    document.getElementById("kpi-severity-note").textContent =
      `${fmtNum(ov.full_high_severity_count)} Severity 3–4 · Median ${ov.median_clearance_minutes || "—"} min`;

    if (bestModel) {
      document.getElementById("kpi-best-model").textContent = bestModel.model_name.replace(" Classifier", "");
      const macroF1 = bestModel.validation.f1_macro || bestModel.validation.f1_score;
      document.getElementById("kpi-best-metrics").textContent =
        `Val Macro-F1: ${macroF1} · Test AUC: ${bestModel.test.roc_auc}`;
    }

    document.getElementById("kpi-clusters").textContent = fmtNum(clusters.n_clusters);
    document.getElementById("kpi-clusters-note").textContent =
      `Silhouette: ${clusters.silhouette_score} · DBI: ${clusters.davies_bouldin_index}`;

    document.getElementById("kpi-high-priority").textContent = fmtNum(ov.total_hotspots);
    document.getElementById("kpi-priority-note").textContent =
      `US spatial hotspots across ${ov.unique_states || 49} states`;

    const sList = (analytics.state_breakdown || []).slice(0, 12);
    const sCtx = document.getElementById("home-state-chart");
    if (sCtx && window.Chart) {
      new Chart(sCtx, {
        type: "bar",
        data: {
          labels: sList.map((s) => s.state),
          datasets: [
            {
              label: "Total Accidents",
              data: sList.map((s) => s.accident_count),
              backgroundColor: "rgba(30, 41, 75, 0.85)",
              borderRadius: 4,
              yAxisID: "y",
            },
            {
              label: "High Severity (%)",
              data: sList.map((s) => s.high_severity_pct),
              type: "line",
              borderColor: "#f06449",
              backgroundColor: "#f06449",
              borderWidth: 2.5,
              tension: 0.3,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { labels: { color: "#1e294b" } } },
          scales: {
            x: { ticks: { color: "#647087" }, grid: { display: false } },
            y: { position: "left", ticks: { color: "#647087" }, grid: { color: "#eef2f8" } },
            y1: {
              position: "right",
              ticks: { color: "#f06449", callback: (v) => `${v}%` },
              grid: { drawOnChartArea: false },
            },
          },
        },
      });
    }

    const wList = (analytics.weather_breakdown || []).slice(0, 8);
    const wCtx = document.getElementById("home-weather-chart");
    if (wCtx && window.Chart) {
      new Chart(wCtx, {
        type: "bar",
        data: {
          labels: wList.map((w) => w.weather_group),
          datasets: [
            {
              label: "Severity >= 3 Rate (%)",
              data: wList.map((w) => w.high_severity_pct),
              backgroundColor: wList.map((w) =>
                w.high_severity_pct >= 24 ? "#dc2626" : w.high_severity_pct >= 19 ? "#f06449" : "#5b82b0"
              ),
              borderRadius: 4,
            },
          ],
        },
        options: {
          indexAxis: "y",
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: "#647087", callback: (v) => `${v}%` }, grid: { color: "#eef2f8" } },
            y: { ticks: { color: "#1e294b", font: { size: 11 } }, grid: { display: false } },
          },
        },
      });
    }
  } catch (err) {
    if (errBox) {
      errBox.style.display = "block";
      errBox.textContent = `Unable to load backend summary at ${API_BASE}: ${err.message}`;
    }
  }
}

async function loadAboutAudit(user) {
  const auditBox = document.getElementById("about-audit-stats");
  if (!auditBox) return;
  if (!user) {
    try {
      const pub = await apiFetch("/api/public-summary");
      auditBox.innerHTML = `
        <p style="font-size:0.88rem; color:var(--muted-foreground);">
          Full US dataset contains <strong style="color:var(--primary);">${fmtNum(pub.full_valid_rows)}</strong> valid crash records across
          <strong>${fmtNum(pub.unique_states)}</strong> US states (<strong style="color:var(--coral);">${fmtPct(pub.full_high_severity_pct, 2)}</strong> Severity 3&ndash;4).
          <a href="login.html" style="font-weight:600; color:var(--coral);">Sign in</a> to inspect detailed audit breakdowns and models.
        </p>
      `;
    } catch (_) {}
    return;
  }
  try {
    const analytics = await apiFetch("/api/analytics");
    const audit = analytics.pipeline_audit || {};
    const full = audit.full_dataset_accounting || {};
    const sample = audit.modeling_sample_accounting || {};
    const range = sample.date_range || {};

    auditBox.innerHTML = `
      <div class="kpi-grid" style="margin-bottom: 1rem;">
        <div class="surface kpi-card">
          <div class="kpi-label">Full US Accidents CSV</div>
          <div class="kpi-value">${fmtNum(full.total_raw_rows)}</div>
          <div class="kpi-note">Across ${fmtNum(full.unique_states)} US states (2016–2023)</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">Full High-Severity (3–4)</div>
          <div class="kpi-value">${fmtPct(full.high_severity_pct, 2)}</div>
          <div class="kpi-note">${fmtNum(full.high_severity_count)} high-impact crashes</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">ML Modeling Sample</div>
          <div class="kpi-value coral">${fmtNum(sample.final_labeled_rows)}</div>
          <div class="kpi-note">Consistent Source2 (2018–2022)</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">Sample High-Severity Rate</div>
          <div class="kpi-value">${fmtPct((sample.high_severity_rate || 0) * 100, 2)}</div>
          <div class="kpi-note">${fmtNum(sample.high_severity_1_count)} high vs ${fmtNum(sample.low_moderate_0_count)} moderate</div>
        </div>
      </div>
      <p style="font-size:0.86rem; color:var(--muted-foreground); margin-bottom:0.75rem;">
        Chronological ML window: <strong style="color:var(--primary);">${escapeHtml((range.min_start_time || "").slice(0, 10))}</strong>
        to <strong style="color:var(--primary);">${escapeHtml((range.max_start_time || "").slice(0, 10))}</strong>
      </p>
      <ul class="clean-list">
        ${(audit.target_limitations || []).map((l) => `<li>${escapeHtml(l)}</li>`).join("")}
      </ul>
    `;
  } catch (err) {
    auditBox.innerHTML = `<div class="alert alert-error">Could not load live pipeline audit: ${escapeHtml(err.message)}</div>`;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const page = document.body.dataset.page || "home";
  if (page === "home" || page === "about") {
    const user = await initPageAuth(page, { publicPage: true });
    if (page === "home") loadHomeDashboard(user);
    if (page === "about") loadAboutAudit(user);
  }
});
