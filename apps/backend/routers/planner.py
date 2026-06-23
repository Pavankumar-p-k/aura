"""Phase 7.2 — Daily Learning Planner API

Endpoints for the daily mission system: generate plans, track progress, replan.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.daily_planner import DailyPlanner

router = APIRouter(prefix="/api/planner", tags=["planner"])

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class GeneratePlanRequest(BaseModel):
    student_id: str = DEFAULT_STUDENT
    subject_id: str = DEFAULT_SUBJECT


@router.post("/generate")
async def generate_plan(req: GeneratePlanRequest):
    """Generate today's learning plan from agent observations."""
    planner = DailyPlanner()
    try:
        result = planner.generate_today(req.student_id, req.subject_id)
        return result
    finally:
        planner.close()


@router.get("/today/{student_id}")
async def get_today_plan(student_id: str = DEFAULT_STUDENT):
    """Get today's learning plan."""
    planner = DailyPlanner()
    try:
        result = planner.get_plan(student_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        planner.close()


@router.get("/{student_id}/{date}")
async def get_plan_for_date(student_id: str, date: str):
    """Get learning plan for a specific date (ISO format)."""
    planner = DailyPlanner()
    try:
        result = planner.get_plan(student_id, date)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        planner.close()


@router.get("/recent/{student_id}")
async def get_recent_plans(student_id: str = DEFAULT_STUDENT, limit: int = 7):
    """Get recent learning plans."""
    planner = DailyPlanner()
    try:
        plans = planner.get_plans(student_id, limit)
        return {"count": len(plans), "plans": plans}
    finally:
        planner.close()


@router.post("/task/{task_id}/complete")
async def complete_task(task_id: str):
    """Mark a task as completed and update plan progress."""
    planner = DailyPlanner()
    try:
        result = planner.complete_task(task_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        planner.close()


@router.post("/replan")
async def replan(req: GeneratePlanRequest):
    """Cancel incomplete tasks and regenerate today's plan."""
    planner = DailyPlanner()
    try:
        result = planner.replan(req.student_id, req.subject_id)
        return result
    finally:
        planner.close()


@router.get("/weekly-summary/{student_id}")
async def get_weekly_summary(student_id: str = DEFAULT_STUDENT):
    """Get summary of the past 7 days."""
    planner = DailyPlanner()
    try:
        return planner.get_weekly_summary(student_id)
    finally:
        planner.close()
