"""Run the scan inside the Docker sandbox, from the host.

The container sees only the scanned folder, mounted read-only at /data, and has no network, a
read-only root file system, no Linux capabilities and a non-root user. So the scan (and anything
a model might talk it into) cannot change, delete or send out the user's files. Writing is left to
the executor, which runs on the host and only with an approved plan.

Only rules mode runs in the sandbox: it has no network, so `claude -p` could not be reached.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

IMAGE = "agentic-organizer:sandbox"
REPO = Path(__file__).resolve().parents[2]
DOCKERFILE = REPO / "organizer" / "Dockerfile"
MOUNT = "/data"

# Every container the organizer starts gets these.
RUN_FLAGS = [
    "--rm",
    "--network", "none",                     # nothing leaves the machine
    "--read-only",                           # the container's own file system is read-only too
    "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
    "--cap-drop", "ALL",
    "--security-opt", "no-new-privileges",
    "--pids-limit", "128",
    "--memory", "1g",
]


class SandboxError(RuntimeError):
    pass


def _docker() -> str:
    exe = shutil.which("docker")
    if not exe:
        raise SandboxError("Docker is not installed (no `docker` on PATH).")
    return exe


def available() -> tuple[bool, str]:
    """(True, "") when the Docker engine answers; otherwise (False, why)."""
    try:
        out = subprocess.run([_docker(), "info", "--format", "{{.ServerVersion}}"],
                             capture_output=True, text=True, timeout=20)
    except (SandboxError, subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)
    # `docker info` can exit 0 while printing a connect error, so require an actual server version.
    version = out.stdout.strip()
    if out.returncode != 0 or not version or not version[0].isdigit():
        return False, "Docker is installed but not running. Start Docker Desktop and try again."
    return True, ""


def image_exists() -> bool:
    return subprocess.run([_docker(), "image", "inspect", IMAGE], capture_output=True).returncode == 0


def build(*, quiet: bool = True) -> None:
    cmd = [_docker(), "build", "-f", str(DOCKERFILE), "-t", IMAGE] + (["-q"] if quiet else []) + [str(REPO)]
    out = subprocess.run(cmd, capture_output=quiet, text=True)
    if out.returncode != 0:
        raise SandboxError(f"docker build failed: {(out.stderr or '').strip()[-500:]}")


def run_args(folder: Path, *args: str, entrypoint: str | None = None) -> list[str]:
    """The full `docker run` command with the folder mounted read-only at /data."""
    folder = Path(folder).resolve()
    cmd = [_docker(), "run", *RUN_FLAGS,
           "--mount", f"type=bind,src={folder},dst={MOUNT},readonly"]
    if entrypoint:
        cmd += ["--entrypoint", entrypoint]
    return cmd + [IMAGE, *args]


def scan_in_sandbox(folder: Path, *, class_map: dict[str, str] | None = None,
                    build_if_missing: bool = True, timeout: int = 300) -> dict:
    """The same records as a host scan, produced inside the sandbox. `root` is set back to the host path."""
    ok, why = available()
    if not ok:
        raise SandboxError(why)
    if not image_exists():
        if not build_if_missing:
            raise SandboxError(f"image {IMAGE} not built; run: docker build -f organizer/Dockerfile -t {IMAGE} .")
        build()
    args = ["scan", MOUNT, "--mode", "rules"]
    if class_map:
        # The class map goes in as an argument: the container cannot read anything outside /data.
        args += ["--class-map-json", json.dumps(class_map)]
    out = subprocess.run(run_args(folder, *args), capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=timeout)
    if out.returncode != 0:
        raise SandboxError(f"sandboxed scan failed: {out.stderr.strip()[-500:]}")
    payload = json.loads(out.stdout)
    payload["root"] = str(Path(folder).resolve())
    payload.setdefault("_organizer", {})["sandbox"] = {"image": IMAGE, "mount": "read-only", "network": "none"}
    return payload
