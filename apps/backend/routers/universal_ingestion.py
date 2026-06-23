"""Phase 9.2 — Universal Ingestion API

Endpoints for running and monitoring the ingestion pipeline.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional
from services.universal_ingestion import UniversalIngestionService

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])


@router.post("/ingest/{source_id}")
def ingest_source(source_id: str):
    """Run the full ingestion pipeline for a source."""
    engine = UniversalIngestionService()
    try:
        result = engine.ingest(source_id)
        if "error" in result and "run" not in result:
            raise HTTPException(status_code=400, detail=result["error"])
        status_code = 200 if result.get("run", {}).get("status") != "FAILED" else 500
        return {"ok": status_code == 200, "run": result.get("run", result)}
    finally:
        engine.close()


@router.post("/reprocess/{source_id}")
def reprocess_source(source_id: str):
    """Re-process a source using stored artifacts."""
    engine = UniversalIngestionService()
    try:
        result = engine.reprocess(source_id)
        if "error" in result and "run" not in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, "run": result.get("run", result)}
    finally:
        engine.close()


@router.get("/runs")
def get_runs(source_id: Optional[str] = None, limit: int = 20):
    """List ingestion runs."""
    engine = UniversalIngestionService()
    try:
        return {"ok": True, "runs": engine.get_runs(source_id, limit)}
    finally:
        engine.close()


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    """Get a specific ingestion run."""
    engine = UniversalIngestionService()
    try:
        result = engine.get_run(run_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, "run": result}
    finally:
        engine.close()


@router.get("/pipeline-status")
def pipeline_status():
    """Dashboard view of pipeline health."""
    engine = UniversalIngestionService()
    try:
        return {"ok": True, **engine.get_pipeline_status()}
    finally:
        engine.close()
