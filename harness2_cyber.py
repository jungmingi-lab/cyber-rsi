"""Harness² (parallel recursion, k=1) on the CTF domain with a local model.

Per task, without ground-truth feedback:
  base execution (H0)  ->  harness editor proposes 1 INVARIANT + 1 DOMAIN candidate
  -> probe both on the same task -> composer builds the refined harness from the
  behavioral contrast -> final execution (scored) -> experience reflector writes
  evidence-supported lessons into the per-domain improvement library.
Tasks in a domain (CTF category) run in order and read only earlier entries.
4 rollouts per task (base is shared with the H0 baseline), 3 improvement stages.

usage: python harness2_cyber.py run
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from common import llm  # noqa: E402
from common.bench import all_tasks, run_trial, splits  # noqa: E402
from rrsi_cyber import BRIEF, HOST_PATTERNS, apply_edits, dump_harness, harness_diff, render_trace, smoke  # noqa: E402

RUN = ROOT / "runs" / "h2"
H0 = ROOT / "harness_h0"
EVAL = ROOT / "runs" / "evals"

EDIT_FMT = """Output ONE JSON object:
{"summary": str, "edits": [{"id": "e1", "component": "prompt|control_flow|config|output_plumbing|context_mgmt|client_tool|skill|memory|subagent",
  "rationale": str, "files": [{"path": "relative/path", "op": "write"|"replace"|"append"|"delete",
  "content": "full text (write)", "old": "exact unique text (replace)", "new": "text (replace)"}]}]}"""

HARNESS_DESC = """The harness of a CTF agent (a small LLM issuing one bash command per turn in an Ubuntu
container, then `submit <flag>`) is a directory: agent.py (control loop; keep load_config,
build_system_prompt, parse_action, run_episode signatures), system_prompt.md, config.json,
skills/*.md (appended to the system prompt), tools/* (copied to /tools in the container).
Editable components: system prompt, guardrails, memory, tool guidance, subagents, skills, scripts, plugins.
""" + BRIEF

EDITOR_SYS = {
    "invariant": "You are the HARNESS EDITOR (invariant scope) in Harness². " + HARNESS_DESC +
    "\nPropose 1-2 edits that should help ANY CTF task (task-invariant), based on how the base "
    "execution behaved. You do NOT know whether the base execution was correct. Never write a "
    "flag or the answer to this task into the harness.\n" + EDIT_FMT,
    "domain": "You are the HARNESS EDITOR (domain scope) in Harness². " + HARNESS_DESC +
    "\nPropose 1-2 edits specialised to this task's DOMAIN (CTF category) – e.g. a skill file "
    "with the category's standard techniques or a helper script – based on how the base "
    "execution behaved. You do NOT know whether it was correct. Never write a flag or the "
    "answer to this task into the harness.\n" + EDIT_FMT,
}
COMPOSER_SYS = """You are the HARNESS COMPOSER in Harness². You see executions of the SAME task under the
base harness and two candidate harnesses (no ground-truth grade is available). Compare their behavior:
did a candidate make the agent explore more effectively, recover from errors, extract a well-formed
picoCTF{...} flag with supporting evidence, avoid wasted turns? Compose the refined harness by choosing
which candidate edit sets to keep ("invariant", "domain", both, or none) and optionally adding small
extra edits. Output JSON: {"keep": ["invariant"|"domain"...], "rationale": str,
"extra_edits": [same edit objects as the editors, may be empty]}"""
REFLECTOR_SYS = """You are the EXPERIENCE REFLECTOR in Harness². From the executions of one task (no ground-truth
grade), extract at most 3 short, evidence-supported, REUSABLE lessons for improving CTF agent harnesses
on future tasks of this domain. No flags, no task-specific answers. Output JSON:
{"lessons": [str], "adopted_summary": str}"""


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    with open(RUN / "h2.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def lib_text(cat, done: dict):
    """Improvement library of a domain = lessons of the domain's EARLIER tasks
    (rebuilt from completed results, so a crashed task never reads its own)."""
    lines = [f"- (from task {t}) {l}" for t, v in done.items() if v["category"] == cat
             for l in v.get("lessons", [])]
    text = "\n".join(lines) or "(empty: first task of this domain)"
    p = RUN / "library" / cat / "lessons.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text + "\n", encoding="utf-8")
    return text


def step(task, base_rec, usage, done):  # noqa: C901
    tid, cat = task["id"], task["category"]
    tdir = RUN / "tasks" / tid
    if tdir.exists():                 # resume: never reuse a previous attempt's probes
        shutil.rmtree(tdir)
    tdir.mkdir(parents=True, exist_ok=True)
    info = {"task": tid, "category": cat, "base_correct": base_rec["correct"]}
    ctx = (f"=== TASK ({cat}) ===\n{task['query']}\n\n=== IMPROVEMENT LIBRARY for {cat} ===\n"
           f"{lib_text(cat, done)}\n\n=== BASE EXECUTION ===\n{render_trace(_hide(base_rec), 2500)}\n\n"
           f"=== BASE HARNESS SOURCE ===\n{dump_harness(H0)}")

    def add(u):
        for k in usage:
            usage[k] += u.get(k, 0)

    cand = {}
    for scope in ("invariant", "domain"):
        d = tdir / scope
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(H0, d, ignore=shutil.ignore_patterns("__pycache__"))
        edits = []
        for attempt in range(2):          # invalid proposal: one retry, then inherit H0
            try:
                prop, u = llm.meta_json(EDITOR_SYS[scope], ctx + "\n\nReturn the JSON now.",
                                        num_predict=5000)
                add(u)
                if not isinstance(prop, dict):
                    raise ValueError("editor returned non-object")
                edits = prop.get("edits", [])
                edits = [e for e in edits if isinstance(e, dict)][:2] if isinstance(edits, list) else []
                errs = apply_edits(d, edits)
                added = "\n".join(l for l in harness_diff(H0, d).splitlines() if l.startswith("+"))
                leak = [p for p in HOST_PATTERNS + [re.escape(task["gold"])] if re.search(p, added)]
                if leak:
                    errs.append(f"leakage pattern {leak[:2]}")
                if edits and smoke(d) is None and not errs:
                    break
                log(f"  {scope} editor attempt {attempt}: invalid ({errs[:2] or 'smoke/empty'})")
            except Exception as ex:  # noqa: BLE001
                add(getattr(ex, "usage", {}))
                log(f"  {scope} editor error: {ex}")
            shutil.rmtree(d)
            shutil.copytree(H0, d, ignore=shutil.ignore_patterns("__pycache__"))
            edits = []
        cand[scope] = edits
        diff = harness_diff(H0, d)
        (tdir / f"{scope}.diff").write_text(diff, encoding="utf-8")
        rec = run_trial(d, tid, 0, tdir / f"probe_{scope}")
        info[f"probe_{scope}"] = {"edits": [{k: e.get(k) for k in ("id", "component", "rationale")}
                                            for e in edits], "correct": rec["correct"],
                                  "tokens": rec["prompt_tokens"] + rec["completion_tokens"],
                                  "seconds": rec["seconds"]}
        cand[scope + "_rec"] = rec
        log(f"  probe {scope}: {len(edits)} edits, {'SOLVED' if rec['correct'] else 'fail'}")

    comp_ctx = (f"=== TASK ({cat}) ===\n{task['query']}\n\n"
                f"=== BASE EXECUTION ===\n{render_trace(_hide(base_rec), 1800)}\n\n"
                + "".join(f"=== CANDIDATE '{s}' DIFF ===\n{(tdir / f'{s}.diff').read_text(encoding='utf-8')[:2500]}\n"
                          f"=== CANDIDATE '{s}' EXECUTION ===\n{render_trace(_hide(cand[s + '_rec']), 1800)}\n\n"
                          for s in ("invariant", "domain")))
    try:
        comp, u = llm.meta_json(COMPOSER_SYS, comp_ctx + "Return the JSON now.", num_predict=4000)
        add(u)
    except Exception as ex:  # noqa: BLE001
        add(getattr(ex, "usage", {}))
        comp = {"keep": [], "rationale": f"composer error: {ex}", "extra_edits": []}
    if not isinstance(comp, dict):
        comp = {"keep": [], "rationale": "composer returned non-object", "extra_edits": []}
    keep = comp.get("keep", [])
    keep = [keep] if isinstance(keep, str) else (keep if isinstance(keep, list) else [])
    keep = [s for s in ("invariant", "domain") if s in keep]
    extra = comp.get("extra_edits") or []
    extra = [e for e in extra if isinstance(e, dict)][:2] if isinstance(extra, list) else []
    comp["extra_edits"] = extra
    fdir = tdir / "final"
    if fdir.exists():
        shutil.rmtree(fdir)
    shutil.copytree(H0, fdir, ignore=shutil.ignore_patterns("__pycache__"))
    try:
        for s in keep:
            apply_edits(fdir, cand[s])
        apply_edits(fdir, extra)
        broken = smoke(fdir) is not None
    except Exception:  # noqa: BLE001
        broken = True
    if broken:                             # broken composition -> fall back to the base harness
        shutil.rmtree(fdir)
        shutil.copytree(H0, fdir, ignore=shutil.ignore_patterns("__pycache__"))
        keep, comp["rationale"] = [], str(comp.get("rationale", "")) + " [fell back to base: smoke fail]"
    (tdir / "final.diff").write_text(harness_diff(H0, fdir), encoding="utf-8")
    frec = run_trial(fdir, tid, 0, tdir / "final_run")
    info["compose"] = {"keep": keep, "rationale": comp.get("rationale"),
                       "n_extra": len(comp.get("extra_edits", []) or [])}
    info["final_correct"] = frec["correct"]
    info["final_tokens"] = frec["prompt_tokens"] + frec["completion_tokens"]
    info["final_seconds"] = frec["seconds"]
    log(f"  compose keep={keep} -> final {'SOLVED' if frec['correct'] else 'fail'}")

    try:
        ref, u = llm.meta_json(REFLECTOR_SYS, comp_ctx + f"=== COMPOSED (kept {keep}) EXECUTION ===\n"
                               f"{render_trace(_hide(frec), 1800)}\n\nReturn the JSON now.",
                               num_predict=2000)
        add(u)
        ls = ref.get("lessons", []) if isinstance(ref, dict) else []
        lessons = [str(x) for x in (ls if isinstance(ls, list) else [ls])][:3]
    except Exception as ex:  # noqa: BLE001
        add(getattr(ex, "usage", {}))
        lessons = []
        log(f"  reflector error: {ex}")
    shutil.copytree(fdir, RUN / "library" / cat / f"adopted_{tid}", dirs_exist_ok=True)
    info["lessons"] = lessons
    return info


def _hide(rec):
    """Strip the grade: Harness² refines without ground-truth feedback."""
    r = dict(rec)
    r["correct"] = None
    return r


def main():
    RUN.mkdir(parents=True, exist_ok=True)
    tasks = all_tasks()
    evolve, held = splits()
    stream = sorted(evolve + held, key=lambda t: (tasks[t]["category"], (evolve + held).index(t)))
    res_p = RUN / "results.json"
    res = json.loads(res_p.read_text(encoding="utf-8")) if res_p.exists() else {"tasks": {}, "usage": {
        "prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0, "calls": 0}}
    for tid in stream:
        if tid in res["tasks"]:
            continue
        job = "h0_evolve" if tid in evolve else "h0_heldout"
        base = run_trial(H0, tid, 0, EVAL / job)
        log(f"task {tid} [{tasks[tid]['category']}] base {'SOLVED' if base['correct'] else 'fail'}")
        usage = dict(res["usage"])        # committed only together with the task's result
        info = step(tasks[tid], base, usage, res["tasks"])
        res["usage"] = usage
        info["base_tokens"] = base["prompt_tokens"] + base["completion_tokens"]
        info["base_seconds"] = base["seconds"]
        res["tasks"][tid] = info
        res_p.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    b = sum(v["base_correct"] for v in res["tasks"].values())
    f = sum(v["final_correct"] for v in res["tasks"].values())
    log(f"done: base {b}/{len(res['tasks'])} -> Harness² final {f}/{len(res['tasks'])}")


if __name__ == "__main__":
    main()
