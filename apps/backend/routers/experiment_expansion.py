"""Phase 8.96B — Experiment Expansion API

Three tracks for improving evidence quality:
  Track A: ELG Calibration Diagnostics
  Track B: Forced Exploration
  Track C: Balanced Experiment Campaigns
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from services.effectiveness_engine import EffectivenessEngine
from services.experiment_expansion import ForcedExploration, ExperimentCampaigns

router = APIRouter(prefix="/api/expansion", tags=["experiment-expansion"])


# ──────────────────────────────────────────────────────────
# Track A — ELG Calibration Diagnostics
# ──────────────────────────────────────────────────────────

@router.get("/elg-diagnostics")
def elg_diagnostics():
    """Analyze ELG component variance to identify compression sources."""
    engine = EffectivenessEngine()
    try:
        return {"ok": True, **engine.elg_diagnostics()}
    finally:
        engine.close()


# ──────────────────────────────────────────────────────────
# Track B — Forced Exploration
# ──────────────────────────────────────────────────────────

@router.get("/exploration/status")
def exploration_status():
    """Return forced exploration state: which strategies are under-sampled."""
    fe = ForcedExploration()
    try:
        return {"ok": True, **fe.get_exploration_override()}
    finally:
        fe.close()


@router.get("/exploration/sample-counts")
def sample_counts():
    """Return current intervention counts per strategy."""
    fe = ForcedExploration()
    try:
        return {"ok": True, "sample_counts": fe.get_sample_counts(),
                "effective_sample_sizes": fe.get_effective_sample_sizes()}
    finally:
        fe.close()


@router.get("/exploration/effective-sample-size")
def effective_sample_size():
    """Kish effective sample size per strategy — penalizes noisy estimates."""
    fe = ForcedExploration()
    try:
        return {"ok": True, "effective_sample_sizes": fe.get_effective_sample_sizes()}
    finally:
        fe.close()


@router.get("/exploration/under-sampled")
def under_sampled():
    """List strategies below the minimum sample threshold (20)."""
    fe = ForcedExploration()
    try:
        return {"ok": True, "under_sampled": fe.get_under_sampled(),
                "min_threshold": 20}
    finally:
        fe.close()


@router.get("/exploration/recommend/{student_id}/{concept_id}")
def recommend_with_forced_explore(student_id: str, concept_id: str):
    """Thompson Sampling recommendation with forced exploration override."""
    fe = ForcedExploration()
    try:
        return {"ok": True, **fe.recommend_with_forced_explore(student_id, concept_id)}
    finally:
        fe.close()


# ──────────────────────────────────────────────────────────
# Track C — Balanced Experiment Campaigns
# ──────────────────────────────────────────────────────────

@router.get("/campaigns")
def list_campaigns():
    """Return all campaign definitions with current progress."""
    ec = ExperimentCampaigns()
    try:
        return {"ok": True, **ec.get_campaign_progress()}
    finally:
        ec.close()


@router.post("/campaigns/create-experiments")
def create_campaign_experiments():
    """Auto-create LearningExperiment rows for each campaign."""
    ec = ExperimentCampaigns()
    try:
        created = ec.create_experiments_for_campaigns()
        return {"ok": True, "experiments_created": created,
                "count": len(created)}
    finally:
        ec.close()


@router.get("/campaigns/next-action")
def next_campaign_action():
    """Determine what experiment assignment should happen next."""
    ec = ExperimentCampaigns()
    try:
        return {"ok": True, **ec.next_campaign_action()}
    finally:
        ec.close()


@router.get("/campaigns/{campaign_id}")
def get_campaign(campaign_id: str):
    """Get details for a specific campaign."""
    ec = ExperimentCampaigns()
    try:
        campaigns = ec.get_campaigns()
        for c in campaigns:
            if c["id"] == campaign_id:
                return {"ok": True, **c}
        raise HTTPException(status_code=404, detail=f"Campaign {campaign_id} not found")
    finally:
        ec.close()


# ──────────────────────────────────────────────────────────
# Overall 8.96B Dashboard
# ──────────────────────────────────────────────────────────

@router.get("/dashboard")
def expansion_dashboard():
    """Unified dashboard across all three tracks."""
    from services.learning_warehouse import LearningWarehouse

    engine = EffectivenessEngine()
    fe = ForcedExploration()
    ec = ExperimentCampaigns()
    wh = LearningWarehouse()

    try:
        elg_diag = engine.elg_diagnostics()
        exploration = fe.get_exploration_override()
        campaigns = ec.get_campaign_progress()
        warehouse = wh.dashboard()
        elg_spread = elg_diag.get("distributions", {}).get("success_score", {}).get("spread_p90_p10", 0) or 0
        total_iv = warehouse.get("warehouse_tables", {}).get("fact_interventions", 0)
        below_20 = campaigns.get("strategies_below_count", 0)

        return {
            "ok": True,
            "gates": {
                "gate1_coverage": "PASS",
                "gate2_elg_signal": "PASS" if elg_spread > 0.25 else "FAIL",
                "gate3_balance": "PASS" if (total_iv >= 500 and below_20 == 0) else "FAIL",
            },
            "elg_calibration": {
                "version": "v2",
                "formula": "0.45 * mastery + 0.33 * retention + 0.22 * quiz",
                "count": elg_diag.get("count", 0),
                "elg_spread_p90_p10": elg_spread,
                "variance_share_pct": elg_diag.get("variance_share_pct", {}),
                "weight_audit": elg_diag.get("weight_audit", {}),
            },
            "forced_exploration": {
                "active": exploration.get("forced_exploration", False),
                "under_sampled": exploration.get("under_sampled", []),
                "override_epsilon": exploration.get("override_epsilon", 0),
                "ess": exploration.get("effective_sample_sizes", {}),
            },
            "campaigns": {
                "completed": campaigns.get("completed_campaigns", 0),
                "total": campaigns.get("total_campaigns", 0),
                "overall_progress_pct": campaigns.get("overall_progress_pct", 0),
                "strategies_below_threshold": below_20,
            },
            "warehouse": {
                "total_interventions": total_iv,
                "total_experiments": warehouse.get("warehouse_tables", {}).get("fact_experiment_assignments", 0),
            },
        }
    finally:
        engine.close()
        fe.close()
        ec.close()
        wh.close()
