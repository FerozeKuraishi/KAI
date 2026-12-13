# Handoff M5-07 — Declarative Per-Adapter Registration

- **Ticket:** `M5-07`
- **State:** `DONE`
- **Files Owned:**
  - `src/kai_verifier/registry.py`
  - `src/kai_verifier/adapters/{z3_constraints,openjml,sql,configuration,terraform,rego,orm_capture}/__init__.py`
  - `src/kai_verifier/readiness.py`
  - `tests/test_adapter_registration.py`

## Changes
1. Removed all manual per-adapter imports from `src/kai_verifier/registry.py`.
2. Each adapter subpackage now exports `ADAPTER_CLASS` and deterministic `REGISTRATION_ORDER` (`10`..`70`, default `100`), discovered automatically via `pkgutil.iter_modules` over `kai_verifier.adapters` plus optional Python entry points in group `kai_verifier.adapters`.
3. `GET /v1/capabilities` preserves the exact deterministic 7-capability sequence (`z3_constraints`, `openjml`, `sql`, `configuration`, `terraform`, `rego`, `orm_capture`).
4. `readiness.py` also reads optional `READINESS_REQUIREMENTS` from self-registered adapters while remaining fail-closed when requirements are undeclared.

## Acceptance Evidence
- `tests/test_adapter_registration.py`:
  - `test_default_seven_capabilities_register_in_deterministic_order`: PASS
  - `test_dummy_adapter_subpackage_registers_without_editing_registry`: PASS (adds `dummy_prover` subpackage at runtime with zero edits to `registry.py`)
  - `test_duplicate_capability_id_via_entry_point_is_rejected`: PASS (`ValueError` on duplicate `capability_id`)
