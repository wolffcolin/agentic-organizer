"""One LLM client for every part of the organizer (extractor, organizer, planner backends).

Two tiers, same call:

    from orgllm import complete
    text = complete(prompt, tier="local", json=True)     # Ollama on this machine; nothing leaves it
    text = complete(prompt, tier="claude")               # `claude -p`; only for hard cases

Stdlib only, so any part can import it without adding dependencies.

Configuration (environment variables, all optional):

    ORGANIZER_OLLAMA_URL    default http://127.0.0.1:11434   (inside Docker: http://host.docker.internal:11434)
    ORGANIZER_LOCAL_MODEL   default qwen3.5:4b
    ORGANIZER_NUM_CTX       default 4096   (context window sent to the local model)
    ORGANIZER_LOCAL_TIMEOUT default 180    (seconds; the first call also loads the model)
    ORGANIZER_CLAUDE_MODEL  default: whatever `claude` uses (EXTRACTOR_CLAUDE_MODEL is still honoured)

Every call is recorded in `orgllm.CALLS` (tier, model, seconds, tokens) so benchmarks and the UI can show
where time went and which calls left the machine.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_URL = "http://127.0.0.1:11434"
DEFAULT_LOCAL_MODEL = "qwen3.5:4b"
TIERS = ("local", "claude")


class LLMError(RuntimeError):
    """Any failure of a model call (server down, model missing, timeout, bad reply)."""


@dataclass
class Result:
    text: str
    tier: str
    model: str
    seconds: float
    prompt_tokens: int = 0
    gen_tokens: int = 0
    load_seconds: float = 0.0
    gen_seconds: float = 0.0

    @property
    def tokens_per_s(self) -> float:
        return self.gen_tokens / self.gen_seconds if self.gen_seconds else 0.0


CALLS: list[Result] = []


def local_url() -> str:
    return os.environ.get("ORGANIZER_OLLAMA_URL", DEFAULT_URL).rstrip("/")


def local_model() -> str:
    return os.environ.get("ORGANIZER_LOCAL_MODEL", DEFAULT_LOCAL_MODEL)


def _http(path: str, payload: dict | None, timeout: float) -> dict:
    req = urllib.request.Request(
        local_url() + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        raise LLMError(f"local model server said {e.code}: {body}") from e
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
        raise LLMError(f"local model server at {local_url()} unavailable: {e}") from e


def local_models() -> list[str]:
    """Names of models the local server has pulled. Raises LLMError if the server is not running."""
    return [m["name"] for m in _http("/api/tags", None, 5).get("models", [])]


def available(tier: str = "local") -> bool:
    """True if the tier can be called right now (server up and model pulled / `claude` on PATH)."""
    if tier == "claude":
        return shutil.which("claude") is not None
    try:
        names = local_models()
    except LLMError:
        return False
    want = local_model()
    return want in names or f"{want}:latest" in names


def _local(prompt: str, model: str | None, json_mode: bool, system: str | None,
           timeout: float | None, max_tokens: int | None) -> Result:
    model = model or local_model()
    options = {"temperature": 0, "num_ctx": int(os.environ.get("ORGANIZER_NUM_CTX", "4096"))}
    if max_tokens:
        options["num_predict"] = max_tokens
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    body = {"model": model, "messages": messages, "stream": False, "think": False, "options": options}
    if json_mode:
        body["format"] = "json"
    t0 = time.perf_counter()
    d = _http("/api/chat", body, timeout or float(os.environ.get("ORGANIZER_LOCAL_TIMEOUT", "180")))
    text = (d.get("message") or {}).get("content")
    if text is None:
        raise LLMError(f"local model returned no message: {str(d)[:200]}")
    return Result(text, "local", model, time.perf_counter() - t0,
                  prompt_tokens=d.get("prompt_eval_count", 0), gen_tokens=d.get("eval_count", 0),
                  load_seconds=d.get("load_duration", 0) / 1e9, gen_seconds=d.get("eval_duration", 0) / 1e9)


def _claude(prompt: str, model: str | None, timeout: float | None, files: dict | None = None) -> Result:
    exe = shutil.which("claude")   # also finds claude.cmd on Windows
    if not exe:
        raise LLMError("claude CLI not found on PATH")
    # With files, Claude gets the Read tool and nothing else (no shell, no network), in a temp folder that holds
    # only those copies, so it cannot see the rest of the disk. Without files it gets no tools at all.
    cmd = [exe, "-p", "--output-format", "json", "--tools", "Read" if files else "", "--no-session-persistence"]
    model = model or os.environ.get("ORGANIZER_CLAUDE_MODEL") or os.environ.get("EXTRACTOR_CLAUDE_MODEL")
    if model:
        cmd += ["--model", model]
    t0 = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory() as cwd:   # keep project context out of the call
            for name, src in (files or {}).items():
                shutil.copyfile(src, os.path.join(cwd, os.path.basename(name)))
            r = subprocess.run(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=timeout or 120, cwd=cwd)
    except subprocess.TimeoutExpired as e:
        raise LLMError(f"claude call timed out: {e}") from e
    if r.returncode != 0:
        raise LLMError(r.stderr.strip()[:300] or f"claude exited {r.returncode}")
    try:
        text = json.loads(r.stdout)["result"]
    except (json.JSONDecodeError, KeyError) as e:
        raise LLMError(f"claude reply was not the expected JSON: {e}") from e
    return Result(text, "claude", model or "default", time.perf_counter() - t0)


def chat(prompt: str, tier: str = "local", *, json: bool = False, model: str | None = None,
         system: str | None = None, timeout: float | None = None, max_tokens: int | None = None,
         files: dict | None = None) -> Result:
    """Like complete() but returns the Result with timings. `json=True` asks the local server to emit valid JSON
    (Claude is told by the prompt, as before). `files={"grid.pdf": Path}` (Claude tier only) lets Claude read
    those files, e.g. a PDF whose layout is lost in text extraction; the prompt refers to them by the given names."""
    if tier not in TIERS:
        raise ValueError(f"tier must be one of {TIERS}")
    if files and tier != "claude":
        raise ValueError("files are only supported on the claude tier")
    res = (_local(prompt, model, json, system, timeout, max_tokens) if tier == "local"
           else _claude(prompt if not system else f"{system}\n\n{prompt}", model, timeout, files))
    CALLS.append(res)
    return res


def complete(prompt: str, tier: str = "local", **kw) -> str:
    return chat(prompt, tier, **kw).text


def summary() -> dict:
    """Totals for the calls made so far, e.g. to show 'N calls left the machine'."""
    out = {t: {"calls": 0, "seconds": 0.0} for t in TIERS}
    for c in CALLS:
        out[c.tier]["calls"] += 1
        out[c.tier]["seconds"] = round(out[c.tier]["seconds"] + c.seconds, 2)
    return out


__all__ = ["complete", "chat", "available", "local_models", "local_url", "local_model", "summary",
           "Result", "LLMError", "CALLS", "TIERS"]
