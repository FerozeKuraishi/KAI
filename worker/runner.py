"""Trusted isolated worker launcher for KAI (M0-01, hardened in M5-01 / M5-03 / M5-06).

Executes verification tools inside an ephemeral WSL2/Linux user/mount/network/PID/IPC/UTS
namespace pivoting into the read-only digest-pinned Ubuntu 24.04 worker rootfs.

Key guarantees:
- No host directory bind mounts into the worker; inputs are tar-streamed via stdin
  into a size-bounded tmpfs /work/in and remounted read-only (ro,noexec,nosuid,nodev).
- Rootfs is bind-mounted read-only and entered via pivot_root with old host root unmounted.
- Optional runtime rootfs digest enforcement (`KAI_ENFORCE_ROOTFS_DIGEST=1`) verifies the
  on-disk `KAI-ROOTFS-V1` content digest against `worker/image-lock.json` before spawning.
- Network namespace has no external interfaces and loopback down (offline execution).
- Scratch space (/tmp and /work/scratch) is bounded noexec,nosuid,nodev tmpfs.
- All Linux capabilities (effective, permitted, inheritable, bounding) are dropped and
  PR_SET_NO_NEW_PRIVS is enforced before invoking the target argv array (no shell interpolation).
- Streams stdout/stderr pipes with a hard byte cap (`max_output_bytes`) so runaway worker output
  is truncated on-the-fly without unbounded memory buffering.
"""
from __future__ import annotations

import base64
import functools
import io
import json
import os
import subprocess
import sys
import tarfile
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import BinaryIO, Mapping, Sequence

from worker.bundle_hash import BundleValidationError, compute_bundle_hash, validate_posix_relpath
from worker.rootfs_digest import rootfs_digest as compute_rootfs_digest

WORKER_DIR = Path(__file__).resolve().parent
IMAGE_LOCK_PATH = WORKER_DIR / "image-lock.json"

WORKER_PYTHON = "/opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12"
WORKER_OPENJML = "/opt/openjml/openjml"
_PIPE_CHUNK_BYTES = 16_384


@dataclass(frozen=True)
class WorkerLimits:
    wall_timeout_sec: float = 30.0
    cpu_time_sec: int = 30
    address_space_mb: int = 3584
    jvm_heap_mb: int = 768
    max_pids: int = 256
    max_file_mb: int = 32
    scratch_tmpfs_mb: int = 64
    input_tmpfs_mb: int = 32
    max_input_bytes: int = 8 * 1024 * 1024
    max_input_files: int = 128
    max_output_bytes: int = 262_144


@dataclass
class WorkerResult:
    argv: list[str]
    input_bundle_hash: str
    image_id: str
    rootfs_digest: str
    exit_code: int
    timed_out: bool
    stdout: str
    stderr: str
    stdout_truncated: bool
    stderr_truncated: bool
    elapsed_ms: int
    limits: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def load_image_lock() -> dict:
    if not IMAGE_LOCK_PATH.is_file():
        raise RuntimeError(f"Missing worker image lockfile: {IMAGE_LOCK_PATH}")
    return json.loads(IMAGE_LOCK_PATH.read_text(encoding="utf-8"))


def build_input_tar_bytes(
    files: Mapping[str, bytes],
    limits: WorkerLimits,
) -> tuple[bytes, str]:
    if len(files) > limits.max_input_files:
        raise BundleValidationError(
            f"Input file count {len(files)} exceeds limit {limits.max_input_files}"
        )
    total_bytes = 0
    for rel_path, content in files.items():
        validate_posix_relpath(rel_path)
        total_bytes += len(content)
        if total_bytes > limits.max_input_bytes:
            raise BundleValidationError(
                f"Input bundle size {total_bytes} exceeds limit {limits.max_input_bytes}"
            )

    bundle_hash = compute_bundle_hash(files)

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for rel_path in sorted(files.keys()):
            raw = bytes(files[rel_path])
            info = tarfile.TarInfo(name=rel_path)
            info.size = len(raw)
            info.mode = 0o444
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            info.mtime = 0
            tf.addfile(info, io.BytesIO(raw))
    return buf.getvalue(), bundle_hash


@functools.lru_cache(maxsize=4)
def _resolve_wsl_default_home(distro: str) -> str:
    proc = subprocess.run(
        ["wsl.exe", "-d", distro, "--exec", "sh", "-c", 'printf "%s" "$HOME"'],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    candidate = proc.stdout.strip()
    if proc.returncode == 0 and candidate.startswith("/") and not any(c in candidate for c in "\x00\n"):
        return candidate
    raise RuntimeError(
        f"Could not query WSL HOME for distro {distro!r} (set KAI_WSL_HOME explicitly): {proc.stderr.strip()}"
    )


def _resolve_launcher_home() -> str:
    if sys.platform == "win32":
        explicit = os.environ.get("KAI_WSL_HOME")
        if explicit:
            launcher_home = explicit
        else:
            distro = os.environ.get("KAI_WSL_DISTRO", "Ubuntu")
            launcher_home = _resolve_wsl_default_home(distro)
    else:
        launcher_home = os.environ.get("HOME") or "/"
    if not launcher_home.startswith("/") or any(c in launcher_home for c in "\x00\n"):
        raise ValueError(f"Worker HOME must be an absolute Linux path: {launcher_home!r}")
    return launcher_home


def _resolve_linux_rootfs_dir(image_id: str) -> str:
    worker_base = os.environ.get("KAI_WORKER_BASE")
    if worker_base:
        if not worker_base.startswith("/") or any(c in worker_base for c in "\x00\n"):
            raise ValueError(f"KAI_WORKER_BASE must be an absolute Linux path: {worker_base!r}")
        return f"{worker_base.rstrip('/')}/{image_id}"
    return f"{_resolve_launcher_home().rstrip('/')}/.local/share/kai-worker/{image_id}"


def verify_installed_rootfs_digest(image_id: str, expected_digest: str) -> tuple[bool, str]:
    """Compute the on-disk KAI-ROOTFS-V1 digest of `image_id` and compare with `expected_digest`."""
    rootfs_dir = _resolve_linux_rootfs_dir(image_id)
    if sys.platform == "win32":
        distro = os.environ.get("KAI_WSL_DISTRO", "Ubuntu")
        script = Path(WORKER_DIR / "rootfs_digest.py").read_text(encoding="utf-8")
        proc = subprocess.run(
            ["wsl.exe", "-d", distro, "--exec", "python3", "-c", script, rootfs_dir],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            return False, f"error:{proc.stderr.strip() or proc.returncode}"
        actual = proc.stdout.strip()
    else:
        if not os.path.isdir(rootfs_dir):
            return False, f"missing:{rootfs_dir}"
        actual = compute_rootfs_digest(rootfs_dir)
    return actual == expected_digest, actual


_INNER_SANDBOX_SCRIPT = r"""
set -euo pipefail
ROOTFS="${KAI_WORKER_BASE:-${HOME}/.local/share/kai-worker}/${KAI_IMAGE_ID}"
if [ ! -d "${ROOTFS}/opt/openjml" ]; then
  echo "Worker rootfs not found at ${ROOTFS}" >&2
  exit 126
fi

mount --bind -o ro "${ROOTFS}" "${ROOTFS}"
mount -t proc proc "${ROOTFS}/proc"
mount -t tmpfs -o size=1M,mode=0755,noexec,nosuid tmpfs "${ROOTFS}/dev"
for d in null zero random urandom; do
  touch "${ROOTFS}/dev/${d}"
  mount --bind "/dev/${d}" "${ROOTFS}/dev/${d}"
done
mount -t tmpfs -o "size=${KAI_SCRATCH_MB}M,mode=1777,noexec,nosuid,nodev" tmpfs "${ROOTFS}/tmp"
mount -t tmpfs -o "size=${KAI_SCRATCH_MB}M,mode=0700,noexec,nosuid,nodev" tmpfs "${ROOTFS}/work/scratch"
mount -t tmpfs -o "size=${KAI_INPUT_MB}M,mode=0755,noexec,nosuid,nodev" tmpfs "${ROOTFS}/work/in"

# Unpack immutable tar stream from stdin before remounting /work/in read-only
if [ "${KAI_HAS_TAR}" = "1" ]; then
  tar --no-same-owner --no-same-permissions -xf - -C "${ROOTFS}/work/in"
fi
mount --bind "${ROOTFS}/work/in" "${ROOTFS}/work/in"
mount -o remount,bind,ro,noexec,nosuid,nodev "${ROOTFS}/work/in"

cd "${ROOTFS}"
pivot_root . .oldroot
umount -l /.oldroot

export PATH="/opt/openjml:/usr/bin:/bin"
export PYTHONPATH="/opt/pylibs"
export HOME="/work/scratch"
export TMPDIR="/tmp"
export PYTHONDONTWRITEBYTECODE="1"
export JAVA_TOOL_OPTIONS="-Xmx${KAI_JVM_HEAP_MB}m -XX:MaxMetaspaceSize=192m -XX:CompressedClassSpaceSize=64m -XX:ReservedCodeCacheSize=48m"

cd /work/scratch

AS_BYTES=$(( KAI_AS_MB * 1024 * 1024 ))
FSIZE_BYTES=$(( KAI_FSIZE_MB * 1024 * 1024 ))

exec prlimit \
  --cpu="${KAI_CPU_SEC}" \
  --as="${AS_BYTES}" \
  --nproc="${KAI_MAX_PIDS}" \
  --fsize="${FSIZE_BYTES}" \
  --core=0 \
  -- setpriv --no-new-privs --inh-caps=-all --bounding-set=-all \
  /opt/uv-python/cpython-3.12.8-linux-x86_64-gnu/bin/python3.12 -c '
import base64, ctypes, json, os, sys

class CapHeader(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("pid", ctypes.c_int)]

class CapData(ctypes.Structure):
    _fields_ = [("effective", ctypes.c_uint32), ("permitted", ctypes.c_uint32), ("inheritable", ctypes.c_uint32)]

libc = ctypes.CDLL("libc.so.6", use_errno=True)
hdr = CapHeader(0x20080522, 0)
data = (CapData * 2)(CapData(0, 0, 0), CapData(0, 0, 0))
if libc.capset(ctypes.byref(hdr), ctypes.byref(data)) != 0:
    err = ctypes.get_errno()
    sys.stderr.write(f"capset failed: errno={err}\n")
    sys.exit(126)

argv = json.loads(base64.b64decode(os.environ["KAI_ARGV_B64"]).decode("utf-8"))
for k in list(os.environ.keys()):
    if k.startswith("KAI_"):
        del os.environ[k]
os.close(0)
os.open("/dev/null", os.O_RDONLY)
pid = os.fork()
if pid == 0:
    os.execvp(argv[0], argv)

import signal
def _handle_term(signum, frame):
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    os._exit(124)

signal.signal(signal.SIGTERM, _handle_term)
_, st = os.waitpid(pid, 0)
if os.WIFSIGNALED(st):
    sys.exit(128 + os.WTERMSIG(st))
sys.exit(os.WEXITSTATUS(st))
'
"""


def _build_launcher_command(
    argv: Sequence[str],
    image_id: str,
    has_tar: bool,
    limits: WorkerLimits,
) -> list[str]:
    argv_b64 = base64.b64encode(json.dumps(list(argv)).encode("utf-8")).decode("ascii")
    wall_ceil = max(1, int(round(limits.wall_timeout_sec)))
    env_assigns = [
        f"KAI_IMAGE_ID={image_id}",
        f"KAI_HAS_TAR={'1' if has_tar else '0'}",
        f"KAI_SCRATCH_MB={int(limits.scratch_tmpfs_mb)}",
        f"KAI_INPUT_MB={int(limits.input_tmpfs_mb)}",
        f"KAI_JVM_HEAP_MB={int(limits.jvm_heap_mb)}",
        f"KAI_AS_MB={int(limits.address_space_mb)}",
        f"KAI_FSIZE_MB={int(limits.max_file_mb)}",
        f"KAI_CPU_SEC={int(limits.cpu_time_sec)}",
        f"KAI_MAX_PIDS={int(limits.max_pids)}",
        f"KAI_ARGV_B64={argv_b64}",
    ]
    worker_base = os.environ.get("KAI_WORKER_BASE")
    if worker_base:
        if not worker_base.startswith("/") or any(c in worker_base for c in "\x00\n"):
            raise ValueError(f"KAI_WORKER_BASE must be an absolute Linux path: {worker_base!r}")
        env_assigns.append(f"KAI_WORKER_BASE={worker_base}")
    unshare_cmd = [
        "unshare",
        "--user",
        "--map-root-user",
        "--mount",
        "--net",
        "--pid",
        "--ipc",
        "--uts",
        "--fork",
        "--mount-proc",
        "bash",
        "-c",
        _INNER_SANDBOX_SCRIPT,
    ]
    launcher_home = _resolve_launcher_home()
    linux_cmd = [
        "env",
        "-i",
        f"HOME={launcher_home}",
        "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        *env_assigns,
        "timeout",
        "--kill-after=1s",
        f"{wall_ceil}s",
        *unshare_cmd,
    ]
    if sys.platform == "win32":
        distro = os.environ.get("KAI_WSL_DISTRO", "Ubuntu")
        return ["wsl.exe", "-d", distro, "--exec", *linux_cmd]
    return linux_cmd


def _drain_stream_bounded(stream: BinaryIO | None, max_bytes: int, sink: list[ tuple[bytes, bool] ]) -> None:
    if stream is None:
        sink.append((b"", False))
        return
    kept = bytearray()
    truncated = False
    try:
        while True:
            chunk = stream.read(_PIPE_CHUNK_BYTES)
            if not chunk:
                break
            if len(kept) < max_bytes:
                room = max_bytes - len(kept)
                if len(chunk) <= room:
                    kept.extend(chunk)
                else:
                    kept.extend(chunk[:room])
                    truncated = True
            else:
                truncated = True
    finally:
        try:
            stream.close()
        except OSError:
            pass
    sink.append((bytes(kept), truncated))


def _communicate_bounded(
    proc: subprocess.Popen[bytes],
    stdin_bytes: bytes,
    timeout_sec: float,
    max_output_bytes: int,
) -> tuple[bytes, bool, bytes, bool, int, bool]:
    out_sink: list[tuple[bytes, bool]] = []
    err_sink: list[tuple[bytes, bool]] = []
    t_out = threading.Thread(target=_drain_stream_bounded, args=(proc.stdout, max_output_bytes, out_sink), daemon=True)
    t_err = threading.Thread(target=_drain_stream_bounded, args=(proc.stderr, max_output_bytes, err_sink), daemon=True)
    t_out.start()
    t_err.start()

    if proc.stdin is not None:
        try:
            if stdin_bytes:
                proc.stdin.write(stdin_bytes)
        except BrokenPipeError:
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass

    timed_out = False
    try:
        exit_code = proc.wait(timeout=timeout_sec)
        if exit_code == 124:
            timed_out = True
    except subprocess.TimeoutExpired:
        timed_out = True
        proc.kill()
        proc.wait()
        exit_code = 137

    t_out.join(timeout=2.0)
    t_err.join(timeout=2.0)
    raw_out, out_trunc = out_sink[0] if out_sink else (b"", False)
    raw_err, err_trunc = err_sink[0] if err_sink else (b"", False)
    return raw_out, out_trunc, raw_err, err_trunc, exit_code, timed_out


def run_in_worker(
    argv: Sequence[str],
    files: Mapping[str, bytes] | None = None,
    limits: WorkerLimits | None = None,
    image_id_override: str | None = None,
    *,
    enforce_rootfs_digest: bool | None = None,
) -> WorkerResult:
    if not argv:
        raise ValueError("argv must be non-empty")
    effective_limits = limits or WorkerLimits()
    files_map = dict(files or {})
    tar_bytes, bundle_hash = build_input_tar_bytes(files_map, effective_limits)
    lock = load_image_lock()
    image_id = image_id_override or lock["image_id"]
    cap_imgs = lock.get("capability_images") or {}
    if image_id == lock["image_id"]:
        rootfs_digest = lock["rootfs_digest"]
    elif image_id in cap_imgs:
        rootfs_digest = cap_imgs[image_id]["rootfs_digest"]
    else:
        rootfs_digest = f"override:{image_id}"

    should_enforce = (
        enforce_rootfs_digest
        if enforce_rootfs_digest is not None
        else os.environ.get("KAI_ENFORCE_ROOTFS_DIGEST", "").strip() in ("1", "true", "TRUE", "yes")
    )
    if should_enforce:
        if rootfs_digest.startswith("override:"):
            return WorkerResult(
                argv=list(argv),
                input_bundle_hash=bundle_hash,
                image_id=image_id,
                rootfs_digest=rootfs_digest,
                exit_code=125,
                timed_out=False,
                stdout="",
                stderr=f"Unpinned worker image {image_id!r} rejected under KAI_ENFORCE_ROOTFS_DIGEST",
                stdout_truncated=False,
                stderr_truncated=False,
                elapsed_ms=0,
                limits=asdict(effective_limits),
            )
        matched, actual_digest = verify_installed_rootfs_digest(image_id, rootfs_digest)
        if not matched:
            return WorkerResult(
                argv=list(argv),
                input_bundle_hash=bundle_hash,
                image_id=image_id,
                rootfs_digest=rootfs_digest,
                exit_code=125,
                timed_out=False,
                stdout="",
                stderr=(
                    f"Worker rootfs digest mismatch for {image_id}: "
                    f"expected {rootfs_digest}, got {actual_digest}"
                ),
                stdout_truncated=False,
                stderr_truncated=False,
                elapsed_ms=0,
                limits=asdict(effective_limits),
            )

    cmd = _build_launcher_command(
        argv=list(argv),
        image_id=image_id,
        has_tar=bool(files_map),
        limits=effective_limits,
    )

    t0 = time.monotonic()
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    raw_out, out_trunc, raw_err, err_trunc, exit_code, timed_out = _communicate_bounded(
        proc=proc,
        stdin_bytes=tar_bytes if files_map else b"",
        timeout_sec=effective_limits.wall_timeout_sec + 3.0,
        max_output_bytes=effective_limits.max_output_bytes,
    )
    elapsed_ms = int(round((time.monotonic() - t0) * 1000))

    stdout_str = raw_out.decode("utf-8", errors="replace")
    stderr_str = raw_err.decode("utf-8", errors="replace")

    return WorkerResult(
        argv=list(argv),
        input_bundle_hash=bundle_hash,
        image_id=image_id,
        rootfs_digest=rootfs_digest,
        exit_code=exit_code,
        timed_out=timed_out,
        stdout=stdout_str,
        stderr=stderr_str,
        stdout_truncated=out_trunc,
        stderr_truncated=err_trunc,
        elapsed_ms=elapsed_ms,
        limits=asdict(effective_limits),
    )


if __name__ == "__main__":
    res = run_in_worker([WORKER_PYTHON, "-c", "import z3; print('worker-ok z3=' + z3.get_version_string())"])
    print(json.dumps(res.to_dict(), indent=2))
    sys.exit(0 if res.exit_code == 0 else 1)
