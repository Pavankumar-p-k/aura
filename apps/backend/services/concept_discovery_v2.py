"""Phase 9.3 — Concept Discovery v2

Dynamic ontology growth from unknown chunks.

Layer 1 — Concept Discovery: cluster unknown chunks → candidate → promote
Layer 2 — Ontology Growth: auto-discover relationships for new concepts
Layer 3 — Concept Lifecycle: candidate → emerging → established → core
"""
import uuid, logging, re, math
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Tuple
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from database import SessionLocal
from models import (
    KnowledgeSourceChunk, KnowledgeSource, DiscoveredConcept,
    ConceptEvidence, Concept, ConceptDependency, ConceptResource,
    Subject, GraphVersion, DISCOVERY_STATUSES, LIFECYCLE_STAGES,
)
from sqlalchemy import func as sa_func, and_

logger = logging.getLogger(__name__)

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"

MIN_CHUNKS = 8
MIN_SOURCES = 2
MIN_SIMILARITY = 0.08
CLUSTER_THRESHOLD = 0.12


class ConceptDiscoveryV2:
    """Self-growing ontology engine."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Layer 1 — Concept Discovery
    # ════════════════════════════════════════════════════════════

    def discover_candidates(self, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Find unlinked chunks, cluster them, create candidate concepts."""
        # 1. Get all chunks without concept links
        unknown = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.concept_id.is_(None),
        ).all()

        if len(unknown) < 3:
            return {"candidates_found": 0, "message": "Not enough unknown chunks to cluster"}

        # 2. Cluster by text similarity
        texts = [c.text for c in unknown]
        clusters = self._cluster_chunks(texts, CLUSTER_THRESHOLD)
        chunk_ids = [str(c.id) for c in unknown]

        # 3. For each cluster, create candidate
        candidates_created = 0
        for cluster_indices in clusters:
            cluster_chunks = [unknown[i] for i in cluster_indices]
            cluster_texts = [texts[i] for i in cluster_indices]

            # Require minimum size
            if len(cluster_indices) < MIN_CHUNKS:
                continue

            source_ids = list(set(str(c.source_id) for c in cluster_chunks if c.source_id))
            if len(source_ids) < MIN_SOURCES:
                continue

            name = self._generate_concept_name(cluster_texts)
            if not name:
                continue

            source_ids = list(set(
                str(c.source_id) for c in cluster_chunks if c.source_id
            ))
            cids = [str(chunk_ids[i]) for i in cluster_indices]

            # Calculate average pairwise similarity
            sims = []
            if len(cluster_texts) > 1:
                vec = TfidfVectorizer(stop_words="english", max_features=100)
                try:
                    mat = vec.fit_transform(cluster_texts)
                    sim_matrix = cosine_similarity(mat)
                    n = len(cluster_texts)
                    sims = [sim_matrix[i][j] for i in range(n) for j in range(i+1, n)]
                except Exception:
                    sims = [0.5]

            avg_sim = float(np.mean(sims)) if sims else 0.5

            candidate = DiscoveredConcept(
                id=uuid.uuid4(),
                proposed_name=name,
                description=f"Auto-discovered from {len(cluster_texts)} chunks across "
                            f"{len(source_ids)} sources",
                chunk_count=len(cluster_texts),
                source_count=len(source_ids),
                avg_similarity=round(avg_sim, 4),
                confidence=round(min(1.0, (len(cluster_texts) / 20) * avg_sim), 4),
                status="candidate",
                chunk_ids=cids,
                source_ids=source_ids,
            )
            self.db.add(candidate)
            self.db.flush()

            # Add evidence records
            for i, ci in enumerate(cluster_indices):
                evidence = ConceptEvidence(
                    id=uuid.uuid4(),
                    discovered_concept_id=candidate.id,
                    chunk_id=uuid.UUID(chunk_ids[ci]),
                    source_id=unknown[ci].source_id,
                    similarity=round(avg_sim, 4),
                    evidence_weight=round(1.0 / max(len(cluster_indices), 1), 4),
                )
                self.db.add(evidence)

            candidates_created += 1

        self.db.commit()
        return {
            "candidates_found": len(clusters),
            "candidates_created": candidates_created,
            "unknown_chunks": len(unknown),
        }

    def _cluster_chunks(self, texts: list, threshold: float) -> list:
        """Cluster texts by word-overlap Jaccard similarity.

        Uses set-of-words overlap which works better for short technical
        texts than TF-IDF cosine similarity.
        """
        STOP_WORDS = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "and", "or", "but", "in", "on", "at", "to", "for", "of",
            "by", "with", "from", "as", "that", "this", "it", "its",
            "each", "all", "has", "have", "not", "no", "can", "will",
            "used", "uses", "using", "based", "through", "into", "more",
            "such", "which", "their", "them", "than", "very", "most",
        }

        def tokenize(text):
            text = text.lower()
            words = re.findall(r'\b[a-zA-Z][a-zA-Z0-9]{2,}\b', text)
            return set(w for w in words if w not in STOP_WORDS)

        def jaccard_sim(a, b):
            if not a or not b:
                return 0.0
            intersection = a & b
            union = a | b
            return len(intersection) / max(len(union), 1)

        if len(texts) < 2:
            return [[i] for i in range(len(texts))]

        token_sets = [tokenize(t) for t in texts]

        # Greedy clustering
        n = len(texts)
        assigned = set()
        clusters = []

        for i in range(n):
            if i in assigned:
                continue
            cluster = [i]
            assigned.add(i)
            for j in range(i + 1, n):
                if j in assigned:
                    continue
                # Check if j is similar to any member in cluster
                for ci in cluster:
                    sim = jaccard_sim(token_sets[ci], token_sets[j])
                    if sim >= threshold:
                        cluster.append(j)
                        assigned.add(j)
                        break
            clusters.append(cluster)

        return clusters

    def _generate_concept_name(self, texts: list) -> Optional[str]:
        """Generate a concept name from the most significant terms.

        Uses term frequency across the cluster, filtering stop words and
        preferring multi-word phrases that are distinctive.
        """
        STOP_WORDS = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "and", "or", "but", "in", "on", "at", "to", "for", "of",
            "by", "with", "from", "as", "that", "this", "it", "its",
            "each", "all", "has", "have", "not", "no", "can", "will",
            "used", "uses", "using", "based", "through", "into", "more",
            "such", "which", "their", "them", "than", "very", "most",
            "also", "both", "each", "many", "some", "these", "those",
        }

        # Count term frequencies (lowercased, filtered)
        term_counts = Counter()
        for text in texts:
            text = text.lower()
            words = [w for w in re.findall(r'\b[a-zA-Z][a-zA-Z0-9]{2,}\b', text)
                     if w not in STOP_WORDS]
            term_counts.update(set(words))  # count per-doc to avoid one doc dominating

        # Also check for distinctive bigrams
        bigram_counts = Counter()
        for text in texts:
            text = text.lower()
            words = re.findall(r'\b[a-zA-Z][a-zA-Z0-9]{2,}\b', text)
            filtered = [w for w in words if w not in STOP_WORDS]
            bigrams = set(f"{filtered[i]} {filtered[i+1]}"
                          for i in range(len(filtered) - 1))
            bigram_counts.update(bigrams)

        # Prefer bigrams that appear in most docs
        n_docs = max(len(texts), 1)
        best_bigrams = [(bg, count) for bg, count in bigram_counts.most_common(10)
                        if count >= n_docs * 0.3 and count > 1]

        if best_bigrams:
            # Pick the bigram with the most distinctive terms
            best_bigrams.sort(key=lambda x: -x[1])
            name = best_bigrams[0][0].title()
            # Avoid overly generic bigrams
            if len(name) > 5:
                return name

        # Fallback: most common single term
        for term, count in term_counts.most_common(15):
            term = term.strip().title()
            if len(term) > 3 and not term.isdigit():
                return term

        return None

    # ── Candidate evaluation ──────────────────────────────────

    def evaluate_candidates(self) -> dict:
        """Score all candidates against promotion thresholds."""
        candidates = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.status == "candidate"
        ).all()

        results = []
        for c in candidates:
            # Age check
            age_hours = 0
            if c.created_at:
                age_hours = (datetime.now(timezone.utc) - c.created_at).total_seconds() / 3600

            meets_thresholds = (
                c.chunk_count >= MIN_CHUNKS and
                c.source_count >= MIN_SOURCES and
                c.avg_similarity >= MIN_SIMILARITY
            )

            score = self._compute_promotion_score(c)

            results.append({
                "id": str(c.id),
                "proposed_name": c.proposed_name,
                "chunk_count": c.chunk_count,
                "source_count": c.source_count,
                "avg_similarity": c.avg_similarity,
                "confidence": c.confidence,
                "age_hours": round(age_hours, 1),
                "promotion_score": round(score, 4),
                "meets_thresholds": meets_thresholds,
                "recommendation": self._promotion_recommendation(c, score),
            })

        results.sort(key=lambda r: -r["promotion_score"])

        return {
            "total_candidates": len(candidates),
            "ready_for_promotion": sum(1 for r in results if r["meets_thresholds"]),
            "evaluations": results,
        }

    def _compute_promotion_score(self, c: DiscoveredConcept) -> float:
        """Weighted score for promotion priority."""
        chunk_score = min(1.0, c.chunk_count / 30)
        source_score = min(1.0, c.source_count / 5)
        sim_score = c.avg_similarity or 0.5
        conf_score = c.confidence or 0.5

        return 0.30 * chunk_score + 0.25 * source_score + 0.25 * sim_score + 0.20 * conf_score

    def _promotion_recommendation(self, c: DiscoveredConcept, score: float) -> str:
        reasons = []
        if c.chunk_count < MIN_CHUNKS:
            reasons.append(f"needs {MIN_CHUNKS - c.chunk_count} more chunks")
        if c.source_count < MIN_SOURCES:
            reasons.append(f"needs {MIN_SOURCES - c.source_count} more sources")
        if (c.avg_similarity or 0) < MIN_SIMILARITY:
            reasons.append(f"similarity {c.avg_similarity:.2f} < {MIN_SIMILARITY}")
        if not reasons:
            return "ready for promotion"
        return "needs: " + "; ".join(reasons)

    # ── Promotion ─────────────────────────────────────────────

    def promote_concept(self, candidate_id: str,
                        subject_id: str = DEFAULT_SUBJECT,
                        name: Optional[str] = None) -> dict:
        """Promote a candidate to a full Concept."""
        cid = uuid.UUID(candidate_id)
        candidate = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.id == cid
        ).first()
        if not candidate:
            return {"error": "Candidate not found"}
        if candidate.status != "candidate":
            return {"error": f"Candidate already {candidate.status}"}

        subid = uuid.UUID(subject_id)
        subject = self.db.query(Subject).filter(Subject.id == subid).first()
        if not subject:
            return {"error": "Subject not found"}

        concept_name = name or candidate.proposed_name

        # Create the concept
        concept = Concept(
            id=uuid.uuid4(),
            name=concept_name,
            description=candidate.description,
            subject_id=subid,
            chunk_count=candidate.chunk_count,
        )
        self.db.add(concept)
        self.db.flush()

        # Link chunks to concept
        for chunk_id_str in (candidate.chunk_ids or []):
            chunk = self.db.query(KnowledgeSourceChunk).filter(
                KnowledgeSourceChunk.id == uuid.UUID(chunk_id_str)
            ).first()
            if chunk:
                chunk.concept_id = concept.id

        # Update candidate
        candidate.status = "promoted"
        candidate.promoted_concept_id = concept.id
        candidate.promoted_at = datetime.now(timezone.utc)
        candidate.lifecycle_stage = "emerging"

        # Update source concept counts
        for src_id_str in (candidate.source_ids or []):
            source = self.db.query(KnowledgeSource).filter(
                KnowledgeSource.id == uuid.UUID(src_id_str)
            ).first()
            if source:
                linked = self.db.query(KnowledgeSourceChunk).filter(
                    KnowledgeSourceChunk.source_id == source.id,
                    KnowledgeSourceChunk.concept_id.isnot(None),
                ).count()
                source.concept_count = linked

        self.db.commit()

        # Auto-generate relationships
        rels = self.generate_relationships(str(concept.id))

        return {
            "ok": True,
            "concept_id": str(concept.id),
            "concept_name": concept_name,
            "candidate_id": candidate_id,
            "chunks_linked": len(candidate.chunk_ids or []),
            "sources_linked": len(candidate.source_ids or []),
            "relationships_created": rels.get("edges_created", 0),
        }

    def reject_candidate(self, candidate_id: str, reason: str = "insufficient_evidence") -> dict:
        cid = uuid.UUID(candidate_id)
        candidate = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.id == cid
        ).first()
        if not candidate:
            return {"error": "Candidate not found"}

        candidate.status = "rejected"
        candidate.rejection_reason = reason
        self.db.commit()
        return {"ok": True, "status": "rejected"}

    def merge_candidates(self, target_id: str, source_id: str) -> dict:
        """Merge source candidate into target candidate."""
        tid = uuid.UUID(target_id)
        sid = uuid.UUID(source_id)
        target = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.id == tid
        ).first()
        source = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.id == sid
        ).first()
        if not target or not source:
            return {"error": "Candidate not found"}

        # Merge chunk and source lists
        target_chunks = set(target.chunk_ids or [])
        source_chunks = set(source.chunk_ids or [])
        target.chunk_ids = list(target_chunks | source_chunks)
        target.chunk_count = len(target.chunk_ids)

        target_sources = set(target.source_ids or [])
        source_sources = set(source.source_ids or [])
        target.source_ids = list(target_sources | source_sources)
        target.source_count = len(target.source_ids)

        # Update evidence
        for ev in self.db.query(ConceptEvidence).filter(
            ConceptEvidence.discovered_concept_id == sid
        ).all():
            ev.discovered_concept_id = tid

        # Mark source as merged
        source.status = "merged"

        # Recompute similarity
        chunk_texts = []
        for cid_str in target.chunk_ids:
            chunk = self.db.query(KnowledgeSourceChunk).filter(
                KnowledgeSourceChunk.id == uuid.UUID(cid_str)
            ).first()
            if chunk:
                chunk_texts.append(chunk.text)

        if chunk_texts:
            vec = TfidfVectorizer(stop_words="english", max_features=100)
            try:
                mat = vec.fit_transform(chunk_texts)
                sim_matrix = cosine_similarity(mat)
                n = len(chunk_texts)
                sims = [sim_matrix[i][j] for i in range(n) for j in range(i+1, n)]
                target.avg_similarity = round(float(np.mean(sims)) if sims else 0.5, 4)
            except Exception:
                pass

        self.db.commit()
        return {
            "ok": True,
            "target_id": target_id,
            "source_id": source_id,
            "merged_chunks": len(source_chunks),
            "total_chunks": target.chunk_count,
        }

    # ════════════════════════════════════════════════════════════
    # Layer 2 — Ontology Growth
    # ════════════════════════════════════════════════════════════

    def generate_relationships(self, concept_id: str) -> dict:
        """Auto-discover edges between a concept and existing concepts."""
        concid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == concid).first()
        if not concept:
            return {"error": "Concept not found"}

        # Get the concept's chunks
        chunks = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.concept_id == concid
        ).all()
        chunk_texts = [c.text for c in chunks]
        if not chunk_texts:
            return {"edges_created": 0}

        # Get all other concepts
        other_concepts = self.db.query(Concept).filter(
            Concept.id != concid, Concept.subject_id == concept.subject_id
        ).all()

        vec = TfidfVectorizer(stop_words="english", max_features=200)
        try:
            all_texts = chunk_texts + [c.name + " " + (c.description or "") for c in other_concepts]
            mat = vec.fit_transform(all_texts)
            concept_vec = mat[:len(chunk_texts)]
            other_vecs = mat[len(chunk_texts):]
            sims = cosine_similarity(concept_vec, other_vecs)
            avg_sims = sims.mean(axis=0)
        except Exception:
            avg_sims = [0.0] * len(other_concepts)

        # Get graph version
        version = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == concept.subject_id
        ).order_by(GraphVersion.version_number.desc()).first()

        if not version:
            # Create one
            version = GraphVersion(
                id=uuid.uuid4(),
                subject_id=concept.subject_id,
                version_number=1,
                description="Auto-created by Concept Discovery v2",
            )
            self.db.add(version)
            self.db.flush()

        edges_created = 0
        for i, other in enumerate(other_concepts):
            sim = float(avg_sims[i])
            if sim < 0.25:
                continue

            rel_type = self._classify_relationship(concept.name, other.name, sim)

            # Check if edge already exists
            existing = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == version.id,
                ConceptDependency.from_concept_id == concid,
                ConceptDependency.to_concept_id == other.id,
            ).first()

            if not existing and rel_type == "supports":
                edge = ConceptDependency(
                    id=uuid.uuid4(),
                    graph_version_id=version.id,
                    from_concept_id=concid,
                    to_concept_id=other.id,
                    reason=f"Auto-discovered (similarity={sim:.2f})",
                    confidence=round(sim, 4),
                )
                self.db.add(edge)
                edges_created += 1

            # Also try reverse
            reverse_existing = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == version.id,
                ConceptDependency.from_concept_id == other.id,
                ConceptDependency.to_concept_id == concid,
            ).first()

            if not reverse_existing and rel_type in ("prerequisite_to", "extends"):
                edge = ConceptDependency(
                    id=uuid.uuid4(),
                    graph_version_id=version.id,
                    from_concept_id=other.id,
                    to_concept_id=concid,
                    reason=f"Auto-discovered ({rel_type}, sim={sim:.2f})",
                    confidence=round(sim, 4),
                )
                self.db.add(edge)
                edges_created += 1

        self.db.commit()
        return {"edges_created": edges_created}

    def _classify_relationship(self, name_a: str, name_b: str, similarity: float) -> str:
        """Determine relationship type between two concepts."""
        a_lower = name_a.lower()
        b_lower = name_b.lower()

        # Check for containment
        words_a = set(a_lower.split())
        words_b = set(b_lower.split())
        common = words_a & words_b

        if similarity > 0.6:
            return "related_to"
        elif similarity > 0.4 and common:
            return "supports"
        elif similarity > 0.3:
            return "related_to"
        else:
            return "supports"

    # ════════════════════════════════════════════════════════════
    # Layer 3 — Concept Lifecycle
    # ════════════════════════════════════════════════════════════

    def update_lifecycle(self, concept_id: Optional[str] = None) -> dict:
        """Update lifecycle stages based on aggregate metrics."""
        if concept_id:
            concepts = self.db.query(Concept).filter(Concept.id == uuid.UUID(concept_id)).all()
        else:
            concepts = self.db.query(Concept).all()

        updated = 0
        for concept in concepts:
            # Find corresponding discovered concept
            dc = self.db.query(DiscoveredConcept).filter(
                DiscoveredConcept.promoted_concept_id == concept.id
            ).first()
            if not dc:
                continue

            # Compute metrics
            chunk_count = concept.chunk_count or 0
            pagerank = concept.page_rank or 0

            sources = len(concept.resources) if concept.resources else 0

            # Determine stage
            if pagerank > 0.3 and sources > 5 and chunk_count > 30:
                new_stage = "core"
            elif pagerank > 0.1 and sources > 3 and chunk_count > 20:
                new_stage = "established"
            elif chunk_count >= MIN_CHUNKS:
                new_stage = "emerging"
            else:
                new_stage = "candidate"

            dc.lifecycle_stage = new_stage
            dc.pagerank = pagerank
            dc.curriculum_count = sources
            updated += 1

        self.db.commit()
        return {"lifecycles_updated": updated}

    # ════════════════════════════════════════════════════════════
    # Reports & Introspection
    # ════════════════════════════════════════════════════════════

    def get_candidates(self, status: Optional[str] = None) -> list:
        q = self.db.query(DiscoveredConcept)
        if status:
            q = q.filter(DiscoveredConcept.status == status)
        candidates = q.order_by(DiscoveredConcept.created_at.desc()).all()

        return [{
            "id": str(c.id),
            "proposed_name": c.proposed_name,
            "description": c.description,
            "chunk_count": c.chunk_count,
            "source_count": c.source_count,
            "avg_similarity": c.avg_similarity,
            "confidence": c.confidence,
            "status": c.status,
            "lifecycle_stage": c.lifecycle_stage,
            "promoted_concept_id": str(c.promoted_concept_id) if c.promoted_concept_id else None,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        } for c in candidates]

    def get_lifecycle(self) -> dict:
        stages = defaultdict(int)
        for dc in self.db.query(DiscoveredConcept).all():
            stages[dc.lifecycle_stage or "candidate"] += 1

        return {
            "candidate": stages.get("candidate", 0),
            "emerging": stages.get("emerging", 0),
            "established": stages.get("established", 0),
            "core": stages.get("core", 0),
            "total": sum(stages.values()),
        }

    def get_candidate_evidence(self, candidate_id: str) -> list:
        cid = uuid.UUID(candidate_id)
        evidence = self.db.query(ConceptEvidence).filter(
            ConceptEvidence.discovered_concept_id == cid
        ).all()

        return [{
            "id": str(e.id),
            "chunk_id": str(e.chunk_id),
            "source_id": str(e.source_id),
            "similarity": e.similarity,
            "evidence_weight": e.evidence_weight,
        } for e in evidence]

    def discovery_report(self) -> dict:
        """Full ontology health report."""
        total_chunks = self.db.query(sa_func.count(KnowledgeSourceChunk.id)).scalar() or 0
        linked_chunks = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.concept_id.isnot(None)
        ).count()
        unknown_chunks = total_chunks - linked_chunks

        total_concepts = self.db.query(sa_func.count(Concept.id)).scalar() or 0
        total_candidates = self.db.query(DiscoveredConcept).count()
        promoted = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.status == "promoted"
        ).count()
        rejected = self.db.query(DiscoveredConcept).filter(
            DiscoveredConcept.status == "rejected"
        ).count()

        total_edges = self.db.query(sa_func.count(ConceptDependency.id)).scalar() or 0

        lifecycle = self.get_lifecycle()

        # Unknown chunk sources
        unknown_sources = self.db.query(KnowledgeSourceChunk.source_id).filter(
            KnowledgeSourceChunk.concept_id.is_(None)
        ).distinct().count()

        return {
            "total_chunks": total_chunks,
            "linked_chunks": linked_chunks,
            "unknown_chunks": unknown_chunks,
            "link_rate": round(linked_chunks / max(total_chunks, 1), 4),
            "total_concepts": total_concepts,
            "total_candidates": total_candidates,
            "promoted": promoted,
            "rejected": rejected,
            "total_graph_edges": total_edges,
            "unknown_chunk_sources": unknown_sources,
            "lifecycle_distribution": lifecycle,
            "recommendations": self._report_recommendations(
                unknown_chunks, total_candidates, lifecycle
            ),
        }

    def _report_recommendations(self, unknown_chunks, candidates, lifecycle) -> list:
        recs = []
        if unknown_chunks > 50:
            recs.append({
                "type": "run_discovery",
                "priority": "high",
                "message": f"{unknown_chunks} chunks unlinked. Run discover_candidates().",
            })
        if candidates > 0 and lifecycle.get("candidate", 0) > 5:
            recs.append({
                "type": "evaluate_promotions",
                "priority": "medium",
                "message": f"{lifecycle['candidate']} candidates pending evaluation.",
            })
        if lifecycle.get("core", 0) < 3 and lifecycle.get("established", 0) > 0:
            recs.append({
                "type": "strengthen_core",
                "priority": "low",
                "message": "Few core concepts. Consider adding more sources to established concepts.",
            })
        return recs
