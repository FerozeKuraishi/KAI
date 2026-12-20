# Container rebuild: 2026-12-13 (after M5, commit c184c8a)

`kai-verifier:dev` image `0bad6e218090` was rebuilt from WSL with:

```bash
docker build --build-context kai-build="$HOME/.cache/kai-build" -t kai-verifier:dev .
```

Log: [`build.log`](build.log) (`BUILD_EXIT=0`).

## Worker images

- All four pinned inputs passed `sha256sum -c`.
- Both worker images were rebuilt from scratch and gave the same digests as the two builds on 2026-12-12 ([`digest_check.txt`](digest_check.txt)):
  - `rootfs-m0-v1` `sha256:3752c8a1a46aef43752ede2a39295a412a2d8cc288db998acf7a0b7b5a75fb2a`
  - `rootfs-m2-v1` `sha256:108253270997a24ab298f8ba219c931ea5e0f4916215079ad126daaf4e1d8917`
- Because the result was identical, Docker reused the existing `/opt/kai-worker` layer.
- The digests still differ from `worker/image-lock.json`, which holds the M0–M4 digests until a reviewer approves a re-pin.

## Checks

| Check | Result |
|---|---|
| `/ready` with `--security-opt seccomp=unconfined` | 200, `READY`, no capabilities missing ([`ready_18010.json`](ready_18010.json)) |
| `/ready` without it | 503, every capability not ready ([`ready_18011.json`](ready_18011.json)) |
| Test suite inside the image | 122 tests, exit 0 ([`pytest_in_container.txt`](pytest_in_container.txt)) |
| Review cases | empty-string tenant bypass `VIOLATED`, CTE `UNSUPPORTED`, missing Java method `INCONCLUSIVE` ([`review-cases/`](review-cases/)) |
| `KAI_ENFORCE_ROOTFS_DIGEST=1` | 503, and a verification returns `ERROR` ([`ready_18012.json`](ready_18012.json), [`enforced_z3_case.json`](enforced_z3_case.json)); fixed below |

## Fix: digest enforcement inside the container

**Before the fix (image `0bad6e218090`).**

- With `KAI_ENFORCE_ROOTFS_DIGEST=1`, every worker start failed with `PermissionError: [Errno 13] Permission denied: '/opt/kai-worker/rootfs-m0-v1/etc/.pwd.lock'`.
- The cause: the service runs as uid 10001, but the worker images held a few root-only files from the Ubuntu base (`etc/shadow`, `etc/gshadow`, `etc/.pwd.lock`). The digest check hashes every file, so it could not finish.
- It failed closed: `/ready` returned 503 and verifications returned `ERROR`, never `PROVEN`.

**Change.** `docker/build_worker_rootfs.sh` now runs `chmod -R a+rX` on the whole worker image, not only its `/opt`.

- Files become readable, not writable.
- The KAI-ROOTFS-V1 digest covers paths and contents but not modes, so the digests did not change.

**After the fix (image `0657853f31f0`).** Log: [`build-readable.log`](build-readable.log) (`BUILD_EXIT=0`).

- All four inputs passed `sha256sum -c` again.
- Both worker images were rebuilt with the same digests as above.
- Every regular file under `/opt/kai-worker` is readable by uid 10001.
- `find ! -readable` still lists 94 paths. All are symlinks whose targets are not in the minimal base, for example `usr/share/locale/*/LC_TIME/coreutils.mo`. The digest records a symlink's target text and never follows it.

| Check (`KAI_ENFORCE_ROOTFS_DIGEST=1` unless noted) | Result |
|---|---|
| `/ready` | 200 ([`ready_enforced_18013.json`](ready_enforced_18013.json)) |
| `/ready` without enforcement | 200 ([`ready_default_18014.json`](ready_default_18014.json)) |
| Z3 case `dev_z3_01_auth_ok` | `PROVEN`, worker digest `sha256:3752c8a1…` ([`enforced_z3_case_fixed.json`](enforced_z3_case_fixed.json)) |
| Review cases | `VIOLATED`, `UNSUPPORTED`, `INCONCLUSIVE`, as before ([`review-cases-enforced/`](review-cases-enforced/)) |
| Test suite inside the image | 122 passed, exit 0 ([`pytest_in_container_enforced.txt`](pytest_in_container_enforced.txt)) |

The other files in this folder (`build.log`, `ready_18010.json` to `ready_18012.json`, `enforced_z3_case.json`, `pytest_in_container.txt`, `review-cases/`) record the image before the fix.
