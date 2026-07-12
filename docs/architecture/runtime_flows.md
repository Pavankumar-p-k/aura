# AURA OS — Runtime Flows

## Flow 1: Upload PDF → Parse → Chunk → Embed → Store

```
User
  │
  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ POST /api/resources/upload?subject_id=X  (routers/resources.py:upload)      │
│  1. Read entire file into memory (no size limit)                            │
│  2. FileService.save_upload(content, filename)                              │
│     ├─ SHA-256 hash of content                                              │
│     ├─ os.path.splitext for extension (user-controlled)                     │
│     └─ Write to {UPLOAD_DIR}/{hash}{ext}                                    │
│  3. Check SHA-256 for duplicates                                            │
│  4. Create Resource record (status=UPLOADED)                                │
│  5. BackgroundTask: JobManager.process_resource(resource_id)                │
│     ├─ Update job: PARSING → parse PDF via ParsingService                   │
│     │   ├─ Docling extract_text_with_docling(path) — structured + tables    │
│     │   └─ Fallback: PyMuPDF extract_text_fallback(path) — plain text       │
│     ├─ Update job: CHUNKING → split text into ~512-token sliding windows    │
│     │   └─ Create ResourceChunk records in Postgres                         │
│     ├─ Update job: EMBEDDING → VectorService.get_embeddings(chunks)         │
│     │   └─ HTTP POST {OLLAMA}/api/embed (model=nomic-embed-text)           │
│     │       └─ Fallback: sequential /api/embeddings if batch endpoint fails │
│     ├─ Update job: STORING → VectorService.upsert_chunks(points)            │
│     │   └─ Qdrant PUT /collections/aura_resources/points                   │
│     └─ Auto-trigger graph generation (non-blocking)                         │
│  6. SSE stream: GET /api/resources/{id}/progress (polls every 1s)          │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Status**: IMPLEMENTED | **Security**: No file type validation, no size limit, no antivirus

---

## Flow 2: Academic Search (RAG)

```
User
  │
  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ POST /api/search/query  (routers/search.py:academic_search)                 │
│  Body: { subject_id, question }                                             │
│                                                                             │
│  SearchService.query(question, subject_id)                                  │
│  1. VectorService.get_embeddings([question])                                │
│     └─ HTTP POST {OLLAMA}/api/embed  →  768-dim vector                     │
│  2. VectorService.search_chunks(vector, subject_id)                         │
│     └─ Qdrant query_points(collection, filter by subject_id, limit=5)      │
│  3. IF no results → return "No relevant information"                       │
│  4. Build context_text from chunk payloads (text field)                     │
│     ├─ Up to 32,000 chars, truncated with note if exceeded                 │
│  5. Memory injection: _inject_memory_context()                             │
│     └─ ALWAYS returns None (stub — disabled until Phase 7)                  │
│  6. Build prompt: "{context_text}\n\nQ: {question}\nA: Based on the text," │
│     └─ HTTP POST {OLLAMA}/api/generate (model=LLM_MODEL, format=json)      │
│  7. Strip refusal prefixes from answer                                      │
│  8. Return { answer, sources, memory_injected }                            │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Status**: IMPLEMENTED | **Security**: Question injected raw into prompt → prompt injection vector

---

## Flow 3: Concept Graph

```
User
  │
  ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ POST /api/graph/generate?subject_id=X  (routers/graph.py:generate_graph)    │
│                                                                             │
│  GraphService.generate_graph(subject_id, resource_id=None)                  │
│  1. Query ResourceChunks (up to 50, smart-sampled if >50)                  │
│  2. Concatenate chunk.text -> context_text                                 │
│  3. _extract_concepts(context_text, domain)                                 │
│     └─ LLM prompt: "Extract individual concepts..." → JSON { concepts[] }  │
│     └─ 3 retries with 1.5s backoff, Pydantic validated                      │
│     └─ Context truncated to first 8,000 chars                              │
│  4. Create GraphVersion record + Concept records                           │
│     └─ BUG: Duplicate concepts within same call (no in-memory dedup)       │
│  5. _detect_dependencies(db_concepts, context_text)                         │
│     └─ Batches of 6 concepts → LLM prompt per batch                        │
│     └─ Context truncated to first 4,000 chars                              │
│     └─ 0.5s sleep between batches                                          │
│  6. Create ConceptDependency records                                       │
│  7. Supplement unlinked concepts with co-occurrence fallback:               │
│     ├─ Tier 1: Co-occurrence in adjacent chunks (conf=0.5)                 │
│     ├─ Tier 2: Link to first LLM-detected concept (conf=0.3)               │
│     └─ Tier 3: Orphan (no link)                                            │
│  8. Fill empty descriptions via _fill_description()                         │
│     └─ Phase 1: Search local chunks → first 50 words                       │
│     └─ Phase 2: New DB query with ilike                                    │
│     └─ Phase 3: Hardcoded fallback string                                  │
│  9. Commit all → return version                                            │
│     └─ BUG: Concepts committed mid-pipeline (no rollback on later failure) │
└─────────────────────────────────────────────────────────────────────────────┘
```

**Status**: IMPLEMENTED | **Bugs**: Duplicate concepts, mid-pipeline commit, no rollback

---

## Flow 4: Memory Engine (SM-2 Spaced Repetition)

```
User → POST /api/memory/event  (routers/memory.py:log_event)
  │
  ├─ EventLogger.log(event)  →  INSERT INTO learning_events (append-only)
  │
  ├─ MasteryComputer.update(student_id, concept_id, score, is_review)
  │     ├─ SM-2 EF update:  EF' = EF + [0.1 - (5-q)*(0.08 + (5-q)*0.02)]
  │     ├─ Interval:  if 1st review→1d, 2nd→6d, 3rd+→round(interval * EF)
  │     ├─ Failure:   interval=1d (EF unchanged)
  │     ├─ Mastery:   60% success-ratio + 40% recency (decays over 30 days)
  │     └─ Forgetting risk: 0 until due, then elapsed_past_due / interval
  │
  └─ ConfusionDetector.detect(student_id, concept_id)
        ├─ Pattern 1: ≥3 quiz_failed events in 7 days → flag
        ├─ Pattern 2: ≥5 questions AND 0 passes (no time window) → flag
        └─ BUG: Pattern 2 logs wrong failure count (reuses Pattern 1 variable)

User → GET /api/memory/review-queue?student_id=X
  └─ SELECT * FROM mastery_records WHERE overdue ORDER BY next_review_at LIMIT 20
     └─ N+1: 20 extra queries for concept names

Nightly (02:00): APScheduler → MemoryInsightGenerator.generate_for_student()
  └─ Creates MemoryInsight records for overdue reviews + confusion flags
     └─ Calls LLM for professor-like message text
```

**Status**: IMPLEMENTED | **Bugs**: Wrong failure count in Pattern 2, N+1 queries, 50ms timeout too tight

---

## Flow 5: Memory Dashboard (Frontend)

```
MemoryDashboard.tsx
  ├─ Mount → fetchReviewQueue()      GET /api/memory/review-queue
  ├─ Mount → fetchInsights()         GET /api/memory/insights
  ├─ Mount → fetchVelocity()         GET /api/memory/velocity
  │
  ├─ Review Queue: List of overdue concepts with mastery rings
  ├─ Confusion Alerts: Flagged concepts (no un-flag mechanism)
  ├─ Learning Velocity: Bar chart of weekly reviews (12 weeks)
  ├─ History Search: GET /api/memory/concept/{id}
  └─ Insight Feed: Cards with professor-like messages
```

**Status**: IMPLEMENTED | **BUG CRITICAL**: `studentId` variable is undefined (never declared) — will crash on load.

---

## Flow 6: Frontend App Shell

```
App.tsx
  ├─ Mount → fetchHealth()           GET /health (every 5s)
  ├─ Mount → fetchSubjects()         GET /api/subjects
  ├─ Subject Dropdown → sets selectedSubject state
  └─ Tabs:
       ├─ Resources  → ResourceUpload(subjectId)
       ├─ Search     → AcademicSearch(subjectId)
       ├─ Graph      → ConceptGraph(subjectId)
       ├─ Memory     → MemoryDashboard (BROKEN: studentId undefined)
       ├─ Benchmark  → BenchmarkGraph
       └─ Settings   → Health status display
```
