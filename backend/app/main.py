"""FastAPI entrypoint.

Run:  MOCK_LLM=1 uvicorn app.main:app --reload      (offline demo)
      ANTHROPIC_API_KEY=... uvicorn app.main:app     (real generation)
"""
from __future__ import annotations
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .models import GenerationRequest
from .orchestrator import JOBS, RESULTS, preview, start_job
from .entity_providers import get_inventory, import_csv_inventory, save_inventory
from .locale_profiles import approve_profile, get_profile, propose_profile
from .plugin_loader import load_plugins, ui_schema

app = FastAPI(title="SynthGen - two-layer synthetic data framework")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])


@app.get("/api/schema")
def get_schema():
    """UVL axes + all task plugins; the frontend renders itself from this."""
    return ui_schema()


@app.post("/api/preview")
def post_preview(req: GenerationRequest):
    return preview(req)


@app.post("/api/generate")
def post_generate(req: GenerationRequest):
    return start_job(req)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "unknown job")
    return JOBS[job_id]


@app.get("/api/jobs/{job_id}/samples")
def get_samples(job_id: str, offset: int = 0, limit: int = 50):
    if job_id not in RESULTS:
        raise HTTPException(404, "unknown job")
    return [s.model_dump() for s in RESULTS[job_id][offset:offset + limit]]


@app.get("/api/locale_profile/{plugin_id}/{locale}")
def get_or_propose_profile(plugin_id: str, locale: str):
    """Returns the saved profile, or drafts one via LLM on first request."""
    plugins = load_plugins()
    if plugin_id not in plugins:
        raise HTTPException(404, "unknown plugin")
    return get_profile(plugin_id, locale) or propose_profile(plugins[plugin_id], locale)


@app.post("/api/locale_profile/{plugin_id}/{locale}/approve")
def post_approve_profile(plugin_id: str, locale: str, edited: dict):
    """Freeze the human-reviewed profile (ticks/unticks/additions applied)."""
    return approve_profile(plugin_id, locale, edited)


@app.get("/api/inventory/{kind}/{locale}/{region}")
def get_or_propose_inventory(kind: str, locale: str, region: str):
    """Cached entity inventory; drafts one via LLM on first request."""
    return get_inventory(kind, locale, region)


@app.post("/api/inventory/{kind}/{locale}/{region}/approve")
def approve_inventory(kind: str, locale: str, region: str, edited: dict):
    """Freeze a reviewed inventory (items pruned/extended by a human)."""
    inv = get_inventory(kind, locale, region)
    inv["items"] = edited.get("items", inv["items"])
    inv["status"] = "approved"
    return save_inventory(inv)


@app.post("/api/inventory/{kind}/{locale}/{region}/import_csv")
def import_inventory(kind: str, locale: str, region: str, body: dict):
    """Import OSM/Wikidata/internal CSV extracts (server-side path)."""
    return import_csv_inventory(kind, locale, region, body["csv_path"])
