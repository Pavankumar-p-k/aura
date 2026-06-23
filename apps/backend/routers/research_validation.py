"""Phase 9.5 — Research Validation Agent API

Endpoints for concept validation, v2 confidence computation, and evidence lineage.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from services.research_validation import ResearchValidationAgent

router = APIRouter(prefix="/api/validation", tags=["validation"])


class ValidateRequest(BaseModel):
    concept_id: str
    tier: str = "internal"


class AddLineageRequest(BaseModel):
    parent_evidence_id: str
    child_evidence_id: str
    reason: str = "validation"


@router.post("/validate")
def validate_concept(req: ValidateRequest):
    """Run full validation pipeline for a concept."""
    agent = ResearchValidationAgent()
    try:
        result = agent.validate_concept(req.concept_id, req.tier)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        agent.close()


@router.post("/validate-all")
def validate_all(tier: str = "internal", threshold: float = 0.75):
    """Validate all concepts below confidence threshold."""
    agent = ResearchValidationAgent()
    try:
        return {"ok": True, **agent.validate_all(tier, threshold)}
    finally:
        agent.close()


@router.get("/confidence/{concept_id}")
def get_v2_confidence(concept_id: str):
    """Compute research-grade v2 confidence for a concept."""
    agent = ResearchValidationAgent()
    try:
        return {"ok": True, **agent.compute_v2_confidence(concept_id)}
    finally:
        agent.close()


@router.post("/confidence/{concept_id}")
def compute_v2_confidence(concept_id: str):
    """Recompute and return v2 confidence."""
    agent = ResearchValidationAgent()
    try:
        return {"ok": True, **agent.compute_v2_confidence(concept_id)}
    finally:
        agent.close()


@router.get("/lineage/{evidence_id}")
def get_lineage(evidence_id: str):
    """Get evidence lineage."""
    agent = ResearchValidationAgent()
    try:
        return {"ok": True, "lineage": agent.get_lineage(evidence_id)}
    finally:
        agent.close()


@router.post("/lineage")
def add_lineage(req: AddLineageRequest):
    """Add evidence lineage relationship."""
    agent = ResearchValidationAgent()
    try:
        result = agent.add_lineage(
            req.parent_evidence_id, req.child_evidence_id, req.reason
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        agent.close()


@router.get("/dashboard")
def validation_dashboard():
    """Full validation system health."""
    agent = ResearchValidationAgent()
    try:
        return {"ok": True, **agent.validation_dashboard()}
    finally:
        agent.close()
