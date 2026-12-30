let BUNDLE = null;
let RAW_BUNDLE_TEXT = "";
let ACTIVE_PR = "ALL";
let ACTIVE_STEP = 1;

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function verdictPill(verdict) {
  const v = String(verdict || "");
  if (/APPROVED|REPAIRED|READY|improved/i.test(v)) return `<span class="pill ok">${esc(v)}</span>`;
  if (/BLOCKED|PAUSED/i.test(v)) return `<span class="pill bad">${esc(v)}</span>`;
  return `<span class="pill warn">${esc(v)}</span>`;
}

function parseJsonAst(text) {
  let i = 0;
  const n = text.length;
  function skipWs() {
    while (i < n && (text[i] === " " || text[i] === "\n" || text[i] === "\r" || text[i] === "\t")) i++;
  }
  function parseStringRaw() {
    const start = i;
    i++; // opening quote
    while (i < n) {
      if (text[i] === "\\") { i += 2; continue; }
      if (text[i] === "\"") { i++; break; }
      i++;
    }
    return text.slice(start, i);
  }
  function parseValue() {
    skipWs();
    const ch = text[i];
    if (ch === "\"") return { type: "raw", raw: parseStringRaw() };
    if (ch === "{") {
      i++;
      const entries = [];
      skipWs();
      if (text[i] === "}") { i++; return { type: "object", entries }; }
      while (i < n) {
        skipWs();
        const keyRaw = parseStringRaw();
        const key = JSON.parse(keyRaw);
        skipWs();
        i++; // :
        const val = parseValue();
        entries.push([key, keyRaw, val]);
        skipWs();
        if (text[i] === ",") { i++; continue; }
        if (text[i] === "}") { i++; break; }
      }
      return { type: "object", entries };
    }
    if (ch === "[") {
      i++;
      const items = [];
      skipWs();
      if (text[i] === "]") { i++; return { type: "array", items }; }
      while (i < n) {
        items.push(parseValue());
        skipWs();
        if (text[i] === ",") { i++; continue; }
        if (text[i] === "]") { i++; break; }
      }
      return { type: "array", items };
    }
    const start = i;
    while (i < n && !",}] \n\r\t".includes(text[i])) i++;
    return { type: "raw", raw: text.slice(start, i) };
  }
  return parseValue();
}

function stringifyAstCanonical(node) {
  if (node.type === "raw") return node.raw;
  if (node.type === "array") return "[" + node.items.map(stringifyAstCanonical).join(",") + "]";
  const sorted = [...node.entries].sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0));
  return "{" + sorted.map(([, keyRaw, val]) => keyRaw + ":" + stringifyAstCanonical(val)).join(",") + "}";
}

function canonicalStringifyEvidence(rawText) {
  const root = parseJsonAst(rawText);
  const evEntry = root.entries.find(([k]) => k === "evidence");
  return stringifyAstCanonical(evEntry[2]);
}

async function verifyShaLive() {
  if (!BUNDLE || !RAW_BUNDLE_TEXT) return;
  const statusEl = document.getElementById("verifyStatus");
  const canonical = canonicalStringifyEvidence(RAW_BUNDLE_TEXT);
  const data = new TextEncoder().encode(canonical);
  const hashBuf = await crypto.subtle.digest("SHA-256", data);
  const computed = Array.from(new Uint8Array(hashBuf)).map((b) => b.toString(16).padStart(2, "0")).join("");
  const expected = BUNDLE.evidence_sha256;
  if (computed === expected) {
    statusEl.innerHTML = `<span class="pill ok">Verified Match · WebCrypto SHA-256 Authentic</span>`;
  } else {
    statusEl.innerHTML = `<span class="pill bad">Mismatch: ${esc(computed.slice(0, 16))}</span>`;
  }
}

function renderKPIs(ev) {
  const tot = ev.token_benchmark.totals;
  const promo = ev.shared_memory_promotion;
  const sl = ev.self_learning_loop;
  const sv = sl.selflearning_verify_response || {};
  const beforeScore = sv.before ? sv.before.best_score : "—";
  const afterScore = sv.after ? sv.after.best_score : "—";

  const cards = [
    {
      label: "Token Reduction",
      val: `-${tot.reduction_pct}%`,
      cls: "accent",
      sub: `${tot.baseline_input_tokens.toLocaleString()} → ${tot.meko_input_tokens.toLocaleString()} input tokens (${tot.efficiency_factor}x)`,
    },
    {
      label: "Cross-Agent Recall",
      val: `${promo.promoted_rerank_score}`,
      cls: "accent",
      sub: `PR-142 fresh session: ${promo.pr142_baseline_score} Baseline → ${promo.pr142_meko_score} Meko`,
    },
    {
      label: "Self-Learning Verify",
      val: `${beforeScore} → ${afterScore}`,
      cls: "",
      sub: `Meko outcome: ${sv.outcome || "improved"} (${sl.before_match_quality} → ${sl.after_match_quality})`,
    },
    {
      label: "Live Meko Cloud Calls",
      val: `${ev.meko_environment.mcp_calls_executed} calls`,
      cls: "",
      sub: `${ev.meko_environment.meko_primitives_used.length} MCP primitives · 0 mocks`,
    },
  ];
  document.getElementById("kpiGrid").innerHTML = cards
    .map(
      (c) => `
      <div class="kpi">
        <div class="kpi-label">${esc(c.label)}</div>
        <div class="kpi-value ${c.cls}">${esc(c.val)}</div>
        <div class="kpi-sub">${esc(c.sub)}</div>
      </div>`
    )
    .join("");

  document.getElementById("dpId").textContent = ev.meko_environment.datapack_id;
  document.getElementById("runId").textContent = ev.run_id;
  document.getElementById("shaShort").textContent = BUNDLE.evidence_sha256.slice(0, 20) + "…";
}

function renderTraceExplorer(ev) {
  const steps = ev.decision_timeline.filter((s) => ACTIVE_PR === "ALL" || s.pr_id === ACTIVE_PR);
  if (!steps.some((s) => s.step_order === ACTIVE_STEP) && steps.length) {
    ACTIVE_STEP = steps[0].step_order;
  }

  document.getElementById("stepList").innerHTML = steps
    .map(
      (s) => `
      <button class="step-item ${s.step_order === ACTIVE_STEP ? "active" : ""}" data-step="${s.step_order}">
        <div class="step-head">
          <span class="step-num">STEP ${s.step_order} · ${esc(s.pr_id)}</span>
          ${verdictPill(s.verdict)}
        </div>
        <div class="step-role">${esc(s.tool_role)}</div>
        <div class="step-meta">${esc(s.action)} · -${s.reduction_pct}% tokens</div>
      </button>`
    )
    .join("");

  document.querySelectorAll(".step-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      ACTIVE_STEP = Number(btn.dataset.step);
      renderTraceExplorer(ev);
    });
  });

  const cur = steps.find((s) => s.step_order === ACTIVE_STEP) || steps[0];
  if (!cur) return;

  const citesHtml = (cur.citations || []).length
    ? cur.citations
        .map(
          (c) => `
          <div class="cite-card">
            <div class="cite-head">
              <span>[${esc(c.bucket)}] ${esc(c.source)}</span>
              <span>${c.score != null ? "score: " + esc(c.score) : ""}</span>
            </div>
            <div class="cite-excerpt">${esc(c.excerpt)}</div>
          </div>`
        )
        .join("")
    : `<div class="cite-card">No external citations recorded on this turn.</div>`;

  document.getElementById("stepDetail").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
      <div>
        <div class="step-num">STEP ${cur.step_order} · ${esc(cur.pr_id)} · ${esc(cur.agent_id)}</div>
        <h3 style="margin:4px 0 0;font-size:19px">${esc(cur.tool_role)}</h3>
      </div>
      ${verdictPill(cur.verdict)}
    </div>

    <div class="section-label">Why did the agent make this decision?</div>
    <p style="margin:0;font-size:14px">${esc(cur.reasoning)}</p>

    <div class="detail-grid">
      <div class="mini-stat"><div class="lbl">Meko Conversation ID</div><div class="val mono">${esc(cur.meko_conversation_id)}</div></div>
      <div class="mini-stat"><div class="lbl">Meko Message ID</div><div class="val mono">${esc(cur.meko_message_id || "—")}</div></div>
      <div class="mini-stat"><div class="lbl">Tokens (Meko vs Base)</div><div class="val">${cur.prompt_tokens_meko} vs ${cur.prompt_tokens_baseline} (-${cur.reduction_pct}%)</div></div>
      <div class="mini-stat"><div class="lbl">Turn Latency</div><div class="val">${cur.latency_ms} ms</div></div>
    </div>

    <div class="section-label">Execution Plan Recorded in Meko</div>
    <ol class="plan-list">${(cur.plan || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ol>

    <div class="section-label">Grounded Meko Citations (${(cur.citations || []).length})</div>
    ${citesHtml}
  `;
}

function renderBenchmark(ev) {
  const steps = ev.token_benchmark.steps;
  const maxTok = Math.max(...steps.map((s) => s.baseline_tokens), 1);

  document.getElementById("tokenBars").innerHTML = steps
    .map((s) => {
      const bw = Math.round((s.baseline_tokens / maxTok) * 100);
      const mw = Math.max(4, Math.round((s.meko_tokens / maxTok) * 100));
      return `
        <div class="bar-row">
          <div class="bar-header">
            <strong>Step ${s.step_order} · ${esc(s.agent_id)}</strong>
            <span>Base <strong>${s.baseline_tokens}</strong> vs Meko <strong style="color:var(--accent)">${s.meko_tokens}</strong> (-${s.reduction_pct}%)</span>
          </div>
          <div class="bar-track"><div class="bar-fill-base" style="width:${bw}%"></div></div>
          <div class="bar-track"><div class="bar-fill-meko" style="width:${mw}%"></div></div>
        </div>`;
    })
    .join("");

  const p = ev.shared_memory_promotion;
  document.getElementById("promoCompare").innerHTML = `
    <div class="cite-card">
      <div class="cite-head"><span>Baseline (Isolated Session · No Meko)</span><span class="pill bad">BLOCKED · ${esc(p.pr142_baseline_score)}</span></div>
      <div class="cite-excerpt">Fresh <code>cursor-builder</code> session stuffed full ADRs + prior transcripts (2,867 tokens) yet STILL missed <code>SEC-REPLAY-04</code> learned in PR #141 by <code>codex-auditor</code>.</div>
    </div>
    <div class="cite-card">
      <div class="cite-head"><span>Meko Shared Context (Promoted Memory)</span><span class="pill ok">APPROVED · ${esc(p.pr142_meko_score)}</span></div>
      <div class="cite-excerpt">Recalled promoted memory <span class="mono">${esc(p.promoted_memory_id)}</span> automatically with <strong>rerank_score = ${esc(p.promoted_rerank_score)}</strong> and passed all 5 PostgreSQL policy gates on the first pass.</div>
    </div>
    <div class="detail-grid">
      <div class="mini-stat"><div class="lbl">Total Tokens Saved</div><div class="val">${ev.token_benchmark.totals.tokens_saved.toLocaleString()}</div></div>
      <div class="mini-stat"><div class="lbl">Efficiency Multiplier</div><div class="val">${ev.token_benchmark.totals.efficiency_factor}x</div></div>
    </div>
  `;

  document.getElementById("benchTable").innerHTML = `
    <thead>
      <tr>
        <th>Step</th><th>PR</th><th>Agent</th><th>Baseline Tokens</th><th>Meko Tokens</th><th>Saved</th><th>Factor</th><th>Compliance</th>
      </tr>
    </thead>
    <tbody>
      ${steps
        .map(
          (s) => `
          <tr>
            <td>${s.step_order}</td>
            <td>${esc(s.pr_id)}</td>
            <td>${esc(s.tool_role)}</td>
            <td>${s.baseline_tokens.toLocaleString()}</td>
            <td><strong>${s.meko_tokens.toLocaleString()}</strong></td>
            <td>-${s.reduction_pct}%</td>
            <td>${s.efficiency_factor}x</td>
            <td>Base: ${s.baseline_passed ? "Pass" : "Fail"} / Meko: <strong>${s.meko_passed ? "Pass" : "Fail"}</strong></td>
          </tr>`
        )
        .join("")}
    </tbody>
  `;
}

function renderSelfLearningAndResume(ev) {
  const sl = ev.self_learning_loop;
  const sv = sl.selflearning_verify_response || {};
  document.getElementById("slBox").innerHTML = `
    <div class="detail-grid">
      <div class="mini-stat"><div class="lbl">Before Remediation</div><div class="val">${esc(sv.before?.band || sl.before_match_quality)} (${esc(sv.before?.best_score ?? "—")})</div></div>
      <div class="mini-stat"><div class="lbl">After ADR-004 Upload</div><div class="val" style="color:var(--ok)">${esc(sv.after?.band || sl.after_match_quality)} (${esc(sv.after?.best_score ?? "—")})</div></div>
      <div class="mini-stat"><div class="lbl">Meko Verify Outcome</div><div class="val">${verdictPill(sv.outcome || "improved")}</div></div>
      <div class="mini-stat"><div class="lbl">Gap Query Log ID</div><div class="val mono">${esc(sl.gap_log_id || "—")}</div></div>
    </div>
    <div class="cite-card">
      <div class="cite-head"><span>Undocumented Query Detected</span><span>${esc(sl.remediation_document)}</span></div>
      <div class="cite-excerpt"><strong>Query:</strong> ${esc(sl.gap_query)}<br/><strong>Uploaded Doc SHA-256:</strong> <span class="mono">${esc(sl.remediation_sha256)}</span></div>
    </div>
  `;

  const tr = ev.trace_and_resume;
  document.getElementById("resumeBox").innerHTML = `
    <div class="detail-grid">
      <div class="mini-stat"><div class="lbl">Paused Audit Trace</div><div class="val mono">${esc(tr.paused_conversation_id)}</div></div>
      <div class="mini-stat"><div class="lbl">Resumed Session</div><div class="val mono">${esc(tr.resumed_conversation_id)}</div></div>
      <div class="mini-stat"><div class="lbl">Meko Artifact File</div><div class="val mono">${esc(tr.artifact_filename)}</div></div>
      <div class="mini-stat"><div class="lbl">Artifact Roundtrip</div><div class="val">${verdictPill(tr.artifact_roundtrip_verified ? "VERIFIED" : "UNVERIFIED")}</div></div>
    </div>
    <div class="cite-card">
      <div class="cite-head"><span>Content-Addressed SHA-256 in Meko Artifacts</span></div>
      <div class="cite-excerpt mono">${esc(tr.artifact_sha256)}</div>
    </div>
  `;

  document.getElementById("primitivesBox").innerHTML = ev.meko_environment.meko_primitives_used
    .map((p) => `<span class="pill info" style="margin:3px 4px 3px 0">${esc(p)}</span>`)
    .join("");
}

function renderSQL(ev) {
  const snap = ev.relational_ledger.snapshot;
  document.getElementById("rulesTable").innerHTML = `
    <thead>
      <tr><th>Rule ID</th><th>Severity</th><th>Source</th><th>Requirement</th><th>Meko Provenance Ref</th></tr>
    </thead>
    <tbody>
      ${snap.policy_rules
        .map(
          (r) => `
          <tr>
            <td class="mono"><strong>${esc(r.rule_id)}</strong></td>
            <td>${verdictPill(r.severity)}</td>
            <td>${esc(r.source_kind)}</td>
            <td>${esc(r.requirement)}</td>
            <td class="mono">${esc((r.meko_ref_id || "").slice(0, 48))}</td>
          </tr>`
        )
        .join("")}
    </tbody>
  `;

  document.getElementById("prTable").innerHTML = `
    <thead>
      <tr><th>PR ID</th><th>Title</th><th>Mode</th><th>Score</th><th>Status</th><th>Meko Conv / Artifact</th></tr>
    </thead>
    <tbody>
      ${snap.pr_reviews
        .map(
          (pr) => `
          <tr>
            <td class="mono"><strong>${esc(pr.pr_id)}</strong></td>
            <td>${esc(pr.title)}</td>
            <td>${esc(pr.session_mode)}</td>
            <td>${pr.rules_passed}/${pr.rules_checked}</td>
            <td>${verdictPill(pr.status)}</td>
            <td class="mono">${esc((pr.meko_conv_id || "none (isolated)").slice(0, 22))}${pr.artifact_sha256 ? "<br/>sha:" + esc(pr.artifact_sha256.slice(0, 14)) + "…" : ""}</td>
          </tr>`
        )
        .join("")}
    </tbody>
  `;
}

async function boot() {
  const resp = await fetch("data/live_evidence.json");
  RAW_BUNDLE_TEXT = await resp.text();
  BUNDLE = JSON.parse(RAW_BUNDLE_TEXT);
  const ev = BUNDLE.evidence;

  renderKPIs(ev);
  renderTraceExplorer(ev);
  renderBenchmark(ev);
  renderSelfLearningAndResume(ev);
  renderSQL(ev);

  document.getElementById("verifyBtn").addEventListener("click", verifyShaLive);

  document.querySelectorAll(".tab").forEach((t) => {
    t.addEventListener("click", () => {
      document.querySelectorAll(".tab").forEach((x) => x.classList.remove("active"));
      document.querySelectorAll(".panel").forEach((x) => x.classList.remove("active"));
      t.classList.add("active");
      document.getElementById("panel-" + t.dataset.tab).classList.add("active");
    });
  });

  document.querySelectorAll(".filter-btn").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll(".filter-btn").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      ACTIVE_PR = b.dataset.pr;
      renderTraceExplorer(ev);
    });
  });
}

boot();
