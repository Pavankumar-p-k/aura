import logging
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict
from sqlalchemy.orm import Session

from models import LearningEvent
from services.vector_service import VectorService

logger = logging.getLogger(__name__)


class EventLogger:
    """Non-blocking event logger."""

    def __init__(self, db: Session):
        self.db = db

    async def resolve_concept_id(self, question_text: str, subject_id: str) -> Optional[uuid.UUID]:
        """Search Qdrant for the question's topic and return matching concept_id."""
        try:
            vs = VectorService()
            vectors = await vs.get_embeddings([question_text])
            results = vs.search_chunks(vectors[0], subject_id, limit=3)
            for r in results:
                raw = (r.payload or {}).get("concept_id", "")
                if raw and raw.strip():
                    try:
                        return uuid.UUID(raw)
                    except ValueError:
                        continue
            logger.debug("No concept_id found in top Qdrant results")
            return None
        except Exception as e:
            logger.debug(f"resolve_concept_id failed (non-critical): {e}")
            return None

    def log(
        self,
        student_id: uuid.UUID,
        event_type: str,
        concept_id: Optional[uuid.UUID] = None,
        subject_id: Optional[uuid.UUID] = None,
        duration_seconds: Optional[float] = None,
        metadata: Optional[Dict] = None,
    ) -> LearningEvent:
        event = LearningEvent(
            id=uuid.uuid4(),
            student_id=student_id,
            subject_id=subject_id,
            concept_id=concept_id,
            event_type=event_type,
            duration_seconds=duration_seconds,
            metadata_=metadata or {},
            occurred_at=datetime.now(timezone.utc),
        )
        self.db.add(event)
        self.db.commit()
        logger.info(f"Event logged: {event_type} for student={student_id} concept={concept_id}")
        return event
