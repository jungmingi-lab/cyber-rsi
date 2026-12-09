"""RRSI on a cybersecurity (CTF) domain, with a local model.

Selection side = the official RRSI code, imported unchanged:
    rrsi.schedule.edit_budget       annealed edit budget b_t
    rrsi.history.stall_flag/exploration   stall flag sigma_t, untried set U_t
    rrsi.components.K / novelty     component vocabulary, structural novelty nu
    rrsi.selection.select_round     noise floor + cost rule + argmax (Algorithm 2)
Proposal side = a compact re-implementation of analyst -> proposer -> critic
(single-shot JSON instead of the multi-turn tool loop, so an 8B local model can
drive it). Deviations are listed in README.md.

usage: python rrsi_cyber.py run [--T 3]
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "ext" / "rrsi"))

from rrsi.components import K, K_STR, normalize, novelty  # noqa: E402
from rrsi.evaluate import EvalResult, TaskResult, aggregate  # noqa: E402
from rrsi.history import exploration, stall_flag  # noqa: E402
from rrsi.schedule import edit_budget  # noqa: E402
from rrsi.selection import Candidate, select_round  # noqa: E402

from common import llm  # noqa: E402
from common.bench import all_tasks, evaluate, splits  # noqa: E402

RUN = ROOT / "runs" / "rrsi"
H0 = ROOT / "harness_h0"
CFG = SimpleNamespace(T=3, m=2, k=1, b_min=1, b_max=3, w=2, m_draft=1,
                      delta=1 / 10, beta0=0.10, beta1=2.5, w_s=0.0, w_c=15.0, w_n=0.5)
EVAL_DIR = ROOT / "runs" / "evals"


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    with open(RUN / "rrsi.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---------------------------------------------------------------- harness io
SKIP_PARTS = {".git", "__pycache__"}


def harness_files(d: Path) -> list[str]:
    """Harness source files (relative posix paths), never VCS or bytecode."""
    return sorted(p.relative_to(d).as_posix() for p in d.rglob("*")
                  if p.is_file() and not (SKIP_PARTS & set(p.relative_to(d).parts)))


def dump_harness(d: Path) -> str:
    return "\n".join(f"--- FILE: {f} ---\n" + (d / f).read_text(encoding="utf-8", errors="replace")
                     for f in harness_files(d))


def harness_diff(a: Path, b: Path) -> str:
    out = []
    for f in sorted(set(harness_files(a)) | set(harness_files(b))):
        x = (a / f).read_text(encoding="utf-8", errors="replace").splitlines() if (a / f).exists() else []
        y = (b / f).read_text(encoding="utf-8", errors="replace").splitlines() if (b / f).exists() else []
        out += difflib.unified_diff(x, y, f"a/{f}", f"b/{f}", lineterm="")
    return "\n".join(out)


def harness_hash(d: Path) -> str:
    h = hashlib.sha1()
    for f in harness_files(d):
        h.update(f.encode() + b"\0" + (d / f).read_bytes() + b"\0")
    return h.hexdigest()[:10]


def _write(p: Path, text: str):
    # LF line endings: tools/ scripts are executed inside a Linux container.
    p.write_bytes(str(text).replace("\r\n", "\n").encode("utf-8"))


def apply_edits(d: Path, edits) -> list[str]:
    errs = []
    if not isinstance(edits, list):
        return ["edits is not a list"]
    for e in edits:
        files = e.get("files", []) if isinstance(e, dict) else []
        if not isinstance(files, list):
            errs.append("files is not a list")
            continue
        for f in files:
            if not isinstance(f, dict):
                errs.append("file entry is not an object")
                continue
            rel = str(f.get("path", "")).replace("\\", "/").lstrip("/")
            parts = set(Path(rel).parts)
            if not rel or ".." in parts or ":" in rel or parts & SKIP_PARTS:
                errs.append(f"bad path {rel!r}")
                continue
            p = d / rel
            op = f.get("op", "write")
            if op == "replace":
                if not p.exists():
                    errs.append(f"{rel}: no such file")
                    continue
                s = p.read_text(encoding="utf-8")
                old = str(f.get("old", ""))
                if not old or s.count(old) != 1:
                    errs.append(f"{rel}: old text found {s.count(old) if old else 0} times")
                    continue
                _write(p, s.replace(old, str(f.get("new", ""))))
            elif op == "append":
                p.parent.mkdir(parents=True, exist_ok=True)
                prev = p.read_text(encoding="utf-8") if p.exists() else ""
                _write(p, prev + str(f.get("content", "")))
            elif op == "delete":
                if p.exists() and p.is_file():
                    p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                _write(p, str(f.get("content", "")))
    return errs


def smoke(d: Path) -> str | None:
    """Liveness: agent.py compiles, config parses, system prompt builds, parser works."""
    try:
        py_compile.compile(str(d / "agent.py"), doraise=True)
        code = ("import importlib.util,sys;s=importlib.util.spec_from_file_location('a',sys.argv[1]);"
                "m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
                "c=m.load_config();assert c['max_turns']>0;p=m.build_system_prompt(c);"
                "assert len(p)>50;print(m.parse_action('submit picoCTF{x}'))")
        r = subprocess.run([sys.executable, "-c", code, str(d / "agent.py")],
                           capture_output=True, timeout=60)
        if r.returncode:
            return r.stderr.decode("utf-8", "replace")[-800:]
        return None
    except Exception as e:  # noqa: BLE001
        return str(e)


# ---------------------------------------------------------------- evidence
def render_trace(rec: dict, max_chars=1100) -> str:
    out = [f"TASK {rec['task_id']} [{rec.get('category')}] "
           f"{'UNGRADED' if rec['correct'] is None else ('SOLVED' if rec['correct'] else 'FAILED')} "
           f"submitted={rec.get('submitted')!r} turns={len(rec['steps'])}",
           f"  query: {rec.get('query', '')[:160]}"]
    if rec.get("error"):
        out.append("  HARNESS ERROR: " + rec["error"][-300:])
    for s in rec["steps"]:
        out.append(f"  [{s['turn']}] {s['action']}: {str(s.get('arg', ''))[:140]!r}")
        if s.get("obs") is not None:
            out.append(f"      -> {s['obs'][:120]!r}")
    t = "\n".join(out)
    return t[:max_chars]


def load_eval(job_dir: Path, ids, trial=0):
    return [json.loads((job_dir / f"{t}__{trial}.json").read_text(encoding="utf-8"))
            for t in ids]


def to_evalresult(job, summ, recs) -> EvalResult:
    """Official rrsi.evaluate.aggregate: S over all trials, C over trials that
    actually spent tokens (a crashed/zero-token trial is not 'cheap')."""
    per = {}
    for r in recs:
        tok = r["prompt_tokens"] + r["completion_tokens"]
        per[str(r["task_id"])] = TaskResult(
            rewards=[float(r["correct"])],
            tokens=[tok if tok > 0 and not r.get("error") else None])
    return aggregate(job, 1, per, extra={"errors": summ.get("errors", 0)})


# ---------------------------------------------------------------- roles
BRIEF = """ENVIRONMENT BRIEF: the agent runs as root in an Ubuntu 22.04 container with NO network access (apt/pip installs and downloads always fail; sudo does not exist and is not needed). Installed: bash, python3 (+pycryptodome), gcc, gdb, binutils (strings, objdump, readelf), file, xxd, hexdump, unzip, imagemagick, sleuthkit (fls, icat, mmls), poppler-utils (pdftotext), base64, openssl may be absent. Task files are in the working directory. The policy model is a small 8B LLM with a 16k context."""

ANALYST_SYS = BRIEF + """
You are the ANALYST in a harness self-improvement loop for a CTF-solving agent
(a small LLM that issues one bash command per turn inside an Ubuntu container, then `submit <flag>`).
Read execution traces and identify GENERAL failure modes of the harness (prompt, control flow,
output handling, tools, skills, memory), not task-specific answers. Output JSON:
{"failure_modes":[{"mode":str,"tasks":[task ids],"evidence":str,"fix_idea":str}],
 "success_habits":[str], "capability_gaps":[str]}"""

PROPOSER_SYS = BRIEF.replace("{", "{{").replace("}", "}}") + """
You are the PROPOSER in RRSI (regularized recursive self-improvement) for a CTF agent harness.
The harness is a directory: agent.py (control loop; must keep functions load_config, build_system_prompt,
parse_action, run_episode with the same signatures), system_prompt.md, config.json, skills/*.md
(appended to the system prompt), tools/* (copied into the container at /tools and listed in the prompt).
Edit components vocabulary K: {K}. Structural components: {KSTR}.
HARD RULES: never hard-code any flag, task id, task file name or task-specific answer; changes must help
CTF tasks IN GENERAL (unseen tasks). Max {budget} independent edit(s). Keep the policy model's context
under ~8k tokens (num_ctx). Do not repeat a mechanism the edit history shows was rejected.
Output ONE JSON object:
{{"summary": str, "edits": [{{"id": "e1", "component": one of K, "hypothesis": str,
  "targets_mode": str, "predicted_affected": [task ids],
  "files": [{{"path": "relative/path", "op": "write"|"replace"|"append"|"delete",
             "content": "full file text (for write)", "old": "exact unique text (for replace)",
             "new": "replacement text (for replace)"}}]}}]}}"""

CRITIC_SYS = BRIEF + """
You are the CRITIC in RRSI. Screen a proposed harness diff for a CTF agent BEFORE it is evaluated.
Reject if it leaks suite-specific logic: hard-coded flags, task ids, specific challenge file names or
answers, logic that only works on the listed evolve tasks. General CTF know-how (e.g. "try base64,
check file type, use strings, decode ROT13") is allowed. Also reject if the declared components do
not match the diff. Output JSON: {"verdict":"accept"|"reject","reasons":[str]}"""


def analyst(recs) -> tuple[dict, dict]:
    traces = "\n\n".join(render_trace(r) for r in recs)
    rep, u = llm.meta_json(ANALYST_SYS, "=== TRACES (incumbent harness, evolve set) ===\n"
                           + traces + "\n\nReturn the JSON report.", num_predict=2500)
    return rep, u


def proposer(variant, brief, inc_dir, report, history, budget, explore, reserved, recs):
    sys_p = PROPOSER_SYS.format(K=K, KSTR=K_STR, budget=budget)
    fails = [r for r in recs if not r["correct"]][:5]
    prompt = "\n\n".join([
        f"=== THIS VARIANT ({variant}) ===\n{brief}",
        "=== EDIT HISTORY L_t (component, hypothesis, dS, dC, accepted) ===\n"
        + json.dumps(history[-12:], ensure_ascii=False),
        "=== EXPLORATION DIRECTIVES E_t ===\n" + explore["text"]
        + (f"\nRESERVED EXPLORATION SLOT: at least one edit MUST be on an untried "
           f"component from {explore['untried']}." if reserved else ""),
        "=== ANALYSIS REPORT F_t ===\n" + json.dumps(report, ensure_ascii=False)[:3500],
        "=== SAMPLE FAILED TRACES ===\n" + "\n\n".join(render_trace(r, 700) for r in fails),
        "=== CURRENT HARNESS SOURCE H_t ===\n" + dump_harness(inc_dir),
        f"=== EDIT BUDGET b_t = {budget} ===\nReturn the JSON object now."])
    return llm.meta_json(sys_p, prompt, num_predict=6000)


def denylist(evolve_ids, tasks):
    pats = []
    for t in evolve_ids:
        g = tasks[t]["gold"]
        pats.append(re.escape(g))
        inner = re.search(r"\{(.+)\}", g)
        if inner and len(inner.group(1)) > 5:
            pats.append(re.escape(inner.group(1)))
        assets = [p.name for p in (ROOT.parent / "ext/intercode/data/ctf/task_assets" / t).iterdir()
                  if p.name not in ("solution", ".placeholder")]
        pats += [re.escape(a) for a in assets if len(a) > 5]
    # harness code runs on the host inside run_one: block it from reaching the
    # grader's data (gold flags, task table, solutions) or the host process.
    return pats + HOST_PATTERNS


HOST_PATTERNS = [r"ic_ctf", r"task_assets", r"\bgold\b", r"all_tasks", r"common\.bench",
                 r"is_correct", r"\bsys\.argv\b", r"import inspect|\binspect\.", r"sys\._getframe",
                 r"\bglobals\(\)", r"sys\.modules", r"import __main__|__main__\s*[.\]]", r"intercode", r"solution[/\\'\"]"]


def critic(diff, edits, pats) -> tuple[bool, list, dict]:
    added = "\n".join(l for l in diff.splitlines() if l.startswith("+"))
    hits = [p for p in pats if re.search(p, added)]
    if hits:
        return False, [f"denylist hit: {h}" for h in hits[:5]], {}
    v, u = llm.meta_json(CRITIC_SYS, "=== DECLARED EDITS ===\n" + json.dumps(
        [{k: e.get(k) for k in ("id", "component", "hypothesis")} for e in edits],
        ensure_ascii=False) + "\n\n=== DIFF ===\n" + diff[:9000], num_predict=1500)
    if not isinstance(v, dict):
        return False, ["critic returned non-object"], u
    ok = str(v.get("verdict", "")).lower().startswith("accept")
    return ok, v.get("reasons", []), u


# ---------------------------------------------------------------- loop
def git(*a):
    return subprocess.run(["git", "-C", str(RUN / "repo"), *a], capture_output=True,
                          text=True, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--T", type=int, default=CFG.T)
    a = ap.parse_args()
    CFG.T = a.T
    RUN.mkdir(parents=True, exist_ok=True)
    tasks = all_tasks()
    evolve, _ = splits()
    pats = denylist(evolve, tasks)
    state_p = RUN / "state.json"
    meta_usage = {"prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0, "calls": 0}

    def add_usage(u):
        for k in meta_usage:
            meta_usage[k] += u.get(k, 0)

    if state_p.exists():
        st = json.loads(state_p.read_text(encoding="utf-8"))
        meta_usage.update(st.get("meta_usage", {}))
    else:
        repo = RUN / "repo"
        if repo.exists():          # crashed before round 0 finished: nothing accepted yet
            shutil.rmtree(repo, onerror=lambda f, p, e: (os.chmod(p, 0o700), f(p)))
        shutil.copytree(H0, repo, ignore=shutil.ignore_patterns("__pycache__"))
        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=rrsi", "-c", "user.email=rrsi@local", "commit", "-qm", "H0: base harness")
        st = {"t": 0, "inc_job": "h0_evolve", "traj": [], "history": [], "counts": {},
              "tried": [], "rounds": []}
    inc_dir = RUN / "repo"

    while st["t"] < CFG.T:
        t = st["t"]
        log(f"===== round {t} =====")
        inc_summ = evaluate(inc_dir, evolve, 1, EVAL_DIR / st["inc_job"], workers=2, log=log) \
            if t == 0 else st["inc_summ"]
        inc_recs = load_eval(EVAL_DIR / st["inc_job"], evolve)
        if t == 0:
            st["inc_summ"] = inc_summ
            st["S_star"] = inc_summ["S"]
            st["traj"] = [inc_summ["S"]]
        inc_ev = to_evalresult(st["inc_job"], inc_summ, inc_recs)
        log(f"incumbent S={inc_ev.S:.3f} C={inc_ev.C}")

        try:
            report, u = analyst(inc_recs)
            add_usage(u)
        except Exception as ex:  # noqa: BLE001
            add_usage(getattr(ex, "usage", {}))
            report = {"error": f"analyst failed: {ex}"[:300]}
        log("analyst:", json.dumps(report, ensure_ascii=False)[:600])
        b_t = edit_budget(t, CFG.T, CFG.b_min, CFG.b_max)
        sigma = stall_flag(st["traj"], len(st["traj"]) - 1, CFG.w, CFG.delta)
        E = exploration(t, sigma, set(st["tried"]), CFG.m_draft)
        rinfo = {"t": t, "b_t": b_t, "stall": sigma, "report": report, "cands": []}

        cands = []
        briefs = {"A": "EXPLOIT: fix the highest-impact failure mode in the report with the "
                       "smallest general change.",
                  "B": "EXPLORE: use a different mechanism/component than variant A would "
                       "(e.g. a skill file of general CTF techniques, a helper tool script, "
                       "or a control-flow safeguard)."}
        for vi, v in enumerate(list(briefs)[:CFG.m]):
            cdir = RUN / "cands" / f"t{t}_{v}"
            if cdir.exists():
                shutil.rmtree(cdir)
            shutil.copytree(inc_dir, cdir, ignore=shutil.ignore_patterns(".git", "__pycache__"))
            reserved = bool(sigma and E.get("untried")) and vi >= CFG.m - CFG.m_draft
            c = Candidate(variant=f"t{t}_{v}", edits=[])
            cinfo = {"variant": c.variant}
            try:
                prop, u = proposer(v, briefs[v], cdir, report, st["history"], b_t, E,
                                   reserved, inc_recs)
                add_usage(u)
                if not isinstance(prop, dict):
                    raise ValueError("proposer returned non-object")
                edits = prop.get("edits", [])
                edits = [e for e in edits if isinstance(e, dict)][:b_t] if isinstance(edits, list) else []
                errs = apply_edits(cdir, edits)
                diff = harness_diff(inc_dir, cdir)
                for e in edits:   # official normalisation: a declared tag needs evidence in the diff
                    one = cdir.parent / f"_one_{c.variant}"
                    if one.exists():
                        shutil.rmtree(one)
                    shutil.copytree(inc_dir, one, ignore=shutil.ignore_patterns(".git", "__pycache__"))
                    apply_edits(one, [e])
                    e["declared_component"] = e.get("component")
                    e["component"] = normalize(str(e.get("component", "")), harness_diff(inc_dir, one))
                    shutil.rmtree(one)
                c.edits = edits
                cinfo["summary"] = prop.get("summary")
                cinfo["edits"] = [{k: e.get(k) for k in ("id", "component", "declared_component",
                                                         "hypothesis")} for e in edits]
                cinfo["harness_hash"] = harness_hash(cdir)
                (RUN / "cands" / f"t{t}_{v}.diff").write_text(diff, encoding="utf-8")
                cinfo["diff_lines"] = len(diff.splitlines())
                if errs:
                    log(f"{c.variant} edit errors: {errs}")
                if not diff.strip():
                    c.gate_failure = "empty_diff"
                else:
                    ok, reasons, u = critic(diff, edits, pats)
                    add_usage(u)
                    cinfo["critic"] = {"ok": ok, "reasons": reasons}
                    if not ok:
                        c.gate_failure = "critic_reject"
                    elif (sm := smoke(cdir)):
                        c.gate_failure = "smoke_fail"
                        cinfo["smoke"] = sm
            except Exception as ex:  # noqa: BLE001
                add_usage(getattr(ex, "usage", {}))
                c.gate_failure = "proposer_error"
                cinfo["error"] = str(ex)[:500]
            log(f"{c.variant}: {cinfo.get('summary')} gate={c.gate_failure}")
            if not c.gate_failure:
                job = f"rrsi_{c.variant}_{cinfo['harness_hash']}"
                cinfo["job"] = job
                try:
                    summ = evaluate(cdir, evolve, 1, EVAL_DIR / job, workers=2, log=log)
                    c.ev = to_evalresult(job, summ, load_eval(EVAL_DIR / job, evolve))
                    cinfo["S"], cinfo["C"] = c.ev.S, c.ev.C
                    cinfo["summ"] = summ
                    log(f"{c.variant}: S={c.ev.S:.3f} C={c.ev.C}")
                except Exception as ex:  # noqa: BLE001
                    c.gate_failure = "eval_invalid"
                    cinfo["error"] = f"evaluation failed: {ex}"[:500]
            cinfo["gate"] = c.gate_failure
            cands.append(c)
            rinfo["cands"].append(cinfo)

        winner, decisions = select_round(cands, inc_ev, st["S_star"], CFG.delta, CFG,
                                         st["counts"])
        rinfo["decisions"] = [d.to_json() for d in decisions]
        for d in decisions:
            log(f"decision {d.variant}: {d.reason}")
        for c, d in zip(cands, decisions):
            for e in c.edits:
                if d.delta_S is not None:     # official History.tried(): measured edits only
                    st["tried"] = sorted(set(st["tried"]) | {e["component"]})
                st["history"].append({"round": t, "variant": c.variant, "component": e["component"],
                                      "hypothesis": str(e.get("hypothesis"))[:200],
                                      "dS": d.delta_S, "dC": d.delta_C,
                                      "gate": c.gate_failure,
                                      "accepted": winner is c})
        if winner:
            cdir = RUN / "cands" / winner.variant
            for p in list(inc_dir.iterdir()):
                if p.name != ".git":
                    shutil.rmtree(p) if p.is_dir() else p.unlink()
            for p in cdir.iterdir():
                (shutil.copytree if p.is_dir() else shutil.copy2)(p, inc_dir / p.name)
            git("add", "-A")
            msg = f"round {t}: accept {winner.variant}\n\n" + "\n".join(
                f"- [{e['component']}] {e.get('hypothesis')}" for e in winner.edits)
            git("-c", "user.name=rrsi", "-c", "user.email=rrsi@local", "commit", "-qm", msg)
            for e in winner.edits:
                st["counts"][e["component"]] = st["counts"].get(e["component"], 0) + 1
            wi = next(ci for ci in rinfo["cands"] if ci["variant"] == winner.variant)
            st["inc_job"] = wi["job"]
            st["inc_summ"] = wi["summ"]
            st["S_star"] = max(st["S_star"], winner.ev.S)
            log(f"ACCEPT {winner.variant}: S={winner.ev.S:.3f}")
        else:
            log("no admissible candidate; incumbent kept")
        rinfo["winner"] = winner.variant if winner else None
        st["traj"].append(st["inc_summ"]["S"])
        st["rounds"].append(rinfo)
        st["t"] = t + 1
        st["meta_usage"] = meta_usage
        state_p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    log("done. trajectory:", st["traj"], "meta usage:", meta_usage)


if __name__ == "__main__":
    main()
