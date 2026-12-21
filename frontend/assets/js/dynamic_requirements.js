/**
 * Dynamic Category-Driven & Simple Yes/No Requirements Builder (/create-event)
 * Flow: Select Event Category -> Basic Inputs + Simple Yes/No Service Toggles -> Generate Customized Workflow.
 */

const EVENT_CATEGORIES_META = [
  {
    key: "Birthday Party",
    image: "/static/assets/images/birthday-party.jpg",
    tagline: "Milestone celebrations, themed decor, cake & DJ",
    themes: ["Neon Party Glow", "Pastel Balloon Wonderland", "Royal Gold & Navy", "Kids Cartoon Celebration", "Garden Evening", "Other"],
    extraField: { id: "honoree_name", label: "Celebrant Name (Optional)", placeholder: "e.g. Aarav / Ananya" },
    defaultBudget: 45000,
    defaultAttendees: 60,
    defaultGuestRange: "50",
    defaultDuration: "4",
    defaultServices: { venue: true, food: true, decoration: true, music: true, photography: true, return_gifts: true, transportation: false, accommodation: false, invitations: true, security: false },
  },
  {
    key: "Wedding",
    image: "/static/assets/images/wedding-stage.jpg",
    tagline: "Ceremony, reception, mandap tent, catering & cinema crew",
    themes: ["Royal Heritage Palace", "Traditional Floral Mandap", "Pastel Garden Romance", "Contemporary Ballroom", "Starlight Reception", "Other"],
    extraField: { id: "ceremony_focus", label: "Ceremony Style (Optional)", placeholder: "e.g. South Indian Traditional / Wedding & Reception" },
    defaultBudget: 500000,
    defaultAttendees: 350,
    defaultGuestRange: "400",
    defaultDuration: "8",
    defaultServices: { venue: true, food: true, decoration: true, music: true, photography: true, return_gifts: true, transportation: true, accommodation: true, invitations: true, security: true },
  },
  {
    key: "Engagement",
    image: "/static/assets/images/event-decoration.jpg",
    tagline: "Ring ceremony stage, floral lounge & candid photography",
    themes: ["Blush & Crystal Halo Stage", "Botanical Garden Setup", "Royal Navy & Gold Lounge", "Candlelight Evening", "Other"],
    extraField: { id: "ceremony_focus", label: "Engagement Setting (Optional)", placeholder: "e.g. Ballroom Ring Ceremony / Garden Cocktail" },
    defaultBudget: 180000,
    defaultAttendees: 150,
    defaultGuestRange: "200",
    defaultDuration: "5",
    defaultServices: { venue: true, food: true, decoration: true, music: true, photography: true, return_gifts: true, transportation: false, accommodation: false, invitations: true, security: false },
  },
  {
    key: "College Fest",
    image: "/static/assets/images/college-fest.jpg",
    tagline: "Campus stages, technical fests, concert audio & crowd dining",
    themes: ["Futuristic Cyber Fest", "Neon Concert Night", "Academic Innovation Expo", "Cultural Carnival", "Other"],
    extraField: { id: "college_name", label: "College / Institution Name", placeholder: "e.g. VNR VJIET / RVCE Bengaluru" },
    defaultBudget: 300000,
    defaultAttendees: 600,
    defaultGuestRange: "800",
    defaultDuration: "12",
    defaultServices: { venue: true, food: true, decoration: true, music: true, photography: true, return_gifts: false, transportation: true, accommodation: true, invitations: true, security: true },
  },
  {
    key: "Corporate Event",
    image: "/static/assets/images/corporate-seminar.jpg",
    tagline: "Conferences, keynotes, branded staging & executive catering",
    themes: ["Executive Navy & Cyan Summit", "Minimalist Branded Keynote", "Product Launch Experience", "Awards Gala Night", "Other"],
    extraField: { id: "company_name", label: "Company / Organization Name", placeholder: "e.g. Acme Cloud Systems" },
    defaultBudget: 250000,
    defaultAttendees: 200,
    defaultGuestRange: "200",
    defaultDuration: "6",
    defaultServices: { venue: true, food: true, decoration: true, music: false, photography: true, return_gifts: true, transportation: true, accommodation: false, invitations: true, security: true },
  },
  {
    key: "Anniversary",
    image: "/static/assets/images/venue-hall.jpg",
    tagline: "Silver/Golden jubilee dining, live music & memories",
    themes: ["Silver & Blue Elegance", "Golden Jubilee Classic", "Candlelight Floral Lounge", "Garden Terrace Evening", "Other"],
    extraField: { id: "milestone_year", label: "Milestone Year (Optional)", placeholder: "e.g. 25th Silver Jubilee" },
    defaultBudget: 120000,
    defaultAttendees: 80,
    defaultGuestRange: "100",
    defaultDuration: "4",
    defaultServices: { venue: true, food: true, decoration: true, music: true, photography: true, return_gifts: true, transportation: false, accommodation: false, invitations: true, security: false },
  },
  {
    key: "Private Party",
    image: "/static/assets/images/music-concert.jpg",
    tagline: "Terrace mixers, DJ lighting, starters & cocktails",
    themes: ["Midnight Cyan & Neon Club", "Rooftop Boho Lights", "Sunset Lounge Mix", "Retro Glow Party", "Other"],
    extraField: { id: "party_format", label: "Gathering Vibe (Optional)", placeholder: "e.g. Rooftop Cocktail / Reunion" },
    defaultBudget: 75000,
    defaultAttendees: 50,
    defaultGuestRange: "50",
    defaultDuration: "5",
    defaultServices: { venue: false, food: true, decoration: true, music: true, photography: true, return_gifts: false, transportation: false, accommodation: false, invitations: true, security: false },
  },
  {
    key: "Other",
    image: "/static/assets/images/hero-conference.jpg",
    tagline: "Workshops, charity galas, baby showers or custom events",
    themes: ["Clean Modern Navy", "Festive Traditional", "Community Warmth", "Exhibition Expo Setup", "Other"],
    extraField: { id: "custom_event_label", label: "Specify Your Event Type", placeholder: "e.g. Baby Shower, Charity Auction" },
    defaultBudget: 90000,
    defaultAttendees: 100,
    defaultGuestRange: "100",
    defaultDuration: "4",
    defaultServices: { venue: true, food: true, decoration: true, music: false, photography: true, return_gifts: false, transportation: false, accommodation: false, invitations: false, security: false },
  },
];

const CORE_SERVICE_TOGGLES = [
  { key: "venue", title: "Venue", question: "Is Venue required?", icon: "building-2" },
  { key: "food", title: "Food & Catering", question: "Is Food & Catering required?", icon: "utensils" },
  { key: "decoration", title: "Tent House & Decoration", question: "Is Tent House / Decoration required?", icon: "sparkles" },
  { key: "music", title: "Music & Entertainment", question: "Is Music / DJ required?", icon: "music" },
  { key: "photography", title: "Photography & Video", question: "Is Photography required?", icon: "camera" },
  { key: "return_gifts", title: "Gifts / Return Favors", question: "Are Gifts / Return Favors required?", icon: "gift" },
];

const _dynState = {
  step: "category", // "category" -> "inputs"
  event_type: "",
  basic: {
    title: "",
    event_date: "",
    event_time: "06:30 PM",
    duration_hours: "5",
    location_choice: "Hyderabad",
    custom_location: "",
    guest_range: "100",
    attendees: 100,
    budget: 200000,
    theme: "",
    custom_theme: "",
    extra_value: "",
  },
  service_toggles: {
    venue: false,
    food: false,
    decoration: false,
    music: false,
    photography: false,
    return_gifts: false,
  },
};

function _currentMeta() {
  return EVENT_CATEGORIES_META.find((c) => c.key === _dynState.event_type) || EVENT_CATEGORIES_META[0];
}

function _renderSelectOptions(options, currentVal) {
  return options.map((opt) => `<option value="${escapeHtml(opt)}" ${opt === currentVal ? "selected" : ""}>${escapeHtml(opt)}</option>`).join("");
}

function _resolvedCity() {
  return _dynState.basic.location_choice === "Other"
    ? (_dynState.basic.custom_location || "").trim()
    : _dynState.basic.location_choice;
}

function _resolvedCategory() {
  if (_dynState.event_type === "Other" && _dynState.basic.extra_value.trim()) {
    return _dynState.basic.extra_value.trim();
  }
  return _dynState.event_type || "Birthday Party";
}

const CATEGORY_ICON_MAP = {
  "Birthday Party": "cake",
  "Wedding": "heart",
  "Engagement": "sparkles",
  "College Fest": "graduation-cap",
  "Corporate Event": "briefcase",
  "Anniversary": "award",
  "Private Party": "music",
  "Other": "layers",
};

function renderCategorySelectionScreen(host) {
  host.innerHTML = `
    <div class="glass-card p-4 p-lg-5">
      <span class="badge-cyan mb-2 d-inline-block">Choose Event Category</span>
      <h3 class="fw-bold mb-1">Select Your Event Type</h3>
      <p class="text-muted-custom mb-4">Click an event category below to load its tailored inputs and create your customized workflow.</p>

      <div class="cards-grid-4 mb-4">
        ${EVENT_CATEGORIES_META.map((c) => {
          const active = c.key === _dynState.event_type;
          const iconName = CATEGORY_ICON_MAP[c.key] || "calendar";
          return `
            <button type="button" class="text-start glass-card glass-card-hover p-3 border d-flex flex-column gap-2" style="background:${active ? "#EFF6FF" : "#FFFFFF"};border-color:${active ? "#2563EB" : "var(--border-glass)"} !important;cursor:pointer;" onclick="selectCategoryAndProceed('${escapeHtml(c.key)}')">
              <div class="d-flex justify-content-between align-items-center w-100">
                <span class="d-inline-flex align-items-center justify-content-center rounded-3" style="width:38px;height:38px;background:#ECFEFF;border:1px solid rgba(6,182,212,0.42);color:#0891B2;">
                  <i data-lucide="${iconName}" style="width:18px;height:18px;"></i>
                </span>
                <span class="small text-cyan">${active ? "Selected" : "Choose →"}</span>
              </div>
              <div class="fw-bold fs-6" style="color:var(--header-navy);">${escapeHtml(c.key)}</div>
              <div class="small text-muted-custom">${escapeHtml(c.tagline)}</div>
            </button>
          `;
        }).join("")}
      </div>

      <div class="row g-3 align-items-end">
        <div class="col-md-6">
          <label class="form-label" for="catSelectDropdown">Or Select from Dropdown</label>
          <select id="catSelectDropdown" class="form-select">
            <option value="">Select Event Category...</option>
            ${EVENT_CATEGORIES_META.map((c) => `<option value="${escapeHtml(c.key)}" ${c.key === _dynState.event_type ? "selected" : ""}>${escapeHtml(c.key)}</option>`).join("")}
          </select>
        </div>
        <div class="col-md-6 text-md-end">
          <button type="button" class="btn-ai-primary" onclick="proceedFromDropdown()">Continue to Event Details →</button>
        </div>
      </div>
    </div>
  `;
}

window.selectCategoryAndProceed = function selectCategoryAndProceed(catKey) {
  _dynState.event_type = catKey;
  const meta = _currentMeta();
  _dynState.basic.theme = meta.themes[0];
  _dynState.basic.title = `${catKey === "Other" ? "Special Event" : catKey} Celebration`;
  _dynState.basic.budget = meta.defaultBudget || 100000;
  _dynState.basic.attendees = meta.defaultAttendees || 100;
  _dynState.basic.guest_range = meta.defaultGuestRange || "100";
  _dynState.basic.duration_hours = meta.defaultDuration || "5";
  // Initialize all services to NO so only explicitly selected YES services enter the workflow
  _dynState.service_toggles = {
    venue: false,
    food: false,
    decoration: false,
    music: false,
    photography: false,
    return_gifts: false,
  };
  _dynState.step = "inputs";
  renderDynamicWizard();
  if (window.Robot3D) {
    window.Robot3D.triggerGesture("point", `${catKey} selected! Choose YES only for the services you want in your workflow.`);
  }
};

window.setAllServicesToggle = function setAllServicesToggle(isYes) {
  _syncCurrentInputsToState();
  Object.keys(_dynState.service_toggles).forEach((k) => {
    _dynState.service_toggles[k] = Boolean(isYes);
  });
  renderDynamicWizard();
};

window.proceedFromDropdown = function proceedFromDropdown() {
  const val = document.getElementById("catSelectDropdown")?.value || _dynState.event_type;
  if (!val) {
    showToast("Please select an event category first.", "warning");
    return;
  }
  selectCategoryAndProceed(val);
};

function renderInputsAndServicesScreen(host) {
  const meta = _currentMeta();
  const b = _dynState.basic;
  const defaultDate = b.event_date || (() => { const d = new Date(); d.setDate(d.getDate() + 14); return d.toISOString().split("T")[0]; })();
  b.event_date = defaultDate;

  const cities = ["Hyderabad", "Bengaluru", "Mumbai", "Delhi NCR", "Chennai", "Pune", "Kolkata", "Jaipur", "Other"];
  const durations = [["2", "2 Hours"], ["3", "3 Hours"], ["4", "4 Hours"], ["5", "5 Hours"], ["6", "6 Hours"], ["8", "8 Hours (Full Day)"], ["12", "12 Hours"], ["24", "Multi-Day (24 Hours)"]];
  const guestOptions = [["50", "Up to 50 Guests"], ["100", "50 – 100 Guests"], ["200", "100 – 250 Guests"], ["400", "250 – 500 Guests"], ["800", "500 – 1,000 Guests"], ["1500", "1,000+ Guests"], ["custom", "Custom Guest Count"]];

  host.innerHTML = `
    <div class="glass-card p-4 p-lg-5">
      <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-4">
        <div>
          <span class="badge-cyan mb-1 d-inline-block">${escapeHtml(meta.key)} Workflow Builder</span>
          <h3 class="fw-bold mb-0">Event Details &amp; Required Services</h3>
          <div class="small text-muted-custom">Fill the event details and simply choose <strong>YES</strong> or <strong>NO</strong> for each service — no lengthy sub-forms.</div>
        </div>
        <button type="button" class="btn-ai-outline btn-sm" onclick="backToCategorySelection()">← Change Category</button>
      </div>

      <form id="customWorkflowForm" novalidate>
        <!-- Basic Event Inputs -->
        <div class="row g-3 mb-4">
          <div class="col-md-6">
            <label class="form-label" for="dynTitle">Event Name *</label>
            <input type="text" id="dynTitle" class="form-control" value="${escapeHtml(b.title)}" placeholder="e.g. Ananya's Birthday Party" required />
          </div>
          <div class="col-md-6">
            <label class="form-label" for="dynExtraField">${escapeHtml(meta.extraField.label)}</label>
            <input type="text" id="dynExtraField" class="form-control" value="${escapeHtml(b.extra_value)}" placeholder="${escapeHtml(meta.extraField.placeholder)}" />
          </div>

          <div class="col-md-3">
            <label class="form-label" for="dynDate">Event Date *</label>
            <input type="date" id="dynDate" class="form-control" value="${escapeHtml(defaultDate)}" required />
          </div>
          <div class="col-md-5">
            <label class="form-label" for="eventTimeHour">Start Time (12-Hour AM/PM) *</label>
            <div class="input-group">
              <select id="eventTimeHour" class="form-select" aria-label="Start Hour (01-12)"></select>
              <span class="input-group-text" style="background:#F4F8FE;color:var(--primary);border:1px solid var(--border-glass);font-weight:700;">:</span>
              <select id="eventTimeMinute" class="form-select" aria-label="Start Minute (00-59)"></select>
              <select id="eventTimePeriod" class="form-select" aria-label="AM or PM"></select>
            </div>
            <input type="hidden" id="eventTime" value="${escapeHtml(b.event_time)}" />
          </div>
          <div class="col-md-4">
            <label class="form-label" for="dynDuration">Duration</label>
            <select id="dynDuration" class="form-select">
              ${durations.map(([v, l]) => `<option value="${v}" ${String(b.duration_hours) === v ? "selected" : ""}>${l}</option>`).join("")}
            </select>
          </div>

          <div class="col-md-4">
            <label class="form-label" for="dynCitySelect">City / Location *</label>
            <select id="dynCitySelect" class="form-select">
              ${_renderSelectOptions(cities, b.location_choice)}
            </select>
          </div>
          <div id="dynCustomCityWrap" class="col-md-4 ${b.location_choice === "Other" ? "" : "d-none"}">
            <label class="form-label" for="dynCustomCity">Specify City / Location *</label>
            <input type="text" id="dynCustomCity" class="form-control" value="${escapeHtml(b.custom_location)}" placeholder="Enter city name" />
          </div>
          <div class="col-md-4">
            <label class="form-label" for="dynThemeSelect">${escapeHtml(meta.key)} Theme</label>
            <select id="dynThemeSelect" class="form-select">
              ${_renderSelectOptions(meta.themes, b.theme || meta.themes[0])}
            </select>
          </div>
          <div id="dynCustomThemeWrap" class="col-md-4 ${b.theme === "Other" ? "" : "d-none"}">
            <label class="form-label" for="dynCustomTheme">Custom Theme</label>
            <input type="text" id="dynCustomTheme" class="form-control" value="${escapeHtml(b.custom_theme)}" placeholder="Describe your theme" />
          </div>

          <div class="col-md-4">
            <label class="form-label" for="dynGuestRange">Expected Guests</label>
            <select id="dynGuestRange" class="form-select">
              ${guestOptions.map(([v, l]) => `<option value="${v}" ${String(b.guest_range) === v ? "selected" : ""}>${l}</option>`).join("")}
            </select>
          </div>
          <div class="col-md-2">
            <label class="form-label" for="dynAttendees">Guest Count *</label>
            <input type="number" id="dynAttendees" class="form-control" min="1" max="100000" value="${b.attendees}" required />
          </div>
          <div class="col-md-6">
            <label class="form-label" for="dynBudget">Total Available Budget (₹100 – ₹1,00,00,000) *</label>
            <input type="number" id="dynBudget" class="form-control" min="100" max="10000000" step="1" value="${b.budget}" required />
          </div>
        </div>

        <!-- Simple YES / NO Service Selection (Unified Selector) -->
        <div class="p-4 rounded-4 mb-4" style="background:#F4F8FE;border:1px solid var(--border-glass);">
          <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-3">
            <div>
              <h5 class="fw-bold text-cyan mb-0">Which Services Are Required?</h5>
              <div class="small text-muted-custom">Select <strong>YES</strong> for every service you need — ALL YES services will be combined into ONE dynamic ${escapeHtml(meta.key)} workflow.</div>
            </div>
            <div class="d-flex gap-2">
              <button type="button" class="btn-ai-outline btn-sm" onclick="setAllServicesToggle(true)">Select All (YES)</button>
              <button type="button" class="btn-ai-outline btn-sm" onclick="setAllServicesToggle(false)">Clear All (NO)</button>
            </div>
          </div>

          <div class="cards-grid-3 mb-3">
            ${CORE_SERVICE_TOGGLES.map((svc) => {
              const isYes = Boolean(_dynState.service_toggles[svc.key]);
              return `
                <div class="p-3 rounded-3 d-flex flex-column justify-content-between" style="background:#FFFFFF;border:1px solid ${isYes ? "#06B6D4" : "var(--border-glass)"};">
                  <div class="d-flex align-items-center gap-2 mb-2">
                    <i data-lucide="${svc.icon}" class="${isYes ? "text-cyan" : "text-muted-custom"}" style="width:19px;height:19px;"></i>
                    <div>
                      <div class="fw-bold" style="font-size:15px;color:var(--header-navy);">${escapeHtml(svc.title)}</div>
                      <div class="text-muted-custom" style="font-size:12.5px;">${escapeHtml(svc.question)}</div>
                    </div>
                  </div>
                  <div class="d-flex gap-2 mt-1">
                    <button type="button" id="toggleYes_${svc.key}" class="btn btn-sm flex-grow-1 ${isYes ? "btn-ai-primary" : "btn-ai-outline"}" onclick="setSimpleToggle('${svc.key}', true)">YES</button>
                    <button type="button" id="toggleNo_${svc.key}" class="btn btn-sm flex-grow-1 ${!isYes ? "btn-danger" : "btn-ai-outline"}" onclick="setSimpleToggle('${svc.key}', false)">NO</button>
                  </div>
                </div>
              `;
            }).join("")}
          </div>

          ${(() => {
            const orderedKeys = ["venue", "food", "decoration", "music", "photography", "return_gifts"];
            const yesLabels = orderedKeys
              .filter((k) => Boolean(_dynState.service_toggles[k]))
              .map((k) => (CORE_SERVICE_TOGGLES.find((x) => x.key === k) || {}).title || k);
            return `
              <div id="liveCreateWorkflowPreview" class="p-3 rounded-3" style="background:#FFFFFF;border:1px solid rgba(6,182,212,0.45);">
                <div class="d-flex justify-content-between align-items-center flex-wrap gap-2">
                  <span class="small fw-bold text-cyan">Selected Services (${yesLabels.length}): ${yesLabels.length ? escapeHtml(yesLabels.join(" • ")) : "Basic Event Plan Only"}</span>
                  <span class="small text-muted-custom">Customizes Selected Services → Generates Event Plan → Payment</span>
                </div>
              </div>
            `;
          })()}
        </div>

        <button type="submit" id="submitCustomWorkflowBtn" class="btn-ai-primary w-100 py-3" style="font-size:17px;">
          <i data-lucide="arrow-right-circle" style="width:19px;"></i> Proceed →
        </button>
      </form>
    </div>
  `;

  populate12HourPicker("eventTimeHour", "eventTimeMinute", "eventTimePeriod", "eventTime", b.event_time || "06:30 PM");

  document.getElementById("dynCitySelect").addEventListener("change", (e) => {
    document.getElementById("dynCustomCityWrap").classList.toggle("d-none", e.target.value !== "Other");
  });
  document.getElementById("dynThemeSelect").addEventListener("change", (e) => {
    document.getElementById("dynCustomThemeWrap").classList.toggle("d-none", e.target.value !== "Other");
  });
  document.getElementById("dynGuestRange").addEventListener("change", (e) => {
    if (e.target.value !== "custom") {
      document.getElementById("dynAttendees").value = e.target.value;
    }
  });

  document.getElementById("customWorkflowForm").addEventListener("submit", submitCustomizedWorkflowForm);
}

function _syncCurrentInputsToState() {
  const titleEl = document.getElementById("dynTitle");
  if (!titleEl) return;
  _dynState.basic.title = titleEl.value.trim();
  _dynState.basic.extra_value = document.getElementById("dynExtraField")?.value.trim() || "";
  _dynState.basic.event_date = document.getElementById("dynDate")?.value || "";
  _dynState.basic.event_time = formatTime12h(document.getElementById("eventTime")?.value || "06:30 PM");
  _dynState.basic.duration_hours = document.getElementById("dynDuration")?.value || "5";
  _dynState.basic.location_choice = document.getElementById("dynCitySelect")?.value || "Hyderabad";
  _dynState.basic.custom_location = document.getElementById("dynCustomCity")?.value.trim() || "";
  _dynState.basic.guest_range = document.getElementById("dynGuestRange")?.value || "100";
  _dynState.basic.attendees = Number(document.getElementById("dynAttendees")?.value || 100);
  _dynState.basic.budget = Number(document.getElementById("dynBudget")?.value || 200000);
  _dynState.basic.theme = document.getElementById("dynThemeSelect")?.value || "";
  _dynState.basic.custom_theme = document.getElementById("dynCustomTheme")?.value.trim() || "";
}

window.backToCategorySelection = function backToCategorySelection() {
  _syncCurrentInputsToState();
  _dynState.step = "category";
  renderDynamicWizard();
};

window.setSimpleToggle = function setSimpleToggle(key, isNeeded) {
  _syncCurrentInputsToState();
  _dynState.service_toggles[key] = Boolean(isNeeded);
  renderDynamicWizard();
};

async function submitCustomizedWorkflowForm(e) {
  e.preventDefault();
  _syncCurrentInputsToState();
  const b = _dynState.basic;
  const city = _resolvedCity();
  const catName = _resolvedCategory();

  if (!b.title || !b.event_date || !city) {
    showToast("Please enter Event Name, Date, and City / Location.", "warning");
    return;
  }
  if (!Number.isFinite(b.attendees) || b.attendees < 1) {
    showToast("Guest count must be at least 1.", "warning");
    return;
  }
  if (!Number.isFinite(b.budget) || b.budget < 100 || b.budget > 10000000) {
    showToast("Total budget must be between ₹100 and ₹1,00,00,000 (1 Crore).", "warning");
    return;
  }

  const t = _dynState.service_toggles;
  const btn = document.getElementById("submitCustomWorkflowBtn");
  btn.disabled = true;
  btn.innerHTML = `<span class="spinner-border spinner-border-sm"></span> Creating Customized ${escapeHtml(catName)} Workflow...`;

  try {
    const res = await apiFetch("/api/ai-planner/from-requirements", {
      method: "POST",
      body: JSON.stringify({
        event_type: catName,
        title: b.title,
        event_date: b.event_date,
        event_time: b.event_time,
        duration_hours: Number(b.duration_hours || 5),
        location: city,
        attendees: Number(b.attendees),
        budget: Number(b.budget),
        currency: "INR",
        theme: b.theme === "Other" ? b.custom_theme : b.theme,
        category_details: { detail: b.extra_value },
        service_decisions: {
          venue: Boolean(t.venue),
          food: Boolean(t.food),
          decoration: Boolean(t.decoration),
          music: Boolean(t.music),
          photography: Boolean(t.photography),
        },
        additional_services: {
          return_gifts: { needed: Boolean(t.return_gifts), choice: `${catName} Return Gifts / Favors` },
        },
      }),
    });
    setActiveEventId(res.event.id);
    if (window.Robot3D) window.Robot3D.triggerGesture("celebrate", `Customized ${catName} workflow ready!`);
    window.location.href = res.redirect_url || `/ai-planner?event_id=${res.event.id}`;
  } catch (err) {
    showToast(err.message, "error");
    btn.disabled = false;
    btn.innerHTML = `<i data-lucide="arrow-right-circle" style="width:19px;"></i> Proceed →`;
    if (window.lucide) window.lucide.createIcons();
  }
}

function renderDynamicWizard() {
  const host = document.getElementById("dynamicWizardHost");
  if (!host) return;
  if (_dynState.step === "category" || !_dynState.event_type) {
    renderCategorySelectionScreen(host);
  } else {
    renderInputsAndServicesScreen(host);
  }
  if (window.lucide) window.lucide.createIcons();
}

async function initDynamicRequirementsPage() {
  await initAppShell("create-event");
  renderDynamicWizard();
}
