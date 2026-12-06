/**
 * Page 5 Controller: US Accidents K-Means Cluster Analysis (GET /api/clusters)
 */

let clustersPayload = null;

async function initClustersPage() {
  const user = await initPageAuth("clusters", {
    allowedRoles: ["traffic_police", "emergency_services", "administrator"],
  });
  if (!user) return;
  const errBox = document.getElementById("clusters-error");
  try {
    const data = await apiFetch("/api/clusters");
    clustersPayload = data;

    document.getElementById("cl-k").textContent = fmtNum(data.n_clusters);
    document.getElementById("cl-sil").textContent = Number(data.silhouette_score).toFixed(4);
    document.getElementById("cl-dbi").textContent = Number(data.davies_bouldin_index).toFixed(4);
    document.getElementById("cl-baseline").textContent = fmtPct(data.national_baseline_high_severity_pct, 2);
    document.getElementById("cl-total-rows").textContent =
      `${fmtNum(data.total_records_clustered)} clustered US accidents`;

    const curve = data.k_evaluation_curve || [];
    new Chart(document.getElementById("elbow-chart"), {
      type: "line",
      data: {
        labels: curve.map((r) => `k=${r.k}`),
        datasets: [
          {
            label: "Inertia (WCSS)",
            data: curve.map((r) => r.inertia),
            borderColor: "#1e294b",
            backgroundColor: "rgba(30, 41, 75, 0.1)",
            fill: true,
            borderWidth: 2.5,
            yAxisID: "y",
            tension: 0.25,
          },
          {
            label: "Silhouette Score",
            data: curve.map((r) => r.silhouette_score),
            borderColor: "#f06449",
            backgroundColor: "#f06449",
            borderWidth: 2.5,
            yAxisID: "y1",
            tension: 0.25,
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
          y1: { position: "right", ticks: { color: "#f06449" }, grid: { drawOnChartArea: false } },
        },
      },
    });

    const profiles = data.cluster_profiles || [];
    new Chart(document.getElementById("cluster-compare-chart"), {
      type: "bar",
      data: {
        labels: profiles.map((p) => `Cluster ${p.cluster_id}`),
        datasets: [
          {
            label: "Volume Share (%)",
            data: profiles.map((p) => p.volume_pct),
            backgroundColor: "#5b82b0",
            borderRadius: 4,
          },
          {
            label: "High-Severity (%)",
            data: profiles.map((p) => p.high_severity_pct),
            backgroundColor: "#f06449",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#1e294b" } } },
        scales: {
          x: { ticks: { color: "#647087" }, grid: { display: false } },
          y: { ticks: { color: "#647087", callback: (v) => `${v}%` }, grid: { color: "#eef2f8" } },
        },
      },
    });

    const grid = document.getElementById("cluster-cards-grid");
    grid.innerHTML = profiles
      .map((cp) => {
        const stateBadges = (cp.top_states || [])
          .map((s) => `${escapeHtml(s.name)} (${fmtNum(s.count)})`)
          .join(" · ");
        const weatherBadges = (cp.top_weathers || [])
          .map((w) => `${escapeHtml(w.name)} (${fmtNum(w.count)})`)
          .join(" · ");
        const cityBadges = (cp.top_cities || [])
          .map((c) => `${escapeHtml(c.name)} (${fmtNum(c.count)})`)
          .join(" · ");

        return `
          <article class="surface card-pad ${cp.risk_tier === "HIGH RISK" ? "card-accent-left" : ""}">
            <div class="card-top-row">
              <div style="display:flex; align-items:center; gap:0.6rem;">
                <span class="letter-badge">C${cp.cluster_id}</span>
                <h3 style="font-size:1rem;">${escapeHtml(cp.profile_name)}</h3>
              </div>
              ${riskBadgeHtml(cp.risk_tier)}
            </div>
            <p class="card-subtitle">${escapeHtml(cp.description)}</p>
            <div class="kpi-grid" style="grid-template-columns: repeat(3, 1fr); margin-bottom:0.9rem;">
              <div class="surface kpi-card" style="padding:0.75rem; background:var(--muted);">
                <div class="kpi-label">Accidents</div>
                <div class="kpi-value" style="font-size:1.2rem;">${fmtNum(cp.accident_count)}</div>
                <div class="kpi-note">${fmtPct(cp.volume_pct, 1)} share</div>
              </div>
              <div class="surface kpi-card" style="padding:0.75rem; background:var(--muted);">
                <div class="kpi-label">Severity 3–4</div>
                <div class="kpi-value coral" style="font-size:1.2rem;">${fmtPct(cp.high_severity_pct, 2)}</div>
                <div class="kpi-note">${fmtNum(cp.high_severity_count)} high-sev</div>
              </div>
              <div class="surface kpi-card" style="padding:0.75rem; background:var(--muted);">
                <div class="kpi-label">Clearance</div>
                <div class="kpi-value" style="font-size:1.2rem;">${cp.median_duration_minutes !== null ? cp.median_duration_minutes + "m" : "—"}</div>
                <div class="kpi-note">Vis: ${cp.median_visibility_mi} mi</div>
              </div>
            </div>
            <ul class="clean-list">
              <li><strong>Top States:</strong> ${stateBadges}</li>
              <li><strong>Primary Weather:</strong> ${weatherBadges}</li>
              <li><strong>Major Cities:</strong> ${cityBadges}</li>
              <li><strong>Road &amp; Timing:</strong> Junction ${fmtPct(cp.junction_pct, 1)} · Signal ${fmtPct(cp.traffic_signal_pct, 1)} · Night ${fmtPct(cp.night_pct, 1)} · Weekend ${fmtPct(cp.weekend_pct, 1)}</li>
            </ul>
          </article>
        `;
      })
      .join("");

    document.getElementById("cl-export-csv")?.addEventListener("click", () => {
      if (!clustersPayload) return;
      downloadCsvFile(
        "us_accidents_cluster_analysis.csv",
        ["cluster_id", "profile_name", "risk_tier", "accident_count", "volume_pct", "high_severity_count", "high_severity_pct", "median_duration_minutes", "top_state", "top_weather", "top_city"],
        (clustersPayload.cluster_profiles || []).map((c) => [
          c.cluster_id, c.profile_name, c.risk_tier, c.accident_count, c.volume_pct,
          c.high_severity_count, c.high_severity_pct, c.median_duration_minutes ?? "", c.top_state, c.top_weather, c.top_city,
        ])
      );
    });
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Failed to load cluster profiles: ${err.message}`;
  }
}

document.addEventListener("DOMContentLoaded", initClustersPage);
