"""Canonical KAI-BUNDLE-V1 bundle hashing implementation (M0-01, reused in M1+).

Implements docs/contracts/bundle-hashing.md verbatim.
"""
from __future__ import annotations

import hashlib
import json
import struct
import sys
import unicodedata
from pathlib import Path
from typing import Iterable, Mapping, Sequence, Tuple, Union

MAGIC_PREFIX = b"KAI-BUNDLE-V1\x00"


class BundleValidationError(ValueError):
    """Raised when a bundle contains unsafe, duplicate, or ambiguous paths."""


def validate_posix_relpath(path: str) -> bytes:
    if not isinstance(path, str) or not path:
        raise BundleValidationError("Bundle file path must be a non-empty string")
    if "\x00" in path:
        raise BundleValidationError(f"NUL byte prohibited in path: {path!r}")
    if "\\" in path:
        raise BundleValidationError(f"Backslash prohibited in POSIX bundle path: {path!r}")
    if path.startswith("/") or path.endswith("/"):
        raise BundleValidationError(f"Leading or trailing slash prohibited: {path!r}")
    if ":" in path.split("/")[0]:
        raise BundleValidationError(f"Drive or scheme prefix prohibited: {path!r}")

    segments = path.split("/")
    for seg in segments:
        if seg == "":
            raise BundleValidationError(f"Empty path segment prohibited: {path!r}")
        if seg in (".", ".."):
            raise BundleValidationError(f"Traversal or dot segment prohibited: {path!r}")

    try:
        return path.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise BundleValidationError(f"Invalid UTF-8 in path: {path!r}") from exc


def compute_bundle_hash(
    files: Union[Mapping[str, bytes], Iterable[Tuple[str, bytes]]],
) -> str:
    items: Sequence[Tuple[str, bytes]]
    if isinstance(files, Mapping):
        items = list(files.items())
    else:
        items = list(files)

    seen_exact: set[str] = set()
    seen_nfc: dict[str, str] = {}
    seen_casefold: dict[str, str] = {}
    encoded_records: list[Tuple[bytes, bytes]] = []

    for rel_path, content in items:
        if not isinstance(content, (bytes, bytearray, memoryview)):
            raise BundleValidationError(
                f"Content for {rel_path!r} must be raw bytes, got {type(content).__name__}"
            )
        path_bytes = validate_posix_relpath(rel_path)

        if rel_path in seen_exact:
            raise BundleValidationError(f"Duplicate path in bundle: {rel_path!r}")
        seen_exact.add(rel_path)

        nfc = unicodedata.normalize("NFC", rel_path)
        if nfc in seen_nfc:
            raise BundleValidationError(
                f"Ambiguous Unicode NFC alias between {seen_nfc[nfc]!r} and {rel_path!r}"
            )
        seen_nfc[nfc] = rel_path

        folded = unicodedata.normalize("NFC", rel_path).casefold()
        if folded in seen_casefold:
            raise BundleValidationError(
                f"Ambiguous case-insensitive alias between {seen_casefold[folded]!r} and {rel_path!r}"
            )
        seen_casefold[folded] = rel_path

        encoded_records.append((path_bytes, bytes(content)))

    encoded_records.sort(key=lambda rec: rec[0])

    hasher = hashlib.sha256()
    hasher.update(MAGIC_PREFIX)
    hasher.update(struct.pack(">I", len(encoded_records)))
    for path_bytes, content_bytes in encoded_records:
        hasher.update(struct.pack(">I", len(path_bytes)))
        hasher.update(path_bytes)
        hasher.update(struct.pack(">Q", len(content_bytes)))
        hasher.update(content_bytes)

    return f"sha256:{hasher.hexdigest()}"


def compute_directory_bundle_hash(root: Path) -> str:
    root = root.resolve()
    if not root.is_dir():
        raise BundleValidationError(f"Directory does not exist: {root}")
    records: list[Tuple[str, bytes]] = []
    for p in sorted(root.rglob("*")):
        if p.is_file():
            rel = p.relative_to(root).as_posix()
            records.append((rel, p.read_bytes()))
    return compute_bundle_hash(records)


def run_self_tests() -> dict:
    lf_hash = compute_bundle_hash([("Authorization.jml", b"line1\nline2\n")])
    crlf_hash = compute_bundle_hash([("Authorization.jml", b"line1\r\nline2\r\n")])
    assert lf_hash != crlf_hash, "CRLF and LF hashes must differ"

    order_a = compute_bundle_hash([("b.txt", b"2"), ("a.txt", b"1")])
    order_b = compute_bundle_hash([("a.txt", b"1"), ("b.txt", b"2")])
    assert order_a == order_b, "Reordered file inputs must produce identical hash"

    unicode_hash = compute_bundle_hash([("specs/λ_prop_解.txt", "∀x: x >= 0\n".encode("utf-8"))])

    rejected: list[str] = []
    bad_cases = [
        [("../escape.txt", b"x")],
        [("/abs.txt", b"x")],
        [("a\\b.txt", b"x")],
        [("dup.txt", b"1"), ("dup.txt", b"2")],
        [("Auth.java", b"1"), ("auth.java", b"2")],
        [("e\u0301.txt", b"1"), ("\u00e9.txt", b"2")],
    ]
    for case in bad_cases:
        try:
            compute_bundle_hash(case)
            raise AssertionError(f"Expected rejection for {case!r}")
        except BundleValidationError as exc:
            rejected.append(str(exc))

    return {
        "version": "KAI-BUNDLE-V1",
        "platform": sys.platform,
        "python": sys.version.split()[0],
        "lf_hash": lf_hash,
        "crlf_hash": crlf_hash,
        "reordered_hash": order_a,
        "unicode_hash": unicode_hash,
        "rejected_count": len(rejected),
    }


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "--self-test":
        print(json.dumps(run_self_tests(), indent=2))
    elif len(sys.argv) == 2:
        print(compute_directory_bundle_hash(Path(sys.argv[1])))
    else:
        print("Usage: python bundle_hash.py [--self-test | <directory>]", file=sys.stderr)
        sys.exit(2)
