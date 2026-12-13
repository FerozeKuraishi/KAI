# Handoff M5-04 — Provenance Cache Key v2 Specification & Dimension Tests

- **Ticket:** `M5-04`
- **State:** `DONE`
- **Files Owned:**
  - `docs/contracts/cache-key.md`
  - `src/kai_verifier/cache.py`
  - `tests/test_cache_key_v2.py`

## Dimensions Added in `KAI-CACHE-V2` Over `KAI-CACHE-V1`
1. `specification.supplied_by` (prevents cache hit echoing stale specification supplier attribution)
2. `specification.id` and `specification.format`
3. `artifact.kind` and `artifact.entrypoint`
4. `obligations[].description` and ordered `obligations[].locator` (`file`, `line`, `clause_kind`)
5. `scope.entrypoint`
6. `scope.descriptive_assumptions` (in exact request order, matching echoed report fields)
7. `scope.requires_unformalized_assumptions`
8. `scope.unverified_dependencies` (in exact request order rather than sorted, matching echoed report fields)
9. `scope.test_manifest` (`manifest_id`, `obligation_ids`, `complete_and_faithful`)
10. Full capability `semantics`, `bounds`, `effective_options` (`capability_id`, `engine`), and `toolchain` (`engine_version`, `adapter_version`, `worker_image_id`, `worker_rootfs_digest`)

## Acceptance Evidence
- `tests/test_cache_key_v2.py` (`32` passing tests):
  - `test_each_request_dimension_changes_the_key` (18 request dimensions mutated one at a time)
  - `test_dependency_order_is_keyed_because_reports_echo_it`
  - `test_documented_dimensions_cover_every_request_field` (guard failing if any future `VerificationRequest` field is omitted from `docs/contracts/cache-key.md`)
  - `test_each_toolchain_dimension_changes_the_key` (6 toolchain fields)
  - `test_semantics_and_bounds_change_the_key`
  - `test_http_cache_attribution_miss_hit_miss_and_disk_restart` (`MISS -> HIT -> MISS` across supplier/descriptive-assumption edits and across fresh disk-cache instance restart)
