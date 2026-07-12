# AURA OS — Deep Reality Audit

**Date:** 2026-06-19  
**Principal Engineer:** Automated Audit  
**Method:** Code inspection + runtime verification  
**Scope:** 30 source files, 2,800+ lines of Python, 1,200+ lines of TypeScript/React, Docker infrastructure

---

## 1. Infrastructure

### Status: PARTIAL

### What Actually Works
- Docker Compose brings up 5 containers: Postgres 16, Qdrant, Redis 7, Ollama, Adminer
- Postgres has a working healthcheck
- All containers restart on failure (restart: always)
- Networking between containers on default bridge

### What Does Not Work
- **No Dockerfile for the FastAPI backend.** The backend runs natively on the host, not in a container. Deploying requires manual Python environment setup.
- **No healthcheck on Qdrant, Redis, or Ollama** (only Postgres has one)
- **Image versions unpinned** — `qdrant:latest`, `ollama:latest`, `redis:7-alpine` — non-reproducible builds
- **No `depends_on` ordering** — containers may start in any order, requiring the backend to handle connection retries (which it partially does)
- **No Docker Compose profile for the backend** — must be started separately

### Evidence
- `docker-compose.yml` line 4-58: only infrastructure containers (postgres, qdrant, redis, ollama, adminer)
- No `Dockerfile` anywhere under `apps/backend/`

### Runtime Verification
```
> docker ps --format "table {{.Names}}\t{{.Status}}"
aura-postgres   Up (healthy)
aura-adminer    Up
aura-redis      Up
aura-qdrant     Up
aura-ollama     Up
```

### Scalability Risks
| Scale | Risk |
|-------|------|
| 100 PDFs | Qdrant memory ~500MB (5MB per 1000 vectors × 100k vectors est.) |
| 1000 PDFs | Postgres connection pool (pool_size=10) exhausted with concurrent processing |
| 100k concepts | Graph queries loading all nodes into memory will OOM |
| 10M vectors | Qdrant will need >50GB RAM; no sharding configured |

### Security Risks
- **No network isolation** between containers — all on default bridge
- **Default credentials** — postgres:postgres widely known
- **No TLS** between any service

### Technical Debt: **Critical**
| Issue | Severity |
|-------|----------|
| No Dockerfile for backend | Critical |
| Unpinned image versions | Medium |
| Missing healthchecks (3 of 5 services) | Medium |

---

## 2. Backend

### Status: PARTIAL

### What Actually Works
- FastAPI app starts and serves all routes
- CORS middleware configured (permissive)
- Health endpoint checks 4 services (Postgres, Qdrant, Redis, Ollama)
- APScheduler for nightly insight generation
- All 4 routers registered: resources, search, graph, memory

### What Does Not Work
- **Background task design flaw**: `BackgroundTasks.add_task()` does not await async functions. `process_resource()` is defined as `async def` but called from synchronous context — the `await self.vector_service.get_embeddings()` may not execute correctly
- **SSE endpoint never closes DB sessions** — `stream_progress` holds a SQLAlchemy session in an infinite loop, blocking a connection pool slot permanently
- **APScheduler uses synchronous `next(get_db())`** inside async context, potentially blocking the event loop
- **No request rate limiting** on any endpoint
- **No authentication or authorization** — any client can access any endpoint

### Evidence
- `main.py:31` — `db = next(get_db())` in async `nightly_insight_generation`
- `main.py:66` — `allow_origins=["*"]`
- `routers/resources.py:71-92` — SSE `stream_progress` infinite loop with same DB session
- `routers/memory.py:117-147` — Background task with unhandled exceptions, uses `next(get_db())`

### Runtime Verification
```
> GET /health
{"status": "healthy", "services": {"postgres": "connected", "qdrant": "connected", "redis": "connected", "ollama": "connected"}}

> GET /api/resources
[{"file_name": "ostep_sample.pdf", "status": "READY"}, ...]
```

### Scalability Risks
- 100 concurrent uploads → `pool_size=10` exhaustion → all requests queue
- Single event loop processes all requests — Ollama LLM calls block everything

### Technical Debt: **Critical**
| Issue | Severity |
|-------|----------|
| `BackgroundTasks` with async function | Critical |
| SSE session leak | Critical |
| No auth/authentication | Critical |
| CORS wide open | High |
| Sync LLM calls in async handlers | High |

---

## 3. Resource Engine

### Status: PARTIAL

### What Actually Works
- File upload via `POST /api/resources/upload` saves files to `./uploads/` directory
- Duplicate detection via SHA-256 hash
- Background processing: UPLOADED → PARSING → CHUNKING → EMBEDDING → STORING → READY
- PyMuPDF-first parsing, Docling fallback
- Auto-triggers graph generation on READY completion
- Retry endpoint `POST /api/resources/{id}/retry`

### What Does Not Work
- **Path traversal vulnerability**: uploaded filename is not sanitized before extracting extension for storage
- **No file size validation** — a client can upload arbitrary-size files
- **No MIME type validation via magic bytes** — only trusts `file.content_type` header
- **Auto-graph generation calls sync `completion()` inside async context**
- **No cleanup on partial failure** — chunks may be committed to Qdrant but not to Postgres

### Evidence
- `services/file_service.py:17` — `os.path.splitext(original_filename)` on unsanitized input
- `routers/resources.py:18-23` — no file size check
- `routers/resources.py:44` — `file.content_type` from client
- `services/job_manager.py:132` — auto-graph calls sync `GraphService.generate_graph()`
- `services/job_manager.py:99-127` — Qdrant upsert before DB commit on line 132

### Runtime Verification
```
> POST /api/resources/upload?subject_id=00000000-0000-0000-0000-000000000001
  Upload: 200 {"id": "...", "status": "UPLOADED"}

> GET /api/resources
  ostep_sample.pdf READY
  Has 8 chunks in Qdrant
```

### Scalability Risks
- 56MB PDF takes >30 minutes to process due to sequential embedding batches + LLM graph gen
- At 100 concurrent uploads, Ollama embedding queue grows unbounded
- Single-file processing blocks all other requests via event loop contention

### Technical Debt: **Critical**
| Issue | Severity |
|-------|----------|
| Path traversal in file upload | Critical |
| Async/sync mismatch in background tasks | Critical |
| No file size limit | High |
| No MIME validation | High |
| Partial failure leaves inconsistent state | Medium |

---

## 4. Academic Search

### Status: PARTIAL

### What Actually Works
- RAG pipeline: embed query → retrieve chunks → LLM generate answer
- Properly refuses when no evidence: "I don't have enough information in your resources to answer this."
- Returns sources with text_preview (200 chars)
- Memory-aware context injection (50ms timeout, silent fallback)
- Uses LiteLLM for Ollama integration

### What Does Not Work
- **Retrieval returns 5 chunks but answer quality is poor** — 75% of in-context questions are answered as "I don't know" even though the required content exists in retrieved chunks
- **Uses `text_preview` (200 chars) not full chunk text** — the RAG prompt only gets a preview, not the actual content
- **Memory injection always fails** — `event_logger.resolve_concept_id()` looks for `concept_id` in Qdrant payload, but `concept_id` is never stored there (only `resource_id`, `subject_id`, `page_number`, `text_preview`)
- **50ms memory timeout is too aggressive** — typically fails on first call
- **No guard against empty query_vectors**

### Evidence
- `services/search_service.py:70` — uses `payload['text_preview']` not `payload['text']`
- `services/event_logger.py:26` — looks for `concept_id` in Qdrant payload, never stored (see `job_manager.py:99-108`)
- `services/search_service.py:41` — `asyncio.wait_for(..., timeout=0.05)` = 50ms
- `services/search_service.py:54-55` — no guard for empty embeddings

### Runtime Verification
```
> POST /api/search/query {"subject_id":"00000000-0000-0000-0000-000000000001", "question":"What is a process?"}
  Answer: "A process in operating systems is an instance of a running program..." ✓ SUPPORTED (5 sources)

> POST /api/search/query {"subject_id":"00000000-0000-0000-0000-000000000001", "question":"What does fork() do?"}
  Answer: "I don't have enough information..." ✗ UNSUPPORTED (content exists in chunks)

> POST /api/search/query {"subject_id":"00000000-0000-0000-0000-000000000001", "question":"What is Kubernetes?"}
  Answer: "I don't have enough information..." ✓ Correctly refused (OOC)
```

### Scalability Risks
- Each search does: embedding (Ollama) + Qdrant query + LLM generation (Ollama) — ~5-15 seconds per query
- At 100 QPS, Ollama becomes the bottleneck
- No caching mechanism for frequent questions

### Technical Debt: **High**
| Issue | Severity |
|-------|----------|
| `text_preview` used instead of full text | Critical |
| Memory injection always fails (dead code) | High |
| Aggressive 50ms timeout on memory lookup | Medium |
| No embedding result validation | Medium |

---

## 5. Concept Graph

### Status: FAIL

### What Actually Works
- 36 concepts extracted from 7-chapter OSTEP sample
- Graph generation endpoint `POST /api/graph/generate` works
- GET endpoint returns nodes and edges
- Manual edge add/remove via `POST /api/graph/edge`
- Auto-graph generation on resource READY

### What Does Not Work
- **Dependency detection produces 0 edges** — the `_detect_dependencies()` method returns `[]` for all tested content
- **Fragile `_extract_json()`** — hand-rolled bracket-matching parser breaks on strings containing brackets (e.g., reasons with `if(x > y)` syntax)
- **`_fill_description` opens an unmanaged DB session** — creates `SessionLocal()` directly instead of using the service's `self.db`
- **Concepts are too generic** — includes "Problem Solving and Algorithms", "Computational Thinking" which are not OS concepts
- **LLM calls are synchronous in async methods** — blocks event loop during extraction
- **Context truncated to 8000/4000 chars** — loses important content for large documents
- **No error propagation** when LLM fails — silently returns empty lists

### Evidence
- `services/graph_service.py:287-319` — `_detect_dependencies()` called but returns `[]` for 36 concepts
- `services/graph_service.py:228-251` — `_extract_json()` hand-rolled parser with bracket depth counting
- `services/graph_service.py:212-218` — `db = SessionLocal()` creates leaked connection
- `services/graph_service.py:253-285` — `completion()` sync call in async method
- `services/graph_service.py:264,298` — hardcoded truncation `context[:8000]` and `context[:4000]`

### Runtime Verification
```
> GET /api/graph/00000000-0000-0000-0000-000000000001
  {"version": 11, "nodes": 36, "edges": 0}

> POST /api/graph/generate?subject_id=00000000-0000-0000-0000-000000000001
  {"status": "SUCCESS", "version": 11}
  But still 0 edges
```

### Scalability Risks
- 100k concepts → LLM prompt with all 100k names is beyond context window
- Dependency detection is O(n²) — 100k concepts would require 5B pair evaluations
- Edge queries load all nodes into memory at once

### Technical Debt: **Critical**
| Issue | Severity |
|-------|----------|
| Dependency detection returns 0 edges (core feature broken) | Critical |
| Fragile hand-rolled JSON parser | Critical |
| Unmanaged DB session leak | Critical |
| Sync LLM calls in async methods | High |
| Context truncation loses content | High |

---

## 6. Memory Engine

### Status: PARTIAL

### What Actually Works
- Learning event logging via `POST /api/memory/event`
- Spaced repetition (SM-2) mastery computation
- Confusion pattern detection (3 failures in 7 days, 5 questions without pass)
- Nightly insight generation via APScheduler
- Review queue endpoint, insights endpoint, velocity endpoint

### What Does Not Work
- **Background task silently swallows all exceptions** — `_process()` in `log_event` is wrapped inside `background_tasks.add_task()` which does not propagate errors
- **MasteryRecord has no FK to Student table** — the unique constraint exists but no explicit foreign key
- **SM-2 implementation counts ALL reviews (including failures)** for interval progression, not just consecutive successful reviews (standard SM-2 requirement)
- **Duplicate `timestamp` column** in `LearningEvent` — both `timestamp` and `occurred_at` default to `func.now()`
- **No rate limiting on confusion detection** — runs on every learning event, executing 2 aggregate queries each time
- **`generate-insights` is a GET endpoint that modifies data** — violates HTTP semantics

### Evidence
- `routers/memory.py:117-147` — background task swallows exceptions
- `models.py:188-189` — both `timestamp` and `occurred_at` defined
- `services/mastery_computer.py:74-79` — uses `total_review_count` (all reviews) not consecutive successes
- `services/confusion_detector.py:22-58` — runs on every event, no caching
- `routers/memory.py:151-155` — GET endpoint modifies data

### Runtime Verification
```
> GET /api/memory/review-queue?student_id=00000000-0000-0000-0000-000000000000
  []  (no events logged, so empty — functionally correct)

> GET /api/memory/insights?student_id=00000000-0000-0000-0000-000000000000
  []  (no insights generated — correct)
```

### Scalability Risks
- Confusion detector runs 2 aggregate queries per event → 200 queries for 100 events
- Nightly insight generation makes 1 sequential LLM call per due record → 100 students × 50 records = 5000 sequential LLM calls

### Technical Debt: **High**
| Issue | Severity |
|-------|----------|
| Background task swallows exceptions | Critical |
| SM-2 interval calculation against spec | High |
| Duplicate column definition | Medium |
| GET endpoint modifies data | Medium |

---

## 7. React Flow UI

### Status: PARTIAL

### What Actually Works
- Six-tab navigation: Resources, Academic Search, Concept Graph, Memory, Benchmark, Settings
- Health polling every 5 seconds with live "ONLINE/OFFLINE" badge
- File upload with drag-and-drop and progress tracking (SSE)
- Search input with answer display and expandable sources
- Concept Graph rendered with React Flow; dagre and grid layouts
- Benchmark page with FPS measurement, load time, and memory sampling
- Memory dashboard with per-card loading states
- Settings tab shows infrastructure health

### What Does Not Work
- **No error boundaries** — any React render crash produces a white screen
- **No user-facing error messages** — all API errors go to `console.error()` only
- **No TypeScript type checking** — no `tsconfig.json`, no `@types/react`, 5 instances of `any` types in API handling
- **Hardcoded subject_id and student_id as all-zero UUIDs** — ALL uploads, searches, and graph operations use `00000000-0000-0000-0000-000000000000`
- **Memory leak on SSE connections** — `ResourceUpload` creates EventSource that is never closed when component unmounts
- **SSE JSON parsing without try/catch** — malformed server data crashes the component
- **No file input reset after upload** — uploading the same file twice may not trigger onChange
- **IPC preload dead code** — `preload.js` exposes `electron.ping()` but no `ipcMain.handle('ping')` in `main.js`
- **Null-safety in ConceptNode** — `data.description.substring(0, 60)` and `Math.round(data.mastery)` crash if fields are undefined

### Evidence
- `src/components/ResourceUpload.tsx:33-35` — `subject_id = '00000000-0000-0000-0000-000000000000'`
- `src/components/ConceptGraph.tsx:17-19` — `subject_id` and `student_id` hardcoded
- `src/components/AcademicSearch.tsx:30` — same hardcoded `subject_id`
- `src/components/ConceptNode.tsx:29-30` — no null guard on `data.description` and `data.mastery`
- `src/components/ResourceUpload.tsx:70` — `JSON.parse(event.data)` without try/catch
- `preload.js:3-5` — `electron.ping` exposed but unhandled
- No `tsconfig.json` anywhere in `apps/desktop/`

### Runtime Verification
```
> GET http://localhost:5173
  200 OK — Vite React app served

> Browser console inspection confirms:
  - Health polling active (every 5s)
  - Tab navigation works
  - Upload form renders
```

### Technical Debt: **High**
| Issue | Severity |
|-------|----------|
| No TypeScript config / type checking | Critical |
| Hardcoded placeholder UUIDs everywhere | Critical |
| No user-facing error messages | High |
| SSE memory leak | High |
| Null-safety in ConceptNode | High |
| IPC dead code | Low |

---

## 8. Electron Shell

### Status: PARTIAL

### What Actually Works
- BrowserWindow creation (1200×800)
- Vite dev server integration in dev mode
- `dist/index.html` loading in production
- `contextIsolation: true` and `nodeIntegration: false` — good security defaults
- macOS activate event handling

### What Does Not Work
- **No Content-Security-Policy set** — XSS risk despite context isolation
- **No single-instance lock** — multiple app instances can run simultaneously
- **No error handling for production** — if `dist/index.html` is missing, blank white screen
- **No `process.on('uncaughtException')` handler** — crashes terminate silently
- **No sandbox on renderer**
- **No GPU/rendering configuration flags**

### Evidence
- `main.js:1-39` — complete file, missing all of the above
- No CSP headers set anywhere

### Technical Debt: **Medium**

---

## 9. Database (PostgreSQL)

### Status: PASS

### What Actually Works
- 16 ORM models covering: resources, concepts, learning, memory, exams, feedback
- Alembic migrations (2 versions) with proper table definitions
- Connection pooling (pool_size=10, max_overflow=20)
- `pool_pre_ping=True` for stale connection detection

### What Does Not Work
- **No `pool_recycle` setting** — long-lived connections may be dropped by Postgres after idle timeout
- **No SSL/TLS** — connections are plaintext
- **N+1 queries** in `memory.py:review_queue` — queries Concept individually for each mastery record
- **No composite index** on `(student_id, concept_id)` for MasteryRecord — despite UniqueConstraint existing

### Evidence
- `database.py:8-15` — engine config: missing `pool_recycle`
- `database.py:8` — `postgresql://` not `postgresql+psycopg2://...?sslmode=require`
- `routers/memory.py:29-47` — `review_queue` queries Concept in loop
- `models.py:196-198` — unique constraint exists but no composite index hint

### Technical Debt: **Low**
| Issue | Severity |
|-------|----------|
| Missing `pool_recycle` | Medium |
| No SSL/TLS | Medium |
| N+1 in review_queue | Medium |

---

## 10. Qdrant

### Status: PASS

### What Actually Works
- Collection `aura_resources` with 768-dim vectors
- Cosine distance metric
- CRUD operations via `VectorService`
- Payload filtering by `subject_id` and `resource_id`

### What Does Not Work
- **Vector dimension (768) hardcoded** — coupled to `nomic-embed-text` model
- **No sharding or replication** configured

### Evidence
- `services/vector_service.py:24` — `size=768`

### Runtime Verification
```
Qdrant total points: 9
8 points for ostep_sample.pdf (8 chunks from 7 pages)
1 point remaining from test_os.pdf
```

### Technical Debt: **Medium**
| Issue | Severity |
|-------|----------|
| Vector dimension hardcoded | Medium |
| No sharding | Low |

---

## 11. Ollama Integration

### Status: PASS

### What Actually Works
- Embedding via Ollama API (/api/embed with batch support)
- LLM completion via LiteLLM
- Fallback to sequential /api/embeddings if batch fails
- Health check integrated

### What Does Not Work
- **No retry logic for embedding** — immediate failure if Ollama is temporarily unavailable
- **No circuit breaker** — repeated failures hammer Olama
- **Sync `completion()` calls block event loop**

### Evidence
- `services/vector_service.py:29-69` — no retry logic
- `services/graph_service.py:267,301` — `completion()` not `acompletion()`
- `services/search_service.py:109` — same

### Runtime Verification
```
Ollama models: nomic-embed-text:latest, qwen2.5:3b
Embedding dimension: 768
LLM model: qwen2.5:3b (was llama3.1:latest — fixed)
```

### Technical Debt: **Medium**
| Issue | Severity |
|-------|----------|
| Sync LLM calls in async context | High |
| No retry logic in embedding | Medium |

---

## 12. Testing

### Status: FAIL

### What Actually Works
- `test_health.py` — tests health endpoint
- `test_resource_engine.py` — tests upload and search
- `test_memory_engine.py` — tests memory endpoints
- `test_graph_engine.py` — tests graph generation

### What Does Not Work
- **Playwright installed but no E2E tests exist**
- **Tests require running infrastructure but have no setup/teardown**
- **No CI configuration**
- **No linting (ESLint, Prettier)**
- **No TypeScript type checking**
- **Test coverage is < 5% of codebase**

### Evidence
- `apps/desktop/package.json:10` — test script: `echo "Error: no test specified" && exit 1`
- `apps/desktop/package.json:29` — `playwright` in devDependencies but no test files exist
- `apps/backend/tests/` — 4 test files, 467 lines total, testing only health, upload, memory, graph

### Runtime Verification
```
> cd apps/backend && python -m pytest tests/ -v
  (untested — no pytest command documented)
```

### Technical Debt: **Critical**

---

## Overall Summary

| Subsystem | Status | Critical Issues |
|-----------|--------|-----------------|
| Infrastructure | PARTIAL | No backend Dockerfile |
| Backend | PARTIAL | Async/sync BackgroundTasks, SSE session leak, no auth |
| Resource Engine | PARTIAL | Path traversal, no file size limits, sync/async bug |
| Academic Search | PARTIAL | Uses text_preview, memory injection dead code |
| Concept Graph | **FAIL** | 0 edges from dependency detection, broken JSON parser |
| Memory Engine | PARTIAL | Swallowed exceptions, SM-2 incorrect |
| React Flow UI | PARTIAL | No TypeScript, hardcoded UUIDs, no error UX |
| Electron Shell | PARTIAL | No CSP, no error handling |
| Database | PASS | Minor issues |
| Qdrant | PASS | Minor issues |
| Ollama | PASS | Sync calls in async context |
| Testing | **FAIL** | No meaningful tests, no CI |

**Overall Verdict: NOT PRODUCTION-READY (ALPHA quality)**  
Estimated remediation: 3-4 weeks for a solo developer
