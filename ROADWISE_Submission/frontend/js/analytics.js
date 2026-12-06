/**
 * Page 4 Controller: ROADWISE-Style US Accidents Risk Map & Inspector
 */

let leafletMap = null;
let hotspotLayer = null;
let selectedMarkerRing = null;
let nationalBaselinePct = 19.46;

function hotspotColor(pt) {
  const pct = Number(pt.high_severity_pct || 0);
  if (pct >= 28) return "#dc2626";
  if (pct >= 22) return "#ea580c";
  if (pct >= 16) return "#eab308";
  return "#16a34a";
}

function initLeafletMap() {
  leafletMap = L.map("nyc-map", {
    center: [38.5, -96.5],
    zoom: 4,
  });

  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 18,
    className: "rw-tiles",
  }).addTo(leafletMap);

  hotspotLayer = L.layerGroup().addTo(leafletMap);
}

function updateInspectorPanel(pt) {
  document.getElementById("insp-coords").textContent =
    `${pt.latitude.toFixed(4)}, ${pt.longitude.toFixed(4)} · ${pt.state}`;
  document.getElementById("insp-cluster-badge").textContent = `Cluster ${pt.cluster_id}`;

  const body = document.getElementById("inspector-body");
  const lift = (Number(pt.high_severity_pct) / Math.max(nationalBaselinePct, 1)).toFixed(2);

  body.innerHTML = `
    <div>
      <div class="kpi-label">US Location</div>
      <div style="font-size:1.1rem; font-weight:800; color:var(--primary); margin-top:0.15rem;">${escapeHtml(pt.city)}, ${escapeHtml(pt.state)}</div>
      <div style="font-size:0.84rem; color:var(--muted-foreground);">
        ${escapeHtml(fmtCounty(pt.county))} &middot; Typical Weather: <strong>${escapeHtml(pt.dominant_weather)}</strong>
      </div>
    </div>

    <div style="display:flex; justify-content:space-between; align-items:center; padding:0.75rem 0.85rem; border-radius:var(--radius-sm); background:var(--muted); border:1px solid var(--border);">
      <div>
        <div class="kpi-label">Risk Level</div>
        <div style="margin-top:0.25rem;">${riskBadgeHtml(pt.risk_level)}</div>
      </div>
      <div style="text-align:right;">
        <div class="mono" style="font-size:1.55rem; font-weight:800; color:var(--primary);">${fmtPct(pt.high_severity_pct, 1)}</div>
        <div style="font-size:0.72rem; color:var(--muted-foreground);">Severity 3–4 share</div>
      </div>
    </div>

    <div class="inspector-mini-grid">
      <div class="inspector-mini-card">
        <div class="kpi-label" style="font-size:0.65rem;">Accidents</div>
        <div class="mono" style="font-weight:700; font-size:0.95rem;">${fmtNum(pt.accident_count)}</div>
      </div>
      <div class="inspector-mini-card">
        <div class="kpi-label" style="font-size:0.65rem;">Severe (S3–4)</div>
        <div class="mono" style="font-weight:700; font-size:0.95rem; color:var(--coral);">${fmtNum(pt.high_severity_count)}</div>
      </div>
      <div class="inspector-mini-card">
        <div class="kpi-label" style="font-size:0.65rem;">Risk Lift</div>
        <div class="mono" style="font-weight:700; font-size:0.95rem;">${lift}&times;</div>
      </div>
    </div>

    <div class="kv-list">
      <div class="kv-row">
        <span>Cluster Assignment</span>
        <strong>Cluster ${pt.cluster_id} (${escapeHtml(pt.cluster_risk_tier)})</strong>
      </div>
      <div class="kv-row">
        <span>Target Audience</span>
        <strong>Traffic Police &amp; EMS</strong>
      </div>
    </div>

    <a href="prediction.html" class="btn btn-coral" style="width:100%; margin-top:auto;">Assess Location &amp; Time Risk &rarr;</a>
  `;
}

async function loadHotspots() {
  const errBox = document.getElementById("analytics-error");
  const countEl = document.getElementById("map-count-summary");
  const stateCode = document.getElementById("map-state").value;
  const cluster = document.getElementById("map-cluster").value;
  const risk = document.getElementById("map-risk").value;
  const search = document.getElementById("map-search").value.trim();

  const params = new URLSearchParams({ limit: "500" });
  if (stateCode !== "ALL") params.set("state", stateCode);
  if (cluster !== "ALL") params.set("cluster_id", cluster);
  if (risk !== "ALL") params.set("risk_level", risk);
  if (search) params.set("search", search);

  try {
    const data = await apiFetch(`/api/hotspots?${params.toString()}`);
    hotspotLayer.clearLayers();
    if (selectedMarkerRing) {
      leafletMap.removeLayer(selectedMarkerRing);
      selectedMarkerRing = null;
    }

    const points = data.hotspots || [];
    countEl.textContent = `${fmtNum(data.returned_count)} / ${fmtNum(data.total_matching_hotspots)} hotspots`;

    const bounds = [];
    points.forEach((pt, index) => {
      const color = hotspotColor(pt);
      const radius = Math.min(18, Math.max(5, Math.sqrt(pt.accident_count / 120) * 1.1));
      const marker = L.circleMarker([pt.latitude, pt.longitude], {
        radius,
        color,
        fillColor: color,
        fillOpacity: 0.72,
        weight: 1.4,
      });

      marker.on("click", () => {
        updateInspectorPanel(pt);
        if (selectedMarkerRing) leafletMap.removeLayer(selectedMarkerRing);
        selectedMarkerRing = L.circleMarker([pt.latitude, pt.longitude], {
          radius: radius + 6,
          color: "#1e294b",
          fillOpacity: 0,
          weight: 2.5,
          dashArray: "4 4",
        }).addTo(leafletMap);
      });

      marker.bindTooltip(
        `<strong>${escapeHtml(pt.city)}, ${escapeHtml(pt.state)}</strong><br/>${fmtPct(pt.high_severity_pct, 1)} Severity 3–4 (n=${fmtNum(pt.accident_count)})`,
        { direction: "top" }
      );
      marker.addTo(hotspotLayer);
      bounds.push([pt.latitude, pt.longitude]);

      if (index === 0) updateInspectorPanel(pt);
    });

    if (bounds.length > 0) {
      leafletMap.fitBounds(bounds, { padding: [35, 35], maxZoom: stateCode === "ALL" ? 5 : 9 });
    }
    errBox.style.display = "none";
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Failed to load hotspots: ${err.message}`;
  }
}

async function initAnalyticsPage() {
  const user = await initPageAuth("analytics", {
    allowedRoles: ["traffic_police", "emergency_services", "administrator"],
  });
  if (!user) return;
  initLeafletMap();
  const errBox = document.getElementById("analytics-error");

  const btnMap = document.getElementById("tab-btn-map");
  const btnCheck = document.getElementById("tab-btn-check");
  const viewMap = document.getElementById("tab-map-view");
  const viewCheck = document.getElementById("tab-check-view");

  btnMap?.addEventListener("click", () => {
    btnMap.classList.add("active");
    btnCheck.classList.remove("active");
    viewMap.style.display = "block";
    viewCheck.style.display = "none";
    setTimeout(() => leafletMap?.invalidateSize(), 80);
  });

  btnCheck?.addEventListener("click", () => {
    btnCheck.classList.add("active");
    btnMap.classList.remove("active");
    viewCheck.style.display = "block";
    viewMap.style.display = "none";
  });

  try {
    const [clusters, analytics, opts] = await Promise.all([
      apiFetch("/api/clusters"),
      apiFetch("/api/analytics"),
      apiFetch("/api/form-options"),
    ]);

    nationalBaselinePct = analytics.overview?.full_high_severity_pct || 19.46;

    const stateSelect = document.getElementById("map-state");
    (opts.states || []).forEach((st) => {
      const opt = document.createElement("option");
      opt.value = st;
      opt.textContent = st;
      stateSelect.appendChild(opt);
    });

    const clusterSelect = document.getElementById("map-cluster");
    (clusters.cluster_profiles || []).forEach((cp) => {
      const opt = document.createElement("option");
      opt.value = String(cp.cluster_id);
      opt.textContent = `Cluster ${cp.cluster_id}: ${cp.profile_name} (${cp.high_severity_pct}%)`;
      clusterSelect.appendChild(opt);
    });

    // State Summary Tab
    document.getElementById("quick-state-tbody").innerHTML = (analytics.state_breakdown || [])
      .map(
        (s) => `
        <tr>
          <td><strong>${escapeHtml(s.state)}</strong></td>
          <td class="num">${fmtNum(s.accident_count)}</td>
          <td class="num">${fmtNum(s.high_severity_count)}</td>
          <td class="num">${fmtPct(s.high_severity_pct, 2)}</td>
          <td><a href="prediction.html" class="btn btn-outline btn-sm">Predict &rarr;</a></td>
        </tr>`
      )
      .join("");

    // Hourly Chart
    const hourly = analytics.hourly_pattern || [];
    new Chart(document.getElementById("hourly-chart"), {
      type: "line",
      data: {
        labels: hourly.map((h) => `${String(h.hour).padStart(2, "0")}:00`),
        datasets: [
          {
            label: "Accidents",
            data: hourly.map((h) => h.accident_count),
            borderColor: "#1e294b",
            backgroundColor: "rgba(30, 41, 75, 0.1)",
            fill: true,
            yAxisID: "y",
            tension: 0.3,
          },
          {
            label: "High Severity (%)",
            data: hourly.map((h) => h.high_severity_pct),
            borderColor: "#f06449",
            backgroundColor: "#f06449",
            yAxisID: "y1",
            tension: 0.3,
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
          y1: { position: "right", ticks: { color: "#f06449", callback: (v) => `${v}%` }, grid: { drawOnChartArea: false } },
        },
      },
    });

    // Road Features Chart
    const roads = (analytics.road_feature_breakdown || []).slice(0, 10);
    new Chart(document.getElementById("road-features-chart"), {
      type: "bar",
      data: {
        labels: roads.map((r) => r.feature),
        datasets: [
          {
            label: "Severity 3–4 Rate (%)",
            data: roads.map((r) => r.high_severity_pct),
            backgroundColor: roads.map((r) =>
              r.high_severity_pct >= 24 ? "#dc2626" : r.high_severity_pct >= 18 ? "#f06449" : "#5b82b0"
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
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Analytics load failed: ${err.message}`;
  }

  document.getElementById("map-apply-btn").addEventListener("click", loadHotspots);
  await loadHotspots();
}

document.addEventListener("DOMContentLoaded", initAnalyticsPage);
