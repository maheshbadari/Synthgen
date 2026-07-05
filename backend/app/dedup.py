"""Three-level duplicate control, tuned for training/testing NLP models.

Level 1 - exact text: same normalized string twice is never useful.
Level 2 - delexicalized template: entity spans replaced by <LABEL>, digits
          normalized. Catches the real killer for model training: the same
          sentence skeleton recycled with different entity fillers
          ("pkg arriving tmrw at 5pm" == "pkg arriving Friday at 6pm").
Level 3 - entity frequency cap: the same (surface form, label) may appear at
          most `cap` times. Deliberately a cap, NOT a hard dedup - the same
          entity in genuinely different contexts teaches context-invariance.
          Set cap=1 for test sets where entity reuse must be forbidden.
"""
from __future__ import annotations
import hashlib
import re
from collections import Counter


def _norm(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"\d", "#", text)          # 5pm == 6pm at template level
    text = re.sub(r"\s+", " ", text)
    return text


def _digest(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def delex_template(sample: dict) -> str:
    """Replace annotated spans with their labels, then normalize."""
    text = sample.get("text", "")
    ents = sorted(sample.get("entities", []), key=lambda e: -e.get("start", 0))
    for e in ents:
        s, t = e.get("start", -1), e.get("end", -1)
        if 0 <= s < t <= len(text):
            text = text[:s] + f"<{e.get('label', 'ENT')}>" + text[t:]
    for kp in sample.get("keyphrases", []):
        text = text.replace(kp, "<KP>")
    return _norm(text)


class DedupGuard:
    def __init__(self, entity_value_cap: int = 5):
        self.exact: set[str] = set()
        self.templates: set[str] = set()
        self.entity_counts: Counter = Counter()
        self.cap = max(1, entity_value_cap)

    def check(self, sample: dict) -> tuple[bool, str]:
        """-> (accept, reason_if_rejected). Mutates state only on accept."""
        text_h = _digest(_norm(sample.get("text", "")))
        if text_h in self.exact:
            return False, "duplicate: exact text"
        tmpl_h = _digest(delex_template(sample))
        if tmpl_h in self.templates:
            return False, "duplicate: same context template"
        ent_keys = [( _norm(e.get("span", "")), e.get("label", ""))
                    for e in sample.get("entities", [])]
        for k in ent_keys:
            if self.entity_counts[k] >= self.cap:
                return False, f"entity cap: '{k[0]}' as {k[1]} seen {self.cap}x"
        # accept -> record
        self.exact.add(text_h)
        self.templates.add(tmpl_h)
        for k in ent_keys:
            self.entity_counts[k] += 1
        return True, ""
