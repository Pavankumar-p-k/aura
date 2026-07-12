# 08 — Previous Audit Comparison

## How the Previous Audit Was Wrong

### Overstated: Claimed as "Implemented and working" when actually NOT PRESENT

| Previous Claim | Reality (v2) | Evidence |
|---------------|--------------|----------|
| OCR Pipeline (GLM OCR strategy) | **NOT PRESENT** | No GLM code anywhere. PyMuPDF extracts text from PDF — not OCR. Docling may OCR if models present, but zero integration or configuration. |
| Offline-first architecture | **NOT PRESENT** | All frontend fetch() calls target `http://localhost:8000`. No service worker. No offline cache. No queue for offline operations. |
| Multi-user support | **NOT PRESENT** | No auth, no JWT, no sessions, no tenant isolation. CORS allow_origins=["*"]. Any client can read/delete any data. |
| Academic Memory personalization | **NOT PRESENT** | `event_logger.resolve_concept_id()` returns None. Memory context injection is dead code. |
| Large-scale ingestion reliability | **NOT PRESENT** | No testing at any scale. Single-node Qdrant. File reads entire upload into RAM. No streaming. Background tasks are in-process and non-durable. |

### Overstated: Claimed as "Partially working" when actually BROKEN

| Previous Claim | Reality (v2) | Evidence |
|---------------|--------------|----------|
| Academic Memory personalization | **BROKEN** | MemoryDashboard.tsx:82 — `studentId` undefined, crashes on mount. The "personalization" endpoints exist but are unreachable from the frontend. |
| Knowledge graph quality | **BROKEN** | Graph generation code exists but was NEVER run against a real subject. Auto-trigger catches exceptions silently. Not verifiable. |
| Retrieval quality on difficult questions | **PARTIAL** | 5 test questions passed. But only 9 chunks exist in database — insufficient for any real evaluation. |

### Accurate: "Not really implemented" claims

| Previous Claim | Reality (v2) | Verdict |
|---------------|--------------|---------|
| Autonomous agents | NOT PRESENT | Correct |
| Planner systems | NOT PRESENT | Correct |
| Tool-using agents | NOT PRESENT | Correct |
| Multi-agent orchestration | NOT PRESENT | Correct |
| Browser automation | NOT PRESENT | Correct |
| Email workflows | NOT PRESENT | Correct |
| Self-improving AI loops | NOT PRESENT | Correct |
| Autonomous research agents | NOT PRESENT | Correct |
| Coding agents | NOT PRESENT | Correct |

### Understated: Things the previous audit missed

1. **MemoryDashboard is broken** (undefined variable crash) — not mentioned at all
2. **EventLogger.resolve_concept_id returns None** — memory-aware RAG is dead code
3. **BenchmarkGraph uses non-existent deadbeef UUID** — benchmark will always fail
4. **9 dead tables** in the schema (ExamPaper, Question, Goal, AIModelRun, StudentPreference, Professor, etc.) — no services use them
5. **LiteLLM in insight generator** will trigger the same refusal bug that required the Ollama raw endpoint bypass
6. **Postgres connection pool is 10/20** — will exhaust under any real load
7. **GraphService.generate_graph() is 170 lines** — single method, no testing, no separation of concerns
8. **CORS misconfigured** — allow_origins=["*"] with allow_credentials=True is invalid per Fetch spec

### Correctly Identified

1. PDF/DOCX/PPT ingestion — **IMPLEMENTED** (though DOCX/PPT untested — only PDF accept in frontend)
2. Chunking + embeddings — **IMPLEMENTED**
3. Qdrant vector storage — **IMPLEMENTED**
4. RAG search with citations — **IMPLEMENTED**
5. Concept extraction — **PARTIAL** (code exists, never verified)
6. React Flow graph visualization — **IMPLEMENTED**
7. Memory event logging — **IMPLEMENTED**
8. SM-2 memory foundation — **IMPLEMENTED**
9. Multi-subject support — **IMPLEMENTED**
10. Local Ollama models — **IMPLEMENTED**
11. SSE progress streaming — **IMPLEMENTED**

### Summary

The previous audit was too optimistic. It treated "code exists" as "implemented and working" without verifying that the code actually executes, connects to real data, or produces correct output.

The v2 audit is more honest:
- **Code exists** ≠ **Implemented**
- **Routes exist** ≠ **Working**
- **Tables exist** ≠ **Feature is built**

What AURA actually is: a **working RAG + SM-2 prototype** with a broken memory UI, a never-verified graph engine, zero security, and 9 empty tables representing unimplemented features. It is not yet a product that a student could use without developer assistance.
