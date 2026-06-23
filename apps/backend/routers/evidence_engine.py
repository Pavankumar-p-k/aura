"""Phase 9.4 — Evidence Engine API

Endpoints for evidence management, confidence computation, conflict detection.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional, List
from services.evidence_engine import EvidenceEngine

router = APIRouter(prefix="/api/evidence-engine", tags=["evidence"])


class AddEvidenceRequest(BaseModel):
    concept_id: str
    source_id: str
    chunk_id: str
    claim_text: str
    relation_type: str = "support"
    confidence_score: float = 0.5


class BatchEvidenceRequest(BaseModel):
    evidence_list: list


class UpdateClaimStatusRequest(BaseModel):
    claim_id: str
    status: str


@router.post("/extract/{chunk_id}")
def extract_claims(chunk_id: str):
    """Extract claims from a chunk and auto-link to its concept."""
    engine = EvidenceEngine()
    try:
        result = engine.extract_claims(chunk_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/add")
def add_evidence(req: AddEvidenceRequest):
    """Add a single evidence record linking a claim to a concept."""
    engine = EvidenceEngine()
    try:
        result = engine.add_evidence(
            req.concept_id, req.source_id, req.chunk_id,
            req.claim_text, req.relation_type, req.confidence_score,
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/batch")
def add_batch_evidence(req: BatchEvidenceRequest):
    """Add multiple evidence records at once."""
    engine = EvidenceEngine()
    try:
        result = engine.add_batch_evidence(req.evidence_list)
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/concept/{concept_id}")
def get_concept_evidence(concept_id: str,
                          relation_type: Optional[str] = None,
                          limit: int = 50):
    """Get all evidence for a concept."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, "evidence": engine.get_concept_evidence(
            concept_id, relation_type, limit
        )}
    finally:
        engine.close()


@router.get("/source/{source_id}")
def get_source_evidence(source_id: str, limit: int = 50):
    """Get all evidence contributed by a source."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, "evidence": engine.get_source_evidence(source_id, limit)}
    finally:
        engine.close()


@router.get("/confidence/{concept_id}")
def get_concept_confidence(concept_id: str):
    """Get the confidence summary for a concept."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, **engine.get_concept_confidence(concept_id)}
    finally:
        engine.close()


@router.post("/confidence/compute/{concept_id}")
def compute_concept_confidence(concept_id: str):
    """Recompute confidence for a single concept."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, **engine.compute_concept_confidence(concept_id)}
    finally:
        engine.close()


@router.post("/confidence/compute-all")
def compute_all_confidences():
    """Recompute confidence for all concepts with evidence."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, **engine.compute_all_confidences()}
    finally:
        engine.close()


@router.get("/conflicts/{concept_id}")
def detect_conflicts(concept_id: str):
    """Find contradictory evidence for a concept."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, "conflicts": engine.detect_conflicts(concept_id)}
    finally:
        engine.close()


@router.get("/claims")
def get_claims(status: Optional[str] = None, limit: int = 50):
    """List knowledge claims."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, "claims": engine.get_claims(status, limit)}
    finally:
        engine.close()


@router.post("/claims/status")
def update_claim_status(req: UpdateClaimStatusRequest):
    """Update a claim's status."""
    engine = EvidenceEngine()
    try:
        result = engine.update_claim_status(req.claim_id, req.status)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/dashboard")
def evidence_dashboard():
    """Full evidence system health report."""
    engine = EvidenceEngine()
    try:
        return {"ok": True, **engine.evidence_dashboard()}
    finally:
        engine.close()
