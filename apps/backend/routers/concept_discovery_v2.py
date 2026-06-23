"""Phase 9.3 — Concept Discovery v2 API

Endpoints for dynamic concept discovery, candidate management, and ontology growth.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from services.concept_discovery_v2 import ConceptDiscoveryV2

router = APIRouter(prefix="/api/discovery", tags=["discovery"])

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class PromoteRequest(BaseModel):
    candidate_id: str
    subject_id: str = DEFAULT_SUBJECT
    name: Optional[str] = None


class RejectRequest(BaseModel):
    candidate_id: str
    reason: str = "insufficient_evidence"


class MergeRequest(BaseModel):
    target_id: str
    source_id: str


@router.post("/discover")
def discover_candidates(subject_id: str = DEFAULT_SUBJECT):
    """Find unknown chunks and cluster into candidate concepts."""
    engine = ConceptDiscoveryV2()
    try:
        result = engine.discover_candidates(subject_id)
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/candidates")
def get_candidates(status: Optional[str] = None):
    """List discovered concept candidates."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, "candidates": engine.get_candidates(status)}
    finally:
        engine.close()


@router.get("/candidates/{candidate_id}/evidence")
def get_candidate_evidence(candidate_id: str):
    """Get evidence chunks for a candidate."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, "evidence": engine.get_candidate_evidence(candidate_id)}
    finally:
        engine.close()


@router.post("/evaluate")
def evaluate_candidates():
    """Score all candidates against promotion thresholds."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, **engine.evaluate_candidates()}
    finally:
        engine.close()


@router.post("/promote")
def promote_candidate(req: PromoteRequest):
    """Promote a candidate to a full concept."""
    engine = ConceptDiscoveryV2()
    try:
        result = engine.promote_concept(req.candidate_id, req.subject_id, req.name)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/reject")
def reject_candidate(req: RejectRequest):
    """Reject a candidate concept."""
    engine = ConceptDiscoveryV2()
    try:
        result = engine.reject_candidate(req.candidate_id, req.reason)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/merge")
def merge_candidates(req: MergeRequest):
    """Merge two candidates together."""
    engine = ConceptDiscoveryV2()
    try:
        result = engine.merge_candidates(req.target_id, req.source_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/relationships/{concept_id}")
def generate_relationships(concept_id: str):
    """Auto-discover edges between a concept and existing concepts."""
    engine = ConceptDiscoveryV2()
    try:
        result = engine.generate_relationships(concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/lifecycle")
def update_lifecycle(concept_id: Optional[str] = None):
    """Update lifecycle stages for concepts."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, **engine.update_lifecycle(concept_id)}
    finally:
        engine.close()


@router.get("/lifecycle")
def get_lifecycle():
    """View lifecycle distribution."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, **engine.get_lifecycle()}
    finally:
        engine.close()


@router.get("/report")
def discovery_report():
    """Full ontology health report."""
    engine = ConceptDiscoveryV2()
    try:
        return {"ok": True, **engine.discovery_report()}
    finally:
        engine.close()
