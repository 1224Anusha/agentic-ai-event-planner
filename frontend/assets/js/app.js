/**
 * Shared frontend client utilities, auth guards, sidebar hydration, and REST helpers.
 */

const APP_NAV_ITEMS = [
  { key: "dashboard", label: "Dashboard", href: "/dashboard", icon: "layout-dashboard" },
  { key: "create-event", label: "Create New Event", href: "/create-event", icon: "plus-circle" },
  { key: "my-events", label: "My Events", href: "/my-events", icon: "calendar-days" },
  { key: "ai-planner", label: "AI Event Planner", href: "/ai-planner", icon: "bot" },
  { key: "budget", label: "Budget Overview", href: "/budget", icon: "wallet" },
  { key: "agents", label: "AI Agents", href: "/agents", icon: "cpu" },
  { key: "resources", label: "Resource Estimation", href: "/resources", icon: "boxes" },
  { key: "schedule", label: "Event Schedule", href: "/schedule", icon: "clock" },
  { key: "proposals", label: "AI Proposals", href: "/proposals", icon: "file-text" },
  { key: "reports", label: "Reports", href: "/reports", icon: "file-down" },
  { key: "payment", label: "Event Payment", href: "/payment", icon: "credit-card" },
  { key: "assistant", label: "AI Assistant & FAQs", href: "/assistant", icon: "message-square" },
  { key: "notifications", label: "Notifications", href: "/notifications", icon: "bell" },
  { key: "profile", label: "Settings", href: "/profile", icon: "settings" },
];

const CURRENCY_SYMBOLS = { INR: "₹", USD: "$", EUR: "€", GBP: "£" };

function formatMoney(amount, currency = "INR") {
  const num = Number(amount || 0);
  const sym = CURRENCY_SYMBOLS[(currency || "INR").toUpperCase()] || `${currency} `;
  return `${sym}${num.toLocaleString(undefined, { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short", hour12: true });
}

function formatTime12h(raw) {
  if (!raw) return "09:30 AM";
  const s = String(raw).trim().toUpperCase();
  const m12 = s.match(/^(\d{1,2}):(\d{2})\s*(AM|PM)$/);
  if (m12) {
    const h = Math.min(12, Math.max(1, parseInt(m12[1], 10)));
    return `${String(h).padStart(2, "0")}:${m12[2]} ${m12[3]}`;
  }
  const m24 = s.match(/^(\d{1,2}):(\d{2})(?::\d{2})?$/);
  if (m24) {
    let h24 = parseInt(m24[1], 10);
    const period = h24 >= 12 ? "PM" : "AM";
    let h12 = h24 % 12;
    if (h12 === 0) h12 = 12;
    return `${String(h12).padStart(2, "0")}:${m24[2]} ${period}`;
  }
  return s;
}

function populate12HourPicker(hourId, minuteId, periodId, hiddenId, defaultTime = "09:30 AM") {
  const hEl = document.getElementById(hourId);
  const mEl = document.getElementById(minuteId);
  const pEl = document.getElementById(periodId);
  const hiddenEl = hiddenId ? document.getElementById(hiddenId) : null;
  if (!hEl || !mEl || !pEl) return "";

  if (!hEl.options.length) {
    for (let h = 1; h <= 12; h += 1) {
      const val = String(h).padStart(2, "0");
      hEl.add(new Option(val, val));
    }
  }
  if (!mEl.options.length) {
    for (let m = 0; m < 60; m += 1) {
      const val = String(m).padStart(2, "0");
      mEl.add(new Option(val, val));
    }
  }
  if (!pEl.options.length) {
    pEl.add(new Option("AM", "AM"));
    pEl.add(new Option("PM", "PM"));
  }

  const sync = () => {
    const formatted = `${hEl.value}:${mEl.value} ${pEl.value}`;
    if (hiddenEl) hiddenEl.value = formatted;
    return formatted;
  };
  hEl.onchange = sync;
  mEl.onchange = sync;
  pEl.onchange = sync;

  const norm = formatTime12h(defaultTime);
  const parts = norm.match(/^(\d{2}):(\d{2})\s+(AM|PM)$/);
  if (parts) {
    hEl.value = parts[1];
    mEl.value = parts[2];
    pEl.value = parts[3];
  }
  return sync();
}

function getCategoryImage(eventType) {
  const t = (eventType || "").toLowerCase();
  if (t.includes("college") || t.includes("symposium") || t.includes("hackathon")) return "/static/assets/images/college-fest.jpg";
  if (t.includes("wedding")) return "/static/assets/images/wedding-stage.jpg";
  if (t.includes("engagement")) return "/static/assets/images/event-decoration.jpg";
  if (t.includes("anniversary")) return "/static/assets/images/venue-hall.jpg";
  if (t.includes("birthday")) return "/static/assets/images/birthday-party.jpg";
  if (t.includes("music") || t.includes("concert") || t.includes("private")) return "/static/assets/images/music-concert.jpg";
  if (t.includes("corporate") || t.includes("conference") || t.includes("seminar") || t.includes("workshop")) {
    return "/static/assets/images/corporate-seminar.jpg";
  }
  return "/static/assets/images/hero-conference.jpg";
}

function showToast(message, type = "info") {
  let container = document.getElementById("toastContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container-custom";
    document.body.appendChild(container);
  }
  const colorMap = {
    success: "#22c55e",
    error: "#ef4444",
    warning: "#f59e0b",
    info: "#00c2ff",
  };
  const iconMap = {
    success: "check-circle-2",
    error: "alert-triangle",
    warning: "alert-circle",
    info: "sparkles",
  };
  const box = document.createElement("div");
  box.className = "toast-box";
  box.style.borderColor = colorMap[type] || colorMap.info;
  box.innerHTML = `
    <i data-lucide="${iconMap[type] || "sparkles"}" style="color:${colorMap[type] || colorMap.info};width:20px;height:20px;flex-shrink:0;margin-top:2px;"></i>
    <div style="font-size:15.5px;line-height:1.45;flex:1;">${escapeHtml(message)}</div>
  `;
  container.appendChild(box);
  if (window.lucide) window.lucide.createIcons();
  setTimeout(() => box.remove(), 4500);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

let _plannerSyncChannel = null;
try {
  if (typeof BroadcastChannel !== "undefined") {
    _plannerSyncChannel = new BroadcastChannel("agentic_planner_sync");
  }
} catch (_) {}

function notifyPlannerDataChanged(sourceUrl = "") {
  const payload = { source: String(sourceUrl || ""), ts: Date.now() };
  try {
    localStorage.setItem("plannerSyncStamp", JSON.stringify(payload));
  } catch (_) {}
  try {
    if (_plannerSyncChannel) _plannerSyncChannel.postMessage(payload);
  } catch (_) {}
}

async function apiFetch(url, options = {}) {
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const defaultHeaders = isFormData ? {} : { "Content-Type": "application/json" };
  const opts = {
    credentials: "same-origin",
    headers: { ...defaultHeaders, ...(options.headers || {}) },
    ...options,
  };
  const resp = await fetch(url, opts);
  const contentType = resp.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await resp.json() : null;
  if (resp.status === 401 && !String(url).startsWith("/api/auth/login")) {
    showToast("Session expired or unauthenticated. Redirecting to login...", "warning");
    setTimeout(() => { window.location.href = "/login"; }, 900);
    const err = new Error("Unauthorized");
    err.status = 401;
    err.data = data;
    throw err;
  }
  if (!resp.ok) {
    const msg = (data && (data.error || (data.details && data.details.join(" ")))) || `Request failed (${resp.status})`;
    const err = new Error(msg);
    err.status = resp.status;
    err.data = data;
    if (resp.status === 403 && data && data.requires_verification && !String(url).startsWith("/api/auth/")) {
      window.location.href = data.redirect_url || "/verify-otp";
    }
    throw err;
  }
  const method = String(opts.method || "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && String(url).startsWith("/api/")) {
    notifyPlannerDataChanged(url);
  }
  return data;
}

function getQueryEventId() {
  const params = new URLSearchParams(window.location.search);
  const val = params.get("event_id");
  return val ? Number(val) : null;
}

function setActiveEventId(eventId) {
  if (eventId) localStorage.setItem("activeEventId", String(eventId));
}

function getStoredEventId() {
  return getQueryEventId() || Number(localStorage.getItem("activeEventId") || 0) || null;
}

async function initAppShell(activeKey) {
  // Inject ambient background if not present
  if (!document.querySelector(".ai-bg-canvas")) {
    const bg = document.createElement("div");
    bg.className = "ai-bg-canvas";
    bg.innerHTML = `<div class="ai-orb ai-orb-1"></div><div class="ai-orb ai-orb-2"></div>`;
    document.body.prepend(bg);
  }

  const sidebar = document.getElementById("appSidebar");
  const topbarUserEl = document.getElementById("topbarUserName");

  if (sidebar) {
    const navHtml = APP_NAV_ITEMS.map((item) => {
      const isActive = item.key === activeKey ? "active" : "";
      const badge = item.key === "notifications"
        ? `<span id="navNotifBadge" class="badge rounded-pill bg-info text-dark ms-auto d-none" style="font-size:12.5px;">0</span>`
        : "";
      return `
        <a href="${item.href}" class="sidebar-link ${isActive}" title="${item.label}">
          <i data-lucide="${item.icon}"></i>
          <span class="nav-label">${item.label}</span>
          ${badge}
        </a>
      `;
    }).join("");

    sidebar.innerHTML = `
      <div class="sidebar-brand">
        <a href="/dashboard" class="brand-logo">
          <div class="brand-icon-box"><i data-lucide="sparkles"></i></div>
          <div class="brand-text">
            <div style="font-size:1.15rem;line-height:1.15;">Agentic AI</div>
            <div style="font-size:0.85rem;color:var(--secondary);font-weight:600;">Event Planner</div>
          </div>
        </a>
        <button id="collapseSidebarBtn" class="btn btn-sm text-muted-custom p-1 d-none d-lg-inline-flex" title="Toggle Sidebar">
          <i data-lucide="panel-left-close"></i>
        </button>
      </div>
      <nav class="sidebar-nav">
        ${navHtml}
        <button id="logoutBtn" class="sidebar-link text-danger mt-2 w-100 text-start" style="background:transparent;">
          <i data-lucide="log-out"></i>
          <span class="nav-label">Logout</span>
        </button>
      </nav>
      <div class="sidebar-footer">
        <div class="d-flex align-items-center gap-3">
          <div id="sidebarAvatar" class="brand-icon-box" style="width:42px;height:42px;font-size:1rem;">AI</div>
          <div class="sidebar-user-meta overflow-hidden">
            <div id="sidebarUserName" class="text-truncate fw-semibold" style="font-size:15.5px;">Loading...</div>
            <div id="sidebarUserEmail" class="text-truncate text-muted-custom" style="font-size:13.5px;">—</div>
          </div>
        </div>
      </div>
    `;

    // Backdrop for mobile
    const backdrop = document.createElement("div");
    backdrop.id = "sidebarBackdrop";
    backdrop.className = "sidebar-backdrop";
    document.body.appendChild(backdrop);

    document.getElementById("collapseSidebarBtn")?.addEventListener("click", () => {
      sidebar.classList.toggle("collapsed");
    });

    document.getElementById("mobileMenuBtn")?.addEventListener("click", () => {
      sidebar.classList.add("mobile-open");
      backdrop.classList.add("show");
    });

    backdrop.addEventListener("click", () => {
      sidebar.classList.remove("mobile-open");
      backdrop.classList.remove("show");
    });

    document.getElementById("logoutBtn")?.addEventListener("click", async () => {
      try {
        await apiFetch("/api/auth/logout", { method: "POST" });
      } catch (_) {}
      localStorage.removeItem("activeEventId");
      window.location.href = "/login";
    });
  }

  if (window.lucide) window.lucide.createIcons();

  // Fetch user profile & unread notifications
  try {
    const [profData, notifData] = await Promise.all([
      apiFetch("/api/auth/profile"),
      apiFetch("/api/notifications"),
    ]);
    const user = profData.user;
    if (user) {
      const initials = (user.full_name || "U")
        .split(" ")
        .map((p) => p[0])
        .slice(0, 2)
        .join("")
        .toUpperCase();
      const sAvatar = document.getElementById("sidebarAvatar");
      const sName = document.getElementById("sidebarUserName");
      const sEmail = document.getElementById("sidebarUserEmail");
      if (sAvatar) sAvatar.textContent = initials;
      if (sName) sName.textContent = user.full_name;
      if (sEmail) sEmail.textContent = user.email || user.phone || "—";
      if (topbarUserEl) topbarUserEl.textContent = user.full_name;
      if (user.is_admin && sidebar) {
        const navEl = sidebar.querySelector(".sidebar-nav");
        const logoutBtn = document.getElementById("logoutBtn");
        if (navEl && !navEl.querySelector('a[href="/admin/payments"]')) {
          const adminLink = document.createElement("a");
          adminLink.href = "/admin/payments";
          adminLink.className = `sidebar-link ${activeKey === "admin-payments" ? "active" : ""}`;
          adminLink.title = "Verify Payments (Admin)";
          adminLink.innerHTML = `<i data-lucide="shield-check"></i><span class="nav-label">Verify Payments</span>`;
          navEl.insertBefore(adminLink, logoutBtn || null);
          if (window.lucide) window.lucide.createIcons();
        }
      }
    }
    const badge = document.getElementById("navNotifBadge");
    if (badge && notifData && notifData.unread_count > 0) {
      badge.textContent = notifData.unread_count;
      badge.classList.remove("d-none");
    }
    return user;
  } catch (_) {
    return null;
  }
}

async function populateEventSelector(selectEl, onSelect) {
  const data = await apiFetch("/api/events");
  const events = data.events || [];
  if (!events.length) {
    selectEl.innerHTML = `<option value="">No events found — Create an event first</option>`;
    if (onSelect) onSelect(null, null);
    return null;
  }
  const preferredId = getStoredEventId();
  let chosen = events.find((e) => e.id === preferredId) || events[0];
  selectEl.innerHTML = events
    .map((ev) => `<option value="${ev.id}">${escapeHtml(ev.title)} (${escapeHtml(ev.event_type)} • v${ev.current_version})</option>`)
    .join("");
  selectEl.value = String(chosen.id);
  setActiveEventId(chosen.id);

  selectEl.addEventListener("change", () => {
    const id = Number(selectEl.value);
    setActiveEventId(id);
    const evObj = events.find((e) => e.id === id);
    if (onSelect) onSelect(id, evObj);
  });

  if (onSelect) onSelect(chosen.id, chosen);
  return chosen;
}


function normalizePaymentStatus(status) {
  const s = String(status || "Unpaid").trim();
  if (["paid", "verified", "fully paid"].includes(s.toLowerCase())) return "Fully Paid";
  return s || "Unpaid";
}

function paymentPillClass(status) {
  const norm = normalizePaymentStatus(status).toLowerCase();
  if (norm === "fully paid") return "status-fully-paid";
  if (norm === "awaiting verification" || norm === "pending") return "status-awaiting-verification";
  if (norm.includes("reject") || norm.includes("fail")) return "status-payment-rejected";
  return "status-unpaid";
}

function registerRealtimeSync(callback, intervalMs = 8000) {
  if (typeof callback !== "function") return;
  if (_plannerSyncChannel) {
    _plannerSyncChannel.addEventListener("message", () => callback(true));
  }
  window.addEventListener("storage", (e) => {
    if (e.key === "plannerSyncStamp") callback(true);
  });
  window.addEventListener("focus", () => callback(true));
  window.addEventListener("pageshow", () => callback(true));
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") callback(true);
  });
  if (intervalMs > 0) {
    setInterval(() => {
      if (document.visibilityState === "visible") callback(true);
    }, intervalMs);
  }
}

// Auto-bootstrap site-wide 3D Robot Assistant & Blue/Cyan Particle Effects on every page
(function ensureRobot3DLoaded() {
  if (!document.querySelector(".ai-bg-canvas")) {
    const bg = document.createElement("div");
    bg.className = "ai-bg-canvas";
    bg.innerHTML = `<div class="ai-orb ai-orb-1"></div><div class="ai-orb ai-orb-2"></div>`;
    document.body.prepend(bg);
  }
  if (!window.Robot3D && !document.querySelector('script[src*="/assets/js/robot3d.js"]')) {
    const s = document.createElement("script");
    s.src = "/assets/js/robot3d.js";
    s.defer = true;
    document.body.appendChild(s);
  }
  if (!window.ProjectChatbot && !document.querySelector('script[src*="/assets/js/chatbot.js"]')) {
    const c = document.createElement("script");
    c.src = "/assets/js/chatbot.js";
    c.defer = true;
    document.body.appendChild(c);
  }
})();
