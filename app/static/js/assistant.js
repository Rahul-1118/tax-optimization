/**
 * Advanced Conversational AI Tax Assistant Frontend
 *
 * Features:
 * - Real Server-Sent Events (SSE) token streaming from local Ollama
 * - Stop Generating (AbortController) & Regenerate Response
 * - Strict HTML escaping BEFORE safe Markdown rendering (headings, tables, lists, code)
 * - Conversation search, create, rename, clear (confirm), and delete
 * - Per-message Copy, Listen (Web Speech TTS), Helpful / Not Helpful / Report Error feedback
 * - Enter to send, Shift+Enter for new line, clickable auto-send welcome prompts
 */
(function () {
  "use strict";

  const root = document.getElementById("ai-assistant-root");
  if (!root) return;

  let activeConvId = root.getAttribute("data-active-conv-id")
    ? Number(root.getAttribute("data-active-conv-id"))
    : null;
  const defaultFy = root.getAttribute("data-default-fy") || "2025-26";
  let streamAbort = null;

  const messagesEl =
    document.getElementById("chat-messages") ||
    document.querySelector("[data-chat-messages]");
  const convListEl = document.getElementById("conversation-list");
  const searchInput = document.getElementById("conv-search-input");
  const focusSearchBtn = document.getElementById("btn-focus-search");
  const collapseBtn = document.getElementById("btn-sidebar-collapse");
  const expandBtn = document.getElementById("btn-sidebar-expand");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("btn-send");
  const stopBtn = document.getElementById("btn-stop");
  const newChatBtn = document.getElementById("btn-new-chat");
  const clearChatBtn = document.getElementById("btn-clear-chat");
  const includePersonalEl = document.getElementById("include-personal-toggle");
  const loadingEl = document.getElementById("chat-loading");
  const statusTextEl = document.getElementById("chat-status-text");
  const errorEl = document.getElementById("chat-error");

  const micBtn = document.getElementById("btn-mic");
  const voiceToggle = document.getElementById("voice-output-toggle");
  const voiceSupportNote = document.getElementById("voice-support-note");
  const speechControls = document.getElementById("speech-controls");
  const speechPauseBtn = document.getElementById("btn-speech-pause");
  const speechStopBtn = document.getElementById("btn-speech-stop");

  function getCsrf() {
    return window.AppFoundation && typeof window.AppFoundation.getCsrfToken === "function"
      ? window.AppFoundation.getCsrfToken()
      : "";
  }

  function escapeHtml(raw) {
    return String(raw || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function inlineFormat(text) {
    return text
      .replace(/`([^`]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\*([^*]+)\*/g, "<em>$1</em>");
  }

  /**
   * Escape HTML FIRST, then render a rich safe Markdown subset (headings,
   * bullet & numbered lists, tables, horizontal rules, inline code/bold/italic).
   */
  function renderSafeMarkdown(rawText) {
    const escaped = escapeHtml(rawText);
    const lines = escaped.split(/\r?\n/);
    const out = [];
    let listType = null;
    let inTable = false;

    function closeList() {
      if (listType) {
        out.push(listType === "ol" ? "</ol>" : "</ul>");
        listType = null;
      }
    }
    function closeTable() {
      if (inTable) {
        out.push("</tbody></table></div>");
        inTable = false;
      }
    }

    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i];
      const trimmed = line.trim();

      // Markdown table row detection
      if (/^\|.+\|$/.test(trimmed)) {
        const cells = trimmed
          .slice(1, -1)
          .split("|")
          .map(function (c) { return c.trim(); });
        // Skip separator row like | --- | --- |
        if (cells.every(function (c) { return /^:?-{2,}:?$/.test(c); })) {
          continue;
        }
        closeList();
        const nextLine = (lines[i + 1] || "").trim();
        const isHeader =
          !inTable &&
          /^\|.+\|$/.test(nextLine) &&
          nextLine
            .slice(1, -1)
            .split("|")
            .every(function (c) { return /^:?-{2,}:?$/.test(c.trim()); });

        if (!inTable) {
          out.push('<div class="table-responsive chat-table-wrap"><table class="data-table chat-md-table">');
          if (isHeader) {
            out.push("<thead><tr>" + cells.map(function (c) { return "<th>" + inlineFormat(c) + "</th>"; }).join("") + "</tr></thead><tbody>");
            inTable = true;
            continue;
          }
          out.push("<tbody>");
          inTable = true;
        }
        out.push("<tr>" + cells.map(function (c) { return "<td>" + inlineFormat(c) + "</td>"; }).join("") + "</tr>");
        continue;
      } else {
        closeTable();
      }

      if (/^---+$/.test(trimmed)) {
        closeList();
        out.push("<hr>");
      } else if (/^###\s+/.test(trimmed)) {
        closeList();
        out.push("<h4>" + inlineFormat(trimmed.replace(/^###\s+/, "")) + "</h4>");
      } else if (/^##\s+/.test(trimmed)) {
        closeList();
        out.push("<h3>" + inlineFormat(trimmed.replace(/^##\s+/, "")) + "</h3>");
      } else if (/^#\s+/.test(trimmed)) {
        closeList();
        out.push("<h3>" + inlineFormat(trimmed.replace(/^#\s+/, "")) + "</h3>");
      } else if (/^\d+\.\s+/.test(trimmed)) {
        if (listType !== "ol") {
          closeList();
          out.push("<ol>");
          listType = "ol";
        }
        out.push("<li>" + inlineFormat(trimmed.replace(/^\d+\.\s+/, "")) + "</li>");
      } else if (/^[-*]\s+/.test(trimmed)) {
        if (listType !== "ul") {
          closeList();
          out.push("<ul>");
          listType = "ul";
        }
        out.push("<li>" + inlineFormat(trimmed.replace(/^[-*]\s+/, "")) + "</li>");
      } else if (trimmed === "") {
        closeList();
      } else {
        closeList();
        out.push("<p>" + inlineFormat(line) + "</p>");
      }
    }
    closeList();
    closeTable();
    return out.join("");
  }

  function showError(msg) {
    if (!errorEl) return;
    errorEl.textContent = msg;
    errorEl.hidden = false;
  }

  function clearError() {
    if (!errorEl) return;
    errorEl.hidden = true;
    errorEl.textContent = "";
  }

  function setStreamingState(isBusy) {
    if (loadingEl) loadingEl.hidden = !isBusy;
    if (sendBtn) sendBtn.hidden = isBusy;
    if (stopBtn) stopBtn.hidden = !isBusy;
    if (chatInput) chatInput.disabled = isBusy;
  }

  function scrollToBottom() {
    if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderWelcomeScreen() {
    messagesEl.innerHTML =
      '<div class="ta-welcome" id="chat-welcome">' +
      '<span class="ta-welcome-badge">Verified Indian Tax Library &middot; Deterministic Tax Engine</span>' +
      "<h1>Your Personal AI Tax Assistant</h1>" +
      "<p>Understand Indian income tax, calculate your tax, explore deductions and make informed financial decisions.</p>" +
      '<div class="ta-prompt-grid" id="suggested-prompts">' +
      [
        "Explain Indian income tax from the beginning.",
        "What are the old and new tax regimes?",
        "Explain Section 80C with examples.",
        "Calculate my income tax.",
        "How can I save tax legally?",
        "Explain Form 16.",
        "What is the difference between gross income and taxable income?",
        "Explain capital gains tax.",
      ]
        .map(function (p) {
          return '<button type="button" class="ta-prompt-card" data-suggested-prompt="' + escapeHtml(p) + '">' + escapeHtml(p) + "</button>";
        })
        .join("") +
      "</div></div>";
  }

  function attachSourcesAndFeedback(article, msg) {
    const meta = msg.metadata || {};
    if (Array.isArray(meta.sources) && meta.sources.length) {
      const det = document.createElement("details");
      det.className = "chat-sources";
      const sum = document.createElement("summary");
      sum.textContent = "Official sources (" + meta.sources.length + ")";
      det.appendChild(sum);
      const ul = document.createElement("ul");
      meta.sources.forEach(function (src) {
        const li = document.createElement("li");
        const st = document.createElement("strong");
        st.textContent = src.topic || "";
        li.appendChild(st);
        li.appendChild(document.createTextNode(" (" + (src.source_name || "") + ") "));
        if (src.library_url && src.library_url.startsWith("/library/")) {
          const la = document.createElement("a");
          la.href = src.library_url;
          la.textContent = "View in Library";
          li.appendChild(la);
          li.appendChild(document.createTextNode(" · "));
        }
        if (src.source_url && /^https:\/\//i.test(src.source_url)) {
          const a = document.createElement("a");
          a.href = src.source_url;
          a.target = "_blank";
          a.rel = "noopener noreferrer";
          a.textContent = "Official Link";
          li.appendChild(a);
        }
        ul.appendChild(li);
      });
      det.appendChild(ul);
      article.appendChild(det);
    }
    if (msg.id) {
      const fb = document.createElement("div");
      fb.className = "chat-feedback-bar";
      [
        ["helpful", "Helpful", ""],
        ["not_helpful", "Not helpful", ""],
        ["incorrect_tax", "Report incorrect answer", " feedback-btn-warn"],
      ].forEach(function (item) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "feedback-btn" + item[2] + (msg.feedback === item[0] ? " is-active" : "");
        b.textContent = item[1];
        b.setAttribute("data-feedback", item[0]);
        b.setAttribute("data-msg-id", String(msg.id));
        fb.appendChild(b);
      });
      article.appendChild(fb);
    }
  }

  function refreshRegenerateButtons() {
    messagesEl.querySelectorAll("[data-regenerate-msg]").forEach(function (b) { b.remove(); });
    const assistants = messagesEl.querySelectorAll(".chat-bubble-assistant");
    if (!assistants.length) return;
    const last = assistants[assistants.length - 1];
    const actions = last.querySelector(".bubble-actions");
    if (!actions) return;
    const regen = document.createElement("button");
    regen.type = "button";
    regen.className = "bubble-action-btn";
    regen.textContent = "Regenerate";
    regen.setAttribute("data-regenerate-msg", "");
    actions.appendChild(regen);
  }

  function createBubble(msg) {
    const welcome = document.getElementById("chat-welcome");
    if (welcome) welcome.remove();

    const article = document.createElement("article");
    article.className = "chat-bubble chat-bubble-" + (msg.role === "user" ? "user" : "assistant");
    if (msg.id) article.setAttribute("data-msg-id", String(msg.id));

    const meta = document.createElement("div");
    meta.className = "chat-bubble-meta";
    const who = document.createElement("span");
    const modelTag = msg.metadata && msg.metadata.model ? " · " + msg.metadata.model : "";
    who.textContent =
      (msg.role === "user" ? "You" : "AI Tax Assistant") +
      (msg.created_at ? " · " + msg.created_at : "") +
      modelTag;
    meta.appendChild(who);

    if (msg.role === "assistant") {
      const actions = document.createElement("span");
      actions.className = "bubble-actions";
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "bubble-action-btn";
      copyBtn.textContent = "Copy";
      copyBtn.setAttribute("data-copy-msg", "");
      const speakBtn = document.createElement("button");
      speakBtn.type = "button";
      speakBtn.className = "bubble-action-btn";
      speakBtn.textContent = "Listen";
      speakBtn.setAttribute("data-speak-msg", "");
      actions.appendChild(copyBtn);
      actions.appendChild(speakBtn);
      meta.appendChild(actions);
    }

    const body = document.createElement("div");
    body.className = "chat-bubble-body";
    body.setAttribute("data-raw-markdown", msg.content || "");
    body.innerHTML = renderSafeMarkdown(msg.content || "");

    article.appendChild(meta);
    article.appendChild(body);
    if (msg.role === "assistant" && msg.id) {
      attachSourcesAndFeedback(article, msg);
    }
    messagesEl.appendChild(article);
    scrollToBottom();
    return article;
  }

  // Upgrade server-rendered messages with safe rich Markdown
  document.querySelectorAll("[data-raw-markdown]").forEach(function (node) {
    node.innerHTML = renderSafeMarkdown(node.getAttribute("data-raw-markdown") || "");
  });
  scrollToBottom();

  async function apiJson(url, options) {
    const headers = Object.assign(
      { "Content-Type": "application/json", "X-CSRFToken": getCsrf() },
      (options && options.headers) || {}
    );
    const resp = await fetch(url, Object.assign({}, options, { headers: headers }));
    let data = {};
    try {
      data = await resp.json();
    } catch (_err) {
      data = {};
    }
    if (!resp.ok) throw new Error(data.error || "Request failed (" + resp.status + ").");
    return data;
  }

  function buildConvListItem(conv) {
    const li = document.createElement("li");
    li.className = "conv-item";
    li.setAttribute("data-conv-id", String(conv.id));

    const selectBtn = document.createElement("button");
    selectBtn.type = "button";
    selectBtn.className = "conv-select";
    selectBtn.setAttribute("data-select-conv", String(conv.id));

    const title = document.createElement("span");
    title.className = "conv-title";
    title.textContent = conv.title;
    const time = document.createElement("span");
    time.className = "conv-time";
    time.textContent = conv.updated_at || "";
    selectBtn.appendChild(title);
    selectBtn.appendChild(time);

    const actions = document.createElement("div");
    actions.className = "conv-actions";
    const renameBtn = document.createElement("button");
    renameBtn.type = "button";
    renameBtn.className = "conv-icon-btn";
    renameBtn.setAttribute("data-rename-conv", String(conv.id));
    renameBtn.textContent = "Rename";
    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "conv-icon-btn conv-icon-danger";
    deleteBtn.setAttribute("data-delete-conv", String(conv.id));
    deleteBtn.textContent = "Delete";
    actions.appendChild(renameBtn);
    actions.appendChild(deleteBtn);

    li.appendChild(selectBtn);
    li.appendChild(actions);
    return li;
  }

  function setActiveSidebarItem(convId) {
    convListEl.querySelectorAll(".conv-item").forEach(function (el) {
      el.classList.toggle("is-active", Number(el.getAttribute("data-conv-id")) === Number(convId));
    });
  }

  async function ensureConversation() {
    if (activeConvId) return activeConvId;
    const created = await apiJson("/assistant/conversations", {
      method: "POST",
      body: JSON.stringify({ financial_year: defaultFy }),
    });
    activeConvId = created.conversation.id;
    root.setAttribute("data-active-conv-id", String(activeConvId));
    const empty = document.getElementById("conv-empty-state");
    if (empty) empty.remove();
    convListEl.prepend(buildConvListItem(created.conversation));
    setActiveSidebarItem(activeConvId);
    return activeConvId;
  }

  async function loadConversation(convId) {
    clearError();
    try {
      const data = await apiJson("/assistant/conversations/" + convId, { method: "GET" });
      activeConvId = data.conversation.id;
      root.setAttribute("data-active-conv-id", String(activeConvId));
      setActiveSidebarItem(activeConvId);
      messagesEl.innerHTML = "";
      if (!data.messages.length) {
        renderWelcomeScreen();
      } else {
        data.messages.forEach(createBubble);
        refreshRegenerateButtons();
      }
    } catch (err) {
      showError(err.message);
    }
  }

  async function runSseStream(url, payload, options) {
    clearError();
    setStreamingState(true);
    streamAbort = new AbortController();

    let liveArticle = null;
    let liveBody = null;
    let accumulated = "";

    function ensureLiveBubble() {
      if (!liveArticle) {
        if (loadingEl) loadingEl.hidden = true;
        liveArticle = createBubble({ role: "assistant", content: "", created_at: "streaming..." });
        liveBody = liveArticle.querySelector(".chat-bubble-body");
      }
    }

    try {
      const resp = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrf() },
        body: JSON.stringify(payload),
        signal: streamAbort.signal,
      });
      if (!resp.ok || !resp.body) {
        let msg = "Stream failed (" + resp.status + ").";
        try {
          const j = await resp.json();
          if (j.error) msg = j.error;
        } catch (_e) { /* noop */ }
        throw new Error(msg);
      }

      const reader = resp.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const result = await reader.read();
        if (result.done) break;
        buffer += decoder.decode(result.value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (let i = 0; i < frames.length; i += 1) {
          const frame = frames[i];
          const eventMatch = frame.match(/^event:\s*(.+)$/m);
          const dataMatch = frame.match(/^data:\s*(.+)$/m);
          if (!eventMatch || !dataMatch) continue;
          const ev = eventMatch[1].trim();
          let data = {};
          try {
            data = JSON.parse(dataMatch[1]);
          } catch (_e) {
            continue;
          }

          if (ev === "status" && data.label) {
            if (statusTextEl) statusTextEl.textContent = data.label;
            if (loadingEl) loadingEl.hidden = false;
          } else if (ev === "user_message" && !(options && options.skipUserAppend)) {
            createBubble(data.user_message);
            const titleNode = convListEl.querySelector(
              '.conv-item[data-conv-id="' + activeConvId + '"] .conv-title'
            );
            if (titleNode && data.conversation_title) titleNode.textContent = data.conversation_title;
          } else if (ev === "token" && data.delta) {
            ensureLiveBubble();
            accumulated += data.delta;
            liveBody.setAttribute("data-raw-markdown", accumulated);
            liveBody.innerHTML = renderSafeMarkdown(accumulated);
            scrollToBottom();
          } else if (ev === "done" && data.assistant_message) {
            if (liveArticle) liveArticle.remove();
            createBubble(data.assistant_message);
            refreshRegenerateButtons();
            if (voiceToggle && voiceToggle.checked) {
              speakText(data.assistant_message.content);
            }
          } else if (ev === "error") {
            showError(data.error || "AI generation failed.");
          }
        }
      }
    } catch (err) {
      if (err && err.name === "AbortError") {
        showError("Generation stopped. Incomplete reply was not saved.");
      } else {
        showError((err && err.message) || "Connection interrupted.");
      }
    } finally {
      streamAbort = null;
      setStreamingState(false);
      if (chatInput) chatInput.focus();
    }
  }

  async function submitPrompt(text) {
    const cleaned = (text || "").trim();
    if (!cleaned) {
      showError("Please enter a tax question before sending.");
      return;
    }
    try {
      const convId = await ensureConversation();
      chatInput.value = "";
      chatInput.style.height = "";
      await runSseStream("/assistant/conversations/" + convId + "/stream", {
        message: cleaned,
        include_personal_data: Boolean(includePersonalEl && includePersonalEl.checked),
      });
    } catch (err) {
      showError(err.message);
    }
  }

  if (chatForm) {
    chatForm.addEventListener("submit", function (event) {
      event.preventDefault();
      submitPrompt(chatInput.value);
    });
  }

  // Enter to send, Shift+Enter for new line + auto-resize
  if (chatInput) {
    chatInput.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        if (!sendBtn.hidden) submitPrompt(chatInput.value);
      }
    });
    chatInput.addEventListener("input", function () {
      chatInput.style.height = "auto";
      chatInput.style.height = Math.min(chatInput.scrollHeight, 180) + "px";
    });
  }

  if (collapseBtn) {
    collapseBtn.addEventListener("click", function () {
      root.classList.toggle("is-sidebar-collapsed");
      root.classList.remove("is-mobile-open");
    });
  }
  if (expandBtn) {
    expandBtn.addEventListener("click", function () {
      if (window.innerWidth <= 900) {
        root.classList.toggle("is-mobile-open");
      } else {
        root.classList.toggle("is-sidebar-collapsed");
      }
    });
  }
  if (focusSearchBtn && searchInput) {
    focusSearchBtn.addEventListener("click", function () {
      root.classList.remove("is-sidebar-collapsed");
      searchInput.focus();
    });
  }

  if (stopBtn) {
    stopBtn.addEventListener("click", function () {
      if (streamAbort) streamAbort.abort();
    });
  }

  if (newChatBtn) {
    newChatBtn.addEventListener("click", async function () {
      clearError();
      try {
        const created = await apiJson("/assistant/conversations", {
          method: "POST",
          body: JSON.stringify({ financial_year: defaultFy }),
        });
        const empty = document.getElementById("conv-empty-state");
        if (empty) empty.remove();
        convListEl.prepend(buildConvListItem(created.conversation));
        await loadConversation(created.conversation.id);
      } catch (err) {
        showError(err.message);
      }
    });
  }

  if (clearChatBtn) {
    clearChatBtn.addEventListener("click", async function () {
      if (!activeConvId) return;
      if (!window.confirm("Clear all messages in this conversation?")) return;
      try {
        await apiJson("/assistant/conversations/" + activeConvId + "/clear", { method: "POST" });
        const titleNode = convListEl.querySelector(
          '.conv-item[data-conv-id="' + activeConvId + '"] .conv-title'
        );
        if (titleNode) titleNode.textContent = "New Tax Chat";
        renderWelcomeScreen();
      } catch (err) {
        showError(err.message);
      }
    });
  }

  // Live conversation history search
  if (searchInput) {
    let searchTimer = null;
    searchInput.addEventListener("input", function () {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(async function () {
        const q = searchInput.value.trim();
        try {
          const data = await apiJson(
            "/assistant/conversations" + (q ? "?q=" + encodeURIComponent(q) : ""),
            { method: "GET" }
          );
          convListEl.innerHTML = "";
          if (!data.conversations.length) {
            const li = document.createElement("li");
            li.className = "conv-empty";
            li.textContent = q ? "No matching conversations." : "No conversations yet.";
            convListEl.appendChild(li);
          } else {
            data.conversations.forEach(function (c) {
              convListEl.appendChild(buildConvListItem(c));
            });
            setActiveSidebarItem(activeConvId);
          }
        } catch (err) {
          showError(err.message);
        }
      }, 220);
    });
  }

  // Delegated actions: prompts, copy, listen, regenerate, feedback, sidebar CRUD
  document.addEventListener("click", async function (event) {
    const promptBtn = event.target.closest("[data-suggested-prompt]");
    if (promptBtn) {
      await submitPrompt(promptBtn.getAttribute("data-suggested-prompt") || "");
      return;
    }

    const copyBtn = event.target.closest("[data-copy-msg]");
    if (copyBtn) {
      const bubble = copyBtn.closest(".chat-bubble");
      const raw = bubble ? bubble.querySelector("[data-raw-markdown]") : null;
      if (raw && navigator.clipboard) {
        try {
          await navigator.clipboard.writeText(raw.getAttribute("data-raw-markdown") || "");
          copyBtn.textContent = "Copied";
          setTimeout(function () { copyBtn.textContent = "Copy"; }, 1500);
        } catch (_err) {
          showError("Could not copy response.");
        }
      }
      return;
    }

    const speakBtn = event.target.closest("[data-speak-msg]");
    if (speakBtn) {
      const bubble = speakBtn.closest(".chat-bubble");
      const raw = bubble ? bubble.querySelector("[data-raw-markdown]") : null;
      if (raw) speakText(raw.getAttribute("data-raw-markdown") || "");
      return;
    }

    const regenBtn = event.target.closest("[data-regenerate-msg]");
    if (regenBtn && activeConvId) {
      const bubble = regenBtn.closest(".chat-bubble");
      if (bubble) bubble.remove();
      await runSseStream(
        "/assistant/conversations/" + activeConvId + "/regenerate",
        { include_personal_data: Boolean(includePersonalEl && includePersonalEl.checked) },
        { skipUserAppend: true }
      );
      return;
    }

    const fbBtn = event.target.closest("[data-feedback]");
    if (fbBtn) {
      const msgId = Number(fbBtn.getAttribute("data-msg-id"));
      const rating = fbBtn.getAttribute("data-feedback");
      let comment = "";
      if (rating === "incorrect_tax") {
        comment = window.prompt("Briefly describe what looks incorrect (optional):") || "";
      }
      try {
        await apiJson("/assistant/messages/" + msgId + "/feedback", {
          method: "POST",
          body: JSON.stringify({ rating: rating, comment: comment }),
        });
        const bar = fbBtn.closest(".chat-feedback-bar");
        if (bar) {
          bar.querySelectorAll(".feedback-btn").forEach(function (b) { b.classList.remove("is-active"); });
          fbBtn.classList.add("is-active");
        }
      } catch (err) {
        showError(err.message);
      }
      return;
    }

    const selectBtn = event.target.closest("[data-select-conv]");
    if (selectBtn) {
      await loadConversation(Number(selectBtn.getAttribute("data-select-conv")));
      return;
    }

    const renameBtn = event.target.closest("[data-rename-conv]");
    if (renameBtn) {
      const cid = Number(renameBtn.getAttribute("data-rename-conv"));
      const currentTitle =
        convListEl.querySelector('.conv-item[data-conv-id="' + cid + '"] .conv-title')
          ?.textContent || "";
      const nextTitle = window.prompt("Rename conversation:", currentTitle);
      if (nextTitle && nextTitle.trim()) {
        try {
          const res = await apiJson("/assistant/conversations/" + cid + "/rename", {
            method: "POST",
            body: JSON.stringify({ title: nextTitle.trim() }),
          });
          const titleNode = convListEl.querySelector(
            '.conv-item[data-conv-id="' + cid + '"] .conv-title'
          );
          if (titleNode) titleNode.textContent = res.title;
        } catch (err) {
          showError(err.message);
        }
      }
      return;
    }

    const delBtn = event.target.closest("[data-delete-conv]");
    if (delBtn) {
      const cid = Number(delBtn.getAttribute("data-delete-conv"));
      if (!window.confirm("Delete this conversation permanently?")) return;
      try {
        await apiJson("/assistant/conversations/" + cid + "/delete", { method: "POST" });
        const item = convListEl.querySelector('.conv-item[data-conv-id="' + cid + '"]');
        if (item) item.remove();
        if (activeConvId === cid) {
          activeConvId = null;
          root.setAttribute("data-active-conv-id", "");
          renderWelcomeScreen();
        }
      } catch (err) {
        showError(err.message);
      }
    }
  });

  // -------------------------------------------------------------------------
  // Browser-Native Voice Input & Speech Synthesis
  // -------------------------------------------------------------------------
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const hasTts = typeof window.speechSynthesis !== "undefined";
  let recognition = null;
  let listening = false;

  if (voiceSupportNote) {
    if (SpeechRecognition && hasTts) {
      voiceSupportNote.textContent = "Voice input & read-aloud ready (processed in browser).";
    } else if (SpeechRecognition) {
      voiceSupportNote.textContent = "Voice input supported; read-aloud unavailable.";
    } else if (hasTts) {
      voiceSupportNote.textContent = "Read-aloud supported; voice input unavailable.";
    } else {
      voiceSupportNote.textContent = "Voice unsupported — text chat works normally.";
    }
  }

  if (SpeechRecognition && micBtn) {
    micBtn.hidden = false;
    recognition = new SpeechRecognition();
    recognition.lang = "en-IN";
    recognition.interimResults = false;
    recognition.maxAlternatives = 1;
    recognition.onresult = function (event) {
      const transcript = event.results[0][0].transcript || "";
      chatInput.value = (chatInput.value ? chatInput.value + " " : "") + transcript.trim();
      chatInput.focus();
    };
    recognition.onerror = function (event) {
      showError(
        event.error === "not-allowed" || event.error === "permission-denied"
          ? "Microphone permission denied. Please allow access or type your question."
          : "Voice capture failed. Please try again or type your question."
      );
    };
    recognition.onend = function () {
      listening = false;
      micBtn.textContent = "Mic";
      micBtn.setAttribute("aria-pressed", "false");
    };
    micBtn.addEventListener("click", function () {
      clearError();
      if (!listening) {
        try {
          listening = true;
          micBtn.textContent = "Stop";
          micBtn.setAttribute("aria-pressed", "true");
          recognition.start();
        } catch (_err) {
          listening = false;
          micBtn.textContent = "Mic";
          micBtn.setAttribute("aria-pressed", "false");
        }
      } else {
        recognition.stop();
      }
    });
  }

  function speakText(rawText) {
    if (!hasTts) {
      showError("Read-aloud is not supported in this browser.");
      return;
    }
    const cleanText = String(rawText || "").replace(/[*_`#|]/g, " ");
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(cleanText);
    utterance.lang = "en-IN";
    utterance.onstart = function () {
      if (speechControls) speechControls.hidden = false;
      if (speechPauseBtn) speechPauseBtn.textContent = "Pause";
    };
    utterance.onend = function () { if (speechControls) speechControls.hidden = true; };
    utterance.onerror = function () { if (speechControls) speechControls.hidden = true; };
    window.speechSynthesis.speak(utterance);
  }

  if (speechPauseBtn && hasTts) {
    speechPauseBtn.addEventListener("click", function () {
      if (window.speechSynthesis.paused) {
        window.speechSynthesis.resume();
        speechPauseBtn.textContent = "Pause";
      } else {
        window.speechSynthesis.pause();
        speechPauseBtn.textContent = "Resume";
      }
    });
  }
  if (speechStopBtn && hasTts) {
    speechStopBtn.addEventListener("click", function () {
      window.speechSynthesis.cancel();
      if (speechControls) speechControls.hidden = true;
    });
  }
})();
