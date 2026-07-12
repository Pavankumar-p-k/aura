"""Phase 6D — Prediction Score Engine

Combines Topic Frequency, PageRank, Weakness, and Coverage into a
single prediction score per concept.

Formula:
  Prediction = 0.35 × Frequency + 0.25 × PageRank
             + 0.25 × (1 - Weakness) + 0.15 × Coverage
"""
import sys, os, uuid
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import numpy as np
from database import SessionLocal
from models import Concept, ExamTopicFrequency, ConceptMasterySnapshot, ExamPaper
from services.vector_service import VectorService
from qdrant_client.http import models as rest

STUDENT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"

# Weights
W_FREQ = 0.35
W_PR = 0.25
W_WEAK = 0.25  # inverted (1 - weakness)
W_COV = 0.15

def compute_prediction_scores():
    """Compute prediction scores and produce report."""
    db = SessionLocal()
    vs = VectorService()

    # ------------------------------------------------------------------
    # 1. Topic Frequency (from ExamTopicFrequency)
    # ------------------------------------------------------------------
    paper = db.query(ExamPaper).first()
    freq_map = {}
    if paper:
        freqs = db.query(ExamTopicFrequency).filter(
            ExamTopicFrequency.paper_id == paper.id
        ).all()
        for f in freqs:
            freq_map[str(f.concept_id)] = f.frequency_count
    logger.info(f"Frequency data: {len(freq_map)} concepts")

    # Normalize to 0-1
    if freq_map:
        max_freq = max(freq_map.values())
        freq_norm = {k: v / max_freq for k, v in freq_map.items()} if max_freq > 0 else {}
    else:
        freq_norm = {}

    # ------------------------------------------------------------------
    # 2. PageRank (from concepts table)
    # ------------------------------------------------------------------
    concepts = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all()
    pr_map = {}
    for c in concepts:
        cid = str(c.id)
        if c.page_rank is not None:
            pr_map[cid] = c.page_rank
    logger.info(f"PageRank data: {len(pr_map)} concepts")

    # Normalize to 0-1
    if pr_map:
        max_pr = max(pr_map.values())
        pr_norm = {k: v / max_pr for k, v in pr_map.items()} if max_pr > 0 else {}
    else:
        pr_norm = {}

    # ------------------------------------------------------------------
    # 3. Weakness (latest ConceptMasterySnapshot, invert to strength)
    # ------------------------------------------------------------------
    # Get latest snapshot per concept for this student
    snapshots = db.query(ConceptMasterySnapshot).filter(
        ConceptMasterySnapshot.student_id == STUDENT_ID
    ).order_by(ConceptMasterySnapshot.timestamp.desc()).all()

    weakness_map = {}
    seen = set()
    for s in snapshots:
        cid = str(s.concept_id)
        if cid not in seen:
            seen.add(cid)
            # snapshot.score is mastery (0-1), invert to weakness then invert again for strength
            weakness_map[cid] = 1.0 - s.score  # weakness
    logger.info(f"Weakness data: {len(weakness_map)} concepts")

    # ------------------------------------------------------------------
    # 4. Coverage (chunk count / total chunks)
    # ------------------------------------------------------------------
    qdrant_counts = defaultdict(int)
    total_chunks = 0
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
            total_chunks += 1
            cid = pt.payload.get("concept_id", "")
            if cid:
                qdrant_counts[cid] += 1
        if off is None:
            break

    logger.info(f"Coverage data: {len(qdrant_counts)} concepts, {total_chunks} total chunks")
    coverage_map = {k: v / total_chunks for k, v in qdrant_counts.items()} if total_chunks > 0 else {}

    # ------------------------------------------------------------------
    # 5. Compute prediction score
    # ------------------------------------------------------------------
    concept_names = {str(c.id): c.name for c in concepts}
    concept_page_ranks = {str(c.id): c.page_rank for c in concepts}

    all_cids = set(concept_names.keys()) | set(freq_norm.keys()) | set(coverage_map.keys())
    logger.info(f"Total concepts in prediction: {len(all_cids)}")

    prediction_scores = []
    for cid in all_cids:
        freq = freq_norm.get(cid, 0.0)
        pr = pr_norm.get(cid, 0.0)
        weak = weakness_map.get(cid, 0.5)  # default 0.5 weakness = 0.5 strength
        strength = 1.0 - weak
        cov = coverage_map.get(cid, 0.0)

        score = W_FREQ * freq + W_PR * pr + W_WEAK * strength + W_COV * cov

        prediction_scores.append({
            "concept_id": cid,
            "concept_name": concept_names.get(cid, cid[:12]),
            "prediction_score": round(score, 4),
            "frequency": round(freq, 4),
            "page_rank": round(pr, 4),
            "strength": round(strength, 4),
            "coverage": round(cov, 4),
            "chunk_count": qdrant_counts.get(cid, 0),
        })

    prediction_scores.sort(key=lambda x: -x["prediction_score"])

    # ------------------------------------------------------------------
    # 6. Report
    # ------------------------------------------------------------------
    logger.info(f"\n{'='*80}")
    logger.info(f"PREDICTION SCORE REPORT (Phase 6D)")
    logger.info(f"Formula: {W_FREQ}×Freq + {W_PR}×PR + {W_WEAK}×Strength + {W_COV}×Coverage")
    logger.info(f"{'='*80}")
    logger.info(f"{'Rank':>4s} {'Concept':35s} {'Predict':>8s} {'Freq':>6s} {'PR':>6s} {'Str':>6s} {'Cov':>6s} {'Chk':>5s}")
    logger.info(f"{'-'*4} {'-'*35} {'-'*8} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*5}")
    for rank, ps in enumerate(prediction_scores, 1):
        logger.info(f"{rank:4d} {ps['concept_name']:35s} {ps['prediction_score']:8.4f} {ps['frequency']:6.3f} {ps['page_rank']:6.3f} {ps['strength']:6.3f} {ps['coverage']:6.3f} {ps['chunk_count']:5d}")

    # Top predictions
    logger.info(f"\nTop 10 concepts by prediction score:")
    for ps in prediction_scores[:10]:
        logger.info(f"  {ps['concept_name']:35s} score={ps['prediction_score']:.4f} (f={ps['frequency']:.2f} pr={ps['page_rank']:.2f} s={ps['strength']:.2f} c={ps['coverage']:.2f})")

    # Bottom 10
    logger.info(f"\nBottom 10 concepts by prediction score:")
    for ps in prediction_scores[-10:]:
        logger.info(f"  {ps['concept_name']:35s} score={ps['prediction_score']:.4f}")

    # Summary stats
    scores = [ps['prediction_score'] for ps in prediction_scores]
    logger.info(f"\nSummary:")
    logger.info(f"  Count: {len(scores)}")
    logger.info(f"  Mean:  {np.mean(scores):.4f}")
    logger.info(f"  Std:   {np.std(scores):.4f}")
    logger.info(f"  Min:   {min(scores):.4f}")
    logger.info(f"  Max:   {max(scores):.4f}")

    # Concepts that should be priority reviewed (high frequency, low strength)
    priority = [ps for ps in prediction_scores
                if ps['frequency'] > 0.5 and ps['strength'] < 0.5]
    logger.info(f"\nPriority review concepts (high freq + low strength): {len(priority)}")
    for ps in priority:
        logger.info(f"  {ps['concept_name']:35s} freq={ps['frequency']:.2f} strength={ps['strength']:.2f}")

    db.close()
    return prediction_scores

if __name__ == "__main__":
    compute_prediction_scores()
