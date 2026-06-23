"""Phase 8.96D — Evidence Operations Layer API

  D1 — Exposure Scheduler
  D2 — Experiment Traffic Router
  D3 — Evidence Forecasting
  D4 — Drift Monitoring
"""
from fastapi import APIRouter, HTTPException, Query
from typing import Optional

from services.evidence_operations import (
    ExposureScheduler,
    ExperimentTrafficRouter,
    EvidenceForecast,
    DriftMonitor,
)

router = APIRouter(prefix="/api/ops", tags=["evidence-operations"])


# ──────────────────────────────────────────────────────────
# D1 — Exposure Scheduler
# ──────────────────────────────────────────────────────────

@router.get("/scheduler")
def get_schedule(capacity: int = Query(20, description="Daily intervention capacity")):
    """Compute exposure allocation plan to drive evidence debt to zero."""
    sched = ExposureScheduler()
    try:
        return {"ok": True, **sched.compute_schedule(total_daily_capacity=capacity)}
    finally:
        sched.close()


@router.get("/scheduler/acquisition-rate")
def acquisition_rate():
    """Average completed interventions per day over last 7 days."""
    sched = ExposureScheduler()
    try:
        return {"ok": True, "daily_acquisition_rate": sched.get_daily_acquisition_rate()}
    finally:
        sched.close()


# ──────────────────────────────────────────────────────────
# D2 — Experiment Traffic Router
# ──────────────────────────────────────────────────────────

@router.get("/router/status")
def router_status():
    """Current router configuration and experiment capacity."""
    router_svc = ExperimentTrafficRouter()
    try:
        return {"ok": True, **router_svc.router_status()}
    finally:
        router_svc.close()


@router.post("/router/route/{student_id}/{concept_id}")
def route_request(student_id: str, concept_id: str,
                   intervention_type: Optional[str] = Query(None)):
    """Route an intervention request: try experiment first, fall back to exposure controller."""
    router_svc = ExperimentTrafficRouter()
    try:
        return {"ok": True, **router_svc.route(student_id, concept_id, intervention_type)}
    finally:
        router_svc.close()


# ──────────────────────────────────────────────────────────
# D3 — Evidence Forecasting
# ──────────────────────────────────────────────────────────

@router.get("/forecast")
def get_forecast():
    """ETA to Alpha and Production gates based on current acquisition rate."""
    forecast = EvidenceForecast()
    try:
        return {"ok": True, **forecast.get_forecast()}
    finally:
        forecast.close()


# ──────────────────────────────────────────────────────────
# D4 — Drift Monitoring
# ──────────────────────────────────────────────────────────

@router.get("/drift")
def get_drift():
    """Detect drift in ELG, strategy rankings, and policy metrics."""
    monitor = DriftMonitor()
    try:
        return {"ok": True, **monitor.compute_drift()}
    finally:
        monitor.close()


@router.get("/drift/status")
def drift_status():
    """Quick health check: has drift been detected?"""
    monitor = DriftMonitor()
    try:
        return {"ok": True, **monitor.status()}
    finally:
        monitor.close()
