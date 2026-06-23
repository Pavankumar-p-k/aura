"""Phase 8.9 — Policy Learner API

Endpoints for Bayesian policy updates, Thompson Sampling recommendations,
and confidence queries.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from services.policy_learner import PolicyLearner

router = APIRouter(prefix="/api/policy-learner", tags=["policy-learner"])


class RecommendRequest(BaseModel):
    student_id: str
    concept_id: str
    force_explore: bool = False


@router.post("/update")
def update_policies(
    student_id: Optional[str] = None,
    concept_id: Optional[str] = None,
):
    """Update Beta posteriors from intervention outcomes."""
    learner = PolicyLearner()
    try:
        result = learner.update_from_outcomes(
            student_id=student_id,
            concept_id=concept_id,
        )
        return {"ok": True, **result}
    finally:
        learner.close()


@router.post("/recommend")
def recommend_strategy(req: RecommendRequest):
    """Thompson Sampling recommendation for a student+concept."""
    learner = PolicyLearner()
    try:
        return learner.recommend(
            student_id=req.student_id,
            concept_id=req.concept_id,
            force_explore=req.force_explore,
        )
    finally:
        learner.close()


@router.get("/confidence/{student_id}/{concept_id}/{strategy}")
def get_confidence(student_id: str, concept_id: str, strategy: str):
    """Confidence bounds for a specific strategy."""
    learner = PolicyLearner()
    try:
        return learner.get_confidence(student_id, concept_id, strategy)
    finally:
        learner.close()


@router.get("/state/{student_id}/{concept_id}")
def get_policy_state(student_id: str, concept_id: str):
    """Full policy state for a student+concept."""
    learner = PolicyLearner()
    try:
        return learner.get_policy_state(student_id, concept_id)
    finally:
        learner.close()


@router.get("/dashboard")
def policy_dashboard():
    """System-wide policy learner status."""
    learner = PolicyLearner()
    try:
        return learner.dashboard()
    finally:
        learner.close()
