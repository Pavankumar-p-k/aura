"""Phase 8.5 — Autonomous Semester Coach API

Endpoints for daily check-in, semester overview, interventions, and acknowledgments.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.semester_coach import SemesterCoach

router = APIRouter(prefix="/api/coach", tags=["coach"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class CheckinRequest(BaseModel):
    student_id: str = DEFAULT_STUDENT
    subject_id: str = DEFAULT_SUBJECT


@router.post("/daily-checkin")
def daily_checkin(req: CheckinRequest):
    """Full morning check-in: observe, assess risk, plan, intervene."""
    coach = SemesterCoach()
    try:
        result = coach.daily_checkin(req.student_id, req.subject_id)
        return {"ok": True, **result}
    finally:
        coach.close()


@router.get("/overview")
def overview(subject_id: str = DEFAULT_SUBJECT):
    """Dashboard of all students' semester progress."""
    coach = SemesterCoach()
    try:
        return {"ok": True, **coach.semester_overview(subject_id)}
    finally:
        coach.close()


@router.get("/interventions/{student_id}")
def get_interventions(student_id: str = DEFAULT_STUDENT, limit: int = 20):
    """Get interventions for a student."""
    coach = SemesterCoach()
    try:
        return {"ok": True, "interventions": coach.get_interventions(student_id, limit)}
    finally:
        coach.close()


@router.post("/interventions/{intervention_id}/ack")
def ack_intervention(intervention_id: str):
    """Acknowledge an intervention."""
    coach = SemesterCoach()
    try:
        result = coach.ack_intervention(intervention_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True}
    finally:
        coach.close()
