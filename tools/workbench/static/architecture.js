/**
 * tools/workbench/static/architecture.js
 * Two-layer interactive KAI Architecture & 7-Verifier Explorer.
 * Derived from qwen4:35b-a3b Wave 2b draft + orchestrator fixes for node mapping,
 * array rendering, verdict tones, button contrast, and standalone mode.
 * Zero external dependencies; strictly XSS-safe via local esc().
 */
(function () {
  "use strict";

  var DATA = null;
  var activeTab = "overview";
  var selectedNodeId = "admit";
  var selectedVerifierIdx = 0;
  var selectedSubTab = 0;
  var selectedTrioKey = "safe";
  var listenersBound = false;

  function esc(s) {
    if (s == null) return "";
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toneFor(status) {
    if (status === "PROVEN" || status === "deductive") return "green";
    if (status === "VIOLATED" || status === "ERROR") return "red";
    if (status === "CHECKED_INSTANCE" || status === "BOUNDED_VERIFIED" || status === "instance_validation") return "blue";
    if (status === "INCONCLUSIVE" || status === "POTENTIAL_VIOLATION") return "amber";
    return "neutral";
  }

  function flashBtn(btn, msg) {
    if (!btn) return;
    var orig = btn.textContent;
    btn.textContent = msg;
    setTimeout(function () { btn.textContent = orig; }, 1400);
  }

  function fallbackCopy(text, btn) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.cssText = "position:fixed;left:-9999px;top:-9999px";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
      flashBtn(btn, "Copied");
    } catch (_) {
      flashBtn(btn, "Copy failed");
    }
  }

  function copyValue(text, btn) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(
        function () { flashBtn(btn, "Copied"); },
        function () { fallbackCopy(text, btn); }
      );
    } else {
      fallbackCopy(text, btn);
    }
  }

  function loadData() {
    if (window.KAI_ARCH_DATA) return Promise.resolve(window.KAI_ARCH_DATA);
    return fetch("/static/architecture_data.json").then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  var PIPELINE_NODES = [
    { id: "inputs",        label: "Inputs",          sub: "Artifact + Spec",       x: 20,  w: 140 },
    { id: "admit",         label: "1. Admit",        sub: "Strict JSON + Schema",  x: 192, w: 136 },
    { id: "route",         label: "2. Route",        sub: "7 Self-Reg Adapters",   x: 360, w: 136 },
    { id: "sandbox",       label: "3. Sandbox",      sub: "unshare + pivot_root",  x: 528, w: 146 },
    { id: "decide_replay", label: "4. Decide/Replay",sub: "Solve + Check Witness", x: 706, w: 152 },
    { id: "outputs",       label: "Outputs",         sub: "Verdict + Hashes",      x: 890, w: 130 }
  ];

  function buildPipelineSVG() {
    var cy = 115;
    var nh = 68;
    var ny = cy - nh / 2;
    var selPos = PIPELINE_NODES.findIndex(function (n) { return n.id === selectedNodeId; });

    var svg = '<svg viewBox="0 0 1040 220" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="KAI Input to Verifier Pipeline to Output diagram">';
    svg += '<defs>'
      + '<marker id="arch-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path class="arch-arrow-fill" d="M0,0 L10,5 L0,10 Z"/></marker>'
      + '<marker id="arch-arr-hi" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path class="arch-arrow-hi" d="M0,0 L10,5 L0,10 Z"/></marker>'
      + '</defs>';

    svg += '<text x="90" y="54" text-anchor="middle" class="arch-node-sub">POST /v1/verifications</text>';
    svg += '<text x="525" y="54" text-anchor="middle" class="arch-node-sub">HEADLESS VERIFICATION CORE · NO LLM · NO NETWORK</text>';
    svg += '<text x="955" y="54" text-anchor="middle" class="arch-node-sub">CI GATE (0 / 1 / 2)</text>';

    for (var i = 0; i < PIPELINE_NODES.length - 1; i++) {
      var a = PIPELINE_NODES[i];
      var b = PIPELINE_NODES[i + 1];
      var x1 = a.x + a.w;
      var x2 = b.x - 2;
      var hi = selPos >= 0 && (i === selPos - 1 || i === selPos);
      svg += '<line class="arch-edge' + (hi ? ' arch-highlight' : '') + '" x1="' + x1 + '" y1="' + cy + '" x2="' + x2 + '" y2="' + cy + '" marker-end="url(#' + (hi ? 'arch-arr-hi' : 'arch-arr') + ')"/>';
    }

    PIPELINE_NODES.forEach(function (n) {
      var sel = n.id === selectedNodeId;
      svg += '<g class="arch-node' + (sel ? ' arch-selected' : '') + '" data-node-id="' + esc(n.id) + '" role="button" tabindex="0" aria-pressed="' + (sel ? 'true' : 'false') + '" aria-label="' + esc(n.label + ': ' + n.sub) + '">';
      svg += '<rect x="' + n.x + '" y="' + ny + '" width="' + n.w + '" height="' + nh + '" rx="9"/>';
      svg += '<text class="arch-node-title" x="' + (n.x + n.w / 2) + '" y="' + (cy - 4) + '" text-anchor="middle">' + esc(n.label) + '</text>';
      svg += '<text class="arch-node-sub" x="' + (n.x + n.w / 2) + '" y="' + (cy + 16) + '" text-anchor="middle">' + esc(n.sub) + '</text>';
      svg += '</g>';
    });

    svg += '<rect x="180" y="168" width="690" height="30" rx="6" fill="none" stroke="var(--border)" stroke-dasharray="4 4"/>';
    svg += '<text x="525" y="187" text-anchor="middle" class="arch-node-sub">Digest-pinned rootfs-m0-v1 (6 adapters) · rootfs-m2-v1 (+ OPA 1.0.0 for Rego) · Independent witness replay</text>';
    svg += '</svg>';
    return svg;
  }

  function buildMiniFlowSVG(v) {
    var nodes = [
      { title: "Input", sub: v.artifact_kind + " + " + v.accepted_spec_format },
      { title: "Adapter", sub: v.capability_id },
      { title: "Worker", sub: v.worker_image_id },
      { title: "Verdict", sub: v.assurance_class === "deductive" ? "PROVEN / VIOLATED" : "CHECKED_INSTANCE" }
    ];
    var bw = 178, gap = 28, startX = 22, cy = 56, bh = 58, by = cy - bh / 2;
    var svg = '<svg viewBox="0 0 840 112" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="' + esc(v.capability_id + ' flow') + '">';
    svg += '<defs><marker id="arch-mini-arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path class="arch-arrow-fill" d="M0,0 L10,5 L0,10 Z"/></marker></defs>';
    nodes.forEach(function (n, i) {
      var bx = startX + i * (bw + gap);
      if (i > 0) {
        svg += '<line class="arch-edge arch-highlight" x1="' + (bx - gap) + '" y1="' + cy + '" x2="' + (bx - 2) + '" y2="' + cy + '" marker-end="url(#arch-mini-arr)"/>';
      }
      svg += '<g class="arch-node' + (i === 1 ? ' arch-selected' : '') + '">';
      svg += '<rect x="' + bx + '" y="' + by + '" width="' + bw + '" height="' + bh + '" rx="8"/>';
      svg += '<text class="arch-node-title" x="' + (bx + bw / 2) + '" y="' + (cy - 5) + '" text-anchor="middle">' + esc(n.title) + '</text>';
      svg += '<text class="arch-node-sub" x="' + (bx + bw / 2) + '" y="' + (cy + 14) + '" text-anchor="middle">' + esc(n.sub.length > 26 ? n.sub.slice(0, 24) + "\u2026" : n.sub) + '</text>';
      svg += '</g>';
    });
    svg += '</svg>';
    return svg;
  }

  function renderInspector(ov) {
    if (selectedNodeId === "inputs") {
      return '<div class="arch-inspector-hdr"><h3>Request Inputs</h3><span class="arch-source">POST /v1/verifications</span></div>'
        + '<div class="arch-triple-grid">'
        + (ov.inputs || []).map(function (inp) {
          return '<div class="arch-mini-card"><h4>' + esc(inp.title) + '</h4>'
            + '<p style="color:var(--muted);margin:0 0 6px;">' + esc(inp.subtitle) + '</p>'
            + '<p style="margin:0;">' + esc(inp.description) + '</p>'
            + '<ul>' + (inp.examples || []).map(function (ex) { return '<li>' + esc(ex) + '</li>'; }).join("") + '</ul></div>';
        }).join("")
        + '</div>';
    }
    if (selectedNodeId === "outputs") {
      return '<div class="arch-inspector-hdr"><h3>Structured Verification Report &amp; CI Gate</h3><span class="arch-source">contract_version: "1.0"</span></div>'
        + '<p>Every response includes <code>overall_status</code>, per-obligation <code>results[]</code> (with <code>assurance</code>, <code>reason</code>, and replayed <code>counterexamples[]</code>), SHA-256 <code>evidence</code> hashes (<code>artifact_hash</code>, <code>spec_hash</code>, <code>worker_rootfs_digest</code>), and explicit <code>limitations[]</code>. Scroll below to compare all 8 verdicts and CI exit codes.</p>';
    }
    var stg = (ov.stages || []).find(function (s) { return s.id === selectedNodeId; });
    if (!stg) return '<p class="arch-empty">Select any stage in the diagram above to inspect what it enforces.</p>';
    return '<div class="arch-inspector-hdr"><h3>Stage ' + esc(stg.step) + ': ' + esc(stg.title) + ' — ' + esc(stg.subtitle) + '</h3>'
      + '<span class="arch-source">' + esc(stg.source) + '</span></div>'
      + '<p style="margin:0 0 10px;">' + esc(stg.summary) + '</p>'
      + '<ul class="arch-checklist">' + (stg.checks || []).map(function (c) { return '<li>' + esc(c) + '</li>'; }).join("") + '</ul>';
  }

  function renderHeaderAndTabs(ov) {
    return '<div class="arch-header">'
      + '<div class="arch-header-top"><span class="arch-eyebrow">解 · Architecture &amp; Verifier Guide</span>'
      + '<span class="arch-pill">7 Verifiers · 2 Worker Images · Offline</span></div>'
      + '<h1>' + esc(ov.title) + '</h1>'
      + '<p class="arch-tagline">' + esc(ov.tagline) + '</p>'
      + '<p class="arch-summary">' + esc(ov.summary) + '</p>'
      + '</div>'
      + '<div class="arch-tabs" role="tablist" aria-label="Architecture views">'
      + '<button type="button" role="tab" aria-selected="' + (activeTab === "overview") + '" class="arch-tab' + (activeTab === "overview" ? " arch-active" : "") + '" data-tab="overview">Overview: Input \u2192 KAI \u2192 Output</button>'
      + '<button type="button" role="tab" aria-selected="' + (activeTab === "verifiers") + '" class="arch-tab' + (activeTab === "verifiers" ? " arch-active" : "") + '" data-tab="verifiers">7 Verifiers Deep Dive</button>'
      + '</div>';
  }

  function renderOverview() {
    var ov = DATA.overview;
    var verdictsHtml = (ov.verdicts || []).map(function (v) {
      return '<div class="arch-verdict-card v-' + esc(v.status) + '">'
        + '<span class="arch-pill" data-tone="' + esc(toneFor(v.status)) + '">' + esc(v.status) + '</span>'
        + '<div class="arch-verdict-phrase">' + esc(v.genesis_phrase) + '</div>'
        + '<div>' + esc(v.meaning) + '</div>'
        + '<div style="font-size:12px;color:var(--muted);"><strong>Check:</strong> ' + esc(v.what_to_check) + '</div>'
        + '<div class="arch-verdict-meta"><span>Strict: ' + esc(v.ci_strict) + '</span><span>Instance: ' + esc(v.ci_instance) + '</span></div>'
        + '</div>';
    }).join("");

    var gatesHtml = (ov.ci_gates || []).map(function (g) {
      return '<div class="arch-gate-card gate-' + esc(g.exit_code) + '">'
        + '<span class="arch-pill" data-tone="' + (g.exit_code === 0 ? "green" : g.exit_code === 1 ? "red" : "amber") + '">exit ' + esc(g.exit_code) + '</span>'
        + '<strong>' + esc(g.label) + '</strong>'
        + '<div style="color:var(--muted);">' + esc(g.condition) + '</div>'
        + '<div>' + esc(g.action) + '</div>'
        + '</div>';
    }).join("");

    return '<div class="arch-shell">'
      + renderHeaderAndTabs(ov)
      + '<div class="arch-svg-wrap">' + buildPipelineSVG()
      + '<p class="arch-svg-hint">Select any node (click or Enter/Space) to inspect its checks and guarantees.</p></div>'
      + '<div class="arch-inspector">' + renderInspector(ov) + '</div>'
      + '<div class="arch-section"><h3>What the Seal Reveals (All 8 Verdicts)</h3><div class="arch-verdict-strip">' + verdictsHtml + '</div></div>'
      + '<div class="arch-section"><h3>CI Gate Exit Codes</h3><div class="arch-gate-grid">' + gatesHtml + '</div></div>'
      + '<div class="arch-cta-bar"><span style="color:var(--muted);font-size:13px;">Ready to inspect how each adapter works, what inputs to build, and what to check in its output?</span>'
      + '<button type="button" class="arch-cta" data-tab="verifiers">Explore all 7 verifiers \u2192</button></div>'
      + '</div>';
  }

  function renderSubPanel(v) {
    if (selectedSubTab === 0) {
      return '<p>' + esc(v.what_it_is) + '</p>'
        + '<div class="arch-kv-grid">'
        + '<div class="arch-kv-box"><strong>Engine</strong>' + esc(v.engine_version) + '</div>'
        + '<div class="arch-kv-box"><strong>Artifact Kind</strong><code>' + esc(v.artifact_kind) + '</code></div>'
        + '<div class="arch-kv-box"><strong>Spec Format</strong><code>' + esc(v.accepted_spec_format) + '</code></div>'
        + '<div class="arch-kv-box"><strong>Worker &amp; Assurance</strong><code>' + esc(v.worker_image_id) + '</code> · <span class="arch-pill" data-tone="' + esc(toneFor(v.assurance_class)) + '">' + esc(v.assurance_class) + '</span></div>'
        + '</div>'
        + '<div><h4>How It Works</h4><ul class="arch-checklist">'
        + (v.how_it_works_steps || []).map(function (s) { return '<li>' + esc(s) + '</li>'; }).join("") + '</ul></div>'
        + '<div><h4>Supported Fragment</h4><p>' + esc(v.supported_fragment) + '</p></div>'
        + '<div><h4>Explicit Fail-Closed Boundaries</h4><ul class="arch-checklist">'
        + (v.fail_closed_boundaries || []).map(function (b) { return '<li>' + esc(b) + '</li>'; }).join("") + '</ul></div>'
        + '<div><h4>Engine Limitations</h4><ul class="arch-checklist">'
        + (Array.isArray(v.limitations) ? v.limitations : [v.limitations]).filter(Boolean).map(function (l) { return '<li>' + esc(l) + '</li>'; }).join("") + '</ul></div>';
    }
    if (selectedSubTab === 1) {
      var ig = v.input_guide || {};
      var tpl = typeof ig.minimal_template === "string" ? ig.minimal_template : JSON.stringify(ig.minimal_template || {}, null, 2);
      return '<div class="arch-kv-grid">'
        + '<div class="arch-kv-box"><strong>Entry Point Rule</strong>' + esc(ig.entrypoint_rule) + '</div>'
        + '<div class="arch-kv-box"><strong>Artifact Files</strong>' + esc(ig.artifact_files) + '</div>'
        + '<div class="arch-kv-box"><strong>Specification Files</strong>' + esc(ig.spec_files) + '</div>'
        + '<div class="arch-kv-box"><strong>Obligations Rule</strong>' + esc(ig.obligations_rule) + '</div>'
        + '</div>'
        + '<div><h4>Common Mistakes</h4><div class="arch-table-wrap"><table class="arch-table">'
        + '<thead><tr><th>Mistake</th><th>KAI Returns</th></tr></thead><tbody>'
        + (ig.common_mistakes || []).map(function (m) {
          return '<tr><td>' + esc(m.mistake) + '</td><td><span class="arch-pill" data-tone="' + esc(toneFor(m.result)) + '">' + esc(m.result) + '</span></td></tr>';
        }).join("")
        + '</tbody></table></div></div>'
        + '<div><h4>Minimal Request Template</h4>'
        + '<div class="arch-code-box"><pre><code>' + esc(tpl) + '</code></pre>'
        + '<button type="button" class="arch-copy-btn" data-copy-tpl="1">Copy</button></div></div>';
    }
    if (selectedSubTab === 2) {
      var oc = v.output_checklist || [];
      return '<div class="arch-table-wrap"><table class="arch-table">'
        + '<thead><tr><th>Field</th><th>What to Verify</th><th>Red Flag</th></tr></thead><tbody>'
        + oc.map(function (row) {
          return '<tr><td><code>' + esc(row.field) + '</code></td><td>' + esc(row.what_to_verify) + '</td><td class="arch-red-flag">' + esc(row.red_flag) + '</td></tr>';
        }).join("")
        + '</tbody></table></div>';
    }
    var trio = v.example_trio || {};
    var defs = [
      { key: "safe", label: "Safe" },
      { key: "buggy", label: "Buggy" },
      { key: "fail_closed", label: "Fail-Closed" }
    ];
    var entry = trio[selectedTrioKey] || trio.safe;
    var hasLiveHook = typeof window.openCaseFromBatch === "function";
    return '<div class="arch-trio-tabs" role="tablist">'
      + defs.map(function (d) {
        var on = d.key === selectedTrioKey;
        return '<button type="button" role="tab" aria-selected="' + on + '" class="arch-trio-tab' + (on ? " arch-active" : "") + '" data-trio-key="' + d.key + '">' + esc(d.label) + '</button>';
      }).join("") + '</div>'
      + (entry ? '<div class="arch-trio-card trio-' + esc(selectedTrioKey) + '">'
        + '<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">'
        + '<span class="arch-pill" data-tone="' + esc(toneFor(entry.expected_verdict)) + '">' + esc(entry.expected_verdict) + '</span>'
        + '<code>' + esc(entry.case_id) + '</code></div>'
        + '<div><strong>' + esc(entry.label) + '</strong></div>'
        + '<p>' + esc(entry.takeaway) + '</p>'
        + (hasLiveHook
          ? '<button type="button" class="arch-open-btn" data-case-id="' + esc(entry.case_id) + '">Open live example in Workbench \u2192</button>'
          : '<span class="arch-pill">Run in Workbench: ' + esc(entry.case_id) + '</span>')
        + '</div>' : '<p class="arch-empty">No example available.</p>');
  }

  function renderVerifiers() {
    var list = DATA.verifiers || [];
    var v = list[selectedVerifierIdx] || list[0];
    var subTabs = ["What It Is & Boundaries", "How to Create Inputs", "What to Check in Output", "Example Trio"];

    var cards = list.map(function (item, idx) {
      var sel = idx === selectedVerifierIdx;
      return '<button type="button" class="arch-vcard' + (sel ? " arch-selected" : "") + '" data-verifier-idx="' + idx + '" aria-pressed="' + sel + '">'
        + '<h3>' + esc(item.label) + '</h3>'
        + '<p>' + esc(item.tagline) + '</p>'
        + '<div class="arch-pill-row">'
        + '<span class="arch-pill">' + esc(item.engine) + '</span>'
        + '<span class="arch-pill" data-tone="' + esc(toneFor(item.assurance_class)) + '">' + esc(item.assurance_class === "deductive" ? "deductive" : "instance") + '</span>'
        + '<span class="arch-pill">' + esc(item.worker_image_id) + '</span>'
        + '</div></button>';
    }).join("");

    return '<div class="arch-shell">'
      + renderHeaderAndTabs(DATA.overview)
      + '<div class="arch-vgrid">' + cards + '</div>'
      + (v ? '<div class="arch-svg-wrap">' + buildMiniFlowSVG(v) + '</div>'
        + '<div class="arch-subtabs" role="tablist">'
        + subTabs.map(function (label, i) {
          var on = i === selectedSubTab;
          return '<button type="button" role="tab" aria-selected="' + on + '" class="arch-subtab' + (on ? " arch-active" : "") + '" data-subtab-idx="' + i + '">' + esc(label) + '</button>';
        }).join("") + '</div>'
        + '<div class="arch-panel">' + renderSubPanel(v) + '</div>' : '<p class="arch-empty">No verifiers loaded.</p>')
      + '</div>';
  }

  // Rendering replaces every control, so return focus to the one the user just activated.
  var FOCUS_KEYS = ["data-tab", "data-node-id", "data-verifier-idx", "data-subtab-idx", "data-trio-key"];

  function focusedControl(root) {
    var el = document.activeElement;
    if (!el || !root.contains(el)) return null;
    var key = FOCUS_KEYS.find(function (k) { return el.hasAttribute(k); });
    if (!key) return null;
    // The bottom call to action disappears, so its tab takes focus and must scroll into view.
    return { selector: "[" + key + '="' + el.getAttribute(key) + '"]', scroll: el.classList.contains("arch-cta") };
  }

  function render() {
    var root = document.getElementById("arch-root");
    if (!root) return;
    var focused = focusedControl(root);
    if (!DATA) {
      root.innerHTML = '<div class="arch-shell"><p class="arch-empty">Loading architecture guide\u2026</p></div>';
      return;
    }
    root.innerHTML = activeTab === "overview" ? renderOverview() : renderVerifiers();
    var next = focused && root.querySelector(focused.selector);
    if (next) next.focus({ preventScroll: !focused.scroll });
  }

  function handleActivate(target) {
    var tabBtn = target.closest("[data-tab]");
    if (tabBtn) {
      activeTab = tabBtn.getAttribute("data-tab");
      render();
      return true;
    }
    var node = target.closest(".arch-node[data-node-id]");
    if (node) {
      selectedNodeId = node.getAttribute("data-node-id");
      render();
      return true;
    }
    var vcard = target.closest(".arch-vcard[data-verifier-idx]");
    if (vcard) {
      selectedVerifierIdx = parseInt(vcard.getAttribute("data-verifier-idx"), 10);
      selectedSubTab = 0;
      selectedTrioKey = "safe";
      render();
      return true;
    }
    var subBtn = target.closest("[data-subtab-idx]");
    if (subBtn) {
      selectedSubTab = parseInt(subBtn.getAttribute("data-subtab-idx"), 10);
      render();
      return true;
    }
    var trioBtn = target.closest("[data-trio-key]");
    if (trioBtn) {
      selectedTrioKey = trioBtn.getAttribute("data-trio-key");
      render();
      return true;
    }
    var copyBtn = target.closest("[data-copy-tpl]");
    if (copyBtn && DATA && DATA.verifiers[selectedVerifierIdx]) {
      var tpl = DATA.verifiers[selectedVerifierIdx].input_guide?.minimal_template;
      var text = typeof tpl === "string" ? tpl : JSON.stringify(tpl || {}, null, 2);
      copyValue(text, copyBtn);
      return true;
    }
    var openBtn = target.closest("[data-case-id]");
    if (openBtn && typeof window.openCaseFromBatch === "function") {
      window.openCaseFromBatch(openBtn.getAttribute("data-case-id"));
      return true;
    }
    return false;
  }

  function bindListeners(root) {
    if (listenersBound) return;
    listenersBound = true;
    root.addEventListener("click", function (e) { handleActivate(e.target); });
    root.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        if (e.target.closest(".arch-node[data-node-id]")) {
          e.preventDefault();
          handleActivate(e.target);
        }
      }
    });
  }

  function init() {
    var root = document.getElementById("arch-root");
    if (!root) return Promise.resolve();
    bindListeners(root);
    if (DATA) {
      render();
      return Promise.resolve();
    }
    render();
    return loadData().then(function (d) {
      DATA = d;
      render();
    }).catch(function (err) {
      root.innerHTML = '<div class="arch-shell"><p class="arch-empty">Could not load architecture data: ' + esc(err && err.message ? err.message : err) + '</p></div>';
    });
  }

  function selectStage(stageId) {
    activeTab = "overview";
    selectedNodeId = stageId;
    if (DATA) render();
  }

  function selectVerifier(capabilityId) {
    activeTab = "verifiers";
    var idx = (DATA?.verifiers || []).findIndex(function (v) { return v.capability_id === capabilityId; });
    if (idx >= 0) {
      selectedVerifierIdx = idx;
      selectedSubTab = 0;
      selectedTrioKey = "safe";
    }
    if (DATA) render();
  }

  window.KaiArchitecture = { init: init, selectStage: selectStage, selectVerifier: selectVerifier };
})();
