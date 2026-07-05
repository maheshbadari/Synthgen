"""Builds the generation matrix (UVL x task cross product), samples cells,
runs generate -> validate -> critic -> dedup, and writes JSONL with full
cell metadata on every sample (essential for later gap-filling).
"""
from __future__ import annotations
import itertools
import json
import os
import random
import threading
import uuid

from . import llm_client, critic
from .dedup import DedupGuard
from . import entity_providers, pos_silver
from .validators import check_seed_grounding, derive_full_spans
from .models import AxisSelection as AxisSelectionDefault
from .models import GenerationRequest, JobStatus, Sample
from .locale_profiles import get_profile
from .plugin_loader import load_plugins, load_uvl
from .prompt_composer import compose
from .validators import run_validators

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
WORKERS = int(os.environ.get("GEN_WORKERS", "4"))
JOBS: dict[str, JobStatus] = {}
RESULTS: dict[str, list[Sample]] = {}


def _customs(sel) -> list[tuple[str, str]]:
    """User-added values: (key, hint-or-key)."""
    return [(c.key.strip(), (c.hint or c.key).strip())
            for c in sel.custom if c.key.strip()]


def _axis_options(req: GenerationRequest):
    """-> list of (axis_name, [(value_key, prompt_hint), ...]) honoring selections,
    including user-added custom values and extra output labels."""
    uvl = load_uvl()["axes"]
    plugin = dict(load_plugins()[req.plugin_id])  # shallow copy, safe to extend

    # merge an approved (frozen) locale profile: its axis values behave like
    # user-added custom values; its labels/notes extend schema and nuance
    if req.locale_profile:
        prof = get_profile(req.plugin_id, req.locale_profile)
        if prof and prof.get("status") == "approved":
            from .models import CustomValue
            task_axes = plugin["task_axes"] = {k: dict(v) for k, v in
                                               plugin.get("task_axes", {}).items()}
            for axis, vals in (prof.get("axis_values") or {}).items():
                spec = task_axes.get(axis)
                if spec is not None and spec.get("locale_scoped"):
                    # profile values ARE this axis's values for the locale
                    spec["values"] = {**dict(spec.get("values") or {}),
                                      **{v["key"]: v["hint"] for v in vals if v.get("key")}}
                    sel = req.task_selection.setdefault(axis, AxisSelectionDefault())
                    if not sel.values and not sel.custom:
                        sel.values = [v["key"] for v in vals if v.get("key")]
                else:
                    sel = req.task_selection.setdefault(axis, AxisSelectionDefault())
                    have = {c.key for c in sel.custom}
                    sel.custom += [CustomValue(**v) for v in vals
                                   if v.get("key") and v["key"] not in have]
            if prof.get("postal_code_patterns"):
                plugin["_locale_postal_patterns"] = prof["postal_code_patterns"]
            req.extra_labels = list(dict.fromkeys(
                req.extra_labels + (prof.get("extra_labels") or [])))
            notes = "\n".join(prof.get("notes") or [])
            if notes:
                req.free_text_nuance = (req.free_text_nuance + "\n" + notes).strip()

    # merge user's extra labels into the output schema so the composer
    # advertises them and validators accept them
    if req.extra_labels:
        schema = dict(plugin.get("output_schema", {}))
        merged = list(schema.get("labels", []))
        merged += [l.strip() for l in req.extra_labels
                   if l.strip() and l.strip() not in merged]
        schema["labels"] = merged
        plugin["output_schema"] = schema

    out = []
    for axis, sel in req.uvl_selection.items():
        if axis not in uvl:
            continue
        vals = [(k, uvl[axis]["values"][k]) for k in sel.values
                if k in uvl[axis]["values"]]
        vals += _customs(sel)
        if vals:
            out.append((axis, vals))
    for axis, sel in req.task_selection.items():
        spec = plugin.get("task_axes", {}).get(axis)
        if not spec:
            continue
        if spec.get("type") == "text":
            if sel.text and sel.text.strip():
                out.append((f"task.{axis}", [(sel.text.strip(), sel.text.strip())]))
        else:
            vals = [(k, spec["values"][k]) for k in sel.values
                    if k in spec.get("values", {})]
            vals += _customs(sel)
            if vals:
                out.append((f"task.{axis}", vals))
    return plugin, out


def build_matrix(req: GenerationRequest):
    """Cross product of selected axis values, uniformly sampled to max_cells."""
    plugin, axes = _axis_options(req)
    names = [a for a, _ in axes]
    combos = list(itertools.product(*[vals for _, vals in axes])) if axes else [()]
    rng = random.Random(req.seed)
    if len(combos) > req.max_cells:
        combos = rng.sample(combos, req.max_cells)
    cells = [dict(zip(names, combo)) for combo in combos]
    return plugin, cells, len(combos)


def preview(req: GenerationRequest) -> dict:
    """Matrix size + one fully composed prompt, for the UI's live panel."""
    plugin, axes = _axis_options(req)
    total = 1
    for _, vals in axes:
        total *= len(vals)
    plugin2, cells, _ = build_matrix(req)
    if req.target_samples:
        n = max(1, min(20, -(-int(req.target_samples * 1.3) // max(1, len(cells)))))
    else:
        n = req.samples_per_cell or plugin.get("samples_per_cell", 6)
    sample_prompt = compose(plugin, cells[0], req.free_text_nuance, n,
                            req.extra_annotations) if cells else ""
    return {"total_cells": total, "sampled_cells": len(cells),
            "samples_per_cell": n, "estimated_samples": req.target_samples or len(cells) * n,
            "axes": [{"axis": a, "n_values": len(v)} for a, v in axes],
            "sample_prompt": sample_prompt}


def start_job(req: GenerationRequest) -> JobStatus:
    job_id = uuid.uuid4().hex[:12]
    status = JobStatus(job_id=job_id, plugin_id=req.plugin_id, state="queued")
    JOBS[job_id] = status
    RESULTS[job_id] = []
    threading.Thread(target=_run, args=(req, status), daemon=True).start()
    return status


def _run(req: GenerationRequest, status: JobStatus):
    try:
        plugin, cells, _ = build_matrix(req)
        if req.target_samples:
            # oversample ~30% to absorb validator/critic/dedup losses,
            # then stop exactly at target
            n = max(1, min(20, -(-int(req.target_samples * 1.3) // max(1, len(cells)))))
        else:
            n = req.samples_per_cell or plugin.get("samples_per_cell", 6)
        status.total_cells = len(cells)
        status.state = "running"
        guard = DedupGuard(entity_value_cap=req.entity_value_cap)
        os.makedirs(DATA_DIR, exist_ok=True)
        out_path = os.path.join(DATA_DIR, f"{status.job_id}.jsonl")

        import concurrent.futures as _fut
        lock = threading.Lock()
        max_rounds = 1 if not req.target_samples else max(
            1, -(-req.target_samples // max(1, len(cells) * n)) + 2)  # +2 absorbs losses

        pos_mode = plugin.get("output_type") == "pos"

        def _gen(args):
            ci, cell, rnd = args
            rng = random.Random(req.seed * 1_000_003 + ci * 1_009 + rnd)
            seeds, inv_status = entity_providers.get_seeds(plugin, req, ci, rng)
            extra = ("" if rnd == 0 else
                     f"\nROUND {rnd + 1}: earlier rounds covered this cell; produce"
                     " structurally NEW patterns - different openings, lengths, phrasing.")
            if pos_mode:
                extra += ('\nOutput a JSON array only: [{"text": "..."}] - text only,'
                          " no tags; tagging happens downstream.")
            prompt = compose(plugin, cell, (req.free_text_nuance + extra).strip(),
                             n, req.extra_annotations, seeds=seeds)
            try:
                items = llm_client.parse_json_array(llm_client.complete(prompt))
            except Exception:
                items = []
            return ci, cell, items, seeds, inv_status

        with open(out_path, "w", encoding="utf-8") as fout:
          for rnd in range(max_rounds):
            if req.target_samples and status.accepted >= req.target_samples:
                break
            with _fut.ThreadPoolExecutor(max_workers=WORKERS) as pool:
              for ci, cell, items, seeds, inv_status in pool.map(
                      _gen, [(ci, c, rnd) for ci, c in enumerate(cells)]):
                if req.target_samples and status.accepted >= req.target_samples:
                    continue

                batch: list[Sample] = []
                for si, item in enumerate(items):
                    if not isinstance(item, dict):
                        continue
                    text = item.get("text", "") or " ".join(item.get("tokens", []))
                    if pos_mode and text:
                        lang = (req.locale_profile or "en").split("_")[0]
                        item = {"text": text, **pos_silver.silver_label(text, lang)}
                    if seeds:
                        # by-construction field entities: locate the composed seed,
                        # shift its component offsets, override LLM labels there
                        for sd in seeds:
                            comp = sd.get("meta", {}).get("component_spans")
                            if not comp or sd["seed"] not in text:
                                continue
                            base = text.find(sd["seed"])
                            region = (base, base + len(sd["seed"]))
                            kept = [e for e in item.get("entities", [])
                                    if e.get("end", 0) <= region[0] or e.get("start", 0) >= region[1]]
                            item["entities"] = kept + [
                                {"span": c["span"], "start": base + c["start"],
                                 "end": base + c["end"], "label": c["label"]}
                                for c in comp]
                            break
                        # grammar seeds: backfill guaranteed-correct normalization
                        norm = {s["seed"]: s["meta"].get("normalized")
                                for s in seeds if s.get("meta", {}).get("normalized")}
                        for e in item.get("entities", []):
                            if e.get("span") in norm and not e.get("normalized"):
                                e["normalized"] = norm[e["span"]]
                        ok, reason = check_seed_grounding(item, seeds)
                        if not ok:
                            status.rejected += 1
                            continue
                        if inv_status == "draft":
                            item["inventory_status"] = "draft"  # review debt stays visible
                    ok, reason, item = run_validators(item, plugin)
                    if ok and plugin.get("derive_full_span"):
                        cfg = plugin["derive_full_span"]
                        item["full_spans"] = derive_full_spans(
                            item, set(plugin["output_schema"]["labels"]),
                            cfg.get("label", "ADDRESS"), cfg.get("max_gap", 18))
                    if ok:
                        ok, reason = _check_extra_annotations(item, req)
                    if ok:
                        with lock:
                            ok, reason = guard.check(item)
                    if not ok:
                        status.rejected += 1
                        continue
                    ann = {k: v for k, v in item.items() if k != "text"}
                    batch.append(Sample(
                        id=f"r{rnd}c{ci}s{si}", text=text, annotation=ann,
                        cell={a: k for a, (k, _) in cell.items()},
                    ))

                if req.run_critic and batch:
                    cell_desc = "\n".join(f"- {a}: {k}" for a, (k, _) in cell.items())
                    reviews = critic.review([s.model_dump() for s in batch], plugin, cell_desc)
                    kept = []
                    for s in batch:
                        r = reviews.get(s.id)
                        s.critic = r
                        if r and r.get("verdict") == "reject":
                            status.rejected += 1
                            continue
                        if r and r.get("verdict") == "repair":
                            s.status = "repaired"  # single repair round hook
                        kept.append(s)
                    batch = kept

                with lock:
                  if req.target_samples:
                    room = req.target_samples - status.accepted
                    batch = batch[:max(0, room)]
                  for s in batch:
                    fout.write(json.dumps(s.model_dump(), ensure_ascii=False) + "\n")
                  RESULTS[status.job_id].extend(batch)
                  status.accepted += len(batch)
                  status.done_cells += 1

        status.output_path = out_path
        status.state = "done"
    except Exception as e:  # noqa: BLE001
        status.state = "failed"
        status.error = str(e)


def _check_extra_annotations(item: dict, req: GenerationRequest):
    """Every user-requested annotation must actually be present."""
    for a in req.extra_annotations:
        if a.scope == "entity":
            for e in item.get("entities", []):
                if a.name not in e:
                    return False, f"missing entity annotation '{a.name}'"
        elif a.name not in item:
            return False, f"missing annotation '{a.name}'"
    return True, ""
