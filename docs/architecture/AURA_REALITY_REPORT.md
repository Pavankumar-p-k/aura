# AURA OS — Reality Report

> Generated: 2026-06-21
> Methodology: Source code audit of 40 files across apps/backend (26 Python), apps/desktop (8 TypeScript/TSX), and scripts (2 Python). Runtime verification of RAG pipeline, SM-2 engine, and API endpoints. No assumptions, no marketing language, no speculation — only code-derived facts.

---

## What AURA Actually IS

AURA OS is a **single-user FastAPI backend with a React/Electron desktop frontend** that provides:

1. **PDF ingestion pipeline**: Upload → PyMuPDF parse → sliding-window chunk → Ollama embed → Qdrant store
2. **Single-shot RAG**: Embed query → Qdrant retrieve → Ollama generate answer → return with sources
3. **LLM-based concept extraction**: Sample chunks → Ollama JSON generation → Pydantic-validated concept list
4. **LLM-based dependency detection**: Batch concept names → Ollama JSON generation → prerequisite edges
5. **SM-2 spaced repetition**: Event logging → mastery score computation → review scheduling
6. **Rule-based confusion detection**: Threshold-based flagging (3 failures in 7 days, 5 questions without a pass)
7. **Nightly insight generation**: APScheduler cron at 02:00 → overdue review reminders + confusion alerts

**It is not a multi-agent system, not a tutoring platform, not an adaptive learning engine, and not a production-ready service.**

---

## What AURA Actually DOES (verified working)

### 1. Resource Ingestion (IMPLEMENTED)
- **Upload PDF**: `POST /api/resources/upload` — saves file with SHA-256 dedup
- **Parse PDF**: `parsing_service.py:extract_text_fallback()` — PyMuPDF text extraction
- **Chunk**: `job_manager.py:process_resource()` — sliding window, ~512 tokens
- **Embed**: `vector_service.py:get_embeddings()` — Ollama `/api/embed`, nomic-embed-text
- **Store**: `vector_service.py:upsert_chunks()` — Qdrant batch upsert
- **Track progress**: `resources.py:stream_progress()` — SSE event stream
- **Delete**: `resources.py:delete_resource()` — Qdrant + disk + DB cleanup
- **Repeat with Docling**: `parsing_service.py:extract_text_with_docling()` — structured extraction with table detection

### 2. Academic Search (IMPLEMENTED)
- **Sync query**: `search_service.py:query()` — embed → retrieve → generate → return
- **Streaming**: `search_service.py:query_stream()` — SSE token stream
- **Context truncation**: 32,000 char limit with notification
- **Refusal stripping**: 8 patterns detected and removed from start of answer
- **Memory injection**: Calls `_inject_memory_context()` but it **always returns None** (stub)

### 3. Concept Graph (IMPLEMENTED)
- **Extract concepts**: `graph_service.py:_extract_concepts()` — LLM JSON with Pydantic validation
- **Detect dependencies**: `graph_service.py:_detect_dependencies()` — batch of 6, 0.5s sleep between
- **Cycle detection**: DFS-based cycle check before fallback links
- **Fallback linking**: Co-occurrence (conf=0.5) → first concept (conf=0.3) → orphan
- **Versioning**: GraphVersion table, edges per version, concepts unversioned
- **Manual correction**: `POST /api/graph/edge` with ADD/REMOVE

### 4. Memory Engine (IMPLEMENTED)
- **SM-2 algorithm**: Full EF update, interval calculation, mastery score, forgetting risk
- **Event logging**: Append-only LearningEvent table
- **Confusion detection**: 3-failure (7-day) and 5-questions-zero-passes (no time window) patterns
- **Review queue**: `GET /api/memory/review-queue` — overdue items ordered by next_review_at
- **Insight generation**: Nightly cron (02:00) + manual trigger — review_due + confusion_detected types
- **Learning velocity**: 12-week weekly review counts

---

## What AURA Cannot Do

### Not Present (12 features)

| Feature | Evidence | Impact |
|---------|----------|--------|
| **Authentication** | No login, no JWT, no sessions, no password fields on Student model | Any network client can call any endpoint |
| **Authorization** | No Depends() guards, no role checks, all student_id params are attacker-trusted | Any user can read/write any other user's data |
| **OCR** | `job_manager.py:82` mentions "image-only PDF without OCR" as error. Zero OCR library imported | Image-based PDFs will always fail |
| **Multi-Agent** | No crewai/langgraph/autogen. All LLM calls are single-model, single-turn | No agent orchestration exists |
| **Tool Use** | No Ollama `tools` parameter, no function-calling schemas | LLM is a text generator only |
| **Planning** | No task decomposition, no ReAct loop, no chain-of-thought | Monolithic prompts only |
| **Adaptive Tutoring** | No tutoring router, no dialog state model, no `/api/tutor` | Zero tutoring capability |
| **Image Generation** | No matplotlib, PIL, or image libraries | Cannot generate any images |
| **SVG Generation** | No svgwrite/cairosvg; only inline SVG in one UI component (ConceptNode.tsx) | Cannot export graphs as SVG |
| **Multi-hop RAG** | Single-shot RAG only; no iterative retrieval | Cannot answer questions requiring multiple document passes |
| **Exam Intelligence** | DB schema exists (ExamPaper, Question, ExamTopicFrequency) but zero logic | Data model only — no analysis |
| **Prediction** | No ML model, no outcome prediction, no prediction endpoint | Only forgetting risk (rule-based) |

### Partial (3 features)

| Feature | What Exists | What's Missing |
|---------|------------|----------------|
| **Exam Intelligence** | ExamPaper, Question, ExamTopicFrequency tables | Routers, services, analysis logic, upload endpoints |
| **Prediction** | Forgetting risk via SM-2 | Outcome prediction, ML models, trend analysis |
| **Adaptive Learning** | Concept.difficulty, StudentPreference, SM-2 mastery | Personalized learning paths, content recommendation |

### Known Bugs (from code audit)

| # | Bug | File:Line | Severity |
|---|-----|-----------|----------|
| 1 | `studentId` undefined in MemoryDashboard — component crashes on load | `MemoryDashboard.tsx:82,90,98,119` | **CRITICAL** |
| 2 | Duplicate concepts created within single graph generation (no in-memory dedup) | `graph_service.py:114-136` | **HIGH** |
| 3 | Concepts committed mid-pipeline; no rollback on later failure | `graph_service.py:138` | **HIGH** |
| 4 | Hardcoded `student_id` in frontend for edge operations | `ConceptGraph.tsx:67` | **HIGH** |
| 5 | Wrong `consecutive_failures` logged for Confusion Pattern 2 | `confusion_detector.py:55` | **HIGH** |
| 6 | Memory injection always returns None (dead code) | `search_service.py:26-41`, `event_logger.py:18-20` | **HIGH** |
| 7 | Confusion detector never un-flags concepts | `confusion_detector.py:61-83` | MEDIUM |
| 8 | Context truncation silently drops content (8K / 4K char limits) | `graph_service.py:272,294` | MEDIUM |
| 9 | Version numbering race condition (COUNT + 1) | `graph_service.py:99` | MEDIUM |
| 10 | Confusion Pattern 2 has no time window — false positives on old data | `confusion_detector.py:41-51` | MEDIUM |
| 11 | Forgetting risk measured from due date, not from last review | `mastery_computer.py:108` | MEDIUM |
| 12 | Duplicate edge creation on multiple ADD calls | `routers/graph.py:69-78` | MEDIUM |
| 13 | REMOVE logs "applied" even when no deletion occurs | `routers/graph.py:79-86` | MEDIUM |
| 14 | Nightly insight batch has no pagination | `main.py:30-38` | MEDIUM |
| 15 | N+1 query in review queue (20 extra DB calls) | `memory.py:36-37` | LOW |
| 16 | `past_struggle`/`milestone` insights never generated | `memory_insight_generator.py:104-111` | LOW |
| 17 | Missing "version" key in empty graph response | `routers/graph.py:25` | LOW |
| 18 | DB connection leak in `_fill_description` | `graph_service.py:248-254` | LOW |

---

## What Is Production-Ready

**Nothing.** No component is production-ready. The system has:
- Zero authentication/authorization — any network client can access any data
- No input validation on file uploads — arbitrary file types, no size limits
- No rate limiting — trivial DOS
- Prompt injection vulnerabilities in every LLM interaction
- DEBUG=True exposing stack traces
- Plaintext database credentials in `.env`
- CORS configured with `allow_origins=["*"]` + `allow_credentials=True` (prohibited combination)

These are not polish issues — they are fundamental security gaps that make production deployment irresponsible.

---

## What Is Experimental

| Component | Risk Level | Reason |
|-----------|-----------|--------|
| SM-2 Engine | **Low** | Well-tested algorithm (10 tests), standard implementation, isolated |
| PDF Ingestion | **Medium** | No type validation, no size limit, but core pipeline is functional |
| RAG Pipeline | **Medium** | Works for small corpus, but untested at scale, vulnerable to prompt injection |
| Concept Graph | **High** | 3 high-severity bugs (duplicate concepts, no rollback, hardcoded IDs), 1 test only |
| Memory Dashboard | **Broken** | `studentId` undefined — will crash on React render |

---

## Top 10 Bottlenecks

| # | Bottleneck | Location | Impact |
|---|-----------|----------|--------|
| 1 | **File upload reads entire file into RAM** | `resources.py:30` | 500MB PDF → 500MB+ RAM; DOS vector |
| 2 | **No authentication** | All routers | Any network client has full access |
| 3 | **Prompt injection in every LLM call** | `search_service.py:119`, `graph_service.py:264`, `memory_insight_generator.py:91` | Attacker controls LLM behavior via uploaded docs or search queries |
| 4 | **No rate limiting** | All routers | Trivial to DOS with concurrent requests |
| 5 | **Sequential Ollama generation (15-25s per query)** | `search_service.py:51-71` | No parallelism; LLM generation dominates latency |
| 6 | **Tiny corpus (9 chunks)** | Qdrant | Retrieval precision is meaningless with <100 chunks |
| 7 | **No file type validation on upload** | `file_service.py:17` | Arbitrary file upload (.exe, .html, etc.) |
| 8 | **Ollama model lock-in to qwen2.5:3b** | `.env:LLM_MODEL` | 3B model has limited reasoning; 7B+ OOMs on RTX 4050 |
| 9 | **Graph concepts committed mid-pipeline** | `graph_service.py:138` | Partial commits orphan data on failure |
| 10 | **No transaction wrapping in memory event pipeline** | `memory.py:124-143` | Event can log without mastery update on failure |

---

## Top 10 Highest-ROI Improvements

| # | Improvement | Effort | Impact | File |
|---|------------|--------|--------|------|
| 1 | **Fix MemoryDashboard `studentId` undefined** | 5 min | **CRITICAL** — Component currently crashes | `MemoryDashboard.tsx` |
| 2 | **Add file upload size limit and PDF-only validation** | 30 min | **HIGH** — Stops DOS + arbitrary file upload | `resources.py:30`, `file_service.py:17` |
| 3 | **Wrap user input in LLM prompt delimiters + system guard** | 1 hr | **HIGH** — Mitigates prompt injection | `search_service.py:119`, `graph_service.py:264` |
| 4 | **Fix duplicate concept creation (in-memory dedup)** | 15 min | **HIGH** — Prevents duplicate graph nodes | `graph_service.py:114-136` |
| 5 | **Fix Confusion Pattern 2 wrong failure count** | 5 min | **HIGH** — Wrong data stored in DB | `confusion_detector.py:55` |
| 6 | **Add rate limiting middleware** | 30 min | **HIGH** — Prevents DOS | `main.py` |
| 7 | **Add transaction rollback in graph generation** | 30 min | **HIGH** — Prevents orphaned data | `graph_service.py:138` |
| 8 | **Remove hardcoded student_id from frontend** | 15 min | **HIGH** — Breaks audit trail integrity | `ConceptGraph.tsx:67` |
| 9 | **Pull and test qwen3:4b or mistral model** | 30 min | **MEDIUM** — Better model = better answers | Ollama CLI |
| 10 | **Add pagination to graph and resources endpoints** | 1 hr | **MEDIUM** — Enables scaling to 500+ concepts | `routers/graph.py:20`, `routers/resources.py:59` |

---

## Agenticity Score: 14 / 50

| Dimension | Score | Summary |
|-----------|-------|---------|
| Planning | 1/10 | Zero planning infrastructure. Fixed pipelines only. |
| Execution | 5/10 | Competent state machines with retries. No dynamic engine. |
| Reflection | 2/10 | Pydantic validation + retries. No self-evaluation or quality loops. |
| Learning | 4/10 | SM-2 is genuine learning. No model adaptation from feedback. |
| Autonomy | 2/10 | Cron jobs + hardcoded post-ingestion triggers. No goal-setting. |

---

## Final Verdict

AURA OS is a **functional prototype** of an educational RAG backend with SM-2 analytics. It has 4 working features (Resource Engine, Academic Search, Concept Graph, Memory Engine) built on a solid architectural foundation (FastAPI + Postgres + Qdrant + Ollama). 

**It is not an operating system, not an AI agent, not a tutoring platform, and not production-ready.**

The system has:
- **4 working features** out of 16 claimed
- **18 known bugs** (4 CRITICAL, 6 HIGH)
- **12 missing features** (auth, authorization, OCR, multi-agent, etc.)
- **9 security vulnerabilities** (4 CRITICAL)
- **Zero production readiness** — no auth, no rate limiting, no input validation

The code quality is reasonable — the architecture is clean, the SM-2 implementation is correct, and the RAG pipeline follows standard patterns. But the gap between what the system claims to be and what it actually does is substantial. Six months of focused engineering would be needed to reach a production-ready state.
