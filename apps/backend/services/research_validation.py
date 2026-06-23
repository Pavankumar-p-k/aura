"""Phase 9.5 — Research Validation Agent

Validates concepts against the full evidence base.

Three tiers:
  Tier 1 — Internal corpus validation (chunks already in DB)
  Tier 2 — Cross-source agreement analysis
  Tier 3 — External research (stub — requires web/paper search)

Confidence is a product of:
  authority_weight × source_diversity × evidence_agreement × recency × contradiction_penalty
"""
import uuid, logging, math
from datetime import datetime, timezone, timedelta
from typing import Optional, List
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, KnowledgeSource, KnowledgeSourceChunk,
    EvidenceRecord, KnowledgeClaim, ConceptConfidence,
    ResearchValidation, EvidenceLineage,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

# Source type authority weights
SOURCE_AUTHORITY = {
    "paper": 0.90, "textbook": 0.90, "pdf": 0.80,
    "documentation": 0.80, "lecture": 0.70,
    "website": 0.55, "video": 0.50,
    "notebook": 0.40, "code": 0.35,
    "article": 0.60, "book": 0.85,
    "blog": 0.35,
}

VALIDATION_THRESHOLD = 0.75  # Concepts below this trigger validation


class ResearchValidationAgent:
    """Validates concepts against evidence and assigns research-grade confidence."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Core validation pipeline
    # ════════════════════════════════════════════════════════════

    def validate_concept(self, concept_id: str, tier: str = "internal") -> dict:
        """Run full validation pipeline for a concept."""
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        # Create validation run
        conf_before = self._get_confidence(concept_id)
        run = ResearchValidation(
            id=uuid.uuid4(),
            concept_id=cid,
            tier=tier,
            confidence_before=conf_before,
        )
        self.db.add(run)
        self.db.commit()

        try:
            # Tier 1: Internal corpus validation
            t1_result = self._tier1_internal_validation(cid)
            total_sources = t1_result["sources_scanned"]
            total_evidence = t1_result["new_evidence"]

            # Tier 2: Cross-source agreement
            t2_result = self._tier2_cross_source_agreement(cid)
            diversity = t2_result["diversity_score"]
            agreement = t2_result["agreement_rate"]

            # Tier 3: External research (stub)
            t3_result = {"sources_scanned": 0, "new_evidence": 0}
            if tier == "external":
                t3_result = self._tier3_external_research(cid)

            # Compute final confidence
            confidence = self._compute_v2_confidence(cid)

            # Update run
            run.status = "COMPLETED"
            run.sources_scanned = total_sources + t3_result["sources_scanned"]
            run.new_evidence = total_evidence + t3_result["new_evidence"]
            run.confidence_after = confidence
            run.source_diversity_score = diversity
            run.cross_source_agreement = agreement
            run.recency_score = self._recency_score(cid)
            run.completed_at = datetime.now(timezone.utc)
            self.db.commit()

            return {
                "ok": True,
                "validation_id": str(run.id),
                "concept_id": concept_id,
                "concept_name": concept.name,
                "confidence_before": round(conf_before, 4),
                "confidence_after": round(confidence, 4),
                "change": round(confidence - conf_before, 4),
                "sources_scanned": run.sources_scanned,
                "new_evidence": run.new_evidence,
                "source_diversity": round(diversity, 4),
                "cross_source_agreement": round(agreement, 4),
                "recency_score": round(run.recency_score, 4),
            }

        except Exception as e:
            run.status = "FAILED"
            self.db.commit()
            logger.error(f"Validation failed for concept {concept_id}: {e}")
            return {"error": str(e)}

    # ── Tier 1: Internal corpus ─────────────────────────────

    def _tier1_internal_validation(self, concept_id) -> dict:
        """Search existing knowledge base for evidence about a concept.

        Scans all chunks in the DB for mentions of the concept name,
        creates evidence links for any that aren't already linked.
        """
        concept = self.db.query(Concept).filter(
            Concept.id == concept_id
        ).first()
        if not concept:
            return {"sources_scanned": 0, "new_evidence": 0}

        name = concept.name.lower()
        name_variants = self._name_variants(name)

        # Find chunks mentioning this concept but not yet linked
        unlinked = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.concept_id.is_(None),
        ).all()

        new_evidence = 0
        sources_scanned = 0
        source_ids = set()

        for chunk in unlinked:
            text_lower = chunk.text.lower()
            if any(variant in text_lower for variant in name_variants):
                sources_scanned += 1
                source_ids.add(str(chunk.source_id))

                # Check if evidence already exists
                existing = self.db.query(EvidenceRecord).filter(
                    EvidenceRecord.concept_id == concept_id,
                    EvidenceRecord.chunk_id == chunk.id,
                ).first()
                if existing:
                    continue

                # Create evidence
                claim_text = self._extract_claim_sentence(chunk.text, name)
                relation = self._classify_claim_relation_internal(
                    chunk.text, name
                )
                confidence_score = 0.5  # baseline; improved by tier 2

                evidence = EvidenceRecord(
                    id=uuid.uuid4(),
                    concept_id=concept_id,
                    source_id=chunk.source_id,
                    chunk_id=chunk.id,
                    claim_text=claim_text[:500],
                    relation_type=relation,
                    confidence_score=confidence_score,
                    weight=self._authority_weight(str(chunk.source_id)),
                )
                self.db.add(evidence)
                new_evidence += 1

                # Link chunk to concept
                chunk.concept_id = concept_id

        self.db.commit()
        return {
            "sources_scanned": sources_scanned,
            "new_evidence": new_evidence,
            "unique_sources": len(source_ids),
        }

    def _name_variants(self, name: str) -> list:
        variants = [name]
        # Handle acronyms: "Virtual Memory" → "VM"
        words = name.split()
        if len(words) >= 2:
            acronym = "".join(w[0] for w in words if w)
            if len(acronym) >= 2:
                variants.append(acronym.lower())
        # Handle common abbreviations
        abbreviated = name.replace(" ", "_").replace("-", "_")
        if abbreviated != name:
            variants.append(abbreviated)
        return variants

    def _extract_claim_sentence(self, text: str, concept_name: str) -> str:
        """Extract the sentence containing the concept mention."""
        import re
        sentences = re.split(r'(?<=[.!?])\s+', text)
        for s in sentences:
            if concept_name in s.lower():
                return s.strip()
        return text[:300]

    def _classify_claim_relation_internal(self, text: str,
                                           concept_name: str) -> str:
        """Classify claim relation based on text content."""
        lower = text.lower()
        contradict_signals = ["however", "but", "contrary", "unlike",
                               "in contrast", "limitation", "drawback"]
        if any(sig in lower for sig in contradict_signals):
            return "contradict"
        return "support"

    # ── Tier 2: Cross-source agreement ──────────────────────

    def _tier2_cross_source_agreement(self, concept_id) -> dict:
        """Analyze agreement across different sources for a concept."""
        evidence = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == concept_id
        ).all()

        # Group by source
        source_relations = defaultdict(list)
        for e in evidence:
            source_relations[str(e.source_id)].append(e.relation_type)

        # Count source families that agree vs disagree
        support_sources = 0
        contradict_sources = 0
        mixed_sources = 0

        for src_id, relations in source_relations.items():
            has_support = any(r == "support" for r in relations)
            has_contradict = any(r == "contradict" for r in relations)

            if has_support and not has_contradict:
                support_sources += 1
            elif has_contradict and not has_support:
                contradict_sources += 1
            else:
                mixed_sources += 1

        total_sources = len(source_relations)
        agreement_rate = (support_sources + 0.5 * mixed_sources) / max(total_sources, 1)

        # Diversity: more distinct source families → higher score
        type_counts = defaultdict(int)
        for src_id in source_relations:
            source = self.db.query(KnowledgeSource).filter(
                KnowledgeSource.id == uuid.UUID(src_id)
            ).first()
            if source:
                type_counts[source.source_type] += 1

        n_types = len(type_counts)
        diversity = min(1.0, n_types / 4)  # 4+ types = max diversity

        return {
            "agreement_rate": agreement_rate,
            "diversity_score": diversity,
            "support_sources": support_sources,
            "contradict_sources": contradict_sources,
            "mixed_sources": mixed_sources,
            "total_sources": total_sources,
            "source_type_distribution": dict(type_counts),
        }

    # ── Tier 3: External research (stub) ────────────────────

    def _tier3_external_research(self, concept_id) -> dict:
        """Search external sources for evidence. Stub for future implementation.

        Phase 9.6+ will add web search, paper search, etc.
        """
        return {"sources_scanned": 0, "new_evidence": 0}

    # ════════════════════════════════════════════════════════════
    # v2 Confidence computation
    # ════════════════════════════════════════════════════════════

    def compute_v2_confidence(self, concept_id: str) -> dict:
        """Compute research-grade confidence for a concept.

        confidence = authority × diversity × agreement × recency × contradiction_penalty
        """
        cid = uuid.UUID(concept_id)
        evidence = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == cid
        ).all()

        if not evidence:
            return {
                "concept_id": concept_id,
                "confidence_score": 0.0,
                "components": {},
            }

        # ── Component 1: Authority (per-source, not per-record) ─
        source_authorities = {}
        for e in evidence:
            src_key = str(e.source_id)
            if src_key not in source_authorities:
                source = self.db.query(KnowledgeSource).filter(
                    KnowledgeSource.id == e.source_id
                ).first()
                authority = SOURCE_AUTHORITY.get(source.source_type, 0.5) if source else 0.5
                source_authorities[src_key] = authority

        avg_authority = sum(source_authorities.values()) / max(len(source_authorities), 1)

        # ── Component 2: Source diversity ──────────────────────
        source_type_set = set()
        for e in evidence:
            source = self.db.query(KnowledgeSource).filter(
                KnowledgeSource.id == e.source_id
            ).first()
            if source:
                source_type_set.add(source.source_type)

        diversity = min(1.0, len(source_type_set) / 4)

        # ── Component 3: Cross-source agreement ────────────────
        source_relations = defaultdict(list)
        for e in evidence:
            source_relations[str(e.source_id)].append(e.relation_type)

        support_sources = 0
        contradict_sources = 0
        mixed_sources = 0

        for src_id, relations in source_relations.items():
            has_support = any(r == "support" for r in relations)
            has_contradict = any(r == "contradict" for r in relations)
            if has_support and not has_contradict:
                support_sources += 1
            elif has_contradict and not has_support:
                contradict_sources += 1
            else:
                mixed_sources += 1

        total = len(source_relations)
        agreement = (support_sources + 0.5 * mixed_sources) / max(total, 1)

        # ── Component 4: Recency ───────────────────────────────
        recency = self._recency_score(cid)

        # ── Component 5: Contradiction penalty ─────────────────
        total_support = sum(1 for e in evidence if e.relation_type == "support")
        total_contradict = sum(1 for e in evidence if e.relation_type == "contradict")
        total_refine = sum(1 for e in evidence if e.relation_type in ("refine", "example"))

        # Penalty: fewer contradictions vs support = better
        if total_support + total_contradict == 0:
            contradiction_penalty = 0.5
        else:
            ratio = total_support / max(total_support + total_contradict, 1)
            contradiction_penalty = 0.5 + 0.5 * ratio

        # ── Combine ────────────────────────────────────────────
        confidence = avg_authority * diversity * agreement * recency * contradiction_penalty

        # Soft-clamp: gentle logistic curve to [0, 1]
        confidence = 1.0 / (1.0 + math.exp(-3 * (confidence - 0.5)))

        # Update DB
        conf = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.concept_id == cid
        ).first()
        if conf:
            conf.confidence_score = round(confidence, 4)
            conf.support_count = total_support
            conf.contradiction_count = total_contradict
            conf.refine_count = total_refine
            conf.total_evidence = len(evidence)
            conf.source_count = len(source_relations)
        self.db.commit()

        return {
            "concept_id": concept_id,
            "confidence_score": round(confidence, 4),
            "components": {
                "avg_authority": round(avg_authority, 4),
                "source_diversity": round(diversity, 4),
                "cross_source_agreement": round(agreement, 4),
                "recency": round(recency, 4),
                "contradiction_penalty": round(contradiction_penalty, 4),
            },
            "evidence_counts": {
                "support": total_support,
                "contradict": total_contradict,
                "refine": total_refine,
                "total": len(evidence),
            },
            "source_count": len(source_relations),
        }

    def _compute_v2_confidence(self, concept_id) -> float:
        """Internal: compute and return just the score."""
        result = self.compute_v2_confidence(str(concept_id))
        return result["confidence_score"]

    def _recency_score(self, concept_id) -> float:
        """Score based on how recent the evidence is."""
        evidence = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == concept_id
        ).order_by(EvidenceRecord.created_at.desc()).limit(1).first()

        if not evidence or not evidence.created_at:
            return 0.5

        days_old = (datetime.now(timezone.utc) - evidence.created_at).days
        if days_old <= 30:
            return 1.0
        elif days_old <= 90:
            return 0.9
        elif days_old <= 180:
            return 0.75
        elif days_old <= 365:
            return 0.5
        else:
            return 0.3

    def _authority_weight(self, source_id: str) -> float:
        """Get authority weight for a single source."""
        sid = uuid.UUID(source_id)
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == sid
        ).first()
        if source:
            return SOURCE_AUTHORITY.get(source.source_type, 0.5)
        return 0.5

    # ════════════════════════════════════════════════════════════
    # Batch validation
    # ════════════════════════════════════════════════════════════

    def validate_all(self, tier: str = "internal",
                     threshold: float = VALIDATION_THRESHOLD) -> dict:
        """Validate all concepts below the confidence threshold."""
        concepts = self.db.query(Concept).all()
        results = []

        for concept in concepts:
            conf = self._get_confidence(str(concept.id))
            if conf < threshold:
                result = self.validate_concept(str(concept.id), tier)
                if "error" not in result:
                    results.append(result)

        return {
            "total_validated": len(results),
            "concepts_below_threshold": len([
                c for c in concepts
                if self._get_confidence(str(c.id)) < threshold
            ]),
            "results": results[:20],
        }

    def _get_confidence(self, concept_id: str) -> float:
        """Get the current confidence score for a concept."""
        cid = uuid.UUID(concept_id)
        conf = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.concept_id == cid
        ).first()

        # If no cached confidence, compute from evidence
        if not conf:
            evidence = self.db.query(EvidenceRecord).filter(
                EvidenceRecord.concept_id == cid
            ).count()
            if evidence == 0:
                return 0.0
            return self.compute_v2_confidence(concept_id)["confidence_score"]

        return conf.confidence_score or 0.0

    # ════════════════════════════════════════════════════════════
    # Evidence lineage
    # ════════════════════════════════════════════════════════════

    def add_lineage(self, parent_evidence_id: str, child_evidence_id: str,
                     reason: str = "validation") -> dict:
        peid = uuid.UUID(parent_evidence_id)
        ceid = uuid.UUID(child_evidence_id)

        lineage = EvidenceLineage(
            id=uuid.uuid4(),
            parent_evidence_id=peid,
            child_evidence_id=ceid,
            reason=reason,
        )
        self.db.add(lineage)
        self.db.commit()

        return {"ok": True, "lineage_id": str(lineage.id)}

    def get_lineage(self, evidence_id: str) -> list:
        eid = uuid.UUID(evidence_id)
        lineage = self.db.query(EvidenceLineage).filter(
            (EvidenceLineage.parent_evidence_id == eid) |
            (EvidenceLineage.child_evidence_id == eid)
        ).all()

        return [{
            "id": str(l.id),
            "parent_id": str(l.parent_evidence_id),
            "child_id": str(l.child_evidence_id),
            "reason": l.reason,
            "created_at": l.created_at.isoformat() if l.created_at else None,
        } for l in lineage]

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def validation_dashboard(self) -> dict:
        """Full validation system health."""
        total_validations = self.db.query(
            sa_func.count(ResearchValidation.id)
        ).scalar() or 0
        completed = self.db.query(ResearchValidation).filter(
            ResearchValidation.status == "COMPLETED"
        ).count()
        total_new_evidence = self.db.query(
            sa_func.sum(ResearchValidation.new_evidence)
        ).scalar() or 0

        # Concepts by confidence tier
        confident = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score >= 0.75
        ).count()
        moderate = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score >= 0.5,
            ConceptConfidence.confidence_score < 0.75,
        ).count()
        weak = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score >= 0.25,
            ConceptConfidence.confidence_score < 0.5,
        ).count()
        very_weak = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score > 0,
            ConceptConfidence.confidence_score < 0.25,
        ).count()
        no_data = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score == 0
        ).count()

        # Validations by tier
        tier_dist = {}
        for t in ["internal", "external"]:
            cnt = self.db.query(ResearchValidation).filter(
                ResearchValidation.tier == t
            ).count()
            tier_dist[t] = cnt

        return {
            "total_validations": total_validations,
            "completed": completed,
            "total_new_evidence": total_new_evidence,
            "tier_distribution": tier_dist,
            "concept_confidence_distribution": {
                "confident_75+": confident,
                "moderate_50-75": moderate,
                "weak_25-50": weak,
                "very_weak_1-25": very_weak,
                "no_evidence": no_data,
            },
        }
