/**
 * Page 7 Controller: US Accidents 2-Input Prediction History from MySQL (GET /api/history)
 */

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
let latestHistoryItems = [];

async function populateHistoryStates() {
  try {
    const opts = await apiFetch("/api/form-options");
    const sel = document.getElementById("hist-state");
    (opts.states || []).forEach((st) => {
      const opt = document.createElement("option");
      opt.value = st;
      opt.textContent = st;
      sel.appendChild(opt);
    });
  } catch (_) {}
}

async function loadHistory() {
  const errBox = document.getElementById("history-error");
  const stateCode = document.getElementById("hist-state").value;
  const risk = document.getElementById("hist-risk").value;
  const outcome = document.getElementById("hist-outcome").value;
  const sortVal = document.getElementById("hist-sort").value;
  const search = document.getElementById("hist-search").value.trim();

  const [sort_by, sort_dir] = sortVal.split(":");
  const params = new URLSearchParams({ sort_by, sort_dir, limit: "100" });
  if (stateCode !== "ALL") params.set("state", stateCode);
  if (risk !== "ALL") params.set("risk_category", risk);
  if (outcome !== "ALL") params.set("predicted_severity", outcome);
  if (search) params.set("search", search);

  try {
    const data = await apiFetch(`/api/history?${params.toString()}`);
    const items = data.items || [];
    latestHistoryItems = items;
    document.getElementById("hist-count-badge").textContent =
      `${fmtNum(items.length)} of ${fmtNum(data.total)} records`;

    const tbody = document.getElementById("history-table-body");
    if (items.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="8" style="text-align:center; color:var(--muted-foreground); padding:2rem;">
            No prediction records match your current filters. Run a 2-input prediction to log a new US accident assessment!
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = items
      .map((row) => {
        const ts = row.created_at ? row.created_at.replace("T", " ").slice(0, 19) : "—";
        const dayStr = WEEKDAYS[row.start_dayofweek] ?? row.start_dayofweek;
        return `
          <tr>
            <td class="num"><strong>${escapeHtml(row.report_id || `#${row.id}`)}</strong></td>
            <td class="num" style="white-space:nowrap;">${escapeHtml(ts)}</td>
            <td>
              <strong>${escapeHtml(row.city)}, ${escapeHtml(row.state)}</strong><br/>
              <span style="font-size:0.78rem; color:var(--muted-foreground);">
                ${escapeHtml(fmtCounty(row.county))} &middot; (${Number(row.start_lat).toFixed(3)}, ${Number(row.start_lng).toFixed(3)})
              </span>
            </td>
            <td>
              <strong>${escapeHtml(row.travel_datetime)}</strong><br/>
              <span style="font-size:0.78rem; color:var(--muted-foreground);">
                ${escapeHtml(dayStr)} &middot; ${escapeHtml(row.timezone)}
              </span>
            </td>
            <td>
              <strong>Severity ${row.predicted_severity}</strong><br/>
              <span style="font-size:0.77rem; color:var(--muted-foreground);">${escapeHtml(row.prediction_label)}</span>
            </td>
            <td class="num">
              <strong>${fmtPct(row.confidence_score_pct, 1)}</strong><br/>
              <span style="font-size:0.75rem; color:var(--muted-foreground);">P(S3&ndash;4): ${fmtPct(row.severe_risk_probability_pct, 1)}</span>
            </td>
            <td>${riskBadgeHtml(row.risk_category)}</td>
            <td>
              <div style="display:flex; flex-direction:column; gap:0.35rem; align-items:flex-start;">
                <span style="font-size:0.78rem; font-weight:600;">Cluster ${row.cluster_id ?? "—"}</span>
                <button type="button" class="btn btn-outline btn-sm hist-pdf-btn" data-url="${escapeHtml(row.pdf_download_url)}" data-id="${escapeHtml(row.report_id || row.id)}" style="height:28px; padding:0 0.6rem; font-size:0.74rem;">Download PDF</button>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");

    tbody.querySelectorAll(".hist-pdf-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        downloadProtectedPdf(btn.getAttribute("data-url"), `${btn.getAttribute("data-id")}.pdf`);
      });
    });

    errBox.style.display = "none";
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Failed to load prediction history: ${err.message}`;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("history");
  if (!user) return;
  await populateHistoryStates();
  document.getElementById("hist-apply-btn")?.addEventListener("click", loadHistory);
  document.getElementById("hist-search")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") loadHistory();
  });
  document.getElementById("hist-export-csv")?.addEventListener("click", () => {
    if (!latestHistoryItems.length) return;
    downloadCsvFile(
      "us_accidents_prediction_history.csv",
      ["id", "report_id", "created_at", "place_query", "resolved_address", "travel_datetime", "timezone", "predicted_severity", "prediction_label", "confidence_score_pct", "severe_risk_probability_pct", "risk_category", "cluster_id", "model_name"],
      latestHistoryItems.map((r) => [
        r.id, r.report_id, r.created_at, r.place_query, r.resolved_address, r.travel_datetime,
        r.timezone, r.predicted_severity, r.prediction_label, r.confidence_score_pct,
        r.severe_risk_probability_pct, r.risk_category, r.cluster_id ?? "", r.model_name,
      ])
    );
  });
  loadHistory();
});
