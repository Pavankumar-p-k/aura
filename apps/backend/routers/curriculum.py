"""Phase 7.5 — Multi-Book Curriculum API

Endpoints for concept source tracking, curriculum generation, coverage analysis.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.curriculum_engine import CurriculumEngine

router = APIRouter(prefix="/api/curriculum", tags=["curriculum"])

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


# --- 7.5A: Concept Sources ---

@router.post("/sources/rebuild/{subject_id}")
async def rebuild_sources(subject_id: str = DEFAULT_SUBJECT):
    """Rebuild concept-source evidence from current resource links."""
    engine = CurriculumEngine()
    try:
        return engine.rebuild_sources(subject_id)
    finally:
        engine.close()


@router.get("/sources/{concept_id}")
async def get_concept_sources(concept_id: str):
    """Get all sources contributing to a concept with quality metrics."""
    engine = CurriculumEngine()
    try:
        result = engine.concept_sources(concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/sources/all/{subject_id}")
async def get_all_sources(subject_id: str = DEFAULT_SUBJECT):
    """Get source data for all concepts in a subject."""
    engine = CurriculumEngine()
    try:
        results = engine.all_concept_sources(subject_id)
        return {"count": len(results), "concepts": results}
    finally:
        engine.close()


@router.get("/agreement/{subject_id}")
async def get_cross_book_agreement(subject_id: str = DEFAULT_SUBJECT):
    """Compute cross-book agreement across all concepts."""
    engine = CurriculumEngine()
    try:
        return engine.cross_book_agreement(subject_id)
    finally:
        engine.close()


# --- 7.5B: Curriculum ---

class BuildCurriculumRequest(BaseModel):
    subject_id: str = DEFAULT_SUBJECT
    name: Optional[str] = None


@router.post("/build")
async def build_curriculum(req: BuildCurriculumRequest):
    """Auto-generate a curriculum from graph dependencies (topological sort)."""
    engine = CurriculumEngine()
    try:
        result = engine.build_curriculum(req.subject_id, req.name)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/{curriculum_id}")
async def get_curriculum(curriculum_id: str):
    """Get a curriculum with ordered concepts."""
    engine = CurriculumEngine()
    try:
        result = engine.get_curriculum(curriculum_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        engine.close()


@router.get("/list/{subject_id}")
async def list_curricula(subject_id: str = DEFAULT_SUBJECT):
    """List all curricula for a subject."""
    engine = CurriculumEngine()
    try:
        results = engine.list_curricula(subject_id)
        return {"count": len(results), "curricula": results}
    finally:
        engine.close()


# --- 7.5C: Coverage ---

@router.get("/coverage/{subject_id}")
async def get_coverage_analysis(subject_id: str = DEFAULT_SUBJECT):
    """Analyze concept coverage across all sources."""
    engine = CurriculumEngine()
    try:
        return engine.coverage_analysis(subject_id)
    finally:
        engine.close()
