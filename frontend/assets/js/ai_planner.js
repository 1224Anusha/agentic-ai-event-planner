/**
 * Natural-Language AI Event Planner Controller
 * Powers Dashboard NLP Extraction + Missing-Info Detection + Customizable 5-Service AI Workspace.
 */

const PLANNER_CATEGORIES = [
  { name: "Birthday Party", icon: "cake", tagline: "Themes, cake, decor & DJ" },
  { name: "Wedding", icon: "heart", tagline: "Banquets, mandap & cinema crew" },
  { name: "Engagement", icon: "sparkles", tagline: "Ring stage, lounge & photos" },
  { name: "Corporate Event", icon: "briefcase", tagline: "Summits, AV & catering" },
  { name: "College Fest", icon: "graduation-cap", tagline: "Campus arenas & concerts" },
  { name: "Anniversary", icon: "award", tagline: "Dining, live band & memories" },
  { name: "Private Party", icon: "music", tagline: "Terrace, buffet & DJ night" },
  { name: "Other Events", icon: "layers", tagline: "Custom tailored planning" },
];

const WORKFLOW_SERVICE_DEFS = [
  { key: "venue", label: "Venue", kind: "core" },
  { key: "food", label: "Food & Catering", kind: "core" },
  { key: "decoration", label: "Tent House & Decoration", kind: "core" },
  { key: "music", label: "Music & Entertainment", kind: "core" },
  { key: "photography", label: "Photography & Video", kind: "core" },
  { key: "return_gifts", label: "Gifts / Return Favors", kind: "addon" },
];

let _nlpDraft = {
  prompt: "",
  preferredCategory: "",
  extracted: {},
  missing: [],
  aiMeta: {},
};

let _workspaceData = null;
let _activeTab = "all";
let _showStepperServiceDrawer = false;
let _activeRestaurantDetailsId = null;
let _activeMusicDetailsId = null;
let _activePhotoDetailsId = null;
let _aiBudgetBarChart = null;
let _aiBudgetPieChart = null;

function renderCategorySelectionGrid(containerId, onSelect) {
  const el = document.getElementById(containerId);
  if (!el) return;

  el.innerHTML = PLANNER_CATEGORIES.map((c) => {
    const isSel = _nlpDraft.preferredCategory === c.name;
    return `
      <button type="button" class="text-start p-3 rounded-3 glass-card glass-card-hover border ${isSel ? "border-info" : ""}" data-cat-pick="${escapeHtml(c.name)}" style="background:${isSel ? "rgba(0,212,255,0.16)" : "rgba(6,17,48,0.72)"};border-color:${isSel ? "#00d4ff" : "var(--border-glass)"} !important;cursor:pointer;">
        <div class="d-flex align-items-center gap-3">
          <span class="d-inline-flex align-items-center justify-content-center rounded-3 flex-shrink-0" style="width:40px;height:40px;background:rgba(0,212,255,0.14);border:1px solid rgba(0,212,255,0.34);color:#00d4ff;">
            <i data-lucide="${c.icon || "calendar"}" style="width:18px;height:18px;"></i>
          </span>
          <div class="overflow-hidden">
            <div class="fw-bold text-white text-truncate" style="font-size:14.5px;">${escapeHtml(c.name)}</div>
            <div class="text-muted-custom text-truncate" style="font-size:12px;">${escapeHtml(c.tagline)}</div>
          </div>
        </div>
      </button>
    `;
  }).join("");
  if (window.lucide) window.lucide.createIcons();

  el.querySelectorAll("[data-cat-pick]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const val = btn.getAttribute("data-cat-pick");
      _nlpDraft.preferredCategory = _nlpDraft.preferredCategory === val ? "" : val;
      renderCategorySelectionGrid(containerId, onSelect);
      if (onSelect) onSelect(_nlpDraft.preferredCategory);
    });
  });
}

function renderExtractedAndMissingPanel(hostId) {
  const host = document.getElementById(hostId);
  if (!host) return;

  const ex = _nlpDraft.extracted || {};
  const missing = _nlpDraft.missing || [];
  const meta = _nlpDraft.aiMeta || {};

  host.classList.remove("d-none");

  const modeLabel = meta.ai_mode === "ai"
    ? `Live Generative AI (${meta.ai_provider || "LLM"})`
    : "Deterministic NLP Parser (Fallback Mode)";

  const extractedChips = `
    <div class="d-flex flex-wrap gap-2 mb-3">
      <span class="badge-cyan">Mode: ${escapeHtml(modeLabel)}</span>
      ${ex.event_type ? `<span class="badge-ai">Type: ${escapeHtml(ex.event_type)}</span>` : ""}
      ${ex.location ? `<span class="badge-ai">Location: ${escapeHtml(ex.location)}</span>` : ""}
      ${ex.event_date ? `<span class="badge-ai">Date: ${escapeHtml(ex.event_date)}</span>` : ""}
      ${ex.attendees ? `<span class="badge-ai">Guests: ${escapeHtml(ex.attendees)}</span>` : ""}
      ${ex.budget ? `<span class="badge-ai">Budget: ${formatMoney(ex.budget, ex.currency || "INR")}</span>` : ""}
    </div>
  `;

  if (missing.length > 0) {
    host.innerHTML = `
      <div class="p-4 rounded-4 mt-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.42);">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
          <h5 class="fw-bold mb-0 text-cyan">AI Detected Missing Information (${missing.length})</h5>
          <span class="small text-muted-custom">Already captured fields are preserved automatically</span>
        </div>
        ${extractedChips}
        <p class="small text-muted-custom mb-3">Please answer only these remaining details to build your customized event plan:</p>
        <form id="missingInfoForm" class="row g-3">
          ${missing.map((m) => `
            <div class="col-md-6">
              <label class="form-label" for="miss_${m.field}">${escapeHtml(m.question)}</label>
              ${m.input_type === "select"
                ? `<select id="miss_${m.field}" class="form-select" required>
                    <option value="">Choose category...</option>
                    ${(m.options || []).map((opt) => `<option value="${escapeHtml(opt)}">${escapeHtml(opt)}</option>`).join("")}
                   </select>`
                : `<input type="${m.input_type || "text"}" id="miss_${m.field}" class="form-control" ${m.min !== undefined ? `min="${m.min}"` : ""} ${m.max !== undefined ? `max="${m.max}"` : ""} placeholder="${escapeHtml(m.placeholder || "")}" required />`
              }
            </div>
          `).join("")}
          <div class="col-12 d-flex flex-wrap gap-2 mt-2">
            <button type="submit" id="submitMissingInfoBtn" class="btn-ai-primary">
              Update &amp; Review Event Summary →
            </button>
          </div>
        </form>
      </div>
    `;

    document.getElementById("missingInfoForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const updatedFields = { ...ex };
      for (const m of missing) {
        const val = document.getElementById(`miss_${m.field}`)?.value;
        if (!val) {
          showToast(`Please provide: ${m.label}`, "warning");
          return;
        }
        updatedFields[m.field] = m.input_type === "number" ? Number(val) : val.trim();
      }
      await runAnalyzeStep(_nlpDraft.prompt, updatedFields.event_type || _nlpDraft.preferredCategory, updatedFields, hostId);
    });
    return;
  }

  // All required fields present -> Show Confirm / Edit Final Summary before Launching Workflow
  host.innerHTML = `
    <div class="p-4 rounded-4 mt-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.52);">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
        <div>
          <span class="status-pill status-Completed mb-1">All Requirements Understood</span>
          <h5 class="fw-bold mb-0">Confirm AI Event Summary</h5>
        </div>
        <span class="badge-cyan">${escapeHtml(modeLabel)}</span>
      </div>
      <div class="row g-3 mt-1 mb-3">
        <div class="col-md-4"><label class="form-label">Event Title</label><input id="sumTitle" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.title || "")}" /></div>
        <div class="col-md-4"><label class="form-label">Category</label>
          <select id="sumType" class="form-select form-select-sm">
            ${PLANNER_CATEGORIES.map((c) => `<option value="${escapeHtml(c.name)}" ${c.name === ex.event_type ? "selected" : ""}>${escapeHtml(c.name)}</option>`).join("")}
          </select>
        </div>
        <div class="col-md-4"><label class="form-label">Location / City</label><input id="sumLocation" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.location || "")}" /></div>
        <div class="col-md-3"><label class="form-label">Event Date</label><input id="sumDate" type="date" class="form-control form-control-sm" value="${escapeHtml(ex.event_date || "")}" /></div>
        <div class="col-md-3"><label class="form-label">Start Time (12h)</label><input id="sumTime" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.event_time || "06:30 PM")}" /></div>
        <div class="col-md-3"><label class="form-label">Guests</label><input id="sumAttendees" type="number" min="1" class="form-control form-control-sm" value="${escapeHtml(ex.attendees || 100)}" /></div>
        <div class="col-md-3"><label class="form-label">Budget (₹)</label><input id="sumBudget" type="number" min="100" max="10000000" class="form-control form-control-sm" value="${escapeHtml(ex.budget || 100000)}" /></div>
        <div class="col-md-6"><label class="form-label">Detected Food Preference</label><input id="sumFood" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.food_preference || "Both Veg & Non-Veg")}" /></div>
        <div class="col-md-6"><label class="form-label">Detected Decor Theme</label><input id="sumTheme" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.decoration_theme || "Modern Royal Blue & Floral Glow")}" /></div>
      </div>
      <div class="d-flex flex-wrap gap-3 align-items-center">
        <button type="button" id="confirmGenerateWorkflowBtn" class="btn-ai-primary">
          <i data-lucide="sparkles" style="width:18px;"></i> Confirm &amp; Open Customizable AI Workflow →
        </button>
        <button type="button" id="resetNlpDraftBtn" class="btn-ai-outline btn-sm">Start Over</button>
      </div>
    </div>
  `;
  if (window.lucide) window.lucide.createIcons();

  document.getElementById("resetNlpDraftBtn").addEventListener("click", () => {
    host.classList.add("d-none");
    host.innerHTML = "";
  });

  document.getElementById("confirmGenerateWorkflowBtn").addEventListener("click", async () => {
    const btn = document.getElementById("confirmGenerateWorkflowBtn");
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner-border spinner-border-sm"></span> Generating 5-Service AI Plan...`;
    try {
      const confirmedSummary = {
        ...ex,
        title: document.getElementById("sumTitle").value.trim(),
        event_type: document.getElementById("sumType").value,
        location: document.getElementById("sumLocation").value.trim(),
        event_date: document.getElementById("sumDate").value,
        event_time: document.getElementById("sumTime").value.trim(),
        attendees: Number(document.getElementById("sumAttendees").value),
        budget: Number(document.getElementById("sumBudget").value),
        food_preference: document.getElementById("sumFood").value.trim(),
        decoration_theme: document.getElementById("sumTheme").value.trim(),
      };
      const res = await apiFetch("/api/ai-planner/confirm", {
        method: "POST",
        body: JSON.stringify({
          summary: confirmedSummary,
          source_prompt: _nlpDraft.prompt,
          ai_meta: _nlpDraft.aiMeta,
        }),
      });
      setActiveEventId(res.event.id);
      if (window.Robot3D) window.Robot3D.triggerGesture("celebrate", "Custom 5-service AI workflow ready!");
      window.location.href = res.redirect_url || `/ai-planner?event_id=${res.event.id}`;
    } catch (err) {
      showToast(err.message, "error");
      btn.disabled = false;
      btn.innerHTML = `<i data-lucide="sparkles" style="width:18px;"></i> Confirm &amp; Open Customizable AI Workflow →`;
      if (window.lucide) window.lucide.createIcons();
    }
  });
}

async function runAnalyzeStep(promptText, preferredCategory, existingFields, hostId) {
  _nlpDraft.prompt = promptText;
  _nlpDraft.preferredCategory = preferredCategory || _nlpDraft.preferredCategory;
  const res = await apiFetch("/api/ai-planner/analyze", {
    method: "POST",
    body: JSON.stringify({
      prompt: promptText,
      preferred_category: _nlpDraft.preferredCategory,
      existing_fields: existingFields || {},
    }),
  });
  _nlpDraft.extracted = res.extracted || {};
  _nlpDraft.missing = res.missing_fields || [];
  _nlpDraft.aiMeta = { ai_mode: res.ai_mode, ai_provider: res.ai_provider };
  renderExtractedAndMissingPanel(hostId);
  if (window.Robot3D) {
    window.Robot3D.triggerGesture(
      _nlpDraft.missing.length ? "point" : "celebrate",
      _nlpDraft.missing.length
        ? `I understood part of your brief — please clarify ${_nlpDraft.missing.length} quick detail(s).`
        : "Complete event details extracted! Review summary below."
    );
  }
}

function initDashboardNlpPlanner() {
  const promptEl = document.getElementById("aiPromptInput");
  const genBtn = document.getElementById("dashGenerateAiPlanBtn");
  const hostId = "nlpAnalysisHost";
  if (!promptEl || !genBtn) return;

  renderCategorySelectionGrid("dashCategoryCards", (selectedCat) => {
    if (selectedCat && window.Robot3D) {
      window.Robot3D.triggerGesture("point", `${selectedCat} selected — describe your vision or click Generate My Event Plan!`);
    }
  });

  document.querySelectorAll("[data-sample-prompt]").forEach((chip) => {
    chip.addEventListener("click", () => {
      promptEl.value = chip.getAttribute("data-sample-prompt") || "";
      promptEl.focus();
    });
  });

  genBtn.addEventListener("click", async () => {
    const promptVal = promptEl.value.trim();
    if (!promptVal && !_nlpDraft.preferredCategory) {
      showToast("Please describe your event or select an event category card.", "warning");
      return;
    }
    genBtn.disabled = true;
    genBtn.innerHTML = `<span class="spinner-border spinner-border-sm"></span> Understanding Event...`;
    try {
      await runAnalyzeStep(promptVal, _nlpDraft.preferredCategory, {}, hostId);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      genBtn.disabled = false;
      genBtn.innerHTML = `<i data-lucide="sparkles" style="width:18px;"></i> Generate My Event Plan`;
      if (window.lucide) window.lucide.createIcons();
    }
  });
}

// ============================================================================
// Customizable 5-Service AI Event Planner Workspace (/ai-planner)
// ============================================================================

async function customizePlan(payload, successMsg = null) {
  if (!_workspaceData || !_workspaceData.event) return;
  const evId = _workspaceData.event.id;
  try {
    const res = await apiFetch(`/api/ai-planner/${evId}/customize`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    _workspaceData = res;
    renderPlannerWorkspace();
    if (successMsg) showToast(successMsg, "success");
    if (window.Robot3D) window.Robot3D.triggerGesture("point", successMsg || "AI plan & budget recalculated!");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderVenueSection(p, ev, cur) {
  const vd = p.venue_data || {};
  const opts = vd.options || [];
  const compareIds = new Set(vd.compare_ids || []);
  const compareVenues = opts.filter((v) => compareIds.has(v.id));
  const selectedVenue = opts.find((v) => v.id === vd.selected_id) || opts[0];

  return `
    <div id="sec-venue" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Venue Selection</span>
          <h4 class="fw-bold mb-0">Recommended Venues in ${escapeHtml(ev.location)}</h4>
          <div class="small text-muted-custom">Structured text &amp; table comparison for your guest count (${ev.attendees} guests) and budget.</div>
        </div>
        <div class="d-flex gap-2 align-items-center flex-wrap">
          <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'venue'}, 'Generated fresh venue options!')">
            <i data-lucide="refresh-cw" style="width:15px;"></i> Regenerate Venues
          </button>
        </div>
      </div>

      ${opts.length ? `
        <div class="p-3 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <div class="row g-3 align-items-end">
            <div class="col-md-7">
              <label class="form-label mb-1" for="quickVenueDropdown">Quick Select Venue</label>
              <select id="quickVenueDropdown" class="form-select form-select-sm" onchange="customizePlan({select_venue_id:this.value}, 'Venue selected!')">
                ${opts.map((v) => `<option value="${escapeHtml(v.id)}" ${v.id === vd.selected_id ? "selected" : ""}>${escapeHtml(v.name)} — ${formatMoney(v.estimated_price, cur)} (Cap: ${v.capacity})</option>`).join("")}
              </select>
            </div>
            <div class="col-md-5 text-md-end">
              ${selectedVenue && selectedVenue.map_url ? `
                <a href="${escapeHtml(selectedVenue.map_url)}" target="_blank" rel="noopener noreferrer" class="btn-ai-outline btn-sm">
                  <i data-lucide="map-pin" style="width:15px;"></i> Open ${escapeHtml(selectedVenue.location)} Map ↗
                </a>
              ` : ""}
            </div>
          </div>
        </div>
      ` : ""}

      <div class="cards-grid-2 mb-3">
        ${opts.map((v) => {
          const isSel = v.id === vd.selected_id;
          const isCmp = compareIds.has(v.id);
          return `
            <div class="glass-card p-3 p-md-4 d-flex flex-column" style="border-color:${isSel ? "#00d4ff" : "var(--border-glass)"};">
              <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                <div>
                  <h5 class="fw-bold mb-1">${escapeHtml(v.name)}</h5>
                  <div class="small text-muted-custom">${escapeHtml(v.location)} • Capacity: <strong>${v.capacity} guests</strong></div>
                </div>
                <span class="${isSel ? "status-pill status-Completed" : (v.is_demo ? "badge-demo" : "badge-cyan")}">${isSel ? "✓ Selected" : (v.is_demo ? "Sample Estimate" : "Web Listing")}</span>
              </div>
              <div class="small text-cyan mb-2">${escapeHtml(v.rating || "")}${v.availability_status ? ` • ${escapeHtml(v.availability_status)}` : ""}</div>
              <div class="fs-4 fw-bold text-white mb-1">${formatMoney(v.estimated_price, cur)} <span class="small fw-normal text-muted-custom">(Estimated)</span></div>
              <div class="small text-muted-custom mb-2">Contact: ${escapeHtml(v.contact_info || "Unverified")}</div>
              <div class="mb-3">${(v.facilities || []).map((f) => `<span class="badge-ai me-1 mb-1 d-inline-block" style="font-size:12px;">${escapeHtml(f)}</span>`).join("")}</div>
              <div class="d-flex flex-wrap gap-2 mt-auto">
                <button type="button" class="btn ${isSel ? "btn-ai-primary" : "btn-ai-outline"} btn-sm flex-grow-1" onclick="customizePlan({select_venue_id:'${v.id}'}, 'Venue selected!')">${isSel ? "✓ Selected Venue" : "Select Venue"}</button>
                <button type="button" class="btn-ai-outline btn-sm" onclick="toggleCompareVenueItem('${v.id}')">${isCmp ? "Comparing ✓" : "Compare"}</button>
                <a href="${escapeHtml(v.map_url)}" target="_blank" rel="noopener noreferrer" class="btn-ai-outline btn-sm">Map ↗</a>
              </div>
            </div>
          `;
        }).join("")}
      </div>

      ${compareVenues.length >= 2 ? `
        <div class="p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glow);">
          <h6 class="fw-bold text-cyan mb-2">Side-by-Side Venue Comparison</h6>
          <div class="table-responsive">
            <table class="table-dark-glass">
              <thead><tr><th>Venue</th><th>Capacity</th><th>Estimated Price</th><th>Rating / Status</th><th>Facilities</th></tr></thead>
              <tbody>
                ${compareVenues.map((cv) => `
                  <tr>
                    <td class="fw-bold">${escapeHtml(cv.name)}</td>
                    <td>${cv.capacity}</td>
                    <td class="text-cyan">${formatMoney(cv.estimated_price, cur)}</td>
                    <td class="small">${escapeHtml(cv.rating)} (${escapeHtml(cv.availability_status)})</td>
                    <td class="small">${(cv.facilities || []).join(", ")}</td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : ""}
      ${_stepFooterBar("venue", "Complete Venue & Continue →")}
    </div>
  `;
}

const DEFAULT_RESTAURANT_CATERERS = [
  {
    id: "rest_1_0",
    name: "Paradise Grand Catering & Kitchen",
    cuisine_type: "Veg & Non-Veg • Hyderabadi & North Indian",
    manager_name: "Rajesh Khanna",
    phone_number: "+91 98490 45120",
    email: "catering@paradisekitchen-demo.example",
    branch_address: "MG Road Culinary Hub",
    specialty: "Royal Dum Biryani, Kebabs, Paneer Gravies & Signature Desserts",
    signature_dishes: ["Hyderabadi Dum Biryani", "Paneer Butter Masala", "Butter Chicken", "Double Ka Meetha", "Live Chaat Counter"],
    staff_setup: "18 Uniformed Stewards • Complete Buffet Chafing Dishes & Porcelain Crockery",
    experience: "14+ Years Event Catering",
    service_hours: "07:00 AM – 11:30 PM",
    capacity_range: "50 – 2,500 Guests",
    rating: "Sample Partner ★ 4.8",
    price_per_plate: 350,
    combos: [
      { id: "rest_1_0_combo_1", name: "Classic Dum Biryani Combo", price_per_plate: 298, items: ["Fresh Lime Juice", "Paneer Tikka", "Chicken 65", "Hyderabadi Dum Biryani", "Mirchi Ka Salan & Raita", "Gulab Jamun"] },
      { id: "rest_1_0_combo_2", name: "Royal Mughlai Feast Combo", price_per_plate: 350, items: ["Badam Milk", "Paneer Tikka", "Chicken 65", "Paneer Butter Masala", "Butter Chicken", "Hyderabadi Dum Biryani", "Butter Naan", "Double Ka Meetha", "Ice Cream"] },
      { id: "rest_1_0_combo_3", name: "Grand Nizam Banquet Combo", price_per_plate: 438, items: ["Rose Milk & Mocktails", "Paneer Tikka & Crispy Corn", "Chicken 65 & Apollo Fish", "Paneer Butter Masala", "Mutton Curry", "Hyderabadi Dum Biryani & Jeera Rice", "Butter Naan & Garlic Naan", "Live Chaat Counter", "Double Ka Meetha & Rasmalai", "Ice Cream"] },
    ],
  },
  {
    id: "rest_2_0",
    name: "Minerva Dakshin Feast Caterers",
    cuisine_type: "Pure Vegetarian • South & North Indian",
    manager_name: "Srinivas Rao",
    phone_number: "+91 98482 33219",
    email: "events@minervadakshin-demo.example",
    branch_address: "Banjara Central Arcade",
    specialty: "Traditional Banana-Leaf Feast, Jain Counters & Live Dosa Stations",
    signature_dishes: ["Paneer Tikka", "Veg Dum Biryani", "Dal Makhani", "Live Dosa Counter", "Gulab Jamun & Rasmalai"],
    staff_setup: "14 Dedicated Servers • Traditional Brassware & Pure-Veg Kitchen Setup",
    experience: "18+ Years Event Catering",
    service_hours: "06:30 AM – 11:00 PM",
    capacity_range: "40 – 2,000 Guests",
    rating: "Sample Partner ★ 4.7",
    price_per_plate: 300,
    combos: [
      { id: "rest_2_0_combo_1", name: "Classic Dakshin Veg Combo", price_per_plate: 255, items: ["Buttermilk", "Crispy Corn", "Dal Tadka", "Aloo Gobi", "Veg Biryani & Steamed Rice", "Chapati & Poori", "Payasam", "Papad & Raita"] },
      { id: "rest_2_0_combo_2", name: "Royal Vegetarian Celebration Combo", price_per_plate: 300, items: ["Rose Milk & Fresh Lime Juice", "Paneer Tikka & Veg Manchuria", "Paneer Butter Masala", "Dal Makhani", "Veg Dum Biryani", "Butter Naan", "Live Dosa Counter", "Gulab Jamun & Rasmalai", "Papad & Salad"] },
      { id: "rest_2_0_combo_3", name: "Grand Banana-Leaf & Live Counter Combo", price_per_plate: 366, items: ["Badam Milk & Fruit Punch", "Paneer Tikka, Gobi Manchuria & Spring Rolls", "Kadai Paneer & Chole Masala", "Veg Dum Biryani & Jeera Rice", "Garlic Naan & Tandoori Roti", "Live Dosa & Pani Puri Counters", "Qubani Ka Meetha & Ice Cream"] },
    ],
  },
  {
    id: "rest_3_0",
    name: "Taj Darbar Heritage Banquet Catering",
    cuisine_type: "Gourmet Multi-Cuisine • Live Counters",
    manager_name: "Imran Siddiqui",
    phone_number: "+91 97015 62844",
    email: "bookings@tajdarbarcatering-demo.example",
    branch_address: "Tank Bund Heritage Lane",
    specialty: "Luxury Live Grill, Mughlai Curries, Oriental Wok & Artisan Desserts",
    signature_dishes: ["Chicken 65", "Mutton Rogan Josh", "Kadai Paneer", "Garlic Naan", "Live Jalebi & Ice Cream Counter"],
    staff_setup: "24 Hospitality Crew & Master Chefs • Live Counters & Silver Platter Service",
    experience: "12+ Years Event Catering",
    service_hours: "08:00 AM – 12:00 AM",
    capacity_range: "100 – 4,000 Guests",
    rating: "Sample Partner ★ 4.9",
    price_per_plate: 450,
    combos: [
      { id: "rest_3_0_combo_1", name: "Classic Darbar Buffet Combo", price_per_plate: 383, items: ["Fruit Punch", "Veg Kebabs", "Chicken Tikka", "Kadai Paneer", "Chicken Curry", "Jeera Rice & Chicken Biryani", "Tandoori Roti", "Gulab Jamun"] },
      { id: "rest_3_0_combo_2", name: "Royal Heritage Multi-Cuisine Combo", price_per_plate: 450, items: ["Mango Juice & Mocktails", "Paneer Tikka", "Chicken 65", "Kadai Paneer", "Mutton Rogan Josh", "Hyderabadi Biryani & Fried Rice", "Garlic Naan", "Live Pasta Counter", "Live Jalebi & Ice Cream Counter"] },
      { id: "rest_3_0_combo_3", name: "Imperial Grand Gala Combo", price_per_plate: 563, items: ["Welcome Mocktail Bar", "Crispy Corn, Paneer Tikka & Spring Rolls", "Chicken 65, Prawns Fry & Chicken Lollipop", "Paneer Butter Masala & Mutton Rogan Josh", "Mutton Biryani & Veg Biryani", "Butter Naan & Garlic Naan", "Live Grill, Chaat & Jalebi Counters", "Rasmalai & Gelato"] },
    ],
  },
  {
    id: "rest_4_0",
    name: "Bikanervala Festive Sweets & Catering",
    cuisine_type: "Pure Veg • North Indian & Chaat Specialists",
    manager_name: "Anil Agarwal",
    phone_number: "+91 99123 78450",
    email: "festive@bikanercatering-demo.example",
    branch_address: "Hi-Tech Plaza Road",
    specialty: "Value Family Buffets, Street Chaat Counters & Fresh Festive Mithai",
    signature_dishes: ["Pani Puri & Chaat Counter", "Crispy Corn", "Chole & Kulcha", "Jeera Rice & Dal Tadka", "Hot Jalebi & Kaju Katli"],
    staff_setup: "12 Serving Assistants • Standard Steel & Melamine Buffet Setup",
    experience: "20+ Years Event Catering",
    service_hours: "07:00 AM – 11:00 PM",
    capacity_range: "30 – 1,500 Guests",
    rating: "Sample Partner ★ 4.6",
    price_per_plate: 250,
    combos: [
      { id: "rest_4_0_combo_1", name: "Family Chaat & Snacks Combo", price_per_plate: 205, items: ["Fresh Lime Juice", "Pani Puri & Chaat Counter", "Crispy Corn", "Chole & Kulcha", "Jeera Rice & Dal Tadka", "Hot Jalebi", "Papad & Pickle"] },
      { id: "rest_4_0_combo_2", name: "Festive Mithai Celebration Combo", price_per_plate: 250, items: ["Badam Milk & Lassi", "Veg Manchuria & Paneer Tikka", "Paneer Butter Masala & Dal Tadka", "Chole Masala & Kulcha", "Pulao", "Tandoori Roti & Butter Naan", "Pani Puri Counter", "Kaju Katli & Hot Jalebi"] },
      { id: "rest_4_0_combo_3", name: "Grand Rajasthani & North Indian Combo", price_per_plate: 305, items: ["Rose Milk & Masala Chaas", "Crispy Corn, Spring Rolls & Paneer Tikka", "Kadai Paneer & Dal Makhani", "Veg Biryani & Jeera Rice", "Butter Naan & Paratha", "Live Chaat, Dosa & Jalebi Counters", "Rasmalai, Kaju Katli & Ice Cream"] },
    ],
  },
];

function _formatINR(amount) {
  return `₹${Math.round(Number(amount || 0)).toLocaleString("en-IN")}`;
}

function renderFoodSection(p, ev, cur) {
  const fd = p.food_data || {};
  const guests = Math.max(1, Number(fd.guest_count || ev.attendees || 100));
  const opts = (Array.isArray(fd.options) && fd.options.length === 4)
    ? fd.options
    : DEFAULT_RESTAURANT_CATERERS.map((r) => ({
        ...r,
        branch_address: `${r.branch_address}, ${ev.location || "Hyderabad"}`,
        estimated_cost: Math.round(r.price_per_plate * guests),
        is_demo: true,
      }));
  const inspectedRest = _activeRestaurantDetailsId
    ? (opts.find((r) => r.id === _activeRestaurantDetailsId) || opts.find((r) => r.id === fd.selected_id) || opts[0])
    : null;
  const savedSelRest = opts.find((r) => r.id === fd.selected_id) || opts[0];

  const renderRestCard = (r, isSavedSel, btnLabel) => {
    const totalEst = Math.round(Number(r.price_per_plate || 0) * guests);
    return `
      <div class="glass-card glass-card-hover p-3 p-md-4 d-flex flex-column" role="button" tabindex="0" data-rest-id="${escapeHtml(r.id)}" onclick="selectFoodRestaurant('${escapeHtml(r.id)}')" style="cursor:pointer;border-color:${isSavedSel ? "#00d4ff" : "var(--border-glass)"};background:${isSavedSel ? "rgba(0,212,255,0.10)" : ""};">
        <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
          <div>
            <h5 class="fw-bold mb-1 text-white">${escapeHtml(r.name)}</h5>
            <div class="small text-cyan">${escapeHtml(r.cuisine_type)}</div>
          </div>
          <span class="${isSavedSel ? "status-pill status-Completed" : "badge-demo"}">${isSavedSel ? "✓ Selected" : escapeHtml(r.rating || "Sample Partner")}</span>
        </div>
        <div class="small text-muted-custom mb-2">${escapeHtml(r.specialty)}</div>
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mt-auto pt-2 border-top border-secondary">
          <div>
            <div class="fw-bold text-white fs-5">${formatMoney(totalEst, cur)}</div>
            <div class="small text-cyan">${formatMoney(r.price_per_plate, cur)}/plate × ${guests} guests</div>
          </div>
          <button type="button" class="btn btn-sm ${isSavedSel ? "btn-ai-primary" : "btn-ai-outline"}">${btnLabel}</button>
        </div>
      </div>
    `;
  };

  if (inspectedRest) {
    const fallbackMeta = DEFAULT_RESTAURANT_CATERERS.find((x) => x.name === inspectedRest.name) || {};
    const combos = (Array.isArray(inspectedRest.combos) && inspectedRest.combos.length)
      ? inspectedRest.combos
      : (fallbackMeta.combos || []);
    const activeCombo = combos.find((c) => c.id === fd.selected_combo_id)
      || combos[1]
      || combos[0]
      || { id: "", name: "Standard Catering Package", price_per_plate: inspectedRest.price_per_plate, items: inspectedRest.signature_dishes || [] };
    const effectivePerPlate = Number(activeCombo.price_per_plate || inspectedRest.price_per_plate || 300);
    const selTotal = Math.round(effectivePerPlate * guests);
    const comboItems = Array.isArray(activeCombo.items) && activeCombo.items.length
      ? activeCombo.items
      : (inspectedRest.signature_dishes || []);
    const platePresets = [50, 100, 150, 200, 300, 500, 1000];
    const remainingOpts = opts.filter((r) => r.id !== inspectedRest.id);
    return `
      <div id="sec-food" class="glass-card p-4 mb-4">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-1 d-inline-block">Section B • Food &amp; Catering</span>
            <h4 class="fw-bold mb-0">${escapeHtml(inspectedRest.name)} — Catering Details</h4>
          </div>
          <div class="d-flex gap-2">
            <button type="button" class="btn-ai-outline btn-sm" onclick="closeRestaurantDetailsView()">← View All 4 Restaurants</button>
          </div>
        </div>

        <!-- Fresh Dedicated Details View for Clicked Restaurant -->
        <div id="selectedRestaurantDetailsPanel" class="p-3 p-md-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid #00d4ff;box-shadow:0 0 24px rgba(0,212,255,0.14);">
          <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
            <div>
              <span class="status-pill status-Completed mb-1 d-inline-block">✓ Selected Restaurant Catering Partner</span>
              <h4 class="fw-bold text-white mb-0">${escapeHtml(inspectedRest.name)}</h4>
            </div>
            <span class="badge-cyan">${escapeHtml(inspectedRest.rating || "Sample Partner")}</span>
          </div>

          <div class="row g-3 mb-3">
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Manager Name</div>
                <div id="restDetailManager" class="fw-bold text-white fs-5 mt-1">${escapeHtml(inspectedRest.manager_name)}</div>
                <div class="small text-cyan mt-1">${escapeHtml(inspectedRest.experience || "Event Catering Specialist")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Phone Number</div>
                <div class="d-flex align-items-center justify-content-between gap-2 mt-1">
                  <span id="restDetailPhone" class="fw-bold text-cyan fs-5">${escapeHtml(inspectedRest.phone_number)}</span>
                  <button type="button" class="btn-ai-outline btn-sm py-1 px-2" style="min-height:28px;font-size:12px !important;" onclick="copyCatererPhone('${escapeHtml(inspectedRest.phone_number)}')">Copy</button>
                </div>
                <div class="small text-muted-custom mt-1">Email: ${escapeHtml(inspectedRest.email || "")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Estimated Total (<span id="restDetailPlatesCount">${guests}</span> Plates)</div>
                <div id="restDetailCost" class="fw-bold text-white fs-4 mt-1">${formatMoney(selTotal, cur)}</div>
                <div class="small text-cyan mt-1"><span id="restDetailComboCost">${formatMoney(effectivePerPlate, cur)}</span> per plate • ${escapeHtml(activeCombo.name)}</div>
              </div>
            </div>
          </div>

          <!-- Combo Package Dropdown & Number of Plates Selector -->
          <div class="p-3 rounded-3 mb-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.4);">
            <h6 class="fw-bold text-cyan mb-3">Customize Combo Package &amp; Select Number of Plates</h6>
            <div class="row g-3 align-items-end mb-3">
              <div class="col-md-6">
                <label class="form-label mb-1" for="restComboDropdown">Select Catering Combo Package (Items &amp; Cost Per Plate)</label>
                <select id="restComboDropdown" class="form-select form-select-sm" onchange="selectRestaurantCombo(this.value)">
                  ${combos.map((c) => `
                    <option value="${escapeHtml(c.id)}" ${c.id === activeCombo.id ? "selected" : ""}>
                      ${escapeHtml(c.name)} — ${formatMoney(c.price_per_plate, cur)}/plate (${(c.items || []).length} items)
                    </option>
                  `).join("")}
                </select>
              </div>
              <div class="col-md-3">
                <label class="form-label mb-1" for="restPlatesPresetDropdown">Quick Select Plates</label>
                <select id="restPlatesPresetDropdown" class="form-select form-select-sm" onchange="selectPlatesPreset(this.value)">
                  ${platePresets.map((cnt) => `<option value="${cnt}" ${guests === cnt ? "selected" : ""}>${cnt.toLocaleString("en-IN")} Plates</option>`).join("")}
                  <option value="custom" ${!platePresets.includes(guests) ? "selected" : ""}>Custom (${guests} Plates)</option>
                </select>
              </div>
              <div class="col-md-3">
                <label class="form-label mb-1" for="restPlatesInput">Exact Plates Count</label>
                <div class="input-group input-group-sm">
                  <input type="number" id="restPlatesInput" class="form-control fw-bold" min="1" max="50000" value="${guests}" oninput="previewRestPlateCalc(${effectivePerPlate})" onchange="updateRestaurantPlates(this.value)" />
                  <button type="button" class="btn-ai-primary btn-sm" onclick="updateRestaurantPlates(document.getElementById('restPlatesInput').value)">Apply</button>
                </div>
              </div>
            </div>

            <!-- Itemized Combo Menu Included (Immediately Visible Below Combo Dropdown) -->
            <div id="restComboItemsList" class="pt-3 border-top border-secondary">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
                <div class="small fw-semibold text-cyan">${escapeHtml(activeCombo.name)} — Included Items (${comboItems.length} Items • ${formatMoney(effectivePerPlate, cur)}/plate):</div>
                <span class="badge-ai">${guests.toLocaleString("en-IN")} Plates × ${formatMoney(effectivePerPlate, cur)} = ${formatMoney(selTotal, cur)}</span>
              </div>
              <div class="row g-2">
                ${comboItems.map((dish, idx) => `
                  <div class="col-sm-6 col-md-4">
                    <div class="px-2 py-1 rounded-2 small text-white" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                      <span class="text-cyan fw-bold">${idx + 1}.</span> ${escapeHtml(dish)}
                    </div>
                  </div>
                `).join("")}
              </div>
            </div>
          </div>

          <div class="row g-3 small mb-2">
            <div class="col-md-6">
              <div class="mb-2"><strong>Kitchen / Branch Location:</strong> <span id="restDetailAddress">${escapeHtml(inspectedRest.branch_address || ev.location)}</span></div>
              <div class="mb-2"><strong>Cuisine Type:</strong> ${escapeHtml(inspectedRest.cuisine_type)}</div>
              <div class="mb-2"><strong>Catering Specialty:</strong> ${escapeHtml(inspectedRest.specialty)}</div>
            </div>
            <div class="col-md-6">
              <div class="mb-2"><strong>Guest Capacity:</strong> ${escapeHtml(inspectedRest.capacity_range || "50 – 2,000 Guests")}</div>
              <div class="mb-2"><strong>Service Hours:</strong> ${escapeHtml(inspectedRest.service_hours || "07:00 AM – 11:30 PM")}</div>
              <div class="mb-2"><strong>Staff &amp; Buffet Setup:</strong> ${escapeHtml(inspectedRest.staff_setup || "")}</div>
            </div>
          </div>
        </div>

        <!-- Remaining 3 Restaurant Catering Partners -->
        <div id="remainingRestaurantsSection" class="mb-3">
          <h6 class="fw-bold text-cyan mb-3">Remaining Restaurant Catering Partners (${remainingOpts.length}) — Click to View Details</h6>
          <div class="cards-grid-3">
            ${remainingOpts.map((r) => renderRestCard(r, false, "View Details & Select")).join("")}
          </div>
        </div>

        ${_stepFooterBar("food", "Complete Food & Catering & Continue →")}
      </div>
    `;
  }

  return `
    <div id="sec-food" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Section B • Food &amp; Catering</span>
          <h4 class="fw-bold mb-0">4 Restaurant Catering Partners</h4>
          <div class="small text-muted-custom">Click any restaurant below to open its full catering details (manager name, phone number, branch location, menu specialties &amp; pricing) along with the remaining options.</div>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'food'}, 'Refreshed 4 restaurant catering quotes!')">
          <i data-lucide="refresh-cw" style="width:15px;"></i> Refresh Quotes
        </button>
      </div>

      <!-- 4 Clickable Catering Restaurants -->
      <div id="restaurantCaterersGrid" class="cards-grid-2 mb-4">
        ${opts.map((r) => renderRestCard(r, r.id === savedSelRest.id, "View Details & Select")).join("")}
      </div>

      <!-- All 4 Restaurants Comparison Table -->
      <div class="p-3 rounded-3 mb-2" style="background:#F4F8FE;border:1px solid var(--border-glass);">
        <h6 class="fw-bold text-cyan mb-2">Compare All 4 Restaurant Catering Details</h6>
        <div class="table-responsive">
          <table class="table-dark-glass">
            <thead>
              <tr><th>Restaurant Name</th><th>Manager Name</th><th>Phone Number</th><th>Per Plate</th><th>Est. Total</th><th>Action</th></tr>
            </thead>
            <tbody>
              ${opts.map((r) => {
                const isSel = r.id === savedSelRest.id;
                const totalEst = Math.round(Number(r.price_per_plate || 0) * guests);
                return `
                  <tr>
                    <td class="fw-semibold">${escapeHtml(r.name)}<div class="small text-muted-custom">${escapeHtml(r.cuisine_type)}</div></td>
                    <td>${escapeHtml(r.manager_name)}</td>
                    <td class="text-cyan">${escapeHtml(r.phone_number)}</td>
                    <td>${formatMoney(r.price_per_plate, cur)}</td>
                    <td class="fw-bold">${formatMoney(totalEst, cur)}</td>
                    <td>
                      <button type="button" class="btn btn-sm ${isSel ? "btn-ai-primary" : "btn-ai-outline"}" onclick="selectFoodRestaurant('${escapeHtml(r.id)}')">View Details &amp; Select</button>
                    </td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>

      ${_stepFooterBar("food", "Complete Food & Catering & Continue →")}
    </div>
  `;
}

function renderDecorationSection(p, ev, cur) {
  const dd = p.decoration_data || {};
  const opts = dd.options || [];

  return `
    <div id="sec-decoration" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Section C • Tent House &amp; Decoration</span>
          <h4 class="fw-bold mb-0">Decoration Styles, Stage &amp; Seating</h4>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'decoration'}, 'Generated alternative tent house & decor teams!')">Regenerate Decor</button>
      </div>

      <div class="row g-3 mb-4 p-3 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
        <div class="col-md-4">
          <label class="form-label">Theme / Decoration Style</label>
          <input type="text" id="decorStyleInput" class="form-control form-control-sm" value="${escapeHtml(dd.selected_style || "")}" onchange="customizePlan({decoration_style:this.value}, 'Decoration theme updated!')" />
        </div>
        <div class="col-md-4">
          <label class="form-label">Stage Decoration Option</label>
          <select class="form-select form-select-sm" onchange="customizePlan({decoration_stage:this.value}, 'Stage design updated!')">
            ${(dd.stage_options || []).map((st) => `<option value="${escapeHtml(st)}" ${st === dd.selected_stage ? "selected" : ""}>${escapeHtml(st)}</option>`).join("")}
          </select>
        </div>
        <div class="col-md-4">
          <label class="form-label">Seating Arrangement</label>
          <select class="form-select form-select-sm" onchange="customizePlan({decoration_seating:this.value}, 'Seating layout updated!')">
            ${(dd.seating_options || []).map((se) => `<option value="${escapeHtml(se)}" ${se === dd.selected_seating ? "selected" : ""}>${escapeHtml(se)}</option>`).join("")}
          </select>
        </div>
      </div>

      <div class="cards-grid-3">
        ${opts.map((d) => {
          const isSel = d.id === dd.selected_id;
          return `
            <div class="glass-card p-3 p-md-4 d-flex flex-column" style="border-color:${isSel ? "#00d4ff" : "var(--border-glass)"};">
              <div class="d-flex justify-content-between align-items-center mb-2">
                <span class="${isSel ? "status-pill status-Completed" : "badge-demo"}">${isSel ? "✓ Selected" : "Sample Estimate"}</span>
                <span class="small text-cyan">${escapeHtml(d.style)}</span>
              </div>
              <h5 class="fw-bold mb-1">${escapeHtml(d.name)}</h5>
              <div class="small text-muted-custom mb-2">${escapeHtml(d.description)}</div>
              <div class="fs-5 fw-bold text-white mb-1">${formatMoney(d.estimated_cost, cur)} <span class="small fw-normal text-muted-custom">(Est.)</span></div>
              <div class="small text-muted-custom mb-3">Contact: ${escapeHtml(d.contact_info)}</div>
              <button type="button" class="btn ${isSel ? "btn-ai-primary" : "btn-ai-outline"} btn-sm mt-auto" onclick="customizePlan({select_decoration_id:'${d.id}'}, 'Tent house & decor vendor selected!')">${isSel ? "✓ Selected Decor" : "Select Tent & Decor"}</button>
            </div>
          `;
        }).join("")}
      </div>
      ${_renderPriceCompareStrip(opts, dd.selected_id, cur, "Tent House & Decoration")}
      ${_stepFooterBar("decoration", "Complete Decoration & Continue →")}
    </div>
  `;
}

const DEFAULT_MUSIC_PARTNERS = [
  {
    id: "music_1_0",
    name: "PulseBeat Pro DJ & Sound Crew",
    entertainment_type: "Pro DJ & Club Sound",
    manager_name: "Vikramaditya Mehta",
    phone_number: "+91 98491 77210",
    email: "bookings@pulsebeatdj-demo.example",
    studio_address: "Jubilee Sound Studio",
    experience: "11+ Years DJ & Live Event Audio",
    service_hours: "09:00 AM – 11:30 PM",
    crew_setup: "Lead DJ + 2 Audio Engineers + Lighting Technician",
    rating: "Sample Partner ★ 4.9",
    description: "Curated mixes, Pioneer club console, active PA speakers, wireless mics & LED dance floor wash.",
    estimated_cost: 11000,
    packages: [
      { id: "music_1_0_pkg_1", name: "Essential DJ & Dual PA Setup", price: 8580, instruments: [{ name: "Pioneer DDJ Console & Laptop Rig", category: "DJ Deck", payment: 2400 }, { name: "Dual 1500W Active PA Speakers + Stands", category: "Main Sound", payment: 2575 }, { name: "2 UHF Wireless Handheld Microphones", category: "Mics", payment: 1200 }, { name: "4 LED Par Wash Floor Lights", category: "Lighting", payment: 1375 }, { name: "Sound Engineer & On-Site Setup", category: "Crew", payment: 1030 }] },
      { id: "music_1_0_pkg_2", name: "Pro DJ, Subwoofers & LED Dance Rig", price: 11000, instruments: [{ name: "Pioneer CDJ-3000 Pro DJ Console + Mixer", category: "DJ Deck", payment: 2860 }, { name: "Dual 2000W Line-Array Top Speakers", category: "Main Sound", payment: 2420 }, { name: "Dual 18-inch High-Bass Subwoofers", category: "Bass Sub", payment: 1980 }, { name: "3 Wireless Mics + Lapel Presenter Mic", category: "Mics", payment: 1100 }, { name: "6 Moving-Head Beam Lights + Smoke/Haze", category: "Stage Lights", payment: 1540 }, { name: "Lead DJ & 2 Audio/Light Technicians", category: "Crew", payment: 1100 }] },
      { id: "music_1_0_pkg_3", name: "Concert Truss, Cold Sparks & Full Club Rig", price: 14520, instruments: [{ name: "Pioneer CDJ-3000 Club Console + Backup Deck", category: "DJ Deck", payment: 3195 }, { name: "4 Line-Array PA Tops + 4 Dual Bass Bins", category: "Main Sound", payment: 3775 }, { name: "8 Moving-Head Spotlights + Truss Rigging", category: "Truss Lights", payment: 2905 }, { name: "Cold Sparklers + CO2 Jet Effects", category: "FX Gear", payment: 1740 }, { name: "4 UHF Wireless Mics + Stage Monitors", category: "Mics", payment: 1450 }, { name: "Senior DJ + 3 Audio & Lighting Crew", category: "Crew", payment: 1455 }] },
    ],
  },
  {
    id: "music_2_0",
    name: "Harmonic Vibes Live Band & Emcee",
    entertainment_type: "Live Acoustic / Bollywood Band + Host",
    manager_name: "Neha Sharma",
    phone_number: "+91 97045 81320",
    email: "events@harmonicvibes-demo.example",
    studio_address: "Banjara Acoustic Loft",
    experience: "9+ Years Live Bands & Stage Hosting",
    service_hours: "10:00 AM – 11:00 PM",
    crew_setup: "4-Piece Live Musicians + Emcee Host + Sound Tech",
    rating: "Sample Partner ★ 4.8",
    description: "Live vocalists, guitars, percussion, keyboard & interactive crowd Emcee.",
    estimated_cost: 12650,
    packages: [
      { id: "music_2_0_pkg_1", name: "Acoustic Duo + Emcee Host Setup", price: 9350, instruments: [{ name: "Lead Vocalist & Acoustic Guitarist", category: "Artists", payment: 3180 }, { name: "Cajon / Percussion Kit + Mic Stands", category: "Instruments", payment: 1870 }, { name: "12-Channel Digital Mixer + Monitor Wedge", category: "Audio Console", payment: 1685 }, { name: "Compact 1500W PA Pair + Warm Stage Wash", category: "PA & Lights", payment: 1495 }, { name: "Interactive Emcee & Games Hosting", category: "Emcee", payment: 1120 }] },
      { id: "music_2_0_pkg_2", name: "4-Piece Live Fusion Band + Full PA", price: 12650, instruments: [{ name: "Lead Male & Female Vocalists", category: "Vocalists", payment: 3035 }, { name: "Electric Lead Guitar + Bass Guitar Rig", category: "String Instruments", payment: 2530 }, { name: "Electronic Drum Pad / Acoustic Drum Kit", category: "Percussion", payment: 2275 }, { name: "Yamaha 88-Key Synthesizer Workstation", category: "Keyboard", payment: 1770 }, { name: "24-Channel Soundboard + Stage Monitors", category: "Audio Console", payment: 1770 }, { name: "Emcee Host & Dedicated Sound Engineer", category: "Crew", payment: 1270 }] },
      { id: "music_2_0_pkg_3", name: "Grand 6-Piece Bollywood Show & Percussion", price: 15950, instruments: [{ name: "Full 6-Piece Live Band + Brass Section", category: "Full Ensemble", payment: 5105 }, { name: "Dhol Players & Electronic Percussion Rig", category: "Percussion", payment: 2550 }, { name: "Roland Workstation Keyboard & Grand Synth", category: "Keyboard", payment: 2235 }, { name: "Digital Mixing Console + In-Ear Monitors", category: "Audio Console", payment: 2550 }, { name: "Concert PA Array + Moving-Head Stage Lights", category: "PA & Lights", payment: 1915 }, { name: "Celebrity Emcee & 3 Backstage Crew", category: "Crew", payment: 1595 }] },
    ],
  },
  {
    id: "music_3_0",
    name: "SonicLite Compact PA & Karaoke",
    entertainment_type: "Compact Sound System + Karaoke & Emcee",
    manager_name: "Karthik Nair",
    phone_number: "+91 99852 60418",
    email: "desk@soniclitepa-demo.example",
    studio_address: "Madhapur Audio Hub",
    experience: "8+ Years Corporate AV & Karaoke Events",
    service_hours: "07:00 AM – 10:30 PM",
    crew_setup: "Audio Operator + On-Site Setup Crew",
    rating: "Sample Partner ★ 4.6",
    description: "Budget-smart high-clarity PA system, wireless mics & karaoke screen.",
    estimated_cost: 8580,
    packages: [
      { id: "music_3_0_pkg_1", name: "Smart PA & Twin Wireless Mic Pack", price: 6600, instruments: [{ name: "Dual 1200W JBL Powered PA Speakers", category: "Speakers", payment: 2375 }, { name: "Twin Wireless Handheld Microphones", category: "Mics", payment: 1585 }, { name: "8-Channel Bluetooth & USB Mixing Desk", category: "Mixer", payment: 1450 }, { name: "Delivery, Cabling & Sound Operator", category: "Crew", payment: 1190 }] },
      { id: "music_3_0_pkg_2", name: "Karaoke Party & Ambient Music Rig", price: 8580, instruments: [{ name: "40-inch Karaoke Lyric Display + Stand", category: "Karaoke Rig", payment: 1890 }, { name: "Dual 1500W Speakers + 1 Compact Subwoofer", category: "PA System", payment: 2915 }, { name: "3 Wireless Karaoke Mics + Reverb Effects", category: "Mics", payment: 1715 }, { name: "Compact Mixer + Ambient Disco Ball Wash", category: "Mixer & FX", payment: 1200 }, { name: "Dedicated Karaoke VJ / Sound Operator", category: "Crew", payment: 860 }] },
      { id: "music_3_0_pkg_3", name: "Conference + Evening Party Dual AV Setup", price: 11220, instruments: [{ name: "4 Active PA Speakers (Indoor + Lawn Split)", category: "Speakers", payment: 3590 }, { name: "2 Podium Mics + 4 Handheld Wireless Mics", category: "Mics", payment: 2690 }, { name: "16-Channel Digital Sound Console", category: "Mixer", payment: 2245 }, { name: "DJ Controller + Party Uplights Package", category: "DJ & Lights", payment: 1570 }, { name: "2 Technicians Throughout Event", category: "Crew", payment: 1125 }] },
    ],
  },
  {
    id: "music_4_0",
    name: "Raga & Symphony Fusion Ensemble",
    entertainment_type: "Classical Shehnai, Sitar, Violin & Instrumental",
    manager_name: "Rohan Kapoor",
    phone_number: "+91 98664 19530",
    email: "concierge@ragasymphony-demo.example",
    studio_address: "Film Nagar Ensemble Stage",
    experience: "15+ Years Royal Wedding & Classical Sets",
    service_hours: "06:30 AM – 11:00 PM",
    crew_setup: "Classical Instrumentalists + Acoustic Mic Engineer",
    rating: "Sample Partner ★ 4.8",
    description: "Elegant live instrumental ensemble featuring Violin, Flute, Sitar, Tabla & Shehnai.",
    estimated_cost: 11550,
    packages: [
      { id: "music_4_0_pkg_1", name: "Welcome Instrumental Duo (Flute & Tabla)", price: 7920, instruments: [{ name: "Classical Bansuri Flute Maestro", category: "Wind Instrument", payment: 2690 }, { name: "Tabla & Percussion Accompaniment", category: "Percussion", payment: 2220 }, { name: "Condenser Instrument Mics + Mini Mixer", category: "Acoustic Mics", payment: 1740 }, { name: "Acoustic Floor Monitor & Setup", category: "Sound", payment: 1270 }] },
      { id: "music_4_0_pkg_2", name: "Royal Wedding Quartet (Sitar, Violin, Tabla, Shehnai)", price: 11550, instruments: [{ name: "Sitar & Acoustic Violin Duet", category: "String Instruments", payment: 3695 }, { name: "Traditional Shehnai & Mangala Vadya", category: "Wind Instrument", payment: 2770 }, { name: "Tabla & Dholak Rhythm Section", category: "Percussion", payment: 2080 }, { name: "Multi-Mic Acoustic Console + Warm Stage Amps", category: "Audio Console", payment: 1850 }, { name: "Sound Technician & Attire Setup", category: "Crew", payment: 1155 }] },
      { id: "music_4_0_pkg_3", name: "Grand Symphony & Sufi Qawwali Night", price: 15180, instruments: [{ name: "Harmonium, Santoor, Sitar & Violin Ensemble", category: "Classical Rig", payment: 4555 }, { name: "Sufi Vocalists + Dholak & Tabla Group", category: "Vocals & Rhythm", payment: 4250 }, { name: "Grand Acoustic PA + Stage Monitoring", category: "Sound", payment: 3340 }, { name: "Warm Amber Uplights + Carpets/Diwan Stage", category: "Ambience", payment: 1515 }, { name: "Lead Sound Engineer & Stage Manager", category: "Crew", payment: 1520 }] },
    ],
  },
];

function renderMusicSection(p, ev, cur) {
  const md = p.music_data || {};
  const rawOpts = Array.isArray(md.options) ? md.options : [];
  const opts = (rawOpts.length >= 4 && rawOpts.every((m) => m.manager_name && Array.isArray(m.packages) && m.packages.length))
    ? rawOpts
    : DEFAULT_MUSIC_PARTNERS.map((m) => {
        const matchExisting = rawOpts.find((x) => x.id === m.id || (x.name && x.name.includes(m.name.split(" ")[0])));
        return {
          ...m,
          name: (matchExisting && matchExisting.name) || `${m.name} (${ev.location || "Hyderabad"})`,
          studio_address: `${m.studio_address}, ${ev.location || "Hyderabad"}`,
        };
      });
  const savedSelMusic = opts.find((m) => m.id === md.selected_id) || opts[0];
  const inspectedMusic = _activeMusicDetailsId
    ? (opts.find((m) => m.id === _activeMusicDetailsId) || savedSelMusic)
    : null;
  const hrs = Number(md.duration_hours || 5);
  const hrMult = hrs <= 5 ? 1.0 : (hrs <= 7 ? 1.15 : 1.30);

  const renderMusicCard = (m, isSavedSel, btnLabel) => `
    <div class="glass-card glass-card-hover p-3 p-md-4 d-flex flex-column" role="button" tabindex="0" data-music-id="${escapeHtml(m.id)}" onclick="selectMusicVendor('${escapeHtml(m.id)}')" style="cursor:pointer;border-color:${isSavedSel ? "#00d4ff" : "var(--border-glass)"};background:${isSavedSel ? "rgba(0,212,255,0.10)" : ""};">
      <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
        <div>
          <h5 class="fw-bold mb-1 text-white">${escapeHtml(m.name)}</h5>
          <div class="small text-cyan">${escapeHtml(m.entertainment_type)}</div>
        </div>
        <span class="${isSavedSel ? "status-pill status-Completed" : "badge-demo"}">${isSavedSel ? "✓ Selected" : escapeHtml(m.rating || "Sample Partner")}</span>
      </div>
      <div class="small text-muted-custom mb-2">${escapeHtml(m.description)}</div>
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mt-auto pt-2 border-top border-secondary">
        <div>
          <div class="fw-bold text-white fs-5">${formatMoney(m.estimated_cost, cur)}</div>
          <div class="small text-cyan">${escapeHtml(m.manager_name)} • ${(m.packages || []).length} Sound Packages</div>
        </div>
        <button type="button" class="btn btn-sm ${isSavedSel ? "btn-ai-primary" : "btn-ai-outline"}">${btnLabel}</button>
      </div>
    </div>
  `;

  if (inspectedMusic) {
    const pkgs = inspectedMusic.packages || [];
    const activePkg = pkgs.find((pk) => pk.id === md.selected_package_id) || pkgs[1] || pkgs[0] || { id: "", name: inspectedMusic.entertainment_type, price: inspectedMusic.estimated_cost, instruments: [] };
    const basePkgTotal = Number(activePkg.price || inspectedMusic.estimated_cost || 0);
    const totalPayable = Math.round(basePkgTotal * hrMult);
    const instruments = Array.isArray(activePkg.instruments) ? activePkg.instruments : [];
    const remainingMusic = opts.filter((m) => m.id !== inspectedMusic.id);

    return `
      <div id="sec-music" class="glass-card p-4 mb-4">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-1 d-inline-block">Section D • Music &amp; Entertainment</span>
            <h4 class="fw-bold mb-0">${escapeHtml(inspectedMusic.name)} — Sound &amp; Instrument Details</h4>
          </div>
          <button type="button" class="btn-ai-outline btn-sm" onclick="closeMusicDetailsView()">← View All 4 Music Teams</button>
        </div>

        <!-- Fresh Dedicated Details View for Clicked Music Partner -->
        <div id="selectedMusicDetailsPanel" class="p-3 p-md-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid #00d4ff;box-shadow:0 0 24px rgba(0,212,255,0.14);">
          <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
            <div>
              <span class="status-pill status-Completed mb-1 d-inline-block">✓ Selected Music &amp; Entertainment Partner</span>
              <h4 class="fw-bold text-white mb-0">${escapeHtml(inspectedMusic.name)}</h4>
            </div>
            <span class="badge-cyan">${escapeHtml(inspectedMusic.rating || "Sample Partner")}</span>
          </div>

          <div class="row g-3 mb-3">
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Manager / Booking Contact</div>
                <div id="musicDetailManager" class="fw-bold text-white fs-5 mt-1">${escapeHtml(inspectedMusic.manager_name)}</div>
                <div class="small text-cyan mt-1">${escapeHtml(inspectedMusic.experience || "Event Audio & DJ Specialist")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Phone Number</div>
                <div class="d-flex align-items-center justify-content-between gap-2 mt-1">
                  <span id="musicDetailPhone" class="fw-bold text-cyan fs-5">${escapeHtml(inspectedMusic.phone_number)}</span>
                  <button type="button" class="btn-ai-outline btn-sm py-1 px-2" style="min-height:28px;font-size:12px !important;" onclick="copyCatererPhone('${escapeHtml(inspectedMusic.phone_number)}')">Copy</button>
                </div>
                <div class="small text-muted-custom mt-1">Email: ${escapeHtml(inspectedMusic.email || "")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Total Instrument &amp; Setup Payment (${hrs} Hrs)</div>
                <div id="musicDetailTotalCost" class="fw-bold text-white fs-4 mt-1">${formatMoney(totalPayable, cur)}</div>
                <div class="small text-cyan mt-1">${escapeHtml(activePkg.name)}</div>
              </div>
            </div>
          </div>

          <!-- Package Dropdown + Duration Selector + Instant Instrument Payment Breakdown -->
          <div class="p-3 rounded-3 mb-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.4);">
            <h6 class="fw-bold text-cyan mb-3">Select Sound &amp; Instrument Package + Service Hours</h6>
            <div class="row g-3 align-items-end mb-3">
              <div class="col-md-7">
                <label class="form-label mb-1" for="musicPackageDropdown">Select Sound / Instrument Package (Items &amp; Total Payment)</label>
                <select id="musicPackageDropdown" class="form-select form-select-sm" onchange="selectMusicPackage(this.value)">
                  ${pkgs.map((pk) => `
                    <option value="${escapeHtml(pk.id)}" ${pk.id === activePkg.id ? "selected" : ""}>
                      ${escapeHtml(pk.name)} — ${formatMoney(pk.price, cur)} (${(pk.instruments || []).length} Instruments/Gear)
                    </option>
                  `).join("")}
                </select>
              </div>
              <div class="col-md-5">
                <label class="form-label mb-1" for="musicDurationDropdown">Service Duration Hours</label>
                <select id="musicDurationDropdown" class="form-select form-select-sm" onchange="selectMusicDuration(this.value)">
                  <option value="5" ${hrs <= 5 ? "selected" : ""}>Standard Event Slot (Up to 5 Hours — Base Rate)</option>
                  <option value="7" ${hrs > 5 && hrs <= 7 ? "selected" : ""}>Extended Party Slot (6 – 7 Hours, +15%)</option>
                  <option value="10" ${hrs > 7 ? "selected" : ""}>Full-Day Coverage (8 – 10 Hours, +30%)</option>
                </select>
              </div>
            </div>

            <!-- Itemized Instruments + Side-by-Side Instrument Payment -->
            <div id="musicInstrumentsList" class="pt-3 border-top border-secondary">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
                <div class="small fw-semibold text-cyan">${escapeHtml(activePkg.name)} — Instruments &amp; Individual Payment (${instruments.length} Items):</div>
                <span class="badge-ai">Instruments Total: ${formatMoney(totalPayable, cur)}</span>
              </div>
              <div class="row g-2">
                ${instruments.map((inst, idx) => {
                  const instPay = Math.round(Number(inst.payment || 0) * hrMult);
                  return `
                    <div class="col-md-6">
                      <div class="p-2 rounded-2 d-flex justify-content-between align-items-center gap-2 small" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                        <div>
                          <span class="text-cyan fw-bold">${idx + 1}.</span>
                          <span class="text-white fw-semibold">${escapeHtml(inst.name)}</span>
                          <div class="text-muted-custom" style="font-size:11.5px;">${escapeHtml(inst.category || "Audio Gear")}</div>
                        </div>
                        <span class="badge-cyan flex-shrink-0 fw-bold">${formatMoney(instPay, cur)}</span>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
          </div>

          <div class="row g-3 small mb-2">
            <div class="col-md-6">
              <div class="mb-2"><strong>Studio / Office Location:</strong> ${escapeHtml(inspectedMusic.studio_address || ev.location)}</div>
              <div class="mb-2"><strong>Entertainment Category:</strong> ${escapeHtml(inspectedMusic.entertainment_type)}</div>
              <div class="mb-2"><strong>Package Highlights:</strong> ${escapeHtml(inspectedMusic.description || "")}</div>
            </div>
            <div class="col-md-6">
              <div class="mb-2"><strong>Crew &amp; Setup Included:</strong> ${escapeHtml(inspectedMusic.crew_setup || "")}</div>
              <div class="mb-2"><strong>Service Hours:</strong> ${escapeHtml(inspectedMusic.service_hours || "09:00 AM – 11:30 PM")}</div>
              <div class="mb-2"><strong>Booking Lead Contact:</strong> ${escapeHtml(inspectedMusic.manager_name)} (${escapeHtml(inspectedMusic.phone_number)})</div>
            </div>
          </div>
        </div>

        <!-- Remaining 3 Music & Entertainment Partners -->
        <div id="remainingMusicSection" class="mb-3">
          <h6 class="fw-bold text-cyan mb-3">Remaining Music &amp; Entertainment Partners (${remainingMusic.length}) — Click to View Details</h6>
          <div class="cards-grid-3">
            ${remainingMusic.map((m) => renderMusicCard(m, false, "View Details & Select")).join("")}
          </div>
        </div>

        ${_stepFooterBar("music", "Complete Music & Continue →")}
      </div>
    `;
  }

  return `
    <div id="sec-music" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Section D • Music &amp; Entertainment</span>
          <h4 class="fw-bold mb-0">4 DJ, Live Band &amp; Sound Partners</h4>
          <div class="small text-muted-custom">Click any team below to inspect instruments, individual instrument payments, contact person &amp; phone number along with the remaining options.</div>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'music'}, 'Generated fresh DJ & entertainment picks!')">Regenerate Music</button>
      </div>

      <div class="p-3 rounded-3 mb-3" style="background:rgba(0,212,255,0.08);border:1px solid var(--border-glass);">
        <strong>AI Arrangement Recommendation:</strong> ${escapeHtml(md.arrangement_note || "")}
      </div>

      <div id="musicPartnersGrid" class="cards-grid-2 mb-4">
        ${opts.map((m) => renderMusicCard(m, m.id === savedSelMusic.id, "View Details & Select")).join("")}
      </div>

      <!-- Compare All 4 Music Teams & Contacts -->
      <div class="p-3 rounded-3 mb-2" style="background:#F4F8FE;border:1px solid var(--border-glass);">
        <h6 class="fw-bold text-cyan mb-2">Compare All 4 Music &amp; Entertainment Partners</h6>
        <div class="table-responsive">
          <table class="table-dark-glass">
            <thead>
              <tr><th>Music Team</th><th>Contact Manager</th><th>Phone Number</th><th>Est. Package Cost</th><th>Action</th></tr>
            </thead>
            <tbody>
              ${opts.map((m) => {
                const isSel = m.id === savedSelMusic.id;
                return `
                  <tr>
                    <td class="fw-semibold">${escapeHtml(m.name)}<div class="small text-muted-custom">${escapeHtml(m.entertainment_type)}</div></td>
                    <td>${escapeHtml(m.manager_name)}</td>
                    <td class="text-cyan">${escapeHtml(m.phone_number)}</td>
                    <td class="fw-bold">${formatMoney(m.estimated_cost, cur)}</td>
                    <td>
                      <button type="button" class="btn btn-sm ${isSel ? "btn-ai-primary" : "btn-ai-outline"}" onclick="selectMusicVendor('${escapeHtml(m.id)}')">View Details &amp; Select</button>
                    </td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>

      ${_stepFooterBar("music", "Complete Music & Continue →")}
    </div>
  `;
}

const DEFAULT_PHOTO_PARTNERS = [
  {
    id: "photo_1_0",
    name: "Lumiere Candid Studio",
    specialty: "Candid Storytelling & Highlight Reels",
    manager_name: "Arjun Malhotra",
    phone_number: "+91 98495 22180",
    email: "bookings@lumierecandid-demo.example",
    studio_address: "Jubilee Lens Loft",
    experience: "10+ Years Candid & Editorial Events",
    service_hours: "07:00 AM – 11:30 PM",
    crew_setup: "1 Lead Candid Photographer + 1 Reels Videographer",
    delivery_timeline: "48-Hour Preview + 10-Day Full Digital Gallery",
    rating: "Sample Partner ★ 4.8",
    description: "Natural candid moments, color-graded digital gallery, and vertical + widescreen highlight reels.",
    estimated_cost: 11000,
    packages: [
      { id: "photo_1_0_pkg_1", name: "Candid Stills & Fast Cloud Gallery", price: 8580, deliverables: [{ name: "Lead Candid DSLR Photographer (5 Hrs)", category: "Photography", payment: 3605 }, { name: "Sony Full-Frame Prime Lens Kit & Flash Rig", category: "Camera Gear", payment: 2060 }, { name: "250+ Edited High-Res Digital Photos", category: "Editing & Gallery", payment: 1885 }, { name: "48-Hour Cloud Link & Stage Portraits", category: "Delivery", payment: 1030 }] },
      { id: "photo_1_0_pkg_2", name: "Candid Photo + Highlight Reel (2 Crew)", price: 11000, deliverables: [{ name: "Lead Candid Photographer + Videographer", category: "2-Person Crew", payment: 3740 }, { name: "3-Minute Cinematic & Instagram Reels Cut", category: "Video Editing", payment: 2640 }, { name: "Full Digital Stills + Family Group Portraits", category: "Photography", payment: 2420 }, { name: "Gimbal Stabilizer + Ambient Fill Lights", category: "Gear", payment: 2200 }] },
      { id: "photo_1_0_pkg_3", name: "Signature Candid + Pre-Event & Photobook", price: 14520, deliverables: [{ name: "2 Candid Photographers + 1 Cinematographer", category: "3-Person Crew", payment: 4935 }, { name: "2-Hour Pre-Event Couple / Host Portrait Shoot", category: "Pre-Event", payment: 3195 }, { name: "4K Cinematic Teaser + 15-Min Feature Film", category: "Cinema Film", payment: 3485 }, { name: "40-Sheet Layflat Matte Printed Album Box", category: "Print Album", payment: 2905 }] },
    ],
  },
  {
    id: "photo_2_0",
    name: "CinePulse 4K Cinema & Drone",
    specialty: "4K Cinema Films, Gimbal Motion & Aerial Drone",
    manager_name: "Meera Krishnan",
    phone_number: "+91 97018 44910",
    email: "studio@cinepulse4k-demo.example",
    studio_address: "Banjara Film Square",
    experience: "12+ Years 4K Cinema & Aerial Productions",
    service_hours: "06:30 AM – 12:00 AM",
    crew_setup: "Cinema Cameraman + Drone Pilot + Candid Photographer",
    delivery_timeline: "72-Hour Teaser + 14-Day 4K Master Film",
    rating: "Sample Partner ★ 4.9",
    description: "4K multi-cam cinematography, DJI aerial drone shots, gimbal motion sequences & curated gallery.",
    estimated_cost: 12980,
    packages: [
      { id: "photo_2_0_pkg_1", name: "4K Event Teaser & Candid Stills Pack", price: 9680, deliverables: [{ name: "4K Mirrorless Cinema Camera + Gimbal Rig", category: "Cinema Gear", payment: 3095 }, { name: "1 Candid Photographer + 1 Videographer", category: "Crew", payment: 3290 }, { name: "Curated 3-Minute 4K Highlight Film", category: "Post-Production", payment: 1935 }, { name: "300+ Color-Toned Digital Photos", category: "Stills", payment: 1360 }] },
      { id: "photo_2_0_pkg_2", name: "4K Photo, Cinematic Video + Drone Package", price: 12980, deliverables: [{ name: "Dual 4K Cinema Cameras + Ronin Gimbal", category: "Cinema Rig", payment: 3635 }, { name: "Licensed Aerial Drone Operator & 4K Footage", category: "Drone Crew", payment: 3115 }, { name: "Candid + Traditional Photographer Duo", category: "Photography", payment: 3375 }, { name: "5-Min Teaser + Full Documentary Film + Cloud Drive", category: "Editing & Delivery", payment: 2855 }] },
      { id: "photo_2_0_pkg_3", name: "Grand Multi-Cam Broadcast + Same-Day Edit", price: 16500, deliverables: [{ name: "3 4K Cinema Cameras + Live LED Feed Sync", category: "Multi-Cam", payment: 4950 }, { name: "DJI Inspire / Mavic Pro Aerial Drone Coverage", category: "Aerial Drone", payment: 3300 }, { name: "Same-Day Reception Highlight Edit (90 Sec)", category: "Same-Day Edit", payment: 3300 }, { name: "2 Candid + 2 Traditional Photographers", category: "Photo Crew", payment: 2970 }, { name: "Luxury Hardcover Album + Custom USB Keepsake", category: "Deliverables", payment: 1980 }] },
    ],
  },
  {
    id: "photo_3_0",
    name: "SnapCraft Essential Moments",
    specialty: "Budget-Smart Stage Portraits & Quick Delivery",
    manager_name: "Deepak Verma",
    phone_number: "+91 99490 61735",
    email: "hello@snapcraftmoments-demo.example",
    studio_address: "Madhapur Portrait Hub",
    experience: "7+ Years Birthdays, Corporate & Parties",
    service_hours: "08:00 AM – 11:00 PM",
    crew_setup: "Dedicated DSLR Photographer + Assistant",
    delivery_timeline: "24-Hour Express Digital Link",
    rating: "Sample Partner ★ 4.6",
    description: "Crisp DSLR event coverage, instant QR cloud gallery sharing & reliable traditional stage portraits.",
    estimated_cost: 9350,
    packages: [
      { id: "photo_3_0_pkg_1", name: "Essential Digital Photography (4 Hours)", price: 6820, deliverables: [{ name: "Senior DSLR Photographer + Fast Zoom Lens", category: "Photography", payment: 3000 }, { name: "On-Camera TTL Flash & Diffuser Kit", category: "Lighting", payment: 1365 }, { name: "200+ Corrected Stage & Crowd Shots", category: "Editing", payment: 1500 }, { name: "24-Hour Express WhatsApp & Drive Link", category: "Delivery", payment: 955 }] },
      { id: "photo_3_0_pkg_2", name: "Photo + Traditional Full Video Coverage", price: 9350, deliverables: [{ name: "Traditional Photographer + HD Video Cameraman", category: "2-Person Crew", payment: 3555 }, { name: "Dedicated Softbox Studio Light on Stage", category: "Lighting", payment: 1685 }, { name: "Full-Length Event Video Edit (MP4)", category: "Video Edit", payment: 2430 }, { name: "350+ High-Resolution Digital Pictures", category: "Stills", payment: 1680 }] },
      { id: "photo_3_0_pkg_3", name: "Deluxe Party Photo + Instant Print Booth", price: 12320, deliverables: [{ name: "2 Photographers (Stage + Candid Crowd)", category: "Crew", payment: 3940 }, { name: "On-Site 4x6 Instant Photo Print Counter (150 Prints)", category: "Print Booth", payment: 3695 }, { name: "Full HD Highlight Video + Raw Footage", category: "Video", payment: 2710 }, { name: "Custom Branded Digital Event Frames", category: "Extras", payment: 1975 }] },
    ],
  },
  {
    id: "photo_4_0",
    name: "Royal Frame Wedding Documentary",
    specialty: "Traditional + Candid + Luxury Printed Albums",
    manager_name: "Kavya Reddy",
    phone_number: "+91 98854 30912",
    email: "concierge@royalframewed-demo.example",
    studio_address: "Film Nagar Heritage Gallery",
    experience: "14+ Years Luxury Weddings & Milestones",
    service_hours: "06:00 AM – 11:30 PM",
    crew_setup: "4-Member Documentary, Candid & Album Design Crew",
    delivery_timeline: "5-Day First Look + 20-Day Master Album",
    rating: "Sample Partner ★ 4.9",
    description: "Timeless heirloom albums, dual traditional + candid lenses, family portrait direction & documentary cinema.",
    estimated_cost: 13640,
    packages: [
      { id: "photo_4_0_pkg_1", name: "Heritage Portrait & Ceremony Pack", price: 9900, deliverables: [{ name: "Traditional Photographer + Candid Assistant", category: "Crew", payment: 3565 }, { name: "Dual-Light Portrait Backdrop & Umbrella Kit", category: "Studio Lighting", payment: 2180 }, { name: "25-Sheet Classic Printed Photobook", category: "Album", payment: 2575 }, { name: "400+ Color-Graded Stills Online", category: "Digital", payment: 1580 }] },
      { id: "photo_4_0_pkg_2", name: "Royal Candid, Cinema & Designer Album", price: 13640, deliverables: [{ name: "Lead Candid + Traditional + 4K Cinematographer", category: "3-Person Crew", payment: 4640 }, { name: "50-Sheet Handcrafted Leatherette Album", category: "Heirloom Album", payment: 3275 }, { name: "Cinema Story Film + Teaser Trailer", category: "Video Production", payment: 3275 }, { name: "LED Key Lighting + Audio Lapel Recorders", category: "Audio/Light", payment: 2450 }] },
      { id: "photo_4_0_pkg_3", name: "Emperor Multi-Day Documentary Suite", price: 17380, deliverables: [{ name: "5-Crew Suite (2 Candid, 1 Trad, 1 Cinema, 1 Drone)", category: "Full Crew", payment: 6255 }, { name: "2 Premium 60-Sheet Crystal Albums + Parent Mini Books", category: "Luxury Albums", payment: 4520 }, { name: "Feature Wedding Film + 3 Reels + Drone Cut", category: "Cinema Suite", payment: 4170 }, { name: "Dedicated On-Site Pose & Family Director", category: "Direction", payment: 2435 }] },
    ],
  },
];

function renderPhotoSection(p, ev, cur) {
  const pd = p.photography_data || {};
  const rawOpts = Array.isArray(pd.options) ? pd.options : [];
  const opts = (rawOpts.length >= 4 && rawOpts.every((ph) => ph.manager_name && Array.isArray(ph.packages) && ph.packages.length))
    ? rawOpts
    : DEFAULT_PHOTO_PARTNERS.map((ph) => {
        const matchExisting = rawOpts.find((x) => x.id === ph.id || (x.name && x.name.includes(ph.name.split(" ")[0])));
        return {
          ...ph,
          name: (matchExisting && matchExisting.name) || `${ph.name} (${ev.location || "Hyderabad"})`,
          studio_address: `${ph.studio_address}, ${ev.location || "Hyderabad"}`,
        };
      });
  const savedSelPhoto = opts.find((ph) => ph.id === pd.selected_id) || opts[0];
  const inspectedPhoto = _activePhotoDetailsId
    ? (opts.find((ph) => ph.id === _activePhotoDetailsId) || savedSelPhoto)
    : null;
  const hrs = Number(pd.duration_hours || 5);
  const hrMult = hrs <= 5 ? 1.0 : (hrs <= 8 ? 1.15 : 1.30);

  const renderPhotoCard = (ph, isSavedSel, btnLabel) => `
    <div class="glass-card glass-card-hover p-3 p-md-4 d-flex flex-column" role="button" tabindex="0" data-photo-id="${escapeHtml(ph.id)}" onclick="selectPhotoVendor('${escapeHtml(ph.id)}')" style="cursor:pointer;border-color:${isSavedSel ? "#00d4ff" : "var(--border-glass)"};background:${isSavedSel ? "rgba(0,212,255,0.10)" : ""};">
      <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
        <div>
          <h5 class="fw-bold mb-1 text-white">${escapeHtml(ph.name)}</h5>
          <div class="small text-cyan">${escapeHtml(ph.specialty || ph.package_name || "")}</div>
        </div>
        <span class="${isSavedSel ? "status-pill status-Completed" : "badge-demo"}">${isSavedSel ? "✓ Selected" : escapeHtml(ph.rating || "Sample Partner")}</span>
      </div>
      <div class="small text-muted-custom mb-2">${escapeHtml(ph.description)}</div>
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mt-auto pt-2 border-top border-secondary">
        <div>
          <div class="fw-bold text-white fs-5">${formatMoney(ph.estimated_cost, cur)}</div>
          <div class="small text-cyan">${escapeHtml(ph.manager_name)} • ${(ph.packages || []).length} Packages</div>
        </div>
        <button type="button" class="btn btn-sm ${isSavedSel ? "btn-ai-primary" : "btn-ai-outline"}">${btnLabel}</button>
      </div>
    </div>
  `;

  if (inspectedPhoto) {
    const pkgs = inspectedPhoto.packages || [];
    const activePkg = pkgs.find((pk) => pk.id === pd.selected_package_id) || pkgs[1] || pkgs[0] || { id: "", name: inspectedPhoto.package_name || "Photography Package", price: inspectedPhoto.estimated_cost, deliverables: [] };
    const basePkgTotal = Number(activePkg.price || inspectedPhoto.estimated_cost || 0);
    const totalPayable = Math.round(basePkgTotal * hrMult);
    const deliverables = Array.isArray(activePkg.deliverables) ? activePkg.deliverables : [];
    const remainingPhoto = opts.filter((ph) => ph.id !== inspectedPhoto.id);

    return `
      <div id="sec-photography" class="glass-card p-4 mb-4">
        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
          <div>
            <span class="badge-cyan mb-1 d-inline-block">Section E • Photography &amp; Videography</span>
            <h4 class="fw-bold mb-0">${escapeHtml(inspectedPhoto.name)} — Studio &amp; Deliverables Details</h4>
          </div>
          <button type="button" class="btn-ai-outline btn-sm" onclick="closePhotoDetailsView()">← View All 4 Studios</button>
        </div>

        <!-- Fresh Dedicated Details View for Clicked Photography Studio -->
        <div id="selectedPhotoDetailsPanel" class="p-3 p-md-4 rounded-3 mb-4" style="background:#F4F8FE;border:1px solid #00d4ff;box-shadow:0 0 24px rgba(0,212,255,0.14);">
          <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
            <div>
              <span class="status-pill status-Completed mb-1 d-inline-block">✓ Selected Photography &amp; Cinema Studio</span>
              <h4 class="fw-bold text-white mb-0">${escapeHtml(inspectedPhoto.name)}</h4>
            </div>
            <span class="badge-cyan">${escapeHtml(inspectedPhoto.rating || "Sample Partner")}</span>
          </div>

          <div class="row g-3 mb-3">
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Lead Manager / Photographer</div>
                <div id="photoDetailManager" class="fw-bold text-white fs-5 mt-1">${escapeHtml(inspectedPhoto.manager_name)}</div>
                <div class="small text-cyan mt-1">${escapeHtml(inspectedPhoto.experience || "Event Photography Studio")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Phone Number</div>
                <div class="d-flex align-items-center justify-content-between gap-2 mt-1">
                  <span id="photoDetailPhone" class="fw-bold text-cyan fs-5">${escapeHtml(inspectedPhoto.phone_number)}</span>
                  <button type="button" class="btn-ai-outline btn-sm py-1 px-2" style="min-height:28px;font-size:12px !important;" onclick="copyCatererPhone('${escapeHtml(inspectedPhoto.phone_number)}')">Copy</button>
                </div>
                <div class="small text-muted-custom mt-1">Email: ${escapeHtml(inspectedPhoto.email || "")}</div>
              </div>
            </div>
            <div class="col-md-4">
              <div class="p-3 rounded-3 h-100" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                <div class="small text-muted-custom">Total Package Payment (${hrs} Hrs)</div>
                <div id="photoDetailTotalCost" class="fw-bold text-white fs-4 mt-1">${formatMoney(totalPayable, cur)}</div>
                <div class="small text-cyan mt-1">${escapeHtml(activePkg.name)}</div>
              </div>
            </div>
          </div>

          <!-- Package Dropdown + Coverage Duration Selector + Instant Deliverables Payment Breakdown -->
          <div class="p-3 rounded-3 mb-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.4);">
            <h6 class="fw-bold text-cyan mb-3">Select Photography &amp; Video Package + Coverage Hours</h6>
            <div class="row g-3 align-items-end mb-3">
              <div class="col-md-7">
                <label class="form-label mb-1" for="photoPackageDropdown">Select Studio Package (Deliverables &amp; Total Payment)</label>
                <select id="photoPackageDropdown" class="form-select form-select-sm" onchange="selectPhotoPackage(this.value)">
                  ${pkgs.map((pk) => `
                    <option value="${escapeHtml(pk.id)}" ${pk.id === activePkg.id ? "selected" : ""}>
                      ${escapeHtml(pk.name)} — ${formatMoney(pk.price, cur)} (${(pk.deliverables || []).length} Deliverables)
                    </option>
                  `).join("")}
                </select>
              </div>
              <div class="col-md-5">
                <label class="form-label mb-1" for="photoDurationDropdown">Coverage Duration Hours</label>
                <select id="photoDurationDropdown" class="form-select form-select-sm" onchange="selectPhotoDuration(this.value)">
                  <option value="5" ${hrs <= 5 ? "selected" : ""}>Standard Event Coverage (Up to 5 Hours — Base Rate)</option>
                  <option value="8" ${hrs > 5 && hrs <= 8 ? "selected" : ""}>Extended Coverage (6 – 8 Hours, +15%)</option>
                  <option value="12" ${hrs > 8 ? "selected" : ""}>Full-Day Coverage (Up to 12 Hours, +30%)</option>
                </select>
              </div>
            </div>

            <!-- Itemized Deliverables + Side-by-Side Payment -->
            <div id="photoDeliverablesList" class="pt-3 border-top border-secondary">
              <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
                <div class="small fw-semibold text-cyan">${escapeHtml(activePkg.name)} — Deliverables &amp; Itemized Payment (${deliverables.length} Items):</div>
                <span class="badge-ai">Package Total: ${formatMoney(totalPayable, cur)}</span>
              </div>
              <div class="row g-2">
                ${deliverables.map((deliv, idx) => {
                  const itemPay = Math.round(Number(deliv.payment || 0) * hrMult);
                  return `
                    <div class="col-md-6">
                      <div class="p-2 rounded-2 d-flex justify-content-between align-items-center gap-2 small" style="background:#F4F8FE;border:1px solid var(--border-glass);">
                        <div>
                          <span class="text-cyan fw-bold">${idx + 1}.</span>
                          <span class="text-white fw-semibold">${escapeHtml(deliv.name)}</span>
                          <div class="text-muted-custom" style="font-size:11.5px;">${escapeHtml(deliv.category || "Media")}</div>
                        </div>
                        <span class="badge-cyan flex-shrink-0 fw-bold">${formatMoney(itemPay, cur)}</span>
                      </div>
                    </div>
                  `;
                }).join("")}
              </div>
            </div>
          </div>

          <div class="row g-3 small mb-2">
            <div class="col-md-6">
              <div class="mb-2"><strong>Studio Location:</strong> ${escapeHtml(inspectedPhoto.studio_address || ev.location)}</div>
              <div class="mb-2"><strong>Specialty:</strong> ${escapeHtml(inspectedPhoto.specialty || "")}</div>
              <div class="mb-2"><strong>Package Highlights:</strong> ${escapeHtml(inspectedPhoto.description || "")}</div>
            </div>
            <div class="col-md-6">
              <div class="mb-2"><strong>Crew Included:</strong> ${escapeHtml(inspectedPhoto.crew_setup || "")}</div>
              <div class="mb-2"><strong>Delivery Timeline:</strong> ${escapeHtml(inspectedPhoto.delivery_timeline || "")}</div>
              <div class="mb-2"><strong>Booking Contact:</strong> ${escapeHtml(inspectedPhoto.manager_name)} (${escapeHtml(inspectedPhoto.phone_number)})</div>
            </div>
          </div>
        </div>

        <!-- Remaining 3 Photography Studios -->
        <div id="remainingPhotoSection" class="mb-3">
          <h6 class="fw-bold text-cyan mb-3">Remaining Photography &amp; Videography Studios (${remainingPhoto.length}) — Click to View Details</h6>
          <div class="cards-grid-3">
            ${remainingPhoto.map((ph) => renderPhotoCard(ph, false, "View Details & Select")).join("")}
          </div>
        </div>

        ${_stepFooterBar("photography", "Complete Photography & Continue →")}
      </div>
    `;
  }

  return `
    <div id="sec-photography" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Section E • Photography &amp; Videography</span>
          <h4 class="fw-bold mb-0">4 Photography &amp; Cinema Studio Partners</h4>
          <div class="small text-muted-custom">Click any studio below to inspect camera packages, itemized deliverable payments, lead photographer &amp; phone number along with the remaining studios.</div>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'photography'}, 'Generated new photography packages!')">Regenerate Photography</button>
      </div>

      <div id="photoPartnersGrid" class="cards-grid-2 mb-4">
        ${opts.map((ph) => renderPhotoCard(ph, ph.id === savedSelPhoto.id, "View Details & Select")).join("")}
      </div>

      <!-- Compare All 4 Photography Studios -->
      <div class="p-3 rounded-3 mb-2" style="background:#F4F8FE;border:1px solid var(--border-glass);">
        <h6 class="fw-bold text-cyan mb-2">Compare All 4 Photography &amp; Videography Studios</h6>
        <div class="table-responsive">
          <table class="table-dark-glass">
            <thead>
              <tr><th>Studio Name</th><th>Lead Manager</th><th>Phone Number</th><th>Est. Package Cost</th><th>Action</th></tr>
            </thead>
            <tbody>
              ${opts.map((ph) => {
                const isSel = ph.id === savedSelPhoto.id;
                return `
                  <tr>
                    <td class="fw-semibold">${escapeHtml(ph.name)}<div class="small text-muted-custom">${escapeHtml(ph.specialty || ph.package_name || "")}</div></td>
                    <td>${escapeHtml(ph.manager_name)}</td>
                    <td class="text-cyan">${escapeHtml(ph.phone_number)}</td>
                    <td class="fw-bold">${formatMoney(ph.estimated_cost, cur)}</td>
                    <td>
                      <button type="button" class="btn btn-sm ${isSel ? "btn-ai-primary" : "btn-ai-outline"}" onclick="selectPhotoVendor('${escapeHtml(ph.id)}')">View Details &amp; Select</button>
                    </td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>
        </div>
      </div>

      ${_stepFooterBar("photography", "Complete Photography & Continue →")}
    </div>
  `;
}

function round2(n) {
  return Math.round(Number(n || 0) * 100) / 100;
}

function renderFinalSummarySection(p, ev, cur) {
  const b = p.budget_summary || {};
  const totalBudget = Number(b.total_budget ?? ev.budget ?? 0);
  const estTotal = Number(b.total_estimated_cost ?? 0);
  const remainingEst = round2(totalBudget - estTotal);
  const utilPct = Number(b.utilization_percent ?? (totalBudget > 0 ? Math.round((estTotal / totalBudget) * 1000) / 10 : 0));
  const payStatus = normalizePaymentStatus(ev.payment_status || ev.order_status || "Unpaid");
  const cats = b.categories || [];
  const svcs = new Set(p.selected_services || []);
  const pickSel = (sec) => {
    const opts = (sec && sec.options) || [];
    return opts.find((o) => o.id === sec.selected_id) || opts[0] || null;
  };
  const vSel = svcs.has("venue") ? pickSel(p.venue_data) : null;
  const fSel = svcs.has("food") ? pickSel(p.food_data) : null;
  const dSel = svcs.has("decoration") ? pickSel(p.decoration_data) : null;
  const mSel = svcs.has("music") ? pickSel(p.music_data) : null;
  const pSel = svcs.has("photography") ? pickSel(p.photography_data) : null;
  const ex = p.extracted_summary || {};
  const addonsData = ex.addons_data || {};
  const addonRows = (ex.additional_services_estimates || []).map((a) => {
    const sec = addonsData[a.key] || {};
    const sel = pickSel(sec);
    return { label: a.label, name: sel ? sel.name : a.detail, cost: sel ? sel.estimated_cost : a.estimated_cost };
  });

  const vendorListHtml = [
    vSel ? `<li><strong>Venue:</strong> ${escapeHtml(vSel.name)} — ${formatMoney(vSel.estimated_price, cur)} <span class="text-muted-custom small">(Estimated • ${escapeHtml(vSel.contact_info)})</span></li>` : "",
    svcs.has("food") && p.food_data ? `<li><strong>Food &amp; Catering:</strong> ${escapeHtml(fSel ? fSel.name : "Restaurant Catering")}${fSel ? ` (Manager: ${escapeHtml(fSel.manager_name)}, ${escapeHtml(fSel.phone_number)})` : ""} — ${formatMoney(p.food_data.estimated_cost || (fSel && fSel.estimated_cost) || 0, cur)} <span class="text-muted-custom small">(Estimated)</span></li>` : "",
    dSel ? `<li><strong>Tent House &amp; Decoration:</strong> ${escapeHtml(dSel.name)} | Stage: ${escapeHtml((p.decoration_data || {}).selected_stage)} — ${formatMoney(dSel.estimated_cost, cur)} <span class="text-muted-custom small">(Estimated)</span></li>` : "",
    mSel ? `<li><strong>Music &amp; Entertainment:</strong> ${escapeHtml(mSel.name)}${p.music_data && p.music_data.selected_package_name ? ` — ${escapeHtml(p.music_data.selected_package_name)}` : ""}${mSel.manager_name ? ` (Manager: ${escapeHtml(mSel.manager_name)}, ${escapeHtml(mSel.phone_number || "")})` : ""} — ${formatMoney((p.music_data && p.music_data.estimated_cost) || mSel.estimated_cost, cur)} <span class="text-muted-custom small">(Estimated)</span></li>` : "",
    pSel ? `<li><strong>Photography &amp; Video:</strong> ${escapeHtml(pSel.name)}${p.photography_data && p.photography_data.selected_package_name ? ` — ${escapeHtml(p.photography_data.selected_package_name)}` : ""}${pSel.manager_name ? ` (Manager: ${escapeHtml(pSel.manager_name)}, ${escapeHtml(pSel.phone_number || "")})` : ""} — ${formatMoney((p.photography_data && p.photography_data.estimated_cost) || pSel.estimated_cost, cur)} <span class="text-muted-custom small">(Estimated)</span></li>` : "",
    ...addonRows.map((ar) => `<li><strong>${escapeHtml(ar.label)}:</strong> ${escapeHtml(ar.name)} — ${formatMoney(ar.cost, cur)} <span class="text-muted-custom small">(Estimated)</span></li>`),
  ].filter(Boolean).join("");

  return `
    <div id="sec-final" class="glass-card p-4 mb-4" style="border-color:rgba(6,182,212,0.45);">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Complete Event Plan</span>
          <h4 class="fw-bold mb-0">${escapeHtml(ev.title)} — Complete Event Plan</h4>
          <div class="small text-muted-custom">${escapeHtml(ev.event_type)} • ${escapeHtml(ev.event_date)} • ${escapeHtml(formatTime12h(ev.event_time))} • ${escapeHtml(ev.location)} • ${ev.attendees} guests • Theme: ${escapeHtml(ex.decoration_theme || "Modern")}</div>
        </div>
        <div class="d-flex flex-wrap gap-2 align-items-center">
          <span class="status-pill ${paymentPillClass(payStatus)}">Payment: ${escapeHtml(payStatus)}</span>
          <button type="button" class="btn-ai-outline btn-sm" onclick="downloadCompleteEventPdf(${ev.id})">Download PDF</button>
          <button type="button" class="btn-ai-primary" onclick="completePlanAndGoToPayment(${ev.id})">${payStatus === "Fully Paid" ? "View Receipt →" : "Confirm Plan &amp; Pay Full Amount →"}</button>
        </div>
      </div>

      <!-- Plan Estimate KPIs (Estimated Only) -->
      <div class="kpi-grid mb-4">
        <div class="glass-card kpi-card">
          <div class="text-muted-custom small">Total Event Budget</div>
          <div class="kpi-value text-cyan">${formatMoney(totalBudget, cur)}</div>
        </div>
        <div class="glass-card kpi-card">
          <div class="text-muted-custom small">Final Estimated Plan Cost</div>
          <div class="kpi-value">${formatMoney(estTotal, cur)}</div>
        </div>
        <div class="glass-card kpi-card">
          <div class="text-muted-custom small">Remaining Estimated Budget</div>
          <div class="kpi-value" style="color:${remainingEst < 0 ? "#DC2626" : "#16A34A"};">${formatMoney(remainingEst, cur)}</div>
        </div>
        <div class="glass-card kpi-card">
          <div class="text-muted-custom small">Estimated Budget Utilization</div>
          <div class="kpi-value text-purple">${utilPct}%</div>
        </div>
      </div>

      <!-- Selected Services & Category-Wise Breakdown -->
      <div class="dashboard-bottom-grid mb-4">
        <div class="p-3 p-md-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h6 class="fw-bold text-cyan mb-2">Selected Services &amp; Vendors</h6>
          <ul class="ps-3 mb-0 d-flex flex-column gap-2">
            ${vendorListHtml || `<li>Core event profile configured cleanly within budget.</li>`}
          </ul>
        </div>
        <div class="p-3 p-md-4 rounded-3" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <h6 class="fw-bold text-cyan mb-2">Category-Wise Estimated Cost Breakdown</h6>
          <div class="table-responsive">
            <table class="table-dark-glass">
              <thead><tr><th>Category</th><th>Vendor</th><th>Estimated Cost</th><th>Share</th></tr></thead>
              <tbody>
                ${cats.length ? cats.map((c) => `
                  <tr>
                    <td class="fw-semibold">${escapeHtml(c.name)}</td>
                    <td class="small text-muted-custom">${escapeHtml(c.vendor_name || "Selected")}</td>
                    <td class="text-cyan fw-bold">${formatMoney(c.estimated_cost, cur)}</td>
                    <td>${c.percentage_of_budget ?? 0}%</td>
                  </tr>
                `).join("") : `<tr><td colspan="4" class="text-muted-custom small">No active services selected yet.</td></tr>`}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      <div class="small text-muted-custom mb-3">${escapeHtml(b.price_disclaimer || "Estimated figures represent AI planning quotes and are tracked separately from actual verified payments below.")}</div>

      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 pt-3 border-top border-secondary">
        <span class="small text-muted-custom">Confirm your event plan to proceed to single-transaction full payment (${formatMoney(estTotal, cur)}).</span>
        <div class="d-flex gap-2 flex-wrap">
          <button type="button" class="btn-ai-outline btn-sm" onclick="downloadCompleteEventPdf(${ev.id})">Download Complete PDF</button>
          <button type="button" class="btn-ai-primary" onclick="completePlanAndGoToPayment(${ev.id})">${payStatus === "Fully Paid" ? "View Official Receipt →" : "Confirm Plan &amp; Proceed to Payment →"}</button>
        </div>
      </div>
    </div>
  `;
}

function _stepFooterBar(stepKey, btnLabel) {
  return `
    <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mt-4 pt-3 border-top border-secondary">
      <a href="/create-event" class="btn-ai-outline btn-sm">← Edit Yes/No Requirements</a>
      <button type="button" class="btn-ai-primary" onclick="completeWorkflowStep('${escapeHtml(stepKey)}')">
        ${escapeHtml(btnLabel)}
      </button>
    </div>
  `;
}

function _renderPriceCompareStrip(opts, selectedId, cur, sectionTitle) {
  if (!opts || opts.length < 2) return "";
  return `
    <div class="p-3 rounded-3 mt-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
      <h6 class="fw-bold text-cyan mb-2">Compare ${escapeHtml(sectionTitle)} Prices</h6>
      <div class="table-responsive">
        <table class="table-dark-glass">
          <thead><tr><th>Vendor / Package</th><th>Estimated Cost</th><th>Rating / Status</th><th>Status</th></tr></thead>
          <tbody>
            ${opts.map((o) => `
              <tr>
                <td class="fw-semibold">${escapeHtml(o.name)}</td>
                <td class="text-cyan fw-bold">${formatMoney(o.estimated_cost || o.estimated_price || 0, cur)}</td>
                <td class="small text-muted-custom">${escapeHtml(o.rating || "Sample Estimate")}</td>
                <td>${o.id === selectedId ? `<span class="status-pill status-Completed">Selected</span>` : `<span class="small text-muted-custom">Available</span>`}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function _getEventServiceEnabledMap(p) {
  const coreSet = new Set((p && p.selected_services) || []);
  const ex = (p && p.extracted_summary) || {};
  const addSet = new Set((ex.additional_services_estimates || []).map((a) => String(a.key || "").replace(/^add_/, "")));
  const map = {};
  WORKFLOW_SERVICE_DEFS.forEach((def) => {
    map[def.key] = def.kind === "core" ? coreSet.has(def.key) : addSet.has(def.key);
  });
  return map;
}

function _renderServiceDecisionsMatrix(p, compact = false) {
  const enabledMap = _getEventServiceEnabledMap(p);
  const yesCount = Object.values(enabledMap).filter(Boolean).length;
  const domId = compact ? "stepperServiceYesNoMatrix" : "eventDetailsServiceYesNoMatrix";
  return `
    <div id="${domId}" class="p-3 rounded-3 mb-3" style="background:#F4F8FE;border:1px solid rgba(0,212,255,0.34);">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
        <div>
          <span class="fw-bold text-cyan">${compact ? "Customize Workflow Services (YES / NO)" : "Required Event Services (YES / NO)"}</span>
          <span class="small text-muted-custom ms-2">Turning any service YES or NO updates this single workflow immediately without page refresh.</span>
        </div>
        <span class="badge-cyan">${yesCount} Services Selected (YES)</span>
      </div>
      <div class="row g-2">
        ${WORKFLOW_SERVICE_DEFS.map((svc) => {
          const isYes = Boolean(enabledMap[svc.key]);
          return `
            <div class="col-md-6 col-lg-4">
              <div class="p-2 rounded-3 d-flex justify-content-between align-items-center gap-2" style="background:#F4F8FE;border:1px solid ${isYes ? "rgba(0,212,255,0.45)" : "var(--border-glass)"};">
                <span class="small fw-semibold ${isYes ? "text-white" : "text-muted-custom"}">${escapeHtml(svc.label)}</span>
                <div class="btn-group btn-group-sm" role="group" aria-label="${escapeHtml(svc.label)} YES or NO">
                  <button type="button" class="btn btn-sm ${isYes ? "btn-ai-primary" : "btn-ai-outline"}" onclick="toggleWorkflowServiceDecision('${svc.key}', true)">YES</button>
                  <button type="button" class="btn btn-sm ${!isYes ? "btn-danger" : "btn-ai-outline"}" onclick="toggleWorkflowServiceDecision('${svc.key}', false)">NO</button>
                </div>
              </div>
            </div>
          `;
        }).join("")}
      </div>
    </div>
  `;
}

function renderEventDetailsPage(p, ev, cur) {
  const ex = p.extracted_summary || {};
  return `
    <div id="sec-event-details" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Step 1 • Event Details</span>
          <h4 class="fw-bold mb-0">${escapeHtml(ev.title)} (${escapeHtml(ev.event_type)})</h4>
        </div>
        <span class="status-pill status-Completed">✓ Details Saved</span>
      </div>

      <div class="row g-3 mb-4">
        <div class="col-md-4"><label class="form-label">Event Name</label><input id="edTitle" type="text" class="form-control form-control-sm" value="${escapeHtml(ev.title)}" /></div>
        <div class="col-md-4"><label class="form-label">Event Category</label><input type="text" class="form-control form-control-sm" value="${escapeHtml(ev.event_type)}" readonly /></div>
        <div class="col-md-4"><label class="form-label">City / Location</label><input id="edLocation" type="text" class="form-control form-control-sm" value="${escapeHtml(ev.location)}" /></div>
        <div class="col-md-3"><label class="form-label">Event Date</label><input id="edDate" type="date" class="form-control form-control-sm" value="${escapeHtml(ev.event_date || "")}" /></div>
        <div class="col-md-3"><label class="form-label">Start Time (12h)</label><input id="edTime" type="text" class="form-control form-control-sm" value="${escapeHtml(formatTime12h(ev.event_time))}" /></div>
        <div class="col-md-3"><label class="form-label">Guest Count</label><input id="edAttendees" type="number" min="1" class="form-control form-control-sm" value="${ev.attendees}" /></div>
        <div class="col-md-3"><label class="form-label">Total Budget (${cur})</label><input id="edBudget" type="number" min="100" max="10000000" class="form-control form-control-sm" value="${Math.round(ev.budget)}" /></div>
        <div class="col-md-12"><label class="form-label">Selected Theme</label><input id="edTheme" type="text" class="form-control form-control-sm" value="${escapeHtml(ex.decoration_theme || "Modern")}" /></div>
      </div>

      ${_renderServiceDecisionsMatrix(p, false)}

      <div class="d-flex justify-content-between flex-wrap gap-2">
        <a href="/create-event" class="btn-ai-outline btn-sm">← Create Another Event</a>
        <button type="button" class="btn-ai-primary" onclick="saveEventDetailsStep()">Save Details &amp; Go to Next Step →</button>
      </div>
    </div>
  `;
}

function renderSingleAddonPage(addKey, p, ev, cur) {
  const ex = p.extracted_summary || {};
  const addonsData = ex.addons_data || {};
  const sec = addonsData[addKey];
  if (!sec) return "";
  const opts = sec.options || [];

  return `
    <div id="sec-${escapeHtml(addKey)}" class="glass-card p-4 mb-4">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">Customized Service • ${escapeHtml(ev.event_type)}</span>
          <h4 class="fw-bold mb-0">${escapeHtml(sec.label)}</h4>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="customizePlan({regenerate_section:'${escapeHtml(addKey)}'}, 'Generated fresh vendor options!')">
          <i data-lucide="refresh-cw" style="width:15px;"></i> Regenerate Options
        </button>
      </div>

      <div class="cards-grid-3 mb-3">
        ${opts.map((o) => {
          const isSel = o.id === sec.selected_id;
          return `
            <div class="glass-card p-3 p-md-4 d-flex flex-column" style="border-color:${isSel ? "#00d4ff" : "var(--border-glass)"};">
              <div class="d-flex justify-content-between align-items-center mb-2">
                <span class="${isSel ? "status-pill status-Completed" : "badge-demo"}">${isSel ? "✓ Selected" : "Sample Estimate"}</span>
                <span class="small text-cyan">${escapeHtml(o.rating || "")}</span>
              </div>
              <h5 class="fw-bold mb-1">${escapeHtml(o.name)}</h5>
              <div class="small text-cyan mb-1">${escapeHtml(o.package_name)}</div>
              <div class="small text-muted-custom mb-2">${escapeHtml(o.description)}</div>
              <div class="fs-5 fw-bold text-white mb-1">${formatMoney(o.estimated_cost, cur)} <span class="small text-muted-custom">(~${formatMoney(o.per_guest_estimate, cur)}/guest)</span></div>
              <div class="small text-muted-custom mb-3">Contact: ${escapeHtml(o.contact_info)}</div>
              <button type="button" class="btn ${isSel ? "btn-ai-primary" : "btn-ai-outline"} btn-sm mt-auto" onclick="customizePlan({select_addon_vendor:{addon_key:'${escapeHtml(addKey)}',vendor_id:'${escapeHtml(o.id)}'}}, 'Vendor selected for ${escapeHtml(sec.label)}!')">${isSel ? "✓ Selected Vendor" : "Select Vendor"}</button>
            </div>
          `;
        }).join("")}
      </div>

      ${_renderPriceCompareStrip(opts, sec.selected_id, cur, sec.label)}
      ${_stepFooterBar(addKey, `Complete ${sec.label} & Continue →`)}
    </div>
  `;
}

function _buildFallbackWorkflowSteps(p) {
  const activeServices = p.selected_services || [];
  const adds = ((p.extracted_summary || {}).additional_services_estimates) || [];
  const labels = {
    venue: "Venue",
    food: "Food & Catering",
    decoration: "Tent House & Decoration",
    music: "Music & Entertainment",
    photography: "Photography & Video",
  };
  const steps = [{ key: "event_details", label: "Event Details", status: "completed" }];
  ["venue", "food", "decoration", "music", "photography"].forEach((k) => {
    if (activeServices.includes(k)) steps.push({ key: k, label: labels[k], status: "pending" });
  });
  adds.forEach((a) => steps.push({ key: a.key, label: a.label, status: "pending" }));
  steps.push({ key: "review_booking", label: "Final Event Plan", status: "pending" });
  const firstKey = steps.length > 1 ? steps[1].key : "review_booking";
  const st = steps.find((x) => x.key === firstKey);
  if (st) st.status = "current";
  return { steps, current_step_key: firstKey };
}

function _renderStepSectionHtml(stepKey, p, ev, cur, activeServices) {
  if (stepKey === "event_details") return renderEventDetailsPage(p, ev, cur);
  if (stepKey === "venue" && activeServices.has("venue")) return renderVenueSection(p, ev, cur);
  if (stepKey === "food" && activeServices.has("food")) return renderFoodSection(p, ev, cur);
  if (stepKey === "decoration" && activeServices.has("decoration")) return renderDecorationSection(p, ev, cur);
  if (stepKey === "music" && activeServices.has("music")) return renderMusicSection(p, ev, cur);
  if (stepKey === "photography" && activeServices.has("photography")) return renderPhotoSection(p, ev, cur);
  if (stepKey.startsWith("add_")) return renderSingleAddonPage(stepKey, p, ev, cur);
  if (stepKey === "review_booking") {
    return renderFinalSummarySection(p, ev, cur);
  }
  return "";
}

function renderPlannerWorkspace() {
  const root = document.getElementById("aiPlannerWorkspaceHost");
  if (!root || !_workspaceData || !_workspaceData.event) return;

  const ev = _workspaceData.event;
  const p = _workspaceData.planner;
  const cur = ev.currency || "INR";
  const ex = p.extracted_summary || {};
  const wf = (ex.workflow_progress && Array.isArray(ex.workflow_progress.steps))
    ? ex.workflow_progress
    : _buildFallbackWorkflowSteps(p);

  const steps = wf.steps || [];
  const budgetInfo = p.budget_summary || {};
  const estTotal = Number(budgetInfo.total_estimated_cost || 0);
  const maxBudget = Number(budgetInfo.total_budget || ev.budget || 0);
  const isOverBudget = Boolean(budgetInfo.is_over_budget);
  const currentKey = wf.current_step_key || (steps[1] ? steps[1].key : "review_booking");
  const activeServices = new Set(p.selected_services || []);
  const completedCount = steps.filter((s) => s.status === "completed").length;
  const progressPct = Math.round((completedCount / Math.max(steps.length, 1)) * 100);
  const yesServicesCount = Math.max(0, steps.length - 2);

  // Render ONLY the currently selected/active step below the single unified top stepper
  // (never re-displaying Event Details or other unselected steps unless that tab is clicked)
  const activeIdx = Math.max(0, steps.findIndex((s) => s.key === currentKey));
  const activeStep = steps[activeIdx] || steps[0];
  const _stepDisplayLabel = (st) => (st && st.key === "review_booking" ? "Final Event Plan" : (st && st.label) || "");
  const activeInner = activeStep ? _renderStepSectionHtml(activeStep.key, p, ev, cur, activeServices) : "";
  const isActiveDone = activeStep && activeStep.status === "completed";
  const isActiveCur = activeStep && activeStep.key === currentKey && !isActiveDone;
  const activeStatusLabel = isActiveDone ? "✓ Completed" : (isActiveCur ? "● In Progress" : "○ Pending");
  const activeStatusClass = isActiveDone ? "status-pill status-Completed" : (isActiveCur ? "badge-cyan" : "badge-ai");

  const unifiedSectionsHtml = activeStep && activeInner ? `
    <section id="wfStepWrap_${escapeHtml(activeStep.key)}" class="mb-4" style="border-left:3px solid ${isActiveDone ? "#22c55e" : "#00d4ff"};padding-left:14px;">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-2">
        <span class="small fw-bold text-cyan text-uppercase" style="letter-spacing:0.6px;">Step ${activeIdx + 1} of ${steps.length} • ${escapeHtml(_stepDisplayLabel(activeStep))}</span>
        <span class="${activeStatusClass}">${activeStatusLabel}</span>
      </div>
      ${activeInner}
    </section>
  ` : "";

  root.innerHTML = `
    <!-- Unified Dynamic Workflow Stepper (Event Details First -> ALL Selected YES Services -> Review & Booking Last) -->
    <div id="dynamicWorkflowStepperCard" class="glass-card p-3 p-lg-4 mb-4" style="border-color:rgba(0,212,255,0.42);">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
        <div>
          <span class="badge-cyan me-2">Event #${ev.id} • ${escapeHtml(ev.event_type)} Workflow</span>
          <span class="fw-bold text-white">${escapeHtml(ev.title)}</span>
          <span class="small text-muted-custom ms-2">(${ev.event_date} • ${escapeHtml(formatTime12h(ev.event_time))} • ${escapeHtml(ev.location)} • ${ev.attendees} Guests • ${formatMoney(ev.budget, cur)})</span>
        </div>
        <div class="d-flex align-items-center gap-2 flex-wrap">
          <span class="badge-ai" style="border-color:${isOverBudget ? "rgba(239,68,68,0.6)" : "rgba(34,197,94,0.55)"};color:${isOverBudget ? "#DC2626" : "#16A34A"};">
            Plan Total: ${formatMoney(estTotal, cur)} / ${formatMoney(maxBudget, cur)}
          </span>
          ${isOverBudget ? `<button type="button" class="btn btn-sm btn-warning fw-bold text-dark" onclick="customizePlan({budget:${Math.round(maxBudget)}, recalibrate_to_budget:true}, 'Scaled all active service lists within budget!')">Fit Lists Within ${escapeHtml(formatMoney(maxBudget, cur))}</button>` : ""}
          <span id="workflowServiceCountBadge" class="badge-cyan">${yesServicesCount} YES Services</span>
          <span id="workflowProgressCounter" class="badge-ai">${completedCount} / ${steps.length} Steps Completed (${progressPct}%)</span>
          <button type="button" class="btn-ai-outline btn-sm" onclick="toggleStepperServiceDrawer()">
            ${_showStepperServiceDrawer ? "Hide Services (YES/NO)" : "Edit Services (YES/NO)"}
          </button>
        </div>
      </div>

      ${_showStepperServiceDrawer ? _renderServiceDecisionsMatrix(p, true) : ""}

      <div id="dynamicWorkflowStepper" class="workflow-tracker" role="navigation" aria-label="Customized Event Workflow">
        ${steps.map((st, idx) => {
          const isCur = st.key === currentKey;
          const isDone = st.status === "completed";
          const cls = isCur ? "wf-step active" : (isDone ? "wf-step done" : "wf-step");
          const badge = isDone ? "✓ Completed" : (isCur ? "● In Progress" : "○ Pending");
          return `
            <button type="button" class="${cls}" data-step-key="${escapeHtml(st.key)}" onclick="selectWorkflowStep('${escapeHtml(st.key)}')" style="border:${isCur ? "2px solid #00d4ff" : "1px solid var(--border-glass)"};">
              <div class="fw-bold">${escapeHtml(_stepDisplayLabel(st))}</div>
              <div style="font-size:11.5px;opacity:0.9;">${badge}</div>
            </button>
            ${idx < steps.length - 1 ? `<span class="text-cyan fw-bold d-none d-md-inline" aria-hidden="true">→</span>` : ""}
          `;
        }).join("")}
      </div>
    </div>

    <!-- Single Dynamic Workflow Body: All YES Services Shown Together -->
    <div id="unifiedWorkflowSections">${unifiedSectionsHtml}</div>
  `;

  if (window.lucide) window.lucide.createIcons();
}

window.selectWorkflowStep = async function selectWorkflowStep(stepKey) {
  await customizePlan({ select_step_key: stepKey });
  const target = document.getElementById(`wfStepWrap_${stepKey}`);
  if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.completeWorkflowStep = async function completeWorkflowStep(stepKey) {
  await customizePlan({ complete_step_key: stepKey }, "Service completed — moving to next workflow step!");
  const nextKey = _workspaceData && _workspaceData.planner && _workspaceData.planner.extracted_summary && _workspaceData.planner.extracted_summary.workflow_progress && _workspaceData.planner.extracted_summary.workflow_progress.current_step_key;
  if (nextKey) {
    const target = document.getElementById(`wfStepWrap_${nextKey}`);
    if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  }
};

window.completePlanAndGoToPayment = async function completePlanAndGoToPayment(eventId) {
  await customizePlan({ save_plan: true, complete_step_key: "review_booking" }, "Event plan finalized! Redirecting to Payment...");
  window.location.href = `/payment?event_id=${eventId}`;
};

window.downloadCompleteEventPdf = async function downloadCompleteEventPdf(eventId) {
  try {
    showToast("Generating complete PDF report...", "info");
    const res = await apiFetch(`/api/reports/generate/${eventId}`, {
      method: "POST",
      body: JSON.stringify({ report_type: "complete" }),
    });
    window.location.href = res.report.download_url;
  } catch (err) {
    showToast(err.message || "Failed to generate PDF report.", "error");
  }
};

window.submitNewExpense = async function submitNewExpense(evt, eventId) {
  evt.preventDefault();
  const svcSel = document.getElementById("expServiceSelect");
  const statusSel = document.getElementById("expStatusSelect");
  const vendorEl = document.getElementById("expVendorInput");
  const amtEl = document.getElementById("expAmountInput");
  const notesEl = document.getElementById("expNotesInput");
  const btn = document.getElementById("recordExpenseBtn");
  const chosenOpt = svcSel && svcSel.options[svcSel.selectedIndex];
  const serviceKey = svcSel ? svcSel.value : "other";
  const serviceName = chosenOpt ? (chosenOpt.getAttribute("data-label") || chosenOpt.textContent) : "Event Expense";
  const amount = Number(amtEl && amtEl.value);
  if (!Number.isFinite(amount) || amount <= 0) {
    showToast("Please enter a valid expense amount greater than ₹0.", "warning");
    return;
  }
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Saving...";
  }
  try {
    const res = await apiFetch(`/api/ai-planner/${eventId}/expenses`, {
      method: "POST",
      body: JSON.stringify({
        service_key: serviceKey,
        service_name: serviceName,
        vendor_name: vendorEl ? vendorEl.value.trim() : "",
        amount,
        status: statusSel ? statusSel.value : "Paid",
        notes: notesEl ? notesEl.value.trim() : "",
      }),
    });
    _workspaceData = res;
    renderPlannerWorkspace();
    showToast("Real expense saved & live financial tracker updated!", "success");
  } catch (err) {
    showToast(err.message || "Failed to record expense.", "error");
    if (btn) {
      btn.disabled = false;
      btn.textContent = "+ Record Real Expense";
    }
  }
};

window.toggleRecordedExpenseStatus = async function toggleRecordedExpenseStatus(eventId, expenseId, nextStatus) {
  try {
    const res = await apiFetch(`/api/ai-planner/${eventId}/expenses/${expenseId}`, {
      method: "PUT",
      body: JSON.stringify({ status: nextStatus }),
    });
    _workspaceData = res;
    renderPlannerWorkspace();
    showToast(`Expense marked as ${nextStatus}.`, "success");
  } catch (err) {
    showToast(err.message || "Failed to update expense status.", "error");
  }
};

window.deleteRecordedExpense = async function deleteRecordedExpense(eventId, expenseId) {
  try {
    const res = await apiFetch(`/api/ai-planner/${eventId}/expenses/${expenseId}`, {
      method: "DELETE",
    });
    _workspaceData = res;
    renderPlannerWorkspace();
    showToast("Expense removed.", "info");
  } catch (err) {
    showToast(err.message || "Failed to remove expense.", "error");
  }
};

window.saveEventDetailsStep = function saveEventDetailsStep() {
  customizePlan(
    {
      location: document.getElementById("edLocation")?.value.trim(),
      attendees: Number(document.getElementById("edAttendees")?.value || 100),
      budget: Number(document.getElementById("edBudget")?.value || 100000),
      recalibrate_to_budget: true,
      event_details: {
        title: document.getElementById("edTitle")?.value.trim(),
        event_date: document.getElementById("edDate")?.value,
        event_time: document.getElementById("edTime")?.value.trim(),
        decoration_theme: document.getElementById("edTheme")?.value.trim(),
      },
      complete_step_key: "event_details",
    },
    "Event details saved & all service lists scaled to your budget!"
  );
};

window.setPlannerTab = function setPlannerTab(tab) {
  customizePlan({ select_step_key: tab });
};

window.toggleStepperServiceDrawer = function toggleStepperServiceDrawer() {
  _showStepperServiceDrawer = !_showStepperServiceDrawer;
  renderPlannerWorkspace();
};

window.toggleWorkflowServiceDecision = function toggleWorkflowServiceDecision(serviceKey, needed) {
  const svcMeta = WORKFLOW_SERVICE_DEFS.find((s) => s.key === serviceKey);
  const label = svcMeta ? svcMeta.label : serviceKey;
  customizePlan(
    { toggle_service_decision: { key: serviceKey, needed: Boolean(needed) }, recalibrate_to_budget: true },
    `${label} marked ${needed ? "YES — added to workflow & scaled to budget!" : "NO — hidden from workflow."}`
  );
};

window.togglePlannerService = function togglePlannerService(key) {
  const current = new Set((_workspaceData.planner && _workspaceData.planner.selected_services) || []);
  const nextNeeded = !current.has(key);
  customizePlan({ toggle_service_decision: { key, needed: nextNeeded }, recalibrate_to_budget: true }, "Updated active services within budget!");
};

window.toggleCompareVenueItem = function toggleCompareVenueItem(venueId) {
  const vd = (_workspaceData.planner && _workspaceData.planner.venue_data) || {};
  const set = new Set(vd.compare_ids || []);
  if (set.has(venueId)) set.delete(venueId);
  else set.add(venueId);
  customizePlan({ compare_venue_ids: Array.from(set) });
};

window.selectFoodRestaurant = async function selectFoodRestaurant(restId) {
  if (!_workspaceData || !_workspaceData.planner) return;
  _activeRestaurantDetailsId = restId;
  await customizePlan({ select_food_id: restId }, "Loaded restaurant catering details!");
  const panel = document.getElementById("sec-food");
  if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.closeRestaurantDetailsView = function closeRestaurantDetailsView() {
  _activeRestaurantDetailsId = null;
  renderPlannerWorkspace();
};

window.selectRestaurantCombo = function selectRestaurantCombo(comboId) {
  if (!comboId || !_workspaceData || !_workspaceData.planner) return;
  const fd = _workspaceData.planner.food_data || {};
  const allOpts = [...(fd.options || []), ...DEFAULT_RESTAURANT_CATERERS];
  for (const r of allOpts) {
    const matched = (r.combos || []).find((c) => c.id === comboId);
    if (matched) {
      const plates = Math.max(1, Number(fd.guest_count || (_workspaceData.event && _workspaceData.event.attendees) || 100));
      fd.selected_id = fd.selected_id || r.id;
      fd.selected_combo_id = matched.id;
      fd.selected_combo_name = matched.name;
      fd.price_per_plate = matched.price_per_plate;
      fd.custom_menu = [...(matched.items || [])];
      fd.estimated_cost = Math.round(plates * Number(matched.price_per_plate || 250));
      renderPlannerWorkspace();
      break;
    }
  }
  customizePlan({ select_food_combo_id: comboId }, "Updated combo package & menu items!");
};

window.selectPlatesPreset = function selectPlatesPreset(val) {
  if (val === "custom") {
    const inp = document.getElementById("restPlatesInput");
    if (inp) {
      inp.focus();
      inp.select();
    }
    return;
  }
  const plates = Math.max(1, Math.round(Number(val || 100)));
  customizePlan({ food_guest_count: plates }, `Selected ${plates.toLocaleString("en-IN")} plates!`);
};

window.previewRestPlateCalc = function previewRestPlateCalc(perPlate) {
  const inp = document.getElementById("restPlatesInput");
  const plates = Math.max(1, Math.round(Number((inp && inp.value) || 100)));
  const countEl = document.getElementById("restDetailPlatesCount");
  const costEl = document.getElementById("restDetailCost");
  if (countEl) countEl.textContent = plates.toLocaleString("en-IN");
  if (costEl) costEl.textContent = _formatINR(plates * Number(perPlate || 300));
};

window.updateRestaurantPlates = function updateRestaurantPlates(val) {
  const plates = Math.max(1, Math.round(Number(val || 100)));
  customizePlan({ food_guest_count: plates }, `Updated catering plates to ${plates.toLocaleString("en-IN")}!`);
};

window.copyCatererPhone = function copyCatererPhone(phone) {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(phone).then(() => showToast(`Copied ${phone}`, "success"));
  } else {
    showToast(`Phone: ${phone}`, "info");
  }
};

window.selectMusicVendor = async function selectMusicVendor(musicId) {
  if (!_workspaceData || !_workspaceData.planner) return;
  _activeMusicDetailsId = musicId;
  await customizePlan({ select_music_id: musicId }, "Loaded DJ / music partner & instrument breakdown!");
  const panel = document.getElementById("sec-music");
  if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.closeMusicDetailsView = function closeMusicDetailsView() {
  _activeMusicDetailsId = null;
  renderPlannerWorkspace();
};

window.selectMusicPackage = function selectMusicPackage(pkgId) {
  if (!pkgId || !_workspaceData || !_workspaceData.planner) return;
  const md = _workspaceData.planner.music_data || {};
  const allOpts = [...(md.options || []), ...DEFAULT_MUSIC_PARTNERS];
  for (const m of allOpts) {
    const matched = (m.packages || []).find((pk) => pk.id === pkgId);
    if (matched) {
      const hrs = Number(md.duration_hours || 5);
      const mult = hrs <= 5 ? 1.0 : (hrs <= 7 ? 1.15 : 1.30);
      md.selected_id = md.selected_id || m.id;
      md.selected_package_id = matched.id;
      md.selected_package_name = matched.name;
      md.instruments = [...(matched.instruments || [])];
      md.estimated_cost = Math.round(Number(matched.price || 0) * mult);
      renderPlannerWorkspace();
      break;
    }
  }
  customizePlan({ select_music_package_id: pkgId }, "Updated sound & instrument package!");
};

window.selectMusicDuration = function selectMusicDuration(hrsVal) {
  const hrs = Math.max(2, Math.round(Number(hrsVal || 5)));
  customizePlan({ music_duration_hours: hrs }, `Updated music service duration to ${hrs} hours!`);
};

window.selectPhotoVendor = async function selectPhotoVendor(photoId) {
  if (!_workspaceData || !_workspaceData.planner) return;
  _activePhotoDetailsId = photoId;
  await customizePlan({ select_photo_id: photoId }, "Loaded photography studio & deliverable breakdown!");
  const panel = document.getElementById("sec-photography");
  if (panel) panel.scrollIntoView({ behavior: "smooth", block: "start" });
};

window.closePhotoDetailsView = function closePhotoDetailsView() {
  _activePhotoDetailsId = null;
  renderPlannerWorkspace();
};

window.selectPhotoPackage = function selectPhotoPackage(pkgId) {
  if (!pkgId || !_workspaceData || !_workspaceData.planner) return;
  const pd = _workspaceData.planner.photography_data || {};
  const allOpts = [...(pd.options || []), ...DEFAULT_PHOTO_PARTNERS];
  for (const ph of allOpts) {
    const matched = (ph.packages || []).find((pk) => pk.id === pkgId);
    if (matched) {
      const hrs = Number(pd.duration_hours || 5);
      const mult = hrs <= 5 ? 1.0 : (hrs <= 8 ? 1.15 : 1.30);
      pd.selected_id = pd.selected_id || ph.id;
      pd.selected_package_id = matched.id;
      pd.selected_package_name = matched.name;
      pd.deliverables = [...(matched.deliverables || [])];
      pd.estimated_cost = Math.round(Number(matched.price || 0) * mult);
      renderPlannerWorkspace();
      break;
    }
  }
  customizePlan({ select_photo_package_id: pkgId }, "Updated photography package & deliverables!");
};

window.selectPhotoDuration = function selectPhotoDuration(hrsVal) {
  const hrs = Math.max(2, Math.round(Number(hrsVal || 5)));
  customizePlan({ photo_duration_hours: hrs }, `Updated photography coverage duration to ${hrs} hours!`);
};

window.addChecklistTask = function addChecklistTask() {
  const input = document.getElementById("newChecklistTaskInput");
  const val = (input && input.value.trim()) || "";
  if (!val) return;
  const list = [...((_workspaceData.planner && _workspaceData.planner.checklist) || [])];
  list.push({ id: `chk_${Date.now()}`, task: val, done: false });
  customizePlan({ checklist: list }, "Checklist item added!");
};

async function initAiPlannerWorkspace() {
  const user = await initAppShell("ai-planner");
  if (!user) return;

  const selector = document.getElementById("plannerEventSelector");
  const emptyPromptBox = document.getElementById("workspaceEmptyPrompt");
  const host = document.getElementById("aiPlannerWorkspaceHost");
  const queryEventId = getQueryEventId();

  // Populate event selector
  const eventsData = await apiFetch("/api/events");
  const events = eventsData.events || [];
  const wantsNewPrompt = new URLSearchParams(window.location.search).get("new") === "1";

  if (events.length && !wantsNewPrompt) {
    const preferredId = queryEventId || getStoredEventId() || events[0].id;
    selector.innerHTML = events.map((e) => `<option value="${e.id}">${escapeHtml(e.title)} (${escapeHtml(e.event_type)} • ${escapeHtml(e.location)})</option>`).join("");
    selector.value = String(events.some((e) => e.id === preferredId) ? preferredId : events[0].id);
    selector.classList.remove("d-none");

    const loadEv = async (evId) => {
      setActiveEventId(evId);
      _showStepperServiceDrawer = false;
      _activeRestaurantDetailsId = null;
      _activeMusicDetailsId = null;
      _activePhotoDetailsId = null;
      _workspaceData = await apiFetch(`/api/ai-planner/${evId}`);
      if (emptyPromptBox) emptyPromptBox.classList.add("d-none");
      renderPlannerWorkspace();
    };

    selector.addEventListener("change", () => loadEv(Number(selector.value)));
    await loadEv(Number(selector.value));
    registerRealtimeSync(async () => {
      if (_workspaceData && _workspaceData.event && _workspaceData.event.id) {
        _workspaceData = await apiFetch(`/api/ai-planner/${_workspaceData.event.id}`);
        renderPlannerWorkspace();
      }
    }, 10000);
  } else {
    if (selector) selector.classList.add("d-none");
    if (emptyPromptBox) {
      emptyPromptBox.classList.remove("d-none");
      initDashboardNlpPlanner();
    }
    if (host) host.innerHTML = "";
  }
}
