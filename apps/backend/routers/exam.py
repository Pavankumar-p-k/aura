from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
import uuid
from typing import Optional

from services.prediction_validator import PredictionValidator
from services.learning_orchestrator import LearningOrchestrator
from services.revision_planner import RevisionPlanner
from services.quiz_generator import QuizGenerator
from services.diagram_engine import DiagramEngine
from services.lesson_generator import LessonGenerator
from services.event_logger import EventLogger
from services.teaching_session import TeachingSessionEngine
from database import get_db
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/exam", tags=["exam"])


@router.get("/predictions/{subject_id}/{student_id}")
async def get_predictions(subject_id: str, student_id: str):
    """Get all concept prediction scores with explanations."""
    validator = PredictionValidator()
    try:
        results = validator.get_predictions(student_id, subject_id)
        return {
            "count": len(results),
            "predictions": results,
        }
    finally:
        validator.close()


@router.get("/predictions/{subject_id}/{student_id}/{concept_id}")
async def get_prediction_detail(subject_id: str, student_id: str, concept_id: str):
    """Get detailed prediction breakdown for a single concept."""
    validator = PredictionValidator()
    try:
        result = validator.get_prediction_detail(student_id, subject_id, concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        validator.close()


@router.get("/next-action/{subject_id}/{student_id}")
async def get_next_action(subject_id: str, student_id: str):
    """Get the single next best action for the student."""
    orchestrator = LearningOrchestrator()
    try:
        result = orchestrator.get_next_action(student_id, subject_id)
        return result
    finally:
        orchestrator.close()


@router.get("/plan/{subject_id}/{student_id}")
async def get_revision_plan(subject_id: str, student_id: str, days: int = 7):
    """Get a multi-day revision plan."""
    planner = RevisionPlanner()
    try:
        result = planner.generate_plan(student_id, subject_id, days)
        return result
    finally:
        planner.close()


# --- Quiz Generator ---

class QuizRequest(BaseModel):
    concept_id: str
    student_id: str = "00000000-0000-0000-0000-000000000000"
    question_type: str = "mcq"
    count: int = 5
    difficulty: Optional[str] = None


class AnswerSubmission(BaseModel):
    question: dict
    student_answer: str


@router.post("/quiz/generate")
async def generate_quiz(req: QuizRequest):
    """Generate adaptive quiz questions for a concept."""
    gen = QuizGenerator()
    try:
        result = await gen.generate(
            concept_id=req.concept_id,
            student_id=req.student_id,
            question_type=req.question_type,
            count=req.count,
            difficulty=req.difficulty,
        )
        return result
    finally:
        gen.close()


@router.post("/quiz/evaluate")
async def evaluate_answer(submission: AnswerSubmission):
    """Evaluate a student's answer to a quiz question."""
    gen = QuizGenerator()
    try:
        result = await gen.evaluate(submission.question, submission.student_answer)
        return result
    finally:
        gen.close()


# --- Lesson Generator ---

@router.get("/lesson/{concept_id}")
async def get_lesson(concept_id: str, student_id: str = "00000000-0000-0000-0000-000000000000"):
    """Generate a personalized lesson for a concept."""
    gen = LessonGenerator()
    try:
        result = gen.generate(concept_id, student_id)
        return result
    finally:
        gen.close()


# --- Diagram Engine ---

@router.get("/diagram/{concept_id}")
async def get_diagram(concept_id: str, diagram_type: Optional[str] = None):
    """Generate an SVG diagram for a concept."""
    engine = DiagramEngine()
    try:
        if diagram_type:
            result = engine.generate_by_type(concept_id, diagram_type)
        else:
            result = engine.generate(concept_id)
        return result
    finally:
        engine.close()


@router.post("/quiz/submit")
async def submit_quiz_result(
    concept_id: str = Query(...),
    student_id: str = Query("00000000-0000-0000-0000-000000000000"),
    score: float = Query(...),
    total_questions: int = Query(...),
    db: Session = Depends(get_db),
):
    """Log a completed quiz result as a LearningEvent."""
    logger = EventLogger(db)
    try:
        logger.log_event(
            student_id=uuid.UUID(student_id),
            event_type="quiz_passed" if score / total_questions >= 0.5 else "quiz_failed",
            concept_id=uuid.UUID(concept_id),
            metadata_={"score": score, "total_questions": total_questions, "percentage": score / total_questions},
        )
        return {"status": "logged", "event_type": "quiz_passed" if score / total_questions >= 0.5 else "quiz_failed"}
    finally:
        logger = None


# --- Teaching Session ---

class StartSessionRequest(BaseModel):
    concept_id: str
    student_id: str = "00000000-0000-0000-0000-000000000000"


class RespondRequest(BaseModel):
    session_id: str
    answer: str


@router.post("/teaching/start")
async def start_teaching_session(req: StartSessionRequest):
    """Start a new teaching session for a concept."""
    engine = TeachingSessionEngine()
    try:
        result = await engine.start_session(req.student_id, req.concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.post("/teaching/respond")
async def respond_in_session(req: RespondRequest):
    """Submit an answer during a teaching session."""
    engine = TeachingSessionEngine()
    try:
        result = await engine.respond(req.session_id, req.answer)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.post("/teaching/end")
async def end_teaching_session(session_id: str):
    """End a teaching session and get summary."""
    engine = TeachingSessionEngine()
    try:
        result = await engine.end_session(session_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()
