# AURA OS — ROADMAP V3

Based on `verification_report.md`. Sorted strictly by ROI for 100 daily students.

---

## TOP 20 BUGS (by user impact)

| # | Bug | Severity | Files | Fix | Hours |
|---|-----|----------|-------|-----|-------|
| 1 | Memory events fail with FK violation | CRITICAL | `routers/memory.py:112`, `services/event_logger.py:31` | Create seed student or allow null student_id | 1 |
| 2 | MemoryDashboard crashes (studentId undefined) | CRITICAL | `MemoryDashboard.tsx:80-101` | Add studentId prop or extract from auth | 1 |
| 3 | Dependency detection produces 0 edges | HIGH | `services/graph_service.py:280-303` | Fix prompt, increase batch size, add LLM debug logging | 8 |
| 4 | Graph concepts from wrong subject | HIGH | `services/graph_service.py:66-93` | Filter chunks by subject_id, verify context contains OS content | 4 |
| 5 | RAG takes 30s average (22s LLM) | HIGH | `services/search_service.py:51-71` | Lower num_predict, use smaller model, add streaming | 4 |
| 6 | Memory context injection disabled | HIGH | `services/event_logger.py:18-20` | Wire up concept_id from Qdrant payload | 2 |
| 7 | No student creation API | HIGH | No route exists | Add POST /api/students endpoint | 2 |
| 8 | LiteLLM in insight generator (known refusal bug) | MEDIUM | `services/memory_insight_generator.py:116` | Switch to raw Ollama generate | 1 |
| 9 | Benchmark hardcoded deadbeef UUID | MEDIUM | `BenchmarkGraph.tsx:14` | Accept subjectId prop | 0.5 |
| 10 | Qdrant client/server version mismatch | MEDIUM | `services/vector_service.py:12` | Pin qdrant-client to 1.12.x | 0.5 |
| 11 | Refusal stripping fragile (9 hardcoded patterns) | MEDIUM | `services/search_service.py:136-154` | Use LLM classification instead | 4 |
| 12 | Context truncates beginning, not end | LOW | `services/search_service.py:111-113` | Truncate from start or summary | 0.5 |
| 13 | No .env found in apps/backend | LOW | `config.py:46` | Add .env.example copy to backend dir | 0.5 |
| 14 | Missing student seed in test fixtures | MEDIUM | `tests/test_memory_engine.py` | Add default student to migrations | 2 |
| 15 | SSE polls DB every 1s (N+1 per client) | MEDIUM | `routers/resources.py:75-90` | Cache job status or use push model | 4 |
| 16 | Background tasks not persisted | MEDIUM | `routers/resources.py:55` | Replace FastAPI BackgroundTasks with Celery/ARQ | 16 |
| 17 | EventLogger opens new DB session per call | MEDIUM | `routers/memory.py:117-146` | Reuse parent session | 2 |
| 18 | No index on resource_chunks(resource_id, chunk_index) | LOW | `models.py:148-158` | Add SQLAlchemy Index | 0.5 |
| 19 | vector_service.search_chunks uses sync client | LOW | `services/vector_service.py:77-96` | Switch to async Qdrant client | 2 |
| 20 | GraphService.generate_graph() is 170-line method | LOW | `services/graph_service.py:66-234` | Split into smaller methods | 3 |

---

## TOP 20 SCALABILITY ISSUES

| # | Issue | Impact at 100 users | Impact at 1000 users | Fix | Hours |
|---|-------|---------------------|----------------------|-----|-------|
| 1 | Postgres pool_size=10, max_overflow=20 | OK | Connection starvation | Increase pool, add PgBouncer | 4 |
| 2 | RAG LLM at 22s/query serial | OK but slow | 220s per user if queued | Add request queue, model parallel | 16 |
| 3 | Nightly insight loops ALL students sequentially | OK (100 students ≈ 1h) | 10h+ for 1000 | Batch processing, parallelize | 8 |
| 4 | Background tasks in-process, non-durable | Jobs lost on restart | Critical | Celery/ARQ + Redis | 16 |
| 5 | Qdrant single collection, no sharding | OK | 1M+ chunk search slow | Add collection per subject, HNSW config | 8 |
| 6 | Embedding cache missing | Duplicate API calls | 28x duplicate per day | In-memory LRU cache | 2 |
| 7 | File I/O reads entire upload into RAM | 1GB file = 1GB RAM | OOM | Streaming file read | 4 |
| 8 | No upload size limit in API | 10GB file possible | Disk full | Add max_size validator | 1 |
| 9 | Graph auto-generation per upload | OK (few uploads) | Queuing cascade | Make it manual trigger only | 1 |
| 10 | SSE poll every client every 1s | N+1 DB queries | 1000qps on processing_jobs | Push via WebSocket | 8 |
| 11 | No rate limiting | Abuse possible | DDoS | Add slowapi middleware | 2 |
| 12 | No request queue for Ollama | Concurrent requests crash | OOM on GPU | Semaphore on LLM calls | 4 |
| 13 | Memory events create new DB per call | 100 sessions/second | Connection pool crash | Reuse session | 2 |
| 14 | No pagination on GET /api/resources | 10000 resources loaded at once | Slow | Add limit/offset | 2 |
| 15 | Concept graph sampling at 50 chunks | Skips content for large books | Incomplete graphs | Smart sampling by topic | 4 |
| 16 | No chunk dedup at embedding level | Duplicate vectors for similar text | Storage waste | Add embedding hash index | 4 |
| 17 | Qdrant delete_by_resource_id scans all | Slow for large collections | Minutes | Add payload index | 1 |
| 18 | A single upload triggers graph build | Delays next upload | Cascade | Move to scheduled job | 2 |
| 19 | No compression for stored files | Raw PDFs stored | Disk cost | Add gzip compress for inactive | 4 |
| 20 | All async from single event loop | Blocking on sync Qdrant calls | Event loop blocked | Make vector_service fully async | 8 |

---

## TOP 20 SECURITY ISSUES

| # | Issue | SeverITY | Files | Fix | Hours |
|---|-------|----------|-------|-----|-------|
| 1 | No authentication whatsoever | CRITICAL | All routers | Add JWT middleware | 16 |
| 2 | No tenant isolation | CRITICAL | All memory/search/graph routers | Tie student_id to JWT token | 8 |
| 3 | CORS allow_origins=["*"] with credentials | CRITICAL | `main.py:65-71` | Fix to specific origins | 1 |
| 4 | APP_SECRET_KEY default in source | CRITICAL | `config.py:39` | Fail if default used in production | 1 |
| 5 | No HTTPS | CRITICAL | `main.py:134` | Add TLS termination (reverse proxy) | 8 |
| 6 | No input size limits | HIGH | `routers/resources.py:30` | Add max_size to UploadFile | 1 |
| 7 | No rate limiting | HIGH | All | Add slowapi | 2 |
| 8 | No audit trail for AI calls (table exists, unused) | HIGH | `models.py:341-353` | Write to ai_model_runs in services | 4 |
| 9 | File path traversal possible | MEDIUM | `services/file_service.py:19` | Validate stored path | 1 |
| 10 | No CSRF protection | MEDIUM | All | Add CSRF middleware | 4 |
| 11 | No request validation beyond types | MEDIUM | All routers | Add business rule validation | 8 |
| 12 | Error messages leak internal state | MEDIUM | `services/job_manager.py:45` | Sanitize error messages for API responses | 2 |
| 13 | No session management | HIGH | None | Add redis-based sessions | 8 |
| 14 | API key can be any string | MEDIUM | None | Enforce key format + rotation | 4 |
| 15 | Student data accessible by any client | HIGH | `routers/memory.py:29-155` | Add ownership check | 4 |
| 16 | No password policy | MEDIUM | (no auth yet) | Add when auth is built | 2 |
| 17 | No security headers (HSTS, CSP, etc.) | MEDIUM | `main.py:65` | Add SecurityMiddleware | 1 |
| 18 | File upload MIME type trust | MEDIUM | `routers/resources.py:45` | Validate actual content, not header | 2 |
| 19 | No backup strategy for database | HIGH | N/A | Document pg_dump, automate | 4 |
| 20 | No secrets rotation mechanism | MEDIUM | `config.py:39` | Add env-based key rotation | 2 |

---

## TOP 20 ARCHITECTURE ISSUES

| # | Issue | Severity | Files | Fix | Hours |
|---|-------|----------|-------|-----|-------|
| 1 | No dependency injection | HIGH | All services | Add FastAPI Depends for services | 16 |
| 2 | GraphService 170-line method | HIGH | `services/graph_service.py:66-234` | Split: extraction, deps, storage, fallback | 4 |
| 3 | No migration system (Alembic unused) | HIGH | None | Initialize + first migration | 4 |
| 4 | Settings class not environment-tiered | MEDIUM | `config.py:5-47` | Add dev/staging/prod profiles | 4 |
| 5 | Sync Qdrant client in async endpoints | MEDIUM | `services/vector_service.py:12` | Switch to async client | 4 |
| 6 | No error taxonomy | MEDIUM | All routers | Add structured error responses | 8 |
| 7 | 9 dead tables in schema | MEDIUM | `models.py:260-354` | Remove or implement (ExamPaper, Goal, etc.) | 4 |
| 8 | No caching layer | HIGH | None | Add Redis cache for embeddings, search | 8 |
| 9 | Backend URLs hardcoded in frontend | MEDIUM | All .tsx | Add env config | 2 |
| 10 | No background task persistence | HIGH | `routers/resources.py:55` | Replace with Celery | 16 |
| 11 | No request ID or tracing | MEDIUM | All | Add middleware for request-id | 2 |
| 12 | No structured logging | MEDIUM | All | Switch to JSON logging | 4 |
| 13 | No metrics or monitoring | HIGH | None | Add Prometheus metrics | 8 |
| 14 | File storage on local disk (no S3) | MEDIUM | `config.py:44` | Add S3 backend | 8 |
| 15 | No health check for embedding model | LOW | `main.py:119-129` | Add nomic-embed-text check | 1 |
| 16 | No integration tests for critical path | HIGH | `tests/` | Add test: upload → parse → embed → search | 8 |
| 17 | No API versioning | MEDIUM | All | Prefix with /v1, maintain compat | 4 |
| 18 | No rate limiting on embedding API | MEDIUM | `services/vector_service.py:29-69` | Add embedding request throttling | 2 |
| 19 | Qdrant collection config not tunable | LOW | `services/vector_service.py:23-26` | Expose HNSW, quantization params | 2 |
| 20 | No feature flags | LOW | None | Add feature flag framework | 4 |

---

## PRIORITY ORDER (Strict ROI)

### Week 1: Fix the Crashes (40h)
1. Fix FK violation on event logging (1h)
2. Fix MemoryDashboard studentId crash (1h)
3. Fix model default (config.py) (0.5h)
4. Fix .env placement (0.5h)
5. Seed default student record (1h)
6. Wire up concept_id in Qdrant payload (2h)
7. Fix LiteLLM in insight generator (1h)
8. Fix Benchmark deadbeef UUID (0.5h)
9. Add POST /api/students (2h)
10. Add JWT authentication (16h)
11. CORS fix (1h)
12. Fix APP_SECRET_KEY default (1h)
13. Add rate limiting (2h)
14. Add request size limits (1h)
15. Add nginx/TLS reverse proxy (8h)

### Week 2-3: Make Multi-Student Work (40h)
16. Tie student_id to JWT (8h)
17. Tenant isolation for all endpoints (8h)
18. Add ownershop checks on memory routes (4h)
19. Add POST /api/students with auth (4h)
20. Add student onboarding flow (8h)
21. Add backups (pg_dump automation) (4h)
22. Add migration system (Alembic) (4h)

### Week 4: Performance (40h)
23. Fix sync Qdrant → async (4h)
24. Add embedding LRU cache (2h)
25. Add LLM request semaphore (4h)
26. Add RAG request queue (4h)
27. Lower num_predict for faster LLM (1h)
28. Increase Postgres pool (1h)
29. Add Qdrant HNSW index config (2h)
30. Add pagination to GET /api/resources (2h)
31. Add upload size limit (1h)
32. Replace BackgroundTasks with queue (16h)

### Week 5: Graph & Memory Fix (40h)
33. Fix dependency detection prompt (8h)
34. Fix graph context to use correct subject (4h)
35. Add graph debug logging (2h)
36. Split GraphService large method (4h)
37. Add POST /api/memory/generate-insights with webhook (4h)
38. Wire up memory dashboard to real data (4h)
39. Add SSE caching (4h)
40. Add structured logging + request IDs (4h)
41. Add Prometheus metrics endpoint (4h)

### Week 6: Deployment & Monitoring (40h)
42. Add structured JSON logging (4h)
43. Add request-id middleware (2h)
44. Add health check for embedding model (1h)
45. Add integration test: upload → parse → embed → search (8h)
46. Add CI/CD pipeline (8h)
47. Add API versioning (4h)
48. Add error taxonomy (8h)
49. Document full local setup (4h)

---

## Summary: Hours to Production
- **Week 1** (40h): Authentication + crash fixes → usable by 1 student
- **Week 2-3** (40h): Multi-tenant → usable by 10 students
- **Week 4** (40h): Performance → usable by 100 students
- **Week 5** (40h): Graph & Memory → feature-complete
- **Week 6** (40h): Deployment → production monitoring

**Total: ~200 hours** for a production-ready system serving 100 students.
