"""Evaluate a harness on the evolve and held-out splits.

usage: python run_eval.py <harness_dir> <label> [--k 2]
writes runs/evals/<label>_evolve/, <label>_heldout/ and runs/summary_<label>.json
"""
import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from common.bench import evaluate, splits  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("harness")
ap.add_argument("label")
ap.add_argument("--k", type=int, default=2)
ap.add_argument("--only", choices=["evolve", "heldout"])
ap.add_argument("--workers", type=int, default=1)
a = ap.parse_args()
evolve, held = splits()
logf = ROOT / "runs" / f"eval_{a.label}.log"
logf.parent.mkdir(parents=True, exist_ok=True)


def log(*x):
    line = time.strftime("%H:%M:%S ") + " ".join(map(str, x))
    print(line, flush=True)
    with open(logf, "a", encoding="utf-8") as f:
        f.write(line + "\n")


out = {}
for name, ids in (("evolve", evolve), ("heldout", held)):
    if a.only and a.only != name:
        continue
    s = evaluate(Path(a.harness), ids, a.k, ROOT / "runs" / "evals" / f"{a.label}_{name}",
                 workers=a.workers, log=log)
    out[name] = s
    log(f"{a.label} {name}: S={s['S']:.3f} ({s['solved']}/{s['n']}) C={s['C']:.0f} tok/trial "
        f"time={s['seconds'] / 60:.1f} min")
(ROOT / "runs" / f"summary_{a.label}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
