"""Phase 9.6 — Knowledge Conflict Resolution

Detects and resolves contradictions in the evidence base.

Conflict types:
  true_contradiction    — Claims directly oppose each other
  scope_difference     — Claims are both true but under different conditions
  terminology_difference — Same concept described with different terms
  outdated_evidence    — One claim supersedes the other
  unresolved           — Cannot determine the relationship

Knowledge states:
  accepted    — Evidence consensus
  disputed    — Active unresolved conflict
  conditional — True only under specific conditions
  deprecated  — Superseded by newer evidence
  rejected    — Contradicted by stronger evidence
"""
import uuid, logging, re
from datetime import datetime, timezone
from typing import Optional, List, Tuple
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, EvidenceRecord, KnowledgeSource,
    KnowledgeConflict, ConflictResolution,
    ConceptConfidence, CONFLICT_TYPES, RESOLUTION_STATUSES, RESOLUTION_TYPES,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)


class ConflictResolver:
    """Knowledge conflict detection and resolution engine."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Conflict Detection
    # ════════════════════════════════════════════════════════════

    def detect_conflicts(self, concept_id: Optional[str] = None) -> dict:
        """Scan evidence for contradictions and create conflict records."""
        q = self.db.query(EvidenceRecord)
        if concept_id:
            q = q.filter(EvidenceRecord.concept_id == uuid.UUID(concept_id))

        evidence = q.all()

        conflicts_found = 0
        conflicts_created = 0

        # Group by concept
        by_concept = defaultdict(list)
        for e in evidence:
            by_concept[str(e.concept_id)].append(e)

        for cid, records in by_concept.items():
            # Check for existing conflicts to avoid duplicates
            existing_pairs = set()
            existing = self.db.query(KnowledgeConflict).filter(
                KnowledgeConflict.concept_id == uuid.UUID(cid)
            ).all()
            for ex in existing:
                pair = tuple(sorted([str(ex.claim_a_id), str(ex.claim_b_id)]))
                existing_pairs.add(pair)

            # Compare all support/contradict pairs
            supports = [r for r in records if r.relation_type == "support"]
            contradicts = [r for r in records if r.relation_type == "contradict"]

            for s in supports:
                for c in contradicts:
                    pair = tuple(sorted([str(s.id), str(c.id)]))
                    if pair in existing_pairs:
                        continue

                    result = self._analyze_conflict(s, c, cid)
                    if result:
                        conflicts_found += 1

                        # Check if this is a meaningful conflict
                        classification = self._classify_conflict(
                            s.claim_text, c.claim_text, result["shared_terms"]
                        )
                        if classification:
                            conflict = KnowledgeConflict(
                                id=uuid.uuid4(),
                                concept_id=uuid.UUID(cid),
                                claim_a_id=s.id,
                                claim_b_id=c.id,
                                conflict_type=classification["type"],
                                severity=classification["severity"],
                                shared_terms=result["shared_terms"],
                                analysis=classification["explanation"],
                            )
                            self.db.add(conflict)
                            conflicts_created += 1

        self.db.commit()
        return {
            "conflicts_found": conflicts_found,
            "conflicts_created": conflicts_created,
        }

    def _analyze_conflict(self, evidence_a: EvidenceRecord,
                           evidence_b: EvidenceRecord,
                           concept_id: str) -> Optional[dict]:
        """Analyze two evidence records for potential conflict."""
        text_a = evidence_a.claim_text.lower()
        text_b = evidence_b.claim_text.lower()

        # Extract key terms
        words_a = set(self._key_terms(text_a))
        words_b = set(self._key_terms(text_b))
        shared = words_a & words_b

        # Must share enough vocabulary to be about the same topic
        if len(shared) < 2:
            return None

        return {
            "shared_terms": list(shared)[:10],
            "overlap_ratio": len(shared) / max(len(words_a | words_b), 1),
        }

    def _classify_conflict(self, text_a: str, text_b: str,
                            shared_terms: list) -> Optional[dict]:
        """Classify the type of conflict between two claims."""
        a_lower = text_a.lower()
        b_lower = text_b.lower()

        # ── Check for scope/condition signals ──────────────────
        scope_signals = ["when", "under", "if", "unless", "except",
                          "depending", "varies", "only when", "in some",
                          "in certain", "typically", "usually",
                          "for workloads", "for systems", "for applications"]

        a_has_scope = any(sig in a_lower for sig in scope_signals)
        b_has_scope = any(sig in b_lower for sig in scope_signals)

        if a_has_scope or b_has_scope:
            return {
                "type": "scope_difference",
                "severity": "low",
                "explanation": (
                    f"Claims differ by scope. '{text_a[:80]}...' vs "
                    f"'{text_b[:80]}...'. Both may be true under "
                    f"different conditions."
                ),
            }

        # ── Check for terminology differences ──────────────────
        # If they share few exact terms but seem to be about the same topic
        # through related vocabulary
        shared_set = set(shared_terms) if shared_terms else set()
        a_words = set(self._key_terms(a_lower))
        b_words = set(self._key_terms(b_lower))

        # Check for synonyms/related terms
        term_groups = self._detect_term_groups(a_words, b_words)
        if len(shared_set) < 3 and term_groups > 0:
            return {
                "type": "terminology_difference",
                "severity": "low",
                "explanation": (
                    f"Claims use different terminology for similar concepts. "
                    f"'{text_a[:80]}...' vs '{text_b[:80]}...'"
                ),
            }

        # ── Check for outdated evidence (temporal) ─────────────
        # Simplified: if one claim has recent sources and the other doesn't
        # This requires source timestamps — skipped for now

        # ── Default: true contradiction ────────────────────────
        # Count contradictive language
        contradiction_words = ["not", "no", "never", "cannot", "does not",
                                "do not", "is not", "are not", "unlike",
                                "however", "but", "contrary", "instead",
                                "fails", "incorrect", "wrong", "false"]

        a_negations = sum(1 for w in contradiction_words if w in a_lower)
        b_negations = sum(1 for w in contradiction_words if w in b_lower)

        if a_negations > 0 or b_negations > 0:
            severity = "high" if (a_negations > 0 and b_negations == 0) else "medium"
            return {
                "type": "true_contradiction",
                "severity": severity,
                "explanation": (
                    f"Direct contradiction detected. "
                    f"'{text_a[:80]}...' vs '{text_b[:80]}...'"
                ),
            }

        # ── Fallback: unresolved ──────────────────────────────
        return {
            "type": "unresolved",
            "severity": "medium",
            "explanation": (
                f"Cannot determine relationship between claims. "
                f"'{text_a[:80]}...' vs '{text_b[:80]}...'"
            ),
        }

    def _key_terms(self, text: str) -> list:
        """Extract significant keywords from text."""
        STOP_WORDS = {
            "the", "a", "an", "is", "are", "was", "were", "be", "been",
            "and", "or", "but", "in", "on", "at", "to", "for", "of",
            "by", "with", "from", "as", "that", "this", "it", "its",
            "has", "have", "not", "no", "can", "will", "would", "could",
            "should", "may", "might", "more", "most", "some", "any",
            "all", "each", "every", "both", "than", "very", "just",
            "also", "too", "only", "other", "such", "which", "into",
            "about", "like", "used", "using", "based", "through",
            "their", "them", "these", "those", "there", "here",
        }
        text = text.lower()
        words = re.findall(r'\b[a-zA-Z][a-zA-Z0-9]{2,}\b', text)
        return [w for w in words if w not in STOP_WORDS and not w.isdigit()]

    def _detect_term_groups(self, words_a: set, words_b: set) -> int:
        """Count related term groups between two word sets.

        Detects cases where different words describe the same concept.
        """
        term_clusters = [
            {"mutex", "lock", "semaphore", "critical section", "synchronization"},
            {"thread", "process", "task", "coroutine", "fiber"},
            {"memory", "ram", "storage", "cache", "page", "segment"},
            {"performance", "throughput", "latency", "efficiency", "speed"},
            {"network", "packet", "protocol", "tcp", "ip", "socket"},
            {"file", "disk", "io", "inode", "filesystem", "storage"},
            {"scheduling", "scheduler", "queue", "priority", "cfs", "rr"},
            {"virtual", "vm", "hypervisor", "container", "namespace"},
            {"encryption", "cryptography", "cipher", "key", "aes", "rsa"},
        ]

        matches = 0
        for cluster in term_clusters:
            a_match = bool(words_a & cluster)
            b_match = bool(words_b & cluster)
            if a_match and b_match:
                matches += 1

        return matches

    # ════════════════════════════════════════════════════════════
    # Conflict Resolution
    # ════════════════════════════════════════════════════════════

    def resolve_conflict(self, conflict_id: str, resolution_type: str,
                          explanation: str, confidence: float = 0.5) -> dict:
        """Apply a resolution to a conflict."""
        cid = uuid.UUID(conflict_id)
        conflict = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.id == cid
        ).first()
        if not conflict:
            return {"error": "Conflict not found"}
        if resolution_type not in RESOLUTION_TYPES:
            return {"error": f"Invalid resolution type. Valid: {RESOLUTION_TYPES}"}

        # Create resolution
        resolution = ConflictResolution(
            id=uuid.uuid4(),
            conflict_id=cid,
            resolution_type=resolution_type,
            explanation=explanation,
            confidence=confidence,
        )
        self.db.add(resolution)
        conflict.resolution_status = "resolved"
        self.db.commit()

        # Apply the resolution action
        action_result = self._apply_resolution(conflict, resolution_type)

        return {
            "ok": True,
            "resolution_id": str(resolution.id),
            "conflict_id": conflict_id,
            "resolution_type": resolution_type,
            "action": action_result,
        }

    def _apply_resolution(self, conflict: KnowledgeConflict,
                           resolution_type: str) -> dict:
        """Execute the resolution action on the evidence records."""
        claim_a = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.id == conflict.claim_a_id
        ).first()
        claim_b = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.id == conflict.claim_b_id
        ).first()
        if not claim_a or not claim_b:
            return {"error": "Evidence records not found"}

        if resolution_type == "reject_one":
            # Keep the one with higher confidence
            if claim_a.confidence_score >= claim_b.confidence_score:
                claim_b.confidence_score *= 0.3
            else:
                claim_a.confidence_score *= 0.3

        elif resolution_type == "conditional_accept":
            # Mark both as conditional (true under specific conditions)
            # For now, lower confidence slightly
            claim_a.confidence_score = (claim_a.confidence_score or 0.5) * 0.85
            claim_b.confidence_score = (claim_b.confidence_score or 0.5) * 0.85

        elif resolution_type == "supersede":
            # More recent source supersedes older
            if claim_a.created_at and claim_b.created_at:
                if claim_a.created_at > claim_b.created_at:
                    claim_b.confidence_score *= 0.2
                else:
                    claim_a.confidence_score *= 0.2

        elif resolution_type == "acknowledge_both":
            # Both valid — increase confidence slightly for being comprehensive
            claim_a.confidence_score = min(1.0, (claim_a.confidence_score or 0.5) * 1.1)
            claim_b.confidence_score = min(1.0, (claim_b.confidence_score or 0.5) * 1.1)

        # Merge: create a new evidence that synthesizes both claims
        elif resolution_type == "merge":
            merged = EvidenceRecord(
                id=uuid.uuid4(),
                concept_id=conflict.concept_id,
                source_id=claim_a.source_id,
                chunk_id=claim_a.chunk_id,
                claim_text=(
                    f"{claim_a.claim_text} [Context: {claim_b.claim_text}]"
                )[:500],
                relation_type="refine",
                confidence_score=max(claim_a.confidence_score or 0.5,
                                     claim_b.confidence_score or 0.5),
                weight=max(claim_a.weight or 1.0, claim_b.weight or 1.0),
            )
            self.db.add(merged)
            self.db.flush()

            # Create lineage links
            from models import EvidenceLineage
            for src in [claim_a, claim_b]:
                lineage = EvidenceLineage(
                    id=uuid.uuid4(),
                    parent_evidence_id=src.id,
                    child_evidence_id=merged.id,
                    reason="conflict_resolution_merge",
                )
                self.db.add(lineage)

        self.db.commit()

        # Recompute concept confidence
        self._recompute_confidence(str(conflict.concept_id))

        return {"resolution_type": resolution_type}

    def dismiss_conflict(self, conflict_id: str) -> dict:
        """Dismiss a conflict as not meaningful."""
        cid = uuid.UUID(conflict_id)
        conflict = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.id == cid
        ).first()
        if not conflict:
            return {"error": "Conflict not found"}
        conflict.resolution_status = "dismissed"
        self.db.commit()
        return {"ok": True, "conflict_id": conflict_id}

    def _recompute_confidence(self, concept_id: str):
        """Recompute concept confidence after resolution."""
        evidence = self.db.query(EvidenceRecord).filter(
            EvidenceRecord.concept_id == uuid.UUID(concept_id)
        ).all()

        if not evidence:
            return

        total_support = sum(1 for e in evidence if e.relation_type == "support")
        total_contradict = sum(1 for e in evidence if e.relation_type == "contradict")
        total_refine = sum(1 for e in evidence if e.relation_type in ("refine", "example"))

        # Weighted confidence based on evidence confidence scores
        weighted_sum = sum((e.confidence_score or 0.5) * (e.weight or 1.0)
                           for e in evidence)
        total_weight = sum(e.weight or 1.0 for e in evidence) or 1
        avg_confidence = weighted_sum / total_weight

        # Net score: support - contradict with weight
        net = (total_support - total_contradict + 0.5 * total_refine) / max(len(evidence), 1)

        # Combine into final score
        import math
        final = avg_confidence * (1.0 / (1.0 + math.exp(-2 * net)))

        conf = self.db.query(ConceptConfidence).filter(
            ConceptConfidence.concept_id == uuid.UUID(concept_id)
        ).first()
        if conf:
            conf.confidence_score = round(final, 4)
            conf.support_count = total_support
            conf.contradiction_count = total_contradict
            conf.refine_count = total_refine
            conf.total_evidence = len(evidence)
            conf.last_updated = datetime.now(timezone.utc)
        self.db.commit()

    # ════════════════════════════════════════════════════════════
    # Query
    # ════════════════════════════════════════════════════════════

    def get_conflicts(self, concept_id: Optional[str] = None,
                       status: Optional[str] = None,
                       limit: int = 50) -> list:
        q = self.db.query(KnowledgeConflict)
        if concept_id:
            q = q.filter(KnowledgeConflict.concept_id == uuid.UUID(concept_id))
        if status:
            q = q.filter(KnowledgeConflict.resolution_status == status)

        conflicts = q.order_by(KnowledgeConflict.created_at.desc()).limit(limit).all()

        result = []
        for c in conflicts:
            concept = self.db.query(Concept).filter(
                Concept.id == c.concept_id
            ).first()
            result.append({
                "id": str(c.id),
                "concept_id": str(c.concept_id),
                "concept_name": concept.name if concept else "Unknown",
                "conflict_type": c.conflict_type,
                "severity": c.severity,
                "resolution_status": c.resolution_status,
                "shared_terms": c.shared_terms,
                "analysis": c.analysis[:200] if c.analysis else "",
                "claim_a_id": str(c.claim_a_id),
                "claim_b_id": str(c.claim_b_id),
                "created_at": c.created_at.isoformat() if c.created_at else None,
                "resolutions": self._get_resolutions(c.id),
            })

        return result

    def _get_resolutions(self, conflict_id) -> list:
        resolutions = self.db.query(ConflictResolution).filter(
            ConflictResolution.conflict_id == conflict_id
        ).all()
        return [{
            "id": str(r.id),
            "resolution_type": r.resolution_type,
            "explanation": r.explanation[:200] if r.explanation else "",
            "confidence": r.confidence,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in resolutions]

    def get_conflict_summary(self, concept_id: str) -> dict:
        """Summary of conflict state for a concept."""
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()

        all_conflicts = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.concept_id == cid
        ).all()

        open_conflicts = [c for c in all_conflicts if c.resolution_status == "open"]
        by_type = defaultdict(int)
        for c in all_conflicts:
            by_type[c.conflict_type] += 1

        return {
            "concept_id": concept_id,
            "concept_name": concept.name if concept else "Unknown",
            "total_conflicts": len(all_conflicts),
            "open_conflicts": len(open_conflicts),
            "resolved_conflicts": sum(1 for c in all_conflicts
                                       if c.resolution_status == "resolved"),
            "dismissed_conflicts": sum(1 for c in all_conflicts
                                        if c.resolution_status == "dismissed"),
            "by_type": dict(by_type),
            "has_active_conflicts": len(open_conflicts) > 0,
        }

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def conflict_dashboard(self) -> dict:
        """Full conflict system health."""
        total = self.db.query(sa_func.count(KnowledgeConflict.id)).scalar() or 0
        open_c = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.resolution_status == "open"
        ).count()
        resolved = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.resolution_status == "resolved"
        ).count()
        dismissed = self.db.query(KnowledgeConflict).filter(
            KnowledgeConflict.resolution_status == "dismissed"
        ).count()

        # By type
        type_dist = defaultdict(int)
        for t in CONFLICT_TYPES:
            cnt = self.db.query(KnowledgeConflict).filter(
                KnowledgeConflict.conflict_type == t
            ).count()
            type_dist[t] = cnt

        # By severity
        severity_dist = {}
        for s in ["low", "medium", "high"]:
            cnt = self.db.query(KnowledgeConflict).filter(
                KnowledgeConflict.severity == s
            ).count()
            severity_dist[s] = cnt

        # Concepts with active conflicts
        concepts_with_conflicts = self.db.query(
            KnowledgeConflict.concept_id.distinct()
        ).count()

        total_resolutions = self.db.query(
            sa_func.count(ConflictResolution.id)
        ).scalar() or 0

        return {
            "total_conflicts": total,
            "open": open_c,
            "resolved": resolved,
            "dismissed": dismissed,
            "resolution_rate": round(resolved / max(total, 1) * 100, 1),
            "by_type": dict(type_dist),
            "by_severity": severity_dist,
            "concepts_with_conflicts": concepts_with_conflicts,
            "total_resolutions": total_resolutions,
        }
