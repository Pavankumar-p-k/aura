"""Phase 8.8 — Learning Experiment Platform API

Endpoints for creating experiments, assigning students, and analyzing results.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional

from services.experiment_platform import ExperimentPlatform

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


class CreateExperimentRequest(BaseModel):
    name: str
    control_arm: str
    treatment_arm: str
    description: str = ""
    hypothesis: str = ""
    min_samples: int = 30
    confidence_threshold: float = 0.05
    concept_filter: Optional[str] = None
    cohort_filter: Optional[str] = None


class AssignRequest(BaseModel):
    experiment_id: str
    student_id: str
    concept_id: str
    intervention_type: Optional[str] = None


class RecordOutcomeRequest(BaseModel):
    assignment_id: str
    intervention_id: str


@router.post("/create")
def create_experiment(req: CreateExperimentRequest):
    """Create a new A/B experiment."""
    platform = ExperimentPlatform()
    try:
        result = platform.create_experiment(
            name=req.name,
            control_arm=req.control_arm,
            treatment_arm=req.treatment_arm,
            description=req.description,
            hypothesis=req.hypothesis,
            min_samples=req.min_samples,
            confidence_threshold=req.confidence_threshold,
            concept_filter=req.concept_filter,
            cohort_filter=req.cohort_filter,
        )
        return {"ok": True, **result}
    finally:
        platform.close()


@router.post("/{experiment_id}/start")
def start_experiment(experiment_id: str):
    """Activate an experiment for assignments."""
    platform = ExperimentPlatform()
    try:
        result = platform.start_experiment(experiment_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        platform.close()


@router.post("/{experiment_id}/stop")
def stop_experiment(experiment_id: str):
    """Stop an experiment early."""
    platform = ExperimentPlatform()
    try:
        result = platform.stop_experiment(experiment_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        platform.close()


@router.post("/{experiment_id}/complete")
def complete_experiment(experiment_id: str):
    """Complete an experiment and produce final analysis."""
    platform = ExperimentPlatform()
    try:
        result = platform.complete_experiment(experiment_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        platform.close()


@router.post("/assign")
def assign_to_experiment(req: AssignRequest):
    """Assign a student+concept to an experiment arm."""
    platform = ExperimentPlatform()
    try:
        result = platform.assign(
            experiment_id=req.experiment_id,
            student_id=req.student_id,
            concept_id=req.concept_id,
            intervention_type=req.intervention_type,
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        platform.close()


@router.post("/record-outcome")
def record_experiment_outcome(req: RecordOutcomeRequest):
    """Link an intervention outcome to an experiment assignment."""
    platform = ExperimentPlatform()
    try:
        result = platform.record_outcome(
            assignment_id=req.assignment_id,
            intervention_id=req.intervention_id,
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return result
    finally:
        platform.close()


@router.get("/list")
def list_experiments(status: Optional[str] = None):
    """List all experiments."""
    platform = ExperimentPlatform()
    try:
        return {"ok": True, "experiments": platform.list_experiments(status)}
    finally:
        platform.close()


@router.get("/{experiment_id}")
def get_experiment(experiment_id: str):
    """Get full experiment details with analysis."""
    platform = ExperimentPlatform()
    try:
        result = platform.get_experiment(experiment_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return result
    finally:
        platform.close()


@router.get("/{experiment_id}/analyze")
def analyze_experiment(experiment_id: str):
    """Run statistical analysis on an experiment."""
    platform = ExperimentPlatform()
    try:
        return platform.analyze(experiment_id)
    finally:
        platform.close()
