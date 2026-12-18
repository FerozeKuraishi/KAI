"use strict";

const verdicts = {
  PROVEN: ["Property proven in scope", "The check holds for the modeled inputs under the stated assumptions.", "Review the scope, assumptions and limitations before relying on the proof."],
  VIOLATED: ["A rule was violated", "A concrete input breaks the specification.", "Use the failing input as a regression test. Correct the artifact and run again."],
  CHECKED_INSTANCE: ["This instance passed", "The supplied document, plan or policy input satisfies the checked rules.", "Check each new version or input separately. This result covers only this instance."],
  BOUNDED_VERIFIED: ["Verified within bounds", "No failure was found inside the stated bounds.", "Check that the bounds cover your use case. Behavior outside them remains unknown."],
  POTENTIAL_VIOLATION: ["Possible violation", "The engine found a possible failure without a fully validated counterexample.", "Review the candidate and collect enough evidence to reproduce it."],
  INCONCLUSIVE: ["No conclusive result", "The verifier could not establish whether the property holds.", "Check the reason for missing inputs, contradictory conditions, unreachable code or a timeout."],
  UNSUPPORTED: ["Outside the supported scope", "The verifier cannot evaluate this construct.", "Open Capabilities to check supported formats and limits, then simplify the request."],
  ERROR: ["Verification failed", "The engine could not complete the check.", "Check worker readiness in Capabilities and inspect the execution logs below."],
};

function help(label, message) {
  return `<button class="help" aria-label="${esc(label)}" data-help="${esc(message)}"></button>`;
}

function renderWaiting() {
  $("output-body").innerHTML = `
    <div class="waiting">
      <div class="diagram" aria-hidden="true">
        <svg viewBox="0 0 180 134" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path fill="var(--tint)" d="M40 81l47-25 54 26-47 27z" transform="translate(0 13)" stroke="none"/>
          <path fill="var(--surface)" d="M34 79v6l55 30 55-30v-6"/>
          <path fill="var(--tint)" d="M34 79l55-30 55 30-55 30zM89 109v6"/>
          <path stroke-dasharray="2 5" d="M34 48v25m110-25v25m-55 8v22"/>
          <path fill="var(--surface)" d="M34 43v6l55 30 55-30v-6"/>
          <path fill="var(--tint)" d="M34 43l55-30 55 30-55 30zM89 73v6"/>
          <path stroke-width="2.6" d="M79 38l-13 5 13 6m20-11 13 5-13 6m-6-16-9 20"/>
          <circle cx="124" cy="78" r="20" fill="var(--surface)" stroke-width="3"/>
          <circle cx="124" cy="78" r="14" fill="var(--tint)" stroke="none"/>
          <path d="M139 92l16 16" stroke-width="6"/>
          <path d="M25 32h8m-4-4v8m106-13h9m-4-4v8M18 65h5m-2-3v6" opacity=".65"/>
        </svg>
      </div>
      <div class="online-copy">
        <h3>${edited ? "Ready to check your edits" : "Ready to verify"}</h3>
        <p>${esc(activeDomain()?.task || "Check the artifact against the specification.")} Select <strong>Run verification</strong> to see the result.</p>
      </div>
      <div class="offline-copy">
        <h3>Verifier offline</h3>
        <p>You can still edit and save cases. Start the verifier, then check the connection before running.</p>
        <button class="btn" onclick="refreshStatus()">Check connection</button>
      </div>
    </div>
    <div class="reading">
      <h3>How to read the result</h3>
      <details><summary>${icon("rego")}Verdict${icon("down")}</summary>
        <p>KAI reports whether the rule holds, fails or needs more evidence. A proof applies within the stated model. An instance check covers a single input.</p></details>
      <details><summary>${icon("code")}Counterexample${icon("down")}</summary>
        <p>When a rule fails, compare the expected and actual behavior for the listed values. Use those inputs to reproduce the failure.</p></details>
      <details><summary>${icon("box")}Scope and evidence${icon("down")}</summary>
        <p>Check which inputs and assumptions the verdict covers. Open the engine details for file hashes, logs and timing.</p></details>
    </div>
    <p class="hint">The workbench saves requests in run history on this server. Remove secrets before running.</p>`;
}

function renderFailure(title, message, detail) {
  $("run-state").textContent = "No verdict";
  $("output-body").innerHTML = `<div class="verdict-banner ERROR">
    <h3>${esc(title)}</h3><p>${esc(message)}</p>
    ${detail ? `<pre class="raw">${esc(detail)}</pre>` : ""}
  </div>`;
}

function valueText(val) {
  return esc(typeof val === "string" ? val : JSON.stringify(val));
}

function counterexampleHtml(res, kind, status) {
  const cx = res?.counterexamples?.[0];
  if (!cx) return "";
  const inputs = cx.input && typeof cx.input === "object" ? cx.input : { input: cx.input };
  return `<section class="result-section">
    <div class="step-hdr">
      <div class="heading"><h3>Counterexample</h3>
        ${help("About counterexamples", "These values illustrate a failure. Compare the expected rule with actual behavior. Independent replay means a separate check confirmed the witness.")}</div>
      <span class="file">${esc(cx.source_location || res.id)}</span>
    </div>
    <p>${res.witness_validated === true ? "Independent replay confirmed" : "Replay unconfirmed"} · ${esc(res.id)}</p>
    <div class="trace-values">${Object.entries(inputs).map(([k,v]) => `<code>${esc(k)} = ${valueText(v)}</code>`).join("")}</div>
    <div class="comparison">
      <div><span class="field-lbl">Expected</span><code>${valueText(cx.expected)}</code></div>
      <div><span class="field-lbl">Actual</span><code>${valueText(cx.actual)}</code></div>
    </div>
    ${cx.trace?.length ? `<details class="drawer"><summary>Execution trace (${cx.trace.length} lines)</summary>
      <pre class="raw">${esc(cx.trace.join("\n"))}</pre></details>` : ""}
    ${repairButtonHtml(kind, status)}
  </section>`;
}

function renderVerificationOutput(envelope, reqPayload) {
  const code = envelope.http_status;
  const rep = envelope.report || {};
  if (code !== 200 || !rep.overall_status) {
    if (rep.error === "verifier_unreachable" || code === 502) {
      window.clearValidationErrors?.();
      refreshStatus();
      return renderFailure("Verifier offline", "Your input is still here. Start the verifier, refresh the connection and run again.", rep.detail);
    }
    if (code === 422) {
      const issues = window.mapServerValidationErrors?.(code, rep, reqPayload) || [];
      window.renderValidationErrors?.(issues, { focusFirst: true });
      $("run-state").textContent = "Rejected (HTTP 422)";
      const listHtml = issues.length
        ? `<ul style="margin:6px 0 0;padding-left:18px;">${issues.map(i => `<li>${esc(i.message)}</li>`).join("")}</ul>`
        : "";
      $("output-body").innerHTML = `<div class="verdict-banner ERROR">
        <h3>Request rejected</h3>
        <p>Your edits are preserved. Fix the highlighted field${issues.length === 1 ? "" : "s"} in Input and run again.</p>
        ${listHtml}
      </div>
      <details class="drawer"><summary>Validation response (HTTP 422)</summary>
        <div class="drawer-body"><pre class="raw">${esc(`HTTP 422\n${JSON.stringify(rep, null, 2)}`)}</pre></div>
      </details>`;
      return;
    }
    window.clearValidationErrors?.();
    const rejected = code >= 400 && code < 500;
    return renderFailure(rejected ? "Request rejected" : "Verification unavailable",
      rejected ? "Check the request against the validation details below." : "Check verifier readiness in Capabilities and retry.",
      `HTTP ${code ?? "unknown"}\n${JSON.stringify(rep, null, 2)}`);
  }
  window.clearValidationErrors?.();
  LAST_VERIFY = { reqPayload, report: rep };
  const st = rep.overall_status;
  $("run-state").textContent = `${st} · ${envelope.roundtrip_ms} ms`;
  const [headline, explanation, next] = verdicts[st] || [st, "Review the report.", ""];
  const results = rep.results || [];
  const result = results.find(r => r.status === st) || results[0] || {};
  const witness = result.counterexamples?.length ? result : results.find(r => r.status === st && r.counterexamples?.length);
  const ev = rep.evidence || {};
  const method = { deductive: "Deductive", bounded: "Bounded", instance_validation: "Single instance" };
  const clean = results.length && !ev.timed_out && !ev.warnings?.length && rep.contract_version === "1.0" && rep.summary?.requested > 0;
  const strict = clean && rep.all_requested_properties_proven === true &&
    results.every(r => r.status === "PROVEN" && r.assurance === "deductive");
  const instance = clean && results.every(r =>
    ["PROVEN", "BOUNDED_VERIFIED", "CHECKED_INSTANCE"].includes(r.status) && Object.hasOwn(method, r.assurance));
  const loaded = CASES_BY_ID[currentCaseId];
  const original = loaded && !loaded.is_custom && JSON.stringify(loaded.request) === JSON.stringify(reqPayload);
  const baseline = original && (loaded.baseline_false_pass ||
    (loaded.ground_truth_class === "defective" && loaded.baseline_detected === false));
  $("output-body").innerHTML = `
    <section class="verdict-banner ${esc(st)}">
      <div class="heading">${esc(st)} ${help("About this verdict", "This is the overall status across all requested checks. Review individual results and warnings before using it.")}</div>
      <h3>${esc(headline)}</h3>
      <p>${esc(explanation)}</p>
    </section>
    <section class="result-section">
      <div class="heading">Reason ${help("About the reason", "This is the verifier’s explanation for the deciding check. A file and line number can point to a clause in the specification.")}</div>
      <p>${esc(result.reason || "See the full report below.")}</p>
      ${ev.timed_out ? '<p class="warning">The worker timed out.</p>' : ""}
      ${(ev.warnings || []).map(w => `<p class="warning">${esc(w)}</p>`).join("")}
      <div class="next-step"><strong>Next step</strong> · ${esc(next)}</div>
    </section>
    ${counterexampleHtml(witness, reqPayload.artifact?.kind, st)}
    ${results.length > 1 ? `<section class="result-section"><h3>All checks (${results.length})</h3>
      ${results.map(r => `<p><strong>${esc(r.id)}</strong> <span class="badge ${esc(r.status)}">${esc(r.status)}</span>
        ${esc(r.assurance)}<br>${esc(r.reason)}</p>`).join("")}</section>` : ""}
    <section class="result-section">
      <div class="heading">Assurance and gates ${help("About assurance", "Assurance identifies the kind of check attempted. The two gates show how different CI policies would treat this report. Warnings and timeouts block both.")}</div>
      <table class="kv-table"><tbody>
        <tr><th>Check type</th><td>${esc(method[result.assurance] || result.assurance)}</td></tr>
        <tr><th><div class="heading">Strict proof ${help("About strict proof", "Requires a deductive proof for every requested check and a clean report.")}</div></th><td>${strict ? "PASS" : "BLOCK"}</td></tr>
        <tr><th><div class="heading">Allow instance checks ${help("About the instance gate", "This optional policy also accepts bounded verification and single-instance checks. It does not turn them into full proofs.")}</div></th><td>${instance ? "PASS" : "BLOCK"}</td></tr>
      </tbody></table>
      <p class="hint">${esc(result.scope || ev.entrypoint)}</p>
    </section>
    <details class="drawer"><summary>Scope and limitations</summary>
      <div class="drawer-body">
        <p>${esc(result.scope || ev.entrypoint)}. Ordinary tests were not run.</p>
        ${result.bounds || ev.bounds ? `<pre class="raw">${valueText(result.bounds || ev.bounds)}</pre>` : ""}
        <ul>${(rep.limitations || []).map(l => `<li>${esc(l)}</li>`).join("")}</ul>
        ${baseline ? `<p>In the recorded evaluation, conventional tests passed this case without detecting the issue. ${esc(loaded.baseline_note)}</p>` : ""}
      </div>
    </details>
    <details class="drawer"><summary>Engine details and logs</summary>
      <div class="drawer-body result-section">
        <p>Worker ${esc(ev.elapsed_ms ?? "—")} ms · HTTP ${esc(envelope.roundtrip_ms)} ms · Cache ${esc(envelope.cache)}</p>
        <p>${esc(ev.engine_version)} · ${esc(ev.worker_image_id)}<br>${esc(ev.worker_rootfs_digest)}</p>
        <pre class="raw">${esc(ev.worker_argv?.join(" ") || "No worker command reported")}</pre>
        <p>Artifact SHA-256<br><code>${esc(ev.artifact_hash)}</code></p>
        <p>Specification SHA-256<br><code>${esc(ev.spec_hash)}</code></p>
        ${ev.stdout_excerpt ? `<div>Standard output<pre class="raw">${esc(ev.stdout_excerpt)}</pre></div>` : ""}
        ${ev.stderr_excerpt ? `<div>Standard error<pre class="raw">${esc(ev.stderr_excerpt)}</pre></div>` : ""}
      </div>
    </details>
    <details class="drawer"><summary>Full JSON report</summary>
      <div class="drawer-body"><button class="btn" onclick="copyText(JSON.stringify(LAST_VERIFY.report, null, 2))">Copy report</button>
      <pre class="raw">${esc(JSON.stringify(rep, null, 2))}</pre></div>
    </details>`;
}

// ---- Fix-and-resubmit loop -------------------------------------------------------
// A model draft is only PROPOSED. It replaces the artifact file (never the spec) and is
// immediately re-verified; only KAI's verdict on that re-run counts.
const REPAIRABLE_KINDS = ["java", "sql", "rego", "z3_expression", "configuration"];
let LAST_VERIFY = null;      // { reqPayload, report } of the most recent live run
let PENDING_DRAFT = null;    // draft text waiting to be loaded
let repairRound = 0;

function repairButtonHtml(kind, status) {
  if (!["VIOLATED", "POTENTIAL_VIOLATION"].includes(status)) return "";
  if (!REPAIRABLE_KINDS.includes(kind)) {
    return `<div class="next-step">Fix the source that generated this file, regenerate it and verify again.</div>`;
  }
  return `
    <div style="margin-top:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
      <button id="repair-btn" class="btn" onclick="requestRepair()">Draft a repair</button>
      <span style="font-size:11.5px;color:var(--muted);">If configured, a repair model receives the artifact, specification and failure details. Review its draft before verifying.${repairRound ? ` Repair round ${repairRound} so far.` : ""}</span>
    </div>
    <div id="repair-out"></div>`;
}

async function requestRepair() {
  const out = $("repair-out");
  const btn = $("repair-btn");
  if (!out || !LAST_VERIFY) return;
  btn.disabled = true;
  out.innerHTML = `<div class="next-step">Drafting a repair from the counterexample…</div>`;
  try {
    const resp = await fetch("/api/repair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ request: LAST_VERIFY.reqPayload, report: LAST_VERIFY.report })
    });
    const data = await resp.json();
    if (!out.isConnected) return;
    if (!resp.ok) {
      out.innerHTML = `<div class="next-step" style="border-color:var(--amber);"><strong>Cannot draft a repair:</strong> ${esc(data.detail || resp.status)}</div>`;
      return;
    }
    renderRepairResult(data);
  } catch (err) {
    out.innerHTML = `<div class="next-step" style="border-color:var(--red);"><strong>Repair request failed:</strong> ${esc(err.message)}</div>`;
  } finally {
    btn.disabled = false;
  }
}

function renderRepairResult(data) {
  const out = $("repair-out");
  const manual = `
    <div style="margin-top:8px;">
      <div class="field-lbl">Or paste a corrected ${esc(data.artifact_path)} from any model or editor:</div>
      <textarea id="repair-paste" aria-label="Corrected file" class="field" style="width:100%;min-height:120px;font-family:var(--mono);font-size:12px;"></textarea>
      <button class="btn" style="margin-top:6px;" onclick="applyRepairDraft($('repair-paste').value)">Load pasted file &amp; re-verify</button>
    </div>`;
  if (data.state === "PROPOSED" && data.draft) {
    PENDING_DRAFT = data.draft;
    out.innerHTML = `
      <div class="step-box" style="margin-top:8px;border-style:dashed;">
        <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:center;margin-bottom:6px;">
          <strong style="font-size:13px;">Repair draft for ${esc(data.artifact_path)}</strong>
          <span class="badge" style="color:var(--amber);">PROPOSED · not verified</span>
        </div>
        <div style="font-size:11.5px;color:var(--muted);margin-bottom:6px;">Drafted by ${esc(data.model)} via ${esc(data.provider)} (packet ${esc(data.packet_id)}). Loading it replaces only the artifact file; the specification is unchanged.</div>
        <pre class="raw" style="max-height:260px;">${esc(data.draft)}</pre>
        <div style="display:flex;gap:8px;margin-top:6px;">
          <button class="btn" onclick="applyRepairDraft(PENDING_DRAFT)">Load draft &amp; re-verify →</button>
          <button class="btn" onclick="$('repair-out').innerHTML='';PENDING_DRAFT=null;">Discard</button>
        </div>
      </div>`;
    return;
  }
  const why = data.state === "PREPARED"
    ? "No repair model is configured on the Workbench server (set KAI_REPAIR_MODEL, plus a key or KAI_MODEL_HOST). Here is the exact prompt: run it in any model, then paste the corrected file below."
    : `The model reply was not usable (${esc(data.reason || data.state)}). Here is the exact prompt to run elsewhere.`;
  out.innerHTML = `
    <div class="step-box" style="margin-top:8px;border-style:dashed;">
      <div style="font-size:12.5px;margin-bottom:6px;">${why}</div>
      <textarea id="repair-prompt" aria-label="Repair prompt" class="field" readonly style="width:100%;min-height:140px;font-family:var(--mono);font-size:11.5px;">${esc(data.prompt || "")}</textarea>
      <button class="btn" style="margin-top:6px;" onclick="copyText($('repair-prompt').value)">Copy prompt</button>
      ${manual}
    </div>`;
}

function stripFence(text) {
  const m = String(text || "").match(/^\s*```[^\n]*\n([\s\S]*?)\n```\s*$/);
  return m ? m[1] + "\n" : String(text || "");
}

function applyRepairDraft(text) {
  const draft = stripFence(text);
  if (!draft.trim() || !LAST_VERIFY) return;
  if ($("raw-mode-toggle").checked) {
    const req = buildRequestFromForm();
    req.artifact.files[0].content = draft;
    setEditor("raw-request-editor", JSON.stringify(req, null, 2), "request.json");
    markEdited();
  } else {
    setEditor("art-editor", draft, currentRequest.artifact.files[0].path);
    onArtifactEdited();
  }
  repairRound++;
  $("edited").textContent = "Repair draft " + repairRound;
  runLiveVerification("repair");
}
