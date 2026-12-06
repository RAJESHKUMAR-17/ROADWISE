/**
 * Public Self-Registration Page Controller (`general_public` role assigned server-side)
 */

document.addEventListener("DOMContentLoaded", async () => {
  const existing = await initPageAuth("register", { publicPage: true });
  if (existing && existing.dashboard_url) {
    window.location.replace(existing.dashboard_url);
    return;
  }

  const form = document.getElementById("register-form");
  const errBox = document.getElementById("register-error");
  const okBox = document.getElementById("register-success");
  const submitBtn = document.getElementById("reg-submit-btn");

  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.style.display = "none";
    okBox.style.display = "none";

    const fullName = (document.getElementById("reg-name")?.value || "").trim();
    const email = (document.getElementById("reg-email")?.value || "").trim();
    const password = document.getElementById("reg-password")?.value || "";
    const confirmPassword = document.getElementById("reg-confirm")?.value || "";

    if (fullName.length < 2) {
      errBox.style.display = "block";
      errBox.textContent = "Please enter your full name (at least 2 characters).";
      return;
    }
    if (!email.includes("@")) {
      errBox.style.display = "block";
      errBox.textContent = "Please enter a valid email address.";
      return;
    }
    if (password.length < 8) {
      errBox.style.display = "block";
      errBox.textContent = "Password must be at least 8 characters long.";
      return;
    }
    if (password !== confirmPassword) {
      errBox.style.display = "block";
      errBox.textContent = "Password and confirmation password do not match.";
      return;
    }

    submitBtn.disabled = true;
    submitBtn.innerHTML = `<span class="spinner"></span><span>Creating Account...</span>`;

    try {
      const user = await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName,
          email,
          password,
          confirm_password: confirmPassword,
        }),
      });
      okBox.style.display = "block";
      okBox.innerHTML = `
        <strong>Account created cleanly!</strong> Registered <strong>${escapeHtml(user.email)}</strong>
        as <strong>${escapeHtml(user.role_display)}</strong>. Redirecting to sign in...
      `;
      form.reset();
      setTimeout(() => {
        window.location.href = "login.html?registered=1";
      }, 900);
    } catch (err) {
      errBox.style.display = "block";
      errBox.textContent = err.message || "Registration failed.";
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = "Register General Public Account →";
    }
  });
});
