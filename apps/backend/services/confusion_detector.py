import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional
from sqlalchemy.orm import Session

from models import LearningEvent, ConfusionPattern

logger = logging.getLogger(__name__)


class ConfusionDetector:
    """Detects confusion patterns from learning events."""

    FAILURE_THRESHOLD = 3
    FAILURE_WINDOW_DAYS = 7
    REPEATED_QUESTION_THRESHOLD = 5

    def __init__(self, db: Session):
        self.db = db

    def detect(self, student_id: uuid.UUID, concept_id: uuid.UUID) -> Optional[ConfusionPattern]:
        now = datetime.now(timezone.utc)

        # Check: 3+ quiz_failed in 7 days on same concept
        window_start = now - timedelta(days=self.FAILURE_WINDOW_DAYS)
        recent_failures = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
            LearningEvent.concept_id == concept_id,
            LearningEvent.event_type == "quiz_failed",
            LearningEvent.occurred_at >= window_start,
        ).count()

        if recent_failures >= self.FAILURE_THRESHOLD:
            return self._upsert_pattern(
                student_id, concept_id, recent_failures,
                f"{recent_failures} quiz failures in {self.FAILURE_WINDOW_DAYS} days"
            )

        # Check: 5+ question_asked on same concept without quiz_passed
        asked_count = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
            LearningEvent.concept_id == concept_id,
            LearningEvent.event_type == "question_asked",
        ).count()

        passed_count = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
            LearningEvent.concept_id == concept_id,
            LearningEvent.event_type == "quiz_passed",
        ).count()

        if asked_count >= self.REPEATED_QUESTION_THRESHOLD and passed_count == 0:
            return self._upsert_pattern(
                student_id, concept_id, recent_failures,
                f"Asked about concept {asked_count}x without passing a quiz"
            )

        return None

    def _upsert_pattern(
        self, student_id: uuid.UUID, concept_id: uuid.UUID,
        failures: int, reason: str
    ) -> ConfusionPattern:
        pattern = self.db.query(ConfusionPattern).filter(
            ConfusionPattern.student_id == student_id,
            ConfusionPattern.concept_id == concept_id,
        ).first()

        if not pattern:
            pattern = ConfusionPattern(
                id=uuid.uuid4(),
                student_id=student_id,
                concept_id=concept_id,
            )
            self.db.add(pattern)

        pattern.consecutive_failures = failures
        pattern.flagged_for_review = True
        pattern.detected_reason = reason
        pattern.last_seen_at = datetime.now(timezone.utc)
        self.db.commit()
        logger.info(f"Confusion pattern detected: {reason}")
        return pattern
