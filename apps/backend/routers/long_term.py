"""Phase 8.2 — Long-Term Learning Model API

Endpoints for longitudinal analytics: velocity, acceleration, retention,
concept difficulty, mastery projections.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.long_term_model import LongTermModel

router = APIRouter(prefix="/api/ltm", tags=["long-term-model"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


@router.get("/overview/{student_id}")
async def get_student_overview(student_id: str = DEFAULT_STUDENT,
                                subject_id: str = DEFAULT_SUBJECT):
    """Full longitudinal profile for a student."""
    model = LongTermModel()
    try:
        return model.student_overview(student_id, subject_id)
    finally:
        model.close()


@router.get("/concept/{student_id}/{concept_id}")
async def get_concept_metrics(student_id: str = DEFAULT_STUDENT, concept_id: str = ""):
    """Detailed longitudinal metrics for one concept."""
    model = LongTermModel()
    try:
        result = model.concept_metrics(student_id, concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        model.close()


@router.post("/compute/{student_id}")
async def compute_trajectories(student_id: str = DEFAULT_STUDENT,
                                subject_id: str = DEFAULT_SUBJECT):
    """Compute and cache trajectories for all concepts."""
    model = LongTermModel()
    try:
        return model.compute_trajectories(student_id, subject_id)
    finally:
        model.close()


@router.get("/trajectories/{student_id}")
async def get_trajectories(student_id: str = DEFAULT_STUDENT):
    """Get cached trajectories for a student."""
    model = LongTermModel()
    try:
        trajectories = model.get_cached_trajectories(student_id)
        return {"count": len(trajectories), "trajectories": trajectories}
    finally:
        model.close()


@router.post("/difficulty/compute/{subject_id}")
async def compute_difficulties(subject_id: str = DEFAULT_SUBJECT):
    """Compute objective difficulty for all concepts."""
    model = LongTermModel()
    try:
        return model.compute_concept_difficulties(subject_id)
    finally:
        model.close()


@router.get("/difficulty/{subject_id}")
async def get_difficulties(subject_id: str = DEFAULT_SUBJECT):
    """Get concept difficulties sorted hardest first."""
    model = LongTermModel()
    try:
        difficulties = model.get_concept_difficulties(subject_id)
        return {"count": len(difficulties), "difficulties": difficulties}
    finally:
        model.close()


@router.get("/retention-curve/{student_id}/{concept_id}")
async def get_retention_curve(student_id: str = DEFAULT_STUDENT,
                               concept_id: str = "", days: int = 90):
    """Get retention curve (snapshot history) for a concept."""
    model = LongTermModel()
    try:
        return model.retention_curve(student_id, concept_id, days)
    finally:
        model.close()
