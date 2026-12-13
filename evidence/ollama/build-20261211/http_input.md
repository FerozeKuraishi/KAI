```python
import json
from io import BytesIO

def read_and_decode_json(request, max_request_bytes):
    raw_body = await request.body()
    if len(raw_body) > max_request_bytes:
        return JSONResponse(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            content={
                "error": "payload_too_large",
                "detail": f"Request body size {len(raw_body)} exceeds limit {max_request_bytes}",
            },
        )

    def object_hook(obj):
        if len(obj) != len(set(obj)):
            raise ValueError("Duplicate object keys are not allowed")
        return obj

    def parse_constant(c):
        if c in ("NaN", "Infinity", "-Infinity"):
            raise ValueError(f"Non-finite constant {c} is not allowed")
        return c

    def scan_once(string, idx):
        try:
            return json.decoder.scan_once(string, idx)
        except json.decoder.JSONDecodeError as e:
            if e.msg == "Out of range float values are not JSON compliant":
                raise ValueError("Floating point overflow is not allowed")
            raise

    decoder = json.JSONDecoder(
        object_hook=object_hook,
        parse_constant=parse_constant,
        scan_once=scan_once,
    )

    try:
        parsed_json = decoder.decode(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"error": "invalid_json", "detail": str(exc)},
        )

    return parsed_json
```