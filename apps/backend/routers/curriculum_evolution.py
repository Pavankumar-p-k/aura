"""Phase 8.4 — Adaptive Curriculum Evolution API

Endpoints for analyzing student outcomes per concept, suggesting curriculum
mutations, and applying/validating those mutations.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional
from services.curriculum_evolution import CurriculumEvolution

router = APIRouter(prefix="/api/curriculum-evolution", tags=["curriculum-evolution"])


class ApplyMutationRequest(BaseModel):
    curriculum_id: str
    mutation_type: str
    concept_id: str
    suggestion: str
    evidence: Optional[dict] = None


@router.get("/analyze/{curriculum_id}")
def analyze_curriculum(curriculum_id: str):
    """Analyze student outcomes per concept in a curriculum."""
    engine = CurriculumEvolution()
    try:
        result = engine.analyze_concept_outcomes(curriculum_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/suggest/{curriculum_id}")
def suggest_mutations(curriculum_id: str):
    """Get evidence-based mutation suggestions for a curriculum."""
    engine = CurriculumEvolution()
    try:
        result = engine.suggest_mutations(curriculum_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/apply")
def apply_mutation(req: ApplyMutationRequest):
    """Apply a curriculum mutation suggestion."""
    engine = CurriculumEvolution()
    try:
        suggestion = {
            "curriculum_id": req.curriculum_id,
            "mutation_type": req.mutation_type,
            "concept_id": req.concept_id,
            "suggestion": req.suggestion,
            "evidence": req.evidence or {},
        }
        result = engine.apply_mutation(suggestion)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/mutations/{curriculum_id}")
def get_mutations(curriculum_id: str):
    """View all mutations applied to a curriculum."""
    engine = CurriculumEvolution()
    try:
        return {"ok": True, "mutations": engine.get_mutations(curriculum_id)}
    finally:
        engine.close()


@router.post("/evaluate/{mutation_id}")
def evaluate_mutation(mutation_id: str):
    """Evaluate whether a mutation improved student outcomes."""
    engine = CurriculumEvolution()
    try:
        result = engine.evaluate_mutation_outcome(mutation_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()
