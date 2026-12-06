/**
 * Administrator Console Controller (authenticated via Administrator JWT — NO X-Admin-Key in browser JS)
 */

let adminCurrentUserId = null;
let cachedAdminUsers = [];

function showAdminMessage(msg, isError = false) {
  const okBox = document.getElementById("adm-ok");
  const errBox = document.getElementById("adm-error");
  if (isError) {
    errBox.style.display = "block";
    errBox.textContent = msg;
    okBox.style.display = "none";
  } else {
    okBox.style.display = "block";
    okBox.textContent = msg;
    errBox.style.display = "none";
  }
}

function renderUsersTable() {
  const filterVal = (document.getElementById("adm-role-filter")?.value || "all").toLowerCase();
  const tbody = document.getElementById("adm-users-body");
  const filtered = cachedAdminUsers.filter(
    (u) => filterVal === "all" || u.role.toLowerCase() === filterVal
  );

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:1.25rem; color:var(--muted-foreground);">No matching accounts.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((u) => {
      const isSelf = u.user_id === adminCurrentUserId;
      return `
        <tr>
          <td class="num">#${u.user_id}</td>
          <td>
            <strong>${escapeHtml(u.full_name)}</strong><br/>
            <span style="font-size:0.76rem; color:var(--muted-foreground);">${escapeHtml(u.email)}</span>
          </td>
          <td><span class="badge">${escapeHtml(u.role_display)}</span></td>
          <td>
            <span class="badge ${u.is_active ? "badge-low" : "badge-high"}">${u.is_active ? "Active" : "Inactive"}</span>
          </td>
          <td>
            ${
              isSelf
                ? `<span style="font-size:0.76rem; color:var(--muted-foreground);">Current Admin</span>`
                : `
                <div style="display:flex; gap:0.35rem; flex-wrap:wrap;">
                  <button type="button" class="btn btn-outline btn-sm adm-toggle-btn" data-id="${u.user_id}" data-active="${u.is_active}" style="height:28px; padding:0 0.55rem; font-size:0.74rem;">
                    ${u.is_active ? "Deactivate" : "Activate"}
                  </button>
                  <button type="button" class="btn btn-outline btn-sm adm-del-btn" data-id="${u.user_id}" data-email="${escapeHtml(u.email)}" style="height:28px; padding:0 0.55rem; font-size:0.74rem; color:#dc2626;">
                    Delete
                  </button>
                </div>
              `
            }
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll(".adm-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const uid = Number(btn.getAttribute("data-id"));
      const currentlyActive = btn.getAttribute("data-active") === "true";
      try {
        const updated = await apiFetch(`/api/admin/users/${uid}`, {
          method: "PATCH",
          body: JSON.stringify({ is_active: !currentlyActive }),
        });
        showAdminMessage(
          `Updated ${updated.email}: active status is now ${updated.is_active ? "Active" : "Inactive"}.`
        );
        await loadAdminConsole();
      } catch (err) {
        showAdminMessage(err.message, true);
      }
    });
  });

  tbody.querySelectorAll(".adm-del-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const uid = Number(btn.getAttribute("data-id"));
      const email = btn.getAttribute("data-email");
      try {
        await apiFetch(`/api/admin/users/${uid}`, { method: "DELETE" });
        showAdminMessage(`Deleted user account ${email}.`);
        await loadAdminConsole();
      } catch (err) {
        showAdminMessage(err.message, true);
      }
    });
  });
}

async function loadAdminConsole() {
  try {
    const data = await apiFetch("/api/admin/dashboard");
    const st = data.system_stats || {};
    const roles = st.users_by_role || {};

    document.getElementById("adm-kpi-users").textContent = fmtNum(st.total_users || 0);
    document.getElementById("adm-kpi-active").textContent =
      `${fmtNum(st.active_users)} active · ${fmtNum(st.inactive_users)} inactive`;
    document.getElementById("adm-kpi-roles").textContent =
      `Pub:${roles.general_public || 0} / Pol:${roles.traffic_police || 0} / EMS:${roles.emergency_services || 0} / Adm:${roles.administrator || 0}`;
    document.getElementById("adm-kpi-preds").textContent = fmtNum(st.total_predictions || 0);
    const pRoles = st.predictions_by_role || {};
    document.getElementById("adm-kpi-preds-sub").textContent =
      Object.entries(pRoles)
        .map(([k, v]) => `${k}:${v}`)
        .join(" · ") || "No predictions yet";
    document.getElementById("adm-kpi-model").textContent =
      (st.best_model_name || "Random Forest").replace(" Classifier", "") +
      (st.calibration_verified ? " (Calibrated)" : "");
    document.getElementById("adm-kpi-revoked").textContent =
      `${fmtNum(st.revoked_sessions_count)} revoked tokens · ${fmtNum(st.activity_log_count)} audit logs`;

    cachedAdminUsers = data.users || [];
    renderUsersTable();

    const logs = data.activity_logs || [];
    document.getElementById("adm-logs-badge").textContent = `Latest ${logs.length} events`;
    document.getElementById("adm-logs-body").innerHTML = logs
      .map((l) => {
        const ts = l.created_at ? l.created_at.replace("T", " ").slice(0, 19) : "—";
        return `
          <tr>
            <td class="num" style="white-space:nowrap;">${escapeHtml(ts)}</td>
            <td><strong>${escapeHtml(l.action)}</strong></td>
            <td>${escapeHtml(l.actor_email || "anonymous")}</td>
            <td><span class="badge">${escapeHtml(l.actor_role)}</span></td>
            <td class="num">${escapeHtml(l.target_resource || "—")}</td>
            <td><span class="badge ${l.status === "success" ? "badge-low" : "badge-high"}">${escapeHtml(l.status)}</span></td>
            <td style="font-size:0.78rem; color:var(--muted-foreground);">${escapeHtml(l.detail || "")}</td>
          </tr>
        `;
      })
      .join("");
  } catch (err) {
    showAdminMessage(`Failed to load administrator console: ${err.message}`, true);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  const user = await initPageAuth("admin-dashboard", { requiredRole: "administrator" });
  if (!user) return;
  adminCurrentUserId = user.user_id;

  document.getElementById("adm-welcome-sub").textContent =
    `Signed in as ${user.full_name} (${user.role_display}) — User provisioning, status controls, system statistics & audit logs.`;

  document.getElementById("adm-role-filter")?.addEventListener("change", renderUsersTable);
  document.getElementById("adm-refresh-btn")?.addEventListener("click", loadAdminConsole);

  document.getElementById("adm-create-user-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = document.getElementById("adm-create-btn");
    const fullName = (document.getElementById("adm-new-name")?.value || "").trim();
    const email = (document.getElementById("adm-new-email")?.value || "").trim();
    const role = document.getElementById("adm-new-role")?.value || "general_public";
    const password = document.getElementById("adm-new-password")?.value || "";

    btn.disabled = true;
    try {
      const created = await apiFetch("/api/admin/users", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          email,
          role,
          password,
          is_active: true,
        }),
      });
      document.getElementById("adm-create-user-form")?.reset();
      showAdminMessage(
        `Created user #${created.user_id}: ${created.email} (${created.role_display}).`
      );
      await loadAdminConsole();
    } catch (err) {
      showAdminMessage(err.message, true);
    } finally {
      btn.disabled = false;
    }
  });

  await loadAdminConsole();
});
