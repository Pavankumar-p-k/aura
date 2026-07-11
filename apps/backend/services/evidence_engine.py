"""Phase 9.4 — Evidence Engine

Knowledge truth layer for AURA.

Tracks why AURA believes what it believes:
- Which chunks support/contradict/refine each concept
- Aggregate confidence per concept
- Source authority tracking
- Conflict detection and resolution

Without this, the knowledge graph has no epistemology.
"""
import uuid, logging, re, math
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, KnowledgeSource, KnowledgeSourceChunk,
    EvidenceRecord, KnowledgeClaim, ConceptConfidence,
    EVIDENCE_RELATION_TYPES, CLAIM_STATUSES,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)


class EvidenceEngine:
    """Evidence, confidence, and truth maintenance for the knowledge graph."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Claim Extraction
    # ════════════════════════════════════════════════════════════

    def extract_claims(self, chunk_id: str) -> dict:
        """Extract factual claims from a chunk text.

        Uses rule-based sentence splitting and claim detection.
        Returns created claims and their evidence links.
        """
        cid = uuid.UUID(chunk_id)
        chunk = self.db.query(KnowledgeSourceChunk).filter(
            KnowledgeSourceChunk.id == cid
        ).first()
        if not chunk:
            return {"error": "Chunk not found"}

        if not chunk.text:
            return {"claims_created": 0}

        # Split into candidate claim sentences
        sentences = self._split_into_claims(chunk.text)

        created = 0
        claim_ids = []
        for sentence in sentences:
            if len(sentence.split()) < 5:
                continue

            # Check if claim already exists
            existing = self.db.query(KnowledgeClaim).filter(
                KnowledgeClaim.claim_text == sentence
            ).first()

            if existing:
                claim = existing
            else:
                claim = KnowledgeClaim(
                    id=uuid.uuid4(),
                    claim_text=sentence,
                    confidence=0.5,
                    status="proposed",
                )
                self.db.add(claim)
                created += 1

            claim_ids.append(str(claim.id))

            # Auto-link to concept if chunk already has one
            if chunk.concept_id:
                relation = self._classify_claim_relation(
                    sentence, chunk.concept_id
                )
                self._create_evidence(
                    concept_id=str(chunk.concept_id),
                    source_id=str(chunk.source_id),
                    chunk_id=chunk_id,
                    claim_id=str(claim.id),
                    claim_text=sentence,
                    relation_type=relation,
                )

        self.db.commit()
        return {
            "chunk_id": chunk_id,
            "claims_created": created,
            "claims_found": len(claim_ids),
            "claim_ids": claim_ids,
        }

    def _split_into_claims(self, text: str) -> list:
        """Split text into candidate claim sentences."""
        # Split on sentence endings
        sentences = re.split(r'(?<=[.!?])\s+', text)
        # Filter very short or empty
        return [s.strip() for s in sentences if len(s.strip()) > 10]

    def _classify_claim_relation(self, claim_text: str,
                                  concept_id: uuid.UUID) -> str:
        """Classify the relation between a claim and a concept.

        Uses keyword heuristics:
        - Negative/contrastive language → contradict
        - Clarification/extension → refine
        - Example markers → example
        - Default → support
        """
        concept = self.db.query(Concept).filter(
            Concept.id == concept_id
        ).first()
        if not concept:
            return "support"

        name = concept.name.lower()
        claim_lower = claim_text.lower()

        # Contradiction signals
        contradict_signals = [
            "however", "but", "contrary", "unlike", "in contrast",
            "on the other hand", "disagrees", "refutes", "incorrect",
            "not the case", "misconception", "actually", "instead",
            "rather than", "alternative approach", "limitation",
            "drawback", "disadvantage", "problem with",
        ]
        if any(sig in claim_lower for sig in contradict_signals):
            return "contradict"

        # Refinement signals
        refine_signals = [
            "more specifically", "in particular", "for example",
            "such as", "including", "especially", "notably",
            "furthermore", "moreover", "additionally",
            "extends", "generalizes", "specializes",
            "a type of", "a form of", "variant",
        ]
        if any(sig in claim_lower for sig in refine_signals):
            return "refine"

        # Example signals
        if any(sig in claim_lower for sig in ["example", "instance", "illustration",
                                                "e.g.", "i.e."]):
            return "example"

        # Check if claim directly contradicts the concept name/description
        if concept.description:
            desc_lower = concept.description.lower()
            # If claim negates key aspects
            negations = ["not", "no", "never", "cannot", "does not"]
            for neg in negations:
                if neg in claim_lower and name in claim_lower:
                    return "contradict"

        return "support"

    # ════════════════════════════════════════════════════════════
    # Evidence Creation
    # ════════════════════════════════════════════════════════════

    def add_evidence(self, concept_id: str, source_id: str, chunk_id: str,
                     claim_text: str, relation_type: str = "support",
                     confidence_score: float = 0.5) -> dict:
        """Create a direct evidence record linking a claim to a concept."""
        if relation_type not in EVIDENCE_RELATION_TYPES:
            return {"error": f"Invalid relation type '{relation_type}'. "
                             f"Valid: {EVIDENCE_RELATION_TYPES}"}

        # Find or create claim
        existing_claim = self.db.query(KnowledgeClaim).filter(
            KnowledgeClaim.claim_text == claim_text
        ).first()
        if existing_claim:
            claim_id = existing_claim.id
        else:
            claim = KnowledgeClaim(
                id=uuid.uuid4(),
                claim_text=claim_text,
                confidence=confidence_score,
            )
            self.db.add(claim)
            self.db.flush()
            claim_id = claim.id

        evidence = EvidenceRecord(
            id=uuid.uuid4(),
            concept_id=uuid.UUID(concept_id),
            source_id=uuid.UUID(source_id),
            chunk_id=uuid.UUID(chunk_id),
            claim_id=claim_id,
            claim_text=claim_text,
            relation_type=relation_type,
            confidence_score=confidence_score,
            weight=self._compute_weight(source_id, relation_type),
        )
        self.db.add(evidence)

        self.db.commit()

        # Recompute confidence for the concept
        self.compute_concept_confidence(concept_id)

        return {
            "ok": True,
            "evidence_id": str(evidence.id),
            "claim_id": str(claim_id),
            "relation_type": relation_type,
        }

    def add_batch_evidence(self, evidence_list: list) -> dict:
        """Add multiple evidence records at once.

        evidence_list: [{
            "concept_id": "...", "source_id": "...", "chunk_id": "...",
            "claim_text": "...", "relation_type": "support"
        }]
        """
        added = 0
        concept_ids = set()
        for ev in evidence_list:
            result = self.add_evidence(
                concept_id=ev["concept_id"],
                source_id=ev["source_id"],
                chunk_id=ev["chunk_id"],
                claim_text=ev["claim_text"],
                relation_type=ev.get("relation_type", "support"),
                confidence_score=ev.get("confidence_score", 0.5),
            )
            if "error" not in result:
                added += 1
                concept_ids.add(ev["concept_id"])
            else:
                logger.warning(f"Failed to add evidence: {result['error']}")

        return {"evidence_added": added, "concepts_updated": len(concept_ids)}

    def _compute_weight(self, source_id: uuid.UUID, relation_type: str) -> float:
        """Compute evidence weight based on source authority."""
        base_weight = 0.3

        # Source type authority
        source = self.db.query(KnowledgeSource).filter(
            KnowledgeSource.id == source_id
        ).first()
        if source:
            type_weights = {
                "paper": 0.9, "textbook": 0.9, "pdf": 0.8,
                "documentation": 0.8, "lecture": 0.7,
                "website": 0.5, "video": 0.5,
                "notebook": 0.4, "code": 0.3,
            }
            base_weight = type_weights.get(source.source_type, 0.3)

        # Contradictory evidence gets lower weight by default
        if relation_type == "contradict":
            base_weight *= 0.8

        return round(base_weight, 4)

    # ════════════════════════════════════════════════════════════
    # Confidence Computation
    # ════════════════════════════════════════════════════════════

    def compute_concept_confidence(self, concept_id: str) -> dict:
        """Aggregate all evidence for a concept into a confidence score."""
        cid = uuid.UUID(concept_id)

        evidence = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == cid
        ).all()

        support_count = sum(1 for e in evidence if e.relation_type == "support")
        contradict_count = sum(1 for e in evidence if e.relation_type == "contradict")
        refine_count = sum(1 for e in evidence if e.relation_type in ("refine", "example"))
        total = len(evidence)

        # Weighted confidence
        if total == 0:
            confidence = 0.0
        else:
            # Each support adds +1, each contradict adds -1, each refine adds +0.5
            net = support_count - contradict_count + 0.5 * refine_count
            # Normalize to [0, 1] using logistic-like function
            confidence = 1.0 / (1.0 + math.exp(-net / max(total, 1) * 4))

        # Unique sources
        source_ids = set(e.source_id for e in evidence)

        conf = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.concept_id == cid
        ).first()

        if conf:
            conf.support_count = support_count
            conf.contradiction_count = contradict_count
            conf.refine_count = refine_count
            conf.total_evidence = total
            conf.confidence_score = round(confidence, 4)
            conf.source_count = len(source_ids)
            conf.last_updated = datetime.now(timezone.utc)
        else:
            conf = ConceptConfidence(
                concept_id=cid,
                support_count=support_count,
                contradiction_count=contradict_count,
                refine_count=refine_count,
                total_evidence=total,
                confidence_score=round(confidence, 4),
                source_count=len(source_ids),
            )
            self.db.add(conf)

        self.db.commit()

        return {
            "concept_id": concept_id,
            "support_count": support_count,
            "contradiction_count": contradict_count,
            "refine_count": refine_count,
            "total_evidence": total,
            "confidence_score": round(confidence, 4),
            "source_count": len(source_ids),
        }

    def compute_all_confidences(self) -> dict:
        """Recompute confidence for all concepts with evidence."""
        concept_ids = self.db.query(
            EvidenceRecord.concept_id.distinct()
        ).all()
        updated = 0
        for (cid,) in concept_ids:
            self.compute_concept_confidence(str(cid))
            updated += 1
        return {"concepts_updated": updated}

    # ════════════════════════════════════════════════════════════
    # Query
    # ════════════════════════════════════════════════════════════

    def get_concept_evidence(self, concept_id: str,
                              relation_type: Optional[str] = None,
                              limit: int = 50) -> list:
        """Get all evidence for a concept."""
        cid = uuid.UUID(concept_id)
        q = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == cid
        )
        if relation_type:
            q = q.filter(EvidenceRecord.relation_type == relation_type)

        records = q.order_by(EvidenceRecord.confidence_score.desc()).limit(limit).all()

        return [{
            "id": str(r.id),
            "claim_text": r.claim_text[:200],
            "relation_type": r.relation_type,
            "confidence_score": r.confidence_score,
            "weight": r.weight,
            "source_id": str(r.source_id),
            "chunk_id": str(r.chunk_id),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in records]

    def get_source_evidence(self, source_id: str, limit: int = 50) -> list:
        """Get all evidence contributed by a source."""
        sid = uuid.UUID(source_id)
        records = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.source_id == sid
        ).order_by(EvidenceRecord.confidence_score.desc()).limit(limit).all()

        result = []
        for r in records:
            concept = self.db.query(Concept).filter(
                Concept.id == r.concept_id
            ).first()
            result.append({
                "id": str(r.id),
                "concept_id": str(r.concept_id),
                "concept_name": concept.name if concept else "Unknown",
                "claim_text": r.claim_text[:200],
                "relation_type": r.relation_type,
                "confidence_score": r.confidence_score,
            })
        return result

    def get_concept_confidence(self, concept_id: str) -> dict:
        """Get the confidence summary for a concept."""
        cid = uuid.UUID(concept_id)
        conf = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.concept_id == cid
        ).first()

        concept = self.db.query(Concept).filter(Concept.id == cid).first()

        if not conf:
            return {
                "concept_id": concept_id,
                "concept_name": concept.name if concept else "Unknown",
                "confidence_score": 0.0,
                "support_count": 0,
                "contradiction_count": 0,
                "total_evidence": 0,
            }

        return {
            "concept_id": concept_id,
            "concept_name": concept.name if concept else "Unknown",
            "confidence_score": conf.confidence_score,
            "support_count": conf.support_count,
            "contradiction_count": conf.contradiction_count,
            "refine_count": conf.refine_count,
            "total_evidence": conf.total_evidence,
            "source_count": conf.source_count,
            "last_updated": conf.last_updated.isoformat() if conf.last_updated else None,
        }

    # ════════════════════════════════════════════════════════════
    # Conflict Detection
    # ════════════════════════════════════════════════════════════

    def detect_conflicts(self, concept_id: str) -> list:
        """Find contradictory evidence for a concept."""
        cid = uuid.UUID(concept_id)

        supports = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == cid,
            EvidenceRecord.relation_type == "support",
        ).all()
        contradicts = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == cid,
            EvidenceRecord.relation_type == "contradict",
        ).all()

        if not supports or not contradicts:
            return []

        conflicts = []
        for s in supports:
            for c in contradicts:
                conflict = self._assess_conflict(s, c)
                if conflict:
                    conflicts.append(conflict)

        return conflicts

    def _assess_conflict(self, support: EvidenceRecord,
                          contradict: EvidenceRecord) -> Optional[dict]:
        """Check if two evidence records truly conflict."""
        s_words = set(support.claim_text.lower().split())
        c_words = set(contradict.claim_text.lower().split())
        common = s_words & c_words

        # They conflict if they share key terms but reach opposite conclusions
        if len(common) >= 3:
            return {
                "support_id": str(support.id),
                "support_claim": support.claim_text[:200],
                "support_source": str(support.source_id),
                "contradict_id": str(contradict.id),
                "contradict_claim": contradict.claim_text[:200],
                "contradict_source": str(contradict.source_id),
                "shared_terms": list(common)[:10],
                "severity": "high" if support.weight > 0.7 else "medium",
            }
        return None

    # ════════════════════════════════════════════════════════════
    # Claim management
    # ════════════════════════════════════════════════════════════

    def update_claim_status(self, claim_id: str, status: str) -> dict:
        if status not in CLAIM_STATUSES:
            return {"error": f"Invalid status '{status}'"}
        cid = uuid.UUID(claim_id)
        claim = self.db.query(KnowledgeClaim).filter(
            KnowledgeClaim.id == cid
        ).first()
        if not claim:
            return {"error": "Claim not found"}
        claim.status = status
        self.db.commit()
        return {"ok": True, "claim_id": claim_id, "status": status}

    def get_claims(self, status: Optional[str] = None, limit: int = 50) -> list:
        q = self.db.query(KnowledgeClaim)
        if status:
            q = q.filter(KnowledgeClaim.status == status)
        claims = q.order_by(KnowledgeClaim.created_at.desc()).limit(limit).all()
        return [{
            "id": str(c.id),
            "claim_text": c.claim_text[:200],
            "status": c.status,
            "confidence": c.confidence,
            "created_at": c.created_at.isoformat() if c.created_at else None,
        } for c in claims]

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def evidence_dashboard(self) -> dict:
        """Full evidence system health report."""
        total_evidence = self.db.query(
            sa_func.count(EvidenceRecord.id)
        ).scalar() or 0
        total_claims = self.db.query(
            sa_func.count(KnowledgeClaim.id)
        ).scalar() or 0
        concepts_with_evidence = self.db.query(
            sa_func.count(ConceptConfidence.concept_id.distinct())
        ).scalar() or 0

        # Distribution by relation type
        type_dist = {}
        for t in EVIDENCE_RELATION_TYPES:
            count = self.db.query(EvidenceRecord).filter(
                EvidenceRecord.relation_type == t
            ).count()
            type_dist[t] = count

        # Confidence distribution
        confident_concepts = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score >= 0.7
        ).count()
        moderate_concepts = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score >= 0.4,
            ConceptConfidence.confidence_score < 0.7,
        ).count()
        weak_concepts = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.confidence_score > 0,
            ConceptConfidence.confidence_score < 0.4,
        ).count()

        # Claims by status
        claims_by_status = {}
        for s in CLAIM_STATUSES:
            count = self.db.query(KnowledgeClaim).filter(
                KnowledgeClaim.status == s
            ).count()
            claims_by_status[s] = count

        return {
            "total_evidence_records": total_evidence,
            "total_claims": total_claims,
            "concepts_with_evidence": concepts_with_evidence,
            "evidence_by_type": type_dist,
            "confidence_distribution": {
                "confident": confident_concepts,
                "moderate": moderate_concepts,
                "weak": weak_concepts,
                "no_evidence": max(0, (self.db.query(sa_func.count(Concept.id)).scalar() or 0)
                                   - concepts_with_evidence),
            },
            "claims_by_status": claims_by_status,
        }
