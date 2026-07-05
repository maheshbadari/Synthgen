"""Adversarial critic pass - a second LLM call that scores realism, label
correctness, cell conformance, and cliche-ness. Verdicts: accept | repair | reject.
"""
from __future__ import annotations
import json
from . import llm_client

CRITIC_TEMPLATE = """You are a strict data quality reviewer for {task_name} training data.

Cell spec the samples were generated for:
{cell_spec}

Task-specific review focus:
{critic_focus}

For each sample, score:
1. realism (1-5): would this text appear in the specified channel in real life?
2. labels (pass/fail): are ALL annotations correct AND complete? Flag missed
   annotations too, not just wrong ones.
3. cell_conformance (pass/fail): does it match the cell spec above?
4. cliche (pass/fail): fail on stock LLM patterns (generic names, template phrasing).

SAMPLES:
{samples}

Output a JSON array only:
[{{"id": "...", "realism": 4, "labels": "pass", "cell_conformance": "pass",
   "cliche": "pass", "reason": "", "verdict": "accept"}}]
Verdicts: accept (all pass, realism >= 3) / repair (fixable label issue,
include reason) / reject (unrealistic, non-conformant, or cliched)."""


def review(samples: list[dict], plugin: dict, cell_desc: str) -> dict[str, dict]:
    payload = [{"id": s["id"], "text": s["text"], "annotation": s["annotation"]}
               for s in samples]
    prompt = CRITIC_TEMPLATE.format(
        task_name=plugin["name"],
        cell_spec=cell_desc,
        critic_focus=plugin.get("critic_focus", "General correctness."),
        samples=json.dumps(payload, ensure_ascii=False, indent=1),
    )
    raw = llm_client.complete(prompt, model=llm_client.CRITIC_MODEL)
    try:
        reviews = llm_client.parse_json_array(raw)
    except Exception:
        return {}  # critic failure -> keep samples, flag as unreviewed
    return {str(r.get("id")): r for r in reviews if isinstance(r, dict)}
