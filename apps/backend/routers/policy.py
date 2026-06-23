"""Phase 8.3 — Personalized Teaching Policies API

Endpoints for policy decisions, outcome recording, and policy introspection.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.teaching_policy import TeachingPolicyEngine

router = APIRouter(prefix="/api/policy", tags=["policy"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"


class DecideRequest(BaseModel):
    student_id: str = DEFAULT_STUDENT
    concept_id: str


class RecordOutcomeRequest(BaseModel):
    decision_id: str
    improvement: float = 0.0
    passed: bool = False
    mastery_after: float = 0.0


class PolicyQuery(BaseModel):
    student_id: str = DEFAULT_STUDENT


@router.post("/decide")
def decide(req: DecideRequest):
    """Get a teaching policy decision for a student+concept."""
    engine = TeachingPolicyEngine()
    try:
        result = engine.decide(req.student_id, req.concept_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, "decision": result}
    finally:
        engine.close()


@router.post("/outcome")
def record_outcome(req: RecordOutcomeRequest):
    """Record the outcome of a policy decision."""
    engine = TeachingPolicyEngine()
    try:
        engine.record_outcome(
            decision_id=req.decision_id,
            improvement=req.improvement,
            passed=req.passed,
            mastery_after=req.mastery_after,
        )
        return {"ok": True}
    finally:
        engine.close()


@router.get("/policy/{student_id}")
def get_policy(student_id: str = DEFAULT_STUDENT):
    """View current teaching policy parameters."""
    engine = TeachingPolicyEngine()
    try:
        return {"ok": True, "policy": engine.get_policy(student_id)}
    finally:
        engine.close()


@router.get("/history/{student_id}")
def get_history(student_id: str = DEFAULT_STUDENT, limit: int = 20):
    """View policy decision history."""
    engine = TeachingPolicyEngine()
    try:
        return {"ok": True, "decisions": engine.get_decision_history(student_id, limit)}
    finally:
        engine.close()
