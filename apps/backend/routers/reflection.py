"""Phase 8.0 — Reflection Agent API

Endpoints for analyzing teaching sessions, viewing profiles, getting recommendations.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.reflection_agent import ReflectionAgent

router = APIRouter(prefix="/api/reflection", tags=["reflection"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"


class AnalyzeSessionRequest(BaseModel):
    session_id: str
    student_id: str = DEFAULT_STUDENT
    concept_id: str
    mastery_before: float = 0.0
    mastery_after: float = 0.0
    mastery_change: float = 0.0
    passed: bool = False
    attempts: int = 0
    correct: int = 0
    accuracy: float = 0.0
    strengths: list = []
    misconceptions: list = []
    duration_minutes: float = 0.0
    experiment_id: Optional[str] = None


@router.post("/analyze")
async def analyze_session(req: AnalyzeSessionRequest):
    """Analyze a completed teaching session and update profiles."""
    agent = ReflectionAgent()
    try:
        result = agent.analyze_session(req.model_dump())
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        agent.close()


@router.post("/analyze-from-result")
async def analyze_from_session_result(result: dict):
    """Analyze from raw session result dict (from teaching session end)."""
    agent = ReflectionAgent()
    try:
        result = agent.analyze_session(result)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        agent.close()


@router.get("/profile/{student_id}")
async def get_student_profile(student_id: str = DEFAULT_STUDENT):
    """Get teaching profile for a student."""
    agent = ReflectionAgent()
    try:
        return agent.get_student_profile(student_id)
    finally:
        agent.close()


@router.get("/concept-profile/{concept_id}")
async def get_concept_profile(concept_id: str):
    """Get teaching profile for a concept."""
    agent = ReflectionAgent()
    try:
        return agent.get_concept_profile(concept_id)
    finally:
        agent.close()


@router.get("/recommend/{student_id}/{concept_id}")
async def get_recommendation(student_id: str = DEFAULT_STUDENT, concept_id: str = ""):
    """Get teaching recommendation for (student, concept) pair."""
    agent = ReflectionAgent()
    try:
        return agent.recommend(student_id, concept_id)
    finally:
        agent.close()


@router.get("/history/{student_id}")
async def get_reflection_history(student_id: str = DEFAULT_STUDENT, limit: int = 20):
    """Get recent teaching reflections for a student."""
    agent = ReflectionAgent()
    try:
        reflections = agent.get_reflections(student_id, limit)
        return {"count": len(reflections), "reflections": reflections}
    finally:
        agent.close()


# --- 8.1 Experiments ---


@router.get("/recommend-with-exploration/{student_id}/{concept_id}")
async def get_recommendation_with_exploration(student_id: str = DEFAULT_STUDENT,
                                               concept_id: str = ""):
    """Get recommendation with epsilon-greedy exploration."""
    agent = ReflectionAgent()
    try:
        return agent.recommend_with_exploration(student_id, concept_id)
    finally:
        agent.close()


@router.get("/experiments/analyze/{student_id}")
async def analyze_experiments(student_id: str = DEFAULT_STUDENT,
                               concept_id: str = ""):
    """Analyze experiment results to discover best teaching strategies."""
    agent = ReflectionAgent()
    try:
        return agent.analyze_experiments(student_id, concept_id)
    finally:
        agent.close()
