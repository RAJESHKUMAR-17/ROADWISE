/**
 * Page 3 Controller: ROADWISE 2-Input Severity Prediction (Place + Date/Time),
 * Live US Geocoding Autocomplete, PDF Download & Stakeholder Intelligence Action Center.
 */

let selectedPlace = null;
let latestPrediction = null;
let activeStakeholderRole = "traffic_police";
let activeStakeholderTier = "MEDIUM RISK";
let stakeholderCatalog = null;
let geocodeTimer = null;
let currentSuggestions = [];

const DEFAULT_STAKEHOLDER_CATALOG = {
  guest: {
    "LOW RISK": [
      "Follow posted speed limits and standard safe-driving practices",
      "Maintain steady following distance and keep attention on surrounding traffic",
      "Check local route conditions before departure",
    ],
    "MEDIUM RISK": [
      "Allow extra travel buffer along this US corridor",
      "Remain alert near highway merges, junctions, and signalized intersections",
      "Review local weather and visibility forecasts ahead of travel",
    ],
    "HIGH RISK": [
      "Exercise heightened caution along this location and travel window",
      "Consider adjusting departure time or using an alternate route if practicable",
      "Reduce speed in congested corridors and maintain increased braking distance",
      "Watch carefully for sudden slowdowns and lane closures",
    ],
  },
  general_public: {
    "LOW RISK": [
      "Follow posted speed limits and standard safe-driving practices",
      "Maintain steady following distance and keep attention on surrounding traffic",
      "Check local route conditions before departure",
    ],
    "MEDIUM RISK": [
      "Allow extra travel buffer along this US corridor",
      "Remain alert near highway merges, junctions, and signalized intersections",
      "Review local weather and visibility forecasts ahead of travel",
    ],
    "HIGH RISK": [
      "Exercise heightened caution along this location and travel window",
      "Consider adjusting departure time or using an alternate route if practicable",
      "Reduce speed in congested corridors and maintain increased braking distance",
      "Watch carefully for sudden slowdowns and lane closures",
    ],
  },
  traffic_police: {
    "LOW RISK": [
      "Continue normal traffic monitoring",
      "Maintain regular patrol schedules",
      "Follow standard road safety practices",
    ],
    "MEDIUM RISK": [
      "Increase monitoring in the identified area",
      "Consider targeted patrol coverage",
      "Review historical accident patterns",
      "Consider preventive traffic management measures",
    ],
    "HIGH RISK": [
      "Prioritize attention to the identified location",
      "Consider increased patrol presence",
      "Review traffic-control requirements",
      "Coordinate with relevant emergency services",
      "Consider temporary preventive safety measures where operationally appropriate",
    ],
  },
  emergency_services: {
    "LOW RISK": [
      "Maintain normal emergency readiness",
      "Continue routine resource availability checks",
    ],
    "MEDIUM RISK": [
      "Review nearby emergency resource availability",
      "Monitor historical accident-prone locations",
      "Review response-readiness arrangements",
    ],
    "HIGH RISK": [
      "Prioritize emergency preparedness for the identified area",
      "Review the availability of nearby emergency response resources",
      "Consider readiness coordination with relevant services",
      "Review suitable response routes and accessibility",
    ],
  },
};

function setDefaultDateTime(dateStr, timeStr) {
  const dateEl = document.getElementById("travel-date");
  const timeEl = document.getElementById("travel-time");
  if (dateEl && dateStr) dateEl.value = dateStr;
  if (timeEl && timeStr) timeEl.value = timeStr;
}

function initDefaultDateTime() {
  const now = new Date();
  const yyyy = now.getFullYear();
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const dd = String(now.getDate()).padStart(2, "0");
  const hh = String(now.getHours()).padStart(2, "0");
  const min = String(now.getMinutes()).padStart(2, "0");
  setDefaultDateTime(`${yyyy}-${mm}-${dd}`, `${hh}:${min}`);
}

function updateSelectedPlaceUI(place) {
  selectedPlace = place;
  const pill = document.getElementById("validated-place-pill");
  const tzHint = document.getElementById("timezone-hint");
  const placeHint = document.getElementById("place-status-hint");

  if (!place) {
    if (pill) pill.style.display = "none";
    if (tzHint) tzHint.textContent = "Local US timezone is automatically determined from your selected location.";
    if (placeHint) placeHint.textContent = "Start typing a US city, street, highway, or county and select a verified suggestion.";
    return;
  }

  if (pill) {
    pill.style.display = "flex";
    pill.innerHTML = `
      <span>
        <strong>Validated US Place:</strong> ${escapeHtml(place.city)}, ${escapeHtml(fmtCounty(place.county))}, <strong>${escapeHtml(place.state)}</strong>
      </span>
      <span class="badge badge-low">${escapeHtml(place.iana_timezone || place.timezone)}</span>
    `;
  }
  if (tzHint) {
    tzHint.textContent = `Evaluated using local timezone: ${place.iana_timezone || place.timezone} (${place.timezone})`;
  }
  if (placeHint) {
    placeHint.textContent = "Valid US location selected and geocoded.";
  }
}

function closeSuggestionsMenu() {
  const menu = document.getElementById("place-suggestions");
  if (menu) {
    menu.classList.remove("open");
    menu.innerHTML = "";
  }
}

function renderSuggestions(suggestions, query) {
  const menu = document.getElementById("place-suggestions");
  if (!menu) return;
  currentSuggestions = suggestions || [];

  if (!currentSuggestions.length) {
    menu.innerHTML = `
      <div style="padding:0.7rem 0.85rem; font-size:0.82rem; color:var(--muted-foreground);">
        No contiguous US locations matched "${escapeHtml(query)}". Try a US city, highway, or street + state.
      </div>
    `;
    menu.classList.add("open");
    return;
  }

  menu.innerHTML = currentSuggestions
    .map(
      (s, idx) => `
      <button type="button" class="place-suggestion-item" data-idx="${idx}" role="option">
        <span class="place-suggestion-title">${escapeHtml(s.label)}</span>
        <span class="place-suggestion-sub">${escapeHtml(s.display_name)}</span>
      </button>
    `
    )
    .join("");
  menu.classList.add("open");

  menu.querySelectorAll(".place-suggestion-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.getAttribute("data-idx"));
      const item = currentSuggestions[idx];
      if (!item) return;
      document.getElementById("place-search-input").value = item.label;
      updateSelectedPlaceUI(item);
      closeSuggestionsMenu();
    });
  });
}

async function fetchGeocodeSuggestions(query) {
  const placeHint = document.getElementById("place-status-hint");
  if (placeHint) placeHint.textContent = "Searching US locations...";
  try {
    const data = await apiFetch(`/api/geocode?q=${encodeURIComponent(query)}&limit=8`);
    renderSuggestions(data.suggestions || [], query);
    if (placeHint) {
      placeHint.textContent = (data.suggestions || []).length
        ? `Select one of ${data.suggestions.length} US location suggestions below.`
        : "No valid US location matched. Try e.g. 'Miami, FL' or 'Los Angeles, CA'.";
    }
  } catch (err) {
    if (placeHint) placeHint.textContent = `Location lookup failed: ${err.message}`;
  }
}

function renderStakeholderCenter() {
  const body = document.getElementById("stakeholder-center-body");
  if (!body) return;

  const catalog = stakeholderCatalog || DEFAULT_STAKEHOLDER_CATALOG;
  const roleData = catalog[activeStakeholderRole] || DEFAULT_STAKEHOLDER_CATALOG.general_public;
  const roleLabelMap = {
    guest: "Guest Visitor (Public Safety)",
    general_public: "General Public",
    traffic_police: "Traffic Police",
    emergency_services: "Emergency Services",
    administrator: "Administrator",
  };
  const roleLabel = roleLabelMap[activeStakeholderRole] || "General Public";

  const tiers = ["LOW RISK", "MEDIUM RISK", "HIGH RISK"];
  const activeItems = roleData[activeStakeholderTier] || [];

  body.innerHTML = `
    <div class="stakeholder-grid-inner">
      <article class="surface card-pad card-accent-left" style="background:var(--muted);">
        <div class="advisory-card-header">
          <div>
            <div style="font-size:0.72rem; font-weight:700; text-transform:uppercase; letter-spacing:0.08em; color:var(--muted-foreground);">Active Role &amp; Tier View</div>
            <h3 style="font-size:1.1rem; margin-top:0.15rem;">${escapeHtml(roleLabel)} &mdash; ${escapeHtml(activeStakeholderTier)}</h3>
          </div>
          ${riskBadgeHtml(activeStakeholderTier)}
        </div>
        <ul class="advisory-list" style="margin-top:0.85rem;">
          ${activeItems.map((txt) => `<li>${escapeHtml(txt)}</li>`).join("")}
        </ul>
      </article>

      <div style="display:flex; flex-direction:column; gap:0.75rem;">
        ${tiers
          .map((tier) => {
            const items = roleData[tier] || [];
            const selected = tier === activeStakeholderTier;
            return `
              <div class="surface card-pad ${selected ? "card-highlight" : ""}" style="padding:0.85rem 1rem;">
                <div style="display:flex; align-items:center; justify-content:space-between; margin-bottom:0.4rem;">
                  <strong style="font-size:0.84rem;">${escapeHtml(tier)} Protocol</strong>
                  ${riskBadgeHtml(tier)}
                </div>
                <p style="font-size:0.79rem; color:var(--muted-foreground); margin:0;">
                  ${escapeHtml(items.join(" · "))}
                </p>
              </div>
            `;
          })
          .join("")}
      </div>
    </div>
  `;
}

function syncStakeholderTabs(tier) {
  if (tier) activeStakeholderTier = tier;

  document.querySelectorAll("[data-tier-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-tier-tab") === activeStakeholderTier);
  });
  renderStakeholderCenter();
}

function renderPredictionResult(res) {
  latestPrediction = res;
  document.getElementById("result-placeholder").style.display = "none";
  document.getElementById("result-content").style.display = "block";
  document.getElementById("explanations-card").style.display = "block";
  document.getElementById("result-advisory-section").style.display = "block";

  const topBadge = document.getElementById("result-badge-top");
  topBadge.className = "badge badge-coral";
  topBadge.textContent = `Severity ${res.predicted_severity} / 4`;

  document.getElementById("result-model-meta").textContent = `${res.model_used} · ${res.model_version}`;
  document.getElementById("res-severity-text").textContent = res.prediction_label;
  document.getElementById("res-risk-badge").innerHTML = riskBadgeHtml(res.risk_category);
  document.getElementById("res-confidence").textContent = fmtPct(res.confidence_score_pct, 1);
  document.getElementById("res-conf-label").textContent = res.calibration_verified
    ? "Calibrated Confidence"
    : "Model Confidence";
  document.getElementById("res-sev34-prob").textContent = `P(Severity 3–4): ${fmtPct(res.severe_risk_probability_pct, 1)}`;
  document.getElementById("res-calibration-note").textContent = res.calibration_summary || "";

  // Severity 1-4 probability bars
  const probs = res.class_probabilities || {};
  document.getElementById("res-class-probs").innerHTML = ["1", "2", "3", "4"]
    .map((sev) => {
      const pct = Math.max(0, Math.min(100, Number(probs[sev] || 0) * 100));
      const isPred = Number(sev) === Number(res.predicted_severity);
      return `
        <div class="prob-bar-row">
          <span style="font-weight:${isPred ? "700" : "500"}; color:${isPred ? "var(--coral)" : "var(--primary)"};">Severity ${sev}</span>
          <div class="prob-bar-track">
            <div class="prob-bar-fill ${isPred ? "active-class" : ""}" style="width:${pct.toFixed(1)}%;"></div>
          </div>
          <span class="mono" style="text-align:right;">${pct.toFixed(1)}%</span>
        </div>
      `;
    })
    .join("");

  document.getElementById("res-location").textContent = res.resolved_address || `${res.city}, ${res.state}`;
  document.getElementById("res-datetime").textContent = `${res.travel_datetime_display} (${res.iana_timezone})`;

  const hc = res.historical_context || {};
  document.getElementById("res-nearby-stats").textContent =
    `${fmtNum(hc.nearby_accident_count)} within ${hc.radius_km || 15} km (${fmtPct(hc.nearby_high_severity_pct, 1)} S3–4)`;

  document.getElementById("res-cluster").textContent =
    res.cluster_id !== null && res.cluster_id !== undefined
      ? `C${res.cluster_id} · ${res.cluster_profile_name || res.cluster_risk_tier}`
      : "Summary view (Operational cluster restricted)";
  document.getElementById("res-record-id").textContent = res.saved_to_history
    ? `${res.report_id} (DB #${res.prediction_id})`
    : `${res.report_id} (Not saved)`;
  document.getElementById("res-disclaimer").textContent = res.disclaimer || "";

  const pdfBtn = document.getElementById("download-pdf-btn");
  const histLink = document.getElementById("res-history-link");
  const guestBox = document.getElementById("guest-upgrade-box");
  if (res.saved_to_history && res.pdf_download_url) {
    if (pdfBtn) pdfBtn.style.display = "inline-flex";
    if (histLink) histLink.style.display = "inline-flex";
    if (guestBox) guestBox.style.display = "none";
  } else {
    if (pdfBtn) pdfBtn.style.display = "none";
    if (histLink) histLink.style.display = "none";
    if (guestBox) guestBox.style.display = "block";
  }

  // Explanations list
  document.getElementById("explanations-list").innerHTML = (res.explanations || [])
    .map(
      (ex) => `
      <div class="kv-row" style="align-items:flex-start; flex-direction:column; gap:0.25rem;">
        <div style="width:100%; display:flex; justify-content:space-between; align-items:center; gap:0.5rem;">
          <strong style="color:var(--primary); font-size:0.86rem;">${escapeHtml(ex.factor)}: ${escapeHtml(ex.value)}</strong>
          ${riskBadgeHtml(ex.impact_direction)}
        </div>
        <div style="font-size:0.8rem; color:var(--muted-foreground);">${escapeHtml(ex.detail)}</div>
      </div>
    `
    )
    .join("");

  // Populate role-locked Stakeholder Result Advisory Card (driven by server role + predicted risk)
  const guidance = res.stakeholder_guidance || {};
  const gp = guidance.general_public || {};
  const tp = guidance.traffic_police || {};
  const ems = guidance.emergency_services || {};
  stakeholderCatalog = {
    guest: gp.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.guest,
    general_public: gp.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.general_public,
    traffic_police: tp.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.traffic_police,
    emergency_services: ems.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.emergency_services,
  };

  const serverRole = guidance.active_role || activeStakeholderRole || "guest";
  activeStakeholderRole = serverRole;
  const primaryBlock = guidance.primary_guidance || gp;

  document.getElementById("role-result-card-title").textContent =
    primaryBlock.card_title || "PUBLIC ROAD SAFETY RECOMMENDATIONS";
  document.getElementById("role-card-risk-badge").innerHTML = riskBadgeHtml(res.risk_category);
  document.getElementById("role-result-list").innerHTML = (primaryBlock.recommendations || [])
    .map((item) => `<li>${escapeHtml(item)}</li>`)
    .join("");

  syncStakeholderTabs(res.risk_category);
}

async function submitPrediction(e) {
  e.preventDefault();
  const errBox = document.getElementById("form-error");
  const btn = document.getElementById("predict-btn");
  errBox.style.display = "none";

  const placeQuery = (document.getElementById("place-search-input")?.value || "").trim();
  const dateVal = (document.getElementById("travel-date")?.value || "").trim();
  const timeVal = (document.getElementById("travel-time")?.value || "").trim();

  if (placeQuery.length < 2) {
    errBox.style.display = "block";
    errBox.textContent = "Please enter and select a valid US city, street, or highway location.";
    return;
  }
  if (!dateVal || !timeVal) {
    errBox.style.display = "block";
    errBox.textContent = "Please select both a valid travel date and time.";
    return;
  }

  const travelDatetime = `${dateVal}T${timeVal}`;
  const bodyPayload = {
    place_query: placeQuery,
    travel_datetime: travelDatetime,
    selected_place: selectedPlace,
  };

  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span><span>Predicting...</span>`;

  try {
    const res = await apiFetch("/api/predict", {
      method: "POST",
      body: JSON.stringify(bodyPayload),
    });
    if (!selectedPlace) {
      updateSelectedPlaceUI({
        label: `${res.city}, ${res.state}`,
        city: res.city,
        county: res.county,
        state: res.state,
        timezone: res.timezone,
        iana_timezone: res.iana_timezone,
        lat: res.start_lat,
        lng: res.start_lng,
      });
    }
    renderPredictionResult(res);
  } catch (err) {
    errBox.style.display = "block";
    errBox.textContent = err.message || "Prediction request failed.";
  } finally {
    btn.disabled = false;
    btn.textContent = "Predict Severity & Risk";
  }
}

async function applyPresetPlace(queryText, dateStr, timeStr) {
  const inputEl = document.getElementById("place-search-input");
  const errBox = document.getElementById("form-error");
  errBox.style.display = "none";
  inputEl.value = queryText;
  setDefaultDateTime(dateStr, timeStr);
  try {
    const data = await apiFetch(`/api/geocode?q=${encodeURIComponent(queryText)}&limit=1`);
    const top = (data.suggestions || [])[0] || null;
    updateSelectedPlaceUI(top);
    if (top) inputEl.value = top.label;
  } catch (_) {
    updateSelectedPlaceUI(null);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("prediction", { publicPage: true });

  activeStakeholderRole = user ? user.role : "guest";
  const roleBadge = document.getElementById("locked-role-badge");
  if (roleBadge) {
    roleBadge.textContent = user ? `Role: ${user.role_display}` : "Role: Guest Visitor";
  }

  initDefaultDateTime();
  renderStakeholderCenter();

  const placeInput = document.getElementById("place-search-input");
  placeInput?.addEventListener("input", () => {
    const val = placeInput.value.trim();
    // Invalidate previous geocoded selection whenever user edits text manually
    updateSelectedPlaceUI(null);
    if (geocodeTimer) clearTimeout(geocodeTimer);
    if (val.length < 2) {
      closeSuggestionsMenu();
      return;
    }
    geocodeTimer = setTimeout(() => fetchGeocodeSuggestions(val), 240);
  });

  document.addEventListener("click", (evt) => {
    const wrap = document.querySelector(".place-search-wrap");
    if (wrap && !wrap.contains(evt.target)) {
      closeSuggestionsMenu();
    }
  });

  document.getElementById("preset-high-risk")?.addEventListener("click", () => {
    applyPresetPlace("Atlanta, GA", "2025-11-14", "23:30");
  });
  document.getElementById("preset-low-risk")?.addEventListener("click", () => {
    applyPresetPlace("Los Angeles, CA", "2025-10-15", "11:00");
  });

  document.getElementById("reset-form-btn")?.addEventListener("click", () => {
    document.getElementById("prediction-form")?.reset();
    updateSelectedPlaceUI(null);
    initDefaultDateTime();
    closeSuggestionsMenu();
    document.getElementById("form-error").style.display = "none";
  });

  document.getElementById("prediction-form")?.addEventListener("submit", submitPrediction);

  document.getElementById("download-pdf-btn")?.addEventListener("click", () => {
    if (!latestPrediction || !latestPrediction.pdf_download_url) return;
    downloadProtectedPdf(latestPrediction.pdf_download_url, `${latestPrediction.report_id}.pdf`);
  });

  document.querySelectorAll("[data-tier-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      syncStakeholderTabs(btn.getAttribute("data-tier-tab"));
    });
  });

  try {
    const sg = await apiFetch("/api/stakeholder-guidance");
    if (sg.active_role) activeStakeholderRole = sg.active_role;
    stakeholderCatalog = {
      guest: sg.general_public?.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.guest,
      general_public: sg.general_public?.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.general_public,
      traffic_police: sg.traffic_police?.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.traffic_police,
      emergency_services: sg.emergency_services?.all_tiers || DEFAULT_STAKEHOLDER_CATALOG.emergency_services,
    };
    renderStakeholderCenter();
  } catch (_) {}
});
