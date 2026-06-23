"""Phase 8.7 — Outcome Analytics

Aggregates intervention data into insights, cohort analyses, and strategy rankings.

Questions answered:
  - Which strategy works best for beginners?
  - Which concepts respond best to diagrams?
  - Does the planner outperform the policy engine?
  - Do teaching sessions outperform quizzes?
  - What predicts mastery growth?
  - What predicts dropout?

Architecture:
  LearningIntervention
          ↓
  OutcomeAnalytics
          ↓
  Cohort Analysis
          ↓
  Strategy Ranking
          ↓
  Policy Learning
"""
import uuid, math, logging
from datetime import datetime, timezone
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningIntervention, InterventionAnalytic, CohortOutcome, StrategyRanking,
    Concept,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)


class OutcomeAnalytics:
    """Aggregates intervention outcomes into actionable insights."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Refresh — Recompute all analytic layers
    # ════════════════════════════════════════════════════════════

    def refresh_all(self) -> dict:
        """Refresh all analytic tables from raw intervention data."""
        self._refresh_intervention_analytics()
        self._refresh_cohort_outcomes()
        self._refresh_strategy_rankings()
        return {"ok": True, "tables_updated": ["intervention_analytics", "cohort_outcomes", "strategy_rankings"]}

    def _refresh_intervention_analytics(self):
        """Recompute InterventionAnalytic for every completed intervention."""
        # Clear existing
        self.db.query(InterventionAnalytic).delete()
        self.db.commit()

        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None),
            LearningIntervention.post_mastery.isnot(None),
        ).all()

        for iv in interventions:
            mg = iv.post_mastery - iv.pre_mastery
            rg = -(iv.post_forgetting_risk - iv.pre_forgetting_risk) if iv.post_forgetting_risk else 0

            analytic = InterventionAnalytic(
                id=uuid.uuid4(),
                intervention_id=iv.id,
                elg=iv.success_score,
                mastery_gain=round(mg, 4),
                retention_gain=round(rg, 4),
                velocity_gain=round((iv.post_velocity or 0) - (iv.pre_velocity or 0), 6),
                beginner_session=iv.pre_mastery < 0.3,
                advanced_session=iv.pre_mastery > 0.7,
            )
            self.db.add(analytic)

        self.db.commit()

    def _refresh_cohort_outcomes(self):
        """Recompute CohortOutcome for every cohort x intervention_type x concept."""
        self.db.query(CohortOutcome).delete()
        self.db.commit()

        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None),
            LearningIntervention.post_mastery.isnot(None),
        ).all()

        if not interventions:
            return

        # Define cohorts based on pre_mastery
        def cohort_key(pre_m):
            if pre_m < 0.3:
                return "beginner"
            elif pre_m < 0.6:
                return "intermediate"
            else:
                return "advanced"

        # Group: (cohort, intervention_type, concept_id, source)
        groups = defaultdict(list)
        for iv in interventions:
            ck = cohort_key(iv.pre_mastery)
            groups[("all", iv.intervention_type, None, None)].append(iv)
            groups[(ck, iv.intervention_type, None, None)].append(iv)
            groups[(ck, iv.intervention_type, str(iv.concept_id), None)].append(iv)
            groups[("all", iv.intervention_type, str(iv.concept_id), None)].append(iv)
            if iv.intervention_source:
                groups[("all", iv.intervention_type, None, iv.intervention_source)].append(iv)
                groups[(ck, iv.intervention_type, None, iv.intervention_source)].append(iv)

        for (ck, itype, cid_str, src), members in groups.items():
            scores = [m.success_score for m in members if m.success_score is not None]
            if not scores:
                continue
            mgs = [m.post_mastery - m.pre_mastery for m in members]
            rgs = [
                -((m.post_forgetting_risk or m.pre_forgetting_risk) - m.pre_forgetting_risk)
                for m in members
            ]

            outcome = CohortOutcome(
                id=uuid.uuid4(),
                cohort_key=ck,
                intervention_type=itype,
                concept_id=uuid.UUID(cid_str) if cid_str else None,
                intervention_source=src,
                count=len(scores),
                avg_elg=round(sum(scores) / len(scores), 4),
                std_elg=round(self._std(scores), 4),
                min_elg=round(min(scores), 4),
                max_elg=round(max(scores), 4),
                avg_mastery_gain=round(sum(mgs) / len(mgs), 4) if mgs else 0,
                avg_retention_gain=round(sum(rgs) / len(rgs), 4) if rgs else 0,
                high_impact_pct=round(sum(1 for s in scores if s >= 0.7) / len(scores), 4),
            )
            self.db.add(outcome)

        self.db.commit()

    def _refresh_strategy_rankings(self):
        """Recompute StrategyRanking from cohort data."""
        self.db.query(StrategyRanking).delete()
        self.db.commit()

        cohorts = self.db.query(CohortOutcome).filter(
            CohortOutcome.count >= 3,
        ).all()

        if not cohorts:
            return

        # Rankings by type
        rank_configs = [
            ("overall", None, None, None),
            ("by_source", None, None, None),
        ]

        # by_cohort: each cohort key
        cohort_keys = set(c.cohort_key for c in cohorts)
        for ck in cohort_keys:
            rank_configs.append(("by_cohort", ck, None, None))

        # by_concept: each concept
        concept_ids = set()
        for c in cohorts:
            if c.concept_id:
                concept_ids.add(str(c.concept_id))
        for cid in concept_ids:
            rank_configs.append(("by_concept", cid, None, None))

        rank_num = 0
        for rank_type, dim_key, filter_type, filter_src in rank_configs:
            q = self.db.query(CohortOutcome).filter(
                CohortOutcome.count >= 3,
            )
            if rank_type == "overall":
                q = q.filter(
                    CohortOutcome.cohort_key == "all",
                    CohortOutcome.concept_id.is_(None),
                    CohortOutcome.intervention_source.is_(None),
                )
            elif rank_type == "by_source":
                q = q.filter(
                    CohortOutcome.cohort_key == "all",
                    CohortOutcome.concept_id.is_(None),
                    CohortOutcome.intervention_source.isnot(None),
                )
            elif rank_type == "by_cohort":
                q = q.filter(
                    CohortOutcome.cohort_key == dim_key,
                    CohortOutcome.concept_id.is_(None),
                    CohortOutcome.intervention_source.is_(None),
                )
            elif rank_type == "by_concept":
                q = q.filter(
                    CohortOutcome.cohort_key == "all",
                    CohortOutcome.concept_id == uuid.UUID(dim_key),
                    CohortOutcome.intervention_source.is_(None),
                )

            results = q.order_by(CohortOutcome.avg_elg.desc()).all()

            for i, row in enumerate(results):
                # Compute trend vs previous refresh
                prev = self.db.query(StrategyRanking).filter(
                    StrategyRanking.rank_type == rank_type,
                    StrategyRanking.dimension_key == (dim_key or "all"),
                    StrategyRanking.intervention_type == row.intervention_type,
                ).order_by(StrategyRanking.computed_at.desc()).first()

                trend = "new"
                if prev:
                    if row.avg_elg > prev.avg_elg + 0.02:
                        trend = "rising"
                    elif row.avg_elg < prev.avg_elg - 0.02:
                        trend = "declining"
                    else:
                        trend = "stable"

                ranking = StrategyRanking(
                    id=uuid.uuid4(),
                    rank_type=rank_type,
                    dimension_key=dim_key or "all",
                    intervention_type=row.intervention_type,
                    rank=i + 1,
                    avg_elg=row.avg_elg,
                    count=row.count,
                    trend=trend,
                )
                self.db.add(ranking)
                rank_num += 1

        self.db.commit()

    def _std(self, values: list[float]) -> float:
        if len(values) < 2:
            return 0.0
        mean = sum(values) / len(values)
        variance = sum((x - mean) ** 2 for x in values) / len(values)
        return math.sqrt(variance)

    # ════════════════════════════════════════════════════════════
    # Query Methods
    # ════════════════════════════════════════════════════════════

    def best_for_beginner(self) -> list[dict]:
        """Which strategy works best for beginners?"""
        rows = self.db.query(CohortOutcome).filter(
            CohortOutcome.cohort_key == "beginner",
            CohortOutcome.concept_id.is_(None),
            CohortOutcome.intervention_source.is_(None),
            CohortOutcome.count >= 3,
        ).order_by(CohortOutcome.avg_elg.desc()).all()

        return [
            {"intervention_type": r.intervention_type, "avg_elg": r.avg_elg,
             "count": r.count, "avg_mastery_gain": r.avg_mastery_gain,
             "high_impact_pct": r.high_impact_pct}
            for r in rows
        ]

    def best_for_concept(self, concept_id: str) -> list[dict]:
        """Rank interventions for a specific concept."""
        rows = self.db.query(CohortOutcome).filter(
            CohortOutcome.concept_id == uuid.UUID(concept_id),
            CohortOutcome.intervention_source.is_(None),
            CohortOutcome.count >= 2,
        ).order_by(CohortOutcome.avg_elg.desc()).all()

        concept = self.db.query(Concept).filter(
            Concept.id == uuid.UUID(concept_id)
        ).first()
        cname = concept.name if concept else "Unknown"

        return [
            {
                "concept": cname,
                "intervention_type": r.intervention_type,
                "avg_elg": r.avg_elg,
                "count": r.count,
                "avg_mastery_gain": r.avg_mastery_gain,
                "high_impact_pct": r.high_impact_pct,
            }
            for r in rows
        ]

    def source_comparison(self) -> list[dict]:
        """Compare intervention sources head-to-head, aggregated across types."""
        rows = self.db.query(CohortOutcome).filter(
            CohortOutcome.cohort_key == "all",
            CohortOutcome.concept_id.is_(None),
            CohortOutcome.intervention_source.isnot(None),
            CohortOutcome.count >= 2,
        ).all()

        # Aggregate by source
        by_source = defaultdict(list)
        for r in rows:
            by_source[r.intervention_source].append(r)

        results = []
        for src, group in by_source.items():
            total_count = sum(r.count for r in group)
            weighted_elg = sum(r.avg_elg * r.count for r in group) / total_count if total_count else 0
            avg_mg = sum(r.avg_mastery_gain * r.count for r in group) / total_count if total_count else 0
            results.append({
                "source": src,
                "avg_elg": round(weighted_elg, 4),
                "count": total_count,
                "avg_mastery_gain": round(avg_mg, 4),
                "intervention_types": [r.intervention_type for r in group],
            })

        return sorted(results, key=lambda x: x["avg_elg"], reverse=True)

    def intervention_comparison(self) -> list[dict]:
        """Compare all intervention types overall."""
        rows = self.db.query(CohortOutcome).filter(
            CohortOutcome.cohort_key == "all",
            CohortOutcome.concept_id.is_(None),
            CohortOutcome.intervention_source.is_(None),
            CohortOutcome.count >= 3,
        ).order_by(CohortOutcome.avg_elg.desc()).all()

        return [
            {"intervention_type": r.intervention_type, "avg_elg": r.avg_elg,
             "count": r.count, "avg_mastery_gain": r.avg_mastery_gain,
             "std_elg": r.std_elg, "high_impact_pct": r.high_impact_pct}
            for r in rows
        ]

    def concept_effectiveness_ranking(self, intervention_type: Optional[str] = None) -> list[dict]:
        """Which concepts respond best to which intervention."""
        q = self.db.query(CohortOutcome).filter(
            CohortOutcome.cohort_key == "all",
            CohortOutcome.concept_id.isnot(None),
            CohortOutcome.intervention_source.is_(None),
            CohortOutcome.count >= 2,
        )
        if intervention_type:
            q = q.filter(CohortOutcome.intervention_type == intervention_type)
        rows = q.order_by(CohortOutcome.avg_elg.desc()).all()

        results = []
        for r in rows:
            concept = self.db.query(Concept).filter(
                Concept.id == r.concept_id
            ).first() if r.concept_id else None
            results.append({
                "concept_id": str(r.concept_id),
                "concept_name": concept.name if concept else "Unknown",
                "intervention_type": r.intervention_type,
                "avg_elg": r.avg_elg,
                "count": r.count,
            })

        return results

    def mastery_predictors(self) -> dict:
        """Analyze which factors correlate with mastery gain."""
        analytics = self.db.query(InterventionAnalytic).join(
            LearningIntervention, InterventionAnalytic.intervention_id == LearningIntervention.id
        ).all()

        if not analytics:
            return {"error": "No data"}

        # Segment by beginner vs advanced
        beginner_gains = [a.mastery_gain for a in analytics if a.beginner_session]
        advanced_gains = [a.mastery_gain for a in analytics if a.advanced_session]

        # By intervention type
        iv = self.db.query(
            LearningIntervention.intervention_type,
            sa_func.avg(LearningIntervention.post_mastery - LearningIntervention.pre_mastery),
            sa_func.count(LearningIntervention.id),
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).group_by(LearningIntervention.intervention_type).all()

        return {
            "avg_mastery_gain_all": round(
                sum(a.mastery_gain for a in analytics) / len(analytics), 4
            ) if analytics else 0,
            "avg_mastery_gain_beginner": round(
                sum(beginner_gains) / len(beginner_gains), 4
            ) if beginner_gains else 0,
            "avg_mastery_gain_advanced": round(
                sum(advanced_gains) / len(advanced_gains), 4
            ) if advanced_gains else 0,
            "by_intervention_type": [
                {"type": t, "avg_mastery_gain": round(float(g), 4), "count": c}
                for t, g, c in iv
            ],
        }

    # ════════════════════════════════════════════════════════════
    # Insight Generation
    # ════════════════════════════════════════════════════════════

    def generate_insights(self) -> list[str]:
        """Generate natural-language findings from the data."""
        insights = []

        # Compare interventions
        iv_comparison = self.intervention_comparison()
        if iv_comparison:
            best = iv_comparison[0]
            worst = iv_comparison[-1]
            insights.append(
                f"Best intervention: {best['intervention_type']} "
                f"(ELG={best['avg_elg']:.3f}, n={best['count']}). "
                f"Worst: {worst['intervention_type']} "
                f"(ELG={worst['avg_elg']:.3f}, n={worst['count']})."
            )

        # Compare sources
        src_comp = self.source_comparison()
        if src_comp:
            best_src = src_comp[0]
            insights.append(
                f"Best source: {best_src['source']} "
                f"(ELG={best_src['avg_elg']:.3f}, n={best_src['count']})."
            )

        # Beginner analysis
        beginner = self.best_for_beginner()
        if beginner:
            best_beg = beginner[0]
            insights.append(
                f"For beginners: {best_beg['intervention_type']} "
                f"(ELG={best_beg['avg_elg']:.3f})."
            )

        # Negative interventions
        neg = [r for r in iv_comparison if r['avg_elg'] < 0.45]
        if neg:
            for n in neg:
                insights.append(
                    f"WARNING: {n['intervention_type']} shows low effectiveness "
                    f"(ELG={n['avg_elg']:.3f}). Consider reviewing this strategy."
                )

        return insights

    def strategy_rankings(self, rank_type: str = "overall",
                           dimension_key: str = "all") -> list[dict]:
        """Get cached strategy rankings."""
        rows = self.db.query(StrategyRanking).filter(
            StrategyRanking.rank_type == rank_type,
            StrategyRanking.dimension_key == dimension_key,
        ).order_by(StrategyRanking.rank).all()

        return [
            {
                "rank": r.rank,
                "intervention_type": r.intervention_type,
                "avg_elg": r.avg_elg,
                "count": r.count,
                "trend": r.trend,
            }
            for r in rows
        ]
