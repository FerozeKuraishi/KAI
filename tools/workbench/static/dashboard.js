/**
 * Offline Measurement Dashboard & Custom Case Library controller for KAI Workbench.
 * Talks exclusively to tools/workbench/server.py endpoints; zero external CDN dependencies.
 */
(function () {
  "use strict";

  const VERDICT_COLORS = {
    PROVEN: "var(--green)",
    CHECKED_INSTANCE: "var(--blue)",
    VIOLATED: "var(--red)",
    POTENTIAL_VIOLATION: "var(--amber)",
    BOUNDED_VERIFIED: "var(--blue)",
    INCONCLUSIVE: "var(--amber)",
    UNSUPPORTED: "var(--muted)",
    ERROR: "var(--red)",
    REJECTED: "var(--muted)",
  };

  let lastRuns = [];

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtMs(v) {
    if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
    const n = Number(v);
    return n >= 1000 ? `${(n / 1000).toFixed(2)} s` : `${Math.round(n)} ms`;
  }

  function fmtPct(rate) {
    if (rate === null || rate === undefined || Number.isNaN(Number(rate))) return "—";
    return `${(Number(rate) * 100).toFixed(1)}%`;
  }

  function getFilters() {
    const engEl = document.getElementById("dash-engine-filter");
    const srcEl = document.getElementById("dash-source-filter");
    return {
      engine: engEl ? engEl.value : "",
      source: srcEl ? srcEl.value : "",
    };
  }

  function setStatusMessage(msg, isError) {
    const el = document.getElementById("dash-toast");
    if (!el) return;
    el.textContent = msg;
    el.style.color = isError ? "var(--red)" : "var(--green)";
    el.classList.remove("hidden");
    clearTimeout(setStatusMessage._timer);
    setStatusMessage._timer = setTimeout(() => el.classList.add("hidden"), 4000);
  }

  function renderKpis(metrics) {
    const kpiEl = document.getElementById("dash-kpis");
    if (!kpiEl) return;
    const vc = metrics.verdict_counts || {};
    const hLat = metrics.http_latency_ms || {};
    const wLat = metrics.worker_latency_ms || {};
    const witnessStr = metrics.violated_count
      ? `${metrics.witnesses_validated}/${metrics.violated_count} (${fmtPct(metrics.witness_valid_rate)})`
      : "No violations yet";

    kpiEl.innerHTML = `
      <div class="step-box">
        <div class="field-lbl">Strict Proof Gate Passed</div>
        <div style="font-size:20px;font-weight:700;font-family:var(--mono);">${esc(metrics.gate_pass_count || 0)} / ${esc(metrics.total_runs)}</div>
        <div style="font-size:11.5px;color:var(--muted);margin-top:3px;">
          Violated ${esc((vc.VIOLATED || 0) + (vc.POTENTIAL_VIOLATION || 0))} · Not proven ${esc((vc.CHECKED_INSTANCE || 0) + (vc.BOUNDED_VERIFIED || 0) + (vc.INCONCLUSIVE || 0) + (vc.UNSUPPORTED || 0) + (vc.ERROR || 0))} · Rejected ${esc(vc.REJECTED || 0)}
        </div>
      </div>
      <div class="step-box">
        <div class="field-lbl">HTTP Latency (p50 / p95)</div>
        <div style="font-size:20px;font-weight:700;font-family:var(--mono);">${esc(fmtMs(hLat.p50))} / ${esc(fmtMs(hLat.p95))}</div>
        <div style="font-size:11.5px;color:var(--muted);margin-top:3px;">
          Max: ${esc(fmtMs(hLat.max))} · Mean: ${esc(fmtMs(hLat.mean))}
        </div>
      </div>
      <div class="step-box">
        <div class="field-lbl">Worker Solver Latency (p50 / p95)</div>
        <div style="font-size:20px;font-weight:700;font-family:var(--mono);">${esc(fmtMs(wLat.p50))} / ${esc(fmtMs(wLat.p95))}</div>
        <div style="font-size:11.5px;color:var(--muted);margin-top:3px;">
          Cache hits: ${esc(metrics.cache_hits || 0)} (${esc(fmtPct(metrics.cache_hit_rate))})
        </div>
      </div>
      <div class="step-box">
        <div class="field-lbl">Independent Witness Audit</div>
        <div style="font-size:18px;font-weight:700;font-family:var(--mono);">${esc(witnessStr)}</div>
        <div style="font-size:11.5px;color:var(--muted);margin-top:3px;">
          Inconclusive: ${esc(vc.INCONCLUSIVE || 0)} · Unsupported: ${esc(vc.UNSUPPORTED || 0)}
        </div>
      </div>
    `;
  }

  function renderVerdictChart(metrics) {
    const el = document.getElementById("dash-verdict-chart");
    if (!el) return;
    const total = metrics.total_runs || 0;
    if (!total) {
      el.innerHTML = `<div style="color:var(--muted);font-size:12px;">Run any verification to populate verdict breakdown.</div>`;
      return;
    }
    const entries = Object.entries(metrics.verdict_counts || {}).filter(([, c]) => c > 0);
    el.innerHTML = entries
      .map(([verdict, count]) => {
        const pct = ((count / total) * 100).toFixed(1);
        const color = VERDICT_COLORS[verdict] || "var(--muted)";
        return `
          <div style="margin-bottom:8px;">
            <div style="display:flex;justify-content:space-between;font-size:12px;font-family:var(--mono);margin-bottom:3px;">
              <span>${esc(verdict)}</span>
              <span>${esc(count)} (${pct}%)</span>
            </div>
            <div style="height:9px;background:var(--bg);border:1px solid var(--border);border-radius:999px;overflow:hidden;">
              <div style="height:100%;width:${pct}%;background:${color};"></div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderCapChart(metrics) {
    const el = document.getElementById("dash-cap-chart");
    if (!el) return;
    const entries = Object.entries(metrics.by_capability || {});
    if (!entries.length) {
      el.innerHTML = `<div style="color:var(--muted);font-size:12px;">No per-capability measurements recorded yet.</div>`;
      return;
    }
    const maxP95 = Math.max(1, ...entries.map(([, s]) => Number(s.http_p95_ms || s.http_p50_ms || 1)));
    el.innerHTML = `
      <table class="batch-table" style="font-size:12px;">
        <thead>
          <tr>
            <th>Engine</th>
            <th>Runs</th>
            <th title="Proven / Violated (incl. potential) / Not proven (checked instance, bounded, inconclusive, unsupported, error) / Rejected before running">Proven / Violated / Not proven / Rejected</th>
            <th>p50 / p95 HTTP</th>
            <th style="width:120px;">Latency Bar</th>
          </tr>
        </thead>
        <tbody>
          ${entries
            .map(([eng, s]) => {
              const p95 = Number(s.http_p95_ms || 0);
              const wPct = Math.max(4, Math.round((p95 / maxP95) * 100));
              return `
                <tr>
                  <td style="font-family:var(--mono);font-weight:600;">${esc(eng)}</td>
                  <td style="font-family:var(--mono);">${esc(s.count)}</td>
                  <td style="font-family:var(--mono);">${esc(s.proven)} / ${esc(s.violations)} / ${esc(s.not_proven)} / ${esc(s.rejected)}</td>
                  <td style="font-family:var(--mono);">${esc(fmtMs(s.http_p50_ms))} / ${esc(fmtMs(s.http_p95_ms))}</td>
                  <td>
                    <div style="height:8px;background:var(--bg);border:1px solid var(--border);border-radius:999px;overflow:hidden;">
                      <div style="height:100%;width:${wPct}%;background:var(--primary);"></div>
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("")}
        </tbody>
      </table>
    `;
  }

  function renderTimelineChart(metrics) {
    const el = document.getElementById("dash-timeline-chart");
    if (!el) return;
    const tl = metrics.timeline || [];
    if (!tl.length) {
      el.innerHTML = `<div style="color:var(--muted);font-size:12px;">No timeline points yet.</div>`;
      return;
    }
    const W = Math.max(320, tl.length * 18 + 20);
    const H = 110;
    const maxMs = Math.max(10, ...tl.map((r) => Number(r.http_ms || 1)));
    const barW = Math.max(8, Math.floor((W - 20) / tl.length) - 4);

    const bars = tl
      .map((r, i) => {
        const ms = Number(r.http_ms || 0);
        const h = Math.max(6, Math.round((ms / maxMs) * (H - 22)));
        const x = 10 + i * (barW + 4);
        const y = H - 12 - h;
        const fill = VERDICT_COLORS[r.overall_status] || "var(--muted)";
        const tip = `${r.label || r.engine} | ${r.overall_status} | HTTP ${fmtMs(ms)} | Worker ${fmtMs(r.worker_ms)} | ${r.timestamp_utc}`;
        return `<rect x="${x}" y="${y}" width="${barW}" height="${h}" rx="3" fill="${fill}"><title>${esc(tip)}</title></rect>`;
      })
      .join("");

    el.innerHTML = `
      <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:110px;display:block;overflow:visible;">
        <line x1="8" y1="${H - 12}" x2="${W - 8}" y2="${H - 12}" stroke="var(--border)" stroke-width="1" />
        ${bars}
      </svg>
    `;
  }

  function populateDiffSelectors(runs) {
    const selA = document.getElementById("dash-diff-a");
    const selB = document.getElementById("dash-diff-b");
    if (!selA || !selB) return;

    const prevA = selA.value;
    const prevB = selB.value;
    if (!runs.length) {
      selA.innerHTML = `<option value="">No runs recorded</option>`;
      selB.innerHTML = `<option value="">No runs recorded</option>`;
      renderDiff();
      return;
    }
    const opts = runs
      .map((r, idx) => `<option value="${esc(r.run_id)}">#${runs.length - idx} · ${esc(r.overall_status)} · ${esc(r.label)} (${esc(fmtMs(r.http_ms))})</option>`)
      .join("");
    selA.innerHTML = opts;
    selB.innerHTML = opts;

    if (prevA && runs.some((r) => r.run_id === prevA)) {
      selA.value = prevA;
    } else if (runs.length >= 2) {
      selA.value = runs[1].run_id;
    }
    if (prevB && runs.some((r) => r.run_id === prevB)) {
      selB.value = prevB;
    } else {
      selB.value = runs[0].run_id;
    }
    selA.onchange = renderDiff;
    selB.onchange = renderDiff;
    renderDiff();
  }

  function renderDiff() {
    const out = document.getElementById("dash-diff-out");
    const selA = document.getElementById("dash-diff-a");
    const selB = document.getElementById("dash-diff-b");
    if (!out || !selA || !selB) return;

    const a = lastRuns.find((r) => r.run_id === selA.value);
    const b = lastRuns.find((r) => r.run_id === selB.value);
    if (!a || !b) {
      out.innerHTML = `<div style="color:var(--muted);font-size:12px;">Run at least two verifications to compare Baseline (A) vs. Candidate (B).</div>`;
      return;
    }
    const dHttp = (Number(b.http_ms || 0) - Number(a.http_ms || 0)).toFixed(1);
    const dWork = (a.worker_ms != null && b.worker_ms != null)
      ? `${(Number(b.worker_ms) - Number(a.worker_ms)).toFixed(0)} ms`
      : "—";
    const sameArt = a.artifact_hash && a.artifact_hash === b.artifact_hash;
    const sameSpec = a.spec_hash && a.spec_hash === b.spec_hash;
    const changed = a.overall_status !== b.overall_status;

    out.innerHTML = `
      <div class="meta-pills" style="margin-top:0;margin-bottom:8px;">
        <span class="meta-pill">Verdict: ${esc(a.overall_status)} → ${esc(b.overall_status)} ${changed ? "(CHANGED)" : "(SAME)"}</span>
        <span class="meta-pill">Δ HTTP: ${Number(dHttp) >= 0 ? "+" : ""}${esc(dHttp)} ms</span>
        <span class="meta-pill">Δ Worker: ${esc(dWork)}</span>
        <span class="meta-pill">Artifact: ${sameArt ? "Unchanged" : "Modified"}</span>
        <span class="meta-pill">Spec: ${sameSpec ? "Unchanged" : "Modified"}</span>
      </div>
      <div class="field-grid" style="margin-bottom:0;">
        <div class="step-box" style="padding:8px 10px;">
          <div class="field-lbl">Run A (${esc(a.label)})</div>
          <div style="font-size:12px;">${esc(a.reason || a.overall_status)}</div>
        </div>
        <div class="step-box" style="padding:8px 10px;">
          <div class="field-lbl">Run B (${esc(b.label)})</div>
          <div style="font-size:12px;">${esc(b.reason || b.overall_status)}</div>
        </div>
      </div>
    `;
  }

  function renderHistoryTable(runs) {
    const tbody = document.getElementById("dash-history-tbody");
    if (!tbody) return;
    if (!runs.length) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--muted);padding:18px;">No runs recorded yet. Run verification in the workbench or start a batch in Test suite.</td></tr>`;
      return;
    }
    tbody.innerHTML = runs
      .map((r, idx) => {
        const hasReq = Boolean(r.request);
        return `
          <tr>
            <td style="font-family:var(--mono);font-size:11.5px;white-space:nowrap;">${esc((r.timestamp_utc || "").replace("T", " ").replace("+00:00", "Z"))}</td>
            <td>
              <div style="font-weight:600;">${esc(r.label)}</div>
              <div style="font-size:11.5px;color:var(--muted);">${esc((r.reason || "").slice(0, 110))}</div>
            </td>
            <td style="font-family:var(--mono);font-size:12px;">${esc(r.engine)}</td>
            <td><span class="badge ${esc(r.overall_status)}">${esc(r.overall_status)}</span></td>
            <td style="font-family:var(--mono);font-size:11.5px;">${esc(r.cache || "—")}</td>
            <td style="font-family:var(--mono);font-size:12px;white-space:nowrap;">${esc(fmtMs(r.worker_ms))} / ${esc(fmtMs(r.http_ms))}</td>
            <td style="white-space:nowrap;">
              ${hasReq ? `<button class="btn" style="font-size:11.5px;padding:4px 8px;" onclick="window.KaiDashboard.loadRunByIndex(${idx})">Load Input →</button>` : `<span style="color:var(--muted);font-size:11.5px;">—</span>`}
            </td>
          </tr>
        `;
      })
      .join("");
  }

  window.KaiDashboard = {
    init: async function () {
      await Promise.all([this.refreshBadge(), this.refreshCustomCasesSafe()]);
    },

    refreshCustomCasesSafe: async function () {
      if (typeof window.refreshCustomCases === "function") {
        await window.refreshCustomCases();
      }
    },

    refreshBadge: async function () {
      try {
        const resp = await fetch("/api/metrics");
        const m = await resp.json();
        const badge = document.getElementById("dash-count-badge");
        if (badge) badge.textContent = String(m.total_runs ?? 0);
      } catch (_) {}
    },

    refresh: async function () {
      const { engine, source } = getFilters();
      const qs = `engine=${encodeURIComponent(engine)}&source=${encodeURIComponent(source)}`;
      try {
        const [mResp, hResp] = await Promise.all([
          fetch(`/api/metrics?${qs}`),
          fetch(`/api/history?limit=200&${qs}`),
        ]);
        const metrics = await mResp.json();
        const history = await hResp.json();
        lastRuns = history.runs || [];

        const badge = document.getElementById("dash-count-badge");
        if (badge && !engine && !source) {
          badge.textContent = String(metrics.total_runs ?? lastRuns.length);
        } else {
          this.refreshBadge();
        }
        renderKpis(metrics);
        renderVerdictChart(metrics);
        renderCapChart(metrics);
        renderTimelineChart(metrics);
        populateDiffSelectors(lastRuns);
        renderHistoryTable(lastRuns);
      } catch (err) {
        setStatusMessage(`Failed to refresh metrics: ${err.message}`, true);
      }
    },

    loadRunByIndex: function (idx) {
      const run = lastRuns[idx];
      if (run && typeof window.loadRunRequestIntoEditor === "function") {
        window.loadRunRequestIntoEditor(run);
      }
    },

    clearHistory: async function () {
      if (!confirm("Clear all recorded verification runs from disk?")) return;
      const resp = await fetch("/api/history", { method: "DELETE" });
      const data = await resp.json();
      setStatusMessage(`Cleared ${data.cleared ?? 0} recorded runs.`, false);
      await this.refresh();
    },

    exportData: function (fmt) {
      const { engine, source } = getFilters();
      window.location.href = `/api/history/export?format=${encodeURIComponent(fmt)}&engine=${encodeURIComponent(engine)}&source=${encodeURIComponent(source)}`;
    },

    saveCurrentAsCustomCase: function () {
      let request;
      try {
        request = window.buildRequestFromForm();
      } catch (err) {
        document.getElementById("raw-error").textContent = err.message;
        document.getElementById("raw-request-editor").focus();
        return;
      }

      const dialog = document.getElementById("save-dialog");
      const form = document.getElementById("case-form");
      const title = document.getElementById("case-name");
      const notes = document.getElementById("case-notes");
      const error = document.getElementById("save-error");
      title.value = document.getElementById("input-subtitle").textContent;
      notes.value = error.textContent = "";
      dialog.showModal();
      title.select();
      form.onsubmit = async event => {
        event.preventDefault();
        const submit = form.querySelector("[type=submit]");
        submit.disabled = true;
        try {
          const resp = await fetch("/api/custom-cases", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title: title.value.trim(), notes: notes.value.trim(),
              capability: window.currentDomain || request.options?.engine || "custom",
              request,
            }),
          });
          const data = await resp.json();
          if (!resp.ok) throw Error(data.detail || resp.status);
          await this.refreshCustomCasesSafe();
          if (dialog.open) {
            dialog.close();
            window.onCaseSaved(data.case);
          }
          setStatusMessage(`Saved ${data.case.title}`, false);
        } catch (err) {
          error.textContent = `Could not save the case. ${err.message}`;
        } finally {
          submit.disabled = false;
        }
      };
    },

    deleteCustomCase: async function (caseId) {
      if (!confirm(`Delete custom test case '${caseId}'?`)) return;
      const resp = await fetch(`/api/custom-cases/${encodeURIComponent(caseId)}`, { method: "DELETE" });
      if (resp.ok) {
        await this.refreshCustomCasesSafe();
        setStatusMessage(`Deleted custom case ${caseId}.`, false);
      }
    },

    renderDiff,
  };
})();
