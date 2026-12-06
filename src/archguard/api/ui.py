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
    .history-list {
      list-style: none;
      margin: 0.75rem 0 0;
      padding: 0;
      display: grid;
      gap: 0.5rem;
    }
    .history-item button {
      width: 100%;
      text-align: left;
      background: #f8fafc;
      color: var(--text);
      border: 1px solid var(--border);
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.75rem;
    }
    .history-item button:hover {
      background: #eef4fb;
      border-color: var(--accent);
    }
    .diff-panel {
      margin-top: 1rem;
      padding-top: 0.85rem;
      border-top: 1px solid var(--border);
    }
    .diff-controls {
      display: flex;
      flex-wrap: wrap;
      gap: 0.6rem;
      align-items: flex-end;
      margin-bottom: 0.75rem;
    }
    .diff-controls select {
      padding: 0.45rem 0.6rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      font: inherit;
      background: #ffffff;
    }
    a.button-link {
      display: inline-block;
      background: #486581;
      color: #ffffff;
      text-decoration: none;
      border-radius: 6px;
      padding: 0.55rem 1rem;
      font-size: 0.9rem;
      font-weight: 600;
    }
    a.button-link:hover {
      background: #334e68;
    }
    .diff-output {
      font-family: var(--mono);
      font-size: 0.82rem;
      border: 1px solid var(--border);
      border-radius: 6px;
      background: #fcfdff;
      max-height: 360px;
      overflow: auto;
      padding: 0.4rem 0;
    }
    .diff-line {
      padding: 0.1rem 0.7rem;
      white-space: pre-wrap;
      word-break: break-word;
    }
    .diff-add {
      background: var(--success-bg);
      color: var(--success-text);
    }
    .diff-del {
      background: var(--error-bg);
      color: var(--error-text);
    }
    .diff-ctx {
      color: var(--muted);
    }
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
      <div id="artifact-tools" class="diff-panel hidden">
        <div class="diff-controls">
          <a id="download-artifact-link" class="button-link" href="#" download="adr.md">
            Download ADR (.md)
          </a>
          <div>
            <label for="version-from-select">Compare From</label>
            <select id="version-from-select"></select>
          </div>
          <div>
            <label for="version-to-select">Compare To</label>
            <select id="version-to-select"></select>
          </div>
          <button id="compare-versions-btn" type="button" class="secondary">
            Compare Versions
          </button>
        </div>
        <div id="diff-error" class="alert error hidden" role="alert"></div>
        <div id="diff-output" class="diff-output hidden"></div>
      </div>
    </section>

    <section id="history-card" class="card">
      <div class="actions" style="margin-top: 0; justify-content: space-between;">
        <h2 style="margin: 0;">5. Session History</h2>
        <button id="refresh-history-btn" type="button" class="secondary">
          Refresh History
        </button>
      </div>
      <div id="history-error" class="alert error hidden" role="alert"></div>
      <ul id="history-list" class="history-list"></ul>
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
      const artifactTools = document.getElementById("artifact-tools");
      const downloadArtifactLink = document.getElementById("download-artifact-link");
      const versionFromSelect = document.getElementById("version-from-select");
      const versionToSelect = document.getElementById("version-to-select");
      const compareVersionsBtn = document.getElementById("compare-versions-btn");
      const diffError = document.getElementById("diff-error");
      const diffOutput = document.getElementById("diff-output");

      const refreshHistoryBtn = document.getElementById("refresh-history-btn");
      const historyError = document.getElementById("history-error");
      const historyList = document.getElementById("history-list");

      let currentSessionId = null;
      let currentUserId = "default_user";
      let currentArtifactFilename = "adr.md";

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

      function buildArtifactUrl(sessionId, userId, filename, extraParams) {
        const params = new URLSearchParams({
          user_id: userId || "default_user",
          filename: filename || "adr.md",
        });
        if (extraParams) {
          for (const [key, val] of Object.entries(extraParams)) {
            if (val !== undefined && val !== null) {
              params.set(key, String(val));
            }
          }
        }
        return "/sessions/" + encodeURIComponent(sessionId) + "/artifact?" + params.toString();
      }

      function computeLineDiff(leftLines, rightLines) {
        const m = leftLines.length;
        const n = rightLines.length;
        const dp = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
        for (let i = m - 1; i >= 0; i -= 1) {
          for (let j = n - 1; j >= 0; j -= 1) {
            if (leftLines[i] === rightLines[j]) {
              dp[i][j] = dp[i + 1][j + 1] + 1;
            } else {
              dp[i][j] = Math.max(dp[i + 1][j], dp[i][j + 1]);
            }
          }
        }
        const diff = [];
        let i = 0;
        let j = 0;
        while (i < m && j < n) {
          if (leftLines[i] === rightLines[j]) {
            diff.push({ kind: "ctx", text: "  " + leftLines[i] });
            i += 1;
            j += 1;
          } else if (dp[i + 1][j] >= dp[i][j + 1]) {
            diff.push({ kind: "del", text: "- " + leftLines[i] });
            i += 1;
          } else {
            diff.push({ kind: "add", text: "+ " + rightLines[j] });
            j += 1;
          }
        }
        while (i < m) {
          diff.push({ kind: "del", text: "- " + leftLines[i] });
          i += 1;
        }
        while (j < n) {
          diff.push({ kind: "add", text: "+ " + rightLines[j] });
          j += 1;
        }
        return diff;
      }

      function renderDiffLines(diffLines) {
        diffOutput.replaceChildren();
        for (const entry of diffLines) {
          const lineEl = document.createElement("div");
          lineEl.className = "diff-line diff-" + entry.kind;
          lineEl.textContent = entry.text;
          diffOutput.appendChild(lineEl);
        }
        diffOutput.classList.remove("hidden");
      }

      async function refreshArtifactVersions(sessionId, userId, filename) {
        hideAlert(diffError);
        diffOutput.classList.add("hidden");
        versionFromSelect.replaceChildren();
        versionToSelect.replaceChildren();
        compareVersionsBtn.disabled = true;
        currentArtifactFilename = filename || "adr.md";
        downloadArtifactLink.href = buildArtifactUrl(sessionId, userId, currentArtifactFilename);
        downloadArtifactLink.setAttribute("download", currentArtifactFilename);
        artifactTools.classList.remove("hidden");

        try {
          const url = buildArtifactUrl(sessionId, userId, currentArtifactFilename, {
            list_versions: "true",
          });
          const response = await fetch(url);
          const data = await response.json();
          if (currentSessionId !== sessionId) {
            return;
          }
          if (!response.ok) {
            const msg =
              (data.code || "artifact_error") + ": " + (data.message || "Failed to list versions.");
            throw new Error(msg);
          }
          const versions = Array.isArray(data.versions) ? data.versions : [];
          versionFromSelect.replaceChildren();
          versionToSelect.replaceChildren();
          for (const ver of versions) {
            const optFrom = document.createElement("option");
            optFrom.value = String(ver);
            optFrom.textContent = "v" + String(ver);
            versionFromSelect.appendChild(optFrom);

            const optTo = document.createElement("option");
            optTo.value = String(ver);
            optTo.textContent = "v" + String(ver);
            versionToSelect.appendChild(optTo);
          }
          if (versions.length >= 2) {
            versionFromSelect.value = String(versions[versions.length - 2]);
            versionToSelect.value = String(versions[versions.length - 1]);
            compareVersionsBtn.disabled = false;
          } else if (versions.length === 1) {
            versionFromSelect.value = String(versions[0]);
            versionToSelect.value = String(versions[0]);
          }
        } catch (err) {
          if (currentSessionId === sessionId) {
            showAlert(diffError, err instanceof Error ? err.message : String(err));
          }
        }
      }

      async function loadHistory(userId) {
        hideAlert(historyError);
        const resolvedUser = (userId || "default_user").trim() || "default_user";
        try {
          const params = new URLSearchParams({ user_id: resolvedUser });
          const response = await fetch("/sessions?" + params.toString());
          const data = await response.json();
          if (!response.ok) {
            const msg =
              (data.code || "history_error") + ": " + (data.message || "Failed to load history.");
            throw new Error(msg);
          }
          const sessions = Array.isArray(data.sessions) ? data.sessions : [];
          historyList.replaceChildren();
          if (sessions.length === 0) {
            const emptyEl = document.createElement("li");
            emptyEl.className = "muted";
            emptyEl.textContent = "No sessions found for " + resolvedUser + ".";
            historyList.appendChild(emptyEl);
            return;
          }
          for (const item of sessions) {
            const li = document.createElement("li");
            li.className = "history-item";
            const btn = document.createElement("button");
            btn.type = "button";

            const leftSpan = document.createElement("span");
            leftSpan.textContent =
              item.session_id + (item.adr_title ? " — " + item.adr_title : "");
            const rightSpan = document.createElement("span");
            rightSpan.className = "badge";
            rightSpan.textContent = item.session_status || "unknown";

            btn.appendChild(leftSpan);
            btn.appendChild(rightSpan);
            btn.addEventListener("click", async function () {
              hideAlert(submitError);
              sessionIdInput.value = item.session_id;
              currentUserId = item.user_id || resolvedUser;
              userIdInput.value = currentUserId;
              try {
                await loadSession(item.session_id, currentUserId);
              } catch (err) {
                showAlert(submitError, err instanceof Error ? err.message : String(err));
              }
            });
            li.appendChild(btn);
            historyList.appendChild(li);
          }
        } catch (err) {
          showAlert(historyError, err instanceof Error ? err.message : String(err));
        }
      }

      async function renderPublishedArtifact(artifact) {
        if (!artifact || typeof artifact !== "object") {
          artifactTools.classList.add("hidden");
          return;
        }
        const filename = artifact.filename || "adr.md";
        const version = artifact.version !== undefined ? String(artifact.version) : "0";
        showAlert(
          approveSuccess,
          "Session completed. Published artifact: " + filename + " (version " + version + ")."
        );
        if (currentSessionId) {
          await refreshArtifactVersions(currentSessionId, currentUserId, filename);
        }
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
          await renderPublishedArtifact(data.published_artifact);
        } else {
          approveBtn.disabled = false;
          hideAlert(approveSuccess);
          artifactTools.classList.add("hidden");
          diffOutput.classList.add("hidden");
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
          await loadHistory(currentUserId);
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
          await renderPublishedArtifact(data.published_artifact);
          await loadHistory(currentUserId);
        } catch (err) {
          approveBtn.disabled = false;
          showAlert(approveError, err instanceof Error ? err.message : String(err));
        }
      });

      compareVersionsBtn.addEventListener("click", async function () {
        hideAlert(diffError);
        if (!currentSessionId) {
          showAlert(diffError, "No active session loaded.");
          return;
        }
        const targetSessionId = currentSessionId;
        const fromVersion = versionFromSelect.value;
        const toVersion = versionToSelect.value;
        if (fromVersion === "" || toVersion === "") {
          showAlert(diffError, "Select two versions to compare.");
          return;
        }
        try {
          const [leftResp, rightResp] = await Promise.all([
            fetch(
              buildArtifactUrl(targetSessionId, currentUserId, currentArtifactFilename, {
                version: fromVersion,
              })
            ),
            fetch(
              buildArtifactUrl(targetSessionId, currentUserId, currentArtifactFilename, {
                version: toVersion,
              })
            ),
          ]);
          if (currentSessionId !== targetSessionId) {
            return;
          }
          if (!leftResp.ok || !rightResp.ok) {
            const failedResp = !leftResp.ok ? leftResp : rightResp;
            let errMsg = "Failed to fetch artifact versions for diff.";
            try {
              const errData = await failedResp.json();
              errMsg = (errData.code || "diff_error") + ": " + (errData.message || errMsg);
            } catch (_parseErr) {
              // Keep fallback message when response body is not JSON.
            }
            throw new Error(errMsg);
          }
          const [leftText, rightText] = await Promise.all([leftResp.text(), rightResp.text()]);
          if (currentSessionId !== targetSessionId) {
            return;
          }
          const diffLines = computeLineDiff(leftText.split("\\n"), rightText.split("\\n"));
          renderDiffLines(diffLines);
        } catch (err) {
          if (currentSessionId === targetSessionId) {
            diffOutput.classList.add("hidden");
            showAlert(diffError, err instanceof Error ? err.message : String(err));
          }
        }
      });

      refreshHistoryBtn.addEventListener("click", function () {
        currentUserId = userIdInput.value.trim() || "default_user";
        loadHistory(currentUserId);
      });

      loadHistory(currentUserId);
    })();
  </script>
</body>
</html>
"""


def render_web_ui_html() -> str:
    """Return the self-contained HTML page for the ArchGuard Web UI."""
    return _WEB_UI_HTML
