/*
 * Optional browser check. With Playwright and Chromium installed, start the workbench
 * and run node tests/workbench_browser.cjs (BASE_URL defaults to http://127.0.0.1:8080).
 * Only the UI and built-in cases come from the server. No solver or history access.
 */
const assert = require("node:assert/strict");
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = new URL(process.env.BASE_URL || "http://127.0.0.1:8080");
const bad = require("../evidence/demo/verifier-14e4b838/dev_oj_02_auth_bad.report.json");
const good = require("../evidence/demo/verifier-14e4b838/dev_oj_01_auth_ok.report.json");
const sample = require("../evaluation/cases/dev_oj_02_auth_bad.json");
const fixed = require("../evaluation/cases/dev_oj_01_auth_ok.json");

async function check(browser) {
  const context = await browser.newContext({ serviceWorkers: "block", hasTouch: true });
  const errors = [];
  const submissions = [];
  const mock = {
    "/api/status": { online: true, verifier_url: "fixture", ping_ms: 1, capabilities: [] },
    "/api/custom-cases": { cases: [], total: 0 },
    "/api/history": { runs: [], total: 0 },
    "/api/metrics": { total_runs: 0 },
  };
  await context.route("**/*", route => {
    const req = route.request();
    const { origin, pathname } = new URL(req.url());
    if (origin === base.origin && req.method() === "GET") {
      if (pathname === "/" || pathname.startsWith("/static/") || pathname === "/api/cases") {
        return route.continue();
      }
      if (mock[pathname]) return route.fulfill({ json: mock[pathname] });
    }
    if (pathname === "/api/verify" && req.method() === "POST") {
      const body = req.postDataJSON();
      submissions.push(body);
      const report = body.artifact.files[0].content === fixed.artifact.files[0].content ? good : bad;
      return route.fulfill({ json: { http_status: 200, roundtrip_ms: 10, cache: "MISS", report } });
    }
    return route.abort();
  });
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  page.on("pageerror", err => errors.push(err.message));
  await page.goto(base.href);
  const artifact = page.locator("#art-editor");
  const output = page.locator("#output-body");
  const tip = page.locator("[role=tooltip]:visible");
  await page.locator("#swap-btn").waitFor();
  assert.equal(await artifact.inputValue(), sample.artifact.files[0].content);

  // Merely opening a case must preserve its request, including file contents.
  const cases = await page.evaluate(async () => (await (await fetch("/api/cases")).json()).cases);
  for (const c of cases) {
    await page.locator("#all-cases-select").selectOption(c.case_id);
    assert.deepEqual(await page.evaluate(() => buildRequestFromForm()), c.request, c.case_id);
  }
  await page.locator("#all-cases-select").selectOption("dev_oj_02_auth_bad");

  for (const id of ["#input-help", "#output-help"]) {
    const help = page.locator(id);
    await help.hover();
    await tip.waitFor();
    assert.ok((await tip.innerText()).trim());
    await page.keyboard.press("Escape");
    await tip.waitFor({ state: "hidden" });
    await page.mouse.move(0, 0);
    await help.focus();
    await tip.waitFor();
    await page.keyboard.press("Escape");
    await tip.waitFor({ state: "hidden" });
  }
  assert.equal(submissions.length, 0, "Opening the workbench should not run any examples");

  await page.locator("#verify-btn").click();
  await output.filter({ hasText: bad.results[0].reason }).waitFor();
  assert.deepEqual(submissions, [sample]);
  const result = await output.innerText();
  assert.match(result, /VIOLATED/);
  for (const [key, value] of Object.entries(bad.results[0].counterexamples[0].input)) {
    assert.match(result, new RegExp(`\\b${key}\\b[\\s:=]*${value}\\b`));
  }
  await page.locator("#swap-btn").click();
  assert.equal(await artifact.inputValue(), fixed.artifact.files[0].content);
  assert.ok(!(await output.innerText()).includes(bad.results[0].reason));
  await page.keyboard.press("Control+Enter");
  await output.filter({ hasText: good.results[0].reason }).waitFor();
  assert.match(await output.innerText(), /PROVEN/);
  assert.deepEqual(submissions, [sample, fixed]);

  const edited = (await artifact.inputValue()) + "// revised";
  await artifact.fill(edited);
  assert.ok(!(await output.innerText()).includes(good.results[0].reason), "Old proof still displayed");
  await page.locator("label[for=raw-mode-toggle]").click();
  const raw = page.locator("#raw-request-editor");
  const body = JSON.parse(await raw.inputValue());
  assert.equal(body.artifact.files[0].content, edited);
  body.artifact.files[0].content += " again";
  await raw.fill(JSON.stringify(body));
  await page.locator("#guided-mode-btn").click();
  assert.equal(await artifact.inputValue(), edited + " again");
  await page.locator("label[for=raw-mode-toggle]").click();
  await raw.fill("{");
  await page.locator("#guided-mode-btn").click();
  assert.ok(await page.locator("#raw-error").isVisible());
  assert.equal(await raw.inputValue(), "{");
  await raw.fill(JSON.stringify(body));
  await page.locator("#guided-mode-btn").click();

  // Resolve a response after the input has changed. Its report is now obsolete.
  let release;
  const deferred = new Promise(resolve => { release = resolve; });
  await page.route("**/api/verify?**", async route => {
    await deferred;
    await route.fulfill({ json: { http_status: 200, roundtrip_ms: 10, cache: "MISS", report: bad } });
  });
  const started = page.waitForRequest(r => r.url().includes("/api/verify?"));
  await page.locator("#verify-btn").click();
  await started;
  await artifact.fill(edited + " during verification");
  const delivered = page.waitForResponse(r => r.url().includes("/api/verify?"));
  release();
  await (await delivered).finished();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.ok(!(await output.innerText()).includes(bad.results[0].reason));

  for (const mode of ["batch", "caps", "dashboard", "live"]) {
    await page.locator("#nav-" + mode).click();
    await page.locator("#mode-" + mode).waitFor();
  }
  await page.setViewportSize({ width: 375, height: 812 });
  for (const id of ["#input-help", "#output-help"]) {
    await page.locator(id).tap();
    await tip.waitFor();
    const box = await tip.boundingBox();
    assert.ok(box.x >= 0 && box.x + box.width <= 375, "Help is clipped at phone width");
    await page.keyboard.press("Escape");
    await tip.waitFor({ state: "hidden" });
  }
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 375);
  assert.equal(submissions.length, 2);

  // Ticket 1: inline validation and structured HTTP 422 mapping (server stays authoritative).
  await page.setViewportSize({ width: 1280, height: 800 });
  // From here on, switching cases discards the previous step's edits on purpose.
  page.on("dialog", dialog => dialog.accept());
  let mockEnvelope = null;
  await page.route("**/api/verify?**", route => route.fulfill({ json: mockEnvelope }));

  // 1) Missing entry point -> 422 focuses #entrypoint-input and preserves edits.
  await page.locator("#all-cases-select").selectOption("dev_oj_02_auth_bad");
  await page.locator("#entrypoint-input").fill("");
  assert.equal(await page.locator("#entrypoint-input").getAttribute("aria-invalid"), "true");
  mockEnvelope = {
    http_status: 422, roundtrip_ms: 4, cache: "NONE",
    report: { error: "validation_error", detail: [{ loc: ["artifact", "entrypoint"], msg: "String should have at least 1 character" }] }
  };
  await page.locator("#verify-btn").click();
  await page.locator("#validation-summary").waitFor();
  assert.match(await page.locator("#entrypoint-error").innerText(), /entry point/i);
  assert.equal(await page.evaluate(() => document.activeElement?.id), "entrypoint-input");
  assert.equal(await page.locator("#entrypoint-input").inputValue(), "");

  // 2) Malformed nested JSON in spec.json -> 422 focuses #spec-editor and preserves malformed text.
  await page.locator("#all-cases-select").selectOption("dev_sql_02_or_public_bypass");
  await page.locator("#spec-editor").fill("{broken-json");
  mockEnvelope = {
    http_status: 422, roundtrip_ms: 4, cache: "NONE",
    report: { error: "adapter_validation_error", detail: "Failed to parse specification JSON" }
  };
  await page.locator("#verify-btn").click();
  await page.locator("#validation-summary").waitFor();
  assert.match(await page.locator("#spec-error").innerText(), /Malformed JSON/i);
  assert.equal(await page.evaluate(() => document.activeElement?.id), "spec-editor");
  assert.equal(await page.locator("#spec-editor").inputValue(), "{broken-json");

  // 3) Duplicate obligation IDs -> actionable summary link jumps to raw JSON mode cleanly.
  await page.locator("#all-cases-select").selectOption("dev_oj_02_auth_bad");
  mockEnvelope = {
    http_status: 422, roundtrip_ms: 4, cache: "NONE",
    report: { error: "validation_error", detail: [{ loc: ["obligations"], msg: "Duplicate obligation id 'ob_1'" }] }
  };
  await page.locator("#verify-btn").click();
  await page.locator("#validation-summary").waitFor();
  assert.match(await page.locator("#validation-summary").innerText(), /Duplicate obligation IDs/i);
  await page.locator("#validation-summary .validation-link").first().click();
  assert.equal(await page.evaluate(() => document.activeElement?.id), "raw-request-editor");

  // 4) Invalid file path -> actionable file path message visible in summary & Output.
  mockEnvelope = {
    http_status: 422, roundtrip_ms: 4, cache: "NONE",
    report: { error: "validation_error", detail: [{ loc: ["artifact", "files", 0, "path"], msg: "Path traversal not allowed" }] }
  };
  await page.locator("#verify-btn").click();
  await page.locator("#validation-summary").filter({ hasText: /Invalid file path/i }).waitFor();

  // 5) 502 verifier unreachable still reports Verifier offline and keeps validation summary hidden.
  mockEnvelope = { http_status: 502, roundtrip_ms: 2, cache: "NONE", report: { error: "verifier_unreachable", detail: "Connection refused" } };
  await page.locator("#verify-btn").click();
  await output.filter({ hasText: "Verifier offline" }).waitFor();
  assert.equal(await page.locator("#validation-summary").isVisible(), false);

  // 6) Several checks per request. Java checks each target a JML clause.
  await page.locator("#all-cases-select").selectOption("dev_oj_02_auth_bad");
  await page.locator("#guided-mode-btn").click();
  assert.equal(await page.locator("#ob-count").innerText(), "1 check");
  assert.match(await page.locator("#ob-fill").innerText(), /\(1\)/);
  await page.locator("#ob-add").click();
  let req = await page.evaluate(() => buildRequestFromForm());
  assert.deepEqual(req.obligations[1], {
    id: "OB-2", description: "assignable \\nothing;",
    locator: { clause_kind: "assignable", file: "Authorization.jml", line: 4 }
  });
  assert.equal(await page.locator("#ob-fill").isDisabled(), true);
  await page.locator("#ob-id-1").fill("OB-1");
  assert.match(await page.locator("#ob-note-1").innerText(), /already used/);
  assert.equal(await page.locator("#ob-id-1").getAttribute("aria-invalid"), "true");
  await page.locator("#ob-id-1").fill("OB-2");
  assert.equal(await page.locator("#ob-note-1").isVisible(), false);
  // A 422 on one obligation points at that row, not at raw JSON.
  mockEnvelope = {
    http_status: 422, roundtrip_ms: 4, cache: "NONE",
    report: { error: "validation_error", detail: [{ loc: ["obligations", 1, "id"], msg: "String should have at least 1 character" }] }
  };
  const sent = page.waitForRequest(r => r.url().includes("/api/verify?"));
  await page.locator("#verify-btn").click();
  assert.equal((await sent).postDataJSON().obligations.length, 2);
  await page.locator("#validation-summary").filter({ hasText: /Check 2 ID/ }).waitFor();
  await page.locator("#validation-summary .validation-link").first().click();
  assert.equal(await page.evaluate(() => document.activeElement?.id), "ob-id-1");
  // Moving a check to another clause rewrites its locator.
  await page.locator("#ob-loc-1").selectOption({ label: "Authorization.jml:3 · ensures \\result == (amount <= limit - reserved);" });
  req = await page.evaluate(() => buildRequestFromForm());
  assert.equal(req.obligations[1].locator.line, 3);
  await page.locator("[aria-label='Remove check 2']").click();
  req = await page.evaluate(() => buildRequestFromForm());
  assert.equal(req.obligations.length, 1);
  assert.equal(await page.locator("[aria-label='Remove check 1']").isDisabled(), true);

  // Z3: a new check ID must name an assertion in spec.json.
  await page.locator("#all-cases-select").selectOption("dev_z3_02_auth_bad");
  await page.locator("#ob-add").click();
  assert.match(await page.locator("#ob-note-1").innerText(), /no assertion named OB-2.*UNSUPPORTED/);

  // Whole-input engines give every check the same verdict, so adding is disabled.
  await page.locator("#all-cases-select").selectOption("dev_sql_02_or_public_bypass");
  assert.equal(await page.locator("#ob-add").isDisabled(), true);
  assert.match(await page.locator("#ob-hint").innerText(), /same verdict/);

  // Architecture guide: choosing something by keyboard redraws the page but keeps focus on it.
  await page.locator("#nav-arch").click();
  const press = async (selector, key) => {
    await page.locator(selector).focus();
    await page.keyboard.press(key);
    assert.equal(await page.evaluate(s => document.activeElement.matches(s), selector), true, `focus lost on ${selector}`);
  };
  await press(".arch-node[data-node-id=sandbox]", "Enter");
  assert.match(await page.locator(".arch-inspector").innerText(), /Sandbox/);
  await page.locator(".arch-cta").focus();
  await page.keyboard.press("Enter");
  assert.equal(await page.evaluate(() => document.activeElement.matches(".arch-tab[data-tab=verifiers]")), true);
  await press("[data-verifier-idx='4']", "Enter");
  await press("[data-subtab-idx='3']", "Space");
  await press("[data-trio-key=buggy]", "Enter");
  assert.match(await page.locator(".arch-trio-card").innerText(), /VIOLATED/);
  // Every listed mistake shows what KAI returns.
  await page.locator("[data-subtab-idx='1']").click();
  assert.match(await page.locator(".arch-panel").innerText(), /rules\.json is not valid JSON\.\s+HTTP 422/);

  assert.deepEqual(errors, []);
}

(async () => {
  const browser = await chromium.launch();
  try {
    await check(browser);
    console.log("Workbench browser checks passed");
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
