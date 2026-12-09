"""Local LLM client (Ollama). Every call returns text plus token/time accounting.

Policy and meta roles both run on a local model so the experiment costs $0.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
POLICY_MODEL = os.environ.get("POLICY_MODEL", "qwen3:8b")
META_MODEL = os.environ.get("META_MODEL", "qwen3:8b")


def chat(messages, model=None, think=False, temperature=0.2, num_ctx=8192,
         num_predict=512, retries=3, timeout=1800, seed=None):
    body = {
        "model": model or POLICY_MODEL,
        "messages": messages,
        "think": think,
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": num_ctx,
                    "num_predict": num_predict,
                    "seed": int(os.environ.get("LLM_SEED", "1")) if seed is None else seed},
    }
    data = json.dumps(body).encode()
    last = None
    for a in range(retries):
        t0 = time.time()
        try:
            req = urllib.request.Request(OLLAMA + "/api/chat", data=data,
                                         headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read())
            msg = d.get("message", {})
            return {
                "text": msg.get("content", "") or "",
                "thinking": msg.get("thinking", "") or "",
                "prompt_tokens": d.get("prompt_eval_count", 0) or 0,
                "completion_tokens": d.get("eval_count", 0) or 0,
                "seconds": time.time() - t0,
            }
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(5 * (a + 1))
    raise RuntimeError(f"ollama chat failed: {last}")


def extract_json(text: str):
    """First JSON object in the reply. Decodes from each '{' with raw_decode so
    code fences INSIDE string values (skill markdown, scripts) do not cut it;
    an outer ```json fence is just skipped as prefix text."""
    dec = json.JSONDecoder(strict=False)   # small models emit raw newlines inside strings
    t = text.strip()
    best = None
    for i, ch in enumerate(t):
        if ch == "{":
            try:
                obj, _ = dec.raw_decode(t, i)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                return obj
            best = best or obj
    if best is not None:
        return best
    raise ValueError("no JSON object in reply: " + text[:300])


class MetaJSONError(RuntimeError):
    def __init__(self, msg, usage):
        super().__init__(msg)
        self.usage = usage


def meta_json(system: str, prompt: str, num_predict=3000, think=True, tries=3):
    """A meta-role (analyst / proposer / critic / editor / composer / reflector)
    call that must return one JSON object. Returns (obj, usage); on failure
    raises MetaJSONError carrying the usage spent, so callers can account it."""
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "seconds": 0.0, "calls": 0}
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    err = None
    for _ in range(tries):
        try:
            r = chat(msgs, model=META_MODEL, think=think, temperature=0.4,
                     num_ctx=16384, num_predict=num_predict)
        except Exception as e:  # noqa: BLE001
            raise MetaJSONError(f"meta_json transport failed: {e}", usage) from e
        for k in ("prompt_tokens", "completion_tokens", "seconds"):
            usage[k] += r[k]
        usage["calls"] += 1
        try:
            return extract_json(r["text"]), usage
        except ValueError as e:
            err = e
            if not r["text"].strip():
                think = False   # thinking used the whole budget: answer directly next time
            msgs = msgs[:2] + [{"role": "assistant", "content": r["text"][:2000] or "(empty)"},
                               {"role": "user", "content": "That was not valid JSON. "
                                "Reply with ONLY the JSON object."}]
    raise MetaJSONError(f"meta_json failed: {err}", usage)
