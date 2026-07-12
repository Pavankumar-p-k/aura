# 05 — Architecture Gaps

## 1. No Service Layer Abstraction

Each router creates service instances directly:
- `routers/search.py:19 — SearchService()`
- `routers/graph.py:54 — GraphService(db)`
- `routers/memory.py:113 — EventLogger(db)`, `MasteryComputer(db)`, `ConfusionDetector(db)`

No dependency injection. No interface definitions. Every service hard-depends on Session and concrete implementations. Testing requires real DB.

## 2. Memory Session Management is Wrong

**File:** `routers/memory.py:117-146`

The background task creates its own DB session:
```python
def _process():
    db_local = next(get_db())
    try:
        local_logger = EventLogger(db_local)
        ...
    finally:
        db_local.close()
```

This is correct. BUT the outer scope also opens a session via `Depends(get_db)` on line 112 — which is never used in the background task. Two sessions opened per event. Also, `get_db()` returns a generator — calling `next()` manually is fragile (if session creation fails, StopIteration not caught).

## 3. Graph Service Mixes Concerns

**File:** `services/graph_service.py:316`

`generate_graph()` handles:
- Chunk sampling logic
- LLM extraction
- DB writes (concepts, versions, dependencies)
- Fallback structural linking
- Description backfill

This is a 170-line method. Extraction, detection, and storage should be separate. No unit testing possible without mocking all three.

## 4. Config is Not Environment-Tiered

**File:** `config.py:52`

Single Settings class. `DEBUG` boolean. No dev/staging/production tiers. The SECRET_KEY has a default value that is clearly a development placeholder — but in production this would be a security hole if forgotten.

## 5. No Migration System

Tables are created (presumably) via SQLAlchemy ORM but there's no Alembic migration configured despite `alembic>=1.13.1` being in requirements.txt. No migration scripts found. Schema changes require manual DDL.

## 6. No Background Task Queue

FastAPI's `BackgroundTasks` is used for:
- Resource processing (`resources.py:54`)
- Event logging (`memory.py:147`)

These are in-process, non-durable, non-distributable. Server restart = lost jobs. No retry logic. No DLQ.

## 7. Qdrant Collection Architecture

Single collection `aura_resources` for all subjects. Filtering by `subject_id` via Filter/Must. At scale, point deletion (`delete_by_resource_id`) requires full collection scan.

No payload indexing configuration. No HNSW parameters tuned. Vector dimension hardcoded to 768 for nomic-embed-text — changing embedding model requires re-creating the entire collection.

## 8. No Caching Layer

Redis is defined but dead (Docker broken). No in-memory cache, no response cache, no embedding cache. Every RAG query re-embeds the question — even if the same question was asked 5 seconds ago.

## 9. Backend-Frontend Coupling

All API URLs hardcoded to `http://localhost:8000` in frontend code. No environment variables, no proxy configuration.

## 10. No Error Taxonomy

All errors return 500 or 404. No structured error responses, no error codes, no retry hints. The error message for Qdrant being down is a Docker suggestion (`job_manager.py:45`):
> "Qdrant is unreachable. Please ensure Docker is running."

This is a development message leaked to production users.

## 11. No Request Validation Beyond Types

Pydantic validates field types but no business rules:
- No `subject_id` existence check on search (but search_service doesn't validate)
- No `student_id` existence check on memory endpoints
- No file type validation beyond `file.content_type` (which is user-supplied)

## 12. No Async Vector Operations

`vector_service.py` uses synchronous Qdrant client:
- `search_chunks()` is synchronous but called from async endpoints
- `get_embeddings()` is the only async method
- `upsert_chunks()` and `delete_by_resource_id()` block the event loop

## 13. Dead Tables in Schema

Tables with zero read/write code:
- `ExamPaper` (models.py:260)
- `Question` (models.py:273)
- `QuestionConcept` (models.py:285)
- `ExamTopicFrequency` (models.py:294)
- `Goal` (models.py:305)
- `GoalConceptGap` (models.py:317)
- `AIModelRun` (models.py:341) — mandatory AI audit trail that nobody writes to
- `StudentPreference` (models.py:29) — no API to read/write preferences
- `Professor` (models.py:57) and `ProfessorSubject` (models.py:65) — no API

These are 9 empty tables with the schema but no service code. They represent unimplemented features, not real capabilities.
