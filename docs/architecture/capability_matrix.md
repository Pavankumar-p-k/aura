# AURA OS — Capability Matrix

> Each feature rated: **IMPLEMENTED** | **PARTIAL** | **BROKEN** | **NOT PRESENT**
> Evidence = file path + function/class name

| # | Feature | Status | Evidence | Notes |
|---|---------|--------|----------|-------|
| 1 | **Resource Engine** | **IMPLEMENTED** | `routers/resources.py:upload_resource()`, `services/job_manager.py:process_resource()`, `services/parsing_service.py`, `services/vector_service.py`, `services/file_service.py` | Full pipeline: upload → parse → chunk → embed → store. 6 endpoints, 4 services, frontend UI, SSE progress. |
| 2 | **Academic Search** | **IMPLEMENTED** | `routers/search.py:academic_search()`, `services/search_service.py:query()` | RAG pipeline: embed → retrieve → generate. Sync + streaming endpoints. Refusal stripping. |
| 3 | **Concept Graph** | **IMPLEMENTED** | `routers/graph.py`, `services/graph_service.py:generate_graph()` | LLM-based concept extraction + dependency detection. ReactFlow visualization. Versioned. |
| 4 | **Memory Engine** | **IMPLEMENTED** | `routers/memory.py`, `services/mastery_computer.py`, `services/confusion_detector.py`, `services/memory_insight_generator.py` | SM-2 spaced repetition. Confusion detection (rule-based). Nightly insight generation. 10 tests. |
| 5 | **Exam Intelligence** | **PARTIAL** | `models.py:ExamPaper`, `models.py:Question`, `models.py:ExamTopicFrequency` | DB schema exists. Alembic migration creates tables. **Zero router, service, endpoint, or test.** |
| 6 | **Prediction** | **PARTIAL** | `services/mastery_computer.py:_compute_forgetting_risk()` | Forgetting risk computed per SM-2. **No student outcome prediction, no ML model, no prediction endpoint.** |
| 7 | **OCR** | **NOT PRESENT** | `services/job_manager.py:82` (error message mentioning OCR) | Named in job_type comment. **Zero OCR library imported. Image-only PDFs always fail.** |
| 8 | **Image Generation** | **NOT PRESENT** | — | **No matplotlib, PIL, or any image library. No endpoint.** |
| 9 | **SVG Generation** | **NOT PRESENT** | — | **No SVG export capability. Only inline SVG in one UI component (`ConceptNode.tsx`).** |
| 10 | **Multi-Agent** | **NOT PRESENT** | — | **No crewai/langgraph/autogen. Single LLM calls only. No agent coordination.** |
| 11 | **Tool Use** | **NOT PRESENT** | — | **No OpenAI function calling. No Ollama `tools` parameter. No tool definitions.** |
| 12 | **Planning** | **NOT PRESENT** | — | **No task decomposition, no ReAct loop, no chain-of-thought. Monolithic prompts only.** |
| 13 | **Adaptive Learning** | **PARTIAL** | `models.py:Concept.difficulty`, `services/mastery_computer.py` | Student preferences + difficulty levels + SM-2 exist. **No personalized path generation, no adaptive content recommendation.** |
| 14 | **Adaptive Tutoring** | **NOT PRESENT** | — | **No Socratic questioning, no tutoring session model, no `/api/tutor` router.** |
| 15 | **Authentication** | **NOT PRESENT** | — | **Zero auth. No login, registration, passwords, tokens, sessions. `main.py:65-70` has CORS only.** |
| 16 | **Authorization** | **NOT PRESENT** | — | **Zero access control. Every endpoint accepts any `student_id`. No `Depends()` guards.** |

## Summary

| Category | Count |
|----------|-------|
| IMPLEMENTED | 4 (Resource Engine, Academic Search, Concept Graph, Memory Engine) |
| PARTIAL | 3 (Exam Intelligence, Prediction, Adaptive Learning) |
| NOT PRESENT | 9 (OCR, Image Gen, SVG Gen, Multi-Agent, Tool Use, Planning, Adaptive Tutoring, Auth, Authorization) |
| BROKEN | 0 |

**AURA OS is a functional RAG backend + SM-2 quiz engine.** It has exactly 4 working features. The remaining 12 features are either partial schemas or completely absent.
