# 01 — Current Capabilities

## 1. PDF Upload & Pipeline (IMPLEMENTED)

**Route:** `POST /api/resources/upload` in `routers/resources.py:17`
**Service:** `job_manager.py:20` — `process_resource()`
**Pipeline:** Upload → Save to disk (sha256 dedup) → Parse (PyMuPDF first, then Docling) → Chunk (fixed 2048-char sliding window) → Embed (Ollama nomic-embed-text via `/api/embed`) → Store in Qdrant → Auto-trigger graph generation

**Files:**
- `routers/resources.py:131` (upload, list, get, progress SSE, retry, delete)
- `services/file_service.py:34` (save_upload, delete_file, sha256 dedup)
- `services/parsing_service.py:58` (extract_text_fallback via PyMuPDF, extract_text_with_docling via Docling)
- `services/job_manager.py:157` (state machine: PARSING→CHUNKING→EMBEDDING→STORING→COMPLETED/FAILED)
- `services/vector_service.py:111` (upsert_chunks, get_embeddings, search_chunks, delete_by_resource_id)
- `models.py:130` (Resource, ResourceChunk, ProcessingJob tables)

**Limits:** Batch size 16 for embedding, chunk size 2048 chars, overlap 200 chars, 1 GB file size claim (unverified). PyMuPDF tried first (fast), Docling fallback.

## 2. RAG / Academic Search (IMPLEMENTED)

**Route:** `POST /api/search/query` and `POST /api/search/query/stream` in `routers/search.py:17`
**Service:** `services/search_service.py:254`

**Pipeline:** Embed question (Ollama nomic-embed-text) → Qdrant vector search (top 5, filtered by subject_id) → Build context from `payload["text"]` → Strip refusal patterns → Generate answer (Ollama qwen2.5:3b, raw `/api/generate`) → Optionally inject memory context (50ms timeout)

**Features:**
- Source citations (page_number, resource_id, text_preview)
- 32000-char context truncation
- Refusal pattern stripping (lines 136-154)
- Memory context injection with 50ms hard timeout (lines 20-49)
- Streaming SSE endpoint with token-by-token output
- Timing logs for embedding/search/generation phases

## 3. Concept Graph (PARTIAL)

**Route:** `GET /api/graph/{subject_id}`, `POST /api/graph/generate`, `POST /api/graph/edge` in `routers/graph.py:99`
**Service:** `services/graph_service.py:316`

**What works:**
- AI concept extraction via Ollama pydantic-validated JSON (ExtractedConcept, ExtractedConcepts models)
- AI dependency detection via Ollama pydantic-validated JSON (DetectedDependency, DetectedDependencies models)
- Batch processing (6 concepts per call, 0.5s between batches)
- 3-retry with 1.5^attempt exponential backoff
- Fallback structural linking (co-occurrence in adjacent chunks)
- Versioned graph storage (GraphVersion, Concept, ConceptDependency tables)
- Manual edge add/remove with GraphFeedback audit log
- Description auto-fill from chunk context (lines 236-261)

**What's PARTIAL:**
- Graph generation never tested end-to-end (no test subject with sufficient content)
- Fallback dependencies use hardcoded confidence (0.5 for co-occurrence, 0.3 for structural fallback)
- Sampling: only reads 50 chunks max, extracts 5 positions for large documents (lines 72-87)
- Auto-trigger from job_manager catches and logs exceptions silently (job_manager.py:142)
- Dedup check by concept name only, not semantic similarity

## 4. Memory/Spaced Repetition (IMPLEMENTED)

**Route:** `POST /api/memory/event`, `GET /api/memory/review-queue`, `GET /api/memory/insights`, `GET /api/memory/concept/{concept_id}`, `GET /api/memory/velocity`, `GET /api/memory/generate-insights` in `routers/memory.py:155`

**Services:**
- `services/event_logger.py:44` — Append-only event logging (LearningEvent table)
- `services/mastery_computer.py:110` — SM-2 algorithm (EF calculation, interval progression, mastery score = 0.6*ratio + 0.4*recency, forgetting risk computation)
- `services/confusion_detector.py:84` — Threshold-based detection (3 quiz failures in 7 days OR 5 questions without pass)
- `services/memory_insight_generator.py:125` — Generates "review_due" and "confusion_detected" insights via LiteLLM Ollama, fallback to template text

**SM-2 Parameters:** Initial EF=2.5, interval=1d→6d→EF*interval, failure resets to 1d, quality score 0-1 mapped to 0-5.

## 5. Health Checks (IMPLEMENTED)

**Route:** `GET /health` in `main.py:73`
Checks Postgres (SELECT 1), Qdrant (/healthz), Redis (PING), Ollama (/api/tags). Returns structured JSON with per-service status.

## 6. Subject Management (IMPLEMENTED)

**Route:** `GET /api/subjects` in `routers/subjects.py:14`
Lists all subjects ordered by name with id + name. Used by frontend dropdown.

## 7. Frontend (PARTIAL)

**Files:** `App.tsx`, `AcademicSearch.tsx`, `ConceptGraph.tsx`, `ResourceUpload.tsx`, `MemoryDashboard.tsx`, `ConceptNode.tsx`, `BenchmarkGraph.tsx`

**What works:**
- Subject dropdown selector with dynamic fetch
- Resource upload with SSE progress tracking
- RAG search with source evidence display
- Concept Graph with dagre layout, React Flow visualization
- Memory Dashboard with review queue, confusion alerts, velocity chart, insight feed, history search
- Benchmark graph (500-node stress test with FPS/memory/load time measurements)

**What's BROKEN:**
- `MemoryDashboard.tsx:82` uses `studentId` variable which is never defined — ALL memory API calls will fail with ReferenceError

## 8. Scripts

- `scripts/backfill_qdrant_payloads.py`: Scrolls Qdrant points, fetches full text from Postgres, updates payload with `text` and `concept_id` fields
- `scripts/reembed_qdrant.py`: Re-embeds all Postgres chunks into fresh Qdrant collection via Ollama `/api/embed`

## 9. Nightly Insight Generation

**Route:** Not a route — APScheduler job in `main.py:26`
Runs at 02:00 daily, iterates all students, generates MemoryInsight records from due reviews and confusion patterns.
