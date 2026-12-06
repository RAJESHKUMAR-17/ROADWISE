/**
 * ROADWISE Stakeholder Login Page Controller
 */

document.addEventListener("DOMContentLoaded", async () => {
  const existing = await initPageAuth("login", { publicPage: true });
  if (existing && existing.dashboard_url) {
    window.location.replace(existing.dashboard_url);
    return;
  }

  const params = new URLSearchParams(window.location.search);
  const reason = params.get("reason");
  const nextUrl = params.get("next");
  const banner = document.getElementById("login-reason-banner");
  if (banner && reason) {
    const messages = {
      auth_required: "Please sign in to access your ROADWISE dashboard or saved history.",
      expired: "Your session expired or was revoked. Please sign in again.",
      logged_out: "You have been securely logged out.",
      unauthorized: "Unauthorized access blocked. Please authenticate with the required role.",
    };
    if (messages[reason]) {
      banner.style.display = "block";
      banner.textContent = messages[reason];
    }
  } else if (banner && params.get("registered") === "1") {
    banner.style.display = "block";
    banner.textContent = "Registration complete! Sign in with your new General Public credentials.";
  }

  const form = document.getElementById("login-form");
  const errBox = document.getElementById("login-error");
  const submitBtn = document.getElementById("login-submit-btn");

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.style.display = "none";

    const email = (document.getElementById("login-email")?.value || "").trim();
    const password = document.getElementById("login-password")?.value || "";
    if (!email || !password) {
      errBox.style.display = "block";
      errBox.textContent = "Email and password are required.";
      return;
    }

    submitBtn.disabled = true;
    submitBtn.innerHTML = `<span class="spinner"></span><span>Signing In...</span>`;
    try {
      const data = await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      saveAuthSession(data.access_token, data.user);
      const target =
        nextUrl && !nextUrl.includes("login.html") && nextUrl.endsWith(".html")
          ? nextUrl
          : data.user.dashboard_url;
      window.location.href = target;
    } catch (err) {
      errBox.style.display = "block";
      errBox.textContent = err.message || "Authentication failed.";
      submitBtn.disabled = false;
      submitBtn.textContent = "Sign In →";
    }
  });
});
