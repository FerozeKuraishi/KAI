#!/usr/bin/env python3
"""Compute the KAI-ROOTFS-V1 content digest of a worker rootfs directory.

Same algorithm as the inline digest in worker/build_rootfs.sh: every regular file and
symlink outside the runtime mount points, keyed by its relative path, in byte order.

Usage: python3 worker/rootfs_digest.py <rootfs-dir>
"""
from __future__ import annotations

import hashlib
import os
import sys

SKIPPED_DIRS = {".oldroot", "proc", "tmp", "dev", "work", "work/in", "work/scratch"}


def rootfs_digest(rootfs: str) -> str:
    h = hashlib.sha256()
    h.update(b"KAI-ROOTFS-V1\x00")
    entries: list[tuple[str, bytes]] = []
    for dirpath, dirnames, filenames in os.walk(rootfs):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, rootfs).replace("\\", "/")
        if rel_dir in SKIPPED_DIRS:
            dirnames[:] = []
            continue
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, rootfs).replace("\\", "/")
            if os.path.islink(full):
                entries.append((rel, b"SYMLINK:" + os.readlink(full).encode("utf-8")))
            elif os.path.isfile(full):
                with open(full, "rb") as f:
                    entries.append((rel, hashlib.sha256(f.read()).digest()))
    entries.sort(key=lambda x: x[0].encode("utf-8"))
    for rel, digest in entries:
        rb = rel.encode("utf-8")
        h.update(len(rb).to_bytes(4, "big") + rb + digest)
    return "sha256:" + h.hexdigest()


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    print(rootfs_digest(sys.argv[1]))
