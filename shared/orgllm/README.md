# orgllm — the one LLM client for every part

Extractor, organizer and the app's backends all call models through this package, so the model setup
lives in one place. Stdlib only (no `pip install`).

```python
import sys; sys.path.insert(0, "<repo>/shared")      # the extractor already does this
from orgllm import complete, available

complete(prompt, tier="local", json=True)   # Ollama on this machine; file text never leaves it
complete(prompt, tier="claude")             # `claude -p`; for hard cases only
available("local")                          # server up and model pulled?
```

Failures raise `orgllm.LLMError`; callers fall back to rules. Every call is logged in `orgllm.CALLS`
(`orgllm.summary()` gives calls and seconds per tier, i.e. how many calls left the machine).

## One-time setup of the local model (Ollama)

1. Install Ollama: <https://ollama.com/download> (Windows/macOS installers), or on Linux without sudo:
   download `ollama-linux-amd64.tar.zst` from the GitHub releases and extract it into `~/.local`.
2. `ollama serve` (the desktop installers start it for you), then `ollama pull qwen3.5:4b`.
3. Check: `python -m extractor.bench tests/fixtures/semester --gold tests/fixtures/gold.json`.

| Variable | Default | |
| --- | --- | --- |
| `ORGANIZER_OLLAMA_URL` | `http://127.0.0.1:11434` | In Docker use `http://host.docker.internal:11434` |
| `ORGANIZER_LOCAL_MODEL` | `qwen3.5:4b` | e.g. `qwen3.5:9b` |
| `ORGANIZER_NUM_CTX` | `4096` | context window sent to the model |
| `ORGANIZER_LOCAL_TIMEOUT` | `180` | seconds; the first call also loads the model (~30 s) |
| `ORGANIZER_CLAUDE_MODEL` | claude's default | |

Tests: `python -m pytest shared/orgllm/tests` (uses a stub server, no model needed).
