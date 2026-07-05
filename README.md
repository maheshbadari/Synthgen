# SynthGen — Synthetic Text Data Generation Framework

A two-layer, plugin-based framework for generating annotated NLP training/test data (NER, classification, keyphrase, POS) across 20+ languages and 35+ locales, with coverage guaranteed by construction rather than hoped for.

**Core principle:** never ask an LLM to "generate diverse data." Diversity is made explicit as a combinatorial matrix; realism is grounded in real entity inventories; annotations are derived by construction wherever possible; every locale assumption lives in reviewable data files, never in code.

---

## 1. Architecture at a glance

```
┌─────────────────────────────────────────────────────────────┐
│  React Console (schema-driven — renders itself from the API) │
└──────────────────────────┬──────────────────────────────────┘
                           │ REST
┌──────────────────────────▼──────────────────────────────────┐
│  FastAPI backend                                             │
│                                                              │
│  Layer 1: UVL (config/uvl.yaml)                              │
│    source channel · register · language/locale (registry) ·  │
│    noise · structure · persona — shared by every task        │
│                                                              │
│  Layer 2: Task plugins (plugins/*.yaml)                      │
│    address · POI · event/datetime · classification ·         │
│    keyphrase · POS — one YAML each, zero UI code             │
│                                                              │
│  Locale knowledge (config/, all reviewable YAML):            │
│    locales.yaml        — language/locale registry            │
│    locale_profiles/    — per (task, locale): format          │
│                          conventions, address templates,     │
│                          house-number styles, postal regex,  │
│                          extra labels, prompt notes          │
│    inventories/        — real entities per (kind, locale,    │
│                          region): POIs, address skeletons    │
│                                                              │
│  Pipeline per matrix cell:                                   │
│    entity seeds → compose prompt → LLM generates context →   │
│    validators (offsets, schema, postal, annotations) →       │
│    by-construction annotation override → 3-level dedup →     │
│    adversarial critic → JSONL with full cell metadata        │
└──────────────────────────────────────────────────────────────┘
```

---

## 2. Setup

### Backend

```bash
cd backend
pip install -r requirements.txt

# offline demo (no API key, canned outputs — good for trying the UI/pipeline):
MOCK_LLM=1 uvicorn app.main:app --reload

# real generation:
ANTHROPIC_API_KEY=sk-... uvicorn app.main:app --reload
```

Environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | — | required for real generation |
| `GEN_MODEL` | `claude-sonnet-4-6` | generator model |
| `CRITIC_MODEL` | same as GEN_MODEL | critic model |
| `GEN_WORKERS` | `4` | parallel LLM calls |
| `MOCK_LLM` | `0` | `1` = offline canned outputs |

### Frontend

`frontend/SynthGenConsole.jsx` is a single React component.

```bash
npm create vite@latest synthgen-ui -- --template react
cd synthgen-ui && npm install && npm install -D tailwindcss @tailwindcss/vite
# copy SynthGenConsole.jsx into src/, render it from App.jsx:
#   import SynthGenConsole from "./SynthGenConsole";
#   export default function App() { return <SynthGenConsole />; }
```

In `SynthGenConsole.jsx` set:

```js
const API_BASE = "http://localhost:8000";
const USE_BACKEND = true;   // false = standalone demo mode with embedded schema
```

For POS silver-labeling quality, also install Stanza per language on the backend (`pip install stanza`, then download models). Without it, a heuristic fallback runs and every sample is flagged `silver_source: heuristic` — do not treat that data as real supervision.

---

## 3. Generating a dataset — the workflow

### Step 1 — Pick the task plugin
Left panel: Address, POI, Event/Date-Time, Message Classification, Keyphrase, POS. The entire task form is rendered from the plugin's YAML.

### Step 2 — Select universal variation (Layer 1)
Toggle chips per axis: source channel, register, language/locale (language dropdown → locale chips), noise profile, structure, persona. **Each selected value multiplies the coverage matrix** — the right panel shows the live cell count. Axes with nothing selected are simply not varied.

### Step 3 — Locale expansion (first time using a locale)
Enter the locale code → **propose nuances**. The first request drafts a locale profile via LLM (format conventions, address templates, house-number styles, postal regex, extra labels, prompt notes) with explicit `review_flags`. Review the checklist — untick anything dubious, ideally with a native speaker — then **approve & apply**. The profile is frozen and versioned; every future job for that locale reuses it identically, so cross-language datasets stay comparable.

> Do not skip review for locales you care about. The draft is deliberately conservative, but LLM knowledge of conventions is weakest exactly where expansion matters most.

### Step 4 — Task nuance (Layer 2)
Plugin-specific axes (address style, datetime formats, POI ambiguity cases, class difficulty…). Locale-scoped axes (e.g., address format convention) are populated **only** from the approved profile — they are intentionally empty otherwise, because `india_urban` means nothing for `ru_RU`. Every axis has **"+ add your own"** for values the schema missed; extra annotation fields and extra labels can be added the same way.

### Step 5 — Size and quality controls
- **Target dataset size** — e.g., 5000. The job oversamples ~30% to absorb losses, revisits cells over multiple rounds with "produce structurally new patterns" instructions, and stops at exactly the target.
- **Entity repeat cap** — same surface form per label at most N times (default 5). Set to **1 for test sets** (hard entity dedup).
- **Max cells** — how many cells are sampled from the full cross product.

### Step 6 — Generate
Watch accepted/rejected counts (rejections attributed across validators / dedup / critic). Output: `backend/data/<job_id>.jsonl`.

---

## 4. Output format

One JSON object per line:

```json
{
  "id": "r0c3s1",
  "text": "bhai #257, 3rd Cross, Akshaya Nagar, Bengaluru, 560068 pahunch gaya",
  "annotation": {
    "entities": [
      {"span": "#257", "start": 5, "end": 9, "label": "HOUSE_NO"},
      {"span": "3rd Cross", "start": 11, "end": 20, "label": "STREET"}
    ],
    "full_spans": [
      {"span": "#257, 3rd Cross, Akshaya Nagar, Bengaluru, 560068",
       "start": 5, "end": 55, "label": "ADDRESS", "n_fields": 5}
    ],
    "inventory_status": "draft"
  },
  "cell": {
    "source_channel": "messenger_chat",
    "dialect_locale": "hi_Latn",
    "task.address_style": "conversational"
  },
  "status": "accepted",
  "critic": {"realism": 4, "labels": "pass", "verdict": "accept"}
}
```

Notes:
- `cell` records the full axis assignment of every sample — this is what makes targeted gap-filling and coverage audits possible later. Do not strip it.
- `full_spans` (address plugin): the contiguous whole-address span, **derived deterministically** from field spans, for two-stage detect-then-parse training. The boundary convention lives in one function (`validators.derive_full_spans`) — change it once, re-derive any dataset; no re-annotation campaign.
- `inventory_status: draft` means the entity came from an unreviewed inventory. Filter or review before shipping test sets.
- Datetime entities carry `normalized` (ISO 8601) **backfilled from the format grammar** — correct by construction, regardless of what the LLM wrote.

---

## 5. Grounded generation (what makes the data near-natural)

| Task | Grounding strategy |
|---|---|
| **POI** | Reviewable inventory of real places per (locale, region), including colloquial names ("KIA", "Majestic"). LLM writes context around a real name it cannot alter. |
| **Address** | Real skeleton components (locality/city/postal/streets from inventory) + **fabricated house numbers** — format-authentic, privacy-clean, and distributionally residential. Composed through **locale-supplied templates** (`{STREET} {HOUSE_NO}, {POSTAL_CODE} {CITY}` for de_DE; largest-first, number-last for ja_JP) so field order is per-locale data, not code. Component offsets are exact by construction and **override** LLM labels in the seeded region. |
| **Datetime** | Programmatic format grammar produces surface form + ISO normalization at creation time. The LLM never annotates datetimes it was handed. Locale month/relative vocabulary plugs in from locale profiles. |
| **POS** | LLM generates text only; a real UD tagger (Stanza) supplies tags. Fallback heuristic tags are flagged, never silently mixed in. |
| **Classification / Keyphrase** | Free generation with hard-negative/boundary-case axes; keyphrase uses inverted generation (phrases sampled first, text written around them). |

Inventory endpoints:

```
GET  /api/inventory/{kind}/{locale}/{region}            # cached, or drafts via LLM
POST /api/inventory/{kind}/{locale}/{region}/approve    # freeze reviewed items
POST /api/inventory/{kind}/{locale}/{region}/import_csv # OSM/Wikidata/internal extracts
```

CSV import beats LLM lists for long-tail coverage (tier-2/3 cities). Check data-source licenses (e.g., OSM ODbL) against your training-data policy — that is a legal question, not a technical one.

---

## 6. Duplicate control (three levels)

1. **Exact text** — normalized string collision.
2. **Delexicalized template** — entity spans replaced by labels, digits normalized. "pkg arriving tmrw at 5pm" and "pkg arriving Friday at 6pm" collide as one skeleton. This is the level that actually protects model training: the killer is the same sentence skeleton recycled with different fillers.
3. **Entity frequency cap** — the same (surface form, label) at most N times. Deliberately a *cap*, not a hard dedup: the same entity across genuinely different contexts is how models learn context-invariance. Cap = 1 gives hard entity dedup for test sets.

At large targets (10k+), template dedup tightens in late rounds by design. If a job stalls short of target, **widen the matrix** (select more axis values); do not loosen dedup.

---

## 7. Extending the framework

**New task** — drop one YAML into `backend/plugins/`. Declare `output_schema`, `task_axes` (the UI renders them automatically), `validators`, `critic_focus`, and optionally `entity_provider` and `derive_full_span`. No code, no UI changes.

**New locale** — add one entry to `config/locales.yaml` (appears in the dropdown for everyone), then approve locale profiles per task as demand arises. For a planned expansion, batch-propose drafts for the whole roadmap and distribute to locale owners — the bottleneck is native-speaker review time, not drafting. Never bulk-approve drafts: that converts unreviewed LLM guesses into frozen policy.

**New validator** — add a function to `app/validators.py`, reference it by name in plugin YAML.

**Custom annotations per job** — the UI's "+ add annotation field" (name, instruction, per-sample or per-entity scope). Presence is enforced by a validator; correctness is only as good as the critic, so give closed value sets in the instruction where possible. Promote recurring ones into the plugin's YAML.

---

## 8. Known limitations (read before trusting the data)

- **Entity grounding ≠ fact grounding.** Seeded entities are real; contextual claims around them ("Lalbagh's north gate") are unverified. Fine for span/label learning; do not repurpose where surrounding facts matter.
- **Draft inventories and profiles are LLM guesses.** Usable and flagged, but unreviewed. The framework keeps review debt visible; it cannot pay it for you.
- **Seeded addresses are always clean** — noise cells corrupt surrounding text, not the address itself. Controlled seed corruption (`seed_noise`) is a planned option, not yet implemented.
- **Heuristic POS tags are plumbing, not supervision.** Install Stanza per language.
- **Critic quality bounds annotation quality** for free-generated (non-seeded) content. For high-stakes test sets, add a human audit pass on a sample.
- **In-memory job store** — job status lives in process memory (data itself is on disk as JSONL); a restart loses job progress views. Swap in a DB for production.

---

## 9. API quick reference

```
GET  /api/schema                                   # UVL + plugins + locale registry
POST /api/preview                                  # matrix size + composed prompt for cell #1
POST /api/generate                                 # start job → job_id
GET  /api/jobs/{id}                                # progress, accepted/rejected
GET  /api/jobs/{id}/samples?offset=&limit=         # paged results
GET  /api/locale_profile/{plugin}/{locale}         # saved profile or LLM draft
POST /api/locale_profile/{plugin}/{locale}/approve # freeze reviewed profile
GET  /api/inventory/{kind}/{locale}/{region}       # saved inventory or LLM draft
POST /api/inventory/{kind}/{locale}/{region}/approve
POST /api/inventory/{kind}/{locale}/{region}/import_csv
```

Generation request body (everything beyond plugin/selections is optional):

```json
{
  "plugin_id": "address_extraction",
  "uvl_selection": {"source_channel": {"values": ["sms"]},
                    "dialect_locale": {"values": ["ru_RU"]}},
  "task_selection": {"region_focus": {"text": "Moscow"}},
  "locale_profile": "ru_RU",
  "target_samples": 5000,
  "entity_value_cap": 5,
  "extra_labels": ["KORPUS"],
  "extra_annotations": [{"name": "intent",
                         "instruction": "one of: inform, request, confirm",
                         "scope": "sample"}],
  "free_text_nuance": "include courier-delivery scenarios",
  "max_cells": 150,
  "run_critic": true
}
```
