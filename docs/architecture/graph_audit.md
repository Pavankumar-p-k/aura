# AURA OS — Graph Audit

## Methodology
Code audit of `graph_service.py`, `routers/graph.py`, `models.py`, `tests/test_graph_engine.py`, `ConceptGraph.tsx`, `ConceptNode.tsx`. System inspection of running backend.

---

## 1. Concept Extraction Pipeline

**File**: `services/graph_service.py:_extract_concepts()` (line 263)

- **Model**: `settings.LLM_MODEL` via `{OLLAMA}/api/generate` with `format: "json"`
- **Prompt**: "Extract individual concepts... Return JSON with `concepts[]` of `{name, description, difficulty}`"
- **Context**: Truncated to **first 8,000 chars** only
- **Validation**: Pydantic `ExtractedConcepts` model (name: str, description: str, difficulty: int 1-5, default=3)
- **Retries**: 3 attempts with 1.5s² backoff, 120s HTTP timeout
- **Failure**: Returns `[]` silently (no user-facing error)

## 2. Dependency Detection Pipeline

**File**: `services/graph_service.py:_detect_dependencies()` (line 280)

- **Batching**: 6 concepts per LLM call, 0.5s delay between batches
- **Prompt**: "Identify ALL prerequisite relationships... Return JSON with `dependencies[]`"
- **Context**: Truncated to **first 4,000 chars** (half the extraction limit)
- **Key renaming**: After LLM response, `from_concept` → `from`, `to_concept` → `to`

## 3. Cycle Detection

**File**: `services/graph_service.py:generate_graph()` (lines 121-182)

- Only runs for **unlinked** concepts after LLM phase
- DFS stack traversal from candidate parent to detect cycles before adding edge
- 3 fallback tiers:
  - Tier 1: Co-occurrence in adjacent chunks (confidence 0.5)
  - Tier 2: Link to first LLM concept (confidence 0.3)
  - Tier 3: Orphan (no link)

## 4. Graph Endpoint

**File**: `routers/graph.py:get_graph()` (line 20)

- Returns ALL Concept nodes for subject (unversioned) + only latest GraphVersion edges
- Missing graph: returns `{"nodes":[], "edges":[]}` without "version" key (inconsistent)
- No pagination — all nodes/edges in single response

## 5. Generate Endpoint

**File**: `routers/graph.py:generate_graph()` (line 52)

- Query params: `subject_id` (required), `resource_id` (optional)
- Returns `{"status": "SUCCESS", "version": N}` or propagates exception as HTTP 500

## 6. Edge Endpoint

**File**: `routers/graph.py:update_edge()` (line 58)

- ADD: Creates ConceptDependency with `reason="User manual correction"`, `confidence=1.0`
- REMOVE: Deletes matching dependency. **Silent success if not found** (feedback still logged as "applied")
- **No duplicate checking** — multiple ADDs create duplicate edges
- **No edge deletion from frontend** — REMOVE endpoint exists but has no UI

---

## 7. Bugs Found

| # | Severity | Bug | Location |
|---|----------|-----|----------|
| 1 | **HIGH** | **Duplicate concepts within same generation** — in-memory dedup not performed before DB commit | `graph_service.py:114-136` |
| 2 | **HIGH** | **No transaction rollback** — concepts committed mid-pipeline, orphaned if later steps fail | `graph_service.py:138` |
| 3 | **HIGH** | **Hardcoded student_id on frontend** — `'00...0'` used for all manual edge ops | `ConceptGraph.tsx:67` |
| 4 | MEDIUM | Context truncation (8K extraction / 4K deps) silently drops content | `graph_service.py:272/294` |
| 5 | MEDIUM | Race condition on version numbering (`COUNT + 1`) | `graph_service.py:99` |
| 6 | MEDIUM | Empty extraction returns silently (no user feedback) | `graph_service.py:274-278` |
| 7 | MEDIUM | DB connection leak in `_fill_description()` — new session opened | `graph_service.py:248-254` |
| 8 | MEDIUM | Multiple ADD calls create duplicate edges | `routers/graph.py:69-78` |
| 9 | MEDIUM | REMOVE logs "applied" even when no deletion occurs | `routers/graph.py:79-86` |
| 10 | LOW | Difficulty always defaults to 3 when LLM omits field | `graph_service.py:18,129` |
| 11 | LOW | Fallback description text is grammatically wrong | `graph_service.py:261` |
| 12 | LOW | Missing `"version"` key in empty graph response | `routers/graph.py:25` |
| 13 | LOW | Description truncated mid-word (60 chars, no ellipsis) | `ConceptNode.tsx` |
| 14 | LOW | No edge deletion UI | `ConceptGraph.tsx` |

## 8. Test Coverage

**File**: `tests/test_graph_engine.py`

- **1 test**: verifies service instantiation + DB fixture
- **0 tests** for: `_extract_concepts`, `_detect_dependencies`, `_fill_description`, `_ollama_generate_json`, `generate_graph` (full pipeline), cycle detection, fallback linking, duplicate handling, edge endpoint, graph endpoint
- **Coverage**: ~2% of graph service logic

## 9. Frontend Issues

- dagre layout (TB direction, 220x120 node size)
- Edge labels (reason/confidence) not displayed
- No error states (console.error only)
- Loading spinner on generate, but no timeout feedback
- Legend: red (needs review), amber (in progress), green (mastered)
