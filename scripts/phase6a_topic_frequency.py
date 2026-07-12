"""Phase 6A — Topic Frequency Engine

Computes per-concept frequency scores from:
  - exam questions (question_catalog → concept_id)
  - chunk counts (Qdrant)
  - combined frequency score

Populates ExamTopicFrequency table and provides query API.
"""
import sys, os, uuid
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import numpy as np
from database import SessionLocal
from models import Concept, ExamPaper, Question, QuestionConcept, ExamTopicFrequency
from services.vector_service import VectorService
from qdrant_client.http import models as rest

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"

def compute_topic_frequencies():
    """Compute and persist topic frequency scores for all concepts."""
    db = SessionLocal()
    vs = VectorService()

    # ------------------------------------------------------------------
    # 1. Chunk frequency (from Qdrant)
    # ------------------------------------------------------------------
    logger.info("Computing chunk frequency...")
    chunk_counts = Counter()
    off = None
    while True:
        result = vs.qdrant.scroll("aura_resources", limit=500, offset=off,
            scroll_filter=rest.Filter(must=[rest.FieldCondition(
                key="resource_id", match=rest.MatchValue(value=RID)
            )]),
            with_payload=True,
        )
        pts = result[0]
        off = result[1]
        for pt in pts:
            cid = pt.payload.get("concept_id", "")
            if cid:
                chunk_counts[cid] += 1
        if off is None:
            break

    total_chunks = sum(chunk_counts.values())
    logger.info(f"  {len(chunk_counts)} concepts, {total_chunks} chunks")

    # ------------------------------------------------------------------
    # 2. Question frequency (from question_concepts)
    # ------------------------------------------------------------------
    logger.info("Computing question frequency...")
    question_counts = Counter()
    qc_rows = db.query(QuestionConcept).all()
    for qc in qc_rows:
        cid = str(qc.concept_id)
        question_counts[cid] += 1

    total_questions = sum(question_counts.values())
    logger.info(f"  {len(question_counts)} concepts, {total_questions} question links")

    # ------------------------------------------------------------------
    # 3. Combined frequency score
    # ------------------------------------------------------------------
    logger.info("Computing combined frequency score...")

    concept_ids = set(chunk_counts.keys()) | set(question_counts.keys())
    concept_names = {}
    for c in db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all():
        concept_names[str(c.id)] = c.name

    # Normalize each metric to 0-1
    max_chunk = max(chunk_counts.values()) if chunk_counts else 1
    max_question = max(question_counts.values()) if question_counts else 1

    frequency_scores = []
    for cid in concept_ids:
        chunk_freq = chunk_counts.get(cid, 0) / max_chunk
        question_freq = question_counts.get(cid, 0) / max_question

        # Combined: 60% chunk + 40% question (questions are more exam-relevant)
        combined = 0.6 * chunk_freq + 0.4 * question_freq

        frequency_scores.append({
            "concept_id": cid,
            "concept_name": concept_names.get(cid, cid[:12]),
            "chunk_count": chunk_counts.get(cid, 0),
            "question_count": question_counts.get(cid, 0),
            "chunk_frequency": round(chunk_freq, 4),
            "question_frequency": round(question_freq, 4),
            "combined_frequency": round(combined, 4),
        })

    frequency_scores.sort(key=lambda x: -x["combined_frequency"])

    logger.info(f"  {len(frequency_scores)} concepts scored")

    # ------------------------------------------------------------------
    # 4. Persist to ExamTopicFrequency table
    # ------------------------------------------------------------------
    logger.info("Persisting to ExamTopicFrequency...")

    # Clear old entries
    db.query(ExamTopicFrequency).delete()
    db.commit()

    # Get the single exam paper
    paper = db.query(ExamPaper).first()
    paper_id = paper.id if paper else None

    created = 0
    for fs in frequency_scores:
        cid_uuid = uuid.UUID(fs["concept_id"])
        # For global frequency, we don't associate with a specific paper
        # Use a null paper_id or create a synthetic one
        record = ExamTopicFrequency(
            id=uuid.uuid4(),
            paper_id=paper_id,
            concept_id=cid_uuid,
            frequency_count=int(fs["combined_frequency"] * 100),  # store as 0-100 int
        )
        db.add(record)
        created += 1

    db.commit()
    logger.info(f"  Created {created} frequency records")

    # ------------------------------------------------------------------
    # 5. Report
    # ------------------------------------------------------------------
    logger.info(f"\n{'='*60}")
    logger.info(f"TOPIC FREQUENCY REPORT")
    logger.info(f"{'='*60}")
    logger.info(f"{'Concept':45s} {'Chunks':>6s} {'Qns':>4s} {'CFreq':>6s} {'QFreq':>6s} {'Comb':>6s}")
    logger.info(f"{'-'*45} {'-'*6} {'-'*4} {'-'*6} {'-'*6} {'-'*6}")
    for fs in frequency_scores:
        logger.info(f"{fs['concept_name']:45s} {fs['chunk_count']:6d} {fs['question_count']:4d} {fs['chunk_frequency']:6.2f} {fs['question_frequency']:6.2f} {fs['combined_frequency']:6.2f}")

    # Top 10
    logger.info(f"\nTop 10 concepts by combined frequency:")
    for fs in frequency_scores[:10]:
        logger.info(f"  {fs['concept_name']:40s} freq={fs['combined_frequency']:.2f} (chunks={fs['chunk_count']}, qns={fs['question_count']})")

    db.close()
    return frequency_scores

if __name__ == "__main__":
    compute_topic_frequencies()
