"""Compare local models on the extractor: accuracy against your gold file, plus speed.

  python -m extractor.bench tests/fixtures/semester --gold tests/fixtures/gold.json \\
      --models qwen3.5:4b qwen3.5:9b --mode local

--mode local     the model reads the top retrieved chunks of every file (hardest test of the model)
--mode hybrid-local  rules first, the model only for what the rules cannot label (what the app would use)

Prints one row per model: macro precision/recall over the gold files, number of model calls, seconds per
call, generation tokens/s, items dropped because the model's quote or date was not in the file, and failures.
A model that is missing is skipped with a hint (`ollama pull <name>`).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import router
from .evaluate import score
from .llm import call_local, orgllm
from .readers import iter_files, load_docs


def run_model(model: str, docs, gold, mode: str) -> dict:
    orgllm.CALLS.clear()
    failures = 0

    def call(prompt: str) -> str:   # a failed call counts as "found nothing" so one bad reply does not hide the rest
        nonlocal failures
        try:
            return call_local(prompt, model=model)
        except orgllm.LLMError:
            failures += 1
            return '{"items": []}'

    t0 = time.perf_counter()
    items, report = router.run(docs, mode, call=call)   # all files together: merging and to-do anchors need that
    wall = time.perf_counter() - t0
    res = score(items, gold)
    scored = [r for p, r in res.items() if p in gold]
    calls = [c for c in orgllm.CALLS if c.tier == "local"]
    gen_s = sum(c.gen_seconds for c in calls)
    return {
        "model": model,
        "precision": sum(r["precision"] for r in scored) / len(scored) if scored else 1.0,
        "recall": sum(r["recall"] for r in scored) / len(scored) if scored else 1.0,
        "calls": len(calls),
        "s_per_call": sum(c.seconds - c.load_seconds for c in calls) / len(calls) if calls else 0.0,
        "tok_per_s": sum(c.gen_tokens for c in calls) / gen_s if gen_s else 0.0,
        "dropped": len(report["dropped_ungrounded"]),
        "failures": failures,
        "wall_s": wall,
        "detail": {p: r for p, r in res.items() if r["missed"] or r["extra"]},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="extractor.bench")
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("--gold", type=Path, required=True)
    ap.add_argument("--models", nargs="+", default=[orgllm.local_model()])
    ap.add_argument("--mode", choices=("local", "hybrid-local"), default="local")
    ap.add_argument("--json", action="store_true", help="print results as JSON")
    ap.add_argument("-v", "--verbose", action="store_true", help="list missed/extra items")
    args = ap.parse_args(argv)

    gold = {k: v for k, v in json.loads(args.gold.read_text()).items() if not k.startswith("_")}
    docs = [d for f, root in iter_files(args.inputs) for d in load_docs(f, root)]
    try:
        have = orgllm.local_models()
    except orgllm.LLMError as e:
        print(f"{e}\nstart it with: ollama serve", file=sys.stderr)
        return 2
    rows = []
    import os
    for m in args.models:
        if m not in have and f"{m}:latest" not in have:
            print(f"skipping {m}: not pulled (ollama pull {m})", file=sys.stderr)
            continue
        os.environ["ORGANIZER_LOCAL_MODEL"] = m
        try:
            orgllm.chat("Reply with {}", "local", json=True, model=m, max_tokens=4)   # load it; not timed
        except orgllm.LLMError as e:
            print(f"skipping {m}: {e}", file=sys.stderr)
            continue
        print(f"running {m} on {len(docs)} files ...", file=sys.stderr)
        rows.append(run_model(m, docs, gold, args.mode))

    if args.json:
        print(json.dumps(rows, indent=2))
        return 0
    print(f"{'model':<16}{'prec':>6}{'recall':>8}{'calls':>7}{'s/call':>8}{'tok/s':>7}{'dropped':>9}{'fail':>6}{'wall s':>8}")
    for r in rows:
        print(f"{r['model']:<16}{r['precision']:>6.2f}{r['recall']:>8.2f}{r['calls']:>7}{r['s_per_call']:>8.1f}"
              f"{r['tok_per_s']:>7.1f}{r['dropped']:>9}{r['failures']:>6}{r['wall_s']:>8.1f}")
        if args.verbose:
            for p, d in r["detail"].items():
                print(f"   {p}")
                for x in d["missed"]:
                    print(f"      missed {x}")
                for x in d["extra"]:
                    print(f"      extra  {x}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
