"""Phase 8.96 — Learning Data Warehouse API

Endpoints for ETL refresh and dimensional queries.
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from services.learning_warehouse import LearningWarehouse

router = APIRouter(prefix="/api/warehouse", tags=["warehouse"])


@router.post("/refresh")
def refresh_warehouse():
    """Run full ETL pipeline from operational tables to warehouse."""
    wh = LearningWarehouse()
    try:
        return wh.refresh_all()
    finally:
        wh.close()


@router.get("/query/interventions")
def query_interventions(
    student_id: Optional[str] = Query(None),
    concept_id: Optional[str] = Query(None),
    intervention_type: Optional[str] = Query(None),
    cohort: Optional[str] = Query(None),
    policy_type: Optional[str] = Query(None),
    min_elg: Optional[float] = Query(None),
    max_elg: Optional[float] = Query(None),
    limit: int = Query(100),
):
    """Query intervention fact table with filters."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, "results": wh.query_interventions(
            student_id=student_id, concept_id=concept_id,
            intervention_type=intervention_type, cohort=cohort,
            policy_type=policy_type, min_elg=min_elg, max_elg=max_elg,
            limit=limit,
        )}
    finally:
        wh.close()


@router.get("/aggregate/{dimension}")
def aggregate_by(dimension: str, metric: str = Query("elg")):
    """Group interventions by a dimension (cohort, intervention_type, policy_type)."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, "dimension": dimension, "metric": metric, "results": wh.aggregate_by_dimension(dimension, metric)}
    finally:
        wh.close()


@router.get("/cross/{dim1}/{dim2}")
def cross_dimension(dim1: str, dim2: str):
    """Pivot table across two dimensions."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, "results": wh.cross_dimension(dim1, dim2)}
    finally:
        wh.close()


@router.get("/experiments")
def experiment_comparison(experiment_id: Optional[str] = Query(None)):
    """Compare ELG across experiment arms."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, "results": wh.experiment_arm_comparison(experiment_id)}
    finally:
        wh.close()


@router.get("/policy-calibration")
def policy_calibration():
    """Show calibration error by policy type."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, "results": wh.policy_calibration()}
    finally:
        wh.close()


@router.get("/dashboard")
def warehouse_dashboard():
    """High-level warehouse summary."""
    wh = LearningWarehouse()
    try:
        return {"ok": True, **wh.dashboard()}
    finally:
        wh.close()
