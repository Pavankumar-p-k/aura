# AURA OS — Memory Audit

## 1. SM-2 Implementation

**File**: `services/mastery_computer.py`

### Constants & Initial Values
| Field | Default |
|---|---|
| `easiness_factor` | 2.5 (min 1.3) |
| `interval_days` | 1 |
| `score` | 0.0 |
| `total_review_count` | 0 |
| `failure_count` | 0 |

### EF Update Formula (line 66-71)
```
quality = clamp(0, 1.0)  →  q = quality * 5.0
EF' = EF + [0.1 - (5-q)*(0.08 + (5-q)*0.02)]
EF  = max(1.3, EF')
```

### Interval Calculation (line 73-83)
- **Pass (quality >= 3.0)**:
  - 1st review: 1 day
  - 2nd review: 6 days
  - 3rd+ review: `round(interval_days * easiness_factor)`
- **Fail (quality < 3.0)**: 1 day
- **Explicit failure (`_apply_sm2_failure`)**: interval=1 day, **EF unchanged**

### Mastery Score (line 89-101)
```
ratio = quiz_count / total
recency = max(0, 1.0 - days_since/30)  if last_reviewed
score = ratio * 0.6 + recency * 0.4
```
**Note**: No concept-level mastery score normalization across concepts.

### Forgetting Risk (line 103-110)
- **0 until due date passes**
- After due: `min(1.0, elapsed_past_due / interval_days)`
- **BUG**: Measures from due date, not from last review — deviates from SM-2 standard

---

## 2. Event Logging

**File**: `services/event_logger.py:log()` (line 22)

- Append-only: creates `LearningEvent` record with student_id, subject_id, concept_id, event_type, metadata
- Immediate commit
- Does NOT update mastery — mastery updates are a separate background task

---

## 3. Confusion Detector

**File**: `services/confusion_detector.py`

### Pattern 1 — Multiple Failures (line 27-38)
- Counts `quiz_failed` events in last 7 days for (student, concept)
- If ≥ 3 → flag concept

### Pattern 2 — Repeated Questions (line 41-57)  
- Counts ALL `question_asked` events (no time window) vs ALL `quiz_passed`
- If asked ≥ 5 AND passed == 0 → flag concept
- **BUG**: Wrong `consecutive_failures` value — stores `recent_failures` (from Pattern 1) instead of `asked_count`

### Un-flagging
- **NEVER** — once flagged, always flagged. No code path sets `flagged_for_review = False`.

---

## 4. Memory Insights

**File**: `services/memory_insight_generator.py`

### Types Generated
| Type | Generated? | Condition |
|------|-----------|-----------|
| `review_due` | **Yes** | For every `MasteryRecord` where `next_review_at <= now` |
| `confusion_detected` | **Yes** | For every `ConfusionPattern` where `flagged_for_review == True` |
| `past_struggle` | **No** | Prompt template exists but never queried |
| `milestone` | **No** | Prompt template exists but never queried |

### Surface Text Generation
- Calls `completion()` via LiteLLM (ollama/{LLM_MODEL})
- Fallback: `"Review due for {name}. Mastery: {score:.0%}."`

### Trigger
- **Nightly cron**: APScheduler at 02:00 (`main.py:26-46`)
- **Manual trigger**: `GET /api/memory/generate-insights?student_id=X`

---

## 5. Review Queue

**File**: `routers/memory.py:review_queue()` (line 28)

- SQL: `SELECT * FROM mastery_records WHERE student_id=X AND next_review_at <= NOW() ORDER BY next_review_at ASC LIMIT 20`
- **N+1 problem**: 20 extra queries for concept names (lines 36-37)

---

## 6. Memory Injection Path

**File**: `services/search_service.py:_inject_memory_context()` (line 20)

- **ALWAYS returns None** — `resolve_concept_id()` is a stub (event_logger.py:18)
- 50ms hard timeout via `asyncio.wait_for`
- Entire inner block (lines 29-41) is **dead code**
- Response field `memory_injected` always `False`

---

## 7. Test Coverage

**File**: `tests/test_memory_engine.py` — 10 tests

| Test | What It Verifies |
|------|------------------|
| `test_create_learning_event` | Event DB creation |
| `test_append_only_no_update` | Event queryable |
| `test_initial_review` | First review: EF=2.5, interval≥1 |
| `test_sm2_interval_increases` | 3 reviews: interval grows |
| `test_failure_resets_interval` | Failure: interval→1 |
| `test_no_pattern_below_threshold` | 0 failures → no flag |
| `test_pattern_after_failures` | 3 failures → flagged |
| `test_repeated_question_triggers` | 5 questions, 0 passes → flagged |
| `test_create_insight` | Insight saved |
| `test_mark_shown` | `shown_to_student=True` hides insight |

### Missing Coverage
- Forgetting risk calculation
- Mastery score calculation
- SM-2 EF decrease (low quality scores)
- `_inject_memory_context`
- `/api/memory/event` endpoint integration
- Empty review queue
- Student with no events

---

## 8. Critical Bugs

| # | Severity | Bug | Location |
|---|----------|-----|----------|
| 1 | **CRITICAL** | `studentId` undefined in MemoryDashboard.tsx — component crashes on load | `MemoryDashboard.tsx:82,90,98,119` |
| 2 | **HIGH** | Wrong failure count logged for Confusion Pattern 2 (uses Pattern 1's `recent_failures` instead of `asked_count`) | `confusion_detector.py:55` |
| 3 | **HIGH** | Memory injection stub always returns None — 15 lines of dead code | `search_service.py:26-41`, `event_logger.py:18-20` |
| 4 | MEDIUM | Confusion detector never un-flags concepts | `confusion_detector.py:61-83` |
| 5 | MEDIUM | Pattern 2 has no time window — false positives on old data | `confusion_detector.py:41-51` |
| 6 | MEDIUM | Nightly insight batch has no pagination — single DB session for all students | `main.py:30-38` |
| 7 | MEDIUM | Forgetting risk measured from due date, not from last review | `mastery_computer.py:108` |
| 8 | LOW | `past_struggle`/`milestone` insight types never generated (dead prompt templates) | `memory_insight_generator.py:104-111` |
| 9 | LOW | N+1 query pattern in review queue | `memory.py:36-37` |
| 10 | LOW | No transaction wrapping event_log + mastery_update | `memory.py:124-143` |
