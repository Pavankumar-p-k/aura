import logging
import uuid
from datetime import datetime, timezone
from typing import Optional, Dict
from sqlalchemy.orm import Session

from models import LearningEvent
from .vector_service import VectorService

logger = logging.getLogger(__name__)


class EventLogger:
    """Non-blocking event logger with Qdrant concept lookup."""

    def __init__(self, db: Session):
        self.db = db
        self.vector_service = VectorService()

    async def resolve_concept_id(self, question_text: str, subject_id: str) -> Optional[uuid.UUID]:
        try:
            query_vectors = await self.vector_service.get_embeddings([question_text])
            query_vector = query_vectors[0]
            results = self.vector_service.search_chunks(query_vector, subject_id, limit=1)
            if results:
                return uuid.UUID(results[0].payload.get("concept_id", ""))
        except Exception as e:
            logger.debug(f"Qdrant concept lookup failed (non-critical): {e}")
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
