"""Entity providers: ground generation in real (or grammar-derived) entities.

Two-phase generation: (1) sample entity seeds from a provider, (2) the LLM
writes context AROUND the seeds, which must appear verbatim. Realism and
annotation correctness improve because the entity is no longer imagined.

Provider kinds (declared per plugin in YAML under `entity_provider`):
- llm_inventory      cached, reviewable entity lists (POI names, address
                     components). Propose once -> review -> freeze, exactly
                     like locale profiles. CSV import is the alternative path
                     for OSM/Wikidata extracts (better long-tail coverage).
- composite_address  real skeleton components (locality/city/postal/street)
                     + FABRICATED house numbers. Never real residential
                     addresses: format-authentic and privacy-clean.
- datetime_grammar   programmatic format grammar; surface + ISO normalization
                     are correct BY CONSTRUCTION, no annotation possible to
                     get wrong. Locale vocabulary (month/relative words) comes
                     from the locale profile's `datetime_vocab`.
"""
from __future__ import annotations
import csv
import json
import os
import random
import yaml

from . import llm_client

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INV_DIR = os.path.join(BASE, "config", "inventories")

INVENTORY_PROMPTS = {
    "poi": """You are compiling REAL points of interest for NLP data grounding.
LOCALE: {locale} | REGION: {region}
List only places you are CONFIDENT actually exist - famous landmarks, monuments,
parks, malls, airports, railway/metro/bus stations, hospitals, stadiums, temples
and other worship places, well-known restaurants/markets. If unsure, EXCLUDE.
Output JSON array only:
[{{"name": "official name", "type": "park|mall|station|...",
   "colloquial": ["names locals actually use, if any"]}}]
Provide up to {n} entries.""",
    "address_components": """You are compiling REAL address skeleton components
for NLP data grounding. LOCALE: {locale} | REGION: {region}
List only localities/areas you are CONFIDENT exist, each with its city and a
plausible-correct postal code, plus 2-3 real street/road names in it.
NEVER include house numbers or full residential addresses.
Output JSON array only:
[{{"locality": "...", "city": "...", "postal_code": "...",
   "streets": ["...", "..."]}}]
Provide up to {n} entries.""",
}


def _inv_path(kind: str, locale: str, region: str) -> str:
    safe = f"{kind}__{locale}__{region}".replace("/", "_").replace(" ", "_").lower()
    return os.path.join(INV_DIR, f"{safe}.yaml")


def get_inventory(kind: str, locale: str, region: str, n: int = 60) -> dict:
    """Cached propose-once inventory. status: draft until a human approves;
    drafts ARE usable but every sample generated from a draft is tagged so
    review debt stays visible."""
    path = _inv_path(kind, locale, region)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)
    prompt = INVENTORY_PROMPTS[kind].format(locale=locale, region=region, n=n)
    try:
        items = llm_client.parse_json_array(llm_client.complete(prompt, max_tokens=8000))
    except Exception:
        items = []
    inv = {"kind": kind, "locale": locale, "region": region,
           "status": "draft", "source": "llm_proposed", "items": items}
    save_inventory(inv)
    return inv


def save_inventory(inv: dict) -> dict:
    os.makedirs(INV_DIR, exist_ok=True)
    with open(_inv_path(inv["kind"], inv["locale"], inv["region"]), "w",
              encoding="utf-8") as f:
        yaml.safe_dump(inv, f, allow_unicode=True, sort_keys=False)
    return inv


def import_csv_inventory(kind: str, locale: str, region: str, csv_path: str) -> dict:
    """OSM/Wikidata/internal extracts beat LLM lists on the long tail."""
    with open(csv_path, newline="", encoding="utf-8") as f:
        items = list(csv.DictReader(f))
    for it in items:  # allow pipe-separated list columns
        for k, v in list(it.items()):
            if isinstance(v, str) and "|" in v:
                it[k] = [x.strip() for x in v.split("|")]
    return save_inventory({"kind": kind, "locale": locale, "region": region,
                           "status": "approved", "source": f"csv:{os.path.basename(csv_path)}",
                           "items": items})


# ---------------------------------------------------------------- seeds

def sample_poi_seeds(inv: dict, k: int, rng: random.Random) -> list[dict]:
    items = inv.get("items") or []
    if not items:
        return []
    out = []
    for it in rng.sample(items, min(k, len(items))):
        names = [it.get("name", "")] + list(it.get("colloquial") or [])
        name = rng.choice([n for n in names if n])
        out.append({"seed": name, "label": "POI",
                    "meta": {"place_type": it.get("type", ""), "official": it.get("name", "")}})
    return out


DEFAULT_HOUSE_STYLES = ["#{a}", "{a}", "{a}-{b}-{c}", "{d}"]


def _fab_house(rng: random.Random, styles: list[str] | None = None) -> str:
    """House-number STYLE is locale data too: de '{a}' or '{a}a',
    ja '{b}-{a}-{c}' (chome-ban-go), ru '{a}' with korpus via template."""
    style = rng.choice(styles or DEFAULT_HOUSE_STYLES)
    return style.format(a=rng.randint(1, 200), b=rng.randint(1, 20),
                        c=rng.randint(1, 99), d=rng.randint(101, 1604))


DEFAULT_ADDRESS_TEMPLATES = [   # fallback only; locale profiles OVERRIDE these
    "{HOUSE_NO}, {STREET}, {LOCALITY}, {CITY}, {POSTAL_CODE}",
    "{HOUSE_NO} {STREET}, {LOCALITY}, {CITY} {POSTAL_CODE}",
]

_SLOT = __import__("re").compile(r"\{([A-Z_]+)\}")


def compose_from_template(template: str, values: dict) -> tuple[str, list[dict]]:
    """Fill {LABEL} slots; return (text, component spans with offsets).
    Offsets are exact BY CONSTRUCTION - no LLM annotation can get them wrong."""
    out, spans, pos, last = [], [], 0, 0
    for m in _SLOT.finditer(template):
        literal = template[last:m.start()]
        out.append(literal); pos += len(literal)
        label = m.group(1)
        val = str(values.get(label, "")).strip()
        if val:
            spans.append({"label": label, "span": val,
                          "start": pos, "end": pos + len(val)})
            out.append(val); pos += len(val)
        last = m.end()
    out.append(template[last:])
    text = "".join(out)
    # collapse doubled separators left by empty optional slots
    import re as _re
    cleaned = _re.sub(r"(, ){2,}", ", ", _re.sub(r"\s{2,}", " ", text)).strip(" ,")
    if cleaned != text:  # recompute offsets against cleaned text
        spans2 = []
        cursor = 0
        for s in spans:
            i = cleaned.find(s["span"], cursor)
            if i < 0:
                continue
            spans2.append({**s, "start": i, "end": i + len(s["span"])})
            cursor = i + len(s["span"])
        return cleaned, spans2
    return text, spans


def sample_address_seeds(inv: dict, k: int, rng: random.Random,
                         templates: list[str] | None = None,
                         house_styles: list[str] | None = None) -> list[dict]:
    """Real skeleton components + fabricated house numbers, composed through
    LOCALE-SUPPLIED templates - field ORDER is per-locale data, not code.
    de_DE: "{STREET} {HOUSE_NO}, {POSTAL_CODE} {CITY}"
    ja_JP: "\u3012{POSTAL_CODE} {CITY}{LOCALITY}{HOUSE_NO}"
    ru_RU: "\u0443\u043b. {STREET}, \u0434. {HOUSE_NO}, {CITY}, {POSTAL_CODE}"
    """
    items = inv.get("items") or []
    if not items:
        return []
    templates = templates or DEFAULT_ADDRESS_TEMPLATES
    out = []
    for it in (rng.choice(items) for _ in range(k)):
        values = {"HOUSE_NO": _fab_house(rng, house_styles),
                  "STREET": rng.choice(it.get("streets") or [""]),
                  "LOCALITY": it.get("locality", ""), "CITY": it.get("city", ""),
                  "POSTAL_CODE": str(it.get("postal_code", "")),
                  "REGION_STATE": it.get("region", "")}
        seed, comp = compose_from_template(rng.choice(templates), values)
        out.append({"seed": seed, "label": None,
                    "meta": {"components": values, "component_spans": comp}})
    return out


# ------------------------------------------------- datetime format grammar

MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July",
             "August", "September", "October", "November", "December"]
REL_EN = {"today": 0, "tomorrow": 1, "day after tomorrow": 2, "yesterday": -1,
          "next week": 7, "in 2 days": 2, "in 3 days": 3}


def datetime_grammar_seeds(k: int, rng: random.Random, ref_date: str = "2026-07-05",
                           vocab: dict | None = None) -> list[dict]:
    """Surface form + ISO normalization, correct by construction.
    vocab (from locale profile datetime_vocab) overrides month/relative words."""
    import datetime as dt
    ref = dt.date.fromisoformat(ref_date)
    months = (vocab or {}).get("months") or MONTHS_EN
    rel = (vocab or {}).get("relative") or REL_EN
    out = []
    for _ in range(k):
        d = ref + dt.timedelta(days=rng.randint(-30, 90))
        kind = rng.choice(["numeric", "written", "relative", "time", "range"])
        if kind == "numeric":
            sep = rng.choice(["-", "/", "."])
            order = rng.choice(["dmy", "ymd", "mdy"])
            span = {"dmy": f"{d.day:02d}{sep}{d.month:02d}{sep}{d.year}",
                    "ymd": f"{d.year}{sep}{d.month:02d}{sep}{d.day:02d}",
                    "mdy": f"{d.month}{sep}{d.day}{sep}{str(d.year)[2:]}"}[order]
            out.append({"seed": span, "label": "DATE", "meta": {"normalized": d.isoformat()}})
        elif kind == "written":
            m = months[d.month - 1]
            span = rng.choice([f"{d.day} {m}", f"{m} {d.day}", f"{d.day} {m[:3]}",
                               f"{d.day}th {m}" if str(d.day)[-1] not in "123" else f"{d.day} {m}"])
            out.append({"seed": span, "label": "DATE", "meta": {"normalized": d.isoformat()}})
        elif kind == "relative":
            word, delta = rng.choice(list(rel.items()))
            nd = ref + dt.timedelta(days=delta)
            out.append({"seed": word, "label": "RELATIVE_DATE",
                        "meta": {"normalized": nd.isoformat()}})
        elif kind == "time":
            h, m = rng.randint(0, 23), rng.choice([0, 15, 30, 45])
            span = rng.choice([f"{h:02d}:{m:02d}",
                               f"{(h - 1) % 12 + 1}.{m:02d} {'pm' if h >= 12 else 'am'}",
                               f"{(h - 1) % 12 + 1} {'PM' if h >= 12 else 'AM'}" if m == 0
                               else f"{(h - 1) % 12 + 1}:{m:02d} {'pm' if h >= 12 else 'am'}"])
            out.append({"seed": span, "label": "TIME", "meta": {"normalized": f"{h:02d}:{m:02d}"}})
        else:
            h1 = rng.randint(7, 18); h2 = h1 + rng.randint(1, 4)
            span = f"{(h1 - 1) % 12 + 1}{'am' if h1 < 12 else 'pm'}-{(h2 - 1) % 12 + 1}{'am' if h2 < 12 else 'pm'}"
            out.append({"seed": span, "label": "TIME_RANGE",
                        "meta": {"normalized": f"{h1:02d}:00/{h2:02d}:00"}})
    return out


def get_seeds(plugin: dict, req, cell_index: int, rng: random.Random) -> tuple[list[dict], str]:
    """-> (seeds, inventory_status). Empty seeds = free generation (unchanged)."""
    cfg = plugin.get("entity_provider")
    if not cfg:
        return [], ""
    k = int(cfg.get("per_cell", 4))
    locale = req.locale_profile or "unspecified"
    region = ""
    sel = req.task_selection.get("region_focus")
    if sel is not None and sel.text:
        region = sel.text.strip()
    kind = cfg.get("kind")
    if kind == "datetime_grammar":
        ref = "2026-07-05"
        rsel = req.task_selection.get("reference_date")
        if rsel is not None and rsel.text:
            ref = rsel.text.strip()
        return datetime_grammar_seeds(k, rng, ref), "grammar"
    if kind in ("llm_inventory", "composite_address"):
        inv_kind = "address_components" if kind == "composite_address" else cfg.get("inventory_kind", "poi")
        inv = get_inventory(inv_kind, locale, region or "general")
        if kind == "composite_address":
            templates = None
            from .locale_profiles import get_profile
            prof = get_profile(plugin.get("id", ""), locale) if req.locale_profile else None
            house_styles = None
            if prof:
                templates = prof.get("address_templates") or templates
                house_styles = prof.get("house_number_styles")
            return (sample_address_seeds(inv, k, rng, templates, house_styles),
                    inv.get("status", "draft"))
        return sample_poi_seeds(inv, k, rng), inv.get("status", "draft")
    return [], ""
