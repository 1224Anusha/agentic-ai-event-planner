/**
 * Unified Automated Multi-Agent Workflow Controller (Stages 1 -> 6 + Payment).
 * Restores persisted workflow state from SQLite on refresh and supports
 * Approve & Continue, Edit, Reject, Regenerate, and Failure Retry per stage.
 */

let _wfState = null;
let _viewingStage = "event_input";
let _wfChart = null;
let _compareVenueIds = new Set();

const STAGE_ORDER = [
  "event_input",
  "coordinator",
  "venue",
  "budget",
  "schedule",
  "proposal",
  "payment",
  "completed",
];

function statusClassForTracker(st) {
  if (!st) return "";
  if (st.status === "Approved" || st.status === "Completed") return "done";
  if (st.status === "Needs Revision") return "revision";
  if (st.status === "Failed") return "failed";
  if (st.stage_key === _viewingStage || st.status === "Awaiting Approval" || st.status === "Processing") return "active";
  return "";
}

function renderWorkflowTracker() {
  const tracker = document.getElementById("workflowTracker");
  if (!tracker) return;

  const stages = (_wfState && _wfState.stages) || STAGE_ORDER.map((k, idx) => ({
    stage_key: k,
    stage_order: idx + 1,
    stage_name: k.replace("_", " & ").replace(/\b\w/g, (c) => c.toUpperCase()),
    status: k === _viewingStage ? "Processing" : "Not Started",
  }));

  tracker.innerHTML = stages.map((st) => {
    const cls = statusClassForTracker(st);
    const activeBorder = st.stage_key === _viewingStage ? "border-width:2px;border-color:var(--secondary);" : "";
    return `
      <div class="wf-step ${cls}" style="${activeBorder}" onclick="jumpToStage('${st.stage_key}')">
        <div>${st.stage_order}. ${escapeHtml(st.stage_name)}</div>
        <div style="font-size:11.5px;opacity:0.85;">${escapeHtml(st.status)}</div>
      </div>
    `;
  }).join("");
}

function jumpToStage(stageKey) {
  if (!_wfState) {
    if (stageKey === "event_input") showStage1Form();
    return;
  }
  if (stageKey === "payment" || stageKey === "completed") {
    const propStage = (_wfState.stages || []).find((s) => s.stage_key === "proposal");
    if (propStage && (propStage.status === "Approved" || propStage.status === "Completed")) {
      window.location.href = `/payment?event_id=${_wfState.event.id}`;
    } else {
      showToast("Complete and approve Final Proposal (Stage 6) before proceeding to Payment.", "warning");
    }
    return;
  }
  _viewingStage = stageKey;
  renderWorkflowTracker();
  renderActiveStagePanel();
}

function showStage1Form(prefill = false) {
  document.getElementById("stage1InputSection").classList.remove("d-none");
  document.getElementById("workflowStageHost").classList.add("d-none");
  if (prefill && _wfState && _wfState.event) {
    const ev = _wfState.event;
    const req = ev.requirements || {};
    document.getElementById("title").value = ev.title || "";
    document.getElementById("eventType").value = ev.event_type || "College Fest";
    document.getElementById("description").value = ev.description || "";
    document.getElementById("eventDate").value = ev.event_date || "";
    populate12HourPicker("eventTimeHour", "eventTimeMinute", "eventTimePeriod", "eventTime", ev.event_time || "09:30 AM");
    document.getElementById("durationHours").value = ev.duration_hours || 6;
    document.getElementById("location").value = ev.location || "";
    document.getElementById("preferredCity").value = req.preferred_city || "";
    document.getElementById("attendees").value = ev.attendees || 250;
    document.getElementById("targetAudience").value = req.target_audience || "";
    document.getElementById("budget").value = ev.budget || 350000;
    document.getElementById("currency").value = ev.currency || "INR";
    document.getElementById("venuePref").value = req.venue_preferences || "";
    document.getElementById("foodReq").value = req.food_requirements || "";
    document.getElementById("decorReq").value = req.decoration_requirements || "";
    document.getElementById("avReq").value = req.av_requirements || "";
    document.getElementById("staffReq").value = req.staff_requirements || "";
    document.getElementById("transportReq").value = req.transportation_requirements || "";
    document.getElementById("specialInstr").value = req.special_instructions || "";
    document.getElementById("additionalReq").value = req.additional_requirements || "";
  }
}

async function loadExistingWorkflow(eventId) {
  if (!eventId) return;
  const data = await apiFetch(`/api/workflow/${eventId}`);
  _wfState = data.workflow;
  setActiveEventId(eventId);
  _viewingStage = _wfState.active_stage === "event_input" ? "coordinator" : _wfState.active_stage;
  if (_viewingStage === "payment" || _viewingStage === "completed") {
    _viewingStage = "proposal";
  }
  renderWorkflowTracker();
  renderActiveStagePanel();
}

function renderActiveStagePanel() {
  const inputSec = document.getElementById("stage1InputSection");
  const host = document.getElementById("workflowStageHost");

  if (_viewingStage === "event_input" || !_wfState) {
    showStage1Form(Boolean(_wfState));
    return;
  }

  inputSec.classList.add("d-none");
  host.classList.remove("d-none");

  const st = (_wfState.stages || []).find((s) => s.stage_key === _viewingStage) || {};
  const ev = _wfState.event || {};
  const cur = ev.currency || "INR";

  if (st.status === "Failed") {
    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5" style="border-color:rgba(239,68,68,0.55);">
        <span class="status-pill status-Failed mb-3">Stage Failed</span>
        <h4 class="fw-bold mb-2">${escapeHtml(st.stage_name)} Execution Error</h4>
        <p class="text-danger mb-4">${escapeHtml(st.error_message || "AI agent execution encountered an error.")}</p>
        <button class="btn-ai-primary" onclick="regenerateStage('${st.stage_key}')">Retry Stage</button>
      </div>
    `;
    return;
  }

  if (st.status === "Not Started") {
    host.innerHTML = `
      <div class="glass-card p-5 text-center">
        <h4 class="fw-bold mb-2">${escapeHtml(st.stage_name)} — Not Started Yet</h4>
        <p class="text-muted-custom mb-4">Approve the preceding stage to automatically trigger this AI agent, or start it manually below.</p>
        <button class="btn-ai-primary" onclick="regenerateStage('${st.stage_key}')">Run ${escapeHtml(st.stage_name)} Agent</button>
      </div>
    `;
    return;
  }

  if (_viewingStage === "coordinator") {
    const out = st.output_json || {};
    const estReq = out.estimated_requirements || {};
    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-2 d-inline-block">Stage 2 • Event ID #${ev.id} • v${_wfState.current_version}</span>
            <h4 class="fw-bold mb-0">AI Event Coordinator Overview</h4>
            <div class="small text-muted-custom">${ev.event_date} • Start: ${escapeHtml(formatTime12h(ev.event_time))} • Duration: ${ev.duration_hours} hrs</div>
          </div>
          <span class="status-pill status-${st.status}">${escapeHtml(st.status)}</span>
        </div>

        <div class="p-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h5 class="fw-bold text-cyan mb-2">Event Summary</h5>
          <p class="mb-0">${escapeHtml(out.event_summary || ev.description)}</p>
        </div>

        <div class="dashboard-bottom-grid mb-4">
          <div class="p-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold text-purple mb-2">Event Objectives</h5>
            <ul class="ps-3 mb-0 d-flex flex-column gap-2">
              ${(out.event_objectives || []).map((o) => `<li>${escapeHtml(o)}</li>`).join("")}
            </ul>
          </div>
          <div class="p-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold text-cyan mb-2">Estimated Requirements</h5>
            <div><strong>Capacity Needed:</strong> ${escapeHtml(estReq.venue_capacity_needed || ev.attendees)}</div>
            <div><strong>Estimated Staff:</strong> ${escapeHtml(estReq.estimated_staff_count || 6)}</div>
            <div><strong>Venue Preference:</strong> ${escapeHtml(estReq.venue_preference || "Main Hall")}</div>
            <div><strong>Catering Scope:</strong> ${escapeHtml(estReq.catering_note || "Standard Buffet")}</div>
          </div>
        </div>

        <div class="p-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h5 class="fw-bold mb-2">Planning Strategy &amp; Next Steps</h5>
          <p class="text-muted-custom mb-2">${escapeHtml(out.planning_strategy || "")}</p>
          <ul class="ps-3 mb-0 small text-cyan">
            ${(out.recommended_next_steps || []).map((n) => `<li>${escapeHtml(n)}</li>`).join("")}
          </ul>
        </div>

        <div class="d-flex flex-wrap gap-3">
          <button class="btn-ai-primary" onclick="approveStage('coordinator')">Approve &amp; Continue →</button>
          <button class="btn-ai-outline" onclick="showStage1Form(true)">Edit Requirements</button>
          <button class="btn-ai-outline" onclick="regenerateStage('coordinator')">Regenerate Plan</button>
          <button class="btn btn-outline-danger rounded-3 px-3" onclick="rejectStage('coordinator')">Reject</button>
        </div>
      </div>
    `;
  } else if (_viewingStage === "venue") {
    const venues = _wfState.venues || [];
    const sel = _wfState.selected_venue;
    const compareList = venues.filter((v) => _compareVenueIds.has(v.id));

    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-2 d-inline-block">Stage 3 • Event ID #${ev.id}</span>
            <h4 class="fw-bold mb-0">AI Venue Selection Agent</h4>
          </div>
          <span class="status-pill status-${st.status}">${escapeHtml(st.status)}</span>
        </div>

        <div class="p-3 rounded-3 mb-4 d-flex justify-content-between align-items-center flex-wrap gap-2" style="background:rgba(0,194,255,0.1);border:1px solid var(--border-glow);">
          <div>
            <strong>Selected Venue in Summary:</strong>
            ${sel ? `${escapeHtml(sel.name)} (${escapeHtml(sel.location)} • Capacity ${sel.capacity} • Est. ${formatMoney(sel.estimated_price, sel.currency)})` : "None selected yet — choose a venue below."}
          </div>
          <button class="btn-ai-outline btn-sm" onclick="regenerateStage('venue', true)">Request Alternative Venues</button>
        </div>

        <div class="cards-grid-2 mb-4">
          ${venues.map((v) => `
            <div class="glass-card p-4 d-flex flex-column" style="border-color:${v.selected ? "var(--secondary)" : (v.status === "Rejected" ? "rgba(239,68,68,0.45)" : "var(--border-glass)")};">
              <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                <h5 class="fw-bold mb-0">${escapeHtml(v.name)}</h5>
                <span class="${v.selected ? "status-pill status-Completed" : (v.status === "Rejected" ? "status-pill status-Failed" : "badge-demo")}">${v.selected ? "Selected" : escapeHtml(v.status)}</span>
              </div>
              <div class="text-muted-custom mb-2">${escapeHtml(v.location)} • Capacity: <strong>${v.capacity}</strong></div>
              <div class="fs-5 fw-bold text-cyan mb-2">Est. Price: ${formatMoney(v.estimated_price, v.currency)}</div>
              <div class="small ${String(v.availability_status || "").includes("Over-Budget") ? "text-danger fw-semibold" : "text-muted-custom"} mb-2"><strong>Availability:</strong> ${escapeHtml(v.availability_status)}</div>
              <div class="small mb-2"><strong>Facilities:</strong> ${(v.facilities || []).map((f) => `<span class="badge-ai me-1 mb-1 d-inline-block">${escapeHtml(f)}</span>`).join("")}</div>
              <p class="small text-muted-custom flex-grow-1 mb-3">${escapeHtml(v.recommendation_reason)}</p>
              <div class="d-flex flex-wrap gap-2">
                <button class="btn ${v.selected ? "btn-ai-primary" : "btn-ai-outline"} btn-sm flex-grow-1" onclick="selectVenue(${v.id})">${v.selected ? "✓ Selected" : "Select Venue"}</button>
                <button class="btn-ai-outline btn-sm" onclick="toggleCompareVenue(${v.id})">${_compareVenueIds.has(v.id) ? "Comparing ✓" : "Compare"}</button>
                <button class="btn btn-sm btn-outline-danger rounded-3" onclick="rejectVenue(${v.id})">Reject</button>
              </div>
            </div>
          `).join("")}
        </div>

        ${compareList.length >= 2 ? `
          <div class="p-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold text-cyan mb-3">Side-by-Side Venue Comparison</h5>
            <div class="table-responsive">
              <table class="table-dark-glass">
                <thead><tr><th>Venue</th><th>Capacity</th><th>Est. Price</th><th>Facilities</th><th>Availability</th></tr></thead>
                <tbody>
                  ${compareList.map((cv) => `
                    <tr>
                      <td class="fw-bold">${escapeHtml(cv.name)}</td>
                      <td>${cv.capacity}</td>
                      <td class="text-cyan">${formatMoney(cv.estimated_price, cv.currency)}</td>
                      <td>${(cv.facilities || []).join(", ")}</td>
                      <td>${escapeHtml(cv.availability_status)}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
        ` : ""}

        <div class="d-flex flex-wrap gap-3">
          <button class="btn-ai-primary" onclick="approveStage('venue')">APPROVE VENUE &amp; CONTINUE →</button>
          <button class="btn-ai-outline" onclick="regenerateStage('venue')">Regenerate Venues</button>
          <button class="btn-ai-outline" onclick="jumpToStage('coordinator')">← Back to Overview</button>
        </div>
      </div>
    `;
  } else if (_viewingStage === "budget") {
    const b = _wfState.budget || {};
    const res = _wfState.resources || {};
    const cats = b.categories || [];
    const usagePct = b.utilization_percent || 0;
    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-2 d-inline-block">Stage 4 • Event ID #${ev.id}</span>
            <h4 class="fw-bold mb-0">AI Budget &amp; Resource Management Agent</h4>
          </div>
          <span class="status-pill status-${st.status}">${escapeHtml(st.status)}</span>
        </div>

        ${b.is_over_budget ? `
          <div class="alert alert-danger mb-4">
            <strong>Budget Overrun Warning:</strong> ${escapeHtml(b.notes)}
          </div>
        ` : `<div class="alert alert-success mb-4" style="background:rgba(34,197,94,0.14);border-color:rgba(34,197,94,0.38);color:#bbf7d0;">${escapeHtml(b.notes || "Budget within allocated limit.")}</div>`}

        <div class="p-3 rounded-3 mb-4 d-flex justify-content-between align-items-center flex-wrap gap-2" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <div>
            <strong>Adjust Custom Budget (₹100 – ₹1,00,00,000):</strong>
            <span class="small text-muted-custom d-block">Changing your budget automatically recalculates all AI agents.</span>
          </div>
          <div class="d-flex align-items-center gap-2 flex-wrap">
            <input type="number" id="revisedBudgetInput" class="form-control form-control-sm fw-bold" min="100" max="10000000" step="1" style="max-width:190px;" value="${Math.round(b.available_budget || ev.budget)}" />
            <button class="btn-ai-primary btn-sm" onclick="approveRevisedBudget()">Update Budget &amp; Recalculate</button>
          </div>
        </div>

        <div class="kpi-grid mb-4">
          <div class="glass-card kpi-card"><div class="text-muted-custom">Total Budget</div><div class="kpi-value text-cyan">${formatMoney(b.available_budget, cur)}</div></div>
          <div class="glass-card kpi-card"><div class="text-muted-custom">Total Estimated Cost</div><div class="kpi-value">${formatMoney(b.total_estimated_cost, cur)}</div></div>
          <div class="glass-card kpi-card"><div class="text-muted-custom">Remaining Budget</div><div class="kpi-value" style="color:${b.is_over_budget ? "#DC2626" : "#16A34A"};">${formatMoney(b.remaining_budget, cur)}</div></div>
          <div class="glass-card kpi-card"><div class="text-muted-custom">Budget Usage</div><div class="kpi-value text-purple">${usagePct}%</div></div>
        </div>

        <div class="dashboard-bottom-grid mb-4">
          <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold mb-3">Budget Breakdown Table</h5>
            <div class="table-responsive">
              <table class="table-dark-glass">
                <thead><tr><th>Category</th><th>Estimated Cost</th><th>% of Est.</th><th>Allocated</th></tr></thead>
                <tbody>
                  ${cats.map((c) => `
                    <tr>
                      <td class="fw-semibold">${escapeHtml(c.name)}</td>
                      <td class="text-cyan fw-bold">${formatMoney(c.estimated_cost, cur)}</td>
                      <td>${c.percentage}%</td>
                      <td>${formatMoney(c.allocated_budget || c.estimated_cost, cur)}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </div>
          <div class="p-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold mb-3">Budget Distribution &amp; Cost Savings</h5>
            <div class="chart-container-md mb-3"><canvas id="wfBudgetChart"></canvas></div>
            <ul class="small ps-3 mb-0">
              ${([...(b.savings_opportunities || []), ...(b.optimization_suggestions || [])]).map((t) => `<li>${escapeHtml(t)}</li>`).join("")}
            </ul>
          </div>
        </div>

        <div class="p-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h5 class="fw-bold mb-2">Resource Allocation (${(res.items || []).length} Line Items)</h5>
          <div class="text-muted-custom mb-3">${escapeHtml(res.summary || "")}</div>
          <div class="table-responsive">
            <table class="table-dark-glass">
              <thead><tr><th>Category</th><th>Resource</th><th>Quantity</th><th>Purpose</th></tr></thead>
              <tbody>
                ${(res.items || []).slice(0, 8).map((it) => `
                  <tr><td><span class="badge-ai">${escapeHtml(it.category)}</span></td><td>${escapeHtml(it.resource_name)}</td><td class="text-cyan fw-bold">${it.quantity} ${escapeHtml(it.unit)}</td><td class="small text-muted-custom">${escapeHtml(it.purpose)}</td></tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>

        <div class="d-flex flex-wrap gap-3">
          <button class="btn-ai-primary" onclick="approveStage('budget')">APPROVE BUDGET &amp; CONTINUE →</button>
          <button class="btn-ai-outline" onclick="regenerateStage('budget')">Recalculate Budget</button>
        </div>
      </div>
    `;

    if (_wfChart) _wfChart.destroy();
    _wfChart = new Chart(document.getElementById("wfBudgetChart"), {
      type: "bar",
      data: {
        labels: cats.map((c) => c.name),
        datasets: [{ label: `Cost (${cur})`, data: cats.map((c) => c.estimated_cost), backgroundColor: "#2563EB", borderRadius: 6 }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { labels: { color: "#142D4E" } } },
        scales: { x: { ticks: { color: "#475569" } }, y: { ticks: { color: "#475569" } } },
      },
    });
  } else if (_viewingStage === "schedule") {
    const sched = _wfState.schedule || {};
    const tasks = sched.items || [];
    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-2 d-inline-block">Stage 5 • Event ID #${ev.id}</span>
            <h4 class="fw-bold mb-0">AI Event Schedule Agent</h4>
          </div>
          <span class="status-pill status-${st.status}">${escapeHtml(st.status)}</span>
        </div>

        <h5 class="fw-bold text-cyan mb-3">Event Schedule (Editable)</h5>
        <div class="d-flex flex-column gap-2 mb-4">
          ${tasks.map((t, idx) => `
            <div class="p-3 rounded-3 row g-2 align-items-center" style="background:#F4F8FE;border:1px solid var(--border-glass);">
              <div class="col-md-2"><input type="text" class="form-control form-control-sm sched-time" data-idx="${idx}" value="${escapeHtml(t.start_time)}-${escapeHtml(t.end_time)}" /></div>
              <div class="col-md-3"><input type="text" class="form-control form-control-sm sched-title" data-idx="${idx}" value="${escapeHtml(t.title)}" /></div>
              <div class="col-md-5"><input type="text" class="form-control form-control-sm sched-desc" data-idx="${idx}" value="${escapeHtml(t.description)}" /></div>
              <div class="col-md-2"><input type="text" class="form-control form-control-sm sched-owner" data-idx="${idx}" value="${escapeHtml(t.owner)}" /></div>
            </div>
          `).join("")}
        </div>

        <div class="d-flex flex-wrap gap-3">
          <button class="btn-ai-primary" onclick="approveStage('schedule')">APPROVE SCHEDULE &amp; CONTINUE →</button>
          <button class="btn-ai-outline" onclick="saveScheduleEdits()">Save Schedule Edits</button>
          <button class="btn-ai-outline" onclick="regenerateStage('schedule')">Regenerate</button>
        </div>
      </div>
    `;
  } else if (_viewingStage === "proposal") {
    const p = _wfState.proposal || {};
    const b = _wfState.budget || {};
    const selVenue = _wfState.selected_venue || (p.full_plan && p.full_plan.selected_venue) || {};
    const staffResp = (p.full_plan && p.full_plan.staff_responsibilities) || [];
    host.innerHTML = `
      <div class="glass-card p-4 p-lg-5">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-2 d-inline-block">Stage 6 • Event ID #${ev.id} • Final Proposal</span>
            <h4 class="fw-bold mb-0">${escapeHtml(p.title || ev.title)}</h4>
          </div>
          <span class="status-pill status-${st.status}">${escapeHtml(st.status)}</span>
        </div>

        <div class="p-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h5 class="fw-bold text-cyan mb-2">1. Event Overview &amp; Requirements</h5>
          <p class="mb-2">${escapeHtml(p.overview || ev.description)}</p>
          <div class="small text-muted-custom">${escapeHtml(p.requirements_summary || "")}</div>
        </div>

        <div class="dashboard-bottom-grid mb-4">
          <div class="p-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold text-cyan mb-2">2. Selected Venue &amp; Final Estimated Cost</h5>
            <div class="mb-2"><strong>Venue:</strong> ${escapeHtml(selVenue.name || ev.location)} (${escapeHtml(selVenue.location || "")})</div>
            <div class="fs-4 fw-bold text-cyan mb-2">Final Estimated Cost: ${formatMoney(b.total_estimated_cost || ev.budget, cur)}</div>
            <div class="small text-muted-custom">Available Budget: ${formatMoney(b.available_budget || ev.budget, cur)}</div>
          </div>
          <div class="p-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
            <h5 class="fw-bold text-purple mb-2">3. Staff Responsibilities</h5>
            <ul class="small ps-3 mb-0">
              ${staffResp.map((sr) => `<li><strong>${escapeHtml(sr.role)} (${sr.quantity}):</strong> ${escapeHtml(sr.responsibility)}</li>`).join("") || "<li>Full coordination crew assigned across registration, stage, AV, and security.</li>"}
            </ul>
          </div>
        </div>

        <div class="d-flex flex-wrap gap-3">
          <button class="btn-ai-primary" onclick="approveStage('proposal')">Proceed to Payment →</button>
          <a href="/proposals?event_id=${ev.id}" class="btn-ai-outline">View Complete Proposal</a>
          <button class="btn-ai-outline" onclick="downloadFinalProposalPdf()">Download PDF</button>
          <button class="btn-ai-outline" onclick="jumpToStage('venue')">Edit Approved Details</button>
        </div>
      </div>
    `;
  }
}

async function approveStage(stageKey) {
  try {
    const res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/${stageKey}/approve`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    _wfState = res.workflow;
    if (res.redirect_url) {
      if (window.Robot3D) window.Robot3D.triggerGesture("celebrate", "Proposal approved! Opening Payment Page...");
      showToast("Final Proposal approved! Redirecting to Payment Page...", "success");
      window.location.href = res.redirect_url;
      return;
    }
    _viewingStage = _wfState.active_stage;
    renderWorkflowTracker();
    renderActiveStagePanel();
    if (window.Robot3D) window.Robot3D.triggerGesture("wave", `Stage approved! Advancing to ${_wfState.active_stage} stage.`);
    showToast(`Stage approved! Next AI stage ready.`, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function rejectStage(stageKey) {
  const reason = prompt("Enter revision reason for this stage:") || "Needs adjustment";
  const res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/${stageKey}/reject`, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
  _wfState = res.workflow;
  renderWorkflowTracker();
  renderActiveStagePanel();
  showToast("Stage marked as Needs Revision.", "warning");
}

async function regenerateStage(stageKey, alternatives = false) {
  try {
    showToast(`Running ${stageKey} AI agent...`, "info");
    const res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/${stageKey}/regenerate`, {
      method: "POST",
      body: JSON.stringify({ alternatives }),
    });
    _wfState = res.workflow;
    _viewingStage = stageKey;
    renderWorkflowTracker();
    renderActiveStagePanel();
    showToast("Stage updated!", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function selectVenue(venueId) {
  const res = await apiFetch(`/api/workflow/${_wfState.event.id}/venues/${venueId}/select`, { method: "PUT" });
  _wfState = res.workflow;
  renderActiveStagePanel();
}

async function rejectVenue(venueId) {
  const res = await apiFetch(`/api/workflow/${_wfState.event.id}/venues/${venueId}/reject`, { method: "PUT" });
  _wfState = res.workflow;
  renderActiveStagePanel();
}

function toggleCompareVenue(venueId) {
  if (_compareVenueIds.has(venueId)) _compareVenueIds.delete(venueId);
  else _compareVenueIds.add(venueId);
  renderActiveStagePanel();
}

async function approveRevisedBudget() {
  const revised = Number(document.getElementById("revisedBudgetInput").value);
  if (!Number.isFinite(revised) || revised < 100 || revised > 10000000) {
    showToast("Budget must be between ₹100 and ₹1,00,00,000 (1 Crore).", "error");
    return;
  }
  const res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/budget/edit`, {
    method: "PUT",
    body: JSON.stringify({ revised_budget: revised, change_reason: "Updated custom budget" }),
  });
  _wfState = res.workflow;
  renderWorkflowTracker();
  renderActiveStagePanel();
  showToast("Budget and all AI agents updated!", "success");
}

async function saveScheduleEdits() {
  const existing = (_wfState.schedule && _wfState.schedule.items) || [];
  const updated = existing.map((item, idx) => {
    const timeVal = document.querySelector(`.sched-time[data-idx="${idx}"]`)?.value || `${item.start_time}-${item.end_time}`;
    const parts = timeVal.split("-").map((s) => s.trim());
    return {
      ...item,
      start_time: parts[0] || item.start_time,
      end_time: parts[1] || item.end_time,
      title: document.querySelector(`.sched-title[data-idx="${idx}"]`)?.value || item.title,
      description: document.querySelector(`.sched-desc[data-idx="${idx}"]`)?.value || item.description,
      owner: document.querySelector(`.sched-owner[data-idx="${idx}"]`)?.value || item.owner,
    };
  });
  const res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/schedule/edit`, {
    method: "PUT",
    body: JSON.stringify({ schedule_items: updated, change_reason: "Edited schedule timeline" }),
  });
  _wfState = res.workflow;
  renderWorkflowTracker();
  renderActiveStagePanel();
  showToast("Schedule edits saved!", "success");
}

async function downloadFinalProposalPdf() {
  const res = await apiFetch(`/api/reports/generate/${_wfState.event.id}`, {
    method: "POST",
    body: JSON.stringify({ report_type: "complete" }),
  });
  window.location.href = res.report.download_url;
}

async function initWorkflowWorkspace() {
  await initAppShell("create-event");

  const d = new Date();
  d.setDate(d.getDate() + 14);
  document.getElementById("eventDate").value = d.toISOString().split("T")[0];
  populate12HourPicker("eventTimeHour", "eventTimeMinute", "eventTimePeriod", "eventTime", "09:30 AM");

  const qEventId = getQueryEventId();
  if (qEventId) {
    await loadExistingWorkflow(qEventId);
  } else {
    renderWorkflowTracker();
  }

  document.getElementById("planMyEventForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errBox = document.getElementById("formErrorBox");
    const btn = document.getElementById("planMyEventBtn");
    errBox.classList.add("d-none");

    const payload = {
      title: document.getElementById("title").value.trim(),
      event_type: document.getElementById("eventType").value,
      description: document.getElementById("description").value.trim(),
      event_date: document.getElementById("eventDate").value,
      event_time: formatTime12h(document.getElementById("eventTime").value || "09:30 AM"),
      duration_hours: Number(document.getElementById("durationHours").value),
      location: document.getElementById("location").value.trim(),
      preferred_city: document.getElementById("preferredCity").value.trim(),
      attendees: Number(document.getElementById("attendees").value),
      target_audience: document.getElementById("targetAudience").value.trim(),
      budget: Number(document.getElementById("budget").value),
      currency: document.getElementById("currency").value,
      venue_preferences: document.getElementById("venuePref").value.trim(),
      food_requirements: document.getElementById("foodReq").value.trim(),
      decoration_requirements: document.getElementById("decorReq").value.trim(),
      av_requirements: document.getElementById("avReq").value.trim(),
      staff_requirements: document.getElementById("staffReq").value.trim(),
      transportation_requirements: document.getElementById("transportReq").value.trim(),
      special_instructions: document.getElementById("specialInstr").value.trim(),
      additional_requirements: document.getElementById("additionalReq").value.trim(),
    };

    if (!payload.title || !payload.description || !payload.event_date || !payload.location) {
      errBox.textContent = "Please fill in Event Name, Description, Date, and Location.";
      errBox.classList.remove("d-none");
      return;
    }

    btn.disabled = true;
    btn.innerHTML = `<span class="spinner-border spinner-border-sm"></span> Starting AI Coordinator Workflow...`;
    try {
      let res;
      if (_wfState && _wfState.event && _wfState.event.id) {
        res = await apiFetch(`/api/workflow/${_wfState.event.id}/stage/event_input/edit`, {
          method: "PUT",
          body: JSON.stringify({ ...payload, change_reason: "Edited Stage 1 event requirements" }),
        });
      } else {
        res = await apiFetch("/api/workflow/start", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      }
      _wfState = res.workflow;
      setActiveEventId(_wfState.event.id);
      history.replaceState(null, "", `/create-event?event_id=${_wfState.event.id}`);
      _viewingStage = "coordinator";
      renderWorkflowTracker();
      renderActiveStagePanel();
      showToast("Event saved & AI Coordinator generated your planning overview!", "success");
    } catch (err) {
      errBox.textContent = err.message;
      errBox.classList.remove("d-none");
    } finally {
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="sparkles" style="width:18px;"></i> PLAN MY EVENT`;
      lucide.createIcons();
    }
  });
}
