"""Learning Orchestrator — Phase 6F.5

Decision engine that consumes all prior analytics stages
and outputs the single next best action for a student.

Input:  student_id, subject_id
Output: {"next_concept", "why", "action", "estimated_minutes",
         "sub_scores", "reason_chain"}
"""
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from database import SessionLocal
from models import (
    Concept, ExamPaper, ExamTopicFrequency, ConceptMasterySnapshot,
    MasteryRecord, LearningEvent, ConfusionPattern,
    GraphVersion, ConceptDependency,
    Subject,
)


SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")

# Weights (same as Phase 6D)
W_FREQ = 0.35
W_PR = 0.25
W_WEAK = 0.25
W_COV = 0.15

# Minutes per chunk for time estimation
MIN_PER_CHUNK = 2      # 2 min per study chunk
MIN_PER_REVIEW = 5     # 5 min for a spaced repetition review
MIN_PER_QUIZ = 10      # 10 min for a quiz

# Decay: how many days without review before a concept needs review
STALE_DAYS = 3


class LearningOrchestrator:
    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def _get_chunk_counts(self, subject_id: uuid.UUID) -> dict:
        """Get chunk counts from Concept.chunk_count field (no Qdrant dependency)."""
        concepts = self.db.query(Concept).filter(Concept.subject_id == subject_id).all()
        return {str(c.id): (c.chunk_count or 0) for c in concepts}

    def get_next_action(self, student_id: str, subject_id: str) -> dict:
        sid = uuid.UUID(student_id)
        subj_id = uuid.UUID(subject_id)
        now = datetime.now(timezone.utc)

        # --- Load concepts ---
        concepts = self.db.query(Concept).filter(Concept.subject_id == subj_id).all()
        concept_map = {str(c.id): c for c in concepts}
        concept_by_name = {c.name: str(c.id) for c in concepts}

        # --- 1. Prediction scores ---
        predictions = self._get_predictions(sid, subj_id)
        pred_map = {p["concept_id"]: p for p in predictions}

        # --- 2. SM-2 MasteryRecords ---
        records = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == sid
        ).all()
        mastery_map = {}
        for r in records:
            mastery_map[str(r.concept_id)] = r

        # --- 3. Review history from LearningEvents ---
        events = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == sid,
        ).all()
        last_review_map = {}
        review_count_map = defaultdict(int)
        quiz_fail_map = defaultdict(int)
        quiz_pass_map = defaultdict(int)
        for e in events:
            cid = str(e.concept_id) if e.concept_id else None
            if not cid:
                continue
            if e.event_type == "concept_reviewed":
                review_count_map[cid] += 1
                if e.occurred_at and (cid not in last_review_map or e.occurred_at > last_review_map[cid]):
                    last_review_map[cid] = e.occurred_at
            elif e.event_type == "quiz_failed":
                quiz_fail_map[cid] += 1
            elif e.event_type == "quiz_passed":
                quiz_pass_map[cid] += 1

        # --- 4. Graph edges (co-occurrence) ---
        gv = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subj_id
        ).order_by(GraphVersion.version_number.desc()).first()
        adjacency = defaultdict(set)
        if gv:
            deps = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == gv.id
            ).all()
            for d in deps:
                fid = str(d.from_concept_id)
                tid = str(d.to_concept_id)
                adjacency[fid].add(tid)

        # --- 5. Decision logic ---
        candidates = []

        for c in concepts:
            cid = str(c.id)
            pred = pred_map.get(cid)
            mr = mastery_map.get(cid)

            prediction_score = pred["score"] if pred else 0.5
            mastery = mr.score if mr and mr.score is not None else 0.5
            forgetting_risk = mr.forgetting_risk if mr and mr.forgetting_risk is not None else 0.5
            next_review = mr.next_review_at if mr else None
            last_review = last_review_map.get(cid)
            review_count = review_count_map.get(cid, 0)
            quiz_fails = quiz_fail_map.get(cid, 0)
            quiz_passes = quiz_pass_map.get(cid, 0)
            total_quiz = quiz_fails + quiz_passes
            fail_rate = quiz_fails / total_quiz if total_quiz > 0 else 0
            chunk_count = pred["chunk_count"] if pred else 0
            has_mastery_record = mr is not None

            # --- Determine priority score and action type ---

            # Factor A: SM-2 due now (highest priority)
            if next_review and next_review <= now:
                priority = 1.0 + prediction_score  # exceeds all other priorities
                action = "review"
                why = f"SM-2 spaced repetition due — last reviewed {last_review.strftime('%b %d') if last_review else 'never'}"

            # Factor B: Stale (not reviewed in STALE_DAYS days)
            elif last_review and (now - last_review).total_seconds() / 86400 > STALE_DAYS:
                days_since = (now - last_review).total_seconds() / 86400
                priority = 0.8 + prediction_score * 0.15
                action = "review"
                why = f"Not reviewed in {int(days_since)} days — stale concept needs reinforcement"

            # Factor C: High exam probability + low mastery
            elif prediction_score > 0.5 and mastery < 0.5:
                priority = 0.7 + (1.0 - mastery) * 0.2
                action = "study"
                why = f"High exam probability ({prediction_score:.0%}) + low mastery ({mastery:.0%})"

            # Factor D: High forgetting risk
            elif forgetting_risk > 0.7 and has_mastery_record:
                priority = 0.6 + forgetting_risk * 0.2
                action = "review"
                why = f"High forgetting risk ({forgetting_risk:.0%}) — memory decaying"

            # Factor E: Struggling with quizzes
            elif total_quiz >= 2 and fail_rate > 0.5:
                priority = 0.5 + fail_rate * 0.3
                action = "quiz"
                why = f"Failed {quiz_fails}/{total_quiz} quiz attempts ({fail_rate:.0%} failure rate)"

            # Factor F: Never reviewed, high prediction score
            elif last_review is None and prediction_score > 0.4:
                priority = 0.4 + prediction_score * 0.3
                action = "study"
                why = f"Never reviewed — prediction score {prediction_score:.0%} suggests high exam relevance"

            # Factor G: Default — rank by prediction score × inverse mastery
            else:
                priority = prediction_score * (1.0 - mastery)
                action = "study"
                why = f"Study priority: prediction={prediction_score:.0%} mastery={mastery:.0%}"

            # --- Estimated time ---
            if action == "review":
                est_min = max(MIN_PER_REVIEW, chunk_count * MIN_PER_CHUNK * 0.3)
            elif action == "quiz":
                est_min = MIN_PER_QUIZ
            elif action == "study":
                est_min = max(10, chunk_count * MIN_PER_CHUNK)
            else:
                est_min = 15

            # --- Reason chain ---
            reason_chain = []
            if prediction_score > 0.5:
                reason_chain.append(f"Exam probability {prediction_score:.0%}")
            if mastery < 0.5:
                reason_chain.append(f"Mastery {mastery:.0%}")
            if forgetting_risk > 0.5:
                reason_chain.append(f"Forgetting risk {forgetting_risk:.0%}")
            if last_review:
                days_since = (now - last_review).total_seconds() / 86400
                reason_chain.append(f"Last reviewed {int(days_since)}d ago")
            if total_quiz > 0:
                reason_chain.append(f"Quiz {quiz_passes}p/{quiz_fails}f")

            candidates.append({
                "concept_id": cid,
                "concept_name": c.name,
                "prediction_score": round(prediction_score, 4),
                "mastery": round(mastery, 4),
                "forgetting_risk": round(forgetting_risk, 4),
                "priority": round(priority, 4),
                "action": action,
                "estimated_minutes": est_min,
                "chunk_count": chunk_count,
                "why": why,
                "reason_chain": reason_chain,
                "next_review_due": next_review.isoformat() if next_review else None,
                "last_reviewed": last_review.isoformat() if last_review else None,
                "has_mastery_record": has_mastery_record,
            })

        # Sort by priority descending
        candidates.sort(key=lambda x: -x["priority"])

        # --- Prerequisite awareness (add to top candidates) ---
        top_cid = candidates[0]["concept_id"] if candidates else None
        if top_cid and top_cid in adjacency:
            neighbors = adjacency[top_cid]
            for nid in neighbors:
                for c in candidates:
                    if c["concept_id"] == nid and c["mastery"] < 0.4:
                        # Prerequisite is weak — surface it
                        c["priority"] = max(c["priority"], 0.75)
                        c["action"] = "explore"
                        c["why"] = f"Prerequisite for {candidates[0]['concept_name']} — weak mastery ({c['mastery']:.0%})"

        # Re-sort
        candidates.sort(key=lambda x: -x["priority"])

        top = candidates[0] if candidates else None

        # --- Build output ---
        return {
            "next_concept": top["concept_name"] if top else None,
            "concept_id": top["concept_id"] if top else None,
            "action": top["action"] if top else None,
            "estimated_minutes": top["estimated_minutes"] if top else None,
            "priority_score": top["priority"] if top else None,
            "why": top["why"] if top else None,
            "reason_chain": top["reason_chain"] if top else [],
            "sub_scores": {
                "prediction_score": top["prediction_score"] if top else None,
                "mastery": top["mastery"] if top else None,
                "forgetting_risk": top["forgetting_risk"] if top else None,
            } if top else {},
            "top_5_candidates": [
                {
                    "concept_name": c["concept_name"],
                    "action": c["action"],
                    "priority": c["priority"],
                    "estimated_minutes": c["estimated_minutes"],
                    "why": c["why"],
                }
                for c in candidates[:5]
            ] if candidates else [],
            "concepts_with_data": len([c for c in candidates if c["has_mastery_record"]]),
            "total_concepts": len(candidates),
        }

    def _get_predictions(self, student_id: uuid.UUID, subject_id: uuid.UUID) -> list:
        """Inline prediction computation (same formula as Phase 6D)."""
        now = datetime.now(timezone.utc)
        concepts = self.db.query(Concept).filter(Concept.subject_id == subject_id).all()

        # Frequency
        paper = self.db.query(ExamPaper).first()
        freq_map = {}
        if paper:
            for f in self.db.query(ExamTopicFrequency).filter(
                ExamTopicFrequency.paper_id == paper.id
            ).all():
                freq_map[str(f.concept_id)] = f.frequency_count
        max_freq = max(freq_map.values()) if freq_map else 1

        # PageRank
        pr_map = {}
        for c in concepts:
            if c.page_rank is not None:
                pr_map[str(c.id)] = c.page_rank
        max_pr = max(pr_map.values()) if pr_map else 1

        # Weakness from snapshots
        snapshots = self.db.query(ConceptMasterySnapshot).filter(
            ConceptMasterySnapshot.student_id == student_id
        ).order_by(ConceptMasterySnapshot.timestamp.desc()).all()
        weak_map = {}
        seen = set()
        for s in snapshots:
            cid = str(s.concept_id)
            if cid not in seen:
                seen.add(cid)
                weak_map[cid] = 1.0 - s.score

        # Coverage (from Concept.chunk_count, no Qdrant dependency)
        chunk_counts = self._get_chunk_counts(subject_id)
        total_chunks = sum(chunk_counts.values())

        results = []
        for c in concepts:
            cid = str(c.id)
            freq_norm = freq_map.get(cid, 0) / max_freq if max_freq else 0
            pr_norm = pr_map.get(cid, 0) / max_pr if max_pr else 0
            weak = weak_map.get(cid, 0.5)
            strength = 1.0 - weak
            cov = chunk_counts.get(cid, 0) / total_chunks if total_chunks else 0
            score = W_FREQ * freq_norm + W_PR * pr_norm + W_WEAK * strength + W_COV * cov

            results.append({
                "concept_id": cid,
                "concept_name": c.name,
                "score": round(score, 4),
                "chunk_count": chunk_counts.get(cid, 0),
            })

        return results
