# AURA OS — MEMORY TRACE

## Full Flow: User Action → UI Display

---

### STEP 1: User asks question in Academic Search

**File:** `routers/search.py:18-21`
**Function:** `academic_search()`
**Code:**
```python
@router.post("/query")
async def academic_search(query: SearchQuery):
    search_service = SearchService()
    result = await search_service.query(query.question, str(query.subject_id))
    return result
```

**Frontend:** `AcademicSearch.tsx:25-43` — `handleSearch()` sends POST to `/api/search/query`

**Result:** PASS — Returns answer with sources. No memory injection (blocker).

---

### STEP 2: SearchService tries memory injection

**File:** `services/search_service.py:20-49`
**Function:** `_inject_memory_context()`

```python
async def _inject_memory_context(self, question, subject_id):
    async def _lookup():
        from models import MemoryInsight
        logger = EventLogger(next(get_db()))
        concept_id = await logger.resolve_concept_id(question, subject_id)
        if not concept_id:
            return None
        ...
    return await asyncio.wait_for(_lookup(), timeout=0.05)
```

**Table accessed:** `memory_insights`
**Current result:** Always returns `None` because `resolve_concept_id()` returns None (blocker 2).
**Timing:** 50ms timeout — hardcoded, always times out conceptually.

---

### STEP 3: EventLogger.resolve_concept_id

**File:** `services/event_logger.py:18-20`
**Function:** `resolve_concept_id()`

```python
async def resolve_concept_id(self, question_text, subject_id):
    logger.warning("memory injection disabled")
    return None
```

**Table accessed:** None (hardcoded return)
**Current result:** Always None — dead code (blocker 2).

**Intended design:** Search Qdrant for the question, find the matching chunk, read `concept_id` from payload. But `concept_id` in Qdrant payload is empty string `""` on all 9 existing points.

---

### STEP 4: User triggers learning event

**File:** `routers/memory.py:111-148`
**Function:** `log_event()`

```python
@router.post("/event")
async def log_event(event: EventCreate, background_tasks, db):
    # background task runs _process()
    def _process():
        db_local = next(get_db())
        local_logger = EventLogger(db_local)
        local_mastery = MasteryComputer(db_local)
        local_detector = ConfusionDetector(db_local)
        
        ev = local_logger.log(student_id=event.student_id, ...)
        
        if event.concept_id:
            local_mastery.update(student_id, concept_id, event_type, score)
            local_detector.detect(student_id, concept_id)
```

**Current result:** FAIL — ForeignKeyViolation. Student ID `00000000-...` not in `students` table (blocker 1).

---

### STEP 5: EventLogger.log writes to DB

**File:** `services/event_logger.py:22-44`
**Function:** `log()`

```python
def log(self, student_id, event_type, concept_id, ...):
    event = LearningEvent(
        id=uuid.uuid4(),
        student_id=student_id,       # FK to students.id
        subject_id=subject_id,
        concept_id=concept_id,       # FK to concepts.id
        event_type=event_type,
        metadata_=metadata or {},
        occurred_at=datetime.now(timezone.utc),
    )
    self.db.add(event)
    self.db.commit()
```

**Table:** `learning_events`
**Columns:** id (PK), student_id (FK), subject_id (FK), concept_id (FK), event_type, score, duration_seconds, metadata_, occurred_at, timestamp

**Issue:** `student_id` FK constraint `learning_events_student_id_fkey` requires matching row in `students` table.

---

### STEP 6: MasteryComputer.update runs SM-2

**File:** `services/mastery_computer.py:19-64`
**Function:** `update()`

```python
def update(self, student_id, concept_id, event_type, score):
    record = db.query(MasteryRecord).filter(
        MasteryRecord.student_id == student_id,
        MasteryRecord.concept_id == concept_id,
    ).first()
    
    if not record:
        record = MasteryRecord(
            id=uuid.uuid4(),
            student_id=student_id,
            concept_id=concept_id,
            score=0.0,
            easiness_factor=2.5,
            interval_days=1,
        )
        self.db.add(record)
    
    # Apply SM-2 based on event type
    if is_failure: _apply_sm2_failure(record)
    elif is_review and score is not None: _apply_sm2(record, score)
    
    record.score = self._compute_mastery_score(record)
    record.forgetting_risk = self._compute_forgetting_risk(record)
    self.db.commit()
    return record
```

**Table:** `mastery_records`
**SM-2 Algorithm:**
- Quality score 0-1 mapped to 0-5
- EF update: `EF + (0.1 - (5-q) * (0.08 + (5-q) * 0.02))`
- Interval: 1d → 6d → `interval * EF` (if q >= 3.0)
- Failure: reset to 1d
- Mastery score: `ratio * 0.6 + recency * 0.4`
- Forgetting risk: `min(1.0, elapsed / interval_days)`

**Current result:** Never reached (blocked at Step 4).

---

### STEP 7: ConfusionDetector.detect checks for patterns

**File:** `services/confusion_detector.py:22-59`
**Function:** `detect()`

```python
def detect(self, student_id, concept_id):
    # Check 1: 3+ quiz_failed in 7 days
    recent_failures = db.query(LearningEvent).filter(
        event_type == "quiz_failed", 
        occurred_at >= window_start
    ).count()
    
    if recent_failures >= 3:
        return self._upsert_pattern(...)
    
    # Check 2: 5+ question_asked without quiz_passed
    asked_count = db.query(...event_type == "question_asked").count()
    passed_count = db.query(...event_type == "quiz_passed").count()
    if asked_count >= 5 and passed_count == 0:
        return self._upsert_pattern(...)
```

**Table:** `confusion_patterns`
**Current result:** Only reachable if event logging works first.

---

### STEP 8: MemoryInsightGenerator runs (nightly or manual)

**File:** `services/memory_insight_generator.py:20-88`
**Function:** `generate_for_student()`

```python
def generate_for_student(self, student_id):
    # 1. Review-due insights from MasteryRecord
    due_records = db.query(MasteryRecord).filter(
        next_review_at <= now
    ).all()
    
    for record in due_records:
        insight = MemoryInsight(
            insight_type="review_due",
            payload={...},
            surface_text=self._generate_surface_text(...)
        )
    
    # 2. Confusion insights from ConfusionPattern
    flagged = db.query(ConfusionPattern).filter(
        flagged_for_review == True
    ).all()
    
    for pattern in flagged:
        insight = MemoryInsight(
            insight_type="confusion_detected",
            payload={...},
            surface_text=self._generate_surface_text(...)
        )
```

**Table:** `memory_insights`
**Current result:** Returns empty list (no MasteryRecord or ConfusionPattern data exists).

**_generate_surface_text issue:** Uses `completion(model="ollama/...")` via LiteLLM (lines 116-122). This triggers the same refusal bug that required the raw Ollama bypass in search_service. Falls back to template text on failure.

---

### STEP 9: Frontend fetches memory data

**File:** `MemoryDashboard.tsx:80-101`

```typescript
const fetchReviewQueue = async () => {
    const res = await fetch(
        `http://localhost:8000/api/memory/review-queue?student_id=${studentId}`
    );
    // studentId is never defined — ReferenceError crash
};
```

**Current result:** CRASH — `studentId` is undefined (blocker 3). The component never renders.

---

### STEP 10: Search injection reads insights

**File:** `services/search_service.py:20-49` (same as Step 2)

```python
insight = db.query(MemoryInsight).filter(
    MemoryInsight.concept_id == concept_id,
    MemoryInsight.shown_to_student == False,
).order_by(MemoryInsight.generated_at.desc()).first()

if insight:
    insight.shown_to_student = True
    db.commit()
    return insight.surface_text
```

**Table:** `memory_insights` (also writes `shown_to_student = True`)
**Current result:** Step 2 returns None before this code is reached.

---

## BLOCKER SUMMARY

| # | Block | File:Line | Root Cause | Impact |
|---|-------|-----------|------------|--------|
| 1 | Event logging FK violation | `event_logger.py:41` | `student_id` not in `students` table | No events, no SM-2, no confusion detection, no insights |
| 2 | Dead concept resolver | `event_logger.py:18-20` | Hardcoded return None | No memory context in RAG answers |
| 3 | MemoryDashboard crash | `MemoryDashboard.tsx:82` | `studentId` undefined | Memory tab unusable |
| 4 | Missing seed data | No startup code | No default student in DB | All memory endpoints return empty |

## DATA DEPENDENCIES

```
students  ← learning_events  ← mastery_records  ← memory_insights
                                         ↕
                                   confusion_patterns
```

All memory tables depend on `students` existing first. Without a seed student, nothing works.

## SM-2 INTERVAL PROGRESSION (verified in tests)

| Review # | Event Type | Score | Interval | EF |
|----------|-----------|-------|----------|----|
| 1 | concept_reviewed | 0.9 | 1 day | 2.5 |
| 2 | concept_reviewed | 0.9 | 6 days | 2.5 |
| 3 | concept_reviewed | 0.9 | 15 days | 2.6 |
| Failure | quiz_failed | — | 1 day (reset) | 2.5 |

This is **tested and working** in `tests/test_memory_engine.py`. The SM-2 algorithm is correct. Only the data pipeline to feed it is broken.
