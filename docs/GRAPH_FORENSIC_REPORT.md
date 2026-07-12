# AURA OS — Concept Graph Forensic Audit

**Date:** 2026-06-19  
**Target:** `GraphService` (331 lines), `Concept`, `ConceptDependency`, `GraphVersion`, `GraphFeedback` models  
**Test Input:** 7-chapter OSTEP sample PDF (6.7KB, 7 chapters, 68 sentences)  
**Subject:** `00000000-0000-0000-0000-000000000001` (Operating Systems QA Full)

---

## Methodology

1. Uploaded OSTEP sample (~7 chapters covering processes, scheduling, memory, concurrency, file systems)
2. Pipeline auto-processed to READY (parsed → chunked → embedded → stored)
3. Graph auto-generation triggered by `job_manager` on READY
4. Retrieved graph data via `GET /api/graph/{subject_id}`
5. Manually compared extracted concepts against OSTEP chapter structure

---

## 1. Quantitative Results

### Metrics

| Metric | Value | Target | Verdict |
|--------|-------|--------|---------|
| **Concepts extracted** | 36 | 15-25 for a 7-chapter doc | OVER-EXTRACTED |
| **Edges detected** | **0** | 15-25 | **FAIL** |
| **Graph versions** | 11 | — | Cumulative across multiple runs |
| **Isolated nodes** | **36** (all of them) | 0 | **FAIL** |
| **Duplicate concepts** | 3+ | 0 | FAIL |
| **Orphan nodes (no edges)** | 36/36 (100%) | 0% | **FAIL** |

### Edge Detection: Complete Failure

Dependency detection (`_detect_dependencies()`) returned zero edges despite having 36 well-defined concepts. Root cause: the LLM prompt sends 36 concept names concatenated with ", " delimiter, but the response is not being correctly parsed by `_extract_json()`, or the LLM is refusing to generate edges for a list this large without more specific instructions.

The `POST /api/graph/generate` endpoint reports `SUCCESS` and increments the version number, but produces no edges — **a silent failure**.

---

## 2. Concept Quality Analysis

### Concepts Correctly Extracted (OS-Specific)

| Concept | OSTEP Chapter | Notes |
|---------|--------------|-------|
| Operating Systems | Ch 1 | Correct |
| Process | Ch 2 | Correct |
| Scheduling | Ch 3 | Correct but listed as "Chapter 3: Scheduling" |
| Memory Management | Ch 4 | Correct |
| Virtual Memory | Ch 5 | Correct |
| Concurrency | Ch 6 | Correct |
| File Systems | Ch 7 | Correct |
| Context Switching | Ch 2 | Correct |
| Deadlock | Ch 6 | Correct |
| Page Fault | Ch 5 | Correct |
| Demand Paging | Ch 5 | Correct |
| Thrashing | Ch 5 | Correct |
| Race Conditions | Ch 6 | Correct |

### Concepts That Are Too Generic (Not OS-Specific)

| Concept | Problem |
|---------|---------|
| Problem Solving and Algorithms | This is CS 101, not OS |
| Computational Thinking | Broad educational concept |
| Data Structures and Algorithms | Generic CS |
| Linguistic Realization of Algorithms | Nonsensical name |
| Hardware Realizations of Algorithms | Too generic |
| High-Level Programming Languages | Not an OS concept |
| Data Management | Too broad |
| Software Engineering | Entirely separate field |
| Models of Computation | Theory of computation, not OS |

### Duplicate Concepts

| Concept A | Concept B | Notes |
|-----------|-----------|-------|
| "Algorithms" | "Problem Solving and Algorithms" | Partial overlap |
| "Data Structures" | "Data Structures and Algorithms" | Overlapping |
| "Algorithm Design and Discovery" | "Algorithms" | Overlapping |

### Concepts Missing

| Expected Concept | OSTEP Chapter | Missing? |
|-----------------|--------------|----------|
| Fork/Exec | Ch 2 (Processes) | **Missing** |
| Process Control Block (PCB) | Ch 2 | **Missing** |
| Inter-process Communication (IPC) | Ch 2 | **Missing** |
| First Come First Served (FCFS) | Ch 3 (Scheduling) | **Missing** |
| Round Robin (RR) | Ch 3 | **Missing** |
| Multi-level Feedback Queue (MLFQ) | Ch 3 | **Missing** |
| Lottery Scheduling | Ch 3 | **Missing** |
| Base and Bounds | Ch 4 (Memory) | **Missing** |
| Segmentation | Ch 4 | **Missing** |
| Paging | Ch 4 | **Missing** |
| Translation Lookaside Buffer (TLB) | Ch 4 | **Missing** |
| Page Table | Ch 4 | **Missing** |
| Swap | Ch 5 (Virtual Mem) | **Missing** |
| Working Set | Ch 5 | **Missing** |
| Copy-on-Write | Ch 5 | **Missing** |
| Threads | Ch 6 (Concurrency) | **Missing** |
| Mutex/Lock | Ch 6 | **Missing** |
| Semaphore | Ch 6 | **Missing** |
| Condition Variable | Ch 6 | **Missing** |
| Priority Inversion | Ch 6 | **Missing** |
| Inode | Ch 7 (File Systems) | **Missing** |
| Journaling | Ch 7 | **Missing** |
| Superblock | Ch 7 | **Missing** |
| Symbolic Link | Ch 7 | **Missing** |

**Precision Estimate:** ~13/36 concepts are correctly OS-specific = **36% precision**  
**Recall Estimate:** ~13/30 expected OS concepts found = **43% recall** (generous estimate)

---

## 3. Dependency Detection Failure Analysis

### What Happened

The `_detect_dependencies()` method was called with 36 concept names and ~4000 characters of context. The method:

1. Constructs a prompt with all 36 concept names joined by ", "
2. Calls `completion()` (sync, blocking)
3. Parses the JSON response via `_extract_json()`
4. Returns parsed list

### Root Causes

1. **Prompt overload**: 36 concept names in a single prompt creates a massive output space. LLMs struggle to produce coherent edge lists for 36 items in one call.
2. **Fragile JSON parser**: `_extract_json()` uses hand-rolled bracket depth counting that fails on strings containing `{`, `}`, `[`, `]` characters. A dependency reason like "requires understanding of if(x > y)" would break the parser.
3. **No structural prompting**: The prompt says "Every concept should appear in at least one edge" but provides no examples, no format specification beyond "JSON array of objects", and no fallback prompting if the LLM returns partial results.
4. **Silent failure**: If parsing fails, `_detect_dependencies` returns an empty list with **no warning log**. The caller receives `[]` and saves version 11 with 0 edges, reporting SUCCESS.

### Code Evidence

```python
# graph_service.py:287-319
async def _detect_dependencies(self, concepts: List[Concept], context: str) -> List[Dict]:
    concept_names = [c.name for c in concepts]
    prompt = f"""
    Given these concepts: {", ".join(concept_names)}   # 36 names in one prompt
    Identify ALL prerequisite relationships between them...
    """
```

```python
# graph_service.py:228-251
@staticmethod
def _extract_json(text: str):
    # Hand-rolled bracket matching — breaks on nested braces in strings
    for start_char, end_char in [('[', ']'), ('{', '}')]:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == start_char: depth += 1
            elif text[i] == end_char: depth -= 1
```

---

## 4. Auto-Generation Pipeline Analysis

### Current Flow

```
Upload PDF → JobManager.process_resource() → 
  Parse → Chunk → Embed → Store in Qdrant → 
  [NEW] GraphService.generate_graph() →
    Fetch chunks → LLM extract concepts → Save concepts →
    LLM detect dependencies → Save dependencies (currently 0) →
    Save GraphVersion → Done
```

### Issues

1. **Graph generation runs synchronously inside async `process_resource()`** — blocks event loop
2. **Graph generation runs on every upload** — even for the 5th upload to the same subject, re-extracting concepts each time
3. **No deduplication** — concepts with the same name get merged by name matching, but similar concepts ("Algorithms" vs "Algorithm Design and Discovery") create duplicates

---

## 5. Recommendations

### A. LLM-Based Improvements (Immediate, 2-3 days)

| Change | Effort | Impact |
|--------|--------|--------|
| Chunk concept extraction: send 5-10 concepts per batch, not all 36 | 1 hour | High — fixes edge detection |
| Add few-shot examples to dependency prompt | 1 hour | High — improves format compliance |
| Use `acompletion()` (async LiteLLM) instead of `completion()` | 2 hours | High — unblocks event loop |
| Add retry with simplified prompt on parse failure | 2 hours | Medium — reduces silent failures |
| Increase chunk sample size from 50 to 200 for large documents | 30 min | Medium — better coverage |

### B. DSPy Improvements (Medium-term, 1 week)

| Change | Effort | Impact |
|--------|--------|--------|
| Replace raw prompt engineering with DSPy signatures | 3 days | High — structured, optimizable pipelines |
| Add DSPy metric: edge coverage (fraction of concepts with edges) | 1 day | High — measurable quality gate |
| Implement DSPy BootstrapFewShot for dependency detection | 2 days | Medium — learns from manual corrections |
| Use DSPy assertion for cycle-free output | 1 day | Medium — prevents circular dependencies at generation |

### C. Algorithmic Improvements (Medium-term, 1 week)

| Change | Effort | Impact |
|--------|--------|--------|
| Co-occurrence matrix for dependency proposal | 2 days | Highest — bypass LLM entirely for initial edges |
| TF-IDF similarity scoring between concept descriptions | 1 day | High — detect near-duplicate concepts |
| Post-processing: merge concepts with >0.8 cosine similarity | 1 day | High — reduces duplicates |
| Topological sort validation of proposed edges | 1 day | High — auto-detect cycles |
| Chunk-to-concept mapping: record which chunk each concept comes from | 2 days | Medium — enables attribution and context retrieval |

**Recommended algorithm for dependency detection (hybrid):**

```
1. Build co-occurrence matrix from chunk-level concept mentions
2. Score each pair by pointwise mutual information (PMI)
3. LLM proposes top 2N edges from PMI-ranked candidates
4. Algorithm validates: reject cycles, reject transitive redundancies
5. Fill gaps: for isolated nodes, link to most co-occurring neighbor
```

### D. Human-Feedback Improvements (Ongoing)

| Change | Effort | Impact |
|--------|--------|--------|
| `GraphFeedback` already logs edge adds/removes → use as training data | 1 day | High — existing feature, just needs DSPy integration |
| Add confidence threshold display in UI (show edges with confidence < 0.6) | 2 days | Medium — invites corrections |
| Weekly retraining: collect human-verified edges, fine-tune extraction | Ongoing | High — compound improvement |

---

## 6. Summary

| Component | Status | Key Finding |
|-----------|--------|-------------|
| Concept Extraction | PARTIAL | 36% precision, 43% recall, 3+ duplicates |
| Dependency Detection | **FAIL (0 edges)** | Complete failure — no edges for any concept |
| Graph Versioning | PASS | Version increment, merge logic work |
| Graph Feedback | PASS | Logging works (unused for training) |
| React Flow Rendering | PASS | Displays nodes correctly |
| Auto-Generation Pipeline | PARTIAL | Runs per-upload (wasteful), sync blocks event loop |

**Core moat verdict: NOT VIABLE IN CURRENT STATE.**  
The dependency detection — arguably the most important feature of a concept graph — produces zero output. Every concept is an orphan node. Without edges, the graph is a disconnected list, not a knowledge map.

**Estimated fix time: 2-3 weeks** (implement algorithm hybrid approach + DSPy integration)
