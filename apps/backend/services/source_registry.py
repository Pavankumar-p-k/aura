"""Phase 9.1 — Knowledge Source Registry

Tracks everything AURA learns from and its processing lifecycle.

State machine:
  REGISTERED → EXTRACTING → CHUNKING → EMBEDDING → CONCEPT_ROUTING
  → GRAPH_UPDATE → CURRICULUM_UPDATE → COMPLETE
"""
import uuid, logging
from datetime import datetime, timezone
from typing import Optional, List

from database import SessionLocal
from models import (
    KnowledgeSource, KnowledgeSourceChunk, SourceRelationship,
    Concept, SOURCE_STAGES, SOURCE_TYPES,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)


class SourceRegistry:
    """Central registry for all knowledge sources."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Registration ──────────────────────────────────────────

    def register_source(self, source_type: str, title: str,
                        url: Optional[str] = None,
                        author: Optional[str] = None,
                        publisher: Optional[str] = None,
                        year: Optional[int] = None,
                        language: str = "en",
                        metadata: Optional[dict] = None) -> dict:
        if source_type not in SOURCE_TYPES:
            return {"error": f"Unknown source type '{source_type}'. Valid: {SOURCE_TYPES}"}

        source = KnowledgeSource(
            id=uuid.uuid4(),
            source_type=source_type,
            title=title,
            url=url,
            author=author,
            publisher=publisher,
            year=year,
            language=language,
            metadata_json=metadata or {},
        )
        self.db.add(source)
        self.db.commit()

        return self._source_to_dict(source)

    def get_source(self, source_id: str) -> dict:
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}
        return self._source_to_dict(source)

    def search_sources(self, query: str = "", source_type: Optional[str] = None,
                       status: Optional[str] = None, limit: int = 20) -> list:
        q = self.db.query(KnowledgeSource)

        if query:
            q = q.filter(KnowledgeSource.title.ilike(f"%{query}%"))
        if source_type:
            q = q.filter(KnowledgeSource.source_type == source_type)
        if status:
            q = q.filter(KnowledgeSource.status == status)

        sources = q.order_by(KnowledgeSource.created_at.desc()).limit(limit).all()
        return [self._source_to_dict(s) for s in sources]

    def list_sources(self, limit: int = 50) -> dict:
        total = self.db.query(sa_func.count(KnowledgeSource.id)).scalar() or 0

        sources = self.db.query(KnowledgeSource).order_by(
            KnowledgeSource.created_at.desc()
        ).limit(limit).all()

        type_counts = {}
        stage_counts = {}
        for s in self.db.query(KnowledgeSource).all():
            type_counts[s.source_type] = type_counts.get(s.source_type, 0) + 1
            stage_counts[s.processing_stage] = stage_counts.get(s.processing_stage, 0) + 1

        return {
            "total_sources": total,
            "by_type": type_counts,
            "by_stage": stage_counts,
            "sources": [self._source_to_dict(s) for s in sources],
        }

    def source_overview(self) -> dict:
        """Dashboard-level overview of the knowledge base."""
        total = self.db.query(sa_func.count(KnowledgeSource.id)).scalar() or 0
        total_chunks = self.db.query(
            sa_func.count(KnowledgeSourceChunk.id)
        ).scalar() or 0
        complete = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.processing_stage == "COMPLETE"
        ).count()
        pending = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.status == "REGISTERED"
        ).count()

        total_concepts = self.db.query(sa_func.count(Concept.id)).scalar() or 0

        # Chunks with concept links
        linked_chunks = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.concept_id.isnot(None)
        ).count()

        return {
            "total_sources": total,
            "total_chunks": total_chunks,
            "total_concepts": total_concepts,
            "complete_sources": complete,
            "pending_sources": pending,
            "concept_link_rate": round(linked_chunks / max(total_chunks, 1), 4),
            "chunks_per_source": round(total_chunks / max(total, 1), 1),
        }

    # ── Processing lifecycle ──────────────────────────────────

    def advance_stage(self, source_id: str) -> dict:
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}

        current_idx = SOURCE_STAGES.index(source.processing_stage)
        if current_idx >= len(SOURCE_STAGES) - 1:
            return {"error": "Already at final stage"}

        next_stage = SOURCE_STAGES[current_idx + 1]
        source.processing_stage = next_stage
        source.status = next_stage
        self.db.commit()

        return {"source_id": source_id, "previous_stage": SOURCE_STAGES[current_idx],
                "current_stage": next_stage}

    def set_stage(self, source_id: str, stage: str) -> dict:
        if stage not in SOURCE_STAGES:
            return {"error": f"Invalid stage '{stage}'. Valid: {SOURCE_STAGES}"}

        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}

        source.processing_stage = stage
        source.status = stage
        self.db.commit()

        return {"source_id": source_id, "current_stage": stage}

    def update_confidence(self, source_id: str, confidence: float) -> dict:
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}

        source.confidence = max(0.0, min(1.0, confidence))
        self.db.commit()

        return {"source_id": source_id, "confidence": source.confidence}

    # ── Chunk management ──────────────────────────────────────

    def add_chunks(self, source_id: str, chunks: list) -> dict:
        """Add extracted chunks to a source.

        chunks: [{"text": ..., "chunk_index": 0, "page_number": 1, "section": "..."}]
        """
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}

        added = 0
        for c in chunks:
            chunk = KnowledgeSourceChunk(
                id=uuid.uuid4(),
                source_id=sid,
                chunk_index=c.get("chunk_index", added),
                text=c["text"],
                page_number=c.get("page_number"),
                section=c.get("section"),
                token_count=c.get("token_count", len(c["text"].split())),
            )
            self.db.add(chunk)
            added += 1

        source.chunk_count = (source.chunk_count or 0) + added
        self.db.commit()

        return {"source_id": source_id, "chunks_added": added, "total_chunks": source.chunk_count}

    def get_chunks(self, source_id: str, limit: int = 50) -> list:
        sid = uuid.UUID(source_id)
        chunks = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.source_id == sid
        ).order_by(KnowledgeSourceChunk.chunk_index).limit(limit).all()

        return [{
            "id": str(c.id),
            "chunk_index": c.chunk_index,
            "text_preview": c.text[:200] if c.text else "",
            "page_number": c.page_number,
            "section": c.section,
            "token_count": c.token_count,
            "concept_id": str(c.concept_id) if c.concept_id else None,
        } for c in chunks]

    def link_chunk_to_concept(self, chunk_id: str, concept_id: str) -> dict:
        cid = uuid.UUID(chunk_id)
        concid = uuid.UUID(concept_id)
        chunk = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.id == cid
        ).first()
        if not chunk:
            return {"error": "Chunk not found"}

        chunk.concept_id = concid

        # Update concept count on source
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == chunk.source_id
        ).first()
        if source:
            linked = self.db.query(KnowledgeSourceChunk).filter(
                KnowledgeSourceChunk.source_id == source.id,
                KnowledgeSourceChunk.concept_id.isnot(None),
            ).count()
            source.concept_count = linked

        self.db.commit()
        return {"ok": True, "source_id": str(chunk.source_id), "concept_id": concept_id}

    # ── Source relationships ─────────────────────────────────

    def add_relationship(self, source_id: str, related_source_id: str,
                         relationship_type: str, strength: float = 0.5,
                         evidence: Optional[str] = None) -> dict:
        if relationship_type not in ["similar", "contradicts", "extends",
                                      "prerequisite", "supersedes"]:
            return {"error": f"Invalid relationship type '{relationship_type}'"}

        sid = uuid.UUID(source_id)
        rsid = uuid.UUID(related_source_id)

        existing = self.db.query(SourceRelationship).filter(
            SourceRelationship.source_id == sid,
            SourceRelationship.related_source_id == rsid,
        ).first()

        if existing:
            return {"error": "Relationship already exists"}

        rel = SourceRelationship(
            id=uuid.uuid4(),
            source_id=sid,
            related_source_id=rsid,
            relationship_type=relationship_type,
            strength=strength,
            evidence=evidence,
        )
        self.db.add(rel)
        self.db.commit()

        return {
            "ok": True,
            "relationship_id": str(rel.id),
            "type": relationship_type,
        }

    def get_relationships(self, source_id: str) -> list:
        sid = uuid.UUID(source_id)
        rels = self.db.query(SourceRelationship).filter(
            (SourceRelationship.source_id == sid) |
            (SourceRelationship.related_source_id == sid)
        ).all()

        results = []
        for r in rels:
            is_incoming = r.related_source_id == sid
            other_id = r.related_source_id if r.source_id == sid else r.source_id
            other = self.db.query(KnowledgeSource).filter(
                KnowledgeSource.id == other_id
            ).first()
            results.append({
                "relationship_id": str(r.id),
                "source_id": str(r.source_id),
                "related_source_id": str(r.related_source_id),
                "relationship_type": r.relationship_type,
                "strength": r.strength,
                "direction": "incoming" if is_incoming else "outgoing",
                "related_title": other.title if other else "Unknown",
                "related_type": other.source_type if other else "Unknown",
            })

        return results

    # ── Helpers ───────────────────────────────────────────────

    def _source_to_dict(self, source: KnowledgeSource) -> dict:
        chunk_count = self.db.query(sa_func.count(KnowledgeSourceChunk.id)).filter(
            KnowledgeSourceChunk.source_id == source.id
        ).scalar() or 0

        concept_count = self.db.query(sa_func.count(KnowledgeSourceChunk.id)).filter(
            KnowledgeSourceChunk.source_id == source.id,
            KnowledgeSourceChunk.concept_id.isnot(None),
        ).scalar() or 0

        rel_count = self.db.query(sa_func.count(SourceRelationship.id)).filter(
            (SourceRelationship.source_id == source.id) |
            (SourceRelationship.related_source_id == source.id)
        ).scalar() or 0

        return {
            "id": str(source.id),
            "source_type": source.source_type,
            "title": source.title,
            "url": source.url,
            "author": source.author,
            "publisher": source.publisher,
            "year": source.year,
            "language": source.language,
            "status": source.status,
            "processing_stage": source.processing_stage,
            "confidence": source.confidence,
            "chunk_count": chunk_count,
            "concept_count": concept_count,
            "relationship_count": rel_count,
            "metadata": source.metadata_json,
            "created_at": source.created_at.isoformat() if source.created_at else None,
            "updated_at": source.updated_at.isoformat() if source.updated_at else None,
        }
