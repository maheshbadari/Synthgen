"""Composes one generator prompt per matrix cell.

A cell = one concrete value picked from every selected UVL axis x every
selected task axis. The composer stitches three blocks:
  1. UVL block   - "how people write" (channel, register, dialect, noise...)
  2. Task block  - the plugin's axes + output schema + labeling rules
  3. Client block - the user's free-text nuance, verbatim
"""
from __future__ import annotations
import json

OUTPUT_SPECS = {
    "ner": (
        'Output a JSON array only, no prose, no markdown fences. Each item:\n'
        '{"text": "...", "entities": [{"span": "...", "start": 0, "end": 0, '
        '"label": "..."}]}\n'
        "start/end are character offsets into text; text[start:end] must equal span."
    ),
    "classification": (
        'Output a JSON array only, no prose, no markdown fences. Each item:\n'
        '{"text": "...", "label": "..."}'
    ),
    "keyphrase": (
        'Output a JSON array only, no prose, no markdown fences. Each item:\n'
        '{"text": "...", "keyphrases": ["...", "..."]}\n'
        "Every keyphrase must appear verbatim in text."
    ),
    "pos": (
        'Output a JSON array only, no prose, no markdown fences. Each item:\n'
        '{"tokens": ["...", "..."], "tags": ["...", "..."]} with equal lengths.'
    ),
}

ANTI_TEMPLATE_RULES = (
    "- No two samples may share sentence structure or opening words.\n"
    "- Avoid stock LLM patterns: no 'John Smith', 'Acme Corp', no suspiciously "
    "round numbers everywhere, no repeated phrasing across samples.\n"
    "- Each sample must plausibly appear in the specified channel in real life."
)


def compose(plugin: dict, cell: dict[str, tuple[str, str]],
            free_text: str, n_samples: int,
            extra_annotations: list | None = None,
            seeds: list | None = None) -> str:
    """cell maps axis_name -> (value_key, prompt_hint)."""
    uvl_lines, task_lines = [], []
    for axis, (key, hint) in cell.items():
        line = f"- {axis}: {key} -> {hint}"
        (task_lines if axis.startswith("task.") else uvl_lines).append(line)

    labels = plugin.get("output_schema", {}).get("labels", [])
    extra = plugin.get("output_schema", {}).get("extra_fields", {})
    extra_txt = "".join(f"\nAdditionally include field '{k}': {v}" for k, v in extra.items())
    for a in (extra_annotations or []):
        where = ("in EVERY entity object" if getattr(a, "scope", "sample") == "entity"
                 else "at the top level of every item")
        extra_txt += f"\nAdditionally include field '{a.name}' {where}: {a.instruction}"

    seed_block = ""
    if seeds:
        seed_block = (
            "SEED ENTITIES (REAL, pre-verified). Each sample must embed EXACTLY ONE\n"
            "seed VERBATIM - character-for-character, no reformatting - and annotate\n"
            "it with the given label. Write natural context around it.\n"
            "SEED_LIST_JSON: " + json.dumps(
                [{"seed": s["seed"], "label": s.get("label")} for s in seeds],
                ensure_ascii=False))

    parts = [
        "You generate realistic text samples for NLP training data.",
        seed_block,
        f"TASK: {plugin['name']} - {plugin.get('description', '')}",
        "WRITE EACH SAMPLE AS (universal variation spec):",
        "\n".join(uvl_lines),
        "TASK-SPECIFIC SPEC:",
        "\n".join(task_lines) if task_lines else "- (defaults)",
        f"LABEL SET: {json.dumps(labels)}" if labels else "",
        ("CLIENT INSTRUCTIONS (follow exactly):\n" + free_text) if free_text.strip() else "",
        "RULES:\n" + ANTI_TEMPLATE_RULES,
        OUTPUT_SPECS[plugin.get("output_type", "ner")] + extra_txt,
        f"Generate exactly {n_samples} samples.",
    ]
    return "\n\n".join(p for p in parts if p)
