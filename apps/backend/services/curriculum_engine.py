"""Phase 7.5 — Multi-Book Curriculum Engine

Three sub-phases:
  7.5A  ConceptSource tracking — which resources feed each concept, with quality metrics
  7.5B  Curriculum Builder — auto-generate ordered curricula from graph dependencies
  7.5C  Coverage Analysis — what's covered, what's missing, cross-book agreement
"""
import uuid, logging
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict, deque
from sqlalchemy import func as sa_func

from database import SessionLocal
from models import (
    Concept, ConceptDependency, ConceptSource, ConceptResource,
    Curriculum, CurriculumConcept, Resource, ResourceChunk,
    Subject, GraphVersion,
)

logger = logging.getLogger(__name__)

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class CurriculumEngine:
    """Multi-source evidence tracking, curriculum generation, coverage analysis."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # 7.5A — Multi-Source Concept Evidence
    # ════════════════════════════════════════════════════════════

    def rebuild_sources(self, subject_id: str) -> dict:
        """Rebuild concept_sources from current ConceptResource links + chunk counts."""
        subid = uuid.UUID(subject_id)

        # Clear existing sources for this subject's concepts
        concept_ids = [c.id for c in self.db.query(Concept.id).filter(
            Concept.subject_id == subid
        ).all()]

        self.db.query(ConceptSource).filter(
            ConceptSource.concept_id.in_(concept_ids)
        ).delete(synchronize_session=False)
        self.db.commit()

        # Get all concept-resource links for this subject
        links = self.db.query(ConceptResource).join(
            Concept, ConceptResource.concept_id == Concept.id
        ).filter(
            Concept.subject_id == subid
        ).all()

        sources_created = 0
        total_chunks = self.db.query(sa_func.count(ResourceChunk.id)).scalar() or 1

        for link in links:
            # Count chunks for this concept-resource pair
            chunk_count = self.db.query(sa_func.count(ResourceChunk.id)).filter(
                ResourceChunk.resource_id == link.resource_id,
                ResourceChunk.text.ilike(f"%{self._concept_name(link.concept_id)}%"),
            ).scalar() or 0

            # Compute coverage — what % of the concept's total chunks come from this source
            total_concept_chunks = self.db.query(sa_func.count(ResourceChunk.id)).filter(
                ResourceChunk.resource_id == link.resource_id,
            ).scalar() or 1

            coverage = min(1.0, chunk_count / max(total_concept_chunks, 1))

            # Confidence: more chunks = higher confidence
            confidence = min(1.0, chunk_count / 20)

            source = ConceptSource(
                concept_id=link.concept_id,
                resource_id=link.resource_id,
                chunk_count=chunk_count,
                coverage_score=round(coverage, 4),
                confidence_score=round(confidence, 4),
            )
            self.db.add(source)
            sources_created += 1

        self.db.commit()
        return {
            "sources_rebuilt": sources_created,
            "subject_id": subject_id,
        }

    def concept_sources(self, concept_id: str) -> dict:
        """Get all sources contributing to a concept with quality metrics."""
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        sources = self.db.query(ConceptSource).filter(
            ConceptSource.concept_id == cid
        ).all()

        source_list = []
        total_chunks = 0
        total_confidence = 0.0
        for s in sources:
            resource = self.db.query(Resource).filter(Resource.id == s.resource_id).first()
            source_list.append({
                "resource_id": str(s.resource_id),
                "resource_name": resource.file_name if resource else "Unknown",
                "chunk_count": s.chunk_count,
                "coverage_score": s.coverage_score,
                "confidence_score": s.confidence_score,
            })
            total_chunks += s.chunk_count or 0
            total_confidence += s.confidence_score or 0

        # Cross-book agreement
        n_sources = len(sources)
        avg_confidence = total_confidence / max(n_sources, 1)
        agreement = min(1.0, (n_sources / 5) * avg_confidence) if n_sources > 0 else 0

        return {
            "concept_id": concept_id,
            "concept_name": concept.name,
            "source_count": n_sources,
            "total_chunks": total_chunks,
            "cross_book_agreement": round(agreement, 4),
            "confidence": round(avg_confidence, 4),
            "sources": source_list,
        }

    def all_concept_sources(self, subject_id: str) -> list:
        """Get source data for all concepts in a subject."""
        subid = uuid.UUID(subject_id)
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        results = []
        for c in concepts:
            results.append(self.concept_sources(str(c.id)))

        return results

    def cross_book_agreement(self, subject_id: str) -> dict:
        """Compute cross-book agreement across all concepts."""
        subid = uuid.UUID(subject_id)
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        total = len(concepts)
        high_agreement = 0
        medium_agreement = 0
        low_agreement = 0
        single_source = 0

        for c in concepts:
            sources = self.db.query(ConceptSource).filter(
                ConceptSource.concept_id == c.id
            ).all()
            count = len(sources)
            if count == 0:
                continue
            elif count == 1:
                single_source += 1
                low_agreement += 1
            else:
                # Average confidence across sources
                confs = [s.confidence_score or 0 for s in sources]
                avg_conf = sum(confs) / len(confs)
                if avg_conf >= 0.6:
                    high_agreement += 1
                elif avg_conf >= 0.3:
                    medium_agreement += 1
                else:
                    low_agreement += 1

        return {
            "total_concepts_with_sources": total,
            "high_agreement": high_agreement,
            "medium_agreement": medium_agreement,
            "low_agreement": low_agreement,
            "single_source_only": single_source,
            "agreement_rate": round(high_agreement / max(total, 1) * 100, 1),
        }

    # ════════════════════════════════════════════════════════════
    # 7.5B — Curriculum Builder
    # ════════════════════════════════════════════════════════════

    def build_curriculum(self, subject_id: str,
                         name: Optional[str] = None) -> dict:
        """Auto-generate a curriculum from graph dependencies (topological sort)."""
        subid = uuid.UUID(subject_id)
        subject = self.db.query(Subject).filter(Subject.id == subid).first()
        if not subject:
            return {"error": "Subject not found"}

        # Get latest graph version
        version = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subid
        ).order_by(GraphVersion.version_number.desc()).first()

        if not version:
            return {"error": "No graph version found"}

        # Get all edges
        edges = self.db.query(ConceptDependency).filter(
            ConceptDependency.graph_version_id == version.id
        ).all()

        # Build adjacency list
        adj = defaultdict(list)
        all_nodes = set()
        for e in edges:
            adj[str(e.from_concept_id)].append(str(e.to_concept_id))
            all_nodes.add(str(e.from_concept_id))
            all_nodes.add(str(e.to_concept_id))

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()
        concept_map = {str(c.id): c for c in concepts}
        for c in concepts:
            all_nodes.add(str(c.id))

        # Topological sort (Kahn's algorithm)
        in_degree = {n: 0 for n in all_nodes}
        for u in adj:
            for v in adj[u]:
                in_degree[v] = in_degree.get(v, 0) + 1

        queue = deque([n for n in all_nodes if in_degree.get(n, 0) == 0])
        sorted_nodes = []

        while queue:
            node = queue.popleft()
            sorted_nodes.append(node)
            for neighbor in adj.get(node, []):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        # Nodes not in the DAG get appended at the end
        remaining = all_nodes - set(sorted_nodes)
        sorted_nodes.extend(remaining)

        # If no dependencies exist, sort by PageRank descending
        if len(edges) == 0:
            sorted_nodes.sort(
                key=lambda n: -(concept_map[n].page_rank or 0) if n in concept_map else 0
            )

        # Create curriculum
        curriculum_name = name or f"{subject.name} — Auto Curriculum"
        source_count = self.db.query(sa_func.count(
            ConceptSource.resource_id.distinct()
        )).filter(
            ConceptSource.concept_id.in_([c.id for c in concepts])
        ).scalar() or 0

        curriculum = Curriculum(
            id=uuid.uuid4(),
            subject_id=subid,
            name=curriculum_name,
            description=f"Auto-generated from {len(sorted_nodes)} concepts across {source_count} sources",
            source_count=source_count,
        )
        self.db.add(curriculum)
        self.db.flush()

        # Add concepts in order
        for i, node_id in enumerate(sorted_nodes):
            if node_id not in concept_map:
                continue
            concept = concept_map[node_id]
            cc = CurriculumConcept(
                id=uuid.uuid4(),
                curriculum_id=curriculum.id,
                concept_id=concept.id,
                sequence_order=i + 1,
                required=True,
                estimated_minutes=max(10, min(30, int((concept.page_rank or 15) / 3))),
            )
            self.db.add(cc)

        self.db.commit()

        return self._curriculum_to_dict(curriculum)

    def get_curriculum(self, curriculum_id: str) -> dict:
        """Get a curriculum with its ordered concepts."""
        cid = uuid.UUID(curriculum_id)
        curriculum = self.db.query(Curriculum).filter(Curriculum.id == cid).first()
        if not curriculum:
            return {"error": "Curriculum not found"}
        return self._curriculum_to_dict(curriculum)

    def list_curricula(self, subject_id: str) -> list:
        """List all curricula for a subject."""
        subid = uuid.UUID(subject_id)
        curricula = self.db.query(Curriculum).filter(
            Curriculum.subject_id == subid
        ).order_by(Curriculum.created_at.desc()).all()
        return [self._curriculum_to_dict(c) for c in curricula]

    def _curriculum_to_dict(self, curriculum: Curriculum) -> dict:
        concepts = self.db.query(CurriculumConcept).filter(
            CurriculumConcept.curriculum_id == curriculum.id
        ).order_by(CurriculumConcept.sequence_order).all()

        concept_details = []
        total_minutes = 0
        for cc in concepts:
            c = self.db.query(Concept).filter(Concept.id == cc.concept_id).first()
            concept_details.append({
                "id": str(cc.id),
                "concept_id": str(cc.concept_id),
                "concept_name": c.name if c else "Unknown",
                "sequence_order": cc.sequence_order,
                "required": cc.required,
                "estimated_minutes": cc.estimated_minutes,
            })
            total_minutes += cc.estimated_minutes or 0

        return {
            "id": str(curriculum.id),
            "name": curriculum.name,
            "description": curriculum.description,
            "subject_id": str(curriculum.subject_id),
            "source_count": curriculum.source_count or 0,
            "concept_count": len(concept_details),
            "total_minutes": total_minutes,
            "concepts": concept_details,
            "created_at": curriculum.created_at.isoformat() if curriculum.created_at else None,
        }

    # ════════════════════════════════════════════════════════════
    # 7.5C — Coverage Analysis
    # ════════════════════════════════════════════════════════════

    def coverage_analysis(self, subject_id: str) -> dict:
        """Analyze concept coverage across all sources for a subject."""
        subid = uuid.UUID(subject_id)
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        resources = self.db.query(Resource).filter(
            Resource.subject_id == subid
        ).all()

        resource_map = {r.id: r.file_name for r in resources}

        # Per-concept coverage
        concept_coverage = []
        well_covered = 0
        partially_covered = 0
        poorly_covered = 0
        uncovered = 0

        for c in concepts:
            sources = self.db.query(ConceptSource).filter(
                ConceptSource.concept_id == c.id
            ).all()

            source_count = len(sources)
            total_chunks = sum(s.chunk_count or 0 for s in sources)
            avg_coverage = sum(s.coverage_score or 0 for s in sources) / max(source_count, 1)

            # Determine coverage level
            if avg_coverage >= 0.6 and source_count >= 2:
                level = "well_covered"
                well_covered += 1
            elif avg_coverage >= 0.3 or source_count >= 1:
                level = "partially_covered"
                partially_covered += 1
            elif source_count == 0:
                level = "uncovered"
                uncovered += 1
            else:
                level = "poorly_covered"
                poorly_covered += 1

            concept_coverage.append({
                "concept_id": str(c.id),
                "concept_name": c.name,
                "source_count": source_count,
                "total_chunks": total_chunks,
                "avg_coverage": round(avg_coverage, 4),
                "level": level,
                "sources": [
                    {
                        "resource_name": resource_map.get(s.resource_id, "Unknown"),
                        "chunk_count": s.chunk_count,
                        "coverage": s.coverage_score,
                    }
                    for s in sources
                ],
            })

        # Sort by coverage (worst first)
        concept_coverage.sort(key=lambda x: x["avg_coverage"])

        # Per-resource contribution
        resource_contribution = []
        for r in resources:
            if r.id not in resource_map:
                continue
            sources_for_resource = self.db.query(ConceptSource).filter(
                ConceptSource.resource_id == r.id
            ).all()
            concept_count = len(sources_for_resource)
            total_chunks = sum(s.chunk_count or 0 for s in sources_for_resource)

            if concept_count > 0:
                resource_contribution.append({
                    "resource_id": str(r.id),
                    "resource_name": resource_map.get(r.id, "Unknown"),
                    "concepts_covered": concept_count,
                    "total_chunks": total_chunks,
                })

        resource_contribution.sort(key=lambda x: x["concepts_covered"], reverse=True)

        return {
            "subject_id": subject_id,
            "total_concepts": len(concepts),
            "total_sources": len(resources),
            "coverage_distribution": {
                "well_covered": well_covered,
                "partially_covered": partially_covered,
                "poorly_covered": poorly_covered,
                "uncovered": uncovered,
                "coverage_rate": round((well_covered + partially_covered) / max(len(concepts), 1) * 100, 1),
            },
            "weakest_concepts": concept_coverage[:10],
            "strongest_concepts": concept_coverage[-5:][::-1],
            "resource_contributions": resource_contribution,
            "recommendations": self._coverage_recommendations(
                concept_coverage, resource_contribution, len(concepts)
            ),
        }

    def _coverage_recommendations(self, concept_coverage: list,
                                   resource_contributions: list,
                                   total_concepts: int) -> list:
        recs = []

        uncovered = [c for c in concept_coverage if c["level"] == "uncovered"]
        if uncovered:
            names = ", ".join(c["concept_name"] for c in uncovered[:5])
            recs.append({
                "type": "missing_concepts",
                "priority": "high",
                "message": f"{len(uncovered)} concepts have no source material: {names}. Upload relevant PDFs.",
            })

        poorly = [c for c in concept_coverage if c["level"] == "poorly_covered"]
        if poorly:
            names = ", ".join(c["concept_name"] for c in poorly[:3])
            recs.append({
                "type": "weak_coverage",
                "priority": "medium",
                "message": f"{len(poorly)} concepts have weak coverage: {names}. Supplement with additional sources.",
            })

        single_source = [c for c in concept_coverage if c["source_count"] == 1]
        if len(single_source) > total_concepts * 0.3:
            recs.append({
                "type": "source_diversity",
                "priority": "medium",
                "message": f"{len(single_source)} concepts rely on only one source. Add alternative textbooks for cross-validation.",
            })

        if not recs:
            recs.append({
                "type": "good_coverage",
                "priority": "low",
                "message": "All concepts have adequate multi-source coverage.",
            })

        return recs

    # ════════════════════════════════════════════════════════════
    # Helpers
    # ════════════════════════════════════════════════════════════

    def _concept_name(self, concept_id: uuid.UUID) -> str:
        c = self.db.query(Concept).filter(Concept.id == concept_id).first()
        return c.name if c else str(concept_id)
