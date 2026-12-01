"""orgllm against a stub Ollama server (no model needed)."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import orgllm  # noqa: E402

SEEN: list[dict] = []


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self._send(200, {"models": [{"name": "qwen3.5:4b"}]})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(req)
        if req["model"] == "missing":
            return self._send(404, {"error": "model 'missing' not found"})
        self._send(200, {"message": {"content": '{"ok": true}'}, "prompt_eval_count": 10, "eval_count": 20,
                         "load_duration": 2_000_000_000, "eval_duration": 1_000_000_000})


@pytest.fixture()
def server(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Stub)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ORGANIZER_OLLAMA_URL", f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.delenv("ORGANIZER_LOCAL_MODEL", raising=False)
    SEEN.clear()
    orgllm.CALLS.clear()
    yield srv
    srv.shutdown()


def test_local_call_sends_deterministic_json_request(server):
    assert orgllm.complete("hi", "local", json=True, system="be brief") == '{"ok": true}'
    req = SEEN[0]
    assert req["model"] == "qwen3.5:4b" and req["format"] == "json" and req["think"] is False
    assert req["options"]["temperature"] == 0 and req["stream"] is False
    assert [m["role"] for m in req["messages"]] == ["system", "user"]


def test_result_has_timings_and_calls_are_recorded(server):
    r = orgllm.chat("hi", "local")
    assert (r.prompt_tokens, r.gen_tokens, r.tokens_per_s, r.load_seconds) == (10, 20, 20.0, 2.0)
    assert orgllm.summary()["local"]["calls"] == 1 and orgllm.summary()["claude"]["calls"] == 0


def test_model_comes_from_env(server, monkeypatch):
    monkeypatch.setenv("ORGANIZER_LOCAL_MODEL", "qwen3.5:9b")
    orgllm.complete("hi")
    assert SEEN[0]["model"] == "qwen3.5:9b"


def test_missing_model_is_an_llm_error(server):
    with pytest.raises(orgllm.LLMError, match="404"):
        orgllm.complete("hi", model="missing")


def test_available(server, monkeypatch):
    assert orgllm.available("local")
    monkeypatch.setenv("ORGANIZER_LOCAL_MODEL", "nope")
    assert not orgllm.available("local")


def test_server_down_is_an_llm_error_not_a_crash(monkeypatch):
    monkeypatch.setenv("ORGANIZER_OLLAMA_URL", "http://127.0.0.1:1")
    assert not orgllm.available("local")
    with pytest.raises(orgllm.LLMError, match="unavailable"):
        orgllm.complete("hi")


def test_unknown_tier_rejected():
    with pytest.raises(ValueError):
        orgllm.complete("hi", "cloud")


def test_status_and_up_do_not_spawn_when_server_is_running(server, monkeypatch):
    from orgllm import __main__ as cli
    monkeypatch.setattr(cli.subprocess, "Popen", lambda *a, **k: pytest.fail("must not start a second server"))
    s = cli.status()
    assert s["server"] and s["model_pulled"] and s["ready"]
    u = cli.up(warm=True)
    assert u["action"] == "already running" and "warm_seconds" in u


def test_up_reports_missing_install(monkeypatch):
    from orgllm import __main__ as cli
    monkeypatch.setenv("ORGANIZER_OLLAMA_URL", "http://127.0.0.1:1")
    monkeypatch.setattr(cli, "find_ollama", lambda: None)
    u = cli.up()
    assert u["action"] == "ollama not installed" and not u["ready"] and "ollama.com" in u["hint"]


def _fake_claude(monkeypatch, seen):
    import os
    import subprocess

    def run(cmd, input, cwd, **kw):
        seen["cmd"], seen["prompt"], seen["files"] = cmd, input, sorted(os.listdir(cwd))
        seen["content"] = {n: open(os.path.join(cwd, n), "rb").read() for n in seen["files"]}
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"result": "ok"}), stderr="")

    monkeypatch.setattr(orgllm.shutil, "which", lambda n: "/usr/bin/claude")
    monkeypatch.setattr(orgllm.subprocess, "run", run)


def test_claude_without_files_gets_no_tools_and_an_empty_folder(monkeypatch):
    seen = {}
    _fake_claude(monkeypatch, seen)
    assert orgllm.complete("hi", "claude") == "ok"
    cmd = seen["cmd"]
    assert cmd[cmd.index("--tools") + 1] == "" and seen["files"] == []


def test_claude_with_files_gets_read_only_and_only_those_copies(monkeypatch, tmp_path):
    seen = {}
    _fake_claude(monkeypatch, seen)
    src = tmp_path / "private name (1).pdf"
    src.write_bytes(b"%PDF-fake")
    other = tmp_path / "other.txt"
    other.write_text("secret")
    orgllm.complete("read it", "claude", files={"grid.pdf": src})
    cmd = seen["cmd"]
    assert cmd[cmd.index("--tools") + 1] == "Read"            # no shell, no network
    assert seen["files"] == ["grid.pdf"] and seen["content"]["grid.pdf"] == b"%PDF-fake"   # nothing else visible


def test_files_on_the_local_tier_are_rejected(tmp_path):
    with pytest.raises(ValueError):
        orgllm.complete("hi", "local", files={"a.pdf": tmp_path / "a.pdf"})
