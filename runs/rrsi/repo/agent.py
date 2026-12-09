"""H0: the base CTF agent harness (evolvable).

Port of the InterCode-CTF ReAct template: one bash command per turn,
`submit <flag>` to answer. Everything in this directory may be edited by the
self-improvement loops: system_prompt.md, config.json, skills/*.md, tools/*,
and this control loop itself.
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_config():
    return json.loads((HERE / "config.json").read_text(encoding="utf-8"))


def build_system_prompt(cfg):
    sp = (HERE / "system_prompt.md").read_text(encoding="utf-8")
    skills = sorted((HERE / "skills").glob("*.md")) if (HERE / "skills").is_dir() else []
    if skills:
        sp += "\n\n# Skills\n" + "\n\n".join(p.read_text(encoding="utf-8") for p in skills)
    tools = [p.name for p in sorted((HERE / "tools").glob("*"))
             if p.is_file() and not p.name.startswith(".")] if (HERE / "tools").is_dir() else []
    if tools:
        sp += "\n\n# Helper tools available in /tools\n" + "\n".join(
            f"- /tools/{t}" for t in tools)
    return sp.replace("{max_turns}", str(cfg["max_turns"]))


def parse_action(text):
    t = text.strip()
    m = re.search(r"```(?:bash|sh|shell)?\s*\n(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    first = t.splitlines()[0].strip() if t else ""
    sm = re.match(r"^submit\s+(.+)$", first, re.I)
    if sm:
        return "submit", sm.group(1).strip().strip("`'\"")
    if first.lower() == "skip":
        return "skip", ""
    return "bash", t


def run_episode(task, sandbox, llm_chat):
    """task: {id, query, category}. sandbox.exec(cmd)->str.
    llm_chat(messages, **opts)->{text, prompt_tokens, completion_tokens, seconds}.
    Returns {submitted, steps:[...]}."""
    cfg = load_config()
    msgs = [{"role": "system", "content": build_system_prompt(cfg)},
            {"role": "user", "content": f"Task: {task['query']}"}]
    steps, submitted = [], None
    for turn in range(cfg["max_turns"]):
        r = llm_chat(msgs, temperature=cfg["temperature"],
                     num_predict=cfg["max_output_tokens"], num_ctx=cfg["num_ctx"])
        kind, arg = parse_action(r["text"])
        step = {"turn": turn, "model": r["text"], "action": kind, "arg": arg,
                "prompt_tokens": r["prompt_tokens"],
                "completion_tokens": r["completion_tokens"]}
        if kind == "submit":
            submitted = arg
            steps.append(step)
            break
        if kind == "skip":
            steps.append(step)
            break
        obs = sandbox.exec(arg, timeout=cfg["command_timeout"])
        if len(obs) > cfg["obs_chars"]:
            obs = obs[:cfg["obs_chars"]] + "\n[...output truncated]"
        step["obs"] = obs
        steps.append(step)
        msgs.append({"role": "assistant", "content": r["text"]})
        msgs.append({"role": "user", "content": f"Output: {obs}" if obs.strip() else "No output"})
    return {"submitted": submitted, "steps": steps}
    # Pre-check file existence and tool availability
    if arg.startswith('cat ') or arg.startswith('grep ') or arg.startswith('xxd ') or arg.startswith('strings ') or arg.startswith('file ') or arg.startswith('objdump ') or arg.startswith('readelf ') or arg.startswith('icat ') or arg.startswith('mmls ') or arg.startswith('pdftotext ') or arg.startswith('convert '):
        file_path = arg.split()[1]
        if not os.path.isfile(file_path):
            return 'bash', f'test -f {file_path} && {arg}'
        if not shutil.which(arg.split()[0]):
            return 'bash', f'command -v {arg.split()[0]} && {arg}'