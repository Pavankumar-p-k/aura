# AURA OS — PRODUCTIZATION PLAN

**Goal:** Turn AURA into a tool that 100 students can use daily.
**Method:** No new features. Reliability, security, scalability only.
**Total estimate:** ~200 hours over 6 phases.

---

## PHASE A: Critical Bug Fixes (40h — Week 1)

**Goal:** Stop crashes, make the app usable by 1 person.

### A1: Fix Memory Event FK Violation (1h)
**Problem:** `POST /api/memory/event` crashes with `ForeignKeyViolation` because hardcoded `student_id` doesn't exist in DB.
**Fix:** Add a seed student on first startup or allow `nullable` student_id for anonymous events.
**Risk:** Low. FKs exist for data integrity but blocking events is worse than allowing anonymous ones.
**Test:** `POST /api/memory/event` with student_id=null returns 200.

### A2: Fix MemoryDashboard studentId Crash (1h)
**Problem:** `MemoryDashboard.tsx:80-101` uses undefined `studentId` variable.
**Fix:** Add `studentId` prop to component, pass from auth context in App.tsx.
**Risk:** None. Pure frontend fix.
**Test:** Memory tab renders without ReferenceError.

### A3: Fix LLM Model Default (0.5h)
**Problem:** `config.py` defaults to `qwen2.5:3b` which doesn't exist on this Ollama instance.
**Fix:** Already applied — `LLM_MODEL: str = "qwen2.5:7b"`.
**Risk:** None.
**Test:** `POST /api/search/query` returns real answers, not "Ollama error".

### A4: Add Seed Student (1h)
**Problem:** No default student exists for demo/testing.
**Fix:** Add migration or startup script that creates a default student if none exists.
**Risk:** Low. Single row insert.
**Test:** `GET /api/memory/review-queue?student_id=<default-id>` can return data.

### A5: Wire Up Memory Context Injection (2h)
**Problem:** `event_logger.py:18` hardcoded to return None.
**Fix:** Search Qdrant for matching concept by embedding the question, return concept_id from payload.
**Risk:** Medium. Requires testing to ensure resolved concept is correct.
**Test:** `search_service._inject_memory_context("virtual memory", sid)` returns a concept_id.

### A6: Fix LiteLLM in Insight Generator (1h)
**Problem:** `memory_insight_generator.py:116` uses `completion(model="ollama/...")` via LiteLLM, which triggers the same refusal bug that required the raw Ollama endpoint bypass in search_service.
**Fix:** Replace with direct `httpx.post` to Ollama `/api/generate`.
**Risk:** Low. Pattern already proven in search_service.py.
**Test:** `MemoryInsightGenerator._generate_surface_text()` returns text without refusal.

### A7: Fix Benchmark Hardcoded UUID (0.5h)
**Problem:** `BenchmarkGraph.tsx:14` uses deadbeef UUID that doesn't exist.
**Fix:** Accept `subjectId` prop, default to first real subject.
**Risk:** None.
**Test:** Benchmark runs without "failed to fetch".

### A8: Add POST /api/students (2h)
**Problem:** No way to create students via API.
**Fix:** Minimal endpoint: `POST /api/students` with name, email, degree, semester.
**Risk:** Low. Standard CRUD.
**Test:** `POST /api/students {...}` returns 201 with new student ID.

### A9: Add JWT Authentication (16h)
**Problem:** Zero auth. Any client can access any data.
**Fix:** Add `python-jose` for JWT, add login endpoint, add auth middleware to all routes.
**Risk:** High. Touches every route. Must preserve existing test assumptions.
**Test:** Without token → 401. With valid token → 200. With wrong token → 401.

### A10: Fix CORS Configuration (1h)
**Problem:** `allow_origins=["*"]` with `allow_credentials=True` is invalid per spec.
**Fix:** Set explicit origins (e.g., `["http://localhost:5173"]` for dev).
**Risk:** Low.
**Test:** Frontend can still make requests from Electron.

### A11: APP_SECRET_KEY Validation (1h)
**Problem:** Default key `"development-secret-key-change-in-production"` in source.
**Fix:** Add startup check: if key is default and DEBUG=False, raise error.
**Risk:** None.
**Test:** Production mode without env var → app refuses to start.

### A12: Rate Limiting (2h)
**Problem:** No rate limiting makes abuse trivial.
**Fix:** Add `slowapi` middleware, configure limits per endpoint group.
**Risk:** Low.
**Test:** 100 requests in 1s → 429 on 101st.

### A13: Input Size Limits (1h)
**Problem:** No max file size, no max request body.
**Fix:** Add `max_size` to `UploadFile`, add request body size middleware.
**Risk:** Low.
**Test:** Upload 2GB file → 413.

### A14: TLS Termination Setup (8h)
**Problem:** No HTTPS.
**Fix:** Set up nginx/caddy reverse proxy with self-signed cert for local, Let's Encrypt for production.
**Risk:** Low. Standard practice.
**Test:** `https://localhost` serves API.

---

## PHASE B: Security (40h — Week 2)

**Goal:** Protect student data and prevent abuse.

### B1: Tenant Isolation (8h)
**Change:** Every endpoint that accepts `student_id` must validate it matches the authenticated user.
**Files:** `routers/memory.py`, `routers/graph.py`, `routers/resources.py`
**Test:** User A cannot access User B's memory data.

### B2: Ownership Checks (4h)
**Change:** Add row-level ownership: resources, concepts, and events belong to a student. SELECT/UPDATE/DELETE scoped to owner.
**Files:** All routers.
**Test:** DELETE resource belonging to another user → 403.

### B3: Session Management (8h)
**Change:** Add Redis-backed sessions. JWT access tokens (15min) + refresh tokens (7d).
**Files:** New `routers/auth.py`
**Test:** Token refresh returns new valid token.

### B4: Security Headers (1h)
**Change:** Add `SecurityMiddleware` with HSTS, CSP, X-Frame-Options, X-Content-Type-Options.
**Files:** `main.py`
**Test:** Response headers include security headers.

### B5: Error Message Sanitization (2h)
**Change:** Replace "Qdrant is unreachable. Please ensure Docker is running" with generic "Service unavailable. Try again later."
**Files:** `services/job_manager.py:45`, all error handlers.
**Test:** Error responses never contain internal paths or Docker instructions.

### B6: Backup Automation (4h)
**Change:** Daily pg_dump to configurable path. 7-day rotation. Notification on failure.
**Files:** New script `scripts/backup.py`
**Test:** Backup file exists with correct data.

### B7: Secrets Management (2h)
**Change:** Fail if any required env vars are missing. Validate key format.
**Files:** `config.py`
**Test:** Missing DATABASE_URL → startup failure with clear message.

### B8: File Upload Security (2h)
**Change:** Validate file content signature, not just Content-Type header. Block executable extensions.
**Files:** `services/file_service.py`
**Test:** `.exe` renamed as `.pdf` → rejected.

---

## PHASE C: Multi-User (40h — Week 3)

**Goal:** 10 students can use AURA simultaneously without interference.

### C1: Student Onboarding (8h)
**Endpoint:** `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/refresh`
**Frontend:** Login/signup screen, token storage.
**Test:** Full flow: register → login → use API → refresh → logout.

### C2: Subject-Student Binding (8h)
**Change:** Subjects belong to a student. Listing shows only own subjects.
**Files:** `routers/subjects.py`, `models.py:46`
**Test:** Student A creates subject → Student B cannot see it.

### C3: Resource-Subject Ownership (8h)
**Change:** Resources inherit subject's ownership. Resource list filtered by owned subjects.
**Files:** `routers/resources.py`
**Test:** Student A uploads PDF → Student B cannot list or access it.

### C4: Memory Scoping (8h)
**Change:** All memory endpoints filter by authenticated student_id.
**Files:** `routers/memory.py`, `services/mastery_computer.py`, `services/confusion_detector.py`
**Test:** Student A's review queue is empty for Student B's endpoint.

### C5: Graph Scoping (4h)
**Change:** Graph versions, concepts, and dependencies scoped to student's subjects.
**Files:** `routers/graph.py`, `services/graph_service.py`
**Test:** Student A's graph not visible to Student B.

### C6: Seed Data Removal (4h)
**Change:** Remove test subjects, hardcoded UUIDs, seed data that is shared across all students.
**Files:** `tests/`, migration scripts
**Test:** Fresh install has zero shared data.

---

## PHASE D: Performance (40h — Week 4)

**Goal:** 100 students can use AURA concurrently with <10s RAG latency.

### D1: Async Qdrant Client (4h)
**Change:** Replace synchronous `qdrant_client.QdrantClient` with async version.
**Files:** `services/vector_service.py`
**Risk:** Medium. Qdrant async client API differs from sync.
**Test:** 100 concurrent RAG queries complete without event loop blocking.

### D2: Embedding Cache (2h)
**Change:** Add LRU cache (dict with maxsize=1000) for embedding results.
**Files:** `services/vector_service.py`
**Test:** Same question asked twice → second call hits cache (0ms).

### D3: LLM Request Semaphore (4h)
**Change:** Limit concurrent Ollama requests to 1 (qwen2.5:7b fits in single GPU). Queue additional requests.
**Files:** New `services/llm_queue.py`
**Test:** 10 concurrent RAG requests → 1 runs, 9 wait, no crash.

### D4: RAG Num Predict Reduction (1h)
**Change:** Reduce `num_predict` from 1024 to 512 for faster generation.
**Files:** `services/search_service.py:63`
**Test:** Answers still complete, latency drops from 22s to ~12s.

### D5: Postgres Pool Increase (1h)
**Change:** Increase `pool_size=25`, `max_overflow=50`.
**Files:** `database.py:13-14`
**Test:** 50 concurrent DB operations succeed.

### D6: Qdrant HNSW Index (2h)
**Change:** Add HNSW config to collection creation: `m=16`, `ef_construct=100`.
**Files:** `services/vector_service.py:20-27`
**Test:** Qdrant search time drops below 500ms.

### D7: Pagination (2h)
**Change:** Add `limit` and `offset` parameters to `GET /api/resources`.
**Files:** `routers/resources.py:59-61`
**Test:** `GET /api/resources?limit=10&offset=0` returns 10 items.

### D8: Upload Size Limit (1h)
**Change:** Set max upload to 100MB (configurable). Reject larger files early.
**Files:** `routers/resources.py`, `config.py`
**Test:** Upload 200MB file → 413.

### D9: Background Task Queue (16h)
**Change:** Replace FastAPI `BackgroundTasks` with ARQ (Redis-based async job queue) or Celery.
**Files:** `routers/resources.py:55`, `routers/memory.py:147`
**Risk:** High. Changes async architecture, requires Redis.
**Test:** Server restart during job → job resumes after restart.

### D10: SSE Optimization (4h)
**Change:** Cache last-known job status in memory. Only query DB on status change.
**Files:** `routers/resources.py:75-90`
**Test:** 100 SSE clients → DB queries drop from 100/s to ~5/s.

---

## PHASE E: Deployment (40h — Week 5-6)

**Goal:** AURA runs in production with monitoring and recovery.

### E1: Structured Logging (4h)
**Change:** Switch to JSON logging with `python-json-logger`. Include request_id, duration, status.
**Files:** `config.py`, `main.py`
**Test:** Log lines parse as JSON.

### E2: Request ID Middleware (2h)
**Change:** Add middleware that generates `X-Request-ID` for every request, included in logs and responses.
**Files:** `main.py`
**Test:** Every response includes X-Request-ID header.

### E3: Prometheus Metrics (8h)
**Change:** Add `prometheus-fastapi-instrumentator`. Track: request count, latency p50/p95/p99, error rate, LLM generation time, Qdrant search time.
**Files:** `main.py`
**Test:** `GET /metrics` returns Prometheus-formatted output.

### E4: Integration Test Suite (8h)
**Path:** Upload PDF → wait for READY → search → verify answer has sources → log event → check review queue.
**Files:** `tests/test_integration.py`
**Test:** Single script passes on every deployment.

### E5: CI/CD Pipeline (8h)
**Setup:** GitHub Actions workflow: lint → test → build Docker images → push to registry → deploy.
**Files:** `.github/workflows/ci.yml`
**Test:** PR triggers workflow, all checks pass.

### E6: API Versioning (4h)
**Change:** Prefix all routes with `/v1/`. Maintain backward compatibility during transitions.
**Files:** All routers
**Test:** `/v1/health` returns same as `/health`.

### E7: Startup Health Verification (2h)
**Change:** Add startup probe: verify Postgres tables exist, Qdrant collection exists, Ollama model is available. Fail fast if not.
**Files:** `main.py:lifespan`
**Test:** Missing collection → app fails to start with clear message.

### E8: Documentation (4h)
**Content:** README with setup instructions, API reference, architecture diagram, troubleshooting guide.
**Files:** `README.md`, `docs/`
**Test:** New developer can set up AURA in 15 minutes.

---

## RISK REGISTER

| Risk | Probability | Impact | Mitigation |
|------|-----------|--------|------------|
| Auth implementation breaks existing endpoints | High | High | Add comprehensive test suite before touching auth |
| Redis dependency for job queue (Docker broken) | High | High | Use filesystem-based queue for non-Docker envs |
| Async Qdrant client has different API | Medium | Medium | Wrap in adapter, test with integration tests |
| LLM model change (qwen2.5:7b unavailable) | Low | High | Document model download steps, add model check on startup |
| Postgres migration breaks existing data | Low | Medium | Test migrations against copy of production DB |
| Ollama OOM under concurrent load | Medium | High | Semaphore limits concurrent requests to 1 |
| Qdrant client/server version mismatch | Medium | Medium | Pin versions in requirements.txt |
| Background task queue has learning curve | Low | Medium | Start with ARQ (simpler than Celery), document setup |

---

## DEPENDENCIES GRAPH

```
Phase A (Auth + Bug Fixes)
  └── Phase B (Security)
       └── Phase C (Multi-User)
            └── Phase D (Performance)
                 └── Phase E (Deployment)
```

Phases A-E are sequential. Each phase depends on the previous.

### Internal dependencies:
- A9 (JWT) → B1 (tenant isolation) → C1 (onboarding) → C2-C5 (scoping)
- D9 (job queue) depends on Redis → if Docker remains broken, replace with filesystem queue
- E4 (integration tests) can start after A1-A8 (basic crash fixes)

---

## TESTING STRATEGY

### Each phase must pass before next begins:
- **Phase A gate:** `POST /api/search/query` returns real answer (not error). MemoryDashboard renders without crash.
- **Phase B gate:** Unauthenticated request returns 401. Authenticated request returns 200.
- **Phase C gate:** Student A creates subject. Student B cannot see it.
- **Phase D gate:** `POST /api/search/query` returns in <15s. 10 concurrent requests succeed.
- **Phase E gate:** All integration tests pass. `GET /metrics` returns data.

### Test types:
- **Unit tests** (pytest): mastery_computer, graph_service extraction, search_service refusal strip
- **Integration tests** (pytest + live services): upload → parse → embed → search
- **Load tests** (locust): 100 concurrent users, measure p50/p95 latency
- **Security tests** (OWASP ZAP): scan all endpoints

---

## SUMMARY

| Phase | Focus | Hours | Gate |
|-------|-------|-------|------|
| A | Critical bug fixes + auth | 40 | RAG works, Memory doesn't crash |
| B | Security | 40 | Auth enforced, data isolated |
| C | Multi-user | 40 | 10 students use independently |
| D | Performance | 40 | RAG <15s, 100 concurrent users |
| E | Deployment | 40 | CI/CD, monitoring, docs |

**Total: 200 hours** to turn AURA from a prototype into a production system for 100 students.

**No new features.** Only reliability, security, and scalability.
