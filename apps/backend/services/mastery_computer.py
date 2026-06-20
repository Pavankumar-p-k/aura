import logging
import uuid
import math
from datetime import datetime, timezone, timedelta
from typing import Optional
from sqlalchemy.orm import Session

from models import MasteryRecord

logger = logging.getLogger(__name__)


class MasteryComputer:
    """SM-2 spaced repetition algorithm for mastery tracking."""

    def __init__(self, db: Session):
        self.db = db

    def update(
        self,
        student_id: uuid.UUID,
        concept_id: uuid.UUID,
        event_type: str,
        score: Optional[float] = None,
    ) -> MasteryRecord:
        record = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.concept_id == concept_id,
        ).first()

        if not record:
            record = MasteryRecord(
                id=uuid.uuid4(),
                student_id=student_id,
                concept_id=concept_id,
                score=0.0,
                quiz_count=0,
                failure_count=0,
                easiness_factor=2.5,
                interval_days=1,
                total_review_count=0,
            )
            self.db.add(record)

        is_failure = event_type in ("quiz_failed", "confusion_flagged")
        is_review = event_type in ("concept_reviewed", "question_asked", "quiz_passed")

        if is_failure:
            record.failure_count = (record.failure_count or 0) + 1
            record.total_review_count = (record.total_review_count or 0) + 1
            self._apply_sm2_failure(record)
        elif is_review and score is not None:
            record.quiz_count = (record.quiz_count or 0) + 1
            record.total_review_count = (record.total_review_count or 0) + 1
            self._apply_sm2(record, score)

        if is_failure or is_review:
            record.last_reviewed_at = datetime.now(timezone.utc)

        record.score = self._compute_mastery_score(record)
        record.forgetting_risk = self._compute_forgetting_risk(record)

        self.db.commit()
        return record

    def _apply_sm2(self, record: MasteryRecord, quality: float):
        quality = max(0.0, min(1.0, quality))
        q = quality * 5.0

        new_ef = record.easiness_factor + (0.1 - (5.0 - q) * (0.08 + (5.0 - q) * 0.02))
        record.easiness_factor = max(1.3, new_ef)

        if q >= 3.0:
            if record.total_review_count == 1:
                record.interval_days = 1
            elif record.total_review_count == 2:
                record.interval_days = 6
            else:
                record.interval_days = round(record.interval_days * record.easiness_factor)
        else:
            record.interval_days = 1

        record.next_review_at = datetime.now(timezone.utc) + timedelta(days=record.interval_days)

    def _apply_sm2_failure(self, record: MasteryRecord):
        record.interval_days = 1
        record.next_review_at = datetime.now(timezone.utc) + timedelta(days=1)

    def _compute_mastery_score(self, record: MasteryRecord) -> float:
        total = (record.quiz_count or 0) + (record.failure_count or 0)
        if total == 0:
            return 0.0
        ratio = (record.quiz_count or 0) / total

        if record.last_reviewed_at:
            days_since = (datetime.now(timezone.utc) - record.last_reviewed_at).days
            recency = max(0.0, 1.0 - days_since / 30.0)
        else:
            recency = 0.0

        return round((ratio * 0.6 + recency * 0.4), 4)

    def _compute_forgetting_risk(self, record: MasteryRecord) -> float:
        if not record.last_reviewed_at or not record.next_review_at:
            return 0.0
        now = datetime.now(timezone.utc)
        if now >= record.next_review_at:
            elapsed = (now - record.next_review_at).days
            return min(1.0, elapsed / (record.interval_days or 1))
        return 0.0
