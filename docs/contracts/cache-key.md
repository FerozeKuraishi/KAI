# KAI provenance cache key (`KAI-CACHE-V2`)

- **Status:** Draft for M5-04 review. Replaces the implicit `KAI-CACHE-V1` key from M4-01.
- **Code:** `compute_provenance_cache_key` and `request_cache_dimensions` in [`src/kai_verifier/cache.py`](../../src/kai_verifier/cache.py)
- **Tests:** [`tests/test_cache_key_v2.py`](../../tests/test_cache_key_v2.py)

A cached report is returned only when every dimension below is identical. The key is the SHA-256 of the canonical JSON (sorted keys, no whitespace) of an envelope holding these values.

## Why V2

A cached report echoes request fields. Under V1 the specification supplier, descriptive assumptions, obligation descriptions and scope entrypoint were not in the key, and dependency names were sorted while reports list them in request order. Two requests differing only in those fields shared a key, so a cache hit could return a report naming the wrong supplier or assumptions. V2 keys the whole validated request instead of a hand-picked subset, so a field added to the request later is keyed without a code change. V1 entries are never reused, because the schema name is part of the key.

## Dimensions

Request dimensions come from the validated request, in request order. Bundle files are replaced by their `KAI-BUNDLE-V1` hash ([bundle-hashing.md](bundle-hashing.md)).

| Dimension | Source |
|---|---|
| `cache_schema` | Constant `KAI-CACHE-V2` |
| `contract_version` | Request |
| `artifact.kind`, `artifact.entrypoint` | Request |
| `artifact.bundle_hash` | Hash of artifact files |
| `specification.id`, `specification.format`, `specification.supplied_by` | Request |
| `specification.bundle_hash` | Hash of specification files |
| `obligations[]`: `id`, `description`, `locator` (`file`, `line`, `clause_kind`) | Request, in order |
| `scope.entrypoint` | Request |
| `scope.formal_assumptions`, `scope.descriptive_assumptions` | Request, in order |
| `scope.requires_unformalized_assumptions` | Request |
| `scope.unverified_dependencies` | Request, in order |
| `scope.test_manifest` (`manifest_id`, `obligation_ids`, `complete_and_faithful`) | Request |
| `options.engine`, `options.timeout_ms`, `options.max_counterexamples_per_obligation` | Request |
| `semantics`, `bounds` | Capability declaration |
| `effective_options.capability_id`, `effective_options.engine` | Capability declaration |
| `toolchain.engine_version`, `toolchain.adapter_version` | Capability declaration |
| `toolchain.worker_image_id`, `toolchain.worker_rootfs_digest` | Capability declaration |

## What is not cached

Reports whose evidence records a timeout, whose overall status is `ERROR`, or that contain any `ERROR` result are never stored. A cache hit is marked with `X-KAI-Cache: HIT` and `evidence.extra.cache_hit = true`.

## Tests

`test_each_request_dimension_changes_the_key` changes one request dimension at a time. `test_each_toolchain_dimension_changes_the_key` and `test_semantics_and_bounds_change_the_key` cover the capability dimensions. `test_documented_dimensions_cover_every_request_field` fails when the request model gains a field that has no documented dimension. `test_http_cache_attribution_miss_hit_miss_and_disk_restart` runs the M5-04 acceptance sequence over HTTP for the supplier and the descriptive assumptions, then repeats the lookups from a new process on the same disk cache.
