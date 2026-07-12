# 03 — Broken Systems

## CRITICAL: MemoryDashboard studentId undefined

**File:** `apps/desktop/src/components/MemoryDashboard.tsx:82`
**Code:** `const res = await fetch(`http://localhost:8000/api/memory/review-queue?student_id=${studentId}`);`

The variable `studentId` is never defined in the component. Line 72 declares `MemoryDashboard: React.FC` with no props. Lines 80-101 use `studentId` in three fetch calls. This will throw a ReferenceError crash on any React render of the Memory tab.

**Also affected:** Lines 88, 96 (fetchInsights, fetchVelocity)
**Also affected:** Line 119 (history search sends `subject_id: studentId` which is wrong — should be subject_id)

## CRITICAL: No Authentication / No Tenant Isolation

**File:** `main.py:67` — `allow_origins=["*"]`
**File:** `routers/memory.py:29` — review-queue accepts arbitrary student_id
**File:** `routers/graph.py:20` — no auth on graph endpoints
**File:** `routers/resources.py:17` — no auth on upload

Anyone who can reach port 8000 can read, upload, and delete any student's data. The hardcoded `student_id` placeholders in Graph (ConceptGraph.tsx:67: `'00000000-0000-0000-0000-000000000000'`) and Benchmark (BenchmarkGraph.tsx:14: `'deadbeef-0000-0000-0000-000000000001'`) show this is entirely open.

## CRITICAL: No Multi-Student Support in Memory Routes

**File:** `routers/memory.py:29` — review-queue requires `student_id` but no authenticated user session exists
**File:** `routers/memory.py:51` — insights requires `student_id`
**File:** `routers/memory.py:71` — concept history requires `student_id`
**File:** `routers/memory.py:90` — velocity requires `student_id`
**File:** `routers/memory.py:152` — generate-insights requires `student_id`

These work for a single demo student but have no mechanism to tie the current user to their student_id.

## BROKEN: Benchmark Hardcoded Subject ID

**File:** `BenchmarkGraph.tsx:14` — `BENCH_SUBJECT_ID = 'deadbeef-0000-0000-0000-000000000001'`
This UUID will never exist in any real database. The benchmark will always fail on API fetch.

**Also:** `memory_insight_generator.py:116` uses `completion()` via LiteLLM with `model=f"ollama/{settings.LLM_MODEL}"` — but SearchService and GraphService bypass LiteLLM entirely and call Ollama directly. The insight generator will fail if LiteLLM's chat template triggers refusals (which was the exact bug that required the Ollama raw endpoint bypass).

## BROKEN: CORS All Origins

**File:** `main.py:65-71`
```python
allow_origins=["*"]
allow_credentials=True
```
Combining `allow_origins=["*"]` with `allow_credentials=True` is an invalid CORS configuration per the Fetch spec. Browsers will ignore the wildcard when credentials are required. This is either a security bug (if credentials are needed) or unnecessary (if no auth, just use "*" without credentials).

## PARTIAL: Refusal Pattern Stripping

**File:** `search_service.py:136-154` — 9 hardcoded refusal prefix patterns stripped via substring matching. This is fragile: patterns like "based on the provided context" may match legitimate answer beginnings.

## PARTIAL: Context Truncation

**File:** `search_service.py:111-113` — truncates to last 32000 chars on overflow. This means the beginning of the context is lost, not the end. Oldest content (potentially most foundational) is dropped.

## PARTIAL: Qdrant Collection Auto-Creation

**File:** `vector_service.py:16-27` — uses try/except to detect collection existence. If the exception is for any reason other than "collection not found" (e.g., connection refused), it silently creates a new collection instead of propagating the error.

## BROKEN: Redis In Docker

**File:** `docker-compose.yml:32` — Redis defined but Docker Desktop is broken. Redis health check always returns "disconnected". All caching is non-functional.

## BROKEN: Docker Desktop

Entire Docker infrastructure (Postgres, Qdrant, Redis, Ollama, Adminer) defined in docker-compose.yml but Docker Desktop engine returns 500 errors. Qdrant is running as native binary, Postgres runs natively, Ollama runs natively. Redis has no fallback.

## PARTIAL: EventLogger.resolve_concept_id

**File:** `event_logger.py:18` — hardcoded to return None:
```python
async def resolve_concept_id(self, question_text: str, subject_id: str) -> Optional[uuid.UUID]:
    logger.warning("memory injection disabled — concept_id not in Qdrant payload until Phase 7")
    return None
```
Memory context injection in search_service.py will always return `memory_injected: false` because this resolver never returns a concept_id.
