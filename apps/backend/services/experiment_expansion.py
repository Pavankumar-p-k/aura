"""Phase 8.96B — Experiment Expansion

Three parallel tracks for improving evidence quality:

Track A: ELG Calibration Diagnostics (in effectiveness_engine.py)
Track B: Forced Exploration Engine (below)
Track C: Balanced Experiment Campaigns (below)
"""
import uuid
import math
import statistics
import logging
from datetime import datetime, timezone
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningIntervention, LearningPolicy, LearningExperiment,
    ExperimentAssignment,
)
from services.policy_learner import PolicyLearner

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────
# Track B — Forced Exploration Engine
# ──────────────────────────────────────────────────────────

STRATEGIES = [
    "teaching_session", "lesson", "quiz", "diagram",
    "review", "study", "revision_plan",
]

MIN_SAMPLES_PER_STRATEGY = 20
FORCED_EXPLORE_WEIGHT = 0.8  # epsilon override when under-sampled


class ForcedExploration:
    """Overrides Thompson Sampling to force-sample under-represented strategies.

    If any strategy has fewer than MIN_SAMPLES_PER_STRATEGY global samples,
    the exploration rate is boosted to FORCED_EXPLORE_WEIGHT for that strategy.

    This sacrifices short-term ELG optimization for long-term evidence balance.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_sample_counts(self) -> dict:
        """Return current sample counts per strategy across all students/concepts."""
        rows = self.db.query(
            LearningIntervention.intervention_type,
            LearningIntervention.success_score,
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).all()
        counts = defaultdict(int)
        for itype, _ in rows:
            counts[itype] += 1
        return {s: counts.get(s, 0) for s in STRATEGIES}

    def get_under_sampled(self) -> list[str]:
        """Return list of strategies below the minimum sample threshold."""
        counts = self.get_sample_counts()
        return [s for s in STRATEGIES if counts.get(s, 0) < MIN_SAMPLES_PER_STRATEGY]

    def get_exploration_override(self) -> dict:
        """Compute forced exploration parameters.

        Returns:
            under_sampled: list of strategies needing samples
            forced_exploration: whether forced exploration is active
            override_epsilon: the exploration rate to use (0.8 if forced)
            normal_epsilon: what the normal Thompson epsilon would be
        """
        under_sampled = self.get_under_sampled()
        total = sum(self.get_sample_counts().values())

        # Normal epsilon as PolicyLearner would compute it
        if total < 10:
            normal_epsilon = 0.3
        else:
            normal_epsilon = max(0.05, min(0.15 * (1.0 / math.sqrt(total / 10)), 0.5))

        forced = len(under_sampled) > 0
        return {
            "under_sampled": under_sampled,
            "under_sampled_count": len(under_sampled),
            "forced_exploration": forced,
            "override_epsilon": FORCED_EXPLORE_WEIGHT if forced else normal_epsilon,
            "normal_epsilon": round(normal_epsilon, 3),
            "total_interventions": total,
            "min_threshold": MIN_SAMPLES_PER_STRATEGY,
            "sample_counts": self.get_sample_counts(),
            "effective_sample_sizes": self.get_effective_sample_sizes(),
        }

    def recommend_with_forced_explore(self, student_id: str, concept_id: str) -> dict:
        """Thompson Sampling with forced exploration override.

        If any strategy is under-sampled, exploration rate jumps to 0.8
        and the explore step preferentially picks from under-sampled strategies.
        """
        under_sampled = self.get_under_sampled()
        base = PolicyLearner()

        if not under_sampled:
            # No forced exploration needed — use normal Thompson
            result = base.recommend(student_id, concept_id)
            result["forced_exploration"] = False
            return result

        # Get the normal recommendation
        result = base.recommend(student_id, concept_id, force_explore=True)

        # Override: if exploring, bias toward under-sampled strategies
        if result.get("exploration"):
            result["strategy"] = self._pick_under_sampled(under_sampled, student_id, concept_id)
            result["forced_exploration"] = True
            result["forced_strategy"] = True
            result["exploration_rate"] = FORCED_EXPLORE_WEIGHT
            result["message"] = f"Forced exploration: {result['strategy']} needs {MIN_SAMPLES_PER_STRATEGY} samples"

        result["under_sampled"] = under_sampled
        return result

    def _pick_under_sampled(self, under_sampled: list, student_id: str, concept_id: str) -> str:
        """Pick from under-sampled strategies, preferring those with fewest samples."""
        counts = self.get_sample_counts()
        under_with_counts = [(s, counts.get(s, 0)) for s in under_sampled]
        under_with_counts.sort(key=lambda x: x[1])
        # Weighted: fewer samples = higher probability
        # But also respect what's appropriate for this student+concept
        return under_with_counts[0][0] if under_with_counts else "teaching_session"

    def close_all(self):
        self.close()

    def get_effective_sample_sizes(self) -> dict:
        """Compute Kish effective sample size per strategy.

        ESS = n / (1 + cv^2) where cv = std/mean of ELG for that strategy.
        High-variance strategies get downweighted — penalizes noisy estimates.
        Equal to n when all ELGs are identical. Approaches 1 as noise grows.
        """
        from database import SessionLocal as db_session
        from models import LearningIntervention

        db = db_session()
        try:
            rows = db.query(
                LearningIntervention.intervention_type,
                LearningIntervention.success_score,
            ).filter(
                LearningIntervention.success_score.isnot(None),
            ).all()

            by_type = defaultdict(list)
            for itype, score in rows:
                by_type[itype].append(score)

            ess = {}
            for s in STRATEGIES:
                scores = by_type.get(s, [])
                n = len(scores)
                if n < 2:
                    ess[s] = {"samples": n, "ess": round(float(n), 2), "cv": 0}
                    continue
                mean = sum(scores) / n
                std = statistics.stdev(scores) if n > 1 else 0
                cv = (std / mean) if mean > 0 else 0
                ess_val = n / (1 + cv * cv)
                ess[s] = {
                    "samples": n,
                    "ess": round(ess_val, 2),
                    "cv": round(cv, 4),
                }
            return ess
        finally:
            db.close()


# ──────────────────────────────────────────────────────────
# Track C — Balanced Experiment Campaigns
# ──────────────────────────────────────────────────────────

CAMPAIGN_DEFINITIONS = [
    {
        "id": "campaign_lesson_vs_teaching",
        "name": "Lesson vs Teaching Session",
        "description": "Direct comparison of structured lesson vs interactive teaching session",
        "control_arm": "lesson",
        "treatment_arm": "teaching_session",
        "target_per_arm": 50,
    },
    {
        "id": "campaign_diagram_effect",
        "name": "Lesson vs Lesson + Diagram",
        "description": "Tests whether adding a diagram to a lesson improves outcomes",
        "control_arm": "lesson",
        "treatment_arm": "diagram",
        "target_per_arm": 50,
    },
    {
        "id": "campaign_quiz_timing",
        "name": "Quiz Before vs After Lesson",
        "description": "Tests priming effect of quiz before lesson vs reinforcement after",
        "control_arm": "quiz",
        "treatment_arm": "quiz",
        "target_per_arm": 50,
    },
    {
        "id": "campaign_review_vs_study",
        "name": "Review vs Study",
        "description": "Comparison for spaced repetition optimization",
        "control_arm": "review",
        "treatment_arm": "study",
        "target_per_arm": 50,
    },
]


class ExperimentCampaigns:
    """Manages structured experiment campaigns for balanced data collection."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_campaigns(self) -> list[dict]:
        """Return all campaign definitions with current progress."""
        counts = self._get_type_counts()
        results = []
        for c in CAMPAIGN_DEFINITIONS:
            control_n = counts.get(c["control_arm"], 0)
            treatment_n = counts.get(c["treatment_arm"], 0)
            completed = control_n >= c["target_per_arm"] and treatment_n >= c["target_per_arm"]
            results.append({
                "id": c["id"],
                "name": c["name"],
                "description": c["description"],
                "control_arm": c["control_arm"],
                "treatment_arm": c["treatment_arm"],
                "target_per_arm": c["target_per_arm"],
                "control_count": control_n,
                "treatment_count": treatment_n,
                "control_progress_pct": round(min(100, control_n / c["target_per_arm"] * 100), 1),
                "treatment_progress_pct": round(min(100, treatment_n / c["target_per_arm"] * 100), 1),
                "completed": completed,
            })
        return results

    def create_experiments_for_campaigns(self) -> list[dict]:
        """Auto-create LearningExperiment rows for each campaign that needs data.

        Creates experiments in 'draft' status and immediately starts them
        so they are visible to the experiment traffic router.
        """
        from services.experiment_platform import ExperimentPlatform

        created = []
        platform = ExperimentPlatform()
        try:
            for c in CAMPAIGN_DEFINITIONS:
                existing = self.db.query(LearningExperiment).filter(
                    LearningExperiment.name == c["name"],
                ).first()
                if existing:
                    continue
                experiment = LearningExperiment(
                    id=uuid.uuid4(),
                    name=c["name"],
                    description=c["description"],
                    control_arm=c["control_arm"],
                    treatment_arm=c["treatment_arm"],
                    status="draft",
                    min_samples=c["target_per_arm"],
                    confidence_threshold=0.05,
                    created_at=datetime.now(timezone.utc),
                )
                self.db.add(experiment)
                self.db.commit()

                # Auto-start so the traffic router picks it up
                platform.start_experiment(str(experiment.id))
                created.append(c["id"])
        finally:
            platform.close()
        return created

    def get_campaign_progress(self) -> dict:
        """Overall progress across all campaigns."""
        campaigns = self.get_campaigns()
        completed = sum(1 for c in campaigns if c["completed"])
        total_control = sum(c["control_count"] for c in campaigns)
        total_treatment = sum(c["treatment_count"] for c in campaigns)
        total_target = sum(c["target_per_arm"] * 2 for c in campaigns)
        total_collected = total_control + total_treatment

        # Strategy-level balance summary
        counts = self._get_type_counts()
        under_20 = {s: n for s, n in counts.items() if n < MIN_SAMPLES_PER_STRATEGY}

        return {
            "campaigns": campaigns,
            "completed_campaigns": completed,
            "total_campaigns": len(campaigns),
            "total_interventions_collected": total_collected,
            "total_target": total_target,
            "overall_progress_pct": round(min(100, total_collected / total_target * 100), 1) if total_target else 0,
            "strategies_below_threshold": under_20,
            "strategies_below_count": len(under_20),
        }

    def next_campaign_action(self) -> dict:
        """Determine what experiment assignment to make next."""
        campaigns = self.get_campaigns()
        counts = self._get_type_counts()

        # Find the campaign furthest from completion
        most_needed = None
        most_needed_gap = 0

        for c in campaigns:
            if c["completed"]:
                continue
            gap = (c["target_per_arm"] - c["control_count"]) + (c["target_per_arm"] - c["treatment_count"])
            if gap > most_needed_gap:
                most_needed_gap = gap
                most_needed = c

        if not most_needed:
            return {"action": "all_campaigns_complete", "message": "All campaigns have sufficient data"}

        # Pick the arm with fewer samples
        if most_needed["control_count"] <= most_needed["treatment_count"]:
            pick = most_needed["control_arm"]
            arm = "control"
        else:
            pick = most_needed["treatment_arm"]
            arm = "treatment"

        return {
            "action": "assign",
            "campaign_id": most_needed["id"],
            "campaign_name": most_needed["name"],
            "strategy": pick,
            "arm": arm,
            "control_count": most_needed["control_count"],
            "treatment_count": most_needed["treatment_count"],
            "target_per_arm": most_needed["target_per_arm"],
        }

    def _get_type_counts(self) -> dict:
        rows = self.db.query(
            LearningIntervention.intervention_type,
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).all()
        counts = defaultdict(int)
        for (itype,) in rows:
            counts[itype] += 1
        return dict(counts)
