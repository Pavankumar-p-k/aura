# Exam Intelligence — Architecture Document

**Date:** 2026-06-21  
**Status:** Design Phase (no code written)  
**Author:** Architecture pass before implementation  

---

## Table of Contents

0. Data Audit Results
1. Design Principles
2. Phase 6A — Exam Data Layer
3. Phase 6B — Topic Frequency Engine
4. Phase 6C — Student Risk Score
5. Phase 6D — Prediction Engine
6. Phase 6E — Question Generator
7. Phase 6F — Revision Planner
8. Phase 6G — Verification
9. File Map
10. Migration Plan
11. Edge Cases & Risks

---

## 0. Data Audit Results

Ran `scripts/exam_intel_audit.py` against live Postgres on 2026-06-21.

| Metric | Current | Threshold | Status |
|--------|---------|-----------|--------|
| concepts | 590 | >= 50 | PASS |
| concept_dependencies | 1285 | >= 0 | PASS |
| mastery_records | 17 | >= 0 | PASS |
| learning_events | 26 | >= 100 | **FAIL** |
| resources | 3 | >= 0 | PASS |
| resource_chunks | 9 | >= 500 | **FAIL** |
| confusion_patterns | 9 | >= 0 | PASS |
| memory_insights | 9 | >= 0 | PASS |

**Implication:** Exam Intelligence cannot generate statistically meaningful predictions from 9 chunks and 26 events. The architecture must include:

1. **A data seeding phase** — re-process the OSTEP textbook to restore ~1800+ chunks
2. **Graceful degradation** — when data is sparse, predictions fall back to concept graph centrality and resource coverage (which are available)
3. **Confidence scoring** — every prediction includes a confidence value based on data volume

---

## 1. Design Principles

### No LLM for analytics
- Topic frequency, risk scores, predictions: **pure SQL + Python math**
- LLM only for question generation (Phase 6E), grounded by retrieved chunks
- If an LLM-free approach can solve it, use that

### All data derives from existing tables
- `concepts` — the concept graph
- `concept_dependencies` — dependency edges
- `mastery_records` — student mastery per concept
- `confusion_patterns` — confusion flags
- `learning_events` — review history
- `resource_chunks` — chunk → concept mapping via Qdrant concept_id payload
- `resources` — resource → subject mapping

### New tables store computed values
- `exam_topic_stats` — cached frequency statistics (updated on resource upload)
- `past_exam_questions` — student-uploaded exam papers
- `exam_predictions` — prediction scores per student per concept
- `revision_plans` — generated plans
- `revision_tasks` — individual study tasks within a plan

### Confidence everywhere
- Every prediction, score, and recommendation includes a `confidence` field (0.0–1.0)
- Confidence is a function of data volume (chunks, events, exam papers)
- Below threshold: system returns `null` with a reason instead of fake data

---

## 2. Phase 6A — Exam Data Layer

### 2.1 New Tables

#### `exam_topic_stats`
One row per concept per subject. Purely analytical — no student data.

```sql
CREATE TABLE exam_topic_stats (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    concept_id UUID NOT NULL REFERENCES concepts(id),
    subject_id UUID NOT NULL,
    resource_count INTEGER NOT NULL DEFAULT 0,       -- resources mentioning this concept
    chunk_count INTEGER NOT NULL DEFAULT 0,           -- chunks tagged with this concept
    page_count INTEGER NOT NULL DEFAULT 0,            -- distinct pages mentioning it
    exam_frequency INTEGER NOT NULL DEFAULT 0,        -- exam questions referencing it
    graph_centrality FLOAT NOT NULL DEFAULT 0.0,      -- PageRank / degree centrality in concept graph
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(concept_id, subject_id)
);
```

**Graceful degradation:** All fields default to 0. On resource upload / graph rebuild, stats are recomputed. If no exam papers uploaded, `exam_frequency = 0` and prediction falls back to other factors.

#### `past_exam_questions`
One row per exam question. Uploaded by student (manual or bulk CSV).

```sql
CREATE TABLE past_exam_questions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES students(id),
    subject_id UUID NOT NULL,
    question_text TEXT NOT NULL,
    question_type VARCHAR(20) NOT NULL DEFAULT 'short',  -- short, medium, long, viva, numerical
    topic VARCHAR(255) NOT NULL,                          -- extracted or manually tagged
    concept_id UUID REFERENCES concepts(id),             -- linked concept (nullable, set by matching)
    year INTEGER,                                         -- exam year
    marks INTEGER DEFAULT 0,                              -- total marks
    source VARCHAR(100),                                  -- e.g. "Midterm 2025", "Final 2024"
    difficulty VARCHAR(20) DEFAULT 'medium',               -- easy, medium, hard
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

**Concept matching:** On insert, attempt to match `topic` to a concept name (fuzzy match). If match found, set `concept_id`. If no match, store as unlinked and flag for review. **Never use LLM for this** — use `pg_trgm` or simple `LOWER(topic) LIKE LOWER(concept.name)`.

#### `exam_predictions`
One row per (student, concept, subject). Computed by the prediction engine, cached until next recalculation.

```sql
CREATE TABLE exam_predictions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES students(id),
    concept_id UUID NOT NULL REFERENCES concepts(id),
    subject_id UUID NOT NULL,
    prediction_score FLOAT NOT NULL DEFAULT 0.0,       -- 0.0 to 1.0
    exam_frequency_score FLOAT NOT NULL DEFAULT 0.0,
    centrality_score FLOAT NOT NULL DEFAULT 0.0,
    coverage_score FLOAT NOT NULL DEFAULT 0.0,
    mastery_deficit_score FLOAT NOT NULL DEFAULT 0.0,
    confidence FLOAT NOT NULL DEFAULT 0.0,              -- based on data volume
    risk_level VARCHAR(10) NOT NULL DEFAULT 'medium',    -- high, medium, low
    calculated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(student_id, concept_id, subject_id)
);
```

**Confidence formula:**
```
confidence = min(1.0, (
    (chunk_count / 500) * 0.3 +       # need 500+ chunks for full confidence
    (event_count / 100) * 0.3 +       # need 100+ events
    (exam_question_count / 50) * 0.2 + # need 50+ exam questions
    (concept_count / 50) * 0.2         # need 50+ concepts
))
```

If `confidence < 0.3`, API returns `confidence_too_low: true` and predictions should not be shown to student.

#### `revision_plans`
```sql
CREATE TABLE revision_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES students(id),
    subject_id UUID NOT NULL,
    exam_date DATE NOT NULL,
    days_remaining INTEGER NOT NULL,
    total_concepts INTEGER NOT NULL DEFAULT 0,
    completed_concepts INTEGER NOT NULL DEFAULT 0,
    status VARCHAR(20) NOT NULL DEFAULT 'active',  -- active, completed, expired
    generated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

#### `revision_tasks`
```sql
CREATE TABLE revision_tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    plan_id UUID NOT NULL REFERENCES revision_plans(id),
    concept_id UUID NOT NULL REFERENCES concepts(id),
    day_number INTEGER NOT NULL,                     -- which day of the plan
    priority INTEGER NOT NULL DEFAULT 0,             -- sort order within day
    task_type VARCHAR(20) NOT NULL DEFAULT 'review',  -- review, practice, quiz
    status VARCHAR(20) NOT NULL DEFAULT 'pending',    -- pending, in_progress, completed, skipped
    estimated_minutes INTEGER DEFAULT 15,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ
);
```

### 2.2 What this replaces
No existing table needs to change. These are additive.

### 2.3 API endpoints (to be built)

```
POST   /api/v1/exam/questions/upload          Upload past exam questions (CSV or JSON)
GET    /api/v1/exam/questions                  List uploaded questions
POST   /api/v1/exam/predictions/calculate      Trigger prediction recalculation
GET    /api/v1/exam/predictions                Get predictions for current student
GET    /api/v1/exam/predictions/:concept_id    Get prediction for specific concept
POST   /api/v1/exam/plans/generate             Generate a revision plan
GET    /api/v1/exam/plans                      List plans
GET    /api/v1/exam/plans/:plan_id             Get plan with tasks
PATCH  /api/v1/exam/tasks/:task_id             Update task status
GET    /api/v1/exam/stats/topic-frequency      Get topic frequency stats
GET    /api/v1/exam/stats/risk                 Get student risk assessment
```

---

## 3. Phase 6B — Topic Frequency Engine

### 3.1 Algorithm (pure SQL + Python)

On every resource upload or graph rebuild, compute:

```
For each concept in subject:
    resource_count := SELECT COUNT(DISTINCT r.id)
                      FROM resources r
                      JOIN resource_chunks rc ON rc.resource_id = r.id
                      WHERE rc.embedding_id IN (
                          SELECT point_id FROM qdrant WHERE payload.concept_id = concept.id
                      )
                      AND r.subject_id = concept.subject_id

    chunk_count    := SELECT COUNT(*) FROM qdrant WHERE payload.concept_id = concept.id
    page_count     := SELECT COUNT(DISTINCT payload.page_number)
                      FROM qdrant WHERE payload.concept_id = concept.id

    graph_centrality := PageRank of concept in concept_dependencies graph
                        (use NetworkX on the dependency edges)
```

### 3.2 Update triggers

| Event | Action |
|-------|--------|
| Resource uploaded + graph built | Recompute stats for all concepts in subject |
| New exam question uploaded | Increment `exam_frequency` for matched concept |
| Concept dependency edge added | Recompute graph_centrality for affected concepts |
| Mastery record updated | No change (separate from topic stats) |

### 3.3 Cold start

If no exam questions uploaded, `exam_frequency = 0` for all concepts. Prediction engine still works using resource_count, chunk_count, and graph_centrality. UI shows "Upload past exam papers to improve predictions."

### 3.4 Performance

Expected compute time for 500 concepts: < 2 seconds.
Qdrant scroll + aggregation is the bottleneck. Cache results in `exam_topic_stats`.

---

## 4. Phase 6C — Student Risk Score

### 4.1 Components

For each (student, concept):

| Component | Weight | Source |
|-----------|--------|--------|
| Frequency Score | 0.25 | `exam_topic_stats.exam_frequency` (normalized 0-1) |
| Coverage Score | 0.15 | `exam_topic_stats.resource_count` / max(resource_count) in subject |
| Mastery Score (inverted) | 0.30 | `1.0 - mastery_records.score` (or 1.0 if no record) |
| Confusion Score | 0.15 | Count of active confusion patterns for this concept (capped at 3, normalized) |
| Review Neglect Score | 0.15 | Days since last review / 30 (capped at 1.0) |

### 4.2 Risk Level Thresholds

| Risk Level | Score Range | UI Label |
|------------|-------------|----------|
| HIGH | > 0.7 | 🔴 High Risk |
| MEDIUM | 0.4 - 0.7 | 🟡 Medium Risk |
| LOW | < 0.4 | 🟢 Low Risk |

### 4.3 Graceful degradation

| Missing Data | Behavior |
|-------------|----------|
| No exam_frequency | Set weight to 0, distribute across other factors |
| No mastery record | mastery_score = 1.0 (assume unknown = weak) |
| No confusion patterns | confusion_score = 0 |
| No review history | neglect_score = 1.0 (assume neglected) |

### 4.4 SQL implementation sketch (not production code)

```sql
SELECT
    c.id AS concept_id,
    c.name,
    COALESCE(ets.exam_frequency, 0) * 1.0 / MAX(ets.exam_frequency) OVER () AS freq_score,
    COALESCE(ets.resource_count, 0) * 1.0 / NULLIF(MAX(ets.resource_count) OVER (), 0) AS coverage_score,
    1.0 - COALESCE(mr.score, 0) AS mastery_deficit,
    LEAST(COUNT(DISTINCT cp.id), 3) / 3.0 AS confusion_score,
    LEAST(
        EXTRACT(DAY FROM NOW() - mr.last_reviewed_at) / 30.0,
        1.0
    ) AS neglect_score
FROM concepts c
LEFT JOIN exam_topic_stats ets ON ets.concept_id = c.id
LEFT JOIN mastery_records mr ON mr.concept_id = c.id AND mr.student_id = :student_id
LEFT JOIN confusion_patterns cp ON cp.concept_id = c.id AND cp.student_id = :student_id AND cp.flagged_for_review = TRUE
WHERE c.subject_id = :subject_id
```

---

## 5. Phase 6D — Prediction Engine

### 5.1 Formula

```
Prediction Score =
    0.40 × Exam Frequency Score +
    0.25 × Concept Centrality +
    0.20 × Resource Coverage +
    0.15 × Mastery Deficit
```

| Component | Description |
|-----------|-------------|
| Exam Frequency Score | How often this concept appears in past exam papers |
| Concept Centrality | PageRank / degree centrality in concept dependency graph |
| Resource Coverage | How many resources/chunks cover this concept |
| Mastery Deficit | How poorly the student knows this concept |

### 5.2 Why this formula works

- **Exam frequency (40%)** is the strongest signal — if a topic appears often in past papers, it's likely to appear again
- **Centrality (25%)** captures foundational concepts (e.g., Virtual Memory connects to Paging, TLB, Page Fault)
- **Coverage (20%)** ensures well-documented topics are prioritized (available resources = more study material)
- **Mastery deficit (15%)** personalizes — topics the student is weak in get a boost

### 5.3 Centrality calculation

Use `concept_dependencies` table. Compute PageRank using NetworkX:

```python
import networkx as nx

G = nx.DiGraph()
# Add edges from concept_dependencies
for row in dependencies:
    G.add_edge(row.from_concept_id, row.to_concept_id)

pagerank = nx.pagerank(G)
# Normalize to 0-1 within each subject
```

Fallback: if dependency count < 5, use degree centrality instead (simpler, more robust with sparse data).

### 5.4 Recalculation trigger

Predictions recalculated when:
1. New exam questions uploaded
2. Resource ingested / graph rebuilt
3. Mastery record updated (SM-2)
4. Explicit `POST /predictions/calculate` call

Recalculation is async — returns immediately with status `accepted`, recalculates in background.

### 5.5 Cold start (no exam papers)

```
Prediction Score =
    0.50 × Concept Centrality +
    0.35 × Resource Coverage +
    0.15 × Mastery Deficit
```

UI shows: "Predictions based on resource coverage and concept importance. Upload past exam papers for exam-frequency predictions."

---

## 6. Phase 6E — Question Generator

### 6.1 When to use LLM

LLM is used ONLY for generating question text. Topic selection, risk scoring, and prioritization are done by analytics.

### 6.2 Generation pipeline

```
For each high-prediction concept:
    1. Retrieve top-3 chunks from Qdrant for this concept
    2. Retrieve concept definition from graph
    3. Get concept's dependencies (related topics)
    4. Build prompt with {context, concept_name, question_type}
    5. Call Ollama /api/generate
    6. Parse response into structured question
```

### 6.3 Question types

| Type | Description | Expected length |
|------|-------------|-----------------|
| short | Definition, one-sentence answer | 1-2 lines |
| medium | Explain a concept, compare two | 3-5 lines |
| long | Essay-style, multi-part | 10+ lines |
| viva | Oral exam style, discussion-based | 2-3 lines |
| numerical | Calculation-based (e.g., page table size) | With answer |

### 6.4 Prompt template

```
You are an OS professor creating exam questions for a student.

Topic: {concept_name}
Context: {top_3_chunks}
Related topics: {dependency_names}
Question type: {question_type}

Generate one {question_type} question about {concept_name}.
Include the answer on a new line after "Answer:".
Use the provided context — do not make up facts.
```

### 6.5 Storage

Generated questions stored in `past_exam_questions` with `question_type`. This builds the exam database over time. Questions can be reviewed by the student, flagged as good/bad, and reused.

---

## 7. Phase 6F — Revision Planner

### 7.1 Algorithm

```
Given:
- Exam date
- List of (concept, prediction_score, risk_level, mastery_record)
- SM-2 next_review_at for each concept

Output:
- Day-by-day plan prioritizing:
  1. High risk + high prediction concepts first
  2. Concepts due for SM-2 review
  3. Evenly distributed load across available days
```

### 7.2 Scheduling rules

1. **Day 1:** Highest risk concepts (prediction > 0.7 + mastery < 0.4)
2. **Days 2-N/3:** Medium risk concepts, interleaved with SM-2 due reviews
3. **Days N/3 — N-3:** Low risk concepts + consolidation
4. **Last 3 days:** Full subject review (no new concepts)

### 7.3 Task generation

Each concept gets:
1. **Review task** — "Read about {concept} in your resources (estimated 15 min)"
2. **Practice task** — "Answer practice questions about {concept} (estimated 20 min)"
3. **Quiz task** — "Take a 5-question quiz on {concept} (estimated 10 min)"

Task ordering within a day: review → practice → quiz.

### 7.4 SM-2 integration

When a student completes a revision task:
1. Mark task as `completed`
2. Trigger SM-2 review for that concept (creates a learning event)
3. `next_review_at` is recalculated
4. If next_review_at < exam date, schedule another review

---

## 8. Phase 6G — Verification

### Test 1: Topic Extraction

**Setup:**
1. Upload 5 years of real OS exam papers (at least 50 questions)
2. Run topic frequency calculation

**Verify:**
- Top 5 topics match reasonable expectations (Memory Management, Paging, Scheduling, Deadlocks, File Systems)
- `exam_frequency` counts are correct (spot-check 3 questions)
- Concepts with 0 exam questions still have frequency = 0

### Test 2: Risk Personalization

**Setup:**
1. Create Student A: mastery=0.9 in Paging, 0.3 in Scheduling
2. Create Student B: mastery=0.3 in Paging, 0.9 in Scheduling
3. Calculate predictions for both

**Verify:**
- Student A: Scheduling appears before Paging in risk ranking
- Student B: Paging appears before Scheduling
- Risk levels differ between the two students

### Test 3: Fallback Behavior

**Setup:**
1. Remove all entries from `past_exam_questions`
2. Recalculate predictions

**Verify:**
- Prediction still returns results (using centrality + coverage + mastery)
- `confidence` drops (because exam_frequency = 0)
- Response includes `exam_data_missing: true` flag

### Test 4: Performance

**Setup:**
1. Create 1000 concepts (can be synthetic)
2. Calculate predictions for all concepts

**Verify:**
- Full prediction calculation < 2 seconds
- Single-concept prediction < 100ms
- Revision plan generation < 5 seconds (for 30-day plan)

---

## 9. File Map

| File | Purpose |
|------|---------|
| `apps/backend/models.py` | Add 5 new table models |
| `apps/backend/services/exam_topic_service.py` | Topic frequency computation |
| `apps/backend/services/exam_prediction_service.py` | Prediction engine (formula + centrality) |
| `apps/backend/services/exam_risk_service.py` | Student risk score computation |
| `apps/backend/services/exam_question_generator.py` | LLM-grounded question generation |
| `apps/backend/services/exam_revision_service.py` | Revision plan + task generation |
| `apps/backend/routers/exam.py` | API routes for all exam endpoints |
| `apps/backend/migrations/` | Alembic migration for new tables |
| `scripts/seed_exam_papers.py` | Seed script for testing with exam papers |
| `scripts/compute_topic_stats.py` | Manual trigger for topic stat rebuild |
| `tests/test_exam_intelligence.py` | Test 1-4 verification suite |

---

## 10. Migration Plan

### Phase 0: Data Seeding (prerequisite)

Before building Exam Intelligence:
1. Re-process OSTEP textbook to restore 1800+ chunks
2. Run simulation events to generate 100+ learning events
3. Verify thresholds are met before proceeding

Without this step, predictions will have `confidence < 0.3` and the feature will effectively be dead on arrival.

### Phase 6A: Schema + API (2 days)

1. Write Alembic migration for 5 new tables
2. Add SQLAlchemy models
3. Build CRUD endpoints
4. Write seed script for exam papers

### Phase 6B: Topic Frequency (1 day)

1. Implement `compute_topic_stats()` — Qdrant scroll + aggregation
2. Wire into resource upload hook
3. Implement centrality calculation with NetworkX
4. Write `GET /stats/topic-frequency`

### Phase 6C + 6D: Risk + Prediction (2 days)

1. Implement risk score SQL query
2. Implement prediction formula
3. Wire into recalculation trigger
4. Build prediction endpoint

### Phase 6E: Question Generation (1 day)

1. Build LLM-grounded generation pipeline
2. Integrate with Qdrant retrieval
3. Store generated questions

### Phase 6F: Revision Planner (2 days)

1. Implement scheduling algorithm
2. Build plan generation
3. Integrate SM-2 completion hooks
4. Build plan listing + task update endpoints

### Phase 6G: Verification (1 day)

1. Write test suite (Test 1-4)
2. Run against seeded data
3. Document results

**Total estimate:** 9 days for full implementation

---

## 11. Edge Cases & Risks

### Risk: Fake predictions from sparse data
**Mitigation:** Confidence threshold. If `confidence < 0.3`, API returns `confidence_too_low: true`. UI shows "Not enough data for predictions. Upload more resources and practice more questions."

### Risk: Stale concept IDs in Qdrant
**Mitigation:** Topic frequency engine gets concept_ids from `exam_topic_stats` (DB), not Qdrant. Qdrant scroll only used for chunk_count and page_count. If concept_id in Qdrant doesn't match a concept in DB, it's counted but listed under "unknown concept" — won't affect predictions.

### Risk: Circular dependencies in concept graph
**Mitigation:** NetworkX PageRank handles cycles natively. No special handling needed.

### Risk: User uploads wrong exam papers
**Mitigation:** Allow soft-delete of exam questions. Show "flagged" status if questions seem misaligned (topic doesn't match any concept in subject).

### Risk: Exam date changes
**Mitigation:** Regenerate plan on exam_date change. Keep old plan as "expired" for reference.

### Risk: Multiple students same device
**Mitigation:** `exam_predictions` and `revision_plans` are scoped to `student_id`. Future auth system handles isolation.

### Risk: LLM generates incorrect questions
**Mitigation:** Questions are stored with `source='generated'`. Students can flag as "bad question". Generated questions are never used as ground truth for analytics.

### Edge Case: Concept exists in graph but has 0 chunks
**Behavior:** `chunk_count = 0`, `coverage_score = 0`. Still appears in predictions if exam_frequency or centrality is high. Revision task says "No study materials available for this concept."

### Edge Case: Student has 0 mastery records
**Behavior:** `mastery_deficit = 1.0` for all concepts (assume unknown = weak). Predictions still work but less personalized. UI shows "Complete more practice to get personalized predictions."

### Edge Case: All concepts have same risk score
**Behavior:** Sort alphabetically. Generate plan with equal time allocation. This only happens when no data exists.

### Edge Case: Exam is tomorrow
**Behavior:** Generate a "cram plan" — only highest-risk concepts, review-only (no practice), 20-minute tasks instead of 45.

---

## Summary

Exam Intelligence is **not** an LLM feature. It is an **analytics feature** that uses the concept graph, resource coverage, and memory data to generate predictions, risk scores, and revision plans. The LLM is reserved for question generation (Phase 6E), which is the lowest-value, highest-risk component and should be implemented last.

**Before coding:** Re-process OSTEP to restore 1800+ chunks and generate 100+ learning events. Without this, predictions will have < 0.3 confidence and the feature will not be usable.
