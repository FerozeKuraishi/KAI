# Canonical Bundle Hashing Specification (`KAI-BUNDLE-V1`)

- **Version:** `KAI-BUNDLE-V1`
- **Status:** Frozen in M0-01; reused verbatim in M1–M4

## 1. Purpose

Every artifact bundle and specification bundle submitted to KAI must have an immutable, platform-independent cryptographic identity (`sha256:<64-lowercase-hex>`). Artifact bundles and specification bundles are hashed **separately**. Checkout conventions (`.gitattributes`) apply only to KAI's own repository files and must **never** normalize or rewrite submitted artifact or specification bytes.

## 2. Path Validation Rules

Each record in a bundle supplies a relative POSIX path string `p` and raw content bytes `c`. Before hashing, validate every path:

1. `p` must be a non-empty `str` encodable as valid UTF-8 with no NUL byte (`\x00`).
2. Backslashes (`\`), leading `/`, trailing `/`, drive prefixes (`C:` etc.), and empty segments (`//`) are rejected.
3. No path segment may equal `.` or `..`.
4. **Duplicate and Alias Rejection:**
   - Exact duplicate paths are rejected.
   - Unicode NFC-normalized path collisions (`unicodedata.normalize("NFC", p1) == unicodedata.normalize("NFC", p2)` for `p1 != p2`) are rejected as ambiguous aliases.
   - Case-folded ASCII/Unicode collisions (`p1.casefold() == p2.casefold()` for `p1 != p2`) are rejected so bundles cannot behave differently across case-sensitive (Linux) and case-insensitive (Windows/macOS) filesystems.

## 3. Binary Framing and Byte Order

Let the validated records be sorted in strictly ascending lexicographical order of their raw UTF-8 path byte sequences `path_bytes = p.encode("utf-8")`.

Construct the canonical byte stream using **network (big-endian) byte order** (`>`):

1. **Magic / Version Prefix (14 bytes):** ASCII literal `b"KAI-BUNDLE-V1\x00"`
2. **File Count (4 bytes):** `uint32_be(len(records))`
3. **For each sorted record `(path_bytes, content_bytes)`:**
   - **Path Byte Length (4 bytes):** `uint32_be(len(path_bytes))`
   - **Path Bytes (`len(path_bytes)` bytes):** `path_bytes`
   - **Content Byte Length (8 bytes):** `uint64_be(len(content_bytes))`
   - **Content Bytes (`len(content_bytes)` bytes):** exact unmodified `content_bytes`

Compute `SHA-256` over the framed byte stream and format the digest as:

```text
sha256:<lowercase-hex-64>
```

## 4. Properties and Request Identity

- **Exact Byte Preservation:** `CRLF` (`\r\n`) and `LF` (`\n`) produce distinct `content_bytes` and therefore distinct digests.
- **Order Invariance:** Reordering the input file list produces the exact same sorted record sequence and identical digest.
- **Boundary Separation:** Fixed-width big-endian length prefixes prevent concatenation ambiguity across file boundaries and filenames containing newlines or spaces.
- **Request Provenance Identity:** Request caching and provenance (M1/M4) combine `artifact_hash`, `spec_hash`, entrypoint, obligation IDs, formal assumptions, dependency digests, model semantics/bounds, effective engine flags, and worker/adapter version digests.
