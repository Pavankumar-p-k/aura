"""Phase 8.96C.5 — Evidence Operations Layer API

Four components:
  1. Power-aware assignment (upgraded priority in ExposureController)
  2. Experiment auto-termination
  3. Evidence debt dashboard
  4. Policy confidence gates
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from services.evidence_acquisition import (
    ExposureController,
    ExperimentMonitor,
    EvidenceDashboard,
)

router = APIRouter(prefix="/api/evidence", tags=["evidence-acquisition"])


# ──────────────────────────────────────────────────────────
# 8.96C.1 — Exposure Controller (power-aware)
# ──────────────────────────────────────────────────────────

@router.get("/exposure/priorities/{student_id}/{concept_id}")
def exposure_priorities(student_id: str, concept_id: str):
    """Compute exploration priority scores (power-aware: includes expected info gain)."""
    ctrl = ExposureController()
    try:
        return {"ok": True, **ctrl.get_priority_scores(student_id, concept_id)}
    finally:
        ctrl.close()


@router.get("/exposure/recommend/{student_id}/{concept_id}")
def exposure_recommend(student_id: str, concept_id: str):
    """Recommend a strategy based on exposure priority + info gain."""
    ctrl = ExposureController()
    try:
        return {"ok": True, **ctrl.recommend_exposure(student_id, concept_id)}
    finally:
        ctrl.close()


@router.get("/exposure/dashboard")
def exposure_dashboard():
    """Exposure controller status overview."""
    ctrl = ExposureController()
    try:
        return {"ok": True, **ctrl.exposure_dashboard()}
    finally:
        ctrl.close()


# ──────────────────────────────────────────────────────────
# 8.96C.2 — Experiment Monitor + Auto-Termination
# ──────────────────────────────────────────────────────────

@router.get("/experiments")
def experiment_overview():
    """Summary across all experiments with auto-termination classification."""
    monitor = ExperimentMonitor()
    try:
        return {"ok": True, **monitor.overview()}
    finally:
        monitor.close()


@router.get("/experiments/{experiment_id}")
def experiment_detail(experiment_id: str):
    """Detailed status for a single experiment with classification."""
    monitor = ExperimentMonitor()
    try:
        result = monitor.get_experiment_detail(experiment_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        monitor.close()


@router.post("/experiments/{experiment_id}/auto-terminate")
def auto_terminate_experiment(experiment_id: str):
    """Auto-terminate experiment if power >= 0.8 and effect size is stable.

    Returns the classification and whether termination was triggered.
    """
    monitor = ExperimentMonitor()
    try:
        detail = monitor.get_experiment_detail(experiment_id)
        if "error" in detail:
            raise HTTPException(status_code=404, detail=detail["error"])

        classification = detail.get("classification", {})
        if classification.get("auto_terminate"):
            # The experiment is conclusive — mark it completed
            from services.experiment_platform import ExperimentPlatform
            platform = ExperimentPlatform()
            try:
                result = platform.complete_experiment(experiment_id)
                if "error" in result:
                    return {"ok": False, "terminated": False, "error": result["error"],
                            "classification": classification}
                return {"ok": True, "terminated": True, "classification": classification,
                        "result": result}
            finally:
                platform.close()
        return {"ok": True, "terminated": False, "classification": classification}
    finally:
        monitor.close()


# ──────────────────────────────────────────────────────────
# 8.96C.5.3 — Evidence Debt
# ──────────────────────────────────────────────────────────

@router.get("/debt")
def evidence_debt(target: int = Query(20, description="Target samples per strategy")):
    """Evidence debt: remaining samples needed per strategy."""
    dash = EvidenceDashboard()
    try:
        return {"ok": True, **dash.get_evidence_debt(target=target)}
    finally:
        dash.close()


# ──────────────────────────────────────────────────────────
# 8.96C.5.4 — Policy Confidence Gates
# ──────────────────────────────────────────────────────────

@router.get("/policy-confidence/{student_id}/{concept_id}")
def policy_confidence(student_id: str, concept_id: str):
    """Policy recommendation with ESS-based confidence gating.

    Refuses strong recommendations when ESS < threshold.
    """
    dash = EvidenceDashboard()
    try:
        return {"ok": True, **dash.get_policy_confidence(student_id, concept_id)}
    finally:
        dash.close()


# ──────────────────────────────────────────────────────────
# 8.96C.3 — Evidence Health Dashboard
# ──────────────────────────────────────────────────────────

@router.get("/readiness")
def evidence_readiness():
    """8.97 readiness percentages (alpha / production)."""
    dash = EvidenceDashboard()
    try:
        return {"ok": True, **dash.get_readiness()}
    finally:
        dash.close()


@router.get("/dashboard")
def evidence_dashboard():
    """One-page unified health dashboard."""
    dash = EvidenceDashboard()
    try:
        return {"ok": True, **dash.full_dashboard()}
    finally:
        dash.close()


@router.get("/weekly-report")
def weekly_report(prev_debt: int = 0):
    """Structured weekly evidence summary with human-readable report."""
    dash = EvidenceDashboard()
    try:
        return {"ok": True, **dash.weekly_report(prev_debt)}
    finally:
        dash.close()
