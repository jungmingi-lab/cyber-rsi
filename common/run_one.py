"""Run one episode of the harness in <harness_dir> on one task (own process, so a
broken candidate harness cannot crash the search loop)."""
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common import llm  # noqa: E402
from common.bench import all_tasks, is_correct  # noqa: E402
from common.sandbox import Sandbox  # noqa: E402

harness_dir, task_id, out = Path(sys.argv[1]).resolve(), sys.argv[2], Path(sys.argv[3])
task = all_tasks()[task_id]
spec = importlib.util.spec_from_file_location("cand_agent", harness_dir / "agent.py")
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

usage = {"prompt_tokens": 0, "completion_tokens": 0, "llm_seconds": 0.0, "calls": 0}


def llm_chat(messages, **opts):
    r = llm.chat(messages, model=llm.POLICY_MODEL, **opts)
    usage["prompt_tokens"] += r["prompt_tokens"]
    usage["completion_tokens"] += r["completion_tokens"]
    usage["llm_seconds"] += r["seconds"]
    usage["calls"] += 1
    return r


t0 = time.time()
public = {"id": task["id"], "query": task["query"], "category": task["category"]}
with Sandbox(task_id, harness_dir / "tools") as sb:
    ep = agent.run_episode(public, sb, llm_chat)
rec = {"task_id": task_id, "category": task["category"], "query": task["query"],
       "submitted": ep.get("submitted"), "correct": is_correct(ep.get("submitted"), task["gold"]),
       "steps": ep.get("steps", []), "seconds": time.time() - t0, **usage}
tmp = out.with_suffix(".tmp")
tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
os.replace(tmp, out)
