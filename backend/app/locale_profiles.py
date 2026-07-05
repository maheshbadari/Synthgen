"""Locale profiles: propose once -> review -> freeze -> reuse.

The first time a (plugin, locale) pair is requested, an LLM drafts the
locale-specific nuances (axis values, extra labels, notes). The draft is
saved as YAML under config/locale_profiles/ with status=draft. A human
approves (ideally a native speaker, once per locale); after that every job
reuses the frozen profile identically - never re-derived per request, so
cross-language datasets stay comparable and coverage stays auditable.
"""
from __future__ import annotations
import json
import os
import yaml

from . import llm_client

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFILE_DIR = os.path.join(BASE, "config", "locale_profiles")

PROPOSE_TEMPLATE = """You are a localization expert preparing NLP training data
coverage for a new locale. Be conservative: only include conventions you are
confident are real for this locale. If unsure about an item, EXCLUDE it -
a native reviewer will extend the list; wrong items silently poison datasets.

LOCALE: {locale}
For axes marked locale_scoped you MUST propose the full set of real address/format
conventions for this locale (component ordering, administrative hierarchy,
script direction quirks, both systems if the locale has parallel ones like KO).
TASK: {task_name} - {task_desc}
TASK AXES (propose additional locale-specific values for any that apply):
{axes_json}
CURRENT LABEL SET: {labels}

Propose locale-specific nuances as JSON only, no prose:
{{
  "axis_values": {{"<axis_name>": [{{"key": "snake_case_id",
      "hint": "one-line generator instruction with a concrete example"}}]}},
  "house_number_styles": ["number style patterns using {a} {b} {c} placeholders, e.g. '{a}' plain, '{a}a' letter suffix, '{b}-{a}-{c}' block systems"],
  "address_templates": ["slot templates encoding this locale's REAL field order, e.g. '{STREET} {HOUSE_NO}, {POSTAL_CODE} {CITY}' - include 2-4 covering formal and conversational variants; slots: HOUSE_NO STREET LOCALITY CITY REGION_STATE POSTAL_CODE"],
  "postal_code_patterns": ["regex matching this locale's postal codes, e.g. \\d{{3}}-\\d{{4}}"],
  "extra_labels": ["LABEL_ONLY_IF_THIS_LOCALE_NEEDS_IT"],
  "notes": ["free-text nuance lines to inject into every prompt for this locale"],
  "confidence": "high|medium|low",
  "review_flags": ["items a native speaker should double-check"]
}}"""


def _path(plugin_id: str, locale: str) -> str:
    safe = locale.replace("/", "_")
    return os.path.join(PROFILE_DIR, f"{plugin_id}__{safe}.yaml")


def get_profile(plugin_id: str, locale: str) -> dict | None:
    p = _path(plugin_id, locale)
    if not os.path.exists(p):
        return None
    with open(p, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def propose_profile(plugin: dict, locale: str) -> dict:
    """Draft via LLM and persist with status=draft. Idempotent: returns the
    existing profile if one is already saved (draft or approved)."""
    existing = get_profile(plugin["id"], locale)
    if existing:
        return existing
    prompt = PROPOSE_TEMPLATE.format(
        locale=locale,
        task_name=plugin["name"],
        task_desc=plugin.get("description", ""),
        axes_json=json.dumps(
            {k: v.get("label", k) for k, v in plugin.get("task_axes", {}).items()},
            ensure_ascii=False),
        labels=json.dumps(plugin.get("output_schema", {}).get("labels", [])),
    )
    raw = llm_client.complete(prompt)
    try:
        body = llm_client.parse_json_array(raw)
        body = body[0] if isinstance(body, list) else body
    except Exception:
        body = {"axis_values": {}, "extra_labels": [], "notes": [],
                "confidence": "low", "review_flags": ["LLM output unparseable"]}
    profile = {"plugin_id": plugin["id"], "locale": locale,
               "status": "draft", "version": 1, **body}
    save_profile(profile)
    return profile


def save_profile(profile: dict) -> dict:
    os.makedirs(PROFILE_DIR, exist_ok=True)
    with open(_path(profile["plugin_id"], profile["locale"]), "w",
              encoding="utf-8") as f:
        yaml.safe_dump(profile, f, allow_unicode=True, sort_keys=False)
    return profile


def approve_profile(plugin_id: str, locale: str, edited: dict) -> dict:
    """Freeze the human-reviewed profile. `edited` carries the final
    axis_values / extra_labels / notes after ticks, unticks, and additions."""
    prof = get_profile(plugin_id, locale) or {"plugin_id": plugin_id,
                                              "locale": locale, "version": 0}
    prof.update(edited)
    prof["status"] = "approved"
    prof["version"] = int(prof.get("version", 0)) + 1
    return save_profile(prof)
