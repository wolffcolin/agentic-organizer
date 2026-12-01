"""Command line for the local model, so any part (or the Electron app) can drive it with one command.

  python -m orgllm status            is the server up, is the model pulled?   (exit 0 = ready)
  python -m orgllm up                start `ollama serve` if it is not running, wait, warm the model
  python -m orgllm ask "prompt"      one call; --tier claude, --json

`up` only starts a server that is not already running, and prints "started" or "already running" so the
caller knows whether it should stop it again on exit.  --json prints a machine-readable status line.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import LLMError, available, chat, local_model, local_models, local_url


def find_ollama() -> str | None:
    cands = [os.environ.get("OLLAMA_BIN"), shutil.which("ollama"), str(Path.home() / ".local/bin/ollama"),
             "/usr/local/bin/ollama", str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Ollama/ollama.exe")]
    return next((c for c in cands if c and Path(c).is_file()), None)


def status() -> dict:
    s = {"url": local_url(), "model": local_model(), "server": False, "model_pulled": False,
         "ollama": find_ollama()}
    try:
        names = local_models()
        s["server"] = True
        s["model_pulled"] = local_model() in names or f"{local_model()}:latest" in names
    except LLMError:
        pass
    s["ready"] = s["server"] and s["model_pulled"]
    return s


def up(wait: float = 60, warm: bool = True) -> dict:
    s = status()
    s["action"] = "already running" if s["server"] else None
    if not s["server"]:
        exe = s["ollama"]
        if not exe:
            s["action"] = "ollama not installed"
            s["hint"] = "install from https://ollama.com/download, then: ollama pull " + local_model()
            return s
        kw = {"creationflags": 0x00000008 | 0x00000200} if os.name == "nt" else {"start_new_session": True}
        subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        s["action"] = "started"
        end = time.time() + wait
        while time.time() < end and not status()["server"]:
            time.sleep(0.5)
        s.update({k: v for k, v in status().items() if k != "ollama"})
    if s["server"] and not s["model_pulled"]:
        s["hint"] = f"ollama pull {local_model()}"
    if s["ready"] and warm:
        t0 = time.perf_counter()
        try:
            chat("Reply with {}", "local", json=True, max_tokens=4)   # loads the model into memory
            s["warm_seconds"] = round(time.perf_counter() - t0, 1)
        except LLMError as e:
            s["warm_error"] = str(e)
    return s


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="orgllm")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    u = sub.add_parser("up")
    u.add_argument("--no-warm", action="store_true")
    a = sub.add_parser("ask")
    a.add_argument("prompt")
    a.add_argument("--tier", choices=("local", "claude"), default="local")
    a.add_argument("--as-json", action="store_true", help="ask the model for JSON")
    args = ap.parse_args(argv)

    if args.cmd == "ask":
        try:
            r = chat(args.prompt, args.tier, json=args.as_json)
        except LLMError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(r.text)
        print(f"[{r.tier} {r.model} {r.seconds:.1f}s]", file=sys.stderr)
        return 0
    s = status() if args.cmd == "status" else up(warm=not args.no_warm)
    if args.json:
        print(json.dumps(s))
    else:
        for k, v in s.items():
            print(f"{k}: {v}")
    return 0 if s["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
