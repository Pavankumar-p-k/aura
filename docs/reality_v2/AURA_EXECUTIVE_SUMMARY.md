# AURA EXECUTIVE SUMMARY — What AURA Actually Is

## Source Code Verdict (June 2026)

### What AURA Is: A Strong Prototype

AURA is a **working local-first RAG + spaced repetition study tool** with a visual concept graph. It can:

1. **Ingest PDF textbooks** (via PyMuPDF + Docling, chunks to Qdrant vector DB)
2. **Answer questions** about uploaded material (via Ollama qwen2.5:3b, with citations)
3. **Extract concepts** and detect dependencies (via Ollama JSON mode, stored as graph)
4. **Track what you know** and when to review (SM-2 spaced repetition)
5. **Detect confusion** patterns (3+ failures in 7 days)
6. **Visualize knowledge** as an interactive React Flow graph

All of this runs on a single machine with Postgres, Qdrant, and Ollama — no cloud dependencies.

### What AURA Is NOT

- **Not an autonomous agent system** — zero agent code exists
- **Not an exam intelligence platform** — the tables exist, zero endpoints use them
- **Not a multi-user system** — no auth, no tenant isolation, one shared database
- **Not production-ready** — no auth, no rate limiting, no CI/CD, fragile error handling
- **Not offline-capable** — requires HTTP server running on localhost
- **Not OCR-capable** — image-only PDFs will fail
- **Not a competitor to ChatPDF/NotebookLM** — the model (qwen2.5:3b) produces significantly lower quality answers than GPT-4/Claude/Gemini

### Per-System Classification

| System | Status | Evidence |
|--------|--------|----------|
| PDF Ingestion | **IMPLEMENTED** | resources.py + job_manager.py — upload, parse, chunk, embed |
| RAG Search | **IMPLEMENTED** | search_service.py — context retrieval, answer gen, streaming |
| Concept Extraction | **PARTIAL** | graph_service.py:263 — works but never verified end-to-end |
| Dependency Detection | **PARTIAL** | graph_service.py:280 — LLM batch detection + fallback heuristics |
| Concept Graph Viz | **IMPLEMENTED** | ConceptGraph.tsx — React Flow + dagre layout |
| SM-2 Spaced Repetition | **IMPLEMENTED** | mastery_computer.py — EF, intervals, forgetting risk |
| Confusion Detection | **IMPLEMENTED** | confusion_detector.py — threshold-based |
| Memory Insights | **PARTIAL** | memory_insight_generator.py — uses LiteLLM (known bug) |
| Event Logging | **IMPLEMENTED** | event_logger.py — append-only LearningEvent |
| Health Checks | **IMPLEMENTED** | main.py:73 — Postgres, Qdrant, Redis, Ollama |
| Subject Management | **IMPLEMENTED** | subjects.py — list all subjects |
| Multi-User / Auth | **NOT PRESENT** | No auth middleware, no JWT, no sessions |
| Exam Intelligence | **NOT PRESENT** | Tables exist, zero endpoints, zero services |
| OCR | **NOT PRESENT** | PyMuPDF reads text from PDF; Docling MAY OCR if models present |
| Autonomous Agents | **NOT PRESENT** | Zero agent code |
| Image/SVG Generation | **NOT PRESENT** | Zero code |
| Workflow/Planner | **NOT PRESENT** | Zero code |
| Redis Caching | **BROKEN** | Docker down, Redis always disconnected |
| MemoryDashboard Frontend | **BROKEN** | `studentId` is undefined — all API calls crash |
| Benchmark / Performance | **BROKEN** | Hardcoded deadbeef UUID — will never fetch real data |

### Two Critical Bugs That Break Core UX

1. **MemoryDashboard crashes on mount** — `MemoryDashboard.tsx:82` uses undefined `studentId`
2. **Memory context injection never works** — `event_logger.py:18` returns None

These two bugs mean the Memory tab is unusable and the "memory-aware" RAG feature is dead code.

### Final Verdict

**AURA is a well-structured prototype** with real running code for the critical path (PDF → chunks → Qdrant → RAG answers). The architecture is clean, the model schema is comprehensive, and the SM-2 implementation is solid.

What separates it from a production product:

- **No users can use it** (no auth, no onboarding, Desktop-only)
- **No exams work yet** (dead schema tables)
- **The Memory UI is broken** (undefined variable)
- **The graph is untested** (no verified end-to-end extraction)
- **The LLM is weak** (qwen2.5:3b is the only available model)
- **Infrastructure is fragile** (Docker broken, manual setup required)

### What It Would Take to Ship

- **1 week:** Fix crashes (MemoryDashboard, LiteLLM, concept_id resolver). Add basic auth.
- **2 weeks:** Wire up exam intelligence endpoints. Test graph end-to-end.
- **4 weeks:** Polish UX, add error handling, write integration tests, document setup.

After that, AURA would be a usable beta for a single student on a single machine — with a genuine unique value proposition (concept graph + spaced repetition + exam frequency analysis) that no existing product combines in one package.
