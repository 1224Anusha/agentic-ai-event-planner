/**
 * Site-Wide Custom RAG + Live Database + OpenRouter LLM Chatbot Controller.
 * Renders an interactive floating assistant panel anchored to the 3D Robot Launcher
 * on every page, supports instant/countdown page redirects, live DB answers,
 * FAQ citations, and powers the full-screen /assistant FAQ Hub.
 */
(function () {
  if (window.ProjectChatbot) return;

  const STORAGE_KEY = "agentic_rag_chat_history_v1";
  const MAX_HISTORY_ITEMS = 24;

  let _history = [];
  let _statusInfo = null;
  let _isSending = false;
  let _redirectTimer = null;

  function _esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatChatMarkdown(text) {
    const escaped = _esc(text || "");
    const lines = escaped.split(/\r?\n/);
    let html = "";
    let inList = false;

    const inlineFormat = (line) =>
      line
        .replace(/`([^`]+)`/g, '<code class="rag-inline-code">$1</code>')
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");

    for (const rawLine of lines) {
      const trimmed = rawLine.trim();
      if (trimmed.startsWith("- ") || trimmed.startsWith("• ")) {
        if (!inList) {
          html += '<ul class="rag-chat-list">';
          inList = true;
        }
        html += `<li>${inlineFormat(trimmed.slice(2))}</li>`;
      } else {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        if (trimmed === "") {
          html += '<div style="height:6px;"></div>';
        } else {
          html += `<div>${inlineFormat(trimmed)}</div>`;
        }
      }
    }
    if (inList) html += "</ul>";
    return html;
  }

  function loadHistory() {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) _history = parsed.slice(-MAX_HISTORY_ITEMS);
    } catch (_) {
      _history = [];
    }
  }

  function saveHistory() {
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(_history.slice(-MAX_HISTORY_ITEMS)));
    } catch (_) {}
  }

  function getActiveEventIdSafe() {
    try {
      const params = new URLSearchParams(window.location.search);
      const q = params.get("event_id");
      if (q && Number(q) > 0) return Number(q);
      const stored = localStorage.getItem("activeEventId");
      return stored && Number(stored) > 0 ? Number(stored) : null;
    } catch (_) {
      return null;
    }
  }

  async function fetchChatbotStatus() {
    try {
      const resp = await fetch("/api/chatbot/status", { credentials: "same-origin" });
      if (resp.ok) {
        _statusInfo = await resp.json();
        updateStatusBadges();
      }
    } catch (_) {}
    return _statusInfo;
  }

  function updateStatusBadges() {
    const badges = document.querySelectorAll("[data-rag-status-badge]");
    const label = _statusInfo
      ? (_statusInfo.llm_configured
          ? `RAG + Live DB • OpenRouter`
          : `RAG + Live DB • ${_statusInfo.rag_indexed_faqs || 0} FAQs`)
      : "RAG + Live DB";
    badges.forEach((b) => {
      b.textContent = label;
    });
  }

  function cancelPendingRedirect() {
    if (_redirectTimer) {
      clearInterval(_redirectTimer);
      _redirectTimer = null;
    }
    document.querySelectorAll(".rag-redirect-banner").forEach((el) => el.remove());
  }

  function scheduleRedirect(url, containerEl) {
    if (!url || !url.startsWith("/")) return;
    cancelPendingRedirect();
    let secs = 2;
    const banner = document.createElement("div");
    banner.className = "rag-redirect-banner";
    banner.innerHTML = `
      <div class="d-flex align-items-center justify-content-between gap-2 flex-wrap">
        <span class="rag-redirect-text">Redirecting to <strong>${_esc(url)}</strong> in <strong>${secs}s</strong>...</span>
        <div class="d-flex gap-1">
          <button type="button" class="rag-action-btn rag-action-btn-primary" data-go-now>Go Now →</button>
          <button type="button" class="rag-action-btn" data-cancel-redir>Cancel</button>
        </div>
      </div>
    `;
    containerEl.appendChild(banner);
    containerEl.scrollTop = containerEl.scrollHeight;

    banner.querySelector("[data-go-now]")?.addEventListener("click", () => {
      cancelPendingRedirect();
      window.location.href = url;
    });
    banner.querySelector("[data-cancel-redir]")?.addEventListener("click", () => {
      cancelPendingRedirect();
    });

    _redirectTimer = setInterval(() => {
      secs -= 1;
      if (secs <= 0) {
        cancelPendingRedirect();
        window.location.href = url;
      } else {
        const txt = banner.querySelector(".rag-redirect-text");
        if (txt) txt.innerHTML = `Redirecting to <strong>${_esc(url)}</strong> in <strong>${secs}s</strong>...`;
      }
    }, 1000);
  }

  function renderMessageNode(item, onFollowUp) {
    const wrap = document.createElement("div");
    wrap.className = `rag-msg rag-msg-${item.role === "user" ? "user" : "assistant"}`;

    const bubble = document.createElement("div");
    bubble.className = "rag-msg-bubble";
    bubble.innerHTML = formatChatMarkdown(item.content || "");
    wrap.appendChild(bubble);

    if (item.role !== "user") {
      // Clickable Page Redirect Actions
      const actions = item.actions || [];
      if (actions.length) {
        const actRow = document.createElement("div");
        actRow.className = "rag-actions-row";
        actions.forEach((act, idx) => {
          const a = document.createElement("a");
          a.href = act.url || "#";
          a.className = `rag-action-btn ${idx === 0 ? "rag-action-btn-primary" : ""}`;
          a.title = act.description || act.url;
          a.textContent = `${act.label} →`;
          actRow.appendChild(a);
        });
        wrap.appendChild(actRow);
      }

      // Sources & Mode Metadata
      const sources = item.sources || [];
      if (sources.length || item.mode) {
        const meta = document.createElement("div");
        meta.className = "rag-meta-row";
        const modeLabel = item.mode === "rag-llm" ? `LLM (${item.model || "OpenRouter"})` : "RAG + Live DB";
        const srcNames = sources.map((s) => s.section === "Live Database" ? "Live DB" : s.title.split(":")[0]).slice(0, 3).join(" • ");
        meta.innerHTML = `<span class="rag-meta-pill">${_esc(modeLabel)}</span>${srcNames ? `<span class="rag-meta-src">${_esc(srcNames)}</span>` : ""}`;
        wrap.appendChild(meta);
      }

      // Follow-up suggestion chips
      const fups = item.follow_ups || [];
      if (fups.length && typeof onFollowUp === "function") {
        const fRow = document.createElement("div");
        fRow.className = "rag-followups-row";
        fups.slice(0, 3).forEach((q) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "rag-chip-btn";
          btn.textContent = q;
          btn.addEventListener("click", () => onFollowUp(q));
          fRow.appendChild(btn);
        });
        wrap.appendChild(fRow);
      }
    }

    return wrap;
  }

  function renderAllMessages(containerEl, onFollowUp) {
    if (!containerEl) return;
    containerEl.innerHTML = "";

    if (!_history.length) {
      const welcome = {
        role: "assistant",
        content:
          "Hi! I'm your **Agentic AI Event Planner Assistant** powered by **RAG (Project FAQ Knowledge Base) + Live Database + OpenRouter LLM**.\n\n" +
          "- Ask any doubt about events, budgets, expenses, UPI QR payments, PDF reports, AI agents, or OTP verification.\n" +
          "- Ask for your **latest live event data & payment status**.\n" +
          "- Say **\"Go to Payment\"**, **\"Open Budget\"**, or **\"Open Reports\"** and I'll redirect you directly!",
        actions: [],
        follow_ups: [
          "Show my latest events & payment status",
          "Go to Payment page",
          "How does UPI QR payment work?",
        ],
      };
      containerEl.appendChild(renderMessageNode(welcome, onFollowUp));
      return;
    }

    _history.forEach((item, idx) => {
      const isLast = idx === _history.length - 1;
      containerEl.appendChild(renderMessageNode(item, isLast ? onFollowUp : null));
    });
    containerEl.scrollTop = containerEl.scrollHeight;
  }

  async function sendChatMessage(text, messagesEl, inputEl, sendBtnEl) {
    const clean = String(text || "").trim();
    if (!clean || _isSending) return;
    _isSending = true;
    cancelPendingRedirect();

    const apiHistory = _history.slice(-6).map((h) => ({ role: h.role, content: h.content }));
    _history.push({ role: "user", content: clean });
    saveHistory();

    const triggerFollowUp = (q) => sendChatMessage(q, messagesEl, inputEl, sendBtnEl);
    renderAllMessages(messagesEl, triggerFollowUp);

    // Show typing indicator
    const typingEl = document.createElement("div");
    typingEl.className = "rag-msg rag-msg-assistant rag-typing";
    typingEl.innerHTML = `<div class="rag-msg-bubble">Searching FAQs &amp; live database...</div>`;
    messagesEl.appendChild(typingEl);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    if (inputEl) {
      inputEl.value = "";
      inputEl.disabled = true;
    }
    if (sendBtnEl) sendBtnEl.disabled = true;

    try {
      const resp = await fetch("/api/chatbot/ask", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: clean,
          current_page: window.location.pathname,
          active_event_id: getActiveEventIdSafe(),
          history: apiHistory,
        }),
      });
      const data = await resp.json();
      typingEl.remove();

      if (!resp.ok) {
        _history.push({
          role: "assistant",
          content: data.error || "Sorry, I couldn't process that right now. Please try again.",
          actions: [],
        });
      } else {
        _history.push({
          role: "assistant",
          content: data.answer || "Done!",
          actions: data.actions || [],
          sources: data.sources || [],
          mode: data.mode || "rag-fallback",
          model: data.model || "",
          follow_ups: data.follow_ups || [],
        });
        saveHistory();
        renderAllMessages(messagesEl, triggerFollowUp);

        if (window.Robot3D && typeof window.Robot3D.triggerGesture === "function") {
          window.Robot3D.triggerGesture(data.auto_redirect ? "celebrate" : "point");
        }
        if (data.auto_redirect && data.redirect_url) {
          scheduleRedirect(data.redirect_url, messagesEl);
        }
      }
    } catch (err) {
      typingEl.remove();
      _history.push({
        role: "assistant",
        content: `Connection error: ${err.message || "Unable to reach assistant API."}`,
        actions: [],
      });
      saveHistory();
      renderAllMessages(messagesEl, triggerFollowUp);
    } finally {
      _isSending = false;
      if (inputEl) {
        inputEl.disabled = false;
        inputEl.focus();
      }
      if (sendBtnEl) sendBtnEl.disabled = false;
    }
  }

  function clearHistory(messagesEl, onFollowUp) {
    cancelPendingRedirect();
    _history = [];
    saveHistory();
    renderAllMessages(messagesEl, onFollowUp);
  }

  function mountFloatingChatbot() {
    if (document.getElementById("ragChatbotPanel")) return;
    // On dedicated /assistant page, use the full-page chat instead of duplicate floating drawer
    if (window.location.pathname.startsWith("/assistant")) return;

    const dock = document.getElementById("robotAssistantDock");
    if (!dock) return;

    const panel = document.createElement("div");
    panel.id = "ragChatbotPanel";
    panel.className = "rag-chatbot-panel d-none";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "Agentic AI Project Chatbot");
    panel.innerHTML = `
      <div class="rag-chatbot-header">
        <div>
          <div class="fw-bold text-white d-flex align-items-center gap-2" style="font-size:15px;">
            <span>AI Project Assistant</span>
            <span class="rag-live-dot" title="Live DB Connected"></span>
          </div>
          <div data-rag-status-badge style="font-size:11.5px;color:#7eeeff;">RAG + Live DB</div>
        </div>
        <div class="d-flex align-items-center gap-1">
          <a href="/assistant" class="rag-icon-btn" title="Open Full FAQ Hub & Assistant" aria-label="Full Assistant">↗</a>
          <button type="button" id="ragClearChatBtn" class="rag-icon-btn" title="Clear Chat" aria-label="Clear Chat">↺</button>
          <button type="button" id="ragCloseChatBtn" class="rag-icon-btn" title="Close" aria-label="Close">✕</button>
        </div>
      </div>
      <div id="ragChatMessages" class="rag-chatbot-messages"></div>
      <form id="ragChatForm" class="rag-chatbot-input-bar">
        <input type="text" id="ragChatInput" class="rag-chatbot-input" placeholder="Ask any doubt or say 'Go to Payment'..." autocomplete="off" />
        <button type="submit" id="ragChatSendBtn" class="rag-chatbot-send-btn">Send</button>
      </form>
    `;

    dock.insertBefore(panel, dock.firstChild);

    const messagesEl = document.getElementById("ragChatMessages");
    const formEl = document.getElementById("ragChatForm");
    const inputEl = document.getElementById("ragChatInput");
    const sendBtnEl = document.getElementById("ragChatSendBtn");
    const closeBtn = document.getElementById("ragCloseChatBtn");
    const clearBtn = document.getElementById("ragClearChatBtn");
    const launcher = document.getElementById("robotDockLauncher");
    const oldBubble = document.getElementById("robotDockBubble");

    const triggerFollowUp = (q) => sendChatMessage(q, messagesEl, inputEl, sendBtnEl);
    renderAllMessages(messagesEl, triggerFollowUp);
    updateStatusBadges();

    function openPanel() {
      if (oldBubble) oldBubble.classList.add("d-none");
      panel.classList.remove("d-none");
      renderAllMessages(messagesEl, triggerFollowUp);
      if (!_statusInfo) fetchChatbotStatus();
      setTimeout(() => inputEl && inputEl.focus(), 60);
    }

    function togglePanel() {
      if (panel.classList.contains("d-none")) openPanel();
      else panel.classList.add("d-none");
    }

    // Intercept clicks on the 3D robot launcher to toggle the full RAG chatbot panel
    if (launcher && !launcher.dataset.ragBound) {
      launcher.dataset.ragBound = "1";
      launcher.title = "Open AI Project & Live-DB Assistant";
      launcher.addEventListener("click", (e) => {
        e.stopImmediatePropagation();
        togglePanel();
      }, true);
    }

    closeBtn.addEventListener("click", () => {
      cancelPendingRedirect();
      panel.classList.add("d-none");
    });

    clearBtn.addEventListener("click", () => {
      clearHistory(messagesEl, triggerFollowUp);
    });

    formEl.addEventListener("submit", (e) => {
      e.preventDefault();
      sendChatMessage(inputEl.value, messagesEl, inputEl, sendBtnEl);
    });
  }

  function mountFullPageChat(messagesId, formId, inputId, sendBtnId, clearBtnId) {
    const messagesEl = document.getElementById(messagesId);
    const formEl = document.getElementById(formId);
    const inputEl = document.getElementById(inputId);
    const sendBtnEl = document.getElementById(sendBtnId);
    const clearBtn = document.getElementById(clearBtnId);
    if (!messagesEl || !formEl || !inputEl) return;

    const triggerFollowUp = (q) => sendChatMessage(q, messagesEl, inputEl, sendBtnEl);
    renderAllMessages(messagesEl, triggerFollowUp);
    fetchChatbotStatus();

    formEl.addEventListener("submit", (e) => {
      e.preventDefault();
      sendChatMessage(inputEl.value, messagesEl, inputEl, sendBtnEl);
    });

    if (clearBtn) {
      clearBtn.addEventListener("click", () => clearHistory(messagesEl, triggerFollowUp));
    }

    return {
      ask: (q) => sendChatMessage(q, messagesEl, inputEl, sendBtnEl),
    };
  }

  function bootChatbot() {
    loadHistory();
    fetchChatbotStatus();
    // Wait briefly if robot3d.js hasn't mounted the dock yet
    if (document.getElementById("robotAssistantDock")) {
      mountFloatingChatbot();
    } else {
      let tries = 0;
      const timer = setInterval(() => {
        tries += 1;
        if (document.getElementById("robotAssistantDock")) {
          clearInterval(timer);
          mountFloatingChatbot();
        } else if (tries > 25) {
          clearInterval(timer);
        }
      }, 120);
    }
  }

  window.ProjectChatbot = {
    boot: bootChatbot,
    mountFloatingChatbot,
    mountFullPageChat,
    fetchChatbotStatus,
    formatChatMarkdown,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootChatbot);
  } else {
    bootChatbot();
  }
})();
