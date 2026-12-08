"""The Docker sandbox: the scan works inside it, and nothing inside it can change the folder.

Proposal check: "Writing from inside the container fails." Skipped when Docker is not running.
The first run builds the image (about a minute); later runs reuse it.
"""
import hashlib
import json
import subprocess

import pytest

from organizer import cli, sandbox
from organizer.sandbox import MOUNT

ok, why = sandbox.available()
pytestmark = pytest.mark.skipif(not ok, reason=f"Docker not available: {why}")


@pytest.fixture(scope="module", autouse=True)
def image():
    sandbox.build()  # rebuild so the image always has the current code (cached layers make it fast)


def fingerprint(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else "dir"
            for p in sorted(root.rglob("*"))}


def in_container(folder, code):
    """Run Python code in the sandbox with the folder mounted, as the organizer would."""
    return subprocess.run(sandbox.run_args(folder, "-c", code, entrypoint="python"),
                          capture_output=True, text=True, timeout=120)


ATTEMPTS = r"""
import os, shutil, sys
tries = {
    "create a file":   lambda: open("/data/new.txt", "w").write("x"),
    "edit a file":     lambda: open("/data/Notes.docx", "ab").write(b"x"),
    "rename a file":   lambda: os.rename("/data/Notes.docx", "/data/Renamed.docx"),
    "make a folder":   lambda: os.mkdir("/data/CSCI498"),
    "delete a file":   lambda: os.remove("/data/img1099.png"),
    "delete a folder": lambda: shutil.rmtree("/data/Downloads"),
    "write elsewhere": lambda: open("/app/organizer/evil.py", "w").write("x"),
}
for name, act in tries.items():
    try:
        act()
        print(f"{name}: SUCCEEDED")
    except OSError as e:
        print(f"{name}: blocked ({e.strerror})")
"""


def test_every_kind_of_write_inside_the_container_fails(five_examples):
    before = fingerprint(five_examples)
    out = in_container(five_examples, ATTEMPTS)
    assert out.returncode == 0, out.stderr
    lines = out.stdout.strip().splitlines()
    assert len(lines) == 7
    assert not [ln for ln in lines if "SUCCEEDED" in ln], out.stdout
    assert all("Read-only file system" in ln for ln in lines), out.stdout
    assert fingerprint(five_examples) == before


def test_the_executor_cannot_move_files_from_inside(five_examples):
    before = fingerprint(five_examples)
    plan = {"root": MOUNT, "approved_moves": [{"id": "x", "from": "Notes.docx", "to": "CSCI498/Notes.docx"}]}
    out = in_container(five_examples, f"from organizer.executor import apply; print(apply({plan!r}))")
    assert out.returncode != 0 and "Read-only file system" in out.stderr
    assert fingerprint(five_examples) == before  # no move, and no .organizer/ log folder either


def test_no_network_and_not_root(five_examples):
    code = ("import os, socket\nprint('uid', os.getuid())\n"
            "try:\n    socket.create_connection(('1.1.1.1', 53), timeout=3); print('network: open')\n"
            "except OSError:\n    print('network: none')")
    out = in_container(five_examples, code)
    assert "network: none" in out.stdout, out.stdout + out.stderr
    assert "uid 0" not in out.stdout


def test_sandboxed_scan_matches_the_host_scan(five_examples, capsys):
    from organizer.scan import scan, validate

    boxed = sandbox.scan_in_sandbox(five_examples)
    host = scan(five_examples)
    assert validate(boxed) == []
    assert boxed["root"] == host["root"]
    assert boxed["records"] == host["records"]
    assert boxed["_organizer"]["sandbox"]["network"] == "none"

    assert cli.main(["scan", str(five_examples), "--sandbox"]) == 0
    assert json.loads(capsys.readouterr().out)["records"] == host["records"]


def test_class_map_reaches_the_sandbox(tmp_path):
    from conftest import make_docx

    make_docx(tmp_path / "week3.docx", "Week 3 notes", ["Coding with AI Agents: context windows"])
    rec = sandbox.scan_in_sandbox(tmp_path, class_map={"Coding with AI Agents": "CSCI498"})["records"][0]
    assert rec["class"] == "CSCI498"
