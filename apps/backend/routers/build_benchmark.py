"""Phase 13.1 — Build Benchmark API

Endpoints for running build benchmarks, viewing results, and promotion status.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional, List

from core.build_benchmark.runner import BenchmarkRunner
from core.build_benchmark.benchmark_store import (
    BenchmarkStore, ActivityGraphService, CalibrationStore,
)

router = APIRouter(prefix="/api/build-benchmark", tags=["build-benchmark"])


class RunSingleRequest(BaseModel):
    goal: str


class RunBatchRequest(BaseModel):
    goals: list[str]


@router.post("/run")
def run_single(req: RunSingleRequest):
    """Run both builders on a single goal."""
    runner = BenchmarkRunner()
    try:
        result = runner.run_single(req.goal)
        if not result.get("ok"):
            raise HTTPException(status_code=500, detail=result.get("error", "Unknown error"))
        return result
    finally:
        runner.close()


@router.post("/run-batch")
def run_batch(req: RunBatchRequest):
    """Run both builders on multiple goals."""
    runner = BenchmarkRunner()
    try:
        result = runner.run_batch(req.goals)
        if not result.get("ok"):
            raise HTTPException(status_code=500, detail=result.get("error", "Unknown error"))
        return result
    finally:
        runner.close()


@router.get("/history/{benchmark_id}")
def get_history(benchmark_id: str):
    """Get full benchmark history."""
    runner = BenchmarkRunner()
    try:
        return runner.get_benchmark_history(benchmark_id)
    finally:
        runner.close()


# ── ActivityGraph ──

@router.get("/activity/{node_id}")
def get_activity_node(node_id: str):
    """Get an activity graph node."""
    svc = ActivityGraphService()
    try:
        node = svc.get_node(node_id)
        if not node:
            raise HTTPException(status_code=404, detail="Node not found")
        return node
    finally:
        svc.close()


@router.get("/activity/{root_id}/subgraph")
def get_activity_subgraph(root_id: str):
    """Get full subgraph rooted at node."""
    svc = ActivityGraphService()
    try:
        return svc.get_subgraph(root_id)
    finally:
        svc.close()


@router.get("/activity")
def list_activity(
    node_type: str,
    status: Optional[str] = None,
    limit: int = Query(default=50, le=200),
):
    """Query activity nodes by type."""
    svc = ActivityGraphService()
    try:
        nodes = svc.query_by_type(node_type, status, limit)
        return {"ok": True, "nodes": nodes, "count": len(nodes)}
    finally:
        svc.close()


# ── Calibration ──

@router.get("/calibration/{domain}")
def get_calibration_params(domain: str):
    """Get all calibration params for a domain."""
    cal = CalibrationStore()
    try:
        return cal.get_domain_params(domain)
    finally:
        cal.close()


@router.get("/calibration/{domain}/{param_name}")
def get_calibration_param(domain: str, param_name: str):
    """Get a calibration parameter (latest version)."""
    cal = CalibrationStore()
    try:
        param = cal.get_param(domain, param_name)
        if not param:
            raise HTTPException(status_code=404, detail="Parameter not found")
        return param
    finally:
        cal.close()


@router.get("/calibration/{domain}/{param_name}/history")
def get_calibration_history(domain: str, param_name: str):
    """Get full version history of a calibration parameter."""
    cal = CalibrationStore()
    try:
        return {"domain": domain, "param_name": param_name,
                "history": cal.get_history(domain, param_name)}
    finally:
        cal.close()


@router.get("/calibration/{domain}/{param_name}/stability")
def get_calibration_stability(domain: str, param_name: str,
                               window: int = Query(default=5, le=20)):
    """Check stability of a calibration parameter."""
    cal = CalibrationStore()
    try:
        return cal.compare_stability(domain, param_name, window)
    finally:
        cal.close()
