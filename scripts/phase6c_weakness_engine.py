"""Phase 6C — Weakness Detection Engine (SM-2)

Computes per-concept weakness scores from:
  - MasteryRecord SM-2 params (score, easiness_factor, forgetting_risk)
  - LearningEvent logs (quiz pass/fail ratios)
  - ConfusionPattern (consecutive failures, flagged)
  - Recency of last review

Stores weakness scores for use in Phase 6D Prediction Score.
"""
import sys, os, uuid
from datetime import datetime, timezone, timedelta
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'apps/backend'))
import logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

import numpy as np
from database import SessionLocal
from models import Concept, MasteryRecord, LearningEvent, ConfusionPattern, ConceptMasterySnapshot

STUDENT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

# Weights for weakness sub-scores
W_SM2_SCORE = 0.30    # MasteryRecord score (inverted)
W_QUIZ_RATIO = 0.20   # Pass/fail ratio from events
W_CONFUSION = 0.20    # ConfusionPattern state
W_RECENCY = 0.15      # Days since last review
W_FORGETTING = 0.15   # SM-2 forgetting risk

DEFAULT_WEAKNESS = 0.5  # For concepts with zero interaction data
HIGH_WEAKNESS_THRESHOLD = 0.7

def compute_weakness():
    """Compute weakness scores for all concepts and persist to snapshots."""
    db = SessionLocal()
    now = datetime.now(timezone.utc)

    # ------------------------------------------------------------------
    # 1. Load all concepts for this subject
    # ------------------------------------------------------------------
    concepts = db.query(Concept).filter(Concept.subject_id == SUBJECT_ID).all()
    concept_names = {str(c.id): c.name for c in concepts}
    logger.info(f"Loaded {len(concepts)} concepts")

    # ------------------------------------------------------------------
    # 2. Load MasteryRecords (SM-2)
    # ------------------------------------------------------------------
    mastery_map = {}
    records = db.query(MasteryRecord).filter(MasteryRecord.student_id == STUDENT_ID).all()
    for r in records:
        mastery_map[str(r.concept_id)] = r
    logger.info(f"MasteryRecords: {len(mastery_map)}")

    # ------------------------------------------------------------------
    # 3. Load LearningEvent quiz stats
    # ------------------------------------------------------------------
    events = db.query(LearningEvent).filter(
        LearningEvent.student_id == STUDENT_ID,
    ).all()

    # Per-concept: count passes, failures, reviews
    quiz_stats = defaultdict(lambda: {"passed": 0, "failed": 0, "reviewed": 0, "last_review": None})
    for e in events:
        cid = str(e.concept_id) if e.concept_id else None
        if not cid:
            continue
        if e.event_type == "quiz_passed":
            quiz_stats[cid]["passed"] += 1
        elif e.event_type == "quiz_failed":
            quiz_stats[cid]["failed"] += 1
        elif e.event_type == "concept_reviewed":
            quiz_stats[cid]["reviewed"] += 1
            if e.occurred_at and (quiz_stats[cid]["last_review"] is None or e.occurred_at > quiz_stats[cid]["last_review"]):
                quiz_stats[cid]["last_review"] = e.occurred_at

    # Also check for question_asked events as exposure
    for e in events:
        cid = str(e.concept_id) if e.concept_id else None
        if not cid or cid not in quiz_stats:
            continue
        if e.event_type == "question_asked" and e.score is not None:
            if e.score >= 0.5:
                quiz_stats[cid]["passed"] += 1
            else:
                quiz_stats[cid]["failed"] += 1

    logger.info(f"Quiz stats for {len(quiz_stats)} concepts")

    # ------------------------------------------------------------------
    # 4. Load ConfusionPatterns
    # ------------------------------------------------------------------
    confusion_map = {}
    patterns = db.query(ConfusionPattern).filter(ConfusionPattern.student_id == STUDENT_ID).all()
    for p in patterns:
        confusion_map[str(p.concept_id)] = p
    logger.info(f"Confusion patterns: {len(confusion_map)}")

    # ------------------------------------------------------------------
    # 5. Compute weakness per concept
    # ------------------------------------------------------------------
    weakness_scores = []

    # Track snapshot data
    snapshots_to_create = []

    for c in concepts:
        cid = str(c.id)
        explanations = []

        # --- SM-2 score weakness (inverted) ---
        mr = mastery_map.get(cid)
        sm2_weakness = 0.5  # default if no SM-2 data
        if mr and mr.score is not None:
            # score is 0-1 (1 = good), invert it
            sm2_weakness = 1.0 - mr.score
            explanations.append(f"SM2={mr.score:.2f}→weak={sm2_weakness:.2f}")

        # --- Quiz ratio weakness ---
        qs = quiz_stats.get(cid, {"passed": 0, "failed": 0})
        total_quiz = qs["passed"] + qs["failed"]
        quiz_weakness = 0.5
        if total_quiz > 0:
            fail_rate = qs["failed"] / total_quiz
            quiz_weakness = fail_rate
            explanations.append(f"quiz={qs['passed']}p/{qs['failed']}f→weak={quiz_weakness:.2f}")

        # --- Confusion weakness ---
        cp = confusion_map.get(cid)
        confusion_weakness = 0.0
        if cp:
            if cp.flagged_for_review:
                confusion_weakness = 1.0
            else:
                confusion_weakness = min(cp.consecutive_failures / 5, 1.0)
            if confusion_weakness > 0:
                explanations.append(f"confusion=(failures={cp.consecutive_failures},flagged={cp.flagged_for_review})→weak={confusion_weakness:.2f}")

        # --- Recency weakness ---
        last_review = qs.get("last_review") or (mr.last_reviewed_at if mr else None)
        recency_weakness = 0.5  # unknown
        if last_review:
            days_since = (now - last_review).total_seconds() / 86400
            # Decay: more days = more weak, peaks at 30 days
            recency_weakness = min(days_since / 30, 1.0)
            explanations.append(f"last_review={days_since:.0f}d→weak={recency_weakness:.2f}")
        else:
            explanations.append("never_reviewed→weak=0.50")

        # --- Forgetting risk ---
        forgetting_weakness = 0.5
        if mr and mr.forgetting_risk is not None:
            forgetting_weakness = mr.forgetting_risk
            explanations.append(f"forget_risk={mr.forgetting_risk:.2f}→weak={forgetting_weakness:.2f}")

        # --- Combined weakness ---
        combined = (
            W_SM2_SCORE * sm2_weakness +
            W_QUIZ_RATIO * quiz_weakness +
            W_CONFUSION * confusion_weakness +
            W_RECENCY * recency_weakness +
            W_FORGETTING * forgetting_weakness
        )

        weakness_scores.append({
            "concept_id": cid,
            "concept_name": c.name,
            "weakness": round(combined, 4),
            "sm2_weakness": round(sm2_weakness, 4),
            "quiz_weakness": round(quiz_weakness, 4),
            "confusion_weakness": round(confusion_weakness, 4),
            "recency_weakness": round(recency_weakness, 4),
            "forgetting_weakness": round(forgetting_weakness, 4),
            "quiz_count": total_quiz,
            "explanations": "; ".join(explanations),
        })

        # Create snapshot record
        snapshots_to_create.append(ConceptMasterySnapshot(
            id=uuid.uuid4(),
            student_id=STUDENT_ID,
            concept_id=c.id,
            score=1.0 - combined,  # invert: 1 = strong, 0 = weak
        ))

    weakness_scores.sort(key=lambda x: -x["weakness"])

    # ------------------------------------------------------------------
    # 6. Persist snapshots
    # ------------------------------------------------------------------
    # Clear old snapshots for this student (keep last 30 days of history)
    # We'll just add new ones
    for snap in snapshots_to_create:
        db.add(snap)
    db.commit()
    logger.info(f"Created {len(snapshots_to_create)} mastery snapshots")

    # ------------------------------------------------------------------
    # 7. Report
    # ------------------------------------------------------------------
    logger.info(f"\n{'='*70}")
    logger.info(f"WEAKNESS DETECTION REPORT")
    logger.info(f"{'='*70}")
    logger.info(f"{'Rank':>4s} {'Concept':35s} {'Weak':>6s} {'SM2':>6s} {'Quiz':>6s} {'Conf':>6s} {'Rec':>6s} {'Frg':>6s} {'Q':>4s}")
    logger.info(f"{'-'*4} {'-'*35} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*6} {'-'*4}")
    for rank, ws in enumerate(weakness_scores, 1):
        logger.info(f"{rank:4d} {ws['concept_name']:35s} {ws['weakness']:6.3f} {ws['sm2_weakness']:6.3f} {ws['quiz_weakness']:6.3f} {ws['confusion_weakness']:6.3f} {ws['recency_weakness']:6.3f} {ws['forgetting_weakness']:6.3f} {ws['quiz_count']:4d}")

    # Top weak concepts
    weak_concepts = [ws for ws in weakness_scores if ws['weakness'] >= HIGH_WEAKNESS_THRESHOLD]
    strong_concepts = [ws for ws in weakness_scores if ws['weakness'] <= 0.3]

    logger.info(f"\nHigh weakness (need review) >= {HIGH_WEAKNESS_THRESHOLD}: {len(weak_concepts)}")
    for ws in weak_concepts[:10]:
        logger.info(f"  {ws['concept_name']:35s} weakness={ws['weakness']:.3f} [{ws['explanations']}]")

    logger.info(f"\nLow weakness (strong) <= 0.3: {len(strong_concepts)}")
    for ws in strong_concepts[:10]:
        logger.info(f"  {ws['concept_name']:35s} weakness={ws['weakness']:.3f}")

    # Summary
    avg_weak = np.mean([ws['weakness'] for ws in weakness_scores])
    logger.info(f"\nAverage weakness: {avg_weak:.3f}")
    logger.info(f"Concepts with data: {sum(1 for ws in weakness_scores if ws['quiz_count'] > 0 or ws['sm2_weakness'] < 0.5)}/{len(weakness_scores)}")

    db.close()
    return weakness_scores

if __name__ == "__main__":
    compute_weakness()
