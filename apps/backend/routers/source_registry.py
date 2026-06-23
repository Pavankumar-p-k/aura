"""Phase 9.1 — Source Registry API

Endpoints for registering, tracking, and linking knowledge sources.
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from typing import Optional, List
from services.source_registry import SourceRegistry

router = APIRouter(prefix="/api/sources", tags=["sources"])


class RegisterSourceRequest(BaseModel):
    source_type: str
    title: str
    url: Optional[str] = None
    author: Optional[str] = None
    publisher: Optional[str] = None
    year: Optional[int] = None
    language: str = "en"
    metadata: Optional[dict] = None


class AddChunksRequest(BaseModel):
    chunks: list


class LinkChunkRequest(BaseModel):
    chunk_id: str
    concept_id: str


class AddRelationshipRequest(BaseModel):
    related_source_id: str
    relationship_type: str
    strength: float = 0.5
    evidence: Optional[str] = None


@router.post("/register")
def register_source(req: RegisterSourceRequest):
    engine = SourceRegistry()
    try:
        result = engine.register_source(**req.dict())
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, "source": result}
    finally:
        engine.close()


@router.get("/{source_id}")
def get_source(source_id: str):
    engine = SourceRegistry()
    try:
        result = engine.get_source(source_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, "source": result}
    finally:
        engine.close()


@router.get("/")
def list_sources(limit: int = 50):
    engine = SourceRegistry()
    try:
        return {"ok": True, **engine.list_sources(limit)}
    finally:
        engine.close()


@router.get("/search")
def search_sources(query: str = "", source_type: Optional[str] = None,
                   status: Optional[str] = None, limit: int = 20):
    engine = SourceRegistry()
    try:
        return {"ok": True, "sources": engine.search_sources(query, source_type, status, limit)}
    finally:
        engine.close()


@router.get("/overview")
def source_overview():
    engine = SourceRegistry()
    try:
        return {"ok": True, **engine.source_overview()}
    finally:
        engine.close()


@router.post("/{source_id}/advance")
def advance_stage(source_id: str):
    engine = SourceRegistry()
    try:
        result = engine.advance_stage(source_id)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/{source_id}/stage")
def set_stage(source_id: str, stage: str = Query(...)):
    engine = SourceRegistry()
    try:
        result = engine.set_stage(source_id, stage)
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/{source_id}/confidence")
def update_confidence(source_id: str, confidence: float = Query(...)):
    engine = SourceRegistry()
    try:
        result = engine.update_confidence(source_id, confidence)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/{source_id}/chunks")
def add_chunks(source_id: str, req: AddChunksRequest):
    engine = SourceRegistry()
    try:
        result = engine.add_chunks(source_id, req.chunks)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/{source_id}/chunks")
def get_chunks(source_id: str, limit: int = 50):
    engine = SourceRegistry()
    try:
        return {"ok": True, "chunks": engine.get_chunks(source_id, limit)}
    finally:
        engine.close()


@router.post("/chunks/link")
def link_chunk(req: LinkChunkRequest):
    engine = SourceRegistry()
    try:
        result = engine.link_chunk_to_concept(req.chunk_id, req.concept_id)
        if "error" in result:
            raise HTTPException(status_code=404, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.post("/{source_id}/relationships")
def add_relationship(source_id: str, req: AddRelationshipRequest):
    engine = SourceRegistry()
    try:
        result = engine.add_relationship(
            source_id, req.related_source_id, req.relationship_type,
            req.strength, req.evidence,
        )
        if "error" in result:
            raise HTTPException(status_code=400, detail=result["error"])
        return {"ok": True, **result}
    finally:
        engine.close()


@router.get("/{source_id}/relationships")
def get_relationships(source_id: str):
    engine = SourceRegistry()
    try:
        return {"ok": True, "relationships": engine.get_relationships(source_id)}
    finally:
        engine.close()
