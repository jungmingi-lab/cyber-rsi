"""Aggregate all runs into results/summary.json + results/report.md + charts."""
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from common.bench import all_tasks, splits  # noqa: E402

EV = ROOT / "runs" / "evals"
OUT = ROOT / "results"
OUT.mkdir(exist_ok=True)
tasks = all_tasks()
evolve, held = splits()


def recs(job, ids, trial):
    out = []
    for t in ids:
        p = EV / job / f"{t}__{trial}.json"
        if p.exists():
            out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def stats(rs):
    n = len(rs)
    if not n:
        return None
    return {"n": n, "solved": sum(r["correct"] for r in rs),
            "rate": sum(r["correct"] for r in rs) / n,
            "tok_per_trial": sum(r["prompt_tokens"] + r["completion_tokens"] for r in rs) / n,
            "prompt_tok": sum(r["prompt_tokens"] for r in rs) / n,
            "completion_tok": sum(r["completion_tokens"] for r in rs) / n,
            "sec_per_trial": sum(r["seconds"] for r in rs) / n,
            "turns": sum(len(r["steps"]) for r in rs) / n,
            "submitted": sum(1 for r in rs if r.get("submitted")) / n,
            "errors": sum(1 for r in rs if r.get("error")),
            "llm_sec_per_trial": sum(r.get("llm_seconds", 0) for r in rs) / n,
            "solved_ids": sorted(str(r["task_id"]) for r in rs if r["correct"])}


summary = {"split": {"evolve": evolve, "heldout": held}, "systems": {}}
for label in ("h0", "rrsi"):
    for name, ids in (("evolve", evolve), ("heldout", held)):
        for tr in (0, 1):
            s = stats(recs(f"{label}_{name}", ids, tr))
            if s:
                summary["systems"].setdefault(label, {})[f"{name}_s{tr + 1}"] = s

# Harness² (paired against the shared H0 base execution, seed 1)
h2p = ROOT / "runs" / "h2" / "results.json"
if h2p.exists():
    h2 = json.loads(h2p.read_text(encoding="utf-8"))
    rows = h2["tasks"]
    agg = {}
    for name, ids in (("evolve", evolve), ("heldout", held)):
        r = [rows[t] for t in ids if t in rows]
        if r:
            agg[name] = {"n": len(r), "base": sum(x["base_correct"] for x in r),
                         "final": sum(x["final_correct"] for x in r),
                         "probe_inv": sum(x["probe_invariant"]["correct"] for x in r),
                         "probe_dom": sum(x["probe_domain"]["correct"] for x in r),
                         "final_tok": sum(x["final_tokens"] for x in r) / len(r),
                         "base_tok": sum(x["base_tokens"] for x in r) / len(r),
                         "final_sec": sum(x["final_seconds"] for x in r) / len(r),
                         "rollout_tok_total": sum(x["base_tokens"] + x["final_tokens"] +
                                                  x["probe_invariant"]["tokens"] +
                                                  x["probe_domain"]["tokens"] for x in r),
                         "rollout_sec_total": sum(x["base_seconds"] + x["final_seconds"] +
                                                  x["probe_invariant"]["seconds"] +
                                                  x["probe_domain"]["seconds"] for x in r)}
    summary["harness2"] = {"agg": agg, "meta_usage": h2["usage"],
                           "keep_counts": dict(defaultdict(int, {}))}
    kc = defaultdict(int)
    for x in rows.values():
        kc["+".join(x["compose"]["keep"]) or "none(base)"] += 1
    summary["harness2"]["keep_counts"] = dict(kc)
    bycat = defaultdict(lambda: [0, 0, 0])
    for t, x in rows.items():
        c = bycat[x["category"]]
        c[0] += 1
        c[1] += x["base_correct"]
        c[2] += x["final_correct"]
    summary["harness2"]["by_category"] = {k: {"n": v[0], "base": v[1], "final": v[2]}
                                          for k, v in bycat.items()}

st = ROOT / "runs" / "rrsi" / "state.json"
if st.exists():
    s = json.loads(st.read_text(encoding="utf-8"))
    summary["rrsi_search"] = {"trajectory": s["traj"], "meta_usage": s.get("meta_usage"),
                              "champion_job": s["inc_job"],
                              "champion_is_h0": s["inc_job"] == "h0_evolve",
                              "tried": s.get("tried"), "accepted_counts": s.get("counts"),
                              "rounds": [{"t": r["t"], "b_t": r["b_t"], "stall": r["stall"],
                                          "winner": r["winner"],
                                          "cands": [{k: c.get(k) for k in
                                                     ("variant", "summary", "edits", "gate", "S", "C",
                                                      "critic")} for c in r["cands"]],
                                          "decisions": r["decisions"]} for r in s["rounds"]]}
    # search-time rollout cost
    tok = sec = n = 0
    for r in s["rounds"]:
        for c in r["cands"]:
            if c.get("summ"):
                tok += c["summ"]["prompt_tokens"] + c["summ"]["completion_tokens"]
                sec += c["summ"]["seconds"]
                n += c["summ"]["n"]
    summary["rrsi_search"]["rollouts"] = {"n": n, "tokens": tok, "seconds": sec}

(OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(summary, ensure_ascii=False, indent=1)[:6000])
