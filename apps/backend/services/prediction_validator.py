"""Prediction Validation Service

Explains why each concept received its prediction score.
Queries existing analytics tables and generates human-readable reasons.
"""
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from database import SessionLocal
from models import (
    Concept, ExamPaper, ExamTopicFrequency, ConceptMasterySnapshot,
    MasteryRecord, LearningEvent, ConfusionPattern, QuestionConcept, Question
)
from services.vector_service import VectorService
from qdrant_client.http import models as rest

SUBJECT_ID = uuid.UUID("00000000-0000-0000-0000-000000000000")
RID = "ad048b00-6d05-4b1b-b433-2dc8b05ca573"
MAX_FREQ_QUESTIONS = 8

# Weights (match Phase 6D)
W_FREQ = 0.35
W_PR = 0.25
W_WEAK = 0.25
W_COV = 0.15


class PredictionValidator:
    def __init__(self):
        self.db = SessionLocal()
        self.vs = VectorService()

    def close(self):
        self.db.close()

    def get_predictions(self, student_id: str, subject_id: str) -> list:
        sid = uuid.UUID(student_id)
        subj_id = uuid.UUID(subject_id)
        now = datetime.now(timezone.utc)

        # --- Load concepts ---
        concepts = self.db.query(Concept).filter(Concept.subject_id == subj_id).all()
        concept_map = {str(c.id): c for c in concepts}

        # --- 1. Topic Frequency ---
        paper = self.db.query(ExamPaper).first()
        freq_map = {}
        if paper:
            for f in self.db.query(ExamTopicFrequency).filter(
                ExamTopicFrequency.paper_id == paper.id
            ).all():
                freq_map[str(f.concept_id)] = f.frequency_count
        max_freq = max(freq_map.values()) if freq_map else 1

        # --- 2. PageRank ---
        pr_map = {}
        for c in concepts:
            if c.page_rank is not None:
                pr_map[str(c.id)] = c.page_rank
        max_pr = max(pr_map.values()) if pr_map else 1

        # --- 3. Weakness ---
        snapshots = self.db.query(ConceptMasterySnapshot).filter(
            ConceptMasterySnapshot.student_id == sid
        ).order_by(ConceptMasterySnapshot.timestamp.desc()).all()
        weak_map = {}
        seen = set()
        for s in snapshots:
            cid = str(s.concept_id)
            if cid not in seen:
                seen.add(cid)
                weak_map[cid] = 1.0 - s.score

        # --- 4. Coverage ---
        qdrant_counts = defaultdict(int)
        total_chunks = 0
        off = None
        while True:
            result = self.vs.qdrant.scroll("aura_resources", limit=500, offset=off,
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

        # --- 5. SM-2 / MasteryRecord details ---
        mastery_map = {}
        for mr in self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == sid
        ).all():
            mastery_map[str(mr.concept_id)] = mr

        # --- 6. ConfusionPatterns ---
        conf_map = {}
        for cp in self.db.query(ConfusionPattern).filter(
            ConfusionPattern.student_id == sid
        ).all():
            conf_map[str(cp.concept_id)] = cp

        # --- 7. LearningEvent quiz stats ---
        events = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == sid,
        ).all()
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

        # --- 8. Question frequency (raw count from exam_questions) ---
        qc_rows = self.db.query(
            QuestionConcept.concept_id,
            QuestionConcept.question_id
        ).all()
        exam_question_counts = defaultdict(int)
        for qc in qc_rows:
            exam_question_counts[str(qc.concept_id)] += 1
        max_eq = max(exam_question_counts.values()) if exam_question_counts else 1

        # --- Build prediction for each concept ---
        predictions = []
        for c in concepts:
            cid = str(c.id)
            nm = c.name

            raw_freq = freq_map.get(cid, 0)
            freq_norm = raw_freq / max_freq if max_freq else 0

            raw_pr = pr_map.get(cid, 0)
            pr_norm = raw_pr / max_pr if max_pr else 0

            weak = weak_map.get(cid, 0.5)
            strength = 1.0 - weak

            cov = qdrant_counts.get(cid, 0) / total_chunks if total_chunks else 0

            score = W_FREQ * freq_norm + W_PR * pr_norm + W_WEAK * strength + W_COV * cov

            # --- Generate reasons ---
            reasons = []
            mr = mastery_map.get(cid)

            # Exam frequency reason (from question_concepts links, not combined score)
            exam_q_count = exam_question_counts.get(cid, 0)
            if exam_q_count > 0:
                pct = int(100 * exam_q_count / max_eq) if max_eq else 0
                reasons.append({
                    "factor": "exam_frequency",
                    "label": "Exam Frequency",
                    "detail": f"Appears in {exam_q_count} exam question(s) ({pct}% of tagged questions)",
                    "weight": "positive" if freq_norm > 0.5 else "neutral",
                    "value": round(exam_q_count / max_eq if max_eq else 0, 2),
                })

            # PageRank reason
            pr_label = "Top 5" if pr_norm > 0.5 else "Moderate" if pr_norm > 0.2 else "Low"
            reasons.append({
                "factor": "graph_importance",
                "label": "Graph Importance",
                "detail": f"{pr_label} PageRank concept ({raw_pr:.1f})",
                "weight": "positive" if pr_norm > 0.5 else "neutral",
                "value": round(pr_norm, 2),
            })

            # Weakness reasons
            if mr:
                if mr.score is not None and mr.score < 0.5:
                    reasons.append({
                        "factor": "low_mastery",
                        "label": "Low Mastery",
                        "detail": f"Student mastery below 50% ({mr.score:.0%})",
                        "weight": "negative",
                        "value": round(1.0 - mr.score, 2),
                    })
                if mr.forgetting_risk and mr.forgetting_risk > 0.5:
                    reasons.append({
                        "factor": "forgetting_risk",
                        "label": "Forgetting Risk",
                        "detail": f"High forgetting risk ({mr.forgetting_risk:.0%})",
                        "weight": "negative",
                        "value": round(mr.forgetting_risk, 2),
                    })

            qs = quiz_stats.get(cid, {})
            if qs.get("last_review"):
                days_since = (now - qs["last_review"]).total_seconds() / 86400
                if days_since > 7:
                    reasons.append({
                        "factor": "stale_review",
                        "label": "Stale Review",
                        "detail": f"Not reviewed in {int(days_since)} days",
                        "weight": "negative",
                        "value": round(min(days_since / 30, 1.0), 2),
                    })
                elif days_since <= 1:
                    reasons.append({
                        "factor": "recent_review",
                        "label": "Recently Reviewed",
                        "detail": f"Reviewed {int(days_since)} day(s) ago",
                        "weight": "positive",
                        "value": round(1.0 - min(days_since / 30, 1.0), 2),
                    })

            if qs.get("failed", 0) > 0:
                total_q = qs["passed"] + qs["failed"]
                fail_rate = qs["failed"] / total_q if total_q > 0 else 0
                if fail_rate > 0.5:
                    reasons.append({
                        "factor": "quiz_struggle",
                        "label": "Quiz Struggles",
                        "detail": f"Failed {qs['failed']}/{total_q} quiz attempts",
                        "weight": "negative",
                        "value": round(fail_rate, 2),
                    })

            cp = conf_map.get(cid)
            if cp and cp.flagged_for_review:
                reasons.append({
                    "factor": "confusion_flagged",
                    "label": "Confusion Detected",
                    "detail": "System flagged confusion pattern — needs review",
                    "weight": "negative",
                    "value": 1.0,
                })

            # Coverage reason
            chunk_cnt = qdrant_counts.get(cid, 0)
            if chunk_cnt > 10:
                reasons.append({
                    "factor": "material_coverage",
                    "label": "Material Coverage",
                    "detail": f"Covers {chunk_cnt} study chunks ({100*cov:.0f}% of material)",
                    "weight": "positive",
                    "value": round(cov, 2),
                })

            predictions.append({
                "concept_id": cid,
                "concept_name": nm,
                "score": round(score, 4),
                "frequency": round(freq_norm, 4),
                "pagerank": round(pr_norm, 4),
                "weakness": round(weak, 4),
                "strength": round(strength, 4),
                "coverage": round(cov, 4),
                "chunk_count": qdrant_counts.get(cid, 0),
                "exam_question_count": exam_q_count,
                "mastery_score": round(mr.score, 4) if mr else None,
                "forgetting_risk": round(mr.forgetting_risk, 4) if mr and mr.forgetting_risk else None,
                "last_reviewed": str(qs.get("last_review")) if qs.get("last_review") else None,
                "quiz_passed": qs.get("passed", 0),
                "quiz_failed": qs.get("failed", 0),
                "confusion_flagged": cp.flagged_for_review if cp else False,
                "reasons": reasons,
            })

        predictions.sort(key=lambda x: -x["score"])
        return predictions

    def get_prediction_detail(self, student_id: str, subject_id: str, concept_id: str) -> dict:
        all_preds = self.get_predictions(student_id, subject_id)
        for p in all_preds:
            if p["concept_id"] == concept_id:
                return p
        return {"error": "Concept not found"}
