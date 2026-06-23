"""Phase 9.6 — Knowledge Conflict Resolution API

Endpoints for conflict detection, resolution, and dashboard.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from services.conflict_resolver import ConflictResolver

router = APIRouter(prefix="/api/conflicts", tags=["conflicts"])


class ResolveRequest(BaseModel):
    conflict_id: str
    resolution_type: str
    explanation: str
    confidence: float = 0.5


class DismissRequest(BaseModel):
    conflict_id: str


@router.post("/detect")
def detect_conflicts(concept_id: Optional[str] = None):
    """Scan evidence for contradictions and create conflict records."""
    resolver = ConflictResolver()
    try:
        result = resolver.detect_conflicts(concept_id)
        return {"ok": True, **result}
    finally:
        resolver.close()


@router.post("/resolve")
def resolve_conflict(req: ResolveRequest):
    """Apply a resolution to a conflict."""
    resolver = ConflictResolver()
    try:
        result = resolver.resolve_conflict(
            req.conflict_id, req.resolution_type, req.explanation, req.confidence
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        resolver.close()


@router.post("/dismiss")
def dismiss_conflict(req: DismissRequest):
    """Dismiss a conflict as not meaningful."""
    resolver = ConflictResolver()
    try:
        result = resolver.dismiss_conflict(req.conflict_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        resolver.close()


@router.get("/list")
def list_conflicts(
    concept_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(default=50, le=200),
):
    """List conflicts with optional filtering."""
    resolver = ConflictResolver()
    try:
        conflicts = resolver.get_conflicts(concept_id, status, limit)
        return {"ok": True, "conflicts": conflicts, "count": len(conflicts)}
    finally:
        resolver.close()


@router.get("/summary/{concept_id}")
def conflict_summary(concept_id: str):
    """Conflict summary for a specific concept."""
    resolver = ConflictResolver()
    try:
        return resolver.get_conflict_summary(concept_id)
    finally:
        resolver.close()


@router.get("/dashboard")
def conflict_dashboard():
    """Full conflict system health."""
    resolver = ConflictResolver()
    try:
        return resolver.conflict_dashboard()
    finally:
        resolver.close()
