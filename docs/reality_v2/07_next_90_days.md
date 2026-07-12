# 07 — Next 90 Days

## Priority 1: Fix The Crashes (Week 1)

| Issue | Fix | Effort |
|-------|-----|--------|
| `MemoryDashboard.tsx:82` studentId undefined | Add `studentId` prop or hardcode placeholder | 5 min |
| `BenchmarkGraph.tsx:14` deadbeef UUID | Accept `subjectId` prop | 10 min |
| `event_logger.py:18` resolve_concept_id None | Wire up concept_id from Qdrant payload | 30 min |
| LiteLLM in insight generator | Switch to raw Ollama generate (like search_service) | 15 min |

## Priority 2: Make It Work Without Docker (Week 2)

- Redis: Switch to fakeredis or in-memory cache for non-Docker environments
- Postgres: Already works natively — document the setup
- Qdrant: Already runs natively — document the setup
- Ollama: Already runs natively — document the setup
- Remove "Ensure Docker is running" error message from job_manager.py:45
- Create a `start_local.ps1` that launches all 4 processes

## Priority 3: Basic Auth (Week 2-3)

- Add API key middleware or basic JWT
- Tie every `student_id` parameter to the authenticated user
- Remove hardcoded placeholders from frontend
- Fix CORS config

## Priority 4: Make Memory Actually Work (Week 3-4)

- Connect `event_logger.resolve_concept_id()` to Qdrant payload (concept_id field is already there)
- Wire up `MemoryDashboard` with actual student context from auth
- Test the full loop: upload → RAG → concept extraction → memory insight → review queue
- Add basic caching for embeddings (LRU cache in vector_service)

## Priority 5: Single Integration Test (Week 4)

- One end-to-end test that:
  1. Creates a student + subject
  2. Uploads a known PDF
  3. Waits for processing
  4. Runs a search query
  5. Generates a graph
  6. Logs an event
  7. Checks review queue
- This catches regressions on the critical path.

## Priority 6: Graph Quality (Week 5-6)

- Generate graph for a real subject (OSTEP textbook)
- Verify concept extraction quality
- Verify dependency accuracy
- Add confidence threshold filtering (hide edges below 0.7)
- Add concept count limit (max 50 nodes per subject for usability)

## Priority 7: Exam Intelligence Schema Wiring (Week 7-8)

The tables exist (`ExamPaper`, `Question`, `QuestionConcept`, `ExamTopicFrequency`):
- Add `POST /api/exams/upload` (reuse parsing + chunking)
- Add `POST /api/exams/analyze` (LLM extracts questions + concept mapping)
- Add `GET /api/exams/topics/frequency` (which concepts appear most in past papers)

This is the highest-value feature. Without it, the schema is dead weight.

## Priority 8: Refusal Pattern Rewrite (Week 8)

Replace the fragile 9-pattern strip with a structured approach:
- Use LLM prompt to request "SUPPORTED" or "NOT_SUPPORTED" classification
- If NOT_SUPPORTED, return the answer as-is (don't strip)
- Log classification for quality monitoring

## Priority 9: Migration System (Week 9)

- Set up Alembic with initial migration
- Add migration for any schema changes (e.g., index on resource_chunks.resource_id + chunk_index)

## Priority 10: Performance (Week 10-12)

- Add Qdrant HNSW index config for faster search
- Convert vector_service to async Qdrant client
- Add embedding cache (dict: question_text → vector)
- Add DB connection pooling tuning
- Add request timeout middleware

## Not Worth Doing

- **Docker:** Hours already sunk. The native binary approach works. Only revisit if multi-machine deployment is needed.
- **Agent systems:** Zero code exists, months of work, unclear value for the target use case (student study tool).
- **Multi-user:** Add auth but don't build org/team features until there's more than one user.
- **OCR:** Large effort for limited gain. If image-only PDFs are needed, consider integrating Tesseract or DocTR.
- **Mobile/Web:** Not until the core UX and exam features are solid.

## The 90-Day Verdict

If the team focuses on **Priority 1-4 (fix crashes + basic auth + wire up memory)** and **Priority 7 (exam intelligence)**, AURA becomes a genuinely useful study tool with a unique feature (concept graph + spaced repetition + exam frequency analysis) that no competitor offers in one package.

If all 90 days are spent on agents, OCR, or infrastructure, the product will remain an impressive prototype that nobody can actually use.
