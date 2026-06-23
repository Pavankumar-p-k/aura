import logging
import uuid
from datetime import datetime, timezone
from typing import List
from sqlalchemy.orm import Session
from litellm import completion

from models import MasteryRecord, ConfusionPattern, MemoryInsight, Concept
from config import settings

logger = logging.getLogger(__name__)


class MemoryInsightGenerator:
    """Generates memory insights offline (nightly)."""

    def __init__(self, db: Session):
        self.db = db

    def generate_for_student(self, student_id: uuid.UUID) -> List[MemoryInsight]:
        insights = []

        # Review-due insights
        due_records = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.next_review_at <= datetime.now(timezone.utc),
        ).all()

        for record in due_records:
            concept = self.db.query(Concept).filter(Concept.id == record.concept_id).first()
            if not concept:
                continue

            surface = self._generate_surface_text(
                concept.name, "review_due",
                {"score": record.score, "interval_days": record.interval_days}
            )

            insight = MemoryInsight(
                id=uuid.uuid4(),
                student_id=student_id,
                concept_id=record.concept_id,
                insight_type="review_due",
                payload={
                    "mastery_score": record.score,
                    "interval_days": record.interval_days,
                    "forgetting_risk": record.forgetting_risk,
                },
                surface_text=surface,
                shown_to_student=False,
            )
            self.db.add(insight)
            insights.append(insight)

        # Confusion insights
        flagged = self.db.query(ConfusionPattern).filter(
            ConfusionPattern.student_id == student_id,
            ConfusionPattern.flagged_for_review == True,
        ).all()

        for pattern in flagged:
            concept = self.db.query(Concept).filter(Concept.id == pattern.concept_id).first()
            if not concept:
                continue

            surface = self._generate_surface_text(
                concept.name, "confusion_detected",
                {"reason": pattern.detected_reason, "failures": pattern.consecutive_failures}
            )

            insight = MemoryInsight(
                id=uuid.uuid4(),
                student_id=student_id,
                concept_id=pattern.concept_id,
                insight_type="confusion_detected",
                payload={
                    "detected_reason": pattern.detected_reason,
                    "consecutive_failures": pattern.consecutive_failures,
                },
                surface_text=surface,
                shown_to_student=False,
            )
            self.db.add(insight)
            insights.append(insight)

        self.db.commit()
        logger.info(f"Generated {len(insights)} insights for student {student_id}")
        return insights

    def _generate_surface_text(self, concept_name: str, insight_type: str, data: dict) -> str:
        prompts = {
            "review_due": (
                f"Concept: {concept_name}\n"
                f"Current mastery: {data.get('score', 0):.2f}\n"
                f"Days since last review: {data.get('interval_days', 0)}\n"
                "Generate a brief, professor-like reminder about why this concept matters."
            ),
            "confusion_detected": (
                f"Concept: {concept_name}\n"
                f"Issue: {data.get('reason', 'repeated difficulty')}\n"
                f"Failures: {data.get('failures', 0)}\n"
                "Generate a brief, encouraging message acknowledging the struggle and offering to help."
            ),
            "past_struggle": (
                f"Concept: {concept_name}\n"
                "Generate a brief note about a past learning struggle, cast as a helpful reminder."
            ),
            "milestone": (
                f"Concept: {concept_name}\n"
                "Generate a brief congratulations message for mastering this concept."
            ),
        }

        prompt = prompts.get(insight_type, prompts["review_due"])
        try:
            import httpx
            with httpx.Client(timeout=30.0) as client:
                res = client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "options": {"num_predict": 100},
                        "stream": False
                    }
                )
                res.raise_for_status()
                return res.json().get("response", "").strip()
        except Exception as e:
            logger.warning(f"Surface text generation failed: {e}")
            return f"Review due for {concept_name}. Mastery: {data.get('score', 0):.0%}."
