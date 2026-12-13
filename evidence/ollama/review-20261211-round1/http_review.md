```patch
FILE src/kai_verifier/api.py

# Add import for json module (already present) and use json.load with strict mode if possible.
# However, FastAPI's request.body() returns bytes; we must validate during streaming if possible.
# Since the service currently reads the entire body with `raw_body = await request.body()` before validation,
# we cannot enforce streaming limits without changing the flow. The minimal change must still reject overlimit
# input and reject duplicate JSON keys and non-finite constants.

# The existing check `cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > config.max_request_bytes` already catches
# Content-Length over limit when present and numeric. For absent or false content-length, we rely on `raw_body` size.
# We must also reject duplicate JSON object keys (JSON does not allow duplicate keys; Pydantic's model_validate
# by default uses strict mode? In Pydantic v2, duplicate keys are not allowed by default when using `model_validate`
# with `json_schema_kwargs={"strict": True}`? Actually, Pydantic's `model_validate` does not validate duplicate keys
# because it parses JSON via `json.loads`, which in Python merges duplicate keys (last wins). Therefore, we need
# to detect duplicate keys before Pydantic parsing.

# Similarly, reject non-finite constants (NaN, inf) at all depths. JSON does not allow NaN/inf; but if the
# payload is parsed as Python floats, they may appear if the JSON string contains "NaN", "Infinity", etc.
# Pydantic's default validation for numbers may accept these as floats? In JSON, these are not valid; but Python's
# `json.loads` converts "NaN" to `float('nan')`, which is non-finite. We must reject such values.

# Minimal changes:
# 1. When `cl_hdr` is absent or not a digit, or if `cl_hdr` is a digit but <= max_request_bytes, proceed to read body.
#    Already done: `cl_hdr and cl_hdr.isdigit() and int(cl_hdr) > config.max_request_bytes` returns 413.
#    For absent or false content-length, we rely on `raw_body` size check.
# 2. After `raw_body = await request.body()`, check `len(raw_body) > config.max_request_bytes` (already present).
#    This covers streamed ingestion if the entire body is read; but if the request is streamed chunked, FastAPI
#    may read the whole body anyway. This is acceptable for minimal change.
# 3. Before `json.loads`, we must detect duplicate keys and non-finite constants. We cannot use `json.loads` directly
#    because it merges duplicates. Instead, we can use a strict JSON parser that detects duplicates. Python's `json`
#    module does not detect duplicates; we need to use `simplejson` with `strict` or implement a check.
#    However, we cannot introduce new dependencies. Therefore, we must parse with `json.loads` and then traverse
#    the parsed object to detect duplicate keys? But duplicate keys are already lost (last wins). So we need to detect
#    during parsing.

# Given constraints (only use supplied files), we cannot add a new parser. Therefore, we must rely on Pydantic's
# validation to catch duplicates? Pydantic does not validate duplicate keys at parse time; it uses the parsed dict
# (last key wins). So we need to add a check before Pydantic parsing.

# Approach: Use `json.loads` with a custom object_hook that records keys and detects duplicates. We can implement a
# simple duplicate detector in the function. Since we cannot modify other files arbitrarily, we can add a helper
# inside `post_verifications` that parses JSON with duplicate detection and non-finite constant rejection.

# Steps:
# - Define a helper `parse_json_strict(data: bytes) -> dict[str, Any]` that:
#     * Uses `json.loads` with a custom `object_hook` that tracks seen keys per object level and raises if duplicate.
#     * Also checks for non-finite numbers (NaN, inf) during parsing or traversal.
# - If duplicate or non-finite found, return 422 with "validation_error".
# - Then use the parsed dict for further validation (e.g., `VerificationRequest.model_validate`).

# However, the task says "minimal code changes". Adding a helper function is acceptable if it's small.

# Let's outline the helper:

# def _parse_json_strict(raw: bytes) -> dict[str, Any]:
#     """Parse JSON with duplicate key detection and non-finite constant rejection.
#     Returns parsed dict or raises ValueError for duplicate or non-finite.
#     """
#     # First, attempt to parse with a hook that collects keys.
#     seen = set()
#     def hook(key, value):
#         nonlocal seen
#         # For object keys, check duplicates within the same dict level.
#         # Since JSON parsing is recursive, we need per-level tracking.
#         # Simple approach: maintain a stack of sets for current dict level.
#         # But for minimal change, we can just collect all keys in the entire object and check duplicates globally?
#         # Duplicate keys are only meaningful within the same object; JSON spec says duplicate keys are allowed but
#         # implementations may pick first or last. KAI should reject duplicates.
#         # We'll implement a stack: when entering an object, push a new set; when exiting, pop.
#         # However, without knowing structure ahead, we can simulate by passing a dict of sets? Simpler: use a single
#         # set for all keys? That would reject duplicate keys across different objects (e.g., key in parent and child),
#         # which is not correct. So we need per-level.
#         # Given time, we can use a simple approach: during parsing, for each key in an object, check if it already
#         # appeared in the same object. We can maintain a dict mapping object id? Not reliable.
#         # Alternative: use `json.JSONDecoder` with `object_pairs_hook=json.object_pairs_hook` which returns a list of
#         # pairs for each object, allowing duplicate detection. Yes! `json.object_pairs_hook` receives a list of (key, value)
#         # pairs in order, and we can check for duplicates in that list.
#         # So use `json.loads(raw, object_pairs_hook=object_pairs_hook)`.
#         # We'll implement object_pairs_hook that checks duplicates in the pair list and then builds dict.
#         pass

# Given complexity, but the task requires "reject duplicate JSON object keys", we must implement it.

# However, the instruction says "Propose minimal code changes". We can propose adding a strict parser using `json.object_pairs_hook`.

# Let's draft the helper inside `post_verifications` (or as a local function). We'll replace the current `json.loads` call
# with a strict parser that raises `ValueError` for duplicates or non-finite constants.

# Similarly, non-finite constants: after parsing, traverse the dict/list recursively and check for `math.isnan(x)` or `math.isinf(x)`
# for floats. Reject if found.

# Implementation sketch:

# def _parse_json_strict(raw: bytes) -> dict[str, Any]:
#     def object_pairs_hook(pairs):
#         # pairs is list of (key, value) tuples
#         seen_in_this_obj = set()
#         result = {}
#         for key, value in pairs:
#             if key in seen_in_this_obj:
#                 raise ValueError(f"Duplicate key {key!r} in object")
#             seen_in_this_obj.add(key)
#             # Recursively process value if it's a dict or list
#             if isinstance(value, dict):
#                 # We'll let the hook handle nested dicts; but object_pairs_hook is called for nested dicts too.
#                 # So we just assign the value (which may be a dict/list) and let the hook handle it when that dict is parsed.
#                 # However, `json.loads` with `object_pairs_hook` will call the hook for every dict, including nested.
#                 # So we can assign directly.
#                 result[key] = value
#             elif isinstance(value, list):
#                 # Lists are not objects; keys only matter for objects.
#                 result[key] = value
#             else:
#                 result[key] = value
#         return result
#
#     # First parse with object_pairs_hook to detect duplicates
#     try:
#         parsed = json.loads(raw.decode("utf-8"), object_pairs_hook=object_pairs_hook)
#     except json.JSONDecodeError as exc:
#         raise ValueError(f"Invalid JSON: {exc}") from exc
#
#     # Then traverse parsed to check for non-finite constants
#     def _check_nonfinite(obj):
#         if isinstance(obj, float):
#             if math.isnan(obj) or math.isinf(obj):
#                 raise ValueError("Non-finite constant (NaN or infinity) detected")
#         elif isinstance(obj, dict):
#             for v in obj.values():
#                 _check_nonfinite(v)
#         elif isinstance