/**
 * General Public Dashboard Controller (`general_public` role ONLY)
 */

let pubGuidanceMap = {};
let activeDetailPdfUrl = null;
let activeDetailReportId = null;

function renderPublicSafety(tier) {
  const list = pubGuidanceMap[tier] || [];
  const ul = document.getElementById("pub-safety-list");
  if (ul) {
    ul.innerHTML = list.map((item) => `<li>${escapeHtml(item)}</li>`).join("");
  }
  document.querySelectorAll("[data-pub-tier]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-pub-tier") === tier);
  });
}

async function openPredictionDetails(predictionId) {
  const errBox = document.getElementById("pub-error");
  try {
    const item = await apiFetch(`/api/predictions/${predictionId}`);
    const card = document.getElementById("pub-detail-card");
    card.style.display = "block";
    document.getElementById("pub-detail-title").textContent =
      `Prediction Details — ${item.report_id}`;
    document.getElementById("pub-detail-sub").textContent =
      `${item.resolved_address} · ${item.travel_datetime} (${item.timezone})`;

    activeDetailPdfUrl = item.pdf_download_url;
    activeDetailReportId = item.report_id;

    const hc = item.historical_context || {};
    document.getElementById("pub-detail-kv").innerHTML = `
      <div class="kv-row"><span>Predicted Severity</span><strong>${escapeHtml(item.prediction_label)}</strong></div>
      <div class="kv-row"><span>Risk Category</span>${riskBadgeHtml(item.risk_category)}</div>
      <div class="kv-row"><span>Model Confidence / P(S3&ndash;4)</span><strong>${fmtPct(item.confidence_score_pct, 1)} / ${fmtPct(item.severe_risk_probability_pct, 1)}</strong></div>
      <div class="kv-row"><span>Nearby Historical Context</span><strong>${escapeHtml(hc.summary || "—")}</strong></div>
      <div class="kv-row"><span>Factors Analyzed</span><strong>${(item.explanations || []).map((e) => escapeHtml(e.factor)).join(" · ")}</strong></div>
    `;
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Could not inspect prediction details: ${err.message}`;
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("public-dashboard", { requiredRole: "general_public" });
  if (!user) return;

  document.getElementById("pub-welcome-title").textContent = `Welcome, ${user.full_name}`;
  document.getElementById("pub-welcome-sub").textContent =
    `Signed in as ${user.full_name} (${user.role_display}). Inspect your personal predictions, road safety tips, and downloadable PDFs.`;

  document.querySelectorAll("[data-pub-tier]").forEach((btn) => {
    btn.addEventListener("click", () => {
      renderPublicSafety(btn.getAttribute("data-pub-tier"));
    });
  });

  document.getElementById("pub-detail-close-btn")?.addEventListener("click", () => {
    document.getElementById("pub-detail-card").style.display = "none";
  });

  document.getElementById("pub-detail-pdf-btn")?.addEventListener("click", () => {
    if (activeDetailPdfUrl) {
      downloadProtectedPdf(activeDetailPdfUrl, `${activeDetailReportId || "ROADWISE_Report"}.pdf`);
    }
  });

  const errBox = document.getElementById("pub-error");
  try {
    const data = await apiFetch("/api/public/dashboard");
    const sum = data.summary || {};
    const rb = sum.risk_breakdown || {};

    document.getElementById("pub-kpi-total").textContent = fmtNum(sum.total_predictions || 0);
    document.getElementById("pub-kpi-high").textContent = fmtNum(rb["HIGH RISK"] || 0);
    document.getElementById("pub-kpi-modlow").textContent = fmtNum(
      (rb["MEDIUM RISK"] || 0) + (rb["LOW RISK"] || 0)
    );
    document.getElementById("pub-kpi-latest").textContent = sum.latest_location || "None yet";

    const prof = data.user || user;
    document.getElementById("pub-profile-list").innerHTML = `
      <div class="kv-row"><span>Full Name</span><strong>${escapeHtml(prof.full_name)}</strong></div>
      <div class="kv-row"><span>Email</span><strong>${escapeHtml(prof.email)}</strong></div>
      <div class="kv-row"><span>Role</span><strong>${escapeHtml(prof.role_display)}</strong></div>
      <div class="kv-row"><span>Account Status</span><span class="badge badge-low">${prof.is_active ? "Active" : "Inactive"}</span></div>
    `;

    pubGuidanceMap = data.safety_recommendations || {};
    renderPublicSafety("MEDIUM RISK");
    document.getElementById("pub-disclaimer").textContent = data.disclaimer || "";

    const rows = data.personal_predictions || [];
    const tbody = document.getElementById("pub-history-body");
    if (!rows.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="7" style="text-align:center; color:var(--muted-foreground); padding:1.75rem;">
            You have not saved any predictions yet. Click <strong>+ New Risk Prediction</strong> to check a US location &amp; travel time.
          </td>
        </tr>
      `;
    } else {
      tbody.innerHTML = rows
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
              <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                <button type="button" class="btn btn-outline btn-sm pub-detail-btn" data-id="${r.id}" style="height:28px; padding:0 0.55rem; font-size:0.74rem;">Details</button>
                <button type="button" class="btn btn-coral btn-sm pub-pdf-btn" data-url="${escapeHtml(r.pdf_download_url)}" data-report="${escapeHtml(r.report_id)}" style="height:28px; padding:0 0.55rem; font-size:0.74rem;">PDF</button>
              </div>
            </td>
          </tr>
        `
        )
        .join("");

      tbody.querySelectorAll(".pub-detail-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          openPredictionDetails(Number(btn.getAttribute("data-id")));
        });
      });

      tbody.querySelectorAll(".pub-pdf-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
          downloadProtectedPdf(btn.getAttribute("data-url"), `${btn.getAttribute("data-report")}.pdf`);
        });
      });
    }
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = `Could not load General Public dashboard: ${err.message}`;
  }
});
