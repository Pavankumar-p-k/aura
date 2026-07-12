from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from pydantic import BaseModel
import uuid
from typing import Optional, List
from datetime import datetime, timezone, timedelta

from database import get_db
from models import MasteryRecord, MemoryInsight, ConfusionPattern, LearningEvent, Concept, Student
from services.event_logger import EventLogger
from services.mastery_computer import MasteryComputer
from services.confusion_detector import ConfusionDetector
from services.memory_insight_generator import MemoryInsightGenerator

router = APIRouter(prefix="/api/memory", tags=["memory"])


@router.get("/students")
async def list_students(db: Session = Depends(get_db)):
    students = db.query(Student).order_by(Student.name).all()
    return [
        {"id": str(s.id), "name": s.name, "email": s.email}
        for s in students
    ]


class EventCreate(BaseModel):
    student_id: uuid.UUID
    event_type: str
    concept_id: Optional[uuid.UUID] = None
    subject_id: Optional[uuid.UUID] = None
    duration_seconds: Optional[float] = None
    score: Optional[float] = None
    metadata: Optional[dict] = None


@router.get("/review-queue")
async def review_queue(student_id: uuid.UUID, db: Session = Depends(get_db)):
    records = db.query(MasteryRecord).filter(
        MasteryRecord.student_id == student_id,
        MasteryRecord.next_review_at <= datetime.now(timezone.utc),
    ).order_by(MasteryRecord.next_review_at.asc()).limit(20).all()

    result = []
    for r in records:
        concept = db.query(Concept).filter(Concept.id == r.concept_id).first()
        result.append({
            "concept_id": str(r.concept_id),
            "concept_name": concept.name if concept else "Unknown",
            "mastery_score": r.score,
            "easiness_factor": r.easiness_factor,
            "interval_days": r.interval_days,
            "next_review_at": r.next_review_at.isoformat() if r.next_review_at else None,
            "forgetting_risk": r.forgetting_risk,
        })
    return result


@router.get("/insights")
async def get_insights(student_id: uuid.UUID, db: Session = Depends(get_db)):
    insights = db.query(MemoryInsight).filter(
        MemoryInsight.student_id == student_id,
        MemoryInsight.shown_to_student == False,
    ).order_by(MemoryInsight.generated_at.desc()).limit(20).all()

    return [
        {
            "id": str(i.id),
            "insight_type": i.insight_type,
            "concept_id": str(i.concept_id) if i.concept_id else None,
            "surface_text": i.surface_text,
            "payload": i.payload,
            "generated_at": i.generated_at.isoformat() if i.generated_at else None,
        }
        for i in insights
    ]


@router.get("/concept/{concept_id}")
async def concept_history(concept_id: uuid.UUID, student_id: uuid.UUID, db: Session = Depends(get_db)):
    events = db.query(LearningEvent).filter(
        LearningEvent.concept_id == concept_id,
        LearningEvent.student_id == student_id,
    ).order_by(LearningEvent.occurred_at.asc()).limit(100).all()

    return [
        {
            "id": str(e.id),
            "event_type": e.event_type,
            "duration_seconds": e.duration_seconds,
            "metadata": e.metadata_,
            "occurred_at": e.occurred_at.isoformat() if e.occurred_at else None,
        }
        for e in events
    ]


@router.get("/velocity")
async def learning_velocity(student_id: uuid.UUID, db: Session = Depends(get_db)):
    weeks = []
    now = datetime.now(timezone.utc)
    for i in range(12):
        week_start = now - timedelta(weeks=i + 1)
        week_end = now - timedelta(weeks=i)
        count = db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
            LearningEvent.event_type == "concept_reviewed",
            LearningEvent.occurred_at >= week_start,
            LearningEvent.occurred_at < week_end,
        ).count()
        weeks.append({
            "week": week_start.strftime("%Y-%W"),
            "concepts_reviewed": count,
        })

    weeks.reverse()
    return weeks


@router.post("/event")
async def log_event(event: EventCreate, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    logger = EventLogger(db)
    mastery = MasteryComputer(db)
    detector = ConfusionDetector(db)

    def _process():
        db_local = next(get_db())
        try:
            local_logger = EventLogger(db_local)
            local_mastery = MasteryComputer(db_local)
            local_detector = ConfusionDetector(db_local)

            ev = local_logger.log(
                student_id=event.student_id,
                event_type=event.event_type,
                concept_id=event.concept_id,
                subject_id=event.subject_id,
                duration_seconds=event.duration_seconds,
                metadata=event.metadata,
            )

            if event.concept_id:
                local_mastery.update(
                    student_id=event.student_id,
                    concept_id=event.concept_id,
                    event_type=event.event_type,
                    score=event.score,
                )
                local_detector.detect(
                    student_id=event.student_id,
                    concept_id=event.concept_id,
                )
        finally:
            db_local.close()

    background_tasks.add_task(_process)
    return {"status": "accepted", "event_type": event.event_type}


@router.get("/generate-insights")
async def trigger_insight_generation(student_id: uuid.UUID, db: Session = Depends(get_db)):
    generator = MemoryInsightGenerator(db)
    insights = generator.generate_for_student(student_id)
    return {"status": "completed", "count": len(insights)}
