/**
 * Page 6 Controller: US Accidents Model Reports & Analytics (A-E Sections + CSV Export)
 */

let reportsCache = null;
let comparisonCache = null;
let clustersCache = null;
let chartInstances = [];

function resetCharts() {
  chartInstances.forEach((c) => c.destroy());
  chartInstances = [];
}

function renderConfusionMatrices(splitKey = "validation_metrics") {
  if (!reportsCache) return;
  const models = Object.values(reportsCache.models || {});
  const grid = document.getElementById("confusion-matrices-grid");

  grid.innerHTML = models
    .map((m) => {
      const metrics = m[splitKey] || {};
      const cm = metrics.confusion_matrix || {};
      const mat = cm.matrix || [];
      let matrixHtml = "";
      if (Array.isArray(mat) && mat.length === 4) {
        matrixHtml = `
          <div class="cm-grid-4x4">
            <div></div>
            <div class="cm-header">P1</div>
            <div class="cm-header">P2</div>
            <div class="cm-header">P3</div>
            <div class="cm-header">P4</div>
            ${mat
              .map(
                (row, rIdx) => `
                <div class="cm-header">A${rIdx + 1}</div>
                ${row
                  .map(
                    (val, cIdx) =>
                      `<div class="cm-cell-sm ${rIdx === cIdx ? "diag" : ""}">${fmtNum(val)}</div>`
                  )
                  .join("")}
              `
              )
              .join("")}
          </div>
        `;
      } else {
        matrixHtml = `
          <div class="cm-grid">
            <div></div>
            <div class="cm-header">Pred 0</div>
            <div class="cm-header">Pred 1</div>
            <div class="cm-header">Actual 0</div>
            <div class="cm-cell cm-tn">${fmtNum(cm.tn)}<span class="cm-sub">True Neg</span></div>
            <div class="cm-cell cm-fp">${fmtNum(cm.fp)}<span class="cm-sub">False Pos</span></div>
            <div class="cm-header">Actual 1</div>
            <div class="cm-cell cm-fn">${fmtNum(cm.fn)}<span class="cm-sub">False Neg</span></div>
            <div class="cm-cell cm-tp">${fmtNum(cm.tp)}<span class="cm-sub">True Pos</span></div>
          </div>
        `;
      }
      const macroF1 = metrics.f1_macro ?? metrics.f1_score;
      return `
        <article class="surface card-pad ${m.is_best_model ? "card-highlight" : ""}">
          <div class="card-top-row">
            <h3 style="font-size:0.98rem;">${escapeHtml(m.name)}</h3>
            ${m.is_best_model ? '<span class="badge badge-coral">Best Model</span>' : ""}
          </div>
          <div class="card-subtitle" style="margin-bottom:0.5rem;">
            Acc ${metrics.accuracy} · Macro-F1 ${macroF1} · W-F1 ${metrics.f1_score} · AUC ${metrics.roc_auc}
          </div>
          ${matrixHtml}
        </article>
      `;
    })
    .join("");
}

async function loadReportsData() {
  const errBox = document.getElementById("reports-error");
  const refreshBtn = document.getElementById("refresh-reports-btn");
  if (refreshBtn) {
    refreshBtn.disabled = true;
    refreshBtn.innerHTML = `<span class="spinner"></span><span>Refreshing...</span>`;
  }

  try {
    const [reports, comparison, analytics, clusters] = await Promise.all([
      apiFetch("/api/reports"),
      apiFetch("/api/model-comparison"),
      apiFetch("/api/analytics"),
      apiFetch("/api/clusters"),
    ]);

    reportsCache = reports;
    comparisonCache = comparison;
    clustersCache = clusters;
    resetCharts();

    const compModels = comparison.models || [];
    const best = compModels.find((m) => m.is_best_model) || compModels[0];

    document.getElementById("best-model-pill").innerHTML =
      `<span class="badge badge-coral">Active API Model: ${escapeHtml(reports.best_model_name)}</span>`;

    const crit = reports.selection_criterion || {};
    document.getElementById("selection-rationale").textContent =
      `Criterion: ${crit.formula} — ${crit.rationale}`;

    if (best) {
      const cal = reports.calibration || {};
      const calLabel = cal.verified_on_untouched_test
        ? `Calibrated Test ECE: ${cal.calibrated_test_ece_severe} · Brier: ${cal.calibrated_test_brier_severe}`
        : "Uncalibrated probabilities";
      document.getElementById("best-model-kpis").innerHTML = `
        <div class="surface kpi-card">
          <div class="kpi-label">Selected Winner</div>
          <div class="kpi-value coral" style="font-size:1.25rem;">${escapeHtml(best.model_name)}</div>
          <div class="kpi-note">Selection Score: ${best.validation.selection_score}</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">Val Macro-F1 / W-F1</div>
          <div class="kpi-value" style="font-size:1.25rem;">${best.validation.f1_macro || best.validation.f1_score} / ${best.validation.f1_score}</div>
          <div class="kpi-note">Val Accuracy: ${best.validation.accuracy}</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">Calibration Status</div>
          <div class="kpi-value" style="font-size:1.15rem;">${cal.verified_on_untouched_test ? "Verified" : "Unverified"}</div>
          <div class="kpi-note">${escapeHtml(calLabel)}</div>
        </div>
        <div class="surface kpi-card">
          <div class="kpi-label">Untouched Test ROC-AUC</div>
          <div class="kpi-value coral" style="font-size:1.25rem;">${best.test.roc_auc}</div>
          <div class="kpi-note">Test Macro-F1: ${best.test.f1_macro || best.test.f1_score} · W-F1: ${best.test.f1_score}</div>
        </div>
      `;
    }

    document.getElementById("comparison-table-body").innerHTML = compModels
      .map(
        (m) => `
        <tr class="${m.is_best_model ? "row-highlight" : ""}">
          <td><strong>${escapeHtml(m.model_name)}</strong></td>
          <td>${m.is_best_model ? '<span class="badge badge-coral">Selected Best</span>' : '<span class="badge">Candidate</span>'}</td>
          <td class="num">${m.cv_f1_score}</td>
          <td class="num">${m.validation.accuracy}</td>
          <td class="num"><strong>${m.validation.f1_macro || m.validation.f1_score}</strong></td>
          <td class="num">${m.validation.f1_score}</td>
          <td class="num">${m.validation.roc_auc}</td>
          <td class="num"><strong>${m.validation.selection_score}</strong></td>
          <td class="num">${m.test.f1_macro || m.test.f1_score}</td>
          <td class="num">${m.test.roc_auc}</td>
        </tr>
      `
      )
      .join("");

    chartInstances.push(
      new Chart(document.getElementById("model-metrics-chart"), {
        type: "bar",
        data: {
          labels: ["Accuracy", "Macro-F1", "Weighted F1", "Recall", "ROC-AUC (OVR)"],
          datasets: compModels.map((m, idx) => {
            const colors = ["#1e294b", "#f06449", "#5b82b0"];
            return {
              label: m.model_name.replace(" Classifier", ""),
              data: [
                m.validation.accuracy,
                m.validation.f1_macro || m.validation.f1_score,
                m.validation.f1_score,
                m.validation.recall,
                m.validation.roc_auc,
              ],
              backgroundColor: colors[idx % colors.length],
              borderRadius: 4,
            };
          }),
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { labels: { color: "#1e294b" } } },
          scales: {
            x: { ticks: { color: "#647087" }, grid: { display: false } },
            y: { min: 0.0, max: 1.0, ticks: { color: "#647087" }, grid: { color: "#eef2f8" } },
          },
        },
      })
    );

    const dtComp = reports.decision_tree_criterion_comparison || {};
    document.getElementById("dt-criterion-box").innerHTML = `
      <div class="table-wrap" style="margin-top:0.5rem;">
        <table>
          <thead>
            <tr>
              <th>Criterion</th>
              <th>CV F1</th>
              <th>Val Acc</th>
              <th>Val Recall</th>
              <th>Val F1</th>
              <th>Val ROC-AUC</th>
              <th>Best Params</th>
            </tr>
          </thead>
          <tbody>
            ${Object.entries(dtComp)
              .map(([critName, info]) => {
                const vm = info.validation_metrics || {};
                const params = Object.entries(info.best_params || {})
                  .map(([k, v]) => `${k}=${v}`)
                  .join(", ");
                return `
                  <tr>
                    <td><strong>${escapeHtml(critName.toUpperCase())}</strong></td>
                    <td class="num">${info.cv_f1_score}</td>
                    <td class="num">${vm.accuracy}</td>
                    <td class="num">${vm.recall}</td>
                    <td class="num">${vm.f1_score}</td>
                    <td class="num">${vm.roc_auc}</td>
                    <td style="font-size:0.78rem; color:var(--muted-foreground);">${escapeHtml(params)}</td>
                  </tr>`;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    `;

    renderConfusionMatrices("validation_metrics");

    const rfGrouped = reports.feature_analysis?.random_forest_importance?.grouped_importance || [];
    chartInstances.push(
      new Chart(document.getElementById("rf-importance-chart"), {
        type: "bar",
        data: {
          labels: rfGrouped.map((g) => g.factor),
          datasets: [
            {
              label: "Importance (%)",
              data: rfGrouped.map((g) => g.importance_pct),
              backgroundColor: "#1e294b",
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
      })
    );

    const lrPos = reports.feature_analysis?.logistic_regression_coefficients?.severity_increasing_factors || [];
    const lrNeg = reports.feature_analysis?.logistic_regression_coefficients?.severity_mitigating_factors || [];
    document.getElementById("lr-coefs-box").innerHTML = `
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Feature</th>
              <th>Signal</th>
              <th>Coef</th>
              <th>Odds Ratio</th>
            </tr>
          </thead>
          <tbody>
            ${lrPos.slice(0, 8).map((f) => `
              <tr>
                <td>${escapeHtml(f.feature)}</td>
                <td><span class="badge badge-high">Increases Severity</span></td>
                <td class="num">+${f.coefficient}</td>
                <td class="num">${f.odds_ratio}x</td>
              </tr>`).join("")}
            ${lrNeg.slice(0, 8).map((f) => `
              <tr>
                <td>${escapeHtml(f.feature)}</td>
                <td><span class="badge badge-low">Lower Severity</span></td>
                <td class="num">${f.coefficient}</td>
                <td class="num">${f.odds_ratio}x</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>
    `;

    // Section D: US State & Weather Analytics
    document.getElementById("reports-state-body").innerHTML = (analytics.state_breakdown || [])
      .map(
        (s) => `
        <tr>
          <td><strong>${escapeHtml(s.state)}</strong></td>
          <td class="num">${fmtNum(s.accident_count)}</td>
          <td class="num">${fmtNum(s.high_severity_count)}</td>
          <td class="num">${fmtPct(s.high_severity_pct, 2)}</td>
        </tr>`
      )
      .join("");

    const weatherList = (analytics.weather_breakdown || []).slice(0, 10);
    chartInstances.push(
      new Chart(document.getElementById("reports-weather-chart"), {
        type: "bar",
        data: {
          labels: weatherList.map((w) => w.weather_group),
          datasets: [
            {
              label: "Accident Count",
              data: weatherList.map((w) => w.accident_count),
              backgroundColor: "#5b82b0",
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
            x: { ticks: { color: "#647087" }, grid: { color: "#eef2f8" } },
            y: { ticks: { color: "#1e294b", font: { size: 11 } }, grid: { display: false } },
          },
        },
      })
    );

    // Section E: Clustering & Limitations
    document.getElementById("reports-cluster-meta").textContent =
      `k=${clusters.n_clusters} · Silhouette=${clusters.silhouette_score} · DBI=${clusters.davies_bouldin_index}`;
    document.getElementById("reports-clusters-body").innerHTML = (clusters.cluster_profiles || [])
      .map(
        (c) => `
        <tr>
          <td><strong>C${c.cluster_id}: ${escapeHtml(c.profile_name)}</strong></td>
          <td>${riskBadgeHtml(c.risk_tier)}</td>
          <td class="num">${fmtNum(c.accident_count)}</td>
          <td class="num">${fmtPct(c.high_severity_pct, 2)}</td>
        </tr>`
      )
      .join("");

    const lims = reports.feature_analysis?.empirical_risk_factors?.limitations || [];
    document.getElementById("analysis-limitations-list").innerHTML = lims
      .map((l) => `<li>${escapeHtml(l)}</li>`)
      .join("");

    errBox.style.display = "none";
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Failed to load model reports: ${err.message}`;
  } finally {
    if (refreshBtn) {
      refreshBtn.disabled = false;
      refreshBtn.textContent = "Refresh Data";
    }
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("reports", {
    allowedRoles: ["traffic_police", "emergency_services", "administrator"],
  });
  if (!user) return;

  const btnVal = document.getElementById("cm-split-val");
  const btnTest = document.getElementById("cm-split-test");
  btnVal?.addEventListener("click", () => {
    btnVal.classList.add("active");
    btnTest.classList.remove("active");
    renderConfusionMatrices("validation_metrics");
  });
  btnTest?.addEventListener("click", () => {
    btnTest.classList.add("active");
    btnVal.classList.remove("active");
    renderConfusionMatrices("test_metrics");
  });

  document.getElementById("refresh-reports-btn")?.addEventListener("click", loadReportsData);

  document.getElementById("export-models-csv")?.addEventListener("click", () => {
    if (!comparisonCache) return;
    downloadCsvFile(
      "us_accidents_model_comparison.csv",
      ["model_key", "model_name", "selected_best", "cv_f1", "val_accuracy", "val_precision", "val_recall", "val_f1", "val_roc_auc", "val_selection_score", "test_f1", "test_roc_auc"],
      (comparisonCache.models || []).map((m) => [
        m.model_key, m.model_name, m.is_best_model, m.cv_f1_score,
        m.validation.accuracy, m.validation.precision, m.validation.recall,
        m.validation.f1_score, m.validation.roc_auc, m.validation.selection_score,
        m.test.f1_score, m.test.roc_auc,
      ])
    );
  });

  document.getElementById("export-clusters-csv")?.addEventListener("click", () => {
    if (!clustersCache) return;
    downloadCsvFile(
      "us_accidents_cluster_analysis.csv",
      ["cluster_id", "profile_name", "risk_tier", "accident_count", "volume_pct", "high_severity_pct", "top_state", "top_weather"],
      (clustersCache.cluster_profiles || []).map((c) => [
        c.cluster_id, c.profile_name, c.risk_tier, c.accident_count, c.volume_pct, c.high_severity_pct, c.top_state, c.top_weather,
      ])
    );
  });

  loadReportsData();
});
