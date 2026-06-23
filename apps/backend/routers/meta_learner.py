"""Phase 8.95 — Meta-Learning Layer API

Endpoints for comparing policy types and tracking learning speed.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services.meta_learner import MetaLearner

router = APIRouter(prefix="/api/meta-learner", tags=["meta-learner"])


class TagPolicyRequest(BaseModel):
    policy_id: str
    policy_type: str


@router.post("/tag")
def tag_policy(req: TagPolicyRequest):
    """Tag a policy with its type (rule, bayesian, experiment, random)."""
    learner = MetaLearner()
    try:
        result = learner.tag_policy(req.policy_id, req.policy_type)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        learner.close()


@router.get("/compare")
def compare_policy_types():
    """Compare all policy types on effectiveness and learning speed."""
    learner = MetaLearner()
    try:
        return learner.compare_policy_types()
    finally:
        learner.close()


@router.get("/student/{student_id}")
def student_policy_analysis(student_id: str):
    """Which policy type works best for this student?"""
    learner = MetaLearner()
    try:
        return learner.student_policy_analysis(student_id)
    finally:
        learner.close()


@router.get("/dashboard")
def meta_dashboard():
    """System-wide meta-learning status."""
    learner = MetaLearner()
    try:
        return learner.dashboard()
    finally:
        learner.close()
