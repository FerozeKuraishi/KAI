# Handoff M5-05 — Bearer Authentication Test Matrix

- **Ticket:** `M5-05`
- **State:** `DONE`
- **Files Owned:**
  - `tests/test_auth_m5.py`
  - `src/kai_verifier/api.py` (verified constant-time `hmac.compare_digest`)

## Matrix Verified
- **When `KAI_API_TOKEN` is set:**
  - Missing `Authorization` header → `401 Unauthorized` + `WWW-Authenticate: Bearer` on `GET /v1/capabilities` and `POST /v1/verifications`
  - Wrong scheme (`Basic ...`, `Token ...`, bare `Bearer`) → `401 Unauthorized` + `WWW-Authenticate: Bearer`
  - Empty or wrong bearer token (`Bearer `, `Bearer wrong-token-value`) → `401 Unauthorized` + `WWW-Authenticate: Bearer`
  - Correct bearer token → `200 OK` on `GET /v1/capabilities` and `POST /v1/verifications` (`PROVEN`)
  - `GET /health` and `GET /ready` → `200 OK` without a token
- **When `KAI_API_TOKEN` is unset:**
  - `GET /v1/capabilities` and `POST /v1/verifications` succeed unauthenticated (`200 OK`)
- **Constant-time check:** `test_auth_implementation_uses_constant_time_hmac_compare_digest` confirms `hmac.compare_digest` in `src/kai_verifier/api.py`.
