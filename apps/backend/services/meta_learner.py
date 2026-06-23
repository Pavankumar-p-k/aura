"""Phase 8.95 — Meta-Learning Layer

Compares different policy approaches to determine which learns fastest.

Policies compared:
  - rule:         Hardcoded if/then rules (original TeachingPolicy)
  - bayesian:     Thompson Sampling with Beta posteriors (Phase 8.9)
  - experiment:   A/B test assignment (Phase 8.8)
  - random:       Uniform random selection (baseline)

Uses the same OutcomeAnalytics infrastructure to evaluate policy types.
"""
import uuid, logging
from datetime import datetime, timezone
from collections import defaultdict

from database import SessionLocal
from models import LearningPolicy, LearningIntervention

logger = logging.getLogger(__name__)

POLICY_TYPES = ["rule", "bayesian", "experiment", "random"]


class MetaLearner:
    """Compares policy types to determine which is learning fastest."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Policy Type Assignment
    # ════════════════════════════════════════════════════════════

    def tag_policy(self, policy_id: str, policy_type: str) -> dict:
        """Tag a policy with its type for later comparison."""
        pid = uuid.UUID(policy_id)
        policy = self.db.query(LearningPolicy).filter(
            LearningPolicy.id == pid
        ).first()
        if not policy:
            return {"error": "Policy not found"}
        if policy_type not in POLICY_TYPES:
            return {"error": f"Invalid policy type. Valid: {POLICY_TYPES}"}

        policy.policy_type = policy_type
        self.db.commit()
        return {"ok": True, "policy_id": policy_id, "policy_type": policy_type}

    # ════════════════════════════════════════════════════════════
    # Comparison
    # ════════════════════════════════════════════════════════════

    def compare_policy_types(self) -> dict:
        """Compare all policy types on effectiveness and learning speed.

        Metrics:
          - avg_elg: average outcome quality
          - total_samples: total interventions using this policy
          - learning_rate: ELG improvement over time (first half vs second half)
          - convergence_samples: samples needed to reach stable ELG
          - uncertainty: avg posterior uncertainty
        """
        policies = self.db.query(LearningPolicy).all()

        by_type = defaultdict(list)
        for p in policies:
            pt = p.policy_type or "bayesian"
            by_type[pt].append(p)

        results = []
        for pt in POLICY_TYPES:
            group = by_type.get(pt, [])
            if not group:
                results.append({
                    "policy_type": pt,
                    "active": False,
                    "avg_elg": 0,
                    "total_samples": 0,
                    "learning_rate": 0,
                    "convergence_samples": 0,
                    "avg_uncertainty": 0,
                })
                continue

            total_samples = sum(p.sample_count for p in group)
            elgs = [
                p.avg_elg for p in group
                if p.avg_elg is not None
            ]

            avg_elg = sum(elgs) / len(elgs) if elgs else 0
            avg_uncertainty = sum(
                self._uncertainty(p) for p in group
            ) / len(group)

            # Learning rate: improvement over time
            # Compare policies created earlier vs later
            sorted_policies = sorted(
                group, key=lambda p: p.last_updated or datetime.min
            )
            midpoint = len(sorted_policies) // 2
            first_half = [
                p.avg_elg for p in sorted_policies[:midpoint]
                if p.avg_elg is not None
            ]
            second_half = [
                p.avg_elg for p in sorted_policies[midpoint:]
                if p.avg_elg is not None
            ]

            if first_half and second_half:
                first_mean = sum(first_half) / len(first_half)
                second_mean = sum(second_half) / len(second_half)
                learning_rate = second_mean - first_mean
            else:
                learning_rate = 0

            results.append({
                "policy_type": pt,
                "active": True,
                "policy_count": len(group),
                "total_samples": total_samples,
                "avg_elg": round(avg_elg, 4),
                "avg_uncertainty": round(avg_uncertainty, 4),
                "learning_rate": round(learning_rate, 4),
                "trend": "improving" if learning_rate > 0.02 else
                         "declining" if learning_rate < -0.02 else "stable",
            })

        return {
            "comparison": sorted(results, key=lambda x: x["avg_elg"], reverse=True),
            "best_policy": max(
                [r for r in results if r.get("active")],
                key=lambda x: x["avg_elg"],
                default=None,
            ),
            "fastest_learning": max(
                [r for r in results if r.get("active")],
                key=lambda x: x["learning_rate"],
                default=None,
            ),
        }

    def _uncertainty(self, policy: LearningPolicy) -> float:
        a, b = policy.alpha, policy.beta
        if a + b <= 2:
            return 1.0
        return (a * b) / ((a + b) ** 2 * (a + b + 1)) ** 0.5

    # ════════════════════════════════════════════════════════════
    # Per-Student Policy Analysis
    # ════════════════════════════════════════════════════════════

    def student_policy_analysis(self, student_id: str) -> dict:
        """Analyze which policy type works best for a specific student."""
        sid = uuid.UUID(student_id)
        policies = self.db.query(LearningPolicy).filter(
            LearningPolicy.student_id == sid,
        ).all()

        if not policies:
            return {"student_id": student_id, "policies": [], "message": "No data"}

        by_type = defaultdict(list)
        for p in policies:
            pt = p.policy_type or "bayesian"
            by_type[pt].append(p)

        results = []
        for pt, group in by_type.items():
            elgs = [p.avg_elg for p in group if p.avg_elg is not None]
            results.append({
                "policy_type": pt,
                "strategies": len(group),
                "total_samples": sum(p.sample_count for p in group),
                "avg_elg": round(sum(elgs) / len(elgs), 4) if elgs else 0,
            })

        return {
            "student_id": student_id,
            "policies": sorted(results, key=lambda x: x["avg_elg"], reverse=True),
        }

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def dashboard(self) -> dict:
        """System-wide meta-learning status."""
        total_policies = self.db.query(LearningPolicy).count()
        comparison = self.compare_policy_types()

        # Count by policy type
        type_dist = defaultdict(int)
        for p in self.db.query(LearningPolicy).all():
            pt = p.policy_type or "bayesian"
            type_dist[pt] += 1

        # Total interventions tracked by each policy type
        sample_dist = defaultdict(int)
        for p in self.db.query(LearningPolicy).all():
            pt = p.policy_type or "bayesian"
            sample_dist[pt] += p.sample_count

        return {
            "total_policies": total_policies,
            "policy_type_distribution": dict(type_dist),
            "sample_distribution": dict(sample_dist),
            "comparison": comparison,
        }
