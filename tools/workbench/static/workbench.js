"use strict";

const $ = id => document.getElementById(id);
const DOMAINS = [
  {
    cap: "openjml", label: "Java method", engine: "OpenJML 21 + Z3", first: "dev_oj_02_auth_bad",
    artHint: "Paste the Java class containing the method you want to check.",
    artHelp: "Use a deterministic Java 21 method. Keep its signature in sync with the JML declaration below.",
    specHint: "Use requires for valid inputs and ensures for the expected result.",
    specHelp: "The JML contract defines correct behavior. For the credit example, the result must account for reserved credit. Check the clause location in JSON after editing.",
    entry: "Use Class.method, such as Authorization.approve. Include argument types for an overloaded method.",
    task: "Compare the Java method with its JML contract."
  },
  {
    cap: "sql", label: "SQL query", engine: "SQLGlot + Z3", first: "dev_sql_02_or_public_bypass",
    artHint: "Enter a single-table SELECT with a named tenant parameter.",
    artHelp: "KAI checks whether the query could select another tenant’s row. Try a filter like WHERE tenant_id = :t. Joins and subqueries are outside this check.",
    specHint: "Match the table, column and parameter names to your query.",
    specHelp: "Declare columns and parameters with matching types. This model assumes non-null columns. Editing a name above the JSON does not rename keys in those maps.",
    entry: "Use a name for this query, such as orders.select.",
    task: "Check whether every selected row belongs to the caller’s tenant."
  },
  {
    cap: "orm_capture", label: "ORM capture", engine: "SQL + identity binding", first: "ho_orm_02_cross_org_binding_defect",
    artHint: "Provide the emitted SQL, bindings and authenticated tenant.",
    artHelp: "Use the SQL and values captured on one path through the application. Other ORM branches are outside this check.",
    specHint: "Identify the tenant column and required tenant parameter.",
    specHelp: "Declare required_tenant_parameter with the same name used in bound_parameters. Supply the table schema and parameter types.",
    entry: "Name the captured repository method or query path.",
    task: "Check the captured query and its link to the caller’s tenant."
  },
  {
    cap: "configuration", label: "Configuration", engine: "YAML / JSON Schema", first: "ho_cfg_02_prod_tls_off_defect",
    artHint: "Paste one resolved YAML or JSON document.",
    artHelp: "Resolve placeholders first. Avoid duplicate keys, YAML aliases and merge keys. Use JSON mode to change the file extension.",
    specHint: "Describe valid values with a schema or cross-field rules.",
    specHelp: "For example, use an implies_eq rule to require TLS when the environment is prod. KAI checks just the supplied document.",
    entry: "Use the configuration filename, such as service.yaml.",
    task: "Check this configuration against the supplied rules."
  },
  {
    cap: "terraform", label: "Terraform", engine: "Terraform plan check", first: "ho_tf_01_ipv6_public_db_ingress_defect",
    artHint: "Paste a resolved plan in JSON with resource_changes.",
    artHelp: "KAI reads after and after_unknown in the plan. Unknown access settings can prevent a decision. Source HCL alone is insufficient.",
    specHint: "List protected database ports and prohibited public networks.",
    specHelp: "Include IPv4 and IPv6 ranges as needed. For example, ::/0 allows all IPv6 addresses.",
    entry: "Use the plan filename, such as plan.json.",
    task: "Check this plan for public access to protected databases."
  },
  {
    cap: "rego", label: "Rego policy", engine: "OPA 1.0", first: "ho_rego_02_viewer_delete_escalation_defect",
    artHint: "Paste the candidate Rego policy to evaluate.",
    artHelp: "Use Rego v1 syntax. Match the package and decision rule to the decision path in spec.json.",
    specHint: "Set one input and compare against an approved policy or decision.",
    specHelp: "Edit input and data in spec.json. When an approved .rego file is present, select its filename to inspect the reference policy.",
    entry: "Use the decision path from the specification, such as data.authz.allow.",
    task: "Compare the candidate decision with the approved result for this input."
  },
  {
    cap: "z3_constraints", label: "Math & logic", engine: "Z3 typed expressions", first: "ho_z3_03_needle_pin_backdoor_defect",
    artHint: "Declare variables and expressions using the typed JSON model.",
    artHelp: "Use math_int for mathematical integers or int32 for machine values. Choose checked or wrap32 overflow semantics for int32.",
    specHint: "Define preconditions and a Boolean assertion for each check ID.",
    specHelp: "Match assertion keys to obligation IDs. Confirm that some inputs can satisfy the preconditions and any guard.",
    entry: "Give the model a name, such as expr.credit.",
    task: "Check the assertions over the declared variables and assumptions."
  }
];

const PAIRED_CASES = {
  "dev_oj_02_auth_bad": "dev_oj_01_auth_ok",
  "dev_oj_01_auth_ok": "dev_oj_02_auth_bad",
  "ho_oj_03_fee_overflow_defect": "ho_oj_04_fee_bounded_ok",
  "ho_oj_04_fee_bounded_ok": "ho_oj_03_fee_overflow_defect",
  "ho_oj_02_clamp_equal_bounds_defect": "ho_oj_01_clamp_ok",
  "ho_oj_01_clamp_ok": "ho_oj_02_clamp_equal_bounds_defect",
  "dev_sql_02_or_public_bypass": "dev_sql_01_tenant_ok",
  "dev_sql_01_tenant_ok": "dev_sql_02_or_public_bypass",
  "ho_sql_02_and_or_precedence_leak": "ho_sql_01_compound_status_ok",
  "ho_sql_01_compound_status_ok": "ho_sql_02_and_or_precedence_leak",
  "ho_orm_02_cross_org_binding_defect": "ho_orm_01_filtered_ledger_ok",
  "ho_orm_01_filtered_ledger_ok": "ho_orm_02_cross_org_binding_defect",
  "ho_cfg_02_prod_tls_off_defect": "dev_cfg_01_yaml12_ok",
  "dev_cfg_01_yaml12_ok": "ho_cfg_02_prod_tls_off_defect",
  "ho_tf_01_ipv6_public_db_ingress_defect": "dev_tf_01_private_db_ok",
  "dev_tf_01_private_db_ok": "ho_tf_01_ipv6_public_db_ingress_defect",
  "ho_rego_02_viewer_delete_escalation_defect": "ho_rego_01_same_tenant_admin_ok",
  "ho_rego_01_same_tenant_admin_ok": "ho_rego_02_viewer_delete_escalation_defect",
  "dev_z3_02_auth_bad": "dev_z3_01_auth_ok",
  "dev_z3_01_auth_ok": "dev_z3_02_auth_bad"
};

let ALL_CASES = [];
let CORPUS_CASES = [];
let CUSTOM_CASES = [];
let CASES_BY_ID = {};
let LIVE_RESULTS_BY_ID = {};
let CAPABILITIES = [];
let currentDomain = "openjml";
window.currentDomain = currentDomain;
window.CUSTOM_CASES = CUSTOM_CASES;
let currentCaseId = null;
let currentRequest = null;
let activeSpecFileIdx = 0;
let preserveExplicitLocator = false;
let VALIDATION_ISSUES = [];

function clearValidationErrors() {
  VALIDATION_ISSUES = [];
  const summary = $("validation-summary");
  if (summary) summary.classList.add("hidden");
  const list = $("validation-summary-list");
  if (list) list.replaceChildren();
  for (const errId of ["art-error", "spec-error", "entrypoint-error", "ob-desc-error"]) {
    const el = $(errId);
    if (el) {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }
  const rawErr = $("raw-error");
  if (rawErr) rawErr.textContent = "";
  for (const fieldId of ["art-editor", "spec-editor", "entrypoint-input", "raw-request-editor"]) {
    $(fieldId)?.removeAttribute("aria-invalid");
  }
  refreshObligationNotes();
}

function selectTextInField(field, needle) {
  if (!field || !needle || typeof field.value !== "string") return;
  const idx = field.value.indexOf(needle);
  if (idx >= 0 && typeof field.setSelectionRange === "function") {
    field.setSelectionRange(idx, idx + needle.length);
  }
}

function focusValidationIssue(issue) {
  if (!issue) return;
  const rawOn = $("raw-mode-toggle")?.checked;
  if (rawOn || issue.mode === "raw") {
    if (!rawOn) toggleRawMode(true);
    const rawEl = $("raw-request-editor");
    if (rawEl) {
      rawEl.scrollIntoView({ block: "nearest" });
      rawEl.focus();
      selectTextInField(rawEl, issue.searchText);
    }
    return;
  }
  if (typeof issue.specIndex === "number" &&
      issue.specIndex >= 0 &&
      issue.specIndex < (currentRequest?.specification?.files?.length || 0)) {
    switchSpecFile(issue.specIndex);
  }
  const field = $(issue.fieldId);
  if (field) {
    field.scrollIntoView({ block: "nearest" });
    field.focus();
  }
}

function setFieldIssue(fieldId, errorId, message) {
  const field = $(fieldId);
  const errEl = $(errorId);
  if (field) field.setAttribute("aria-invalid", "true");
  if (errEl) {
    errEl.textContent = message;
    if (errEl.classList.contains("field-error")) errEl.classList.remove("hidden");
  }
}

function clearFieldIssue(fieldId, errorId) {
  $(fieldId)?.removeAttribute("aria-invalid");
  const errEl = $(errorId);
  if (errEl) {
    errEl.textContent = "";
    if (errEl.classList.contains("field-error")) errEl.classList.add("hidden");
  }
}

function renderValidationErrors(issues, opts = {}) {
  clearValidationErrors();
  if (!Array.isArray(issues) || !issues.length) return;
  VALIDATION_ISSUES = issues;
  const rawOn = $("raw-mode-toggle")?.checked;
  const titleEl = $("validation-summary-title");
  if (titleEl) titleEl.textContent = opts.title || "Fix the highlighted fields";
  const list = $("validation-summary-list");
  if (list) {
    list.replaceChildren(...issues.map((issue, idx) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "validation-link";
      btn.dataset.idx = String(idx);
      btn.textContent = issue.message;
      btn.addEventListener("click", () => focusValidationIssue(VALIDATION_ISSUES[idx]));
      li.append(btn);
      return li;
    }));
  }
  for (const issue of issues) {
    const useRaw = rawOn || issue.mode === "raw";
    if (useRaw) {
      setFieldIssue("raw-request-editor", "raw-error", issues.map(i => i.message).join(" | "));
    } else if (issue.fieldId && issue.errorId) {
      setFieldIssue(issue.fieldId, issue.errorId, issue.message);
    }
  }
  $("validation-summary")?.classList.remove("hidden");
  if (opts.focusFirst) focusValidationIssue(issues[0]);
}

function findMalformedNestedJson(req) {
  if (!req || typeof req !== "object") return null;
  const artFiles = Array.isArray(req.artifact?.files) ? req.artifact.files : [];
  for (let i = 0; i < artFiles.length; i++) {
    const f = artFiles[i];
    if (typeof f?.path === "string" && f.path.toLowerCase().endsWith(".json") && typeof f?.content === "string") {
      try { JSON.parse(f.content); }
      catch (err) {
        return i === 0
          ? { fieldId: "art-editor", errorId: "art-error", mode: "guided", searchText: '"content"', path: f.path, detail: err.message }
          : { fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"files"', path: f.path, detail: err.message };
      }
    }
  }
  const specFiles = Array.isArray(req.specification?.files) ? req.specification.files : [];
  for (let i = 0; i < specFiles.length; i++) {
    const f = specFiles[i];
    if (typeof f?.path === "string" && f.path.toLowerCase().endsWith(".json") && typeof f?.content === "string") {
      try { JSON.parse(f.content); }
      catch (err) {
        return { fieldId: "spec-editor", errorId: "spec-error", mode: "guided", specIndex: i, searchText: '"specification"', path: f.path, detail: err.message };
      }
    }
  }
  return null;
}

// A 422 location such as ["obligations", 1, "id"] names one row of the checks list.
function obligationRowField(loc) {
  const parts = { id: ["id", "ID"], description: ["desc", "description"], locator: ["loc", "clause"] };
  const n = typeof loc[1] === "number" ? loc[1] : /^\d+$/.test(String(loc[1])) ? Number(loc[1]) : NaN;
  const part = parts[loc[2]];
  if (loc[0] !== "obligations" || !Number.isInteger(n) || !part) return null;
  const fieldId = `ob-${part[0]}-${n}`;
  return $(fieldId) && !$("raw-mode-toggle")?.checked ? { fieldId, n, name: part[1] } : null;
}

function mapServerValidationErrors(_httpStatus, report, reqPayload) {
  const issues = [];
  const seen = new Set();
  const addIssue = issue => {
    const key = `${issue.fieldId}|${issue.specIndex ?? ""}|${issue.message}`;
    if (seen.has(key)) return;
    seen.add(key);
    issues.push(issue);
  };
  const detail = report?.detail;
  const errCode = String(report?.error || "");
  if (Array.isArray(detail)) {
    for (const item of detail) {
      const loc = Array.isArray(item?.loc) ? item.loc : [];
      const pathStr = loc.map(String).join(".");
      const rawMsg = String(item?.msg || "Invalid value");
      if ((loc[0] === "artifact" || loc[0] === "scope") && loc[1] === "entrypoint") {
        addIssue({
          fieldId: "entrypoint-input", errorId: "entrypoint-error", mode: "guided", searchText: '"entrypoint"',
          message: `Missing or invalid entry point. Enter the target to check (for example, Class.method or orders.select). (${rawMsg})`
        });
      } else if ((loc[0] === "artifact" || loc[0] === "specification") && loc[1] === "files" && loc[3] === "path") {
        addIssue({
          fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"path"',
          message: `Invalid file path at ${pathStr}: ${rawMsg}. Use a relative path without '..' or a leading '/'.`
        });
      } else if (loc[0] === "artifact" && loc[1] === "files" && Number(loc[2]) === 0 && loc[3] === "content") {
        addIssue({
          fieldId: "art-editor", errorId: "art-error", mode: "guided", searchText: '"content"',
          message: `Artifact content error: ${rawMsg}`
        });
      } else if (loc[0] === "artifact" && loc[1] === "files") {
        addIssue({
          fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"files"',
          message: `${pathStr || "artifact.files"}: ${rawMsg}`
        });
      } else if (loc[0] === "specification" && loc[1] === "files" && Number.isFinite(Number(loc[2])) && loc[3] === "content") {
        addIssue({
          fieldId: "spec-editor", errorId: "spec-error", mode: "guided", specIndex: Number(loc[2]), searchText: '"specification"',
          message: `Specification content error: ${rawMsg}`
        });
      } else if (obligationRowField(loc)) {
        const { fieldId, n, name } = obligationRowField(loc);
        addIssue({
          fieldId, errorId: "ob-desc-error", mode: "guided", searchText: '"obligations"',
          message: `Check ${n + 1} ${name}: ${rawMsg}`
        });
      } else if (loc[0] === "obligations" || /duplicate.*obligation/i.test(rawMsg)) {
        addIssue({
          fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"obligations"',
          message: /duplicate/i.test(rawMsg)
            ? `Duplicate obligation IDs: ${rawMsg}. Give each obligation a unique id in JSON mode.`
            : `Obligation error (${pathStr || "obligations"}): ${rawMsg}`
        });
      } else if (/path traversal|invalid path|relative path|duplicate.*path|leading/i.test(rawMsg)) {
        addIssue({
          fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"path"',
          message: `Invalid file path${pathStr ? ` at ${pathStr}` : ""}: ${rawMsg}. Use a relative path without '..' or a leading '/'.`
        });
      } else {
        addIssue({
          fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw",
          searchText: loc[0] ? `"${String(loc[0])}"` : "",
          message: `${pathStr ? pathStr + ": " : ""}${rawMsg}`
        });
      }
    }
  } else {
    const text = typeof detail === "string" ? detail : (detail ? JSON.stringify(detail) : errCode || "Validation error");
    const brokenNested = findMalformedNestedJson(reqPayload);
    if (brokenNested && (errCode === "adapter_validation_error" || /json|parse|decode/i.test(text))) {
      addIssue({
        ...brokenNested,
        message: `Malformed JSON in ${brokenNested.path}: ${brokenNested.detail} (server: ${text})`
      });
    } else if (/duplicate.*obligation/i.test(text)) {
      addIssue({
        fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"obligations"',
        message: `Duplicate obligation IDs: ${text}. Give each obligation a unique id in JSON mode.`
      });
    } else if (/file path|path traversal|\.\.|leading|absolute path|duplicate.*path/i.test(text)) {
      addIssue({
        fieldId: "raw-request-editor", errorId: "raw-error", mode: "raw", searchText: '"path"',
        message: `Invalid file path: ${text}. Use a relative path without '..' or a leading '/'.`
      });
    } else if (/entrypoint|entry point/i.test(text)) {
      addIssue({
        fieldId: "entrypoint-input", errorId: "entrypoint-error", mode: "guided", searchText: '"entrypoint"',
        message: `Missing or invalid entry point: ${text}`
      });
    } else if (/specification|spec\.json|spec file/i.test(text)) {
      addIssue({
        fieldId: "spec-editor", errorId: "spec-error", mode: "guided", specIndex: activeSpecFileIdx, searchText: '"specification"',
        message: `Specification error: ${text}`
      });
    } else if (/artifact|capture\.json|plan\.json/i.test(text)) {
      addIssue({
        fieldId: "art-editor", errorId: "art-error", mode: "guided", searchText: '"artifact"',
        message: `Artifact error: ${text}`
      });
    } else {
      const rawMode = $("raw-mode-toggle")?.checked;
      addIssue({
        fieldId: rawMode ? "raw-request-editor" : "art-editor",
        errorId: rawMode ? "raw-error" : "art-error",
        mode: rawMode ? "raw" : "guided",
        message: text
      });
    }
  }
  return issues;
}

function updateInlineFieldHints() {
  if (!currentRequest || $("raw-mode-toggle")?.checked) return;
  const ep = ($("entrypoint-input")?.value || "").trim();
  if (!ep) {
    setFieldIssue("entrypoint-input", "entrypoint-error", "Entry point is empty. Enter the target to check (server remains authoritative).");
  } else {
    clearFieldIssue("entrypoint-input", "entrypoint-error");
  }
  const artPath = currentRequest.artifact?.files?.[0]?.path || "";
  if (artPath.toLowerCase().endsWith(".json")) {
    try {
      JSON.parse($("art-editor").value);
      clearFieldIssue("art-editor", "art-error");
    } catch (err) {
      setFieldIssue("art-editor", "art-error", `Malformed JSON in ${artPath}: ${err.message}`);
    }
  } else {
    clearFieldIssue("art-editor", "art-error");
  }
  const specFile = currentRequest.specification?.files?.[activeSpecFileIdx];
  const specPath = specFile?.path || "";
  if (specPath.toLowerCase().endsWith(".json")) {
    try {
      JSON.parse($("spec-editor").value);
      clearFieldIssue("spec-editor", "spec-error");
    } catch (err) {
      setFieldIssue("spec-editor", "spec-error", `Malformed JSON in ${specPath}: ${err.message}`);
    }
  } else {
    clearFieldIssue("spec-editor", "spec-error");
  }
}

window.clearValidationErrors = clearValidationErrors;
window.focusValidationIssue = focusValidationIssue;
window.renderValidationErrors = renderValidationErrors;
window.mapServerValidationErrors = mapServerValidationErrors;

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Only reformat a file when every token survives. Repeated keys and large
// numbers must not silently change while displaying or editing JSON.
function editableJson(text) {
  const data = JSON.parse(text);
  const compact = text.replace(/"(?:\\.|[^"\\])*"|\s+/g, token => token.startsWith('"') ? token : "");
  if (JSON.stringify(data) !== compact) throw Error("Use the file editor to preserve the original JSON.");
  return data;
}

function prettyMaybeJson(path, text) {
  if (path.endsWith(".json")) {
    try { return JSON.stringify(editableJson(text), null, 2); } catch { return text; }
  }
  return text;
}

let edited = false;
let generation = 0;

function domainFor(req) {
  const kind = req?.artifact?.kind;
  return ({ java: "openjml", z3_expression: "z3_constraints", terraform_plan: "terraform" })[kind] || kind;
}

function activeDomain() {
  return DOMAINS.find(d => d.cap === currentDomain);
}

function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  $("theme").innerHTML = icon(dark ? "sun" : "moon");
  $("theme").setAttribute("aria-label", dark ? "Light mode" : "Dark mode");
  $("theme").setAttribute("aria-pressed", dark);
  try { localStorage.setItem("kai-theme", dark ? "dark" : "light"); } catch {}
}

function toggleMenu(open = !document.body.classList.contains("menu-open")) {
  document.body.classList.toggle("menu-open", open);
  $("menu").setAttribute("aria-expanded", open);
  if (open) $("rail").querySelector("button.active").focus();
}

function setMode(m) {
  const names = {live: "Workbench", batch: "Test suite", caps: "Capabilities", dashboard: "Dashboard", arch: "Architecture"};
  for (const key of Object.keys(names)) {
    $("mode-" + key).classList.toggle("hidden", key !== m);
    const btn = $("nav-" + key);
    btn.classList.toggle("active", key === m);
    if (key === m) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  }
  $("section-name").textContent = names[m];
  $("domain-crumb").classList.toggle("hidden", m !== "live");
  if (m === "dashboard") window.KaiDashboard.refresh();
  if (m === "arch") window.KaiArchitecture?.init();
  toggleMenu(false);
  window.scrollTo(0, 0);
}

function renderDomainStrip() {
  const nav = $("domain-strip");
  if (!nav.children.length) {
    nav.innerHTML = DOMAINS.map(d => `<button id="domain-${d.cap}" onclick="selectDomain('${d.cap}')">${icon(d.cap)}${esc(d.label)}</button>`).join("");
  }
  for (const d of DOMAINS) {
    const btn = $("domain-" + d.cap);
    btn.classList.toggle("active", d.cap === currentDomain);
    btn.setAttribute("aria-pressed", d.cap === currentDomain);
  }
  $("domain-name").textContent = activeDomain()?.label || "Request JSON";
  $("engine").textContent = activeDomain()?.engine || "Custom request";
}

function selectDomain(cap) {
  const domain = DOMAINS.find(d => d.cap === cap);
  if (currentRequest && currentDomain === cap) return setMode("live");
  openCaseFromBatch(domain.first);
}

function swapPairedCase() {
  loadCaseById(PAIRED_CASES[currentCaseId]);
}

function showCaseName(name) {
  $("input-subtitle").textContent = name;
  $("all-cases-select").title = name + " · Choose another case";
  $("all-cases-select").value = currentCaseId || "";
  const paired = CASES_BY_ID[PAIRED_CASES[currentCaseId]];
  $("swap-btn").classList.toggle("hidden", !paired);
  if (paired) {
    $("swap-btn").querySelector("span").textContent = paired.ground_truth_class === "correct"
      ? "Load fixed example" : "Load faulty example";
  }
}

function onCaseSaved(saved) {
  if (JSON.stringify(buildRequestFromForm()) !== JSON.stringify(saved.request)) return;
  currentCaseId = saved.case_id;
  edited = false;
  $("edited").classList.add("hidden");
  showCaseName(saved.title);
}

function setEditor(id, text, path) {
  const field = $(id);
  field.value = text;
  field.scrollTop = field.scrollLeft = 0;
  window.KaiEditor?.refresh(field, path);
}

function canGuide(req) {
  const valid = files => Array.isArray(files) && files.length && files.every(f =>
    typeof f?.path === "string" && typeof f?.content === "string");
  return valid(req?.artifact?.files) && valid(req?.specification?.files) &&
    typeof req.artifact.entrypoint === "string" && req.scope?.entrypoint === req.artifact.entrypoint &&
    Array.isArray(req.obligations) && req.obligations.length > 0 &&
    req.obligations.every(o => o && typeof o === "object" && typeof o.id === "string" &&
      (o.description === undefined || typeof o.description === "string"));
}

function populateGuided(req) {
  currentRequest = req;
  activeSpecFileIdx = 0;
  currentDomain = window.currentDomain = domainFor(req);
  renderDomainStrip();
  const d = activeDomain();
  $("art-hint").textContent = d?.artHint || "Edit the first file in the artifact.";
  $("spec-hint").textContent = d?.specHint || "Edit the rules for this request.";
  $("art-help").dataset.help = d?.artHelp || "Use JSON mode to edit other files.";
  $("spec-help").dataset.help = d?.specHelp || "Supply the expected behavior independently of the artifact.";
  $("entry-help").dataset.help = d?.entry || "Identify the target of this verification.";
  const file = req.artifact.files[0];
  $("art-filename").textContent = file.path;
  $("entrypoint-input").value = req.artifact.entrypoint;
  setEditor("art-editor", prettyMaybeJson(file.path, file.content), file.path);
  $("orm-helper").classList.toggle("hidden", currentDomain !== "orm_capture");
  $("sql-helper").classList.toggle("hidden", currentDomain !== "sql");
  if (currentDomain === "orm_capture") populateOrmHelper(file.content);
  if (currentDomain === "sql") populateSqlHelper(req.specification.files[0].content);
  renderSpecTabs();
  loadActiveSpecFile();
  renderObligations();
  updatePreview();
}

function loadRequestObjectIntoEditor(req, title, cid = null) {
  if (edited && !confirm("Replace your edits with this case? Save a copy first if you want to keep them.")) {
    $("all-cases-select").value = "";
    return false;
  }
  edited = false;
  $("edited").textContent = "Edited";
  $("edited").classList.add("hidden");
  currentCaseId = cid;
  repairRound = 0;
  currentRequest = structuredClone(req);
  currentDomain = window.currentDomain = domainFor(req);
  preserveExplicitLocator = cid === "ho_oj_08_unmapped_jml_line" || !CASES_BY_ID[cid] || CASES_BY_ID[cid].is_custom;
  showCaseName(title);
  const raw = $("raw-mode-toggle").checked || !canGuide(req);
  showRawPane(raw);
  if (raw) {
    renderDomainStrip();
    setEditor("raw-request-editor", JSON.stringify(req, null, 2), "request.json");
  } else populateGuided(currentRequest);
  $("verify-btn").disabled = $("save-case").disabled = false;
  clearValidationErrors();
  invalidateOutput();
  return true;
}

function loadCaseById(cid) {
  const c = CASES_BY_ID[cid];
  if (!c?.request) return false;
  const title = c.is_custom ? c.title : c.title.replaceAll("`", "").replace(/ \((Safe|Bug)\)$/, "");
  return loadRequestObjectIntoEditor(c.request, title, cid);
}

window.loadRunRequestIntoEditor = function (run) {
  if (run?.request && loadRequestObjectIntoEditor(run.request, run.label || run.engine, run.case_id)) {
    preserveExplicitLocator = true;
    setMode("live");
  }
};

function populateOrmHelper(raw) {
  try {
    const d = editableJson(raw);
    $("orm-emitted-sql").value = d.emitted_sql || "";
    const bpKeys = Object.keys(d.bound_parameters || {});
    const tKey = JSON.parse(currentRequest.specification.files[0].content).required_tenant_parameter || bpKeys[0] || "org_p";
    $("orm-bound-tenant").value = d.bound_parameters?.[tKey] ?? "";
    $("orm-auth-tenant").disabled = !d.identity_provenance;
    if (!d.identity_provenance) {
      $("orm-auth-tenant").value = "";
      $("orm-verified-chain").value = "missing";
    } else {
      $("orm-auth-tenant").value = d.identity_provenance.authenticated_tenant ?? "";
      $("orm-verified-chain").value = d.identity_provenance.verified_binding_chain === true ? "true" : "false";
    }
    $("orm-helper").classList.remove("disabled");
    $("orm-helper").inert = false;
  } catch {
    $("orm-helper").classList.add("disabled");
    $("orm-helper").inert = true;
  }
}

function syncOrmArtifactFromForm(field) {
  try {
    const cur = editableJson($("art-editor").value);
    if (field.id === "orm-emitted-sql") cur.emitted_sql = field.value;
    if (field.id === "orm-auth-tenant") cur.identity_provenance.authenticated_tenant = field.value;
    if (field.id === "orm-bound-tenant") {
      const spec = JSON.parse(currentRequest.specification.files[0].content);
      const param = spec.required_tenant_parameter || Object.keys(cur.bound_parameters || {})[0] || "org_p";
      cur.bound_parameters = { ...cur.bound_parameters, [param]: field.value };
    }
    if (field.id === "orm-verified-chain") {
      cur.identity_provenance = field.value === "missing" ? null : {
        authenticated_tenant: "", source: "workbench", ...cur.identity_provenance,
        verified_binding_chain: field.value === "true"
      };
    }
    setEditor("art-editor", JSON.stringify(cur, null, 2), "capture.json");
    onArtifactEdited();
  } catch { notice("Check the JSON before using these fields.", true); }
}

function populateSqlHelper(raw) {
  try {
    const s = editableJson(raw);
    $("sql-table").value = s.table || "";
    $("sql-tenant-col").value = s.tenant_column || "";
    $("sql-caller-param").value = s.caller_tenant_param || "";
    $("sql-helper").classList.remove("disabled");
    $("sql-helper").inert = false;
  } catch {
    $("sql-helper").classList.add("disabled");
    $("sql-helper").inert = true;
  }
}

function syncSqlSpecFromForm(field) {
  try {
    const s = editableJson($("spec-editor").value);
    const keys = { "sql-table": "table", "sql-tenant-col": "tenant_column", "sql-caller-param": "caller_tenant_param" };
    s[keys[field.id]] = field.value;
    setEditor("spec-editor", JSON.stringify(s, null, 2), "spec.json");
    onSpecEdited();
  } catch { notice("Check the JSON before using these fields.", true); }
}

// ---- Checks (request obligations) ----------------------------------------
// Only these engines give each obligation its own verdict. The others check the
// whole input once and copy that one verdict onto every obligation, so extra
// checks there would repeat a result rather than test anything new.
const PER_CHECK_DOMAINS = {
  openjml: "Each check points at one JML clause and gets its own verdict. Choose the clause for each row.",
  z3_constraints: "Each check ID must name an assertion in spec.json. Each assertion gets its own verdict."
};
const WHOLE_INPUT_NOUN = {
  sql: "query", orm_capture: "capture", configuration: "document", terraform: "plan", rego: "policy decision"
};
const JML_CLAUSE_RE = /\b(ensures|normal_behavior|assignable)\b/;

function jmlClauses() {
  const out = [];
  for (const f of currentRequest?.specification?.files || []) {
    String(f.content ?? "").split("\n").forEach((text, i) => {
      const m = JML_CLAUSE_RE.exec(text);
      if (m) out.push({ file: f.path, line: i + 1, clause_kind: m[1], text: text.trim().replace(/^\/\/@\s*|^\/?\*+@?\s*/, "") });
    });
  }
  return out;
}

// Names the specification maps to verdicts, or null when it does not restrict IDs
// (or cannot be parsed yet, in which case the spec editor already shows the error).
function specObligationIds() {
  const key = currentDomain === "z3_constraints" ? "assertions" : currentDomain === "sql" ? "obligations" : null;
  if (!key) return null;
  for (const f of currentRequest?.specification?.files || []) {
    try {
      const doc = JSON.parse(f.content);
      if (doc && typeof doc[key] === "object" && !Array.isArray(doc[key])) return Object.keys(doc[key]);
    } catch {}
  }
  return null;
}

function sameLocator(a, b) {
  return a && b && a.file === b.file && Number(a.line) === Number(b.line) && a.clause_kind === b.clause_kind;
}

function obligationProblem(ob, idx, obs) {
  const id = typeof ob?.id === "string" ? ob.id.trim() : "";
  if (!id) return { field: "id", message: "Give this check an ID." };
  if (obs.findIndex(o => typeof o?.id === "string" && o.id.trim() === id) !== idx) {
    return { field: "id", message: `ID ${id} is already used by another check.` };
  }
  if (currentDomain === "openjml") {
    const loc = ob.locator;
    if (!loc?.file || !loc?.line || !loc?.clause_kind) return { field: "loc", message: "Choose the JML clause this check covers." };
    const file = currentRequest.specification.files.find(f => f.path === loc.file);
    const text = file ? String(file.content ?? "").split("\n")[loc.line - 1] : undefined;
    if (text === undefined || !text.includes(loc.clause_kind)) {
      return { field: "loc", message: `Line ${loc.line} of ${loc.file} has no ${loc.clause_kind} clause, so KAI will report UNSUPPORTED. Choose the clause again.` };
    }
  }
  const known = specObligationIds();
  if (known && !known.includes(id)) {
    return { field: "id", message: currentDomain === "z3_constraints"
      ? `spec.json has no assertion named ${id}. KAI will report UNSUPPORTED for this check.`
      : `spec.json does not map ${id} under obligations. KAI will report UNSUPPORTED for this check.` };
  }
  return null;
}

function nextObligationId(obs) {
  const ids = new Set(obs.map(o => o?.id));
  const known = specObligationIds();
  const unused = known?.find(k => !ids.has(k));
  if (unused) return unused;
  const last = [...obs].reverse().find(o => /\d+$/.test(o?.id || ""))?.id || "OB-0";
  const [, prefix, digits] = /^(.*?)(\d+)$/.exec(last);
  for (let n = Number(digits) + 1; ; n++) {
    const id = prefix + String(n).padStart(digits.length, "0");
    if (!ids.has(id)) return id;
  }
}

function renderObligations() {
  if (!currentRequest) return;
  const obs = currentRequest.obligations;
  const perCheck = PER_CHECK_DOMAINS[currentDomain];
  const noun = WHOLE_INPUT_NOUN[currentDomain] || "input";
  const clauses = currentDomain === "openjml" ? jmlClauses() : [];
  const known = specObligationIds();
  $("ob-count").textContent = `${obs.length} ${obs.length === 1 ? "check" : "checks"}`;
  $("ob-hint").textContent = perCheck ||
    `This engine checks the whole ${noun} once and gives every check the same verdict. Use one check here and put each rule in the specification.`;
  $("ob-id-options").innerHTML = (known || []).map(k => `<option value="${esc(k)}"></option>`).join("");
  $("ob-list").innerHTML = obs.map((ob, i) => {
    const n = i + 1;
    let locCell = "";
    if (currentDomain === "openjml") {
      const cur = ob.locator;
      const hit = clauses.findIndex(c => sameLocator(c, cur));
      const options = clauses.map((c, ci) =>
        `<option value="${ci}"${ci === hit ? " selected" : ""}>${esc(`${c.file}:${c.line} · ${c.text}`)}</option>`);
      if (hit < 0) {
        const label = cur?.line ? `${cur.file}:${cur.line} · ${cur.clause_kind || "?"} (not a clause)` : "Choose a clause";
        options.unshift(`<option value="keep" selected>${esc(label)}</option>`);
      }
      locCell = `<select id="ob-loc-${i}" class="field ob-loc" aria-label="Check ${n} JML clause"
        onchange="onObligationLocator(${i}, this.value)">${options.join("")}</select>`;
    }
    return `<div class="ob-row${locCell ? " with-loc" : ""}" data-idx="${i}">
      <input id="ob-id-${i}" class="field ob-id" aria-label="Check ${n} ID" value="${esc(ob.id)}" spellcheck="false"
        ${known ? 'list="ob-id-options"' : ""} oninput="onObligationField(${i}, 'id', this.value)" />
      <input id="ob-desc-${i}" class="field ob-desc" aria-label="Check ${n} description" placeholder="What this check means"
        value="${esc(ob.description ?? "")}" oninput="onObligationField(${i}, 'description', this.value)" />
      ${locCell}
      <button class="icon-btn ob-remove" type="button" aria-label="Remove check ${n}" ${obs.length < 2 ? "disabled" : ""}
        onclick="removeObligation(${i})">${icon("close")}</button>
      <p id="ob-note-${i}" class="field-error ob-note hidden" role="status"></p>
    </div>`;
  }).join("");
  const spare = currentDomain === "openjml"
    ? clauses.filter(c => !obs.some(o => sameLocator(o.locator, c))).length
    : (known || []).filter(k => !obs.some(o => o.id === k)).length;
  $("ob-add").disabled = !perCheck;
  $("ob-add").title = perCheck ? "" : `Extra checks would repeat the verdict for the whole ${noun}.`;
  $("ob-fill").classList.toggle("hidden", !perCheck);
  $("ob-fill").disabled = !spare;
  $("ob-fill").textContent = currentDomain === "openjml"
    ? (spare ? `Add one per clause (${spare})` : "Every clause has a check")
    : (spare ? `Add one per assertion (${spare})` : "Every assertion has a check");
  refreshObligationNotes();
}

function refreshObligationNotes() {
  const obs = currentRequest?.obligations || [];
  obs.forEach((ob, i) => {
    const note = $("ob-note-" + i);
    if (!note) return;
    const problem = obligationProblem(ob, i, obs);
    note.textContent = problem?.message || "";
    note.classList.toggle("hidden", !problem);
    for (const field of ["id", "loc"]) {
      const el = $(`ob-${field}-${i}`);
      if (problem?.field === field) el?.setAttribute("aria-invalid", "true");
      else el?.removeAttribute("aria-invalid");
    }
  });
}

function obligationsChanged() {
  updatePreview();
  markEdited();
}

function onObligationField(i, field, value) {
  const ob = currentRequest.obligations[i];
  // Leave an absent description absent until the user types one.
  if (field === "description" && !("description" in ob) && value === "") return;
  ob[field] = value;
  refreshObligationNotes();
  obligationsChanged();
}

function onObligationLocator(i, value) {
  if (value === "keep") return;
  const c = jmlClauses()[Number(value)];
  if (!c) return;
  currentRequest.obligations[i].locator = { clause_kind: c.clause_kind, file: c.file, line: c.line };
  preserveExplicitLocator = true;
  renderObligations();
  obligationsChanged();
}

function newObligation(clause) {
  const ob = { id: nextObligationId(currentRequest.obligations), description: "" };
  if (currentDomain === "openjml") {
    const c = clause || jmlClauses().find(c => !currentRequest.obligations.some(o => sameLocator(o.locator, c)));
    if (c) {
      ob.locator = { clause_kind: c.clause_kind, file: c.file, line: c.line };
      ob.description = c.text;
    }
  }
  return ob;
}

function addObligation() {
  if (!PER_CHECK_DOMAINS[currentDomain]) return;
  currentRequest.obligations.push(newObligation());
  preserveExplicitLocator = true;
  renderObligations();
  obligationsChanged();
  $("ob-desc-" + (currentRequest.obligations.length - 1))?.focus();
}

function addObligationsFromSpec() {
  if (!PER_CHECK_DOMAINS[currentDomain]) return;
  const obs = currentRequest.obligations;
  if (currentDomain === "openjml") {
    for (const c of jmlClauses()) {
      if (!obs.some(o => sameLocator(o.locator, c))) obs.push(newObligation(c));
    }
  } else {
    for (const k of specObligationIds() || []) {
      if (!obs.some(o => o.id === k)) obs.push({ id: k, description: "" });
    }
  }
  preserveExplicitLocator = true;
  renderObligations();
  obligationsChanged();
}

function removeObligation(i) {
  if (currentRequest.obligations.length < 2) return;
  currentRequest.obligations.splice(i, 1);
  renderObligations();
  obligationsChanged();
  $("ob-id-" + Math.min(i, currentRequest.obligations.length - 1))?.focus();
}

function renderSpecTabs() {
  const tabsEl = $("spec-file-tabs");
  const files = currentRequest.specification.files;
  if (files.length <= 1) {
    tabsEl.textContent = files[0].path;
    return;
  }
  tabsEl.innerHTML = files.map((f, idx) => `
    <button aria-pressed="${idx === activeSpecFileIdx}" class="chip ${idx === activeSpecFileIdx ? 'active' : ''}" onclick="switchSpecFile(${idx})">${esc(f.path)}</button>
  `).join("");
}

function switchSpecFile(idx) {
  activeSpecFileIdx = idx;
  renderSpecTabs();
  loadActiveSpecFile();
}

function loadActiveSpecFile() {
  const f = currentRequest.specification.files[activeSpecFileIdx];
  setEditor("spec-editor", prettyMaybeJson(f.path, f.content), f.path);
  $("sql-helper").classList.toggle("hidden", currentDomain !== "sql" || activeSpecFileIdx !== 0);
}

function onArtifactEdited() {
  if (!currentRequest) return;
  const value = $("art-editor").value;
  currentRequest.artifact.files[0].content = value;
  if (currentDomain === "orm_capture") populateOrmHelper(value);
  syncRawPreview();
}

function onSpecEdited() {
  if (!currentRequest) return;
  const value = $("spec-editor").value;
  currentRequest.specification.files[activeSpecFileIdx].content = value;
  if (currentDomain === "sql" && activeSpecFileIdx === 0) populateSqlHelper(value);
  if (currentDomain === "orm_capture") populateOrmHelper($("art-editor").value);
  // Only relocate the simple, single-clause JML examples when their spec changes.
  const locator = currentRequest.obligations[0].locator;
  if (!preserveExplicitLocator && currentDomain === "openjml" && activeSpecFileIdx === 0 &&
      locator?.clause_kind === "ensures" && currentRequest.obligations.length === 1) {
    const lines = value.split("\n");
    const index = lines.findIndex(ln => /\bensures\b/.test(ln));
    if (index >= 0) locator.line = index + 1;
  }
  renderObligations();
  syncRawPreview();
}

function buildRequestFromForm() {
  if ($("raw-mode-toggle").checked) {
    const req = JSON.parse($("raw-request-editor").value);
    if (!req || typeof req !== "object" || Array.isArray(req)) throw Error("Use a JSON object for the request.");
    return req;
  }
  return structuredClone(currentRequest);
}

function updatePreview() {
  $("request-preview").textContent = JSON.stringify(currentRequest, null, 2);
}

function syncRawPreview() {
  if (!currentRequest) return;
  const ep = $("entrypoint-input").value;
  currentRequest.artifact.entrypoint = currentRequest.scope.entrypoint = ep;
  updatePreview();
  markEdited();
}

function markEdited() {
  let needsUpdate = !edited;
  if (!edited) {
    edited = true;
    $("edited").classList.remove("hidden");
    $("all-cases-select").value = "";
  }
  clearValidationErrors();
  if ($("raw-mode-toggle").checked) {
    try {
      const cap = domainFor(buildRequestFromForm());
      if (cap !== currentDomain) {
        needsUpdate = true;
        currentDomain = window.currentDomain = cap;
        renderDomainStrip();
      }
    } catch {} // Allow partially typed JSON.
  } else {
    updateInlineFieldHints();
  }
  if (needsUpdate || LAST_VERIFY || $("verify-btn").disabled || $("output-body").querySelector(".verdict-banner")) {
    invalidateOutput();
  }
}

function showRawPane(on) {
  $("raw-mode-toggle").checked = on;
  $("guided-editor").classList.toggle("hidden", on);
  $("raw-editor-pane").classList.toggle("hidden", !on);
  $("raw-error").textContent = "";
}

function toggleRawMode(on) {
  if (!currentRequest) return showRawPane(false);
  if (on) {
    showRawPane(true);
    setEditor("raw-request-editor", JSON.stringify(currentRequest, null, 2), "request.json");
  } else if (!$("raw-editor-pane").classList.contains("hidden")) {
    // Clicking the checked label unchecks it before the change handler runs.
    $("raw-mode-toggle").checked = true;
    try {
      const req = buildRequestFromForm();
      if (!canGuide(req)) throw Error("Guided mode needs artifact and specification files, matching entry points and a check ID.");
      if (JSON.stringify(req) !== JSON.stringify(currentRequest)) preserveExplicitLocator = true;
      showRawPane(false);
      populateGuided(req);
    } catch (err) {
      $("raw-error").textContent = err.message;
      $("raw-request-editor").focus();
    }
  }
}

function notice(message, error = false) {
  const el = $("dash-toast");
  el.textContent = message;
  el.style.color = error ? "var(--red)" : "var(--green)";
  el.classList.remove("hidden");
  clearTimeout(notice.timer);
  notice.timer = setTimeout(() => el.classList.add("hidden"), 3500);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    notice("Copied to clipboard");
  } catch {
    notice("Clipboard unavailable. Select the text and copy it manually.", true);
  }
}

function copyRequestJson() {
  try { copyText(JSON.stringify(buildRequestFromForm(), null, 2)); }
  catch (err) { $("raw-error").textContent = err.message; }
}

function copyCurl() {
  const body = JSON.stringify(buildRequestFromForm());
  const cmd = `curl -sS -X POST http://127.0.0.1:8000/v1/verifications -H 'Content-Type: application/json' -d '${body.replace(/'/g, "'\\''")}'`;
  copyText(cmd);
}

function invalidateOutput() {
  generation++;
  LAST_VERIFY = PENDING_DRAFT = null;
  $("verify-btn").disabled = false;
  $("verify-btn").querySelector("span").textContent = "Run verification";
  $("run-state").textContent = edited ? "Input changed" : "Not run";
  renderWaiting();
}

async function runLiveVerification(source = "live") {
  const btn = $("verify-btn");
  if (btn.disabled || !currentRequest) return;
  let req;
  try {
    req = buildRequestFromForm();
  } catch (err) {
    renderValidationErrors([{
      fieldId: "raw-request-editor",
      errorId: "raw-error",
      mode: "raw",
      message: "Invalid request JSON: " + err.message
    }], { focusFirst: true, title: "Fix the request JSON" });
    renderFailure("Invalid request JSON", err.message);
    return;
  }
  const run = ++generation;
  LAST_VERIFY = PENDING_DRAFT = null;
  btn.disabled = true;
  btn.querySelector("span").textContent = "Verifying…";
  $("run-state").textContent = "Running";
  $("output-body").innerHTML = `<div class="waiting"><h3>Checking your input…</h3>
    <p>Waiting for ${esc(req.options?.engine || "the verifier")} to return a report.</p></div>`;
  if (matchMedia("(max-width: 820px)").matches) {
    $("output").focus({preventScroll: true});
    $("output").scrollIntoView({block: "start"});
  }
  try {
    const more = (req.obligations?.length || 0) - 1;
    const label = (req.obligations?.[0]?.description || req.artifact?.entrypoint || "") + (more > 0 ? ` (+${more} more)` : "");
    const qs = new URLSearchParams({ label, case_id: currentCaseId || "", source });
    const resp = await fetch(`/api/verify?${qs}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req)
    });
    const envelope = await resp.json();
    window.KaiDashboard.refreshBadge();
    if (run !== generation) return;
    renderVerificationOutput(envelope, req);
  } catch (err) {
    if (run === generation) renderFailure("No report received", "Check the workbench connection and retry.", err.message);
  } finally {
    if (run === generation) {
      btn.disabled = false;
      btn.querySelector("span").textContent = "Run verification";
    }
  }
}

function rebuildCaseCatalog() {
  ALL_CASES = [...CORPUS_CASES, ...CUSTOM_CASES.map(c => ({
    ...c,
    is_custom: true,
    ground_truth_class: "custom",
    acceptable_verdicts: [],
    recorded_status: null,
    recorded_http_ms: null
  }))];
  CASES_BY_ID = Object.fromEntries(ALL_CASES.map(c => [c.case_id, c]));

  const sel = $("all-cases-select");
  if (sel) {
    sel.replaceChildren(new Option("Choose a case…", ""));
    sel.options[0].disabled = true;
    for (const group of [{label: "Saved cases"}, ...DOMAINS]) {
      const cases = group.cap ? CORPUS_CASES.filter(c => c.capability === group.cap) : CUSTOM_CASES;
      if (!cases.length) continue;
      const opt = document.createElement("optgroup");
      opt.label = group.label;
      for (const c of cases) opt.append(new Option(c.title, c.case_id));
      sel.append(opt);
    }
    sel.value = edited ? "" : currentCaseId || "";
  }
  renderBatchTable();
}

async function refreshCustomCases() {
  try {
    const resp = await fetch("/api/custom-cases");
    const data = await resp.json();
    CUSTOM_CASES = data.cases || [];
    window.CUSTOM_CASES = CUSTOM_CASES;
    rebuildCaseCatalog();
  } catch (_) {}
}
window.refreshCustomCases = refreshCustomCases;

function getFilteredBatchCases() {
  const cap = $("batch-cap-filter").value;
  const typ = $("batch-type-filter").value;
  return ALL_CASES.filter(c => {
    if (cap !== "all" && c.capability !== cap) return false;
    if (typ === "custom") return Boolean(c.is_custom);
    if (typ === "missed" && !(c.ground_truth_class === "defective" && !c.baseline_detected)) return false;
    if (["defective", "correct", "inconsistent", "unsupported"].includes(typ) && c.ground_truth_class !== typ) return false;
    return true;
  });
}

function renderBatchTable() {
  const rows = getFilteredBatchCases();
  const tbody = $("batch-tbody");
  tbody.innerHTML = rows.map(c => {
    const live = LIVE_RESULTS_BY_ID[c.case_id];
    const statusToShow = live ? live.status : c.recorded_status;
    const msToShow = live ? `${live.ms} ms (live)` : (c.recorded_http_ms ? `${c.recorded_http_ms.toFixed(0)} ms` : "—");
    const missed = c.ground_truth_class === "defective" && !c.baseline_detected;
    const baseCell = c.is_custom
      ? `<span style="color:var(--primary);font-size:12px;">Custom Saved Case</span>`
      : (missed
        ? `<span style="color:var(--amber);font-weight:600;">MISSED (False Pass)</span>`
        : (c.baseline_false_pass ? `<span style="color:var(--amber);">Vacuous False Pass</span>` : esc(c.baseline_outcome || "—")));
    const delBtn = c.is_custom
      ? ` <button class="btn" style="font-size:11.5px;padding:4px 8px;color:var(--red);" onclick="window.KaiDashboard?.deleteCustomCase('${esc(c.case_id)}')">Delete</button>`
      : "";
    return `
      <tr>
        <td>
          <div style="font-weight:600;">${esc(c.title)}</div>
          <div style="font-size:11.5px;color:var(--muted);font-family:var(--mono);">${esc(c.case_id)} · ${esc(c.notes)}</div>
        </td>
        <td style="font-family:var(--mono);font-size:12px;">${esc(c.capability)}</td>
        <td style="font-family:var(--mono);font-size:12px;">${esc((c.acceptable_verdicts || []).join("/") || "CUSTOM")}</td>
        <td>${statusToShow === "RUNNING..." ? `<span style="color:var(--primary);font-family:var(--mono);font-weight:600;">Running…</span>` : (statusToShow ? `<span class="badge ${esc(statusToShow)}">${esc(statusToShow)}</span>` : `<span style="color:var(--muted);">Not run</span>`)}</td>
        <td style="font-size:12px;">${baseCell}</td>
        <td style="font-family:var(--mono);font-size:12px;white-space:nowrap;">${esc(msToShow)}</td>
        <td style="white-space:nowrap;">
          <button class="btn" style="font-size:12px;padding:4px 9px;" onclick="openCaseFromBatch('${esc(c.case_id)}')">Open case</button>${delBtn}
        </td>
      </tr>
    `;
  }).join("");
}

function openCaseFromBatch(cid) {
  if (loadCaseById(cid)) setMode("live");
}

async function runFilteredBatchLive() {
  const list = getFilteredBatchCases();
  if (!list.length) return;
  const btn = $("run-batch-btn");
  const wrap = $("batch-progress-wrap");
  const bar = $("batch-progress-bar");
  const txt = $("batch-progress-text");
  const cnt = $("batch-progress-counts");

  btn.disabled = true;
  wrap.classList.remove("hidden");
  let matched = 0;

  for (let i = 0; i < list.length; i++) {
    const c = list[i];
    LIVE_RESULTS_BY_ID[c.case_id] = { status: "RUNNING...", ms: "..." };
    txt.textContent = `Executing (${i + 1}/${list.length}): ${c.title}`;
    bar.style.width = `${Math.round((i / list.length) * 100)}%`;
    renderBatchTable();

    try {
      const qs = new URLSearchParams({ label: c.title || c.case_id, case_id: c.case_id, source: "batch" });
      const resp = await fetch(`/api/verify?${qs}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(c.request)
      });
      const env = await resp.json();
      const st = env.report?.overall_status || `HTTP_${env.http_status}`;
      LIVE_RESULTS_BY_ID[c.case_id] = { status: st, ms: Math.round(env.roundtrip_ms) };
      if ((c.acceptable_verdicts || []).includes(st)) matched++;
    } catch (_) {
      LIVE_RESULTS_BY_ID[c.case_id] = { status: "ERROR", ms: 0 };
    }
    cnt.textContent = `${matched}/${i + 1} matched expected verdict`;
    bar.style.width = `${Math.round(((i + 1) / list.length) * 100)}%`;
    renderBatchTable();
    window.KaiDashboard?.refreshBadge();
  }
  txt.textContent = `Completed ${list.length} live verifications.`;
  btn.disabled = false;
}

function renderCapabilities() {
  const grid = $("caps-grid");
  if (!CAPABILITIES.length) {
    grid.textContent = "No capabilities reported. Check the verifier connection and refresh its status.";
    return;
  }
  grid.innerHTML = CAPABILITIES.map(c => {
    const isDed = c.assurance_class === "deductive";
    return `
      <div class="step-box" style="display:flex;flex-direction:column;gap:7px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <strong style="font-family:var(--mono);font-size:14px;">${esc(c.capability_id)}</strong>
          <span class="badge ${isDed ? 'PROVEN' : 'CHECKED_INSTANCE'}">${isDed ? 'Deductive (max: PROVEN)' : 'Concrete (max: CHECKED_INSTANCE)'}</span>
        </div>
        <div style="font-family:var(--mono);font-size:11.5px;color:var(--muted);">${esc(c.engine_version)} · ${esc(c.worker_image_id)}</div>
        <div style="font-size:12.5px;">${esc(c.supported_fragment)}</div>
        <div style="border-top:1px solid var(--border);padding-top:6px;">
          <div class="field-lbl">Explicit Fail-Closed Boundaries:</div>
          <ul style="margin:0;padding-left:17px;font-size:12px;color:var(--muted);">
            ${(c.limitations || []).map(l => `<li>${esc(l)}</li>`).join("")}
          </ul>
        </div>
      </div>
    `;
  }).join("");
}

async function checkReadiness() {
  const b = $("ready-banner");
  b.classList.remove("hidden");
  b.textContent = "Checking worker readiness…";
  let data;
  try {
    data = await (await fetch("/api/ready")).json();
  } catch {
    b.textContent = "No response from the workbench. Check the connection and retry.";
    return;
  }
  const ok = data.http_status === 200;
  b.innerHTML = `
    <div class="verdict-banner ${ok ? 'PROVEN' : 'VIOLATED'}">
      <strong>GET /ready → HTTP ${esc(data.http_status)} (${esc(data.elapsed_ms)} ms)</strong>
      <pre class="raw" style="margin-top:8px;max-height:180px;">${esc(JSON.stringify(data.body, null, 2))}</pre>
    </div>
  `;
}

async function refreshStatus() {
  const button = $("conn-pill");
  button.disabled = true;
  $("conn-text").textContent = "Connecting…";
  let status = {};
  try {
    status = await (await fetch("/api/status")).json();
  } catch { /* Offline editing still works. */ }
  $("conn-dot").className = "dot " + (status.online ? "ok" : "err");
  $("conn-text").textContent = status.online ? "Verifier online" : "Verifier offline";
  $("mode-live").classList.toggle("offline", !status.online);
  button.title = "Refresh connection · " + (status.verifier_url || "Workbench unavailable");
  button.disabled = false;
  CAPABILITIES = status.capabilities || [];
  renderCapabilities();
}

async function boot() {
  try { if (localStorage.getItem("kai-theme") === "light") toggleTheme(); } catch {}
  if (/Mac/.test(navigator.platform)) $("verify-btn").querySelector("kbd").textContent = "⌘ ↵";
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && document.body.classList.contains("menu-open")) {
      toggleMenu(false);
      $("menu").focus();
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" &&
        !$("mode-live").classList.contains("hidden") && !document.querySelector("dialog[open]")) {
      e.preventDefault();
      runLiveVerification();
    }
  });
  document.addEventListener("click", e => {
    if (!e.target.closest("#rail, #menu")) toggleMenu(false);
  });
  refreshStatus();
  try {
    const data = await (await fetch("/api/cases")).json();
    CORPUS_CASES = data.cases || [];
    rebuildCaseCatalog();
    if (!loadCaseById(DOMAINS[0].first)) throw Error("The example files are unavailable.");
  } catch (err) {
    $("input-subtitle").textContent = "Examples unavailable";
    renderFailure("Could not load cases", "Check the workbench server and reload the page.", err.message);
  }
  window.KaiDashboard.init();
}

boot();
