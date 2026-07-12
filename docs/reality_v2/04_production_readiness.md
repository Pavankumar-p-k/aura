# 04 — Production Readiness

## NOT Production Ready

### Security: Score 0/10
- **No authentication:** Any HTTP client can access all endpoints
- **No authorization:** `student_id` is a user-supplied query parameter with zero validation
- **No secrets management:** `APP_SECRET_KEY = "development-secret-key-change-in-production"` in config.py
- **CORS misconfigured:** `allow_origins=["*"]` with `allow_credentials=True` (invalid per spec)
- **No input sanitization** beyond Pydantic validation
- **No rate limiting**
- **No audit logging** beyond append-only LearningEvent table
- **No HTTPS**

### Scalability: What breaks at each scale

**At 10 students:**
- Nothing noticeable. Single Postgres, single Qdrant, single Ollama instance handles everything.

**At 1,000 students:**
- `nightly_insight_generation()` iterates ALL students sequentially (`main.py:33`). Will take hours for 1,000 students. No parallelization, no batching.
- `search_service._inject_memory_context()` opens/closes a DB session per call (lines 25, 29-41). DB connection pool of 10 will be exhausted.
- Memory insight generator uses LiteLLM for every single insight (memory_insight_generator.py:116). At 1,000 students with 50 concepts each = 50,000 LLM calls per night.

**At 10,000 students:**
- All memory services fail: `MasteryComputer.update()` is called per event in background task, but creates a new DB session each time (`routers/memory.py:117-146`). 10k concurrent background tasks will crash Postgres connection pool.
- Postgres pool_size=10, max_overflow=20 (`database.py:13`). Any burst of background tasks exhausts connections.
- Qdrant runs single-node with no sharding. Single collection `aura_resources` has no partition strategy.
- Graph generation for every resource upload (auto-triggered in job_manager.py:138) will queue endlessly.

**At 1M chunks:**
- Qdrant search may slow: single collection, no index optimization configured in code. The `_ensure_collection()` creates vanilla `VectorParams` (vector_service.py:23-26) with no quantization, no HNSW config.
- `search_chunks()` uses `limit=5` default — fine for search, but `delete_by_resource_id()` iterates resource_id filter without limit — could be slow.
- Postgres `resource_chunks` table has no composite index on `(resource_id, chunk_index)`.

**At 100GB documents:**
- All file I/O is single-disk. `UPLOAD_DIR` is a local directory (`./uploads`). No S3/object storage.
- `FileService.save_upload()` reads entire file into memory (`file_data`), then writes to disk. A 1GB file consumes 1GB+ RAM just for upload.
- Parsing with PyMuPDF requires loading entire PDF into memory.
- No streaming ingest pipeline.

### Reliability
- No transaction rollback in `process_resource()`: if embedding fails mid-batch, some points may be in Qdrant but chunks not in Postgres, or vice versa.
- Graph auto-generation failure is silently caught (`job_manager.py:142`).
- Ollama client has 120s timeout but no circuit breaker. Repeated failures cascade.
- `background_tasks.add_task(job_manager.process_resource, resource.id)` in resources.py:55 — FastAPI background tasks have no persistence. If the server restarts, all in-flight jobs are lost.
- SSE progress endpoint (`routers/resources.py:71`) polls DB every 1 second — creates N+1 query pattern per connected client.

### Monitoring
- Only logging (INFO level, stdout). No metrics, no traces, no structured logging.
- Health endpoint is the only observability tool.
- No request IDs, no span tracing, no performance budgets.

### Testing
- 4 test files exist but are integration tests requiring live Postgres and Ollama
- `test_graph_engine.py:67` — test explicitly says "We won't call the real LLM here" — tests verify nothing beyond DB setup
- `test_resource_engine.py` depends on hardcoded UUID `00000000-0000-0000-0000-000000000000` in test_subject fixture
- No CI/CD pipeline configured
- No unit tests for search_service, graph_service, vector_service, file_service
- No test fixtures for Qdrant or Ollama (all tests require live services)

### Dependencies
- 15 packages in requirements.txt. Minimum versions specified (>=), no lockfile.
- No pinning of transitive dependencies.
- Docling requires heavy model downloads (not tracked in requirements — it pulls Dender, DeepDoc, etc. at runtime).

## Production-Ready Components

### What COULD go to production with hardening
- Health endpoint (`main.py:73`): simple, correct, structured. Add auth.
- File dedup (sha256 check): simple and correct.
- SM-2 master computer (`mastery_computer.py`): clean implementation with no external dependencies. Unit-testable.
- Pydantic models in graph_service (`ExtractedConcept`, `ExtractedConcepts`, etc.): validate LLM output correctly.
