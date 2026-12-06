/**
 * Traffic Police Dedicated Dashboard Controller
 */

let tpMap = null;
let tpGuidanceMap = {};

function renderPoliceRecommendations(tier) {
  const list = tpGuidanceMap[tier] || [];
  const ul = document.getElementById("tp-safety-list");
  if (ul) {
    ul.innerHTML = list.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  }
  document.querySelectorAll("[data-tp-tier]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-tp-tier") === tier);
  });
}

function initPoliceMap(hotspots, highRiskSpots) {
  const el = document.getElementById("police-map");
  if (!el || !window.L) return;
  if (!tpMap) {
    tpMap = L.map("police-map", { center: [38.5, -96.5], zoom: 4 });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
      className: "rw-tiles",
    }).addTo(tpMap);
  }
  const layer = L.layerGroup().addTo(tpMap);
  const combined = [...highRiskSpots.slice(0, 20), ...hotspots.slice(0, 20)];
  const seen = new Set();
  combined.forEach((pt) => {
    const key = `${pt.city}|${pt.state}`;
    if (seen.has(key)) return;
    seen.add(key);
    const isHigh = pt.risk_level === "HIGH RISK";
    const marker = L.circleMarker([pt.latitude, pt.longitude], {
      radius: Math.min(16, Math.max(5, Math.sqrt((pt.accident_count || 100) / 140))),
      color: isHigh ? "#991b1b" : "#1e294b",
      weight: 1.5,
      fillColor: isHigh ? "#dc2626" : "#f06449",
      fillOpacity: 0.78,
    });
    marker.bindPopup(
      `<strong>${escapeHtml(pt.city)}, ${escapeHtml(pt.state)}</strong><br/>` +
        `Risk: <strong>${escapeHtml(pt.risk_level)}</strong> (${pt.high_severity_pct}% S3-4)<br/>` +
        `Accidents: ${fmtNum(pt.accident_count)} · Cluster ${pt.cluster_id}`
    );
    marker.addTo(layer);
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("police-dashboard", { requiredRole: "traffic_police" });
  if (!user) return;

  const welcomeSub = document.getElementById("police-welcome-sub");
  if (welcomeSub) {
    welcomeSub.textContent =
      `Signed in as ${user.full_name} (Traffic Police) — US hotspot monitoring, state analytics, ` +
      `time-of-day peaks, and historical patrol guidance.`;
  }

  document.querySelectorAll("[data-tp-tier]").forEach((btn) => {
    btn.addEventListener("click", () => {
      renderPoliceRecommendations(btn.getAttribute("data-tp-tier"));
    });
  });

  const errBox = document.getElementById("police-error");
  try {
    const data = await apiFetch("/api/police/dashboard");
    const ov = data.overview || {};

    document.getElementById("tp-kpi-records").textContent = fmtNum(ov.total_valid_records);
    document.getElementById("tp-kpi-states").textContent = `Across ${ov.unique_states || 49} US states`;
    document.getElementById("tp-kpi-high-spots").textContent = fmtNum(ov.high_risk_hotspot_count);
    document.getElementById("tp-kpi-total-spots").textContent = `Out of ${fmtNum(ov.total_hotspots)} hotspots`;
    document.getElementById("tp-kpi-s34").textContent = fmtPct(ov.national_high_severity_pct, 2);
    document.getElementById("tp-kpi-top-city").textContent = ov.top_volume_city || "—";

    initPoliceMap(data.top_hotspots || [], data.high_risk_locations || []);

    // Hourly Chart
    const hourly = data.hourly_pattern || [];
    const hCanvas = document.getElementById("police-hourly-chart");
    if (hCanvas && window.Chart) {
      new Chart(hCanvas, {
        type: "bar",
        data: {
          labels: hourly.map((h) => `${String(h.hour).padStart(2, "0")}:00`),
          datasets: [
            {
              label: "Crash Volume",
              data: hourly.map((h) => h.accident_count),
              backgroundColor: "rgba(30, 41, 75, 0.85)",
              borderRadius: 3,
              yAxisID: "y",
            },
            {
              label: "High Severity (%)",
              data: hourly.map((h) => h.high_severity_pct),
              type: "line",
              borderColor: "#f06449",
              backgroundColor: "#f06449",
              tension: 0.3,
              borderWidth: 2,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { grid: { display: false }, ticks: { color: "#647087", maxTicksLimit: 12 } },
            y: { position: "left", grid: { color: "#eef2f8" }, ticks: { color: "#647087" } },
            y1: {
              position: "right",
              ticks: { color: "#f06449", callback: (v) => `${v}%` },
              grid: { drawOnChartArea: false },
            },
          },
        },
      });
    }

    // State Chart
    const states = (data.state_analytics || []).slice(0, 12);
    const sCanvas = document.getElementById("police-state-chart");
    if (sCanvas && window.Chart) {
      new Chart(sCanvas, {
        type: "bar",
        data: {
          labels: states.map((s) => s.state),
          datasets: [
            {
              label: "Accidents",
              data: states.map((s) => s.accident_count),
              backgroundColor: "#1e294b",
              borderRadius: 4,
              yAxisID: "y",
            },
            {
              label: "Severity 3-4 (%)",
              data: states.map((s) => s.high_severity_pct),
              type: "line",
              borderColor: "#dc2626",
              backgroundColor: "#dc2626",
              tension: 0.25,
              borderWidth: 2,
              yAxisID: "y1",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { grid: { display: false } },
            y: { position: "left", grid: { color: "#eef2f8" } },
            y1: {
              position: "right",
              ticks: { color: "#dc2626", callback: (v) => `${v}%` },
              grid: { drawOnChartArea: false },
            },
          },
        },
      });
    }

    tpGuidanceMap = data.traffic_safety_recommendations || {};
    renderPoliceRecommendations("MEDIUM RISK");

    document.getElementById("tp-patrol-windows").innerHTML = (data.patrol_guidance || [])
      .map(
        (g) => `
        <div class="kv-row" style="flex-direction:column; align-items:flex-start; gap:0.2rem;">
          <strong style="font-size:0.84rem; color:var(--primary);">${escapeHtml(g.focus_area)}</strong>
          <span style="font-size:0.78rem; color:var(--coral); font-weight:600;">${escapeHtml(g.empirical_signal)}</span>
          <span style="font-size:0.78rem; color:var(--muted-foreground);">${escapeHtml(g.guidance)}</span>
        </div>
      `
      )
      .join("");

    document.getElementById("tp-highrisk-body").innerHTML = (data.high_risk_locations || [])
      .map(
        (h) => `
        <tr>
          <td><strong>${escapeHtml(h.city)}, ${escapeHtml(h.state)}</strong></td>
          <td>${escapeHtml(fmtCounty(h.county))}</td>
          <td class="num">${fmtNum(h.accident_count)}</td>
          <td class="num">${fmtNum(h.high_severity_count)}</td>
          <td class="num"><strong>${fmtPct(h.high_severity_pct, 1)}</strong></td>
          <td>${escapeHtml(h.dominant_weather)}</td>
          <td><span class="badge badge-high">Cluster ${h.cluster_id}</span></td>
        </tr>
      `
      )
      .join("");

    const preds = data.recent_predictions || [];
    const histBody = document.getElementById("tp-history-body");
    if (!preds.length) {
      histBody.innerHTML = `
        <tr>
          <td colspan="7" style="text-align:center; color:var(--muted-foreground); padding:1.5rem;">
            No Traffic Police predictions recorded yet. Run a 2-input prediction to generate your first corridor report.
          </td>
        </tr>
      `;
    } else {
      histBody.innerHTML = preds
        .map(
          (r) => `
          <tr>
            <td class="num"><strong>${escapeHtml(r.report_id)}</strong></td>
            <td><strong>${escapeHtml(r.city)}, ${escapeHtml(r.state)}</strong></td>
            <td class="num">${escapeHtml(r.travel_datetime)} (${escapeHtml(r.timezone)})</td>
            <td><strong>Severity ${r.predicted_severity}</strong></td>
            <td>${riskBadgeHtml(r.risk_category)}</td>
            <td class="num">${fmtPct(r.confidence_score_pct, 1)}</td>
            <td>
              <button type="button" class="btn btn-outline btn-sm tp-pdf-btn" data-url="${escapeHtml(r.pdf_download_url)}" data-id="${escapeHtml(r.report_id)}">
                PDF
              </button>
            </td>
          </tr>
        `
        )
        .join("");

      histBody.querySelectorAll(".tp-pdf-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          downloadProtectedPdf(btn.getAttribute("data-url"), `${btn.getAttribute("data-id")}.pdf`);
        });
      });
    }

    document.getElementById("tp-disclaimer").textContent = data.operational_disclaimer || "";
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Could not load Traffic Police dashboard: ${err.message}`;
  }
});
