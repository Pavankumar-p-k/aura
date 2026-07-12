# Concept Tagging Design

## Problem
Chunks in Qdrant have `concept_id: ""` (empty). Memory-RAG fusion requires every chunk to know which concept it teaches.

## Current Schema

```
ResourceChunk (Postgres)
├── id (PK)
├── resource_id → Resource.id
├── chunk_index
├── page_number
├── text
├── embedding_id (= Qdrant point ID)

Concept (Postgres)
├── id (PK)
├── name
├── subject_id → Subject.id

Qdrant Point
├── id (= embedding_id)
├── vector (768-dim)
├── payload.resource_id
├── payload.subject_id
├── payload.page_number
├── payload.text
├── payload.concept_id ← EMPTY
```

## Design Decision

**No schema changes.** Tagging is stored in Qdrant payload only. The existing `concept_id` payload field is used.

**Why not Postgres?** Qdrant is the retrieval source. Memory injection reads from Qdrant results. No need to duplicate in Postgres.

## Tagging Algorithm

After graph extraction creates `Concept` rows:

1. For each Concept in the subject
2. For each ResourceChunk belonging to that subject
3. If `concept.name.lower()` appears in `chunk.text.lower()` → tag
4. Update Qdrant point payload `concept_id = concept.id`
5. Log: tagged chunks count

**Deterministic.** Same concept name → same chunks tagged every time.
**Repeatable.** Can run any number of times, upserts are idempotent.
**Idempotent.** Qdrant `set_payload` overwrites existing value.

## Memory-RAG Fusion Flow

```
Search Query
    ↓
Embedding
    ↓
Qdrant Search (top 5)
    ↓
Extract concept_id from each result
    ↓
For each unique concept_id:
    Query mastery_records for this student+concept
    Query confusion_patterns for this student+concept
    Query memory_insights for this student+concept
    ↓
Build memory context block
    ↓
Inject into RAG prompt
    ↓
Generate personalized answer
```

## Retrieval Scoring Formula

```
score = vector_similarity
         + (mastery_boost if mastery < 0.4)
         + (confusion_boost if confusion_detected)
         - (mastery_penalty if mastery > 0.8 AND review_not_due)
```

Where:
- `mastery_boost = 0.15` (promote weak topics)
- `confusion_boost = 0.10` (promote confused topics)
- `mastery_penalty = 0.10` (demote mastered topics not due for review)
