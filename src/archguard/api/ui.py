"""Self-contained HTML/CSS/JS Web UI for ArchGuard RFP submission, SSE stream, and HITL review."""

_WEB_UI_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>ArchGuard ADK — RFP Audit &amp; ADR Review</title>
  <style>
    :root {
      --bg: #f4f6f8;
      --surface: #ffffff;
      --border: #d8dee6;
      --text: #17212b;
      --muted: #52606d;
      --accent: #0f5cc0;
      --accent-hover: #0b499c;
      --success-bg: #e7f6ec;
      --success-border: #8ad1a1;
      --success-text: #125b2d;
      --warn-bg: #fff7e6;
      --warn-border: #f0c36d;
      --warn-text: #7a4f01;
      --error-bg: #fdecec;
      --error-border: #f1a1a1;
      --error-text: #8b1e1e;
      --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    header {
      background: #102a43;
      color: #ffffff;
      padding: 1rem 1.5rem;
      border-bottom: 3px solid var(--accent);
    }
    header h1 {
      margin: 0;
      font-size: 1.25rem;
    }
    header p {
      margin: 0.25rem 0 0;
      font-size: 0.9rem;
      color: #cbd5e1;
    }
    main {
      max-width: 1080px;
      margin: 1.5rem auto;
      padding: 0 1rem 2rem;
      display: grid;
      gap: 1.25rem;
    }
    .card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 1.25rem;
    }
    .card h2 {
      margin: 0 0 0.75rem;
      font-size: 1.1rem;
    }
    .row {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 0.75rem;
      margin-bottom: 0.75rem;
    }
    label {
      display: block;
      font-size: 0.85rem;
      font-weight: 600;
      margin-bottom: 0.25rem;
      color: var(--muted);
    }
    input[type="text"], textarea {
      width: 100%;
      padding: 0.55rem 0.7rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      font: inherit;
      color: var(--text);
      background: #ffffff;
    }
    textarea {
      min-height: 130px;
      resize: vertical;
      font-family: var(--sans);
    }
    .actions {
      display: flex;
      gap: 0.75rem;
      align-items: center;
      flex-wrap: wrap;
      margin-top: 0.75rem;
    }
    button {
      background: var(--accent);
      color: #ffffff;
      border: none;
      border-radius: 6px;
      padding: 0.6rem 1.1rem;
      font: inherit;
      font-weight: 600;
      cursor: pointer;
    }
    button:hover:not(:disabled) {
      background: var(--accent-hover);
    }
    button:disabled {
      opacity: 0.55;
      cursor: not-allowed;
    }
    button.secondary {
      background: #486581;
    }
    .badge {
      display: inline-block;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 600;
      border: 1px solid var(--border);
      background: #f0f4f8;
    }
    .badge.awaiting_hitl {
      background: var(--warn-bg);
      border-color: var(--warn-border);
      color: var(--warn-text);
    }
    .badge.completed {
      background: var(--success-bg);
      border-color: var(--success-border);
      color: var(--success-text);
    }
    .alert {
      padding: 0.75rem 1rem;
      border-radius: 6px;
      border: 1px solid var(--border);
      margin-top: 0.75rem;
      font-size: 0.9rem;
    }
    .alert.error {
      background: var(--error-bg);
      border-color: var(--error-border);
      color: var(--error-text);
    }
    .alert.success {
      background: var(--success-bg);
      border-color: var(--success-border);
      color: var(--success-text);
    }
    .stage-log {
      list-style: none;
      margin: 0;
      padding: 0;
      display: grid;
      gap: 0.45rem;
      max-height: 260px;
      overflow-y: auto;
    }
    .stage-log li {
      font-family: var(--mono);
      font-size: 0.82rem;
      padding: 0.45rem 0.65rem;
      background: #f8fafc;
      border: 1px solid var(--border);
      border-radius: 5px;
    }
    .adr-section {
      margin-top: 0.9rem;
    }
    .adr-section h3 {
      margin: 0 0 0.35rem;
      font-size: 0.95rem;
      color: #243b53;
    }
    .adr-text {
      margin: 0;
      white-space: pre-wrap;
    }
    .risk-item {
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 0.65rem 0.8rem;
      margin-bottom: 0.5rem;
      background: #fcfdff;
    }
    .hidden { display: none; }
    .muted { color: var(--muted); font-size: 0.85rem; }
  </style>
</head>
<body>
  <header>
    <h1>ArchGuard ADK</h1>
    <p>
      Submit a technical proposal / RFP, monitor live audit stages, and review the ADR
      before HITL approval.
    </p>
  </header>

  <main>
    <section class="card">
      <h2>1. Submit Technical Proposal / RFP</h2>
      <form id="rfp-form">
        <div class="row">
          <div>
            <label for="user-id">User ID</label>
            <input id="user-id" name="user_id" type="text" value="default_user" required />
          </div>
          <div>
            <label for="session-id">Session ID (optional)</label>
            <input
              id="session-id"
              name="session_id"
              type="text"
              placeholder="Auto-generated if blank"
            />
          </div>
        </div>
        <div>
          <label for="proposal-text">Proposal / RFP Text</label>
          <textarea
            id="proposal-text"
            name="proposal_text"
            placeholder="Describe architecture, data flows, NFRs, and constraints..."
            required
          ></textarea>
        </div>
        <div class="actions">
          <button id="submit-btn" type="submit">Run Audit (SSE Stream)</button>
          <button id="load-session-btn" type="button" class="secondary">
            Load Existing Session
          </button>
          <span id="stream-status" class="muted">Idle</span>
        </div>
      </form>
      <div id="submit-error" class="alert error hidden" role="alert"></div>
    </section>

    <section class="card">
      <h2>2. Live Audit Stream</h2>
      <div class="actions" style="margin-top: 0; margin-bottom: 0.75rem;">
        <span class="muted">Session:</span>
        <strong id="active-session-id">-</strong>
        <span id="session-status-badge" class="badge">none</span>
      </div>
      <ul id="stage-log" class="stage-log"></ul>
    </section>

    <section id="adr-card" class="card hidden">
      <h2>3. Architecture Decision Record (Draft)</h2>
      <div id="adr-content"></div>
    </section>

    <section id="hitl-card" class="card hidden">
      <h2>4. Human-in-the-Loop (HITL) Approval</h2>
      <p class="muted">
        Explicit architect approval is required before publishing the ADR artifact.
      </p>
      <form id="approve-form">
        <div class="row">
          <div>
            <label for="artifact-filename">Target Artifact Filename</label>
            <input id="artifact-filename" name="filename" type="text" value="adr.md" required />
          </div>
          <div>
            <label for="approved-by">Approved By (optional)</label>
            <input
              id="approved-by"
              name="approved_by"
              type="text"
              placeholder="architect@example.com"
            />
          </div>
        </div>
        <div>
          <label for="approval-comment">Approval Note (optional)</label>
          <input
            id="approval-comment"
            name="comment"
            type="text"
            placeholder="Reviewed risks and policy references."
          />
        </div>
        <div class="actions">
          <button id="approve-btn" type="submit">Approve &amp; Publish ADR</button>
        </div>
      </form>
      <div id="approve-error" class="alert error hidden" role="alert"></div>
      <div id="approve-success" class="alert success hidden"></div>
    </section>
  </main>

  <script>
    (function () {
      const rfpForm = document.getElementById("rfp-form");
      const userIdInput = document.getElementById("user-id");
      const sessionIdInput = document.getElementById("session-id");
      const proposalInput = document.getElementById("proposal-text");
      const submitBtn = document.getElementById("submit-btn");
      const loadSessionBtn = document.getElementById("load-session-btn");
      const streamStatus = document.getElementById("stream-status");
      const submitError = document.getElementById("submit-error");

      const activeSessionEl = document.getElementById("active-session-id");
      const statusBadgeEl = document.getElementById("session-status-badge");
      const stageLogEl = document.getElementById("stage-log");

      const adrCard = document.getElementById("adr-card");
      const adrContent = document.getElementById("adr-content");

      const hitlCard = document.getElementById("hitl-card");
      const approveForm = document.getElementById("approve-form");
      const filenameInput = document.getElementById("artifact-filename");
      const approvedByInput = document.getElementById("approved-by");
      const commentInput = document.getElementById("approval-comment");
      const approveBtn = document.getElementById("approve-btn");
      const approveError = document.getElementById("approve-error");
      const approveSuccess = document.getElementById("approve-success");

      let currentSessionId = null;
      let currentUserId = "default_user";

      function showAlert(el, message) {
        el.textContent = message;
        el.classList.remove("hidden");
      }

      function hideAlert(el) {
        el.textContent = "";
        el.classList.add("hidden");
      }

      function setSessionStatus(sessionId, status) {
        currentSessionId = sessionId || currentSessionId;
        activeSessionEl.textContent = currentSessionId || "-";
        statusBadgeEl.textContent = status || "unknown";
        statusBadgeEl.className = "badge " + (status || "");
      }

      function appendStageLog(text) {
        const li = document.createElement("li");
        li.textContent = text;
        stageLogEl.appendChild(li);
        stageLogEl.scrollTop = stageLogEl.scrollHeight;
      }

      function createTextSection(headingText, bodyText) {
        const section = document.createElement("div");
        section.className = "adr-section";
        const h3 = document.createElement("h3");
        h3.textContent = headingText;
        const p = document.createElement("p");
        p.className = "adr-text";
        p.textContent = bodyText || "-";
        section.appendChild(h3);
        section.appendChild(p);
        return section;
      }

      function createListSection(headingText, items) {
        const section = document.createElement("div");
        section.className = "adr-section";
        const h3 = document.createElement("h3");
        h3.textContent = headingText;
        section.appendChild(h3);

        if (!Array.isArray(items) || items.length === 0) {
          const empty = document.createElement("p");
          empty.className = "muted";
          empty.textContent = "None";
          section.appendChild(empty);
          return section;
        }

        const ul = document.createElement("ul");
        for (const item of items) {
          const li = document.createElement("li");
          li.textContent = String(item);
          ul.appendChild(li);
        }
        section.appendChild(ul);
        return section;
      }

      function createRisksSection(risks) {
        const section = document.createElement("div");
        section.className = "adr-section";
        const h3 = document.createElement("h3");
        h3.textContent = "Risks";
        section.appendChild(h3);

        if (!Array.isArray(risks) || risks.length === 0) {
          const empty = document.createElement("p");
          empty.className = "muted";
          empty.textContent = "None";
          section.appendChild(empty);
          return section;
        }

        for (const risk of risks) {
          const box = document.createElement("div");
          box.className = "risk-item";

          const title = document.createElement("strong");
          title.textContent = "[" + (risk.severity || "?") + "] " + (risk.title || "Untitled risk");
          box.appendChild(title);

          const desc = document.createElement("p");
          desc.className = "adr-text";
          desc.textContent = risk.description || "";
          box.appendChild(desc);

          const mitigation = document.createElement("p");
          mitigation.className = "muted";
          mitigation.textContent = "Mitigation: " + (risk.mitigation || "None");
          box.appendChild(mitigation);

          const sources = Array.isArray(risk.sources) && risk.sources.length > 0
            ? risk.sources.join(", ")
            : "None";
          const srcEl = document.createElement("p");
          srcEl.className = "muted";
          srcEl.textContent = "Sources: " + sources;
          box.appendChild(srcEl);

          section.appendChild(box);
        }
        return section;
      }

      function renderAdrDocument(adr) {
        adrContent.replaceChildren();
        if (!adr || typeof adr !== "object") {
          adrCard.classList.add("hidden");
          return;
        }

        const header = document.createElement("div");
        header.className = "actions";
        header.style.marginTop = "0";
        const titleEl = document.createElement("strong");
        titleEl.textContent = adr.title || "Untitled ADR";
        const statusEl = document.createElement("span");
        statusEl.className = "badge";
        statusEl.textContent = "Status: " + (adr.status || "Proposed");
        header.appendChild(titleEl);
        header.appendChild(statusEl);
        adrContent.appendChild(header);

        adrContent.appendChild(createTextSection("Context", adr.context));
        adrContent.appendChild(createTextSection("Decision", adr.decision));
        adrContent.appendChild(createListSection("Consequences", adr.consequences));
        adrContent.appendChild(
          createListSection("Alternatives Considered", adr.alternatives_considered)
        );
        adrContent.appendChild(createRisksSection(adr.risks));
        adrContent.appendChild(createListSection("Policy References", adr.policy_references));
        adrContent.appendChild(createListSection("Open Questions", adr.open_questions));

        adrCard.classList.remove("hidden");
      }

      function renderPublishedArtifact(artifact) {
        if (!artifact || typeof artifact !== "object") {
          return;
        }
        const filename = artifact.filename || "adr.md";
        const version = artifact.version !== undefined ? String(artifact.version) : "0";
        showAlert(
          approveSuccess,
          "Session completed. Published artifact: " + filename + " (version " + version + ")."
        );
      }

      async function loadSession(sessionId, userId) {
        const query = new URLSearchParams({ user_id: userId || "default_user" });
        const url = "/sessions/" + encodeURIComponent(sessionId) + "?" + query.toString();
        const response = await fetch(url);
        const data = await response.json();
        if (!response.ok) {
          const msg = (data.code || "error") + ": " + (data.message || "Failed to load session.");
          throw new Error(msg);
        }

        setSessionStatus(data.session_id, data.session_status);
        hideAlert(approveError);
        if (data.adr_draft) {
          renderAdrDocument(data.adr_draft);
          hitlCard.classList.remove("hidden");
        } else {
          adrCard.classList.add("hidden");
          hitlCard.classList.add("hidden");
        }

        if (data.hitl_approved && data.published_artifact) {
          approveBtn.disabled = true;
          renderPublishedArtifact(data.published_artifact);
        } else {
          approveBtn.disabled = false;
          hideAlert(approveSuccess);
        }
      }

      function parseSseBlock(rawBlock) {
        const lines = rawBlock.split("\\n");
        let eventName = "message";
        const dataLines = [];
        for (const line of lines) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (dataLines.length === 0) {
          return null;
        }
        const payload = JSON.parse(dataLines.join("\\n"));
        return { eventName, payload };
      }

      async function readSseStream(response) {
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const chunk = await reader.read();
          const decoded = chunk.done
            ? decoder.decode()
            : decoder.decode(chunk.value, { stream: true });
          buffer += decoded.replace(/\\r\\n/g, "\\n");
          let separatorIndex = buffer.indexOf("\\n\\n");
          while (separatorIndex !== -1) {
            const block = buffer.slice(0, separatorIndex).trim();
            buffer = buffer.slice(separatorIndex + 2);
            if (block) {
              const parsed = parseSseBlock(block);
              if (parsed) {
                await handleSseEvent(parsed.eventName, parsed.payload);
              }
            }
            separatorIndex = buffer.indexOf("\\n\\n");
          }
          if (chunk.done) {
            const trailing = buffer.trim();
            if (trailing) {
              const parsed = parseSseBlock(trailing);
              if (parsed) {
                await handleSseEvent(parsed.eventName, parsed.payload);
              }
            }
            break;
          }
        }
      }

      async function handleSseEvent(eventName, payload) {
        if (payload.session_id) {
          setSessionStatus(payload.session_id, payload.session_status || statusBadgeEl.textContent);
        }

        if (eventName === "session_started") {
          setSessionStatus(payload.session_id, "in_progress");
          appendStageLog(
            "session_started -> session=" +
            payload.session_id +
            " stage=" +
            (payload.stage || "intake")
          );
          return;
        }

        if (eventName === "stage") {
          const keys = Array.isArray(payload.state_keys) && payload.state_keys.length > 0
            ? payload.state_keys.join(", ")
            : "none";
          appendStageLog(
            "stage -> author=" + (payload.author || "unknown") +
            " state_keys=[" + keys + "] final=" + String(Boolean(payload.is_final))
          );
          return;
        }

        if (eventName === "completed") {
          setSessionStatus(payload.session_id, payload.session_status || "awaiting_hitl");
          appendStageLog(
            "completed -> status=" + (payload.session_status || "awaiting_hitl") +
            " has_adr_draft=" + String(Boolean(payload.has_adr_draft))
          );
          if (payload.session_id) {
            await loadSession(payload.session_id, currentUserId);
          }
          return;
        }

        if (eventName === "error") {
          const msg =
            (payload.code || "stream_error") + ": " + (payload.message || "Audit stream failed.");
          appendStageLog("error -> " + msg);
          throw new Error(msg);
        }
      }

      rfpForm.addEventListener("submit", async function (event) {
        event.preventDefault();
        hideAlert(submitError);
        hideAlert(approveError);
        hideAlert(approveSuccess);
        stageLogEl.replaceChildren();
        adrCard.classList.add("hidden");
        hitlCard.classList.add("hidden");

        currentUserId = userIdInput.value.trim() || "default_user";
        const explicitSessionId = sessionIdInput.value.trim();
        const requestBody = {
          proposal_text: proposalInput.value,
          user_id: currentUserId,
          stream: true,
        };
        if (explicitSessionId) {
          requestBody.session_id = explicitSessionId;
        }

        submitBtn.disabled = true;
        streamStatus.textContent = "Streaming audit events...";
        try {
          const response = await fetch("/sessions", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(requestBody),
          });
          if (!response.ok) {
            const errBody = await response.json();
            const msg =
              (errBody.code || "request_error") + ": " + (errBody.message || "Request failed.");
            throw new Error(msg);
          }
          await readSseStream(response);
          streamStatus.textContent = "Stream finished.";
        } catch (err) {
          showAlert(submitError, err instanceof Error ? err.message : String(err));
          streamStatus.textContent = "Failed.";
        } finally {
          submitBtn.disabled = false;
        }
      });

      loadSessionBtn.addEventListener("click", async function () {
        hideAlert(submitError);
        const sessionId = sessionIdInput.value.trim() || currentSessionId;
        currentUserId = userIdInput.value.trim() || "default_user";
        if (!sessionId) {
          showAlert(submitError, "Enter a Session ID to load.");
          return;
        }
        try {
          await loadSession(sessionId, currentUserId);
        } catch (err) {
          showAlert(submitError, err instanceof Error ? err.message : String(err));
        }
      });

      approveForm.addEventListener("submit", async function (event) {
        event.preventDefault();
        hideAlert(approveError);
        hideAlert(approveSuccess);
        if (!currentSessionId) {
          showAlert(approveError, "No active session loaded.");
          return;
        }

        const payload = {
          user_id: currentUserId,
          filename: filenameInput.value.trim() || "adr.md",
        };
        const approvedBy = approvedByInput.value.trim();
        const comment = commentInput.value.trim();
        if (approvedBy) {
          payload.approved_by = approvedBy;
        }
        if (comment) {
          payload.comment = comment;
        }

        approveBtn.disabled = true;
        try {
          const approveUrl = "/sessions/" + encodeURIComponent(currentSessionId) + "/approve";
          const response = await fetch(approveUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
          });
          const data = await response.json();
          if (!response.ok) {
            const msg =
              (data.code || "approve_error") + ": " + (data.message || "Approval failed.");
            throw new Error(msg);
          }
          setSessionStatus(data.session_id, data.session_status);
          renderPublishedArtifact(data.published_artifact);
        } catch (err) {
          approveBtn.disabled = false;
          showAlert(approveError, err instanceof Error ? err.message : String(err));
        }
      });
    })();
  </script>
</body>
</html>
"""


def render_web_ui_html() -> str:
    """Return the self-contained HTML page for the ArchGuard Web UI."""
    return _WEB_UI_HTML
