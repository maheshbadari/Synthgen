"""Loads the UVL config and task plugins from YAML.

Adding a new task = dropping one YAML file into plugins/. No code changes.
"""
from __future__ import annotations
import os
import yaml

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UVL_PATH = os.path.join(BASE, "config", "uvl.yaml")
LOCALES_PATH = os.path.join(BASE, "config", "locales.yaml")


def load_locales() -> dict:
    with open(LOCALES_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["languages"]
PLUGIN_DIR = os.path.join(BASE, "plugins")


def load_uvl() -> dict:
    with open(UVL_PATH, "r", encoding="utf-8") as f:
        uvl = yaml.safe_load(f)
    # registry-driven axes get their values generated, never hand-listed
    for axis in uvl["axes"].values():
        if axis.get("registry") == "locales":
            axis["values"] = {loc: hint
                              for lang in load_locales().values()
                              for loc, hint in lang["locales"].items()}
    return uvl


def load_plugins() -> dict[str, dict]:
    plugins: dict[str, dict] = {}
    for fname in sorted(os.listdir(PLUGIN_DIR)):
        if not fname.endswith((".yaml", ".yml")):
            continue
        with open(os.path.join(PLUGIN_DIR, fname), "r", encoding="utf-8") as f:
            plugin = yaml.safe_load(f)
        plugins[plugin["id"]] = plugin
    return plugins


def ui_schema() -> dict:
    """Everything the React frontend needs to render itself."""
    uvl = load_uvl()
    plugins = load_plugins()
    return {
        "uvl_axes": uvl["axes"],
        "locales": load_locales(),
        "plugins": [
            {
                "id": p["id"],
                "name": p["name"],
                "description": p.get("description", ""),
                "output_type": p.get("output_type"),
                "labels": p.get("output_schema", {}).get("labels", []),
                "task_axes": p.get("task_axes", {}),
            }
            for p in plugins.values()
        ],
    }
