/**
 * Shared category form submission, organized Event Plan Dashboard renderer,
 * and automatic post-planning navigation to the Payment Page.
 */

let _catBarChart = null;
let _catPieChart = null;
let _redirectTimer = null;

function setDefaultFutureDate(inputId = "eventDate", daysAhead = 14) {
  const el = document.getElementById(inputId);
  if (el && !el.value) {
    const d = new Date();
    d.setDate(d.getDate() + daysAhead);
    el.value = d.toISOString().split("T")[0];
  }
}

async function initCategoryPage(categorySlug, formId, collectPayloadFn) {
  lucide.createIcons();
  setDefaultFutureDate("eventDate", 14);

  const auth = await getAuthState();
  if (!auth.authenticated) {
    openLoginPopup(window.location.pathname, document.title.split("—")[0].trim());
  }

  const form = document.getElementById(formId);
  const errBox = document.getElementById("catErrorBox");
  const submitBtn = document.getElementById("generatePlanBtn");

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    errBox.classList.add("d-none");

    const currentAuth = await getAuthState(true);
    if (!currentAuth.authenticated) {
      openLoginPopup(window.location.pathname, document.title.split("—")[0].trim());
      return;
    }

    const payload = { category_slug: categorySlug, ...collectPayloadFn() };
    submitBtn.disabled = true;
    submitBtn.innerHTML = `<span class="spinner-border spinner-border-sm"></span> Running Multi-Agent AI Planner...`;

    try {
      const resp = await apiFetch("/api/category-plan/generate", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setActiveEventId(resp.event_id);
      renderCategoryPlanDashboard(resp);
      showToast("Event plan generated! Redirecting to Payment Page...", "success");
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("d-none");
    } finally {
      submitBtn.disabled = false;
      submitBtn.innerHTML = `<i data-lucide="sparkles" style="width:18px;"></i> Generate Event Plan`;
      lucide.createIcons();
    }
  });
}

function renderCategoryPlanDashboard(resp) {
  const container = document.getElementById("generatedPlanDashboard");
  if (!container) return;

  const r = resp.result;
  const ev = r.event || {};
  const b = r.budget || {};
  const res = r.resources || {};
  const venues = (r.venues && r.venues.venues) || [];
  const sched = r.schedule || {};
  const prop = r.proposal || {};
  const cur = ev.currency || b.currency || "INR";
  const paymentUrl = resp.payment_url || `/payment?event_id=${ev.id}`;
  const tailored = (prop.tailored_recommendations) || (prop.full_plan && prop.full_plan.tailored_recommendations) || {};

  const overrunBanner = b.is_over_budget
    ? `<div class="alert alert-danger mb-4"><strong>Budget Overrun Alert:</strong> ${escapeHtml(b.notes)}</div>`
    : `<div class="alert alert-success mb-4" style="background:rgba(34,197,94,0.14);border-color:rgba(34,197,94,0.38);color:#bbf7d0;"><strong>Budget Status:</strong> ${escapeHtml(b.notes)}</div>`;

  const cats = b.categories || [];
  const tips = [...(b.savings_opportunities || []), ...(b.optimization_suggestions || [])];
  const resItems = res.items || [];
  const schedItems = sched.items || [];

  container.classList.remove("d-none");
  container.innerHTML = `
    <div class="glass-card p-4 mb-4" style="border-color:var(--secondary);background:rgba(0,194,255,0.08);">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">AI Event Planning Complete (${escapeHtml((r.mode || "fallback").toUpperCase())} Mode)</span>
          <h4 class="fw-bold mb-1">${escapeHtml(ev.title)}</h4>
          <div class="small text-cyan mb-1">${escapeHtml(ev.event_date)} • Start: ${escapeHtml(formatTime12h(ev.event_time))} (${ev.duration_hours || 6} hrs)</div>
          <div id="redirectCountdownText" class="text-muted-custom">Automatically redirecting to Payment Page in <strong>4s</strong>...</div>
        </div>
        <div class="d-flex gap-2 flex-wrap">
          <button type="button" id="stayReviewBtn" class="btn-ai-outline btn-sm">Stay &amp; Review Plan</button>
          <a href="/agents?event_id=${ev.id}" class="btn-ai-outline btn-sm">Open Workspace</a>
          <a href="${paymentUrl}" id="proceedPaymentNowBtn" class="btn-ai-primary btn-sm">Proceed to Payment →</a>
        </div>
      </div>
    </div>

    ${overrunBanner}

    <!-- KPI Row -->
    <div class="kpi-grid mb-4">
      <div class="glass-card kpi-card"><div class="text-muted-custom">Customer's Total Budget</div><div class="kpi-value text-cyan">${formatMoney(b.available_budget, cur)}</div></div>
      <div class="glass-card kpi-card"><div class="text-muted-custom">Estimated Total Expenses</div><div class="kpi-value">${formatMoney(b.total_estimated_cost, cur)}</div></div>
      <div class="glass-card kpi-card"><div class="text-muted-custom">Remaining Budget</div><div class="kpi-value" style="color:${b.is_over_budget ? "#DC2626" : "#16A34A"};">${formatMoney(b.remaining_budget, cur)}</div></div>
      <div class="glass-card kpi-card"><div class="text-muted-custom">Budget Utilization</div><div class="kpi-value text-purple">${b.utilization_percent ?? 0}%</div></div>
    </div>

    ${venues.length ? `
      <div class="glass-card p-4 mb-4">
        <h5 class="fw-bold mb-3">AI Venue Recommendations (Affordable First)</h5>
        <div class="cards-grid-2">
          ${venues.map((v) => `
            <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid ${v.is_over_budget ? "rgba(220,38,38,0.45)" : "var(--border-glass)"};">
              <div class="d-flex justify-content-between align-items-center mb-1">
                <strong>${escapeHtml(v.name)}</strong>
                <span class="${v.is_over_budget ? "status-pill status-Failed" : "badge-cyan"}">${v.is_over_budget ? "Over-Budget Alternative" : "Within Budget"}</span>
              </div>
              <div class="small text-muted-custom mb-1">${escapeHtml(v.location)} • Capacity: ${v.capacity}</div>
              <div class="fw-bold text-cyan mb-1">Est. Price: ${formatMoney(v.estimated_price, v.currency || cur)}</div>
              <div class="small text-muted-custom">${escapeHtml(v.recommendation_reason)}</div>
            </div>
          `).join("")}
        </div>
      </div>
    ` : ""}

    <!-- Charts -->
    <div class="dashboard-charts-grid mb-4">
      <div class="glass-card p-4">
        <h5 class="fw-bold mb-3">Budget Breakdown by Category</h5>
        <div class="chart-container-lg"><canvas id="catPlanBarChart"></canvas></div>
      </div>
      <div class="glass-card p-4">
        <h5 class="fw-bold mb-3">Allocation Share</h5>
        <div class="chart-container-lg"><canvas id="catPlanPieChart"></canvas></div>
      </div>
    </div>

    <!-- Tailored Decor, Catering, Equipment & Cost Savings -->
    <div class="dashboard-bottom-grid mb-4">
      <div class="glass-card p-4">
        <h5 class="fw-bold text-cyan mb-3">Tailored Decor, Catering &amp; Equipment</h5>
        <div class="d-flex flex-column gap-3">
          <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);"><strong>Decorations:</strong> ${escapeHtml(tailored.decorations || "Custom stage & ambient styling.")}</div>
          <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);"><strong>Catering:</strong> ${escapeHtml(tailored.catering || "Tailored menu & beverage stations.")}</div>
          <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);"><strong>Equipment &amp; AV:</strong> ${escapeHtml(tailored.equipment || "Sound, lighting & projection setup.")}</div>
        </div>
      </div>
      <div class="glass-card p-4">
        <h5 class="fw-bold text-cyan mb-3">Cost-Saving &amp; Optimization Suggestions</h5>
        <ul class="d-flex flex-column gap-2 ps-3 mb-0">
          ${tips.map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
        </ul>
      </div>
    </div>

    <!-- Resource Estimation Table -->
    <div class="glass-card p-4 mb-4">
      <h5 class="fw-bold mb-3">Required Resources (${resItems.length} Items)</h5>
      <div class="table-responsive">
        <table class="table-dark-glass">
          <thead><tr><th>Category</th><th>Resource</th><th>Quantity</th><th>Priority</th><th>Purpose</th></tr></thead>
          <tbody>
            ${resItems.map((it) => `
              <tr>
                <td><span class="badge-ai">${escapeHtml(it.category)}</span></td>
                <td class="fw-semibold">${escapeHtml(it.resource_name)}</td>
                <td class="text-cyan fw-bold">${escapeHtml(it.quantity)} ${escapeHtml(it.unit)}</td>
                <td><span class="badge-cyan">${escapeHtml(it.priority)}</span></td>
                <td class="text-muted-custom">${escapeHtml(it.purpose)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>

    <!-- Schedule Timeline -->
    <div class="glass-card p-4 mb-4">
      <h5 class="fw-bold mb-3">Event Schedule &amp; Timeline</h5>
      <div class="timeline-list">
        ${schedItems.map((t) => `
          <div class="timeline-item">
            <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
              <div class="d-flex justify-content-between flex-wrap gap-2 mb-1">
                <span class="badge-cyan">${escapeHtml(formatTime12h(t.start_time))} – ${escapeHtml(formatTime12h(t.end_time))} (${escapeHtml(t.phase)})</span>
                <span class="small text-muted-custom">Deadline: ${escapeHtml(t.deadline)}</span>
              </div>
              <h6 class="fw-bold mb-1">${escapeHtml(t.title)}</h6>
              <div class="small text-muted-custom">${escapeHtml(t.description)}</div>
            </div>
          </div>
        `).join("")}
      </div>
    </div>
  `;

  if (_catBarChart) _catBarChart.destroy();
  _catBarChart = new Chart(document.getElementById("catPlanBarChart"), {
    type: "bar",
    data: {
      labels: cats.map((c) => c.name),
      datasets: [{ label: `Estimated Cost (${cur})`, data: cats.map((c) => c.estimated_cost), backgroundColor: "#2563EB", borderRadius: 8 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: "#142D4E", font: { size: 14 } } } },
      scales: { x: { ticks: { color: "#475569", font: { size: 13 } }, grid: { color: "rgba(20,45,78,0.08)" } }, y: { ticks: { color: "#475569", font: { size: 13 } }, grid: { color: "rgba(20,45,78,0.08)" } } },
    },
  });

  if (_catPieChart) _catPieChart.destroy();
  _catPieChart = new Chart(document.getElementById("catPlanPieChart"), {
    type: "doughnut",
    data: {
      labels: cats.map((c) => c.name),
      datasets: [{ data: cats.map((c) => c.estimated_cost), backgroundColor: ["#2563EB", "#06B6D4", "#0EA5E9", "#1D4ED8", "#38BDF8", "#102747", "#60A5FA"], borderWidth: 0 }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom", labels: { color: "#142D4E", font: { size: 14 } } } },
    },
  });

  container.scrollIntoView({ behavior: "smooth", block: "start" });

  // Automatic redirect to Payment Page after planning completes
  if (_redirectTimer) clearInterval(_redirectTimer);
  let secondsLeft = 4;
  const countdownEl = document.getElementById("redirectCountdownText");
  _redirectTimer = setInterval(() => {
    secondsLeft -= 1;
    if (secondsLeft <= 0) {
      clearInterval(_redirectTimer);
      window.location.href = paymentUrl;
    } else if (countdownEl) {
      countdownEl.innerHTML = `Automatically redirecting to Payment Page in <strong>${secondsLeft}s</strong>...`;
    }
  }, 1000);

  document.getElementById("stayReviewBtn")?.addEventListener("click", () => {
    clearInterval(_redirectTimer);
    if (countdownEl) {
      countdownEl.innerHTML = `Review mode active. Click <strong>Proceed to Payment</strong> whenever ready.`;
    }
  });
}
