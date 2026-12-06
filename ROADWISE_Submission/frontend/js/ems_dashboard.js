/**
 * Emergency Services Dedicated Dashboard Controller
 */

let emsMap = null;
let emsGuidanceMap = {};

function renderEmsRecommendations(tier) {
  const list = emsGuidanceMap[tier] || [];
  const ul = document.getElementById("ems-readiness-list");
  if (ul) {
    ul.innerHTML = list.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  }
  document.querySelectorAll("[data-ems-tier]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-ems-tier") === tier);
  });
}

function initEmsMap(locations) {
  const el = document.getElementById("ems-map");
  if (!el || !window.L) return;
  if (!emsMap) {
    emsMap = L.map("ems-map", { center: [38.5, -96.5], zoom: 4 });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
      className: "rw-tiles",
    }).addTo(emsMap);
  }
  const layer = L.layerGroup().addTo(emsMap);
  locations.forEach((pt) => {
    const marker = L.circleMarker([pt.latitude, pt.longitude], {
      radius: Math.min(18, Math.max(6, Math.sqrt((pt.high_severity_count || 50) / 55))),
      color: "#991b1b",
      weight: 1.5,
      fillColor: pt.high_severity_pct >= 28 ? "#dc2626" : "#f06449",
      fillOpacity: 0.78,
    });
    marker.bindPopup(
      `<strong>${escapeHtml(pt.city)}, ${escapeHtml(pt.state)}</strong><br/>` +
        `Severe (S3-4): <strong>${fmtNum(pt.high_severity_count)}</strong> (${pt.high_severity_pct}%)<br/>` +
        `Total Crashes: ${fmtNum(pt.accident_count)} · Cluster ${pt.cluster_id}`
    );
    marker.addTo(layer);
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("ems-dashboard", { requiredRole: "emergency_services" });
  if (!user) return;

  const welcomeSub = document.getElementById("ems-welcome-sub");
  if (welcomeSub) {
    welcomeSub.textContent =
      `Signed in as ${user.full_name} (Emergency Services) — high-severity locations, clearance duration exposure, ` +
      `response route factors, and emergency readiness advisories.`;
  }

  document.querySelectorAll("[data-ems-tier]").forEach((btn) => {
    btn.addEventListener("click", () => {
      renderEmsRecommendations(btn.getAttribute("data-ems-tier"));
    });
  });

  const errBox = document.getElementById("ems-error");
  try {
    const data = await apiFetch("/api/ems/dashboard");
    const ov = data.overview || {};

    document.getElementById("ems-kpi-s34-count").textContent = fmtNum(ov.full_high_severity_count);
    document.getElementById("ems-kpi-s34-pct").textContent = `${fmtPct(ov.full_high_severity_pct, 2)} of full dataset`;
    document.getElementById("ems-kpi-duration").textContent = `${ov.median_clearance_minutes ?? "—"} min`;
    document.getElementById("ems-kpi-s4").textContent = fmtNum(ov.severity_4_total);
    document.getElementById("ems-kpi-clusters").textContent = fmtNum(ov.high_risk_clusters);

    initEmsMap(data.high_severity_locations || []);

    // Weather Severity Chart
    const histAnalysis = data.historical_severity_analysis || {};
    const weatherList = (histAnalysis.weather_severity_impact || []).slice(0, 10);
    const wCanvas = document.getElementById("ems-weather-chart");
    if (wCanvas && window.Chart) {
      new Chart(wCanvas, {
        type: "bar",
        data: {
          labels: weatherList.map((w) => w.weather_group),
          datasets: [
            {
              label: "Severity 3-4 Share (%)",
              data: weatherList.map((w) => w.high_severity_pct),
              backgroundColor: weatherList.map((w) =>
                w.high_severity_pct >= 24 ? "#dc2626" : "#f06449"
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
            x: { ticks: { callback: (v) => `${v}%` }, grid: { color: "#eef2f8" } },
            y: { grid: { display: false } },
          },
        },
      });
    }

    // Geographical Regional Exposure Table (Authentic Timezone Aggregates)
    const cov = data.geographical_coverage_analysis || {};
    document.getElementById("ems-coverage-note").textContent = cov.coverage_scope_note || "";
    document.getElementById("ems-regional-body").innerHTML = (cov.regional_exposure || [])
      .map(
        (r) => `
        <tr>
          <td><strong>${escapeHtml(r.region)}</strong></td>
          <td class="num">${fmtNum(r.accident_count)}</td>
          <td class="num"><strong>${fmtPct(r.high_severity_pct, 2)}</strong></td>
          <td class="num">${fmtNum(r.severity_4_count)}</td>
          <td class="num">${r.median_duration_minutes ?? "—"} min</td>
        </tr>
      `
      )
      .join("");

    // Readiness Recommendations + Route Review Factors
    const readiness = data.emergency_readiness_guidance || {};
    emsGuidanceMap = readiness.recommendations_by_tier || {};
    renderEmsRecommendations("MEDIUM RISK");

    const routeReview = data.response_route_review || {};
    document.getElementById("ems-route-note").textContent = routeReview.clearance_duration_note || "";
    document.getElementById("ems-route-factors").innerHTML = (routeReview.road_blockage_factors || [])
      .slice(0, 6)
      .map(
        (rf) => `
        <div class="kv-row">
          <span>${escapeHtml(rf.feature || rf.category)}</span>
          <strong>${fmtPct(rf.high_severity_pct, 1)} S3&ndash;4 (${fmtNum(rf.accident_count)} crashes)</strong>
        </div>
      `
      )
      .join("");

    document.getElementById("ems-highsev-body").innerHTML = (data.high_severity_locations || [])
      .map(
        (h) => `
        <tr>
          <td><strong>${escapeHtml(h.city)}, ${escapeHtml(h.state)}</strong></td>
          <td class="num"><strong>${fmtNum(h.high_severity_count)}</strong></td>
          <td class="num">${fmtPct(h.high_severity_pct, 1)}</td>
          <td><span class="badge">${escapeHtml(h.cluster_risk_tier)} (C${h.cluster_id})</span></td>
        </tr>
      `
      )
      .join("");

    document.getElementById("ems-clearance-body").innerHTML = (
      histAnalysis.state_clearance_exposure || []
    )
      .map(
        (s) => `
        <tr>
          <td><strong>${escapeHtml(s.state)}</strong></td>
          <td class="num">${fmtNum(s.accident_count)}</td>
          <td class="num">${fmtPct(s.high_severity_pct, 1)}</td>
          <td class="num"><strong>${s.median_duration_minutes ?? "—"} min</strong></td>
        </tr>
      `
      )
      .join("");

    const preds = data.recent_predictions || [];
    const histBody = document.getElementById("ems-history-body");
    if (!preds.length) {
      histBody.innerHTML = `
        <tr>
          <td colspan="7" style="text-align:center; color:var(--muted-foreground); padding:1.5rem;">
            No Emergency Services predictions recorded yet. Run a 2-input prediction to inspect readiness guidance and download PDFs.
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
              <button type="button" class="btn btn-outline btn-sm ems-pdf-btn" data-url="${escapeHtml(r.pdf_download_url)}" data-id="${escapeHtml(r.report_id)}">
                PDF
              </button>
            </td>
          </tr>
        `
        )
        .join("");

      histBody.querySelectorAll(".ems-pdf-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          downloadProtectedPdf(btn.getAttribute("data-url"), `${btn.getAttribute("data-id")}.pdf`);
        });
      });
    }

    document.getElementById("ems-disclaimer").textContent = data.operational_disclaimer || "";
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Could not load Emergency Services dashboard: ${err.message}`;
  }
});
