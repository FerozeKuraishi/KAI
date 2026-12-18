// standalone offline browser JavaScript tools/workbench/static/dashboard.js

(function() {
    'use strict';

    const esc = (str) => str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#039;');

    window.KaiDashboard = {
        init: function() {
            this.refreshBadge();
            this.refreshCustomCasesSafe();
        },

        refreshBadge: function() {
            fetch('/api/history?limit=1')
                .then(response => response.json())
                .then(data => {
                    document.getElementById('dash-count-badge').textContent = data.runs.length;
                });

            fetch('/api/metrics')
                .then(response => response.json())
                .then(data => {
                    document.getElementById('dash-count-badge').textContent = data.total_runs;
                });
        },

        refresh: function() {
            const engineFilter = document.getElementById('dash-engine-filter').value;
            const sourceFilter = document.getElementById('dash-source-filter').value;

            fetch(`/api/metrics?engine=${encodeURIComponent(engineFilter)}&source=${encodeURIComponent(sourceFilter)}`)
                .then(response => response.json())
                .then(metrics => {
                    document.getElementById('dash-count-badge').textContent = metrics.total_runs;

                    // Render KPIs
                    const kpis = `
                        <p>Total Runs: ${metrics.total_runs}</p>
                        <p>Proven/Checked/Violated: ${metrics.by_capability[engineFilter].proven}/${metrics.by_capability[engineFilter].checked_instance}/${metrics.by_capability[engineFilter].violated}</p>
                        <p>Witness Valid Rate: ${metrics.witness_valid_rate.toFixed(2)}%</p>
                        <p>Cache Hit Rate: ${metrics.cache_hit_rate.toFixed(2)}%</p>
                        <p>p50/p95 HTTP Latency: ${metrics.http_latency_ms.p50}ms/${metrics.http_latency_ms.p95}ms</p>
                        <p>p50/p95 Worker Latency: ${metrics.worker_latency_ms.p50}ms/${metrics.worker_latency_ms.p95}ms</p>
                    `;
                    document.getElementById('dash-kpis').innerHTML = kpis;

                    // Render Verdict Chart
                    const verdictChart = document.getElementById('dash-verdict-chart');
                    verdictChart.innerHTML = '';
                    for (const [verdict, count] of Object.entries(metrics.verdict_counts)) {
                        const bar = document.createElement('div');
                        bar.style.width = `${(count / metrics.total_runs) * 100}%`;
                        bar.style.backgroundColor = `var(--${verdict.toLowerCase()})`;
                        bar.textContent = `${verdict}: ${count}`;
                        verdictChart.appendChild(bar);
                    }

                    // Render Cap Chart
                    const capChart = document.getElementById('dash-cap-chart');
                    capChart.innerHTML = '';
                    for (const [cap, stats] of Object.entries(metrics.by_capability)) {
                        const capDiv = document.createElement('div');
                        capDiv.style.display = 'flex';
                        capDiv.style.alignItems = 'center';
                        capDiv.style.marginBottom = '10px';

                        const capName = document.createElement('span');
                        capName.textContent = cap;
                        capDiv.appendChild(capName);

                        const capBar = document.createElement('div');
                        capBar.style.width = '100px';
                        capBar.style.marginLeft = '10px';
                        capBar.style.display = 'flex';

                        const p50Bar = document.createElement('div');
                        p50Bar.style.width = `${(stats.http_p50_ms / metrics.http_latency_ms.p95) * 100}%`;
                        p50Bar.style.backgroundColor = 'var(--green)';
                        capBar.appendChild(p50Bar);

                        const p95Bar = document.createElement('div');
                        p95Bar.style.width = `${((stats.http_p95_ms - stats.http_p50_ms) / metrics.http_latency_ms.p95) * 100}%`;
                        p95Bar.style.backgroundColor = 'var(--amber)';
                        capBar.appendChild(p95Bar);

                        capDiv.appendChild(capBar);
                        capChart.appendChild(capDiv);
                    }

                    // Render Timeline Chart
                    const timelineChart = document.getElementById('dash-timeline-chart');
                    timelineChart.innerHTML = '';
                    for (const run of metrics.timeline) {
                        const bar = document.createElement('div');
                        bar.style.width = '10px';
                        bar.style.height = '20px';
                        bar.style.backgroundColor = `var(--${run.overall_status.toLowerCase()})`;
                        bar.title = `${run.label} - ${run.timestamp_utc}`;
                        timelineChart.appendChild(bar);
                    }

                    // Comparator Selectors
                    const diffA = document.getElementById('dash-diff-a');
                    const diffB = document.getElementById('dash-diff-b');
                    const diffOut = document.getElementById('dash-diff-out');

                    diffA.innerHTML = '';
                    diffB.innerHTML = '';
                    diffOut.innerHTML = '';

                    for (const run of metrics.timeline) {
                        const optionA = document.createElement('option');
                        optionA.value = run.run_id;
                        optionA.textContent = run.label;
                        diffA.appendChild(optionA);

                        const optionB = document.createElement('option');
                        optionB.value = run.run_id;
                        optionB.textContent = run.label;
                        diffB.appendChild(optionB);
                    }

                    diffA.onchange = () => this.renderDiff();
                    diffB.onchange = () => this.renderDiff();
                });

            fetch(`/api/history?limit=200&engine=${encodeURIComponent(engineFilter)}&status=&source=${encodeURIComponent(sourceFilter)}`)
                .then(response => response.json())
                .then(history => {
                    const tbody = document.getElementById('dash-history-tbody');
                    tbody.innerHTML = '';
                    history.runs.forEach(run => {
                        const row = document.createElement('tr');
                        const loadButton = document.createElement('button');
                        loadButton.textContent = 'Load Input';
                        loadButton.onclick = () => window.loadRunRequestIntoEditor(run);
                        row.innerHTML = `
                            <td>${esc(run.label)}</td>
                            <td>${esc(run.engine)}</td>
                            <td>${esc(run.overall_status)}</td>
                            <td>${esc(run.http_ms)}ms</td>
                            <td>${esc(run.worker_ms)}ms</td>
                        `;
                        row.appendChild(loadButton);
                        tbody.appendChild(row);
                    });
                });
        },

        clearHistory: function() {
            if (confirm('Are you sure you want to clear the history?')) {
                fetch('/api/history', { method: 'DELETE' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.cleared) {
                            this.refresh();
                        }
                    });
            }
        },

        exportData: function(fmt) {
            const engineFilter = document.getElementById('dash-engine-filter').value;
            const sourceFilter = document.getElementById('dash-source-filter').value;
            const url = `/api/history/export?format=${encodeURIComponent(fmt)}&engine=${encodeURIComponent(engineFilter)}&status=&source=${encodeURIComponent(sourceFilter)}`;
            window.location.href = url;
        },

        saveCurrentAsCustomCase: function() {
            const title = prompt('Enter a title for the custom case:');
            if (title) {
                const notes = prompt('Enter optional notes:', '');
                const request = window.buildRequestFromForm();
                const caseData = {
                    title,
                    notes,
                    request,
                    case_id: null,
                    capability: 'default', // TODO: Determine capability dynamically
                    created_at: new Date().toISOString(),
                    updated_at: new Date().toISOString(),
                    domain: window.currentDomain
                };

                fetch('/api/custom-cases', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(caseData)
                })
                .then(response => response.json())
                .then(data => {
                    if (data.case) {
                        window.refreshCustomCases?.();
                        alert('Custom case saved successfully!');
                    }
                });
            }
        },

        deleteCustomCase: function(caseId) {
            if (confirm('Are you sure you want to delete this custom case?')) {
                fetch(`/api/custom-cases/${caseId}`, { method: 'DELETE' })
                    .then(response => response.json())
                    .then(data => {
                        if (data.deleted) {
                            window.refreshCustomCases?.();
                        }
                    });
            }
        },

        renderDiff: function() {
            const diffA = document.getElementById('dash-diff-a').value;
            const diffB = document.getElementById('dash-diff-b').value;
            const diffOut = document.getElementById('dash-diff-out');

            if (diffA && diffB) {
                fetch(`/api/history?run_id=${encodeURIComponent(diffA)}`)
                    .then(response => response.json())
                    .then(runA => {
                        fetch(`/api/history?run_id=${encodeURIComponent(diffB)}`)
                            .then(response => response.json())
                            .then(runB => {
                                const verdictChange = runA.overall_status !== runB.overall_status;
                                const deltaHttpMs = runB.http_ms - runA.http_ms;
                                const deltaWorkerMs = runB.worker_ms - runA.worker_ms;
                                const artifactHashEqual = runA.artifact_hash === runB.artifact_hash;
                                const specHashEqual = runA.spec_hash === runB.spec_hash;
                                const diagnosisReasons = runA.diagnosis_reasons || [];

                                diffOut.innerHTML = `
                                    <p>Verdict Change: ${verdictChange ? 'Yes' : 'No'}</p>
                                    <p>Delta HTTP Latency: ${deltaHttpMs}ms</p>
                                    <p>Delta Worker Latency: ${deltaWorkerMs}ms</p>
                                    <p>Artifact Hash Equal: ${artifactHashEqual ? 'Yes' : 'No'}</p>
                                    <p>Spec Hash Equal: ${specHashEqual ? 'Yes' : 'No'}</p>
                                    <p>Diagnosis Reasons: ${diagnosisReasons.join(', ')}</p>
                                `;
                            });
                    });
            } else {
                diffOut.innerHTML = '';
            }
        }
    };

    window.KaiDashboard.init();
})();
