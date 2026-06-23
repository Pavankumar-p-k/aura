"""Phase 7.3 — Research Agent API

Endpoints for knowledge expansion: run research, view changes, accept/reject.
"""
from fastapi import APIRouter, HTTPException
from services.research_agent import ResearchAgent

router = APIRouter(prefix="/api/research", tags=["research"])


@router.post("/run/{resource_id}")
async def run_research(resource_id: str,
                        student_id: str = "00000000-0000-0000-0000-000000000000"):
    """Run knowledge expansion on a resource."""
    agent = ResearchAgent()
    try:
        result = await agent.run(resource_id, student_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        agent.close()


@router.get("/status/{run_id}")
async def get_research_status(run_id: str):
    """Get the status of a research run."""
    agent = ResearchAgent()
    try:
        result = agent.get_run(run_id)
        if not result:
            raise HTTPException(status_code=404, detail="Research run not found")
        return result
    finally:
        agent.close()


@router.get("/changes/{run_id}")
async def get_research_changes(run_id: str):
    """Get all changes made by a research run."""
    agent = ResearchAgent()
    try:
        changes = agent.get_changes(run_id)
        return {"count": len(changes), "changes": changes}
    finally:
        agent.close()
