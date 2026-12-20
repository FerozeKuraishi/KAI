/**
 * tools/workbench/static/architecture.js
 * KAI Architecture Explorer — dual-mode, XSS-safe, keyboard-accessible.
 */
(function () {
  'use strict';

  /* ── helpers ──────────────────────────────────────────────────────── */

  function esc(s) {
    if (s == null) return '';
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#x27;');
  }

  function copyText(text, btn) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(function () {
        flashBtn(btn, 'Copied!');
      }).catch(function () { fallbackCopy(text, btn); });
    } else {
      fallbackCopy(text, btn);
    }
  }

  function fallbackCopy(text, btn) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;left:-9999px';
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      document.body.removeChild(ta);
      flashBtn(btn, 'Copied!');
    } catch (_) {
      flashBtn(btn, 'Copy failed');
    }
  }

  function flashBtn(btn, msg) {
    if (!btn) return;
    var orig = btn.textContent;
    btn.textContent = msg;
    setTimeout(function () { btn.textContent = orig; }, 1200);
  }

  function openCase(caseId) {
    if (typeof window.openCaseFromBatch === 'function') {
      window.openCaseFromBatch(caseId);
    } else {
      alert('Run in Workbench: ' + caseId);
    }
  }

  /* ── state ────────────────────────────────────────────────────────── */

  var DATA = null;
  var activeTab = 'overview';
  var selectedStageIdx = -1;
  var selectedVerifierIdx = -1;
  var selectedSubTab = 0;
  var selectedTrioIdx = 0;

  /* ── data loading ─────────────────────────────────────────────────── */

  function loadData() {
    return new Promise(function (resolve, reject) {
      if (window.KAI_ARCH_DATA) {
        resolve(window.KAI_ARCH_DATA);
        return;
      }
      fetch('/static/architecture_data.json')
        .then(function (r) { return r.json(); })
        .then(resolve)
        .catch(reject);
    });
  }

  /* ── SVG pipeline (overview) ──────────────────────────────────────── */

  var PIPELINE_NODES = [
    { id: 'inputs',  label: 'Inputs',          x: 20,  w: 140 },
    { id: 'admit',   label: 'Admit',            x: 200, w: 120 },
    { id: 'route',   label: 'Route',            x: 360, w: 120 },
    { id: 'sandbox', label: 'Sandbox',          x: 520, w: 130 },
    { id: 'decide',  label: 'Decide & Replay',  x: 690, w: 160 },
    { id: 'outputs', label: 'Outputs / Verdicts', x: 890, w: 130 }
  ];

  function buildPipelineSVG() {
    var cy = 140;
    var nh = 52;
    var ny = cy - nh / 2;
    var svg = '<svg viewBox="0 0 1040 280" xmlns="http://www.w3.org/2000/svg" '
      + 'style="width:100%;height:auto;font-family:inherit" role="img" '
      + 'aria-label="KAI verification pipeline">';

    /* edges */
    for (var i = 0; i < PIPELINE_NODES.length - 1; i++) {
      var a = PIPELINE_NODES[i];
      var b = PIPELINE_NODES[i + 1];
      var x1 = a.x + a.w;
      var x2 = b.x;
      var mx = (x1 + x2) / 2;
      svg += '<path class="arch-edge" d="M' + x1 + ',' + cy
        + ' C' + mx + ',' + cy + ' ' + mx + ',' + cy + ' ' + x2 + ',' + cy
        + '" fill="none" stroke="currentColor" stroke-width="2" marker-end="url(#arrowhead)"/>';
    }

    /* arrowhead marker */
    svg += '<defs><marker id="arrowhead" viewBox="0 0 10 10" refX="9" refY="5" '
      + 'markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
      + '<path d="M0,0 L10,5 L0,10 Z" fill="currentColor"/></marker></defs>';

    /* nodes */
    PIPELINE_NODES.forEach(function (n, idx) {
      var sel = idx === selectedStageIdx ? ' selected' : '';
      svg += '<g class="arch-node' + sel + '" data-stage-idx="' + idx + '" '
        + 'role="button" tabindex="0" aria-label="' + esc(n.label) + '" '
        + 'style="cursor:pointer">';
      svg += '<rect x="' + n.x + '" y="' + ny + '" width="' + n.w + '" height="' + nh
        + '" rx="10" ry="10"/>';
      svg += '<text x="' + (n.x + n.w / 2) + '" y="' + (cy + 5)
        + '" text-anchor="middle" font-size="14" fill="currentColor">'
        + esc(n.label) + '</text>';
      svg += '</g>';
    });

    svg += '</svg>';
    return svg;
  }

  /* ── mini flow SVG (verifier detail) ─────────────────────────────── */

  function buildMiniFlowSVG(verifier) {
    var steps = verifier.how_it_works_steps || [];
    var count = steps.length || 1;
    var boxW = 140;
    var gap = 20;
    var totalW = count * boxW + (count - 1) * gap;
    var startX = Math.max(0, (840 - totalW) / 2);
    var cy = 60;
    var bh = 44;
    var by = cy - bh / 2;

    var svg = '<svg viewBox="0 0 840 120" xmlns="http://www.w3.org/2000/svg" '
      + 'style="width:100%;height:auto;font-family:inherit" role="img" '
      + 'aria-label="Verifier flow">';

    svg += '<defs><marker id="mini-arrow" viewBox="0 0 10 10" refX="9" refY="5" '
      + 'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
      + '<path d="M0,0 L10,5 L0,10 Z" fill="currentColor"/></marker></defs>';

    steps.forEach(function (step, i) {
      var bx = startX + i * (boxW + gap);
      if (i > 0) {
        var px = bx - gap;
        svg += '<line x1="' + px + '" y1="' + cy + '" x2="' + bx
          + '" y2="' + cy + '" stroke="currentColor" stroke-width="2" '
          + 'marker-end="url(#mini-arrow)"/>';
      }
      svg += '<rect x="' + bx + '" y="' + by + '" width="' + boxW + '" height="' + bh
        + '" rx="8" ry="8" fill="none" stroke="currentColor" stroke-width="1.5"/>';
      var label = step.length > 22 ? step.slice(0, 20) + '\u2026' : step;
      svg += '<text x="' + (bx + boxW / 2) + '" y="' + (cy + 5)
        + '" text-anchor="middle" font-size="12" fill="currentColor">'
        + esc(label) + '</text>';
    });

    svg += '</svg>';
    return svg;
  }

  /* ── overview tab renderer ────────────────────────────────────────── */

  function renderOverview() {
    var ov = DATA.overview;
    var html = '';

    /* header */
    html += '<div class="arch-header">';
    html += '<h1>' + esc(ov.title) + '</h1>';
    if (ov.tagline) html += '<p class="arch-tagline">' + esc(ov.tagline) + '</p>';
    if (ov.summary) html += '<p class="arch-summary">' + esc(ov.summary) + '</p>';
    html += '</div>';

    /* tabs */
    html += '<div class="arch-tabs">';
    html += '<button class="arch-tab' + (activeTab === 'overview' ? ' active' : '')
      + '" data-tab="overview">Overview</button>';
    html += '<button class="arch-tab' + (activeTab === 'verifiers' ? ' active' : '')
      + '" data-tab="verifiers">7 Verifiers Deep Dive</button>';
    html += '</div>';

    /* SVG pipeline */
    html += '<div class="arch-svg-wrap">' + buildPipelineSVG() + '</div>';

    /* inspector */
    html += '<div class="arch-inspector" id="arch-inspector">';
    if (selectedStageIdx >= 0 && selectedStageIdx < ov.stages.length) {
      var stg = ov.stages[selectedStageIdx];
      html += '<h3>' + esc(stg.title) + '</h3>';
      if (stg.subtitle) html += '<p><em>' + esc(stg.subtitle) + '</em></p>';
      if (stg.source) html += '<p>Source: ' + esc(stg.source) + '</p>';
      html += '<p>' + esc(stg.summary) + '</p>';
      if (stg.checks && stg.checks.length) {
        html += '<ul class="arch-checklist">';
        stg.checks.forEach(function (c) { html += '<li>' + esc(c) + '</li>'; });
        html += '</ul>';
      }
    } else if (selectedStageIdx >= 0) {
      /* input selected */
      var inp = ov.inputs[selectedStageIdx];
      if (inp) {
        html += '<h3>' + esc(inp.title) + '</h3>';
        if (inp.subtitle) html += '<p><em>' + esc(inp.subtitle) + '</em></p>';
        html += '<p>' + esc(inp.description) + '</p>';
        if (inp.examples && inp.examples.length) {
          html += '<p>Examples: ' + esc(inp.examples.join(', ')) + '</p>';
        }
      }
    } else {
      html += '<p class="arch-empty">Click a pipeline node to inspect details.</p>';
    }
    html += '</div>';

    /* verdict explorer strip */
    html += '<div class="arch-verdict-strip">';
    (ov.verdicts || []).forEach(function (v) {
      html += '<div class="arch-verdict-card">';
      html += '<span class="arch-pill">' + esc(v.status) + '</span>';
      html += '<p><strong>' + esc(v.genesis_phrase) + '</strong></p>';
      html += '<p>' + esc(v.meaning) + '</p>';
      html += '<p>CI strict: ' + esc(v.ci_strict) + '</p>';
      html += '<p>CI instance: ' + esc(v.ci_instance) + '</p>';
      html += '<p>What to check: ' + esc(v.what_to_check) + '</p>';
      html += '</div>';
    });
    html += '</div>';

    /* CI gates */
    html += '<div class="arch-gate-grid">';
    (ov.ci_gates || []).forEach(function (g) {
      html += '<div class="arch-verdict-card">';
      html += '<span class="arch-pill">exit ' + esc(g.exit_code) + '</span>';
      html += '<p><strong>' + esc(g.label) + '</strong></p>';
      html += '<p>Condition: ' + esc(g.condition) + '</p>';
      html += '<p>Action: ' + esc(g.action) + '</p>';
      html += '</div>';
    });
    html += '</div>';

    /* CTA to verifiers */
    html += '<div style="text-align:center;margin:1.5rem 0">';
    html += '<button class="arch-cta" data-tab="verifiers">Explore all 7 verifiers \u2192</button>';
    html += '</div>';

    return html;
  }

  /* ── verifiers tab renderer ───────────────────────────────────────── */

  function renderVerifierList() {
    var html = '<div class="arch-vgrid">';
    (DATA.verifiers || []).forEach(function (v, i) {
      var sel = i === selectedVerifierIdx ? ' selected' : '';
      html += '<div class="arch-vcard' + sel + '" data-verifier-idx="' + i
        + '" role="button" tabindex="0" aria-label="' + esc(v.label) + '">';
      html += '<h3>' + esc(v.label) + '</h3>';
      html += '<p>' + esc(v.tagline) + '</p>';
      html += '<span class="arch-pill">' + esc(v.engine) + '</span> ';
      html += '<span class="arch-pill">' + esc(v.assurance_class) + '</span> ';
      html += '<span class="arch-pill">' + esc(v.worker_image_id) + '</span>';
      html += '</div>';
    });
    html += '</div>';
    return html;
  }

  function renderVerifierDetail(v) {
    var html = '';

    /* mini flow SVG */
    html += '<div class="arch-svg-wrap">' + buildMiniFlowSVG(v) + '</div>';

    /* sub-tabs */
    var subTabs = [
      'What It Is & Boundaries',
      'How to Create Inputs',
      'What to Check in Output',
      'Example Trio'
    ];
    html += '<div class="arch-subtabs">';
    subTabs.forEach(function (t, i) {
      html += '<button class="arch-subtab' + (i === selectedSubTab ? ' active' : '')
        + '" data-subtab-idx="' + i + '">' + esc(t) + '</button>';
    });
    html += '</div>';

    /* sub-tab panels */
    html += '<div class="arch-panel">';
    switch (selectedSubTab) {
      case 0: html += renderSubWhatItIs(v); break;
      case 1: html += renderSubInputs(v); break;
      case 2: html += renderSubOutput(v); break;
      case 3: html += renderSubTrio(v); break;
    }
    html += '</div>';

    return html;
  }

  function renderSubWhatItIs(v) {
    var html = '';
    html += '<h3>' + esc(v.label) + '</h3>';
    html += '<p>' + esc(v.what_it_is) + '</p>';
    html += '<h4>Engine</h4>';
    html += '<p>' + esc(v.engine) + ' ' + esc(v.engine_version) + '</p>';
    html += '<h4>Language & Version</h4>';
    html += '<p>' + esc(v.language_and_version) + '</p>';
    html += '<h4>Artifact Kind</h4>';
    html += '<p>' + esc(v.artifact_kind) + '</p>';
    html += '<h4>Accepted Spec Format</h4>';
    html += '<p>' + esc(v.accepted_spec_format) + '</p>';
    html += '<h4>Supported Fragment</h4>';
    html += '<p>' + esc(v.supported_fragment) + '</p>';
    html += '<h4>Limitations</h4>';
    html += '<p>' + esc(v.limitations) + '</p>';
    html += '<h4>Fail-Closed Boundaries</h4>';
    html += '<ul class="arch-checklist">';
    (v.fail_closed_boundaries || []).forEach(function (b) {
      html += '<li>' + esc(b) + '</li>';
    });
    html += '</ul>';
    return html;
  }

  function renderSubInputs(v) {
    var html = '';
    var ig = v.input_guide || {};
    if (ig.entrypoint_rule) html += '<h4>Entrypoint Rule</h4><p>' + esc(ig.entrypoint_rule) + '</p>';
    if (ig.artifact_files) html += '<h4>Artifact Files</h4><p>' + esc(ig.artifact_files) + '</p>';
    if (ig.spec_files) html += '<h4>Spec Files</h4><p>' + esc(ig.spec_files) + '</p>';
    if (ig.obligations_rule) html += '<h4>Obligations Rule</h4><p>' + esc(ig.obligations_rule) + '</p>';
    if (ig.common_422_pitfalls) {
      html += '<h4>Common 422 Pitfalls</h4><p>' + esc(ig.common_422_pitfalls) + '</p>';
    }
    if (ig.minimal_template) {
      var tpl = typeof ig.minimal_template === 'string'
        ? ig.minimal_template
        : JSON.stringify(ig.minimal_template, null, 2);
      html += '<h4>Minimal Template</h4>';
      html += '<div class="arch-code-box"><pre>' + esc(tpl) + '</pre>';
      html += '<button class="arch-copy-btn" data-copy-text="' + esc(tpl)
        + '">Copy</button></div>';
    }
    return html;
  }

  function renderSubOutput(v) {
    var html = '';
    var oc = v.output_checklist || [];
    if (!oc.length) return '<p class="arch-empty">No output checklist available.</p>';
    html += '<table style="width:100%;border-collapse:collapse">';
    html += '<thead><tr><th>Field</th><th>What to Verify</th><th>Red Flag</th></tr></thead><tbody>';
    oc.forEach(function (row) {
      html += '<tr>';
      html += '<td>' + esc(row.field) + '</td>';
      html += '<td>' + esc(row.what_to_verify) + '</td>';
      html += '<td>' + esc(row.red_flag) + '</td>';
      html += '</tr>';
    });
    html += '</tbody></table>';
    return html;
  }

  function renderSubTrio(v) {
    var html = '';
    var trio = v.example_trio;
    if (!trio) return '<p class="arch-empty">No example trio available.</p>';

    var keys = ['safe', 'buggy', 'fail_closed'];
    var labels = ['Safe', 'Buggy', 'Fail-Closed'];
    html += '<div class="arch-trio-tabs">';
    keys.forEach(function (k, i) {
      html += '<button class="arch-trio-tab' + (i === selectedTrioIdx ? ' active' : '')
        + '" data-trio-idx="' + i + '">' + esc(labels[i]) + '</button>';
    });
    html += '</div>';

    var entry = trio[keys[selectedTrioIdx]];
    if (entry) {
      html += '<div class="arch-trio-card">';
      html += '<p><strong>Case ID:</strong> ' + esc(entry.case_id) + '</p>';
      html += '<p><strong>Label:</strong> ' + esc(entry.label) + '</p>';
      html += '<p><strong>Expected Verdict:</strong> ' + esc(entry.expected_verdict) + '</p>';
      html += '<p><strong>Ground Truth Class:</strong> ' + esc(entry.ground_truth_class) + '</p>';
      html += '<p><strong>Takeaway:</strong> ' + esc(entry.takeaway) + '</p>';
      html += '<button class="arch-open-btn" data-case-id="' + esc(entry.case_id)
        + '">Open live example in Workbench</button>';
      html += '</div>';
    }
    return html;
  }

  function renderVerifiersTab() {
    var html = '';

    /* tabs */
    html += '<div class="arch-tabs">';
    html += '<button class="arch-tab' + (activeTab === 'overview' ? '' : '')
      + '" data-tab="overview">Overview</button>';
    html += '<button class="arch-tab active" data-tab="verifiers">7 Verifiers Deep Dive</button>';
    html += '</div>';

    /* verifier card grid */
    html += renderVerifierList();

    /* detail panel */
    if (selectedVerifierIdx >= 0 && selectedVerifierIdx < (DATA.verifiers || []).length) {
      html += renderVerifierDetail(DATA.verifiers[selectedVerifierIdx]);
    } else {
      html += '<p class="arch-empty">Select a verifier card above to see details.</p>';
    }

    return html;
  }

  /* ── event delegation ─────────────────────────────────────────────── */

  function onRootClick(e) {
    var t = e.target;

    /* tab switching */
    var tabBtn = t.closest('[data-tab]');
    if (tabBtn) {
      activeTab = tabBtn.getAttribute('data-tab');
      selectedStageIdx = -1;
      selectedVerifierIdx = -1;
      selectedSubTab = 0;
      selectedTrioIdx = 0;
      render();
      return;
    }

    /* pipeline node click */
    var node = t.closest('.arch-node');
    if (node) {
      var idx = parseInt(node.getAttribute('data-stage-idx'), 10);
      selectedStageIdx = selectedStageIdx === idx ? -1 : idx;
      render();
      return;
    }

    /* verifier card click */
    var vcard = t.closest('.arch-vcard');
    if (vcard) {
      var vi = parseInt(vcard.getAttribute('data-verifier-idx'), 10);
      selectedVerifierIdx = selectedVerifierIdx === vi ? -1 : vi;
      selectedSubTab = 0;
      selectedTrioIdx = 0;
      render();
      return;
    }

    /* sub-tab click */
    var subBtn = t.closest('[data-subtab-idx]');
    if (subBtn) {
      selectedSubTab = parseInt(subBtn.getAttribute('data-subtab-idx'), 10);
      selectedTrioIdx = 0;
      render();
      return;
    }

    /* trio tab click */
    var trioBtn = t.closest('[data-trio-idx]');
    if (trioBtn) {
      selectedTrioIdx = parseInt(trioBtn.getAttribute('data-trio-idx'), 10);
      render();
      return;
    }

    /* copy button */
    var copyBtn = t.closest('.arch-copy-btn');
    if (copyBtn) {
      copyText(copyBtn.getAttribute('data-copy-text'), copyBtn);
      return;
    }

    /* open case button */
    var openBtn = t.closest('.arch-open-btn');
    if (openBtn) {
      openCase(openBtn.getAttribute('data-case-id'));
      return;
    }
  }

  function onRootKeydown(e) {
    if (e.key === 'Enter' || e.key === ' ') {
      var t = e.target;
      if (t.getAttribute && (t.getAttribute('role') === 'button' || t.getAttribute('tabindex') === '0')) {
        e.preventDefault();
        t.click();
      }
    }
  }

  /* ── render ───────────────────────────────────────────────────────── */

  function render() {
    var root = document.getElementById('arch-root');
    if (!root || !DATA) return;
    root.innerHTML = activeTab === 'overview' ? renderOverview() : renderVerifiersTab();
  }

  /* ── public API ───────────────────────────────────────────────────── */

  function init() {
    loadData().then(function (data) {
      DATA = data;
      var root = document.getElementById('arch-root');
      if (!root) return;
      root.addEventListener('click', onRootClick);
      root.addEventListener('keydown', onRootKeydown);
      render();
    }).catch(function (err) {
      var root = document.getElementById('arch-root');
      if (root) root.innerHTML = '<p class="arch-empty">Failed to load architecture data.</p>';
      console.error('KAI Architecture load error:', err);
    });
  }

  function selectStage(idx) {
    selectedStageIdx = idx;
    activeTab = 'overview';
    render();
  }

  function selectVerifier(idx) {
    selectedVerifierIdx = idx;
    activeTab = 'verifiers';
    selectedSubTab = 0;
    selectedTrioIdx = 0;
    render();
  }

  window.KaiArchitecture = {
    init: init,
    selectStage: selectStage,
    selectVerifier: selectVerifier
  };

  /* auto-init on DOMContentLoaded */
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
