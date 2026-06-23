"""Phase 7.4 — Knowledge Evolution API

Endpoints for analyzing knowledge graph evolution, maturity, and decay.
"""
from fastapi import APIRouter, HTTPException
from services.knowledge_evolution import KnowledgeEvolutionEngine

router = APIRouter(prefix="/api/evolution", tags=["evolution"])

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


@router.get("/maturity/{concept_id}")
async def get_concept_maturity(concept_id: str):
    """Get maturity score and breakdown for a single concept."""
    engine = KnowledgeEvolutionEngine()
    try:
        result = engine.compute_maturity(concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/maturities/{subject_id}")
async def get_all_maturities(subject_id: str = DEFAULT_SUBJECT):
    """Get maturity scores for all concepts in a subject."""
    engine = KnowledgeEvolutionEngine()
    try:
        results = engine.compute_all_maturities(subject_id)
        return {"count": len(results), "maturities": results}
    finally:
        engine.close()


@router.get("/decay/{subject_id}")
async def get_decaying_concepts(subject_id: str = DEFAULT_SUBJECT, days: int = 30):
    """Detect concepts showing knowledge decay."""
    engine = KnowledgeEvolutionEngine()
    try:
        results = engine.detect_decay(subject_id, days)
        return {"count": len(results), "decaying": results}
    finally:
        engine.close()


@router.get("/report/{subject_id}")
async def get_evolution_report(subject_id: str = DEFAULT_SUBJECT, days: int = 7):
    """Generate a comprehensive evolution report for the last N days."""
    engine = KnowledgeEvolutionEngine()
    try:
        report = engine.generate_report(subject_id, days)
        return report
    finally:
        engine.close()


@router.get("/timeline/{concept_id}")
async def get_concept_timeline(concept_id: str):
    """Get the full evolution timeline for a single concept."""
    engine = KnowledgeEvolutionEngine()
    try:
        result = engine.concept_timeline(concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/health/{subject_id}")
async def get_subject_health(subject_id: str = DEFAULT_SUBJECT):
    """High-level health dashboard for a subject's knowledge graph."""
    engine = KnowledgeEvolutionEngine()
    try:
        result = engine.subject_health(subject_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()
