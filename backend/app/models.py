"""Pydantic models shared across the framework."""
from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel, Field


class CustomValue(BaseModel):
    """A user-added axis value the plugin/UVL author didn't anticipate."""
    key: str
    hint: str = ""          # injected into the prompt like built-in hints


class AxisSelection(BaseModel):
    """User's selection for one axis: value-keys, user-added values, or free text."""
    values: list[str] = Field(default_factory=list)
    custom: list[CustomValue] = Field(default_factory=list)
    text: Optional[str] = None


class ExtraAnnotation(BaseModel):
    """A user-defined annotation the plugin doesn't produce by default."""
    name: str
    instruction: str            # tells the generator how to fill it
    scope: str = "sample"       # sample -> top-level field | entity -> per-entity field


class GenerationRequest(BaseModel):
    plugin_id: str
    uvl_selection: dict[str, AxisSelection]
    task_selection: dict[str, AxisSelection]
    free_text_nuance: str = ""          # client's extra instructions, injected verbatim
    extra_labels: list[str] = Field(default_factory=list)  # labels beyond plugin schema
    extra_annotations: list[ExtraAnnotation] = Field(default_factory=list)
    target_samples: Optional[int] = None  # if set, overrides samples_per_cell math
    locale_profile: Optional[str] = None  # approved profile locale to merge
    entity_value_cap: int = 5           # max occurrences of one (surface form, label);
                                        # set 1 for hard entity-level dedup (test sets)
    samples_per_cell: Optional[int] = None
    max_cells: int = 60                 # cap on sampled cells from the cross product
    seed: int = 13
    run_critic: bool = True


class Sample(BaseModel):
    id: str
    text: str
    annotation: dict[str, Any]          # entities / label / keyphrases, task-shaped
    cell: dict[str, str]                # full axis assignment for traceability
    status: str = "accepted"            # accepted | repaired | rejected
    critic: Optional[dict[str, Any]] = None


class JobStatus(BaseModel):
    job_id: str
    plugin_id: str
    state: str                          # queued | running | done | failed
    total_cells: int = 0
    done_cells: int = 0
    accepted: int = 0
    rejected: int = 0
    error: Optional[str] = None
    output_path: Optional[str] = None
