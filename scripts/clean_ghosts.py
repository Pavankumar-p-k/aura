"""Clean up ghost concepts — original pre-split concepts that no longer have data in Qdrant.

Ghosts identified:
  - Process      → split into Process Scheduling, Process Execution, Process Management, etc.
  - Concurrency  → split into Multithreading, Concurrency Support in Programming Languages
  - File System  → duplicate of File Permissions, File Structures
  - Thread       → merged into Multithreading

These concepts have:
  - 0 graph edges (0 deps)
  - page_rank = 0.0
  - stale chunk_count (DB value never updated after Qdrant re-tagging)
  - residual LearningEvents / MasteryRecords from the benchmark

We nullify FK references before deletion.
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

from database import SessionLocal
from models import (
    Concept, MasteryRecord, LearningEvent, ConfusionPattern,
    ConceptMasterySnapshot, ExamTopicFrequency, QuestionConcept,
    ConceptDependency, ConceptResource, MemoryInsight,
)
import uuid

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
STUDENT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

def clean_ghosts():
    db = SessionLocal()

    # Concepts with page_rank=0 and no graph deps
    ghosts = db.query(Concept).filter(
        Concept.subject_id == SUBJECT_ID,
        Concept.page_rank == 0.0,
    ).all()

    ghost_ids = []
    for c in ghosts:
        cid = c.id
        deps = db.query(ConceptDependency).filter(
            (ConceptDependency.from_concept_id == cid) | (ConceptDependency.to_concept_id == cid)
        ).count()
        if deps == 0:
            ghost_ids.append((str(c.id), c.name))

    logger.info(f"Found {len(ghost_ids)} ghost concepts to clean:")
    for gid, gnm in ghost_ids:
        logger.info(f"  {gnm} ({gid[:12]}...)")

    # --- Cleanup ---
    total_purged = {"mastery": 0, "events": 0, "confusion": 0, "snapshots": 0, "exam_freq": 0, "question_concepts": 0, "resources": 0, "insights": 0}

    for gid_str, gnm in ghost_ids:
        gid = uuid.UUID(gid_str)

        # MasteryRecords
        n = db.query(MasteryRecord).filter(MasteryRecord.concept_id == gid).delete()
        total_purged["mastery"] += n

        # LearningEvents (nullify concept_id rather than delete)
        n = db.query(LearningEvent).filter(
            LearningEvent.concept_id == gid,
            LearningEvent.student_id == STUDENT_ID,
        ).update({"concept_id": None})
        total_purged["events"] += n

        # ConfusionPatterns
        n = db.query(ConfusionPattern).filter(ConfusionPattern.concept_id == gid).delete()
        total_purged["confusion"] += n

        # ConceptMasterySnapshots
        n = db.query(ConceptMasterySnapshot).filter(ConceptMasterySnapshot.concept_id == gid).delete()
        total_purged["snapshots"] += n

        # ExamTopicFrequency
        n = db.query(ExamTopicFrequency).filter(ExamTopicFrequency.concept_id == gid).delete()
        total_purged["exam_freq"] += n

        # QuestionConcept
        n = db.query(QuestionConcept).filter(QuestionConcept.concept_id == gid).delete()
        total_purged["question_concepts"] += n

        # ConceptResource
        n = db.query(ConceptResource).filter(ConceptResource.concept_id == gid).delete()
        total_purged["resources"] += n

        # MemoryInsight
        n = db.query(MemoryInsight).filter(MemoryInsight.concept_id == gid).delete()
        total_purged["insights"] += n

    db.commit()
    logger.info(f"Purged references: {total_purged}")

    # --- Delete ghost concepts ---
    for gid_str, gnm in ghost_ids:
        gid = uuid.UUID(gid_str)
        db.query(Concept).filter(Concept.id == gid).delete()

    db.commit()
    logger.info(f"Deleted {len(ghost_ids)} ghost concepts from Postgres")

    # --- Verify ---
    remaining = db.query(Concept).filter(
        Concept.subject_id == SUBJECT_ID,
        Concept.page_rank == 0.0,
    ).count()
    if remaining > 0:
        # These are real concepts with no page_rank but with graph deps — keep them
        logger.info(f"{remaining} concepts remain with page_rank=0 but have graph deps — kept")
    else:
        logger.info("No more ghost concepts")

    final_count = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).count()
    logger.info(f"Total concepts remaining: {final_count}")

    db.close()
    return len(ghost_ids)

if __name__ == "__main__":
    n = clean_ghosts()
    logger.info(f"Cleaned {n} ghost concepts")
