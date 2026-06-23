"""Phase 8.7 — Outcome Analytics API

Endpoints for cohort analysis, strategy ranking, and insight generation.
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from services.outcome_analytics import OutcomeAnalytics

router = APIRouter(prefix="/api/outcomes", tags=["outcomes"])


@router.post("/refresh")
def refresh_analytics():
    """Recompute all analytic tables from raw intervention data."""
    engine = OutcomeAnalytics()
    try:
        return engine.refresh_all()
    finally:
        engine.close()


@router.get("/strategies/best-for-beginner")
def best_for_beginner():
    """Which strategy works best for beginners (pre_mastery < 0.3)?"""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "rankings": engine.best_for_beginner()}
    finally:
        engine.close()


@router.get("/strategies/best-for-concept/{concept_id}")
def best_for_concept(concept_id: str):
    """Which interventions work best for this concept?"""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "rankings": engine.best_for_concept(concept_id)}
    finally:
        engine.close()


@router.get("/sources")
def source_comparison():
    """Compare intervention sources (planner vs policy_engine vs agent)."""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "sources": engine.source_comparison()}
    finally:
        engine.close()


@router.get("/interventions")
def intervention_comparison():
    """Compare all intervention types overall."""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "interventions": engine.intervention_comparison()}
    finally:
        engine.close()


@router.get("/concepts")
def concept_effectiveness(
    intervention_type: Optional[str] = Query(None, description="Filter by intervention type"),
):
    """Which concepts respond best to which interventions."""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "concepts": engine.concept_effectiveness_ranking(intervention_type)}
    finally:
        engine.close()


@router.get("/predictors")
def mastery_predictors():
    """What predicts mastery growth?"""
    engine = OutcomeAnalytics()
    try:
        return engine.mastery_predictors()
    finally:
        engine.close()


@router.get("/insights")
def generate_insights():
    """Auto-generated findings from outcome data."""
    engine = OutcomeAnalytics()
    try:
        return {"ok": True, "insights": engine.generate_insights()}
    finally:
        engine.close()


@router.get("/rankings/{rank_type}")
def get_rankings(
    rank_type: str = "overall",
    dimension_key: str = Query(default="all", alias="dimension"),
):
    """Get cached strategy rankings."""
    engine = OutcomeAnalytics()
    try:
        return {
            "ok": True,
            "rank_type": rank_type,
            "dimension_key": dimension_key,
            "rankings": engine.strategy_rankings(rank_type, dimension_key),
        }
    finally:
        engine.close()
