# Using the local model from your part (read this first, human or Claude Code)

**What exists:** one shared client, `shared/orgllm/`, for the local model (Ollama, `qwen3.5:4b`) and for
`claude -p`. Don't load models, call Ollama or spawn `claude` yourself; go through this so the model, URL and
timeouts are configured in one place. Colin owns it; open an issue / ask before changing it.

**Setup once per machine** (3 minutes, see [README.md](README.md)): install Ollama, `ollama pull qwen3.5:4b`.
Check it with `python -m orgllm status` from the `shared/` folder (exit code 0 = ready).

## Python parts (organizer, extractor)

```python
import sys; sys.path.insert(0, "<repo>/shared")     # extractor/llm.py shows the pattern
import orgllm

if orgllm.available("local"):
    text = orgllm.complete(prompt, tier="local", json=True)   # JSON mode; temperature 0
```
- Errors raise `orgllm.LLMError`. **Catch it and fall back to your rules answer**; the model is an
  optional helper, never required.
- Ground-check whatever the model returns against the file (the extractor drops any date or quote that is
  not in the source). Small models invent things.
- Models are bad at the year and at long outputs: ask for short JSON, and let your own code do dates.
- Send only what is needed (a title and first page, not the whole file). `tier="claude"` is for hard cases.
- Amari: `organizer/llm.py` `run_claude()` can become `orgllm.complete(prompt, "claude")`, and the rules-first
  hybrid flow can use `tier="local"` for the "unsure" files the same way the extractor's `hybrid-local` does.

## The Electron app (Gunnar)

The app already runs `python -m extractor extract <folder> --mode <mode>` (`app/src/main/extractor.ts`).
Two small changes make the local model available; nothing else in the app has to know about models.

1. Allow the new modes: `EXTRACTOR_MODES = ['rules', 'hybrid', 'claude', 'local', 'hybrid-local'] as const`.
   `hybrid-local` is the one to offer: rules first, the local model only for lines the rules can't label.
   **No file text leaves the machine in that mode.** (`local` alone is slower and less accurate; keep it for
   experiments.) Update the privacy note next to `rules`/`hybrid` in the README accordingly.
2. Before the scan, when the mode is `local` or `hybrid-local`, start the server and warm the model:

```ts
import { execFile } from 'child_process'
import { join } from 'path'

/** Starts Ollama if it is not running and loads the model (~5 s cold). Never throws: on failure the scan
 *  still runs, because the extractor falls back to rules and says so in its warnings. */
export function ensureLocalModel(repoRoot: string, python: string): Promise<{ ready: boolean; action?: string; hint?: string }> {
  return new Promise((resolve) => {
    execFile(python, ['-m', 'orgllm', '--json', 'up'],
      { cwd: join(repoRoot, 'shared'), timeout: 90_000, windowsHide: true,
        env: { ...process.env, PYTHONUTF8: '1' } },
      (_err, stdout) => { try { resolve(JSON.parse(stdout.trim().split('\n').pop()!)) } catch { resolve({ ready: false }) } })
  })
}
```
   Call it when the app opens (so the first scan is fast) and again right before a scan. If `ready` is false,
   show `hint` ("ollama pull qwen3.5:4b" / "install from ollama.com") in the existing "Needs attention" panel.
   `action: "started"` means the app started Ollama; `"already running"` means someone else did.
   Leaving a started server running after the app quits is fine for the prototype (Ollama unloads an idle
   model after 5 minutes); stopping it is optional.

`EXTRACTOR_MODE=hybrid-local ORGANIZER_BACKEND=extractor npm run dev` then works end to end.

## Where do the model's records show up?
`items[].origin` is `rules`, `local` or `claude`; `_extractor.local_calls` / `claude_calls` list the files that
were sent to each. Use those to show the user which files left the machine.

## Docker (later)
Inside the read-only container use `ORGANIZER_OLLAMA_URL=http://host.docker.internal:11434`. The container
needs no internet for the local tier; only the second container (`claude -p`) does.

## Numbers so far (RTX 4050 6 GB, `python -m extractor.bench`)
4B: ~19 tokens/s, 3-15 s per call. 9B spills to CPU on 6 GB: 2x slower and less accurate, so default to 4B.
Rules alone already score 1.00 precision on the real syllabi; the model's job is the leftover prose lines.
