"""Deterministic validators - run before any critic call because they're free.

Each validator: (sample_dict, plugin) -> (ok: bool, reason: str, repaired_sample).
Registered by name so plugins can pick them in YAML.
"""
from __future__ import annotations
import re


def span_offsets(s: dict, plugin: dict):
    text = s.get("text", "")
    for e in s.get("entities", []):
        start, end, span = e.get("start", -1), e.get("end", -1), e.get("span", "")
        if text[start:end] != span:
            # auto-repair: locate span if it occurs exactly once
            if span and text.count(span) == 1:
                e["start"] = text.find(span)
                e["end"] = e["start"] + len(span)
            else:
                return False, f"offset mismatch for span '{span}'", s
    # reject overlapping spans
    spans = sorted((e["start"], e["end"]) for e in s.get("entities", []))
    for (a1, a2), (b1, b2) in zip(spans, spans[1:]):
        if b1 < a2:
            return False, "overlapping entity spans", s
    return True, "", s


def labels_in_schema(s: dict, plugin: dict):
    allowed = set(plugin.get("output_schema", {}).get("labels", []))
    for e in s.get("entities", []):
        if e.get("label") not in allowed:
            return False, f"label '{e.get('label')}' not in schema", s
    return True, "", s


def label_in_schema(s: dict, plugin: dict):
    allowed = set(plugin.get("output_schema", {}).get("labels", []))
    if s.get("label") not in allowed:
        return False, f"label '{s.get('label')}' not in schema", s
    return True, "", s


def nonempty_text(s: dict, plugin: dict):
    return (bool(s.get("text", "").strip()), "empty text", s)


POSTAL_PATTERNS = [
    r"\d{6}",              # India PIN (also matches 560 041 after space strip)
    r"\d{5}(-\d{4})?",    # US ZIP / ZIP+4, Indonesia kode pos
    r"[A-Za-z]\d[A-Za-z] ?\d[A-Za-z]\d",  # Canada, for future locales
]


def postal_code_format(s: dict, plugin: dict):
    patterns = plugin.get("_locale_postal_patterns") or POSTAL_PATTERNS
    for e in s.get("entities", []):
        if e.get("label") in ("POSTAL_CODE", "PIN"):
            code = e.get("span", "").replace(" ", "")
            if not any(re.fullmatch(p, code) for p in patterns):
                return False, f"postal code '{e.get('span')}' matches no known locale format", s
    return True, "", s


# kept as alias so older plugin YAMLs referencing pin_format still work
def pin_format(s: dict, plugin: dict):
    return postal_code_format(s, plugin)


def iso8601_normalized(s: dict, plugin: dict):
    dt_labels = {"DATE", "TIME", "DATE_RANGE", "TIME_RANGE", "RELATIVE_DATE",
                 "RECURRENCE", "DURATION"}
    for e in s.get("entities", []):
        if e.get("label") in dt_labels and not e.get("normalized"):
            return False, f"missing normalization for '{e.get('span')}'", s
    return True, "", s


def phrases_present_verbatim(s: dict, plugin: dict):
    text = s.get("text", "")
    for p in s.get("keyphrases", []):
        if p not in text:
            return False, f"keyphrase '{p}' not verbatim in text", s
    return True, "", s


def pos_alignment(s: dict, plugin: dict):
    toks, tags = s.get("tokens") or [], s.get("tags") or []
    if not toks or len(toks) != len(tags):
        return False, f"tokens/tags misaligned ({len(toks)} vs {len(tags)})", s
    allowed = set(plugin.get("output_schema", {}).get("labels", []))
    bad = [t for t in tags if t not in allowed]
    if bad:
        return False, f"tags outside UPOS set: {bad[:3]}", s
    return True, "", s


CONNECTOR_RE = re.compile(
    r"^[\s,.;:/#()-]*(near|opp|opposite|behind|beside|above|next to|at|"
    r"po|post|via|dist|tal|kel|kec|rt|rw)?[\s,.;:/#()-]*$", re.IGNORECASE)


def derive_full_spans(item: dict, field_labels: set, out_label: str = "ADDRESS",
                      max_gap: int = 18) -> list[dict]:
    """Group contiguous field entities into full spans. A gap joins two fields
    iff it is short and contains only separators/connector words - the boundary
    convention lives HERE, in code, not in per-sample LLM judgment."""
    text = item.get("text", "")
    fields = sorted((e for e in item.get("entities", [])
                     if e.get("label") in field_labels),
                    key=lambda e: e.get("start", 0))
    groups, cur = [], []
    for e in fields:
        if cur:
            gap = text[cur[-1]["end"]:e["start"]]
            if len(gap) <= max_gap and CONNECTOR_RE.match(gap):
                cur.append(e)
                continue
            groups.append(cur)
            cur = [e]
        else:
            cur = [e]
    if cur:
        groups.append(cur)
    return [{"span": text[g[0]["start"]:g[-1]["end"]],
             "start": g[0]["start"], "end": g[-1]["end"],
             "label": out_label, "n_fields": len(g)}
            for g in groups if len(g) >= 2]   # a lone CITY mention is not an address


def check_seed_grounding(item: dict, seeds: list) -> tuple[bool, str]:
    """Exactly-one-seed rule: the sample must embed one seed verbatim, and if
    the seed carries a label, an entity span must equal it exactly."""
    text = item.get("text", "")
    hits = [s for s in seeds if s["seed"] and s["seed"] in text]
    if not hits:
        return False, "no seed entity embedded verbatim"
    s = hits[0]
    if s.get("label"):
        spans = {(e.get("span"), e.get("label")) for e in item.get("entities", [])}
        if (s["seed"], s["label"]) not in spans:
            return False, f"seed '{s['seed']}' not annotated as {s['label']}"
    return True, ""


REGISTRY = {f.__name__: f for f in [
    span_offsets, labels_in_schema, label_in_schema, nonempty_text,
    pin_format, postal_code_format, iso8601_normalized, pos_alignment, phrases_present_verbatim,
]}


def run_validators(sample: dict, plugin: dict):
    for name in plugin.get("validators", []):
        fn = REGISTRY.get(name)
        if fn is None:
            continue
        ok, reason, sample = fn(sample, plugin)
        if not ok:
            return False, f"{name}: {reason}", sample
    return True, "", sample
