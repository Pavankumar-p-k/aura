import logging
import uuid
import numpy as np
from datetime import datetime, timezone
from typing import List, Optional, Tuple
from sqlalchemy.orm import Session
from qdrant_client.http import models as rest
from models import Concept, ResourceChunk, CandidateConcept, Resource
from services.vector_service import VectorService

logger = logging.getLogger(__name__)

SEMANTIC_CONFIDENCE_HIGH = 0.82
SEMANTIC_CONFIDENCE_MEDIUM = 0.60


class ConceptEmbeddingService:
    """Centroid computation and semantic routing for concept assignment.

    Replaces substring-based concept tagging with embedding similarity search
    against concept centroids stored in the aura_concepts Qdrant collection.
    """

    def __init__(self, db: Session):
        self.db = db
        self.vs = VectorService()

    # ------------------------------------------------------------------
    # Centroid computation
    # ------------------------------------------------------------------

    def compute_centroid(self, concept_id: uuid.UUID) -> Optional[List[float]]:
        """Average all chunk embeddings tagged to this concept.

        Fetches actual chunk vectors from aura_resources Qdrant collection.
        Returns centroid vector (768 floats) or None if no chunks exist.
        """
        concept = self.db.query(Concept).filter(Concept.id == concept_id).first()
        if not concept:
            return None

        resource_ids = [
            str(r.id) for r in self.db.query(Resource.id).filter(
                Resource.subject_id == concept.subject_id
            ).all()
        ]
        if not resource_ids:
            return None

        embedding_ids = []
        for rid in resource_ids:
            offset = None
            while True:
                pts, offset = self.vs.qdrant.scroll(
                    collection_name=self.vs.collection_name,
                    limit=100,
                    offset=offset,
                    scroll_filter=rest.Filter(
                        must=[rest.FieldCondition(
                            key="resource_id",
                            match=rest.MatchValue(value=rid)
                        )]
                    ),
                    with_payload=True,
                    with_vectors=False,
                )
                for p in pts:
                    pid = p.payload.get("concept_id", "")
                    if pid == str(concept_id):
                        embedding_ids.append(p.id)
                if offset is None:
                    break

        if not embedding_ids:
            logger.info(f"No tagged chunks found for concept {concept.name}")
            return None

        chunk_vectors = self.vs.retrieve_chunk_vectors(embedding_ids)
        if not chunk_vectors:
            logger.warning(f"No vectors retrievable for concept {concept.name}")
            return None

        centroid = np.mean(chunk_vectors, axis=0).tolist()
        logger.info(
            f"Computed centroid for {concept.name}: {len(embedding_ids)} "
            f"chunks, {len(chunk_vectors)} vectors"
        )
        return centroid

    def refresh_centroid(self, concept: Concept) -> bool:
        """Recompute and upsert a single concept's centroid into aura_concepts."""
        centroid = self.compute_centroid(concept.id)
        if centroid is None:
            self.vs.delete_concept_centroid(str(concept.id))
            return False

        self.vs.upsert_concept_centroid(
            concept_id=str(concept.id),
            subject_id=str(concept.subject_id),
            name=concept.name,
            vector=centroid,
        )
        concept.last_centroid_update = datetime.now(timezone.utc)
        self.db.commit()
        logger.info(f"Refreshed centroid for {concept.name}")
        return True

    def refresh_all_centroids(self, subject_id: uuid.UUID) -> int:
        """Recompute centroids for every concept in a subject."""
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subject_id
        ).all()
        count = 0
        for c in concepts:
            try:
                if self.refresh_centroid(c):
                    count += 1
            except Exception as e:
                logger.warning(f"Centroid refresh failed for {c.name}: {e}")
        logger.info(f"Refreshed {count}/{len(concepts)} centroids")
        return count

    # ------------------------------------------------------------------
    # Semantic routing (replaces substring match)
    # ------------------------------------------------------------------

    def route_chunk(self, chunk_embedding: list, subject_id: str,
                    chunk_id: uuid.UUID, chunk_text: str) -> Tuple[Optional[Concept], float, str]:
        """Route a single chunk embedding to its nearest concept.

        Returns:
            (concept, similarity_score, action) where action is one of:
            "assigned"   — matched with high confidence
            "candidate"  — below high threshold, enqueued as candidate
            "unmatched"  — below medium threshold, left unassigned
        """
        hits = self.vs.search_concepts(chunk_embedding, subject_id, limit=1)

        if not hits:
            self._enqueue_candidate(None, 0.0, chunk_id, chunk_text, subject_id)
            return None, 0.0, "unmatched"

        nearest = hits[0]
        score = nearest.score
        concept_id_str = nearest.payload.get("concept_id", "")

        if score >= SEMANTIC_CONFIDENCE_HIGH and concept_id_str:
            concept = self.db.query(Concept).filter(
                Concept.id == concept_id_str
            ).first()
            if concept:
                return concept, score, "assigned"

        if score >= SEMANTIC_CONFIDENCE_MEDIUM:
            concept = None
            if concept_id_str:
                concept = self.db.query(Concept).filter(
                    Concept.id == concept_id_str
                ).first()
            self._enqueue_candidate(
                concept_id_str if concept_id_str else None,
                score, chunk_id, chunk_text, subject_id
            )
            return concept, score, "candidate"

        self._enqueue_candidate(
            concept_id_str if concept_id_str else None,
            score, chunk_id, chunk_text, subject_id
        )
        return None, score, "unmatched"

    def _enqueue_candidate(self, nearest_concept_id: Optional[str],
                           similarity: float, chunk_id: uuid.UUID,
                           chunk_text: str, subject_id: str):
        candidate = CandidateConcept(
            id=uuid.uuid4(),
            subject_id=subject_id,
            chunk_text_sample=chunk_text[:500],
            chunk_id=chunk_id,
            nearest_concept_id=nearest_concept_id,
            similarity_score=similarity,
        )
        self.db.add(candidate)
        self.db.commit()

    def batch_route_chunks(self, chunk_data: list, subject_id: str) -> int:
        """Route a batch of chunks (from ingestion) and set concept_id in Qdrant.

        chunk_data: list of dicts with keys: chunk_id, embedding, text
        Returns count of assigned chunks.
        """
        assigned = 0
        for item in chunk_data:
            try:
                concept, score, action = self.route_chunk(
                    item["embedding"], subject_id,
                    item["chunk_id"], item["text"]
                )
                if concept:
                    self.vs.qdrant.set_payload(
                        collection_name=self.vs.collection_name,
                        payload={"concept_id": str(concept.id)},
                        points=[str(item["chunk_id"])]
                    )
                    concept.chunk_count = (concept.chunk_count or 0) + 1
                    assigned += 1
                    if assigned <= 3 or assigned % 50 == 0:
                        logger.info(
                            f"Routed chunk {str(item['chunk_id'])[:12]} -> "
                            f"{concept.name} (score={score:.3f}, action={action})"
                        )
            except Exception as e:
                logger.warning(f"Routing failed for {item.get('chunk_id', '?')}: {e}")

        self.db.commit()
        logger.info(
            f"Semantic routing: {assigned}/{len(chunk_data)} chunks assigned"
        )
        return assigned

    # ------------------------------------------------------------------
    # Backfill (replaces old substring-based tag_chunks_with_concepts)
    # ------------------------------------------------------------------

    def backfill_unassigned_chunks(self, subject_id: uuid.UUID, batch_size: int = 50) -> int:
        """Find all chunks with empty concept_id in Qdrant and route them semantically."""
        subject_id_str = str(subject_id)

        resource_ids = [
            str(r.id) for r in self.db.query(Resource.id).filter(
                Resource.subject_id == subject_id
            ).all()
        ]
        if not resource_ids:
            return 0

        chunk_points = []
        for rid in resource_ids:
            offset = None
            while True:
                pts, offset = self.vs.qdrant.scroll(
                    collection_name=self.vs.collection_name,
                    limit=100,
                    offset=offset,
                    scroll_filter=rest.Filter(
                        must=[rest.FieldCondition(
                            key="resource_id",
                            match=rest.MatchValue(value=rid)
                        )]
                    ),
                    with_payload=True,
                    with_vectors=True,
                )
                for p in pts:
                    cid = p.payload.get("concept_id", "")
                    if not cid:
                        chunk_points.append(p)
                if offset is None:
                    break

        if not chunk_points:
            logger.info(f"No unassigned chunks for subject {subject_id}")
            return 0

        logger.info(f"Backfilling {len(chunk_points)} unassigned chunks...")
        assigned = 0

        for i in range(0, len(chunk_points), batch_size):
            batch = chunk_points[i:i + batch_size]
            for pt in batch:
                try:
                    concept, score, action = self.route_chunk(
                        pt.vector, subject_id_str,
                        uuid.UUID(pt.id), pt.payload.get("text", "")
                    )
                    if concept:
                        self.vs.qdrant.set_payload(
                            collection_name=self.vs.collection_name,
                            payload={"concept_id": str(concept.id)},
                            points=[pt.id]
                        )
                        concept.chunk_count = (concept.chunk_count or 0) + 1
                        assigned += 1
                except Exception as e:
                    logger.debug(f"Backfill routing failed for {pt.id}: {e}")
            self.db.commit()
            logger.info(f"  progress: {i+len(batch)}/{len(chunk_points)} ({assigned} assigned)")

        self.db.commit()
        logger.info(f"Backfill complete: {assigned}/{len(chunk_points)} chunks routed")
        return assigned
