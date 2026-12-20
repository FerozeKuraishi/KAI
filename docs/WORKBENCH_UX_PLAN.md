# KAI workbench UX handoff

This plan is for the next model working on the optional browser client. Start with the first unfinished engineering ticket and deliver one independently testable change. Keep the API, worker, corpus and stored run formats stable. Use plain local HTML, CSS and JavaScript so the client works offline.

## Starting point

The workbench lives in `tools/workbench/static/`. Read `index.html` for the shell, `workbench.js` for request state and navigation, `help.js` for help interactions, `editor.js` for progressive syntax highlighting, `report.js` for verdicts and `dashboard.js` for history. The FastAPI client in `tools/workbench/server.py` serves these files. The optional Docker workbench copies this directory at build time.

The first pass puts the current case and Run verification above Input and Output, separates verifier choice from case choice and makes runs explicit. It adds contextual help, a credit approval walkthrough, guided and JSON editing, and explanations of the result, scope and evidence. Preserve keyboard and touch access to every explanation. Keep the actual verdict, reason, warning and next action visible without hovering.

## Next tickets, in suggested order

| Priority | Work | Done when |
| --- | --- | --- |
| 1 | Add inline validation in `workbench.js` and `index.html`. Map structured HTTP 422 field paths to the guided control or JSON editor. Show a linked error summary, focus the first invalid field and preserve edits. | Missing entry point, malformed nested JSON, duplicate obligation IDs and invalid file paths each have an actionable message. A 502 still reports a connection problem. The server remains authoritative. |
| 2 | Improve navigation from the result to the source in `report.js` and `editor.js`. Make a reported file and line selectable when they identify a loaded file. | Selecting `Authorization.jml:3` focuses line 3 in the specification. Selecting a Java witness location focuses the artifact. Ambiguous or unavailable files stay plain text. Enter and tap work at phone width. |
| 3 | Add a focused comparison view for paired cases and repair drafts in `report.js`. Compare the artifact and specification separately, including added and removed files. Use escaped, line-oriented text and keyboard navigation. | A user sees a changed JML precondition even if the Java file is unchanged. Cancel preserves the current request. Applying a repair edits only its target artifact and re-runs verification. |
| 4 | Expand guided editing to multiple artifact files and obligations in `workbench.js`. Show the active path, obligation ID and locator. Preserve inactive file bytes and explicit clause locations. | Switching files and JSON mode preserves the request. A mixed report exposes the deciding obligation and every individual status. Test Java overloads and both Rego spec files. |
| 5 | Make the test suite and dashboard easier to browse on narrow screens. Add text search and a row detail view. Keep recorded and newly run verdicts distinguishable and retain all exports. | A user can find a case by name or ID, inspect its reason and reopen it at 375 px without horizontal page scrolling. Empty, filtered and offline states explain what to do. |

## Usability study alongside engineering

When participants are available, observe three first-time users. Ask each to run the defective Java example, identify the failed clause, correct the method, run again and describe the scope. Repeat with a configuration example. Record the first point of confusion, time and assistance needed. Check whether all three can explain the difference between a proof and one checked instance. Use sample files only. Turn recurring confusion into a small copy or layout change and repeat the exercise.

## First-pass verification record

On 2026-12-18, 24 workbench tests passed. Chromium checks covered all 46 example requests, both editor modes, delayed results and help by pointer, keyboard and touch. The local verifier returned HTTP 200 for readiness. With isolated workbench storage, the live checks returned `VIOLATED` for the defective Java method, `PROVEN` for the corrected method, `INCONCLUSIVE` for the contradictory precondition, `VIOLATED` for the SQL bypass and `CHECKED_INSTANCE` for valid YAML. User observation, screen reader testing and live runs of the remaining corpus are still open.

## Verification and sign-off

1. From the project root run `python -m pytest tests/test_workbench_client.py tests/test_workbench_dashboard.py tests/test_workbench_repair.py -q` with the project dependencies available.
2. Use a disposable `KAI_WORKBENCH_DATA_DIR` and run `python -m uvicorn tools.workbench.server:app --host 127.0.0.1 --port 8080`. With Playwright and its Chromium installed, run `node tests/workbench_browser.cjs`. This test replays recorded responses and makes no claim about live solver readiness.
3. Check the UI at 375, 768, 1280 and 1600 px, light and dark, keyboard only and at 200% zoom. Hover, focus and tap help, dismiss with Escape, and move between modes. Delay a response, edit the input and confirm the old verdict cannot appear on the new input. Check long filenames and long failure reasons.
4. For live acceptance, start the project's verifier with its isolated workers. Check readiness in Capabilities. Run the two credit approval examples, a contradictory precondition, SQL bypass and a valid YAML file. Inspect the returned reports, including scope and replay status. Never infer a verdict from a filename, case label or HTTP success.
5. Report changed files, commands, pass/fail counts and limitations. Distinguish fixture-based UI coverage from live verification. Keep screenshots and logs free of user requests, tokens and private history.
