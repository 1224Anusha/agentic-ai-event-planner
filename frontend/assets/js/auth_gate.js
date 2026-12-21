/**
 * Authentication status checker and Login Popup Modal preserving intended event redirect.
 */

let _authCache = null;
let _pendingRedirectUrl = "/";

async function getAuthState(force = false) {
  if (_authCache && !force) return _authCache;
  try {
    const resp = await fetch("/api/auth/status", { credentials: "same-origin" });
    _authCache = await resp.json();
  } catch (_) {
    _authCache = { authenticated: false, user: null };
  }
  return _authCache;
}

function sanitizeNextUrl(url) {
  if (!url || typeof url !== "string") return "/";
  if (url.startsWith("/") && !url.startsWith("//")) return url;
  return "/";
}

function ensureAuthPopupModal() {
  if (document.getElementById("authPopupModal")) return;
  const wrapper = document.createElement("div");
  wrapper.innerHTML = `
    <div class="modal fade" id="authPopupModal" tabindex="-1" aria-hidden="true">
      <div class="modal-dialog modal-dialog-centered">
        <div class="modal-content glass-card">
          <div class="modal-header px-4 pt-4 pb-3" style="border-color:var(--border-glass);">
            <div>
              <h5 class="modal-title fw-bold mb-1">Sign In Required</h5>
              <div id="popupTargetLabel" class="small text-cyan">Please log in to continue to your selected event.</div>
            </div>
            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal" aria-label="Close"></button>
          </div>
          <div class="modal-body p-4">
            <div class="d-flex gap-2 mb-3">
              <button type="button" id="popupTabLogin" class="btn-ai-primary btn-sm flex-grow-1">Sign In</button>
              <button type="button" id="popupTabRegister" class="btn-ai-outline btn-sm flex-grow-1">Create Account</button>
            </div>
            <div id="popupAuthError" class="alert alert-danger d-none small py-2"></div>

            <form id="popupLoginForm">
              <div class="mb-3">
                <label class="form-label">Verified Email or Mobile Number</label>
                <input type="text" id="popupLoginEmail" class="form-control" placeholder="you@example.com or +919876543210" required />
              </div>
              <div class="mb-2">
                <label class="form-label">Password</label>
                <input type="password" id="popupLoginPassword" class="form-control" placeholder="Enter password" required />
              </div>
              <div class="text-end mb-3">
                <a href="/forgot-password" class="small text-cyan">Forgot password?</a>
              </div>
              <button type="submit" id="popupLoginSubmit" class="btn-ai-primary w-100">
                Sign In &amp; Continue
              </button>
            </form>

            <form id="popupRegisterForm" class="d-none">
              <div class="mb-3">
                <label class="form-label">Full Name</label>
                <input type="text" id="popupRegName" class="form-control" placeholder="Your full name" required />
              </div>
              <div class="mb-3">
                <label class="form-label">Email Address</label>
                <input type="email" id="popupRegEmail" class="form-control" placeholder="you@example.com" required />
              </div>
              <div class="mb-3">
                <label class="form-label">Mobile Number</label>
                <input type="tel" id="popupRegPhone" class="form-control" placeholder="+919876543210 or 9876543210" required />
              </div>
              <div class="row g-2 mb-4">
                <div class="col-sm-6">
                  <label class="form-label">Password (8+ chars)</label>
                  <input type="password" id="popupRegPass" class="form-control" placeholder="Min 8 chars" minlength="8" required />
                </div>
                <div class="col-sm-6">
                  <label class="form-label">Confirm</label>
                  <input type="password" id="popupRegConfirm" class="form-control" placeholder="Repeat" minlength="8" required />
                </div>
              </div>
              <button type="submit" id="popupRegSubmit" class="btn-ai-primary w-100">
                Register &amp; Verify OTP
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  `;
  document.body.appendChild(wrapper);

  const tabLogin = document.getElementById("popupTabLogin");
  const tabReg = document.getElementById("popupTabRegister");
  const fLogin = document.getElementById("popupLoginForm");
  const fReg = document.getElementById("popupRegisterForm");
  const errBox = document.getElementById("popupAuthError");

  tabLogin.addEventListener("click", () => {
    errBox.classList.add("d-none");
    fLogin.classList.remove("d-none");
    fReg.classList.add("d-none");
    tabLogin.className = "btn-ai-primary btn-sm flex-grow-1";
    tabReg.className = "btn-ai-outline btn-sm flex-grow-1";
  });

  tabReg.addEventListener("click", () => {
    errBox.classList.add("d-none");
    fReg.classList.remove("d-none");
    fLogin.classList.add("d-none");
    tabReg.className = "btn-ai-primary btn-sm flex-grow-1";
    tabLogin.className = "btn-ai-outline btn-sm flex-grow-1";
  });

  fLogin.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.classList.add("d-none");
    const btn = document.getElementById("popupLoginSubmit");
    btn.disabled = true;
    btn.textContent = "Signing in...";
    try {
      await apiFetch("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({
          identifier: document.getElementById("popupLoginEmail").value.trim(),
          password: document.getElementById("popupLoginPassword").value,
        }),
      });
      _authCache = null;
      window.location.href = sanitizeNextUrl(_pendingRedirectUrl);
    } catch (err) {
      if (err.data && err.data.requires_verification) {
        errBox.innerHTML = `${escapeHtml(err.message)} <a href="/verify-otp" class="text-cyan fw-bold">Verify Now</a>`;
      } else {
        errBox.textContent = err.message;
      }
      errBox.classList.remove("d-none");
      btn.disabled = false;
      btn.textContent = "Sign In & Continue";
    }
  });

  fReg.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.classList.add("d-none");
    const password = document.getElementById("popupRegPass").value;
    const confirm = document.getElementById("popupRegConfirm").value;
    if (password !== confirm) {
      errBox.textContent = "Passwords do not match.";
      errBox.classList.remove("d-none");
      return;
    }
    const btn = document.getElementById("popupRegSubmit");
    btn.disabled = true;
    btn.textContent = "Creating account...";
    try {
      const res = await apiFetch("/api/auth/register", {
        method: "POST",
        body: JSON.stringify({
          full_name: document.getElementById("popupRegName").value.trim(),
          email: document.getElementById("popupRegEmail").value.trim(),
          phone: document.getElementById("popupRegPhone").value.trim(),
          password,
          confirm_password: confirm,
          next: sanitizeNextUrl(_pendingRedirectUrl),
        }),
      });
      _authCache = null;
      window.location.href = res.redirect_url || "/verify-otp";
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("d-none");
      btn.disabled = false;
      btn.textContent = "Register & Verify OTP";
    }
  });
}

function openLoginPopup(targetUrl, labelText = "") {
  _pendingRedirectUrl = sanitizeNextUrl(targetUrl || "/");
  ensureAuthPopupModal();
  const labelEl = document.getElementById("popupTargetLabel");
  if (labelEl) {
    labelEl.textContent = labelText
      ? `Log in to continue to ${labelText}`
      : "Please log in to continue to your selected event.";
  }
  const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById("authPopupModal"));
  modal.show();
}

async function attachEventAuthGuards(selector = ".event-auth-guard") {
  const state = await getAuthState();
  document.querySelectorAll(selector).forEach((el) => {
    el.addEventListener("click", async (e) => {
      const current = await getAuthState();
      if (!current.authenticated) {
        e.preventDefault();
        const targetHref = el.getAttribute("href") || el.dataset.targetUrl || "/";
        const label = el.dataset.eventLabel || el.textContent.trim().slice(0, 50);
        openLoginPopup(targetHref, label);
      }
    });
  });
  return state;
}
