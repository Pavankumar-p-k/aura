"""Phase 7.4 — Knowledge Evolution Engine

Analyzes how the knowledge graph evolves over time and produces:
  - Concept Maturity Scoring (nascent → mature)
  - Knowledge Decay Detection (losing relevance)
  - Evolution Reports (top gainers, losers, new insights)

Depends on ConceptEvolution records created by ResearchAgent runs.
"""
import uuid, json, logging
from datetime import datetime, timezone, timedelta
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, ConceptDependency, ConceptEvolution,
    ResearchRun, KnowledgeChange, GraphVersion, Subject,
)

logger = logging.getLogger(__name__)

# Maturity thresholds
MATURITY_FACTORS = {
    "run_count_weight": 0.30,
    "chunk_stability_weight": 0.20,
    "pagerank_stability_weight": 0.20,
    "edge_density_weight": 0.15,
    "age_weight": 0.15,
}

DECAY_WINDOW_DAYS = 30
STABILITY_WINDOW_DAYS = 14


class KnowledgeEvolutionEngine:
    """Analyzes knowledge graph evolution and produces maturity/decay insights."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Maturity Scoring ──────────────────────────────────────

    def compute_maturity(self, concept_id: str) -> dict:
        """Compute maturity score for a single concept (0 = nascent, 1 = mature)."""
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        evolutions = self.db.query(ConceptEvolution).filter(
            ConceptEvolution.concept_id == cid
        ).order_by(ConceptEvolution.timestamp).all()

        return self._score_maturity(concept, evolutions)

    def compute_all_maturities(self, subject_id: str) -> list:
        """Compute maturity for all concepts in a subject."""
        subid = uuid.UUID(subject_id)
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        results = []
        for c in concepts:
            evolutions = self.db.query(ConceptEvolution).filter(
                ConceptEvolution.concept_id == c.id
            ).order_by(ConceptEvolution.timestamp).all()
            score = self._score_maturity(c, evolutions)
            results.append(score)

        return sorted(results, key=lambda x: x["maturity_score"])

    def _score_maturity(self, concept, evolutions) -> dict:
        """Calculate maturity from multiple factors."""
        factors = {}

        # Factor 1: Number of research runs that touched this concept
        run_count = len(evolutions)
        run_score = min(1.0, run_count / 5)
        factors["run_count"] = {"raw": run_count, "score": run_score}

        # Factor 2: Chunk count stability
        if len(evolutions) >= 2:
            chunk_deltas = [
                abs(e.new_chunk_count - e.old_chunk_count)
                for e in evolutions[-5:]
            ]
            chunk_volatility = sum(chunk_deltas) / max(len(chunk_deltas), 1)
            chunk_stability = max(0, 1.0 - min(1.0, chunk_volatility / max(concept.chunk_count or 1, 1)))
        else:
            chunk_stability = 0.3  # Low confidence for new concepts
        factors["chunk_stability"] = {"raw": chunk_stability, "score": chunk_stability}

        # Factor 3: PageRank stability
        if len(evolutions) >= 2:
            pr_deltas = [
                abs(e.new_pagerank - e.old_pagerank)
                for e in evolutions[-5:]
            ]
            pr_volatility = sum(pr_deltas) / max(len(pr_deltas), 1)
            pr_stability = max(0, 1.0 - min(1.0, pr_volatility / 50))
        else:
            pr_stability = 0.3
        factors["pagerank_stability"] = {"raw": pr_stability, "score": pr_stability}

        # Factor 4: Edge density (how well-connected)
        edge_count = self.db.query(ConceptDependency).filter(
            (ConceptDependency.from_concept_id == concept.id) |
            (ConceptDependency.to_concept_id == concept.id)
        ).count()
        edge_density = min(1.0, edge_count / 8)
        factors["edge_density"] = {"raw": edge_count, "score": edge_density}

        # Factor 5: Age
        age_days = 0
        if evolutions:
            first = evolutions[0]
            age_days = (datetime.now(timezone.utc) - first.timestamp).days if first.timestamp else 0
        age_score = min(1.0, age_days / 60)
        factors["age"] = {"raw": age_days, "score": age_score}

        # Weighted composite
        maturity_score = (
            run_score * MATURITY_FACTORS["run_count_weight"] +
            chunk_stability * MATURITY_FACTORS["chunk_stability_weight"] +
            pr_stability * MATURITY_FACTORS["pagerank_stability_weight"] +
            edge_density * MATURITY_FACTORS["edge_density_weight"] +
            age_score * MATURITY_FACTORS["age_weight"]
        )

        # Level label
        if maturity_score >= 0.7:
            level = "mature"
        elif maturity_score >= 0.4:
            level = "developing"
        else:
            level = "nascent"

        return {
            "concept_id": str(concept.id),
            "concept_name": concept.name,
            "maturity_score": round(maturity_score, 4),
            "level": level,
            "factors": factors,
            "pagerank": concept.page_rank or 0.0,
            "chunk_count": concept.chunk_count or 0,
        }

    # ── Decay Detection ───────────────────────────────────────

    def detect_decay(self, subject_id: str, days: int = DECAY_WINDOW_DAYS) -> list:
        """Detect concepts showing knowledge decay."""
        subid = uuid.UUID(subject_id)
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        decaying = []
        for c in concepts:
            # Get recent evolution records
            recent = self.db.query(ConceptEvolution).filter(
                ConceptEvolution.concept_id == c.id,
                ConceptEvolution.timestamp >= cutoff,
            ).order_by(ConceptEvolution.timestamp.desc()).all()

            old_records = self.db.query(ConceptEvolution).filter(
                ConceptEvolution.concept_id == c.id,
                ConceptEvolution.timestamp < cutoff,
            ).order_by(ConceptEvolution.timestamp.desc()).all()

            signals = []

            # Signal 1: PageRank declining
            if len(recent) >= 2:
                pr_trend = recent[0].new_pagerank - recent[-1].old_pagerank
                if pr_trend < -5:
                    signals.append(f"PageRank dropped {abs(pr_trend):.1f} points")

            # Signal 2: Chunk count decreasing
            if recent and old_records:
                old_chunks = max(e.new_chunk_count for e in old_records)
                new_chunks = min(e.new_chunk_count for e in recent)
                if new_chunks < old_chunks * 0.7:
                    signals.append(f"Chunk count declined {old_chunks} → {new_chunks}")

            # Signal 3: No recent research runs touching this concept
            recent_runs = self.db.query(KnowledgeChange).join(
                ResearchRun, KnowledgeChange.research_run_id == ResearchRun.id
            ).filter(
                KnowledgeChange.entity_id == c.id,
                ResearchRun.started_at >= cutoff,
            ).count()
            if recent_runs == 0 and old_records:
                signals.append("No research updates in recent materials")

            # Signal 4: Low maturity + falling PageRank
            maturity = self._score_maturity(c, old_records + recent)
            if maturity["level"] == "nascent" and recent and recent[0].new_pagerank < 10:
                signals.append("Low maturity + low PageRank — may be obsolete")

            if signals:
                decaying.append({
                    "concept_id": str(c.id),
                    "concept_name": c.name,
                    "pagerank": c.page_rank or 0.0,
                    "maturity": maturity["level"],
                    "decay_signals": signals,
                    "decay_score": round(len(signals) / 4, 2),
                })

        return sorted(decaying, key=lambda x: x["decay_score"], reverse=True)

    # ── Evolution Report ──────────────────────────────────────

    def generate_report(self, subject_id: str,
                        days: int = 7) -> dict:
        """Generate a comprehensive evolution report for the last N days."""
        subid = uuid.UUID(subject_id)
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        subject = self.db.query(Subject).filter(Subject.id == subid).first()
        subject_name = subject.name if subject else "Unknown"

        # Recent research runs
        runs = self.db.query(ResearchRun).filter(
            ResearchRun.subject_id == subid,
            ResearchRun.started_at >= cutoff,
            ResearchRun.status == "completed",
        ).order_by(ResearchRun.started_at.desc()).all()

        # Aggregate changes
        total_new_concepts = sum(r.new_concepts or 0 for r in runs)
        total_new_edges = sum(r.new_edges or 0 for r in runs)
        total_chunks_matched = sum(r.matched_chunks or 0 for r in runs)

        # Top pagerank gainers
        evolutions = self.db.query(ConceptEvolution).filter(
            ConceptEvolution.timestamp >= cutoff
        ).all()

        concept_deltas = defaultdict(float)
        concept_counts = defaultdict(int)
        for ev in evolutions:
            delta = (ev.new_pagerank or 0) - (ev.old_pagerank or 0)
            concept_deltas[ev.concept_id] += delta
            concept_counts[ev.concept_id] += 1

        gainers = []
        losers = []
        for cid, total_delta in concept_deltas.items():
            avg_delta = total_delta / max(concept_counts[cid], 1)
            c = self.db.query(Concept).filter(Concept.id == cid).first()
            if not c:
                continue
            entry = {
                "concept_id": str(cid),
                "concept_name": c.name,
                "avg_delta": round(avg_delta, 2),
                "current_pagerank": round(c.page_rank or 0, 2),
            }
            if avg_delta > 0:
                gainers.append(entry)
            else:
                losers.append(entry)

        gainers.sort(key=lambda x: x["avg_delta"], reverse=True)
        losers.sort(key=lambda x: x["avg_delta"])

        # Decay analysis
        decaying = self.detect_decay(subject_id, days)

        # Concept maturity distribution
        maturities = self.compute_all_maturities(subject_id)
        mature_count = sum(1 for m in maturities if m["level"] == "mature")
        developing_count = sum(1 for m in maturities if m["level"] == "developing")
        nascent_count = sum(1 for m in maturities if m["level"] == "nascent")

        # New concepts created in this period
        new_concept_ids = set()
        for r in runs:
            if r.summary:
                try:
                    summary = json.loads(r.summary)
                    for nc in summary.get("new_concepts", []):
                        c = self.db.query(Concept).filter(
                            Concept.name == nc,
                            Concept.subject_id == subid,
                        ).first()
                        if c:
                            new_concept_ids.add(c.id)
                except (json.JSONDecodeError, TypeError):
                    pass

        new_concepts_list = []
        for cid in new_concept_ids:
            c = self.db.query(Concept).filter(Concept.id == cid).first()
            if c:
                # Get maturity
                evos = self.db.query(ConceptEvolution).filter(
                    ConceptEvolution.concept_id == c.id
                ).all()
                maturity = self._score_maturity(c, evos)
                new_concepts_list.append({
                    "id": str(c.id),
                    "name": c.name,
                    "chunk_count": c.chunk_count or 0,
                    "pagerank": c.page_rank or 0.0,
                    "maturity": maturity["level"],
                })

        report = {
            "subject_id": subject_id,
            "subject_name": subject_name,
            "period_days": days,
            "report_date": datetime.now(timezone.utc).isoformat(),
            "research_activity": {
                "runs_completed": len(runs),
                "new_concepts_added": total_new_concepts,
                "new_relationships": total_new_edges,
                "chunks_matched": total_chunks_matched,
                "documents_processed": len(runs),
            },
            "top_gainers": gainers[:10],
            "top_losers": losers[:5],
            "decaying_concepts": decaying[:10],
            "new_concepts": new_concepts_list,
            "knowledge_health": {
                "total_concepts": len(maturities),
                "mature": mature_count,
                "developing": developing_count,
                "nascent": nascent_count,
                "maturity_rate": round(mature_count / max(len(maturities), 1) * 100, 1),
            },
            "recommendations": self._generate_recommendations(
                decaying, new_concepts_list, maturities
            ),
        }

        return report

    def _generate_recommendations(self, decaying: list, new_concepts: list,
                                   maturities: list) -> list:
        """Generate actionable recommendations from evolution analysis."""
        recs = []

        if decaying:
            top_decay = decaying[:3]
            names = ", ".join(d["concept_name"] for d in top_decay)
            recs.append({
                "type": "review",
                "priority": "high",
                "message": f"Concepts showing decay: {names}. Consider reviewing teaching materials.",
                "concepts": [d["concept_name"] for d in top_decay],
            })

        if new_concepts:
            names = ", ".join(c["name"] for c in new_concepts[:5])
            recs.append({
                "type": "curriculum_expansion",
                "priority": "medium",
                "message": f"New concepts added: {names}. Add to daily learning plans.",
                "concepts": [c["name"] for c in new_concepts[:5]],
            })

        # Check for concepts that may need merging
        nascent = [m for m in maturities if m["level"] == "nascent"]
        if len(nascent) > 5:
            names = ", ".join(m["concept_name"] for m in nascent[:3])
            recs.append({
                "type": "graph_maintenance",
                "priority": "low",
                "message": f"{len(nascent)} concepts are still nascent. {names} may need more supporting material.",
                "concepts": [m["concept_name"] for m in nascent[:3]],
            })

        return recs

    # ── Concept timeline ──────────────────────────────────────

    def concept_timeline(self, concept_id: str) -> dict:
        """Get the full evolution timeline for a single concept."""
        cid = uuid.UUID(concept_id)
        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        evolutions = self.db.query(ConceptEvolution).filter(
            ConceptEvolution.concept_id == cid
        ).order_by(ConceptEvolution.timestamp).all()

        runs = self.db.query(ResearchRun).filter(
            ResearchRun.id.in_([e.research_run_id for e in evolutions if e.research_run_id])
        ).all() if evolutions else []
        run_map = {r.id: r for r in runs}

        timeline = []
        for ev in evolutions:
            run = run_map.get(ev.research_run_id) if ev.research_run_id else None
            timeline.append({
                "timestamp": ev.timestamp.isoformat() if ev.timestamp else None,
                "old_chunk_count": ev.old_chunk_count,
                "new_chunk_count": ev.new_chunk_count,
                "old_pagerank": round(ev.old_pagerank, 4) if ev.old_pagerank else 0,
                "new_pagerank": round(ev.new_pagerank, 4) if ev.new_pagerank else 0,
                "research_run_id": str(ev.research_run_id) if ev.research_run_id else None,
                "source_resource": str(run.resource_id) if run else None,
            })

        maturity = self.compute_maturity(concept_id)

        return {
            "concept_id": str(concept.id),
            "concept_name": concept.name,
            "current_pagerank": concept.page_rank or 0.0,
            "current_chunk_count": concept.chunk_count or 0,
            "maturity": maturity if isinstance(maturity, dict) else {},
            "evolution_events": len(timeline),
            "timeline": timeline,
        }

    # ── Subject health dashboard ──────────────────────────────

    def subject_health(self, subject_id: str) -> dict:
        """High-level health dashboard for a subject's knowledge graph."""
        subid = uuid.UUID(subject_id)
        subject = self.db.query(Subject).filter(Subject.id == subid).first()
        if not subject:
            return {"error": "Subject not found"}

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        # Graph stats
        version = self.db.query(GraphVersion).filter(
            GraphVersion.subject_id == subid
        ).order_by(GraphVersion.version_number.desc()).first()

        edge_count = 0
        if version:
            edge_count = self.db.query(ConceptDependency).filter(
                ConceptDependency.graph_version_id == version.id
            ).count()

        # Evolution stats
        total_runs = self.db.query(ResearchRun).filter(
            ResearchRun.subject_id == subid,
            ResearchRun.status == "completed",
        ).count()

        total_evolutions = self.db.query(ConceptEvolution).filter(
            ConceptEvolution.timestamp >= (datetime.now(timezone.utc) - timedelta(days=30))
        ).count()

        # Maturity distribution
        maturities = self.compute_all_maturities(subject_id)
        by_level = defaultdict(int)
        for m in maturities:
            by_level[m["level"]] += 1

        # Decay
        decaying = self.detect_decay(subject_id)

        # Average maturity
        avg_maturity = (
            sum(m["maturity_score"] for m in maturities) / max(len(maturities), 1)
        ) if maturities else 0

        return {
            "subject_id": subject_id,
            "subject_name": subject.name,
            "concepts": {
                "total": len(concepts),
                "mature": by_level.get("mature", 0),
                "developing": by_level.get("developing", 0),
                "nascent": by_level.get("nascent", 0),
            },
            "graph": {
                "total_edges": edge_count,
                "density": round(edge_count / max(len(concepts) * (len(concepts) - 1), 1), 4) if len(concepts) > 1 else 0,
                "versions": version.version_number if version else 0,
            },
            "evolution": {
                "total_research_runs": total_runs,
                "recent_evolution_events_30d": total_evolutions,
            },
            "health_score": round(avg_maturity * 100, 1),
            "decaying_concepts": len(decaying),
            "assessment": self._health_assessment(avg_maturity, len(decaying), len(concepts)),
        }

    def _health_assessment(self, avg_maturity, decaying_count, total_concepts):
        if avg_maturity >= 0.6 and decaying_count == 0:
            return "healthy"
        elif avg_maturity >= 0.4 and decaying_count <= max(2, total_concepts * 0.1):
            return "stable"
        elif avg_maturity >= 0.3:
            return "developing"
        else:
            return "fragile"
