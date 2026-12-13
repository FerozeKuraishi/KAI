# Handoff M5-03 — Complete Core & Worker Test Coverage

- **Ticket:** `M5-03`
- **State:** `DONE`
- **Files Owned:**
  - `worker/runner.py` (streaming bounded pipe reader `_communicate_bounded`)
  - `tests/test_core.py`
  - `tests/test_m5_core_coverage.py`

## M1-02 / M5-03 Requirement-to-Test Mapping Table

| M1-02 / M5-03 Requirement | Named Automated Test(s) |
|---|---|
| 1. All 8×8 = 64 status pairs through precedence lattice & universal gate | `tests/test_core.py::test_every_status_pair_precedence_and_universal_gate` |
| 2. Mixed assurance (`deductive` + `instance_validation`) & warnings block universal pass | `tests/test_core.py::test_mixed_assurance_and_warnings_block_universal_pass` |
| 3. Supplied test-manifest flags (`complete_and_faithful` vs partial) | `tests/test_core.py::test_test_manifest_flags` |
| 4. Request path depth, JSON nesting depth, and payload size limits | `tests/test_core.py::test_request_path_duplicate_nesting_and_payload_limits`, `tests/test_review_hardening.py::test_stream_limit_stops_before_reading_remaining_body` |
| 5. Duplicate or unsafe paths (`..`, `\`, NUL, NFC/case collisions) & archive limits | `tests/test_core.py::test_request_path_duplicate_nesting_and_payload_limits`, `tests/test_m5_core_coverage.py::test_archive_input_file_count_and_byte_limits` |
| 6. Ephemeral scratch cleanup across consecutive runs | `tests/test_core.py::test_adapter_conformance_and_live_worker_failure_modes` |
| 7. Secret/token redaction & forbidden build-tool blocking (`mvn`, `gradle`, `bash`, `terraform`) | `tests/test_core.py::test_secret_redaction_and_forbidden_build_tools` |
| 8. Worker timeouts normalize to non-pass (`INCONCLUSIVE`) | `tests/test_core.py::test_adapter_conformance_and_live_worker_failure_modes` |
| 9. Missing tool binaries normalize to `ERROR` | `tests/test_core.py::test_adapter_conformance_and_live_worker_failure_modes` |
| 10. Streaming output byte cap (`max_output_bytes`) & truncation blocking `PROVEN` | `tests/test_m5_core_coverage.py::test_streaming_output_limit_caps_stdout_and_stderr_on_the_fly`, `tests/test_core.py::test_adapter_conformance_and_live_worker_failure_modes` |
| 11. Worker start failure (missing rootfs image / digest mismatch) | `tests/test_core.py::test_adapter_conformance_and_live_worker_failure_modes`, `tests/test_m5_core_coverage.py::test_runtime_rootfs_digest_enforcement_fails_closed_on_mismatch` |
| 12. Admission saturation (`HTTP 503` + `Retry-After`) | `tests/test_core.py::test_admission_saturation_and_responsiveness_during_work`, `tests/test_api_m1.py::test_http_bounded_instance_violation_precedence_and_503_saturation_recovery` |
| 13. Caller cancellation / disconnect cleanup | `tests/test_m5_core_coverage.py::test_cancelled_caller_releases_admission_slot` |
| 14. Killed workers (`SIGKILL`) & slot release after failure | `tests/test_m5_core_coverage.py::test_killed_worker_sigkill_normalizes_to_error_and_releases_slot` |
| 15. API `/health` responsiveness during active solver work | `tests/test_m5_core_coverage.py::test_http_health_remains_responsive_during_active_solver_work` |
