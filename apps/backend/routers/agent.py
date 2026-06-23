"""Phase 7 — Autonomous Agent API

Endpoints for the Observe → Plan → Act → Reflect learning agent.
"""
import uuid
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from services.learning_agent import LearningAgent

router = APIRouter(prefix="/api/agent", tags=["agent"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class AgentCycleRequest(BaseModel):
    student_id: str = DEFAULT_STUDENT
    subject_id: str = DEFAULT_SUBJECT


@router.post("/cycle")
async def run_agent_cycle(req: AgentCycleRequest):
    """Execute a full Observe → Plan → Act → Reflect cycle."""
    agent = LearningAgent()
    try:
        result = agent.run_cycle(req.student_id, req.subject_id)
        if "error" in result:
            raise HTTPException(status_code=500, detail=result["error"])
        return result
    finally:
        agent.close()


@router.get("/queue/{student_id}")
async def get_agent_queue(student_id: str = DEFAULT_STUDENT):
    """Get all queued (unseen) actions from the agent."""
    agent = LearningAgent()
    try:
        actions = agent.get_queued_actions(student_id)
        return {"count": len(actions), "actions": actions}
    finally:
        agent.close()


@router.post("/queue/{insight_id}/seen")
async def mark_action_seen(insight_id: str):
    """Mark a queued action as seen by the student."""
    agent = LearningAgent()
    try:
        ok = agent.mark_action_seen(insight_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Insight not found")
        return {"status": "marked_seen"}
    finally:
        agent.close()


@router.get("/state/{student_id}")
async def get_agent_state(student_id: str = DEFAULT_STUDENT,
                           subject_id: str = DEFAULT_SUBJECT):
    """Observe-only: get current learning state without taking actions."""
    agent = LearningAgent()
    try:
        state = agent._observe(uuid.UUID(student_id), uuid.UUID(subject_id))
        return {
            "concept_count": state.concept_count,
            "overall_mastery": round(state.overall_mastery, 4),
            "due_reviews": state.due_reviews,
            "expiring_reviews": state.expiring_reviews,
            "confused_concepts": state.confused_concepts,
            "low_mastery": state.low_mastery_concepts,
            "high_priority_exam": state.high_priority_exam,
            "stale_concepts": state.stale_concepts,
        }
    finally:
        agent.close()
