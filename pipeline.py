"""Whole experiment, resumable (each stage leaves runs/stage_<n>.done).

1. H0 baseline on evolve + held-out (k=1)
2. RRSI search (evolve set)  ||  Harness² task stream (evolve + held-out)
3. RRSI champion on the held-out set (+ its evolve trials copied from the search)
4. report.py
"""
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"
RUNS.mkdir(exist_ok=True)
PY = [sys.executable, "-X", "utf8"]


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
    with open(RUNS / "pipeline.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def run(args, name):
    with open(RUNS / f"{name}.out", "a", encoding="utf-8") as o:
        return subprocess.Popen(PY + args, cwd=str(ROOT), stdout=o, stderr=subprocess.STDOUT)


def stage(n, title, fn):
    mark = RUNS / f"stage_{n}.done"
    if mark.exists():
        return
    log(f"stage {n} start: {title}")
    t = time.time()
    fn()
    mark.write_text(f"{time.time() - t:.0f}s")
    log(f"stage {n} done in {(time.time() - t) / 60:.1f} min")


def must(p, what):
    rc = p.wait()
    log(f"  {what} exited {rc}")
    if rc != 0:
        raise RuntimeError(f"{what} failed (exit {rc}); stage not marked done, rerun to resume")


def s1():
    must(run(["run_eval.py", "harness_h0", "h0", "--k", "1", "--workers", "3"], "eval_h0"), "h0 eval")


def s2():
    import json
    sys.path.insert(0, str(ROOT))
    from common.bench import splits
    ps = {"rrsi": run(["rrsi_cyber.py", "run"], "rrsi"), "h2": run(["harness2_cyber.py", "run"], "h2")}
    errs = []
    for k, p in ps.items():
        try:
            must(p, k)
        except RuntimeError as e:
            errs.append(str(e))
    st = json.loads((RUNS / "rrsi" / "state.json").read_text(encoding="utf-8"))
    ev, he = splits()
    h2 = json.loads((RUNS / "h2" / "results.json").read_text(encoding="utf-8"))
    if st["t"] < 3 or set(ev + he) - set(h2["tasks"]):
        errs.append(f"incomplete: rrsi t={st['t']}, h2 {len(h2['tasks'])}/{len(ev + he)} tasks")
    if errs:
        raise RuntimeError("; ".join(errs))


def s3():
    import json
    st = json.loads((RUNS / "rrsi" / "state.json").read_text(encoding="utf-8"))
    src = RUNS / "evals" / st["inc_job"]
    dst = RUNS / "evals" / "rrsi_evolve"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    log(f"  RRSI champion = {st['inc_job']} (h0_evolve means no candidate was ever accepted)")
    must(run(["run_eval.py", str(RUNS / "rrsi" / "repo"), "rrsi", "--k", "1", "--workers", "3",
              "--only", "heldout"], "eval_rrsi"), "rrsi heldout eval")


def s4():
    must(run(["report.py"], "report"), "report")


if __name__ == "__main__":
    log(f"pipeline launched (python {sys.version.split()[0]})")
    try:
        stage(1, "H0 baseline", s1)
        stage(2, "RRSI || Harness2", s2)
        stage(3, "RRSI champion held-out eval", s3)
        stage(4, "report", s4)
        log("ALL DONE")
    except Exception as e:  # noqa: BLE001
        log(f"PIPELINE ERROR: {e!r}")
        raise
