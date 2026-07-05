"""Silver labeling for POS: generate raw text via the matrix, tag with a real
tagger, and only send disagreements/uncertain tokens to an LLM adjudicator.

Why not LLM-label directly: LLM POS tags are unreliable, especially for
code-mixed and low-resource text - exactly this framework's target data.
Stanza (or any UD tagger) is the quality path; the heuristic fallback exists
only so the pipeline runs without the dependency, and every sample it touches
is tagged silver_source=heuristic so nobody mistakes it for real supervision.
"""
from __future__ import annotations
import re

_STANZA = {}


def _get_stanza(lang: str):
    if lang in _STANZA:
        return _STANZA[lang]
    try:
        import stanza
        nlp = stanza.Pipeline(lang=lang, processors="tokenize,pos",
                              verbose=False, download_method=None)
    except Exception:
        nlp = None
    _STANZA[lang] = nlp
    return nlp


_HEUR = [
    (re.compile(r"^\d+([.,:/-]\d+)*$"), "NUM"),
    (re.compile(r"^[.,!?;:()\"'-]+$"), "PUNCT"),
    (re.compile(r"^(the|a|an)$", re.I), "DET"),
    (re.compile(r"^(and|or|but)$", re.I), "CCONJ"),
    (re.compile(r"^(in|on|at|to|by|for|of|with|from)$", re.I), "ADP"),
    (re.compile(r"^(i|you|he|she|it|we|they|me|him|her|us|them)$", re.I), "PRON"),
    (re.compile(r"^(is|am|are|was|were|be|been|will|would|can|could|shall|should|has|have|had|do|does|did)$", re.I), "AUX"),
    (re.compile(r".*(ly)$", re.I), "ADV"),
    (re.compile(r".*(ing|ed|ate|ify|ise|ize)$", re.I), "VERB"),
    (re.compile(r"^[A-Z].*"), "PROPN"),
]


def _heuristic_tag(text: str) -> tuple[list[str], list[str]]:
    tokens = re.findall(r"\w+|[^\w\s]", text, re.UNICODE)
    tags = []
    for t in tokens:
        for pat, tag in _HEUR:
            if pat.match(t):
                tags.append(tag)
                break
        else:
            tags.append("NOUN")
    return tokens, tags


def silver_label(text: str, lang: str = "en") -> dict:
    """-> {tokens, tags, silver_source}. UPOS tagset."""
    nlp = _get_stanza(lang.split("_")[0])
    if nlp is not None:
        doc = nlp(text)
        tokens, tags = [], []
        for sent in doc.sentences:
            for w in sent.words:
                tokens.append(w.text)
                tags.append(w.upos)
        return {"tokens": tokens, "tags": tags, "silver_source": "stanza"}
    tokens, tags = _heuristic_tag(text)
    return {"tokens": tokens, "tags": tags, "silver_source": "heuristic"}
