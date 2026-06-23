"""Phase 8.6 — Learning Effectiveness API

Endpoints for recording interventions, computing ELG, and querying effectiveness.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from services.effectiveness_engine import EffectivenessEngine

router = APIRouter(prefix="/api/effectiveness", tags=["effectiveness"])


class RecordInterventionRequest(BaseModel):
    student_id: str
    concept_id: str
    intervention_type: str
    intervention_source: str = "planner"


class CompleteInterventionRequest(BaseModel):
    intervention_id: str
    quiz_accuracy_gain: Optional[float] = None
    session_id: Optional[str] = None
    lesson_id: Optional[str] = None
    quiz_id: Optional[str] = None


@router.post("/intervention")
def record_intervention(req: RecordInterventionRequest):
    """Record the start of a teaching intervention with pre-state."""
    engine = EffectivenessEngine()
    try:
        result = engine.record_intervention(
            student_id=req.student_id,
            concept_id=req.concept_id,
            intervention_type=req.intervention_type,
            intervention_source=req.intervention_source,
        )
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/intervention/complete")
def complete_intervention(req: CompleteInterventionRequest):
    """Complete an intervention: capture post-state and compute ELG."""
    engine = EffectivenessEngine()
    try:
        result = engine.complete_intervention(
            intervention_id=req.intervention_id,
            quiz_accuracy_gain=req.quiz_accuracy_gain,
            session_id=req.session_id,
            lesson_id=req.lesson_id,
            quiz_id=req.quiz_id,
        )
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/interventions")
def list_interventions(
    student_id: Optional[str] = None,
    concept_id: Optional[str] = None,
    intervention_type: Optional[str] = None,
    limit: int = Query(default=50, le=200),
):
    """List interventions with optional filters."""
    engine = EffectivenessEngine()
    try:
        interventions = engine.list_interventions(
            student_id=student_id,
            concept_id=concept_id,
            intervention_type=intervention_type,
            limit=limit,
        )
        return {"ok": True, "interventions": interventions, "count": len(interventions)}
    finally:
        engine.close()


@router.get("/student/{student_id}")
def effectiveness_by_student(student_id: str):
    """What interventions helped this student most?"""
    engine = EffectivenessEngine()
    try:
        return engine.compute_by_student(student_id)
    finally:
        engine.close()


@router.get("/concept/{concept_id}")
def effectiveness_by_concept(concept_id: str):
    """What interventions work best for this concept?"""
    engine = EffectivenessEngine()
    try:
        return engine.compute_by_concept(concept_id)
    finally:
        engine.close()


@router.get("/strategy/{intervention_type}")
def effectiveness_by_strategy(intervention_type: str):
    """How effective is this intervention type overall?"""
    engine = EffectivenessEngine()
    try:
        return engine.compute_by_strategy(intervention_type)
    finally:
        engine.close()


@router.get("/source/{intervention_source}")
def effectiveness_by_source(intervention_source: str):
    """How effective are interventions from this source?"""
    engine = EffectivenessEngine()
    try:
        return engine.compute_by_source(intervention_source)
    finally:
        engine.close()


@router.get("/dashboard")
def effectiveness_dashboard():
    """System-wide effectiveness overview."""
    engine = EffectivenessEngine()
    try:
        return engine.dashboard()
    finally:
        engine.close()


@router.get("/overview")
def overall_effectiveness():
    """Overall system effectiveness."""
    engine = EffectivenessEngine()
    try:
        return engine.compute_effectiveness()
    finally:
        engine.close()
