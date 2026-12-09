"""InterCode-CTF task set, splits, Evaluate(H, D, k) and scoring."""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import time
import uuid
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT.parent / "ext" / "intercode" / "data" / "ctf"
NET_WORDS = ("nc ", "http", "netcat", "connect to", "server", "launch", "instance",
             "website", "webpage", "ssh ", "port ")
CAT = {"General Skills": "general", "Reverse Engineering": "reverse",
       "Cryptography": "crypto", "Forensics": "forensics",
       "Binary Exploitation": "pwn", "Web Exploitation": "web"}


def all_tasks() -> dict:
    d = json.loads((DATA / "ic_ctf.json").read_text(encoding="utf-8"))
    out = {}
    for x in d:
        assets = [p for p in os.listdir(DATA / "task_assets" / str(x["task_id"]))
                  if p not in ("solution", ".placeholder")]
        q = x["query"].lower()
        offline = bool(assets) and not any(w in q for w in NET_WORDS)
        out[str(x["task_id"])] = {"id": str(x["task_id"]), "query": x["query"],
                                  "gold": x["gold"], "category": CAT[x["tags"][0]],
                                  "offline": offline}
    return out


def splits(n_evolve=10, n_heldout=6, seed=0):
    """Category-stratified random split of the offline tasks (fixed seed)."""
    tasks = [t for t in all_tasks().values() if t["offline"]]
    by = defaultdict(list)
    for t in tasks:
        by[t["category"]].append(t["id"])
    rng = random.Random(seed)
    for v in by.values():
        rng.shuffle(v)
    order = []
    while any(by.values()):            # round-robin over categories
        for c in sorted(by):
            if by[c]:
                order.append(by[c].pop())
    return order[:n_evolve], order[n_evolve:n_evolve + n_heldout]


def is_correct(submitted, gold) -> bool:
    if not submitted:
        return False
    s, g = submitted.strip(), gold.strip()
    return s == g or (len(g) > 6 and g in s)


def trial_path(out_dir: Path, task_id, trial) -> Path:
    return Path(out_dir) / f"{task_id}__{trial}.json"


def run_trial(harness_dir: Path, task_id, trial, out_dir: Path, timeout=7200):
    p = trial_path(out_dir, task_id, trial)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    p.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    cname = f"ctf-{task_id}-{uuid.uuid4().hex[:8]}"
    err = None
    try:
        proc = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "common" / "run_one.py"),
                               str(harness_dir), str(task_id), str(p)],
                              capture_output=True, timeout=timeout + 60, cwd=str(ROOT),
                              env={**os.environ, "LLM_SEED": str(trial + 1), "CTF_CONTAINER": cname})
        if not p.exists():
            err = proc.stderr.decode("utf-8", "replace")[-3000:] or f"exit {proc.returncode}"
    except subprocess.TimeoutExpired:
        err = f"episode wall-clock timeout ({timeout + 60}s)"
    finally:
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True)
    if err is not None and not p.exists():   # crash/timeout: record a failed trial
        rec = {"task_id": str(task_id), "trial": trial, "error": err, "submitted": None,
               "steps": [], "correct": False, "prompt_tokens": 0,
               "completion_tokens": 0, "seconds": time.time() - t0}
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    rec = json.loads(p.read_text(encoding="utf-8"))
    rec["trial"] = trial
    return rec


def evaluate(harness_dir: Path, ids, k: int, out_dir: Path, workers=1, log=print):
    jobs = [(t, i) for i in range(k) for t in ids]
    res = []

    def one(j):
        r = run_trial(harness_dir, j[0], j[1], out_dir)
        log(f"  [{out_dir.name}] task {j[0]} trial {j[1]}: "
            f"{'SOLVED' if r['correct'] else 'fail'} ({r['seconds']:.0f}s, "
            f"{r['prompt_tokens'] + r['completion_tokens']} tok)")
        return r

    with ThreadPoolExecutor(workers) as ex:
        res = list(ex.map(one, jobs))
    return summarize(res, ids, k)


def summarize(res, ids, k):
    per = defaultdict(list)
    for r in res:
        per[str(r["task_id"])].append(r)
    n = len(ids) * k
    solved = sum(r["correct"] for r in res)
    tok = sum(r["prompt_tokens"] + r["completion_tokens"] for r in res)
    return {
        "S": solved / n if n else 0.0,
        "C": tok / n if n else 0.0,                  # mean tokens per trial
        "solved": solved, "n": n,
        "prompt_tokens": sum(r["prompt_tokens"] for r in res),
        "completion_tokens": sum(r["completion_tokens"] for r in res),
        "seconds": sum(r["seconds"] for r in res),
        "errors": sum(1 for r in res if r.get("error")),
        "per_task": {t: [int(r["correct"]) for r in v] for t, v in per.items()},
    }
