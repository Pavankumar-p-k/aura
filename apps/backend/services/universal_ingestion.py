"""Phase 9.2 — Universal Ingestion Pipeline

Every source enters here. Never again build per-type pipelines.

Flow:
  REGISTERED → EXTRACTOR → NORMALIZER → CHUNKER → EMBEDDER
  → SEMANTIC_ROUTER → GRAPH_UPDATE → CURRICULUM_UPDATE → COMPLETE

Every stage emits observability data to IngestionRun.
"""
import uuid, logging, time, traceback
from datetime import datetime, timezone
from typing import Optional, Type

from database import SessionLocal
from models import (
    KnowledgeSource, KnowledgeSourceChunk, IngestionRun,
    ExtractionArtifact, Concept, SOURCE_STAGES,
)
from sqlalchemy import func as sa_func
from services.normalized_document import NormalizedDocument
from services.extractors import SourceExtractor
from services.extractors.text_extractor import TextExtractor
from services.source_registry import SourceRegistry

logger = logging.getLogger(__name__)

# Extractor registry — add new extractors here
EXTRACTOR_REGISTRY: list[Type[SourceExtractor]] = [
    TextExtractor,
]

INGESTION_STAGES = [
    "EXTRACTOR", "NORMALIZER", "CHUNKER", "EMBEDDER",
    "SEMANTIC_ROUTER", "GRAPH_UPDATE", "CURRICULUM_UPDATE", "COMPLETE",
]


class UniversalIngestionService:
    """Orchestrates the full ingestion pipeline for any source type."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def ingest(self, source_id: str) -> dict:
        """Run the full pipeline for a source. Returns the run record."""
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if not source:
            return {"error": "Source not found"}

        # Create ingestion run
        run = IngestionRun(
            id=uuid.uuid4(),
            source_id=sid,
            status="RUNNING",
            stage="EXTRACTOR",
        )
        self.db.add(run)
        self.db.commit()

        start_time = time.time()
        try:
            self._set_stage(source, "EXTRACTOR")
            doc = self._run_extractor(source, run)
            self._advance_run(run, "NORMALIZER")

            self._set_stage(source, "NORMALIZER")
            doc = self._run_normalizer(doc, source)
            self._advance_run(run, "CHUNKER")

            self._set_stage(source, "CHUNKER")
            chunk_ids = self._run_chunker(doc, source)
            self._advance_run(run, "EMBEDDER")

            self._set_stage(source, "EMBEDDER")
            self._run_embedder(chunk_ids, doc)
            self._advance_run(run, "SEMANTIC_ROUTER")

            self._set_stage(source, "SEMANTIC_ROUTER")
            self._run_semantic_router(chunk_ids, doc)
            self._advance_run(run, "GRAPH_UPDATE")

            self._set_stage(source, "GRAPH_UPDATE")
            self._run_graph_update(doc, source)
            self._advance_run(run, "CURRICULUM_UPDATE")

            self._set_stage(source, "CURRICULUM_UPDATE")
            self._run_curriculum_update(doc)
            self._complete(source, run, start_time)

            return self._run_to_dict(run)

        except Exception as e:
            run.status = "FAILED"
            run.error_message = traceback.format_exc()
            run.completed_at = datetime.now(timezone.utc)
            run.duration_ms = int((time.time() - start_time) * 1000)
            source.status = "FAILED"
            self.db.commit()
            logger.error(f"Ingestion failed for source {source_id}: {e}")
            return {"error": str(e), "run": self._run_to_dict(run)}

    # ── Pipeline stages ──────────────────────────────────────

    def _set_stage(self, source, stage):
        source.processing_stage = stage
        source.status = stage
        self.db.commit()

    def _advance_run(self, run, next_stage):
        run.stage = next_stage
        self.db.commit()

    def _run_extractor(self, source, run) -> NormalizedDocument:
        raw_content = None
        metadata = source.metadata_json or {}

        # Check for existing artifact
        artifact = self.db.query(ExtractionArtifact).filter(
            ExtractionArtifact.source_id == source.id,
        ).first()
        if artifact:
            raw_content = artifact.raw_content
            metadata.update(artifact.metadata_json or {})

        # Find the right extractor
        extractor = self._select_extractor(source.source_type)
        doc = extractor.extract(
            source_id=str(source.id),
            raw_content=raw_content,
            metadata={
                "title": source.title,
                "source_type": source.source_type,
                "author": source.author,
                "url": source.url,
                **metadata,
            },
        )
        return doc

    def _select_extractor(self, source_type: str) -> SourceExtractor:
        for ExtractorClass in EXTRACTOR_REGISTRY:
            inst = ExtractorClass()
            if source_type in inst.supported_types:
                return inst
        # Fallback to text
        return TextExtractor()

    def _run_normalizer(self, doc: NormalizedDocument, source) -> NormalizedDocument:
        # Store extraction artifact if not already stored
        existing = self.db.query(ExtractionArtifact).filter(
            ExtractionArtifact.source_id == source.id,
        ).first()
        if not existing and doc.extracted_text:
            artifact = ExtractionArtifact(
                id=uuid.uuid4(),
                source_id=source.id,
                artifact_type="extracted_text",
                raw_content=doc.extracted_text,
                metadata_json={
                    "word_count": doc.word_count,
                    "sections": len(doc.sections),
                },
            )
            self.db.add(artifact)
            self.db.commit()

        return doc

    def _run_chunker(self, doc: NormalizedDocument, source) -> list:
        """Split normalized document into chunks and store in DB."""
        chunk_ids = []
        chunk_texts = doc.chunks if doc.chunks else [doc.extracted_text]

        for i, text in enumerate(chunk_texts):
            if not text.strip():
                continue
            chunk = KnowledgeSourceChunk(
                id=uuid.uuid4(),
                source_id=source.id,
                chunk_index=i,
                text=text,
                token_count=len(text.split()),
            )
            self.db.add(chunk)
            chunk_ids.append(str(chunk.id))

        source.chunk_count = (source.chunk_count or 0) + len(chunk_ids)
        self.db.commit()
        return chunk_ids

    def _run_embedder(self, chunk_ids: list, doc: NormalizedDocument):
        """Generate embeddings for all chunks.

        Currently a stub — integrates with the embedding service.
        In production, this would call the embedding model and store
        vector IDs back on the chunks.
        """
        for cid in chunk_ids:
            chunk = self.db.query(KnowledgeSourceChunk).filter(
                KnowledgeSourceChunk.id == uuid.UUID(cid)
            ).first()
            if chunk:
                chunk.embedding_id = f"pending_embedding_{cid[:8]}"
        self.db.commit()

    def _run_semantic_router(self, chunk_ids: list, doc: NormalizedDocument):
        """Route chunks to existing or new concepts.

        Currently positions chunks for concept linking.
        Full concept discovery (v2) comes in Phase 9.3.
        """
        pass

    def _run_graph_update(self, doc: NormalizedDocument, source):
        """Update knowledge graph with new source information.

        Phase 9.3+ will add full graph evolution here.
        """
        pass

    def _run_curriculum_update(self, doc: NormalizedDocument):
        """Trigger curriculum evolution if source introduces new concepts.

        Phase 9.3+ will add curriculum mutation triggers here.
        """
        pass

    def _complete(self, source, run, start_time):
        source.processing_stage = "COMPLETE"
        source.status = "COMPLETE"
        run.status = "COMPLETED"
        run.completed_at = datetime.now(timezone.utc)
        run.duration_ms = int((time.time() - start_time) * 1000)
        run.chunks_created = source.chunk_count or 0
        self.db.commit()

    # ── Reprocessing ──────────────────────────────────────────

    def reprocess(self, source_id: str) -> dict:
        """Re-run ingestion pipeline using stored artifacts."""
        return self.ingest(source_id)

    def get_run(self, run_id: str) -> dict:
        rid = uuid.UUID(run_id)
        run = self.db.query(IngestionRun).filter(IngestionRun.id == rid).first()
        if not run:
            return {"error": "Run not found"}
        return self._run_to_dict(run)

    def get_runs(self, source_id: Optional[str] = None, limit: int = 20) -> list:
        q = self.db.query(IngestionRun)
        if source_id:
            q = q.filter(IngestionRun.source_id == uuid.UUID(source_id))
        runs = q.order_by(IngestionRun.started_at.desc()).limit(limit).all()
        return [self._run_to_dict(r) for r in runs]

    def get_pipeline_status(self) -> dict:
        """Dashboard view of pipeline health."""
        total = self.db.query(sa_func.count(IngestionRun.id)).scalar() or 0
        completed = self.db.query(IngestionRun).filter(
            IngestionRun.status == "COMPLETED"
        ).count()
        running = self.db.query(IngestionRun).filter(
            IngestionRun.status == "RUNNING"
        ).count()
        failed = self.db.query(IngestionRun).filter(
            IngestionRun.status == "FAILED"
        ).count()

        total_duration = self.db.query(sa_func.sum(IngestionRun.duration_ms)).scalar() or 0
        avg_duration = total_duration / max(total, 1)

        # Stage distribution of running/pending sources
        reg = SourceRegistry()
        try:
            overview = reg.source_overview()
        finally:
            reg.close()

        return {
            "total_runs": total,
            "completed": completed,
            "running": running,
            "failed": failed,
            "avg_duration_ms": round(avg_duration, 1),
            "sources": overview,
            "success_rate": round(completed / max(total, 1) * 100, 1),
        }

    # ── Helpers ───────────────────────────────────────────────

    def _run_to_dict(self, run: IngestionRun) -> dict:
        return {
            "id": str(run.id),
            "source_id": str(run.source_id),
            "status": run.status,
            "stage": run.stage,
            "chunks_created": run.chunks_created,
            "concepts_created": run.concepts_created,
            "duration_ms": run.duration_ms,
            "error_message": run.error_message[:500] if run.error_message else None,
            "started_at": run.started_at.isoformat() if run.started_at else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        }
