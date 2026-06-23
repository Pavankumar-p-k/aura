"""Phase 8.9 — Policy Learner

Bayesian Thompson Sampling engine for teaching strategy selection.

Instead of:
    if mastery < 0.3: use analogy

Uses:
    expected_ELG = sample_from_posterior(strategy)
    choose argmax(expected_ELG)

Flow:
  Outcome Analytics
        ↓
  Bayesian Update (alpha, beta per strategy)
        ↓
  Thompson Sampling
        ↓
  Recommended Strategy + Confidence
        ↓
  Exploration Controller (decides explore vs exploit)
        ↓
  Decision

The Beta-Binomial model:
  - Prior: Beta(1, 1) = uniform
  - Likelihood: each ELG is a Bernoulli trial (success if ELG >= 0.5)
  - Posterior: Beta(alpha + successes, beta + failures)
  - Thompson: draw sample from each strategy's posterior, pick argmax
"""
import uuid, math, random
import logging
from datetime import datetime, timezone
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import LearningPolicy, LearningIntervention

logger = logging.getLogger(__name__)

# Available teaching strategies
STRATEGIES = [
    "teaching_session",
    "lesson",
    "quiz",
    "diagram",
    "review",
    "study",
    "revision_plan",
]

# Thompson Sampling exploration schedule
# epsilon-greedy: with probability epsilon, explore uniformly
BASE_EXPLORATION_RATE = 0.15
MIN_EXPLORATION_RATE = 0.05
SAMPLES_PER_STRATEGY = 100  # Monte Carlo samples for Thompson


class PolicyLearner:
    """Bayesian policy learner using Thompson Sampling."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Bayesian Update
    # ════════════════════════════════════════════════════════════

    def update_from_outcomes(self, student_id: Optional[str] = None,
                              concept_id: Optional[str] = None) -> dict:
        """Update Beta posteriors from recent intervention outcomes."""
        q = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None)
        )
        if student_id:
            q = q.filter(LearningIntervention.student_id == uuid.UUID(student_id))
        if concept_id:
            q = q.filter(LearningIntervention.concept_id == uuid.UUID(concept_id))

        interventions = q.all()

        if not interventions:
            return {"updated": 0, "message": "No intervention data found"}

        # Group by (student, concept, strategy)
        groups = defaultdict(list)
        for iv in interventions:
            key = (str(iv.student_id), str(iv.concept_id), iv.intervention_type)
            groups[key].append(iv.success_score)

        updated = 0
        for (sid, cid, strategy), scores in groups.items():
            # Continuous reward: alpha accumulates ELG, beta accumulates (1-ELG)
            # This preserves magnitude information instead of binary success/failure
            # Prior: Beta(1, 1)
            alpha = 1.0 + sum(scores)
            beta_val = 1.0 + sum(1.0 - s for s in scores)

            avg_elg = sum(scores) / len(scores)

            # Upsert
            existing = self.db.query(LearningPolicy).filter(
                LearningPolicy.student_id == uuid.UUID(sid),
                LearningPolicy.concept_id == uuid.UUID(cid),
                LearningPolicy.strategy == strategy,
            ).first()

            if existing:
                existing.alpha = alpha
                existing.beta = beta_val
                existing.sample_count = len(scores)
                existing.avg_elg = round(avg_elg, 4)
                existing.total_elg = sum(scores)
                existing.last_updated = datetime.now(timezone.utc)
            else:
                policy = LearningPolicy(
                    id=uuid.uuid4(),
                    student_id=uuid.UUID(sid),
                    concept_id=uuid.UUID(cid),
                    strategy=strategy,
                    alpha=alpha,
                    beta=beta_val,
                    sample_count=len(scores),
                    avg_elg=round(avg_elg, 4),
                    total_elg=sum(scores),
                )
                self.db.add(policy)

            updated += 1

        self.db.commit()
        return {"updated": updated, "total_interventions": len(interventions)}

    # ════════════════════════════════════════════════════════════
    # Thompson Sampling
    # ════════════════════════════════════════════════════════════

    def recommend(self, student_id: str, concept_id: str,
                   force_explore: bool = False) -> dict:
        """Thompson Sampling: recommend the best strategy for this student+concept.

        Returns:
            strategy: the chosen strategy
            confidence: expected ELG from the chosen strategy
            alternatives: ranked list of other strategies
            exploration: whether this was an exploration decision
        """
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        # Get all policies for this (student, concept)
        policies = self.db.query(LearningPolicy).filter(
            LearningPolicy.student_id == sid,
            LearningPolicy.concept_id == cid,
        ).all()

        # If no data at this level, fall back to concept-level
        if not policies:
            policies = self.db.query(LearningPolicy).filter(
                LearningPolicy.concept_id == cid,
            ).all()

        # If still no data, fall back to global
        if not policies:
            policies = self.db.query(LearningPolicy).all()

        if not policies:
            return {
                "strategy": "teaching_session",
                "confidence": 0.0,
                "alternatives": [],
                "exploration": True,
                "policy_type": "bayesian",
                "message": "No policy data yet. Defaulting to teaching_session.",
                "evidence": "none",
            }

        # Exploration: with epsilon probability, pick uniformly at random
        epsilon = self._exploration_rate(policies)
        if force_explore or random.random() < epsilon:
            chosen = random.choice(policies)
            return {
                "strategy": chosen.strategy,
                "confidence": round(self._expected_value(chosen), 4),
                "alternatives": self._rank_alternatives(policies, chosen.strategy),
                "exploration": True,
                "policy_type": chosen.policy_type or "bayesian",
                "exploration_rate": round(epsilon, 3),
                "evidence": self._evidence_summary(policies),
            }

        # Thompson Sampling: Monte Carlo
        best_strategy = None
        best_sample = -float("inf")
        samples = {}

        for policy in policies:
            sample = self._beta_sample(policy.alpha, policy.beta)
            samples[policy.strategy] = round(sample, 4)

            if sample > best_sample:
                best_sample = sample
                best_strategy = policy

        if not best_strategy:
            return {"strategy": "teaching_session", "confidence": 0.0,
                    "alternatives": [], "exploration": True,
                    "policy_type": "bayesian"}

        return {
            "strategy": best_strategy.strategy,
            "confidence": round(self._expected_value(best_strategy), 4),
            "alternatives": self._rank_alternatives(policies, best_strategy.strategy),
            "exploration": False,
            "policy_type": best_strategy.policy_type or "bayesian",
            "exploration_rate": round(epsilon, 3),
            "thompson_samples": samples,
            "evidence": self._evidence_summary(policies),
        }

    def _beta_sample(self, alpha: float, beta_val: float) -> float:
        """Draw a sample from Beta(alpha, beta)."""
        return random.betavariate(alpha, beta_val)

    def _expected_value(self, policy: LearningPolicy) -> float:
        """Expected value from Beta distribution = alpha / (alpha + beta)."""
        return policy.alpha / (policy.alpha + policy.beta)

    def _exploration_rate(self, policies: list[LearningPolicy]) -> float:
        """Decay exploration rate based on total samples collected."""
        total_samples = sum(p.sample_count for p in policies)
        if total_samples < 10:
            return 0.3  # High exploration when data is sparse
        rate = BASE_EXPLORATION_RATE * (1.0 / math.sqrt(total_samples / 10))
        return max(MIN_EXPLORATION_RATE, min(rate, 0.5))

    def _rank_alternatives(self, policies: list[LearningPolicy],
                            exclude_strategy: str) -> list[dict]:
        """Rank all strategies except the chosen one by expected value."""
        alternatives = [
            {
                "strategy": p.strategy,
                "expected_elg": round(self._expected_value(p), 4),
                "samples": p.sample_count,
                "uncertainty": round(self._uncertainty(p), 4),
            }
            for p in policies if p.strategy != exclude_strategy
        ]
        return sorted(alternatives, key=lambda x: x["expected_elg"], reverse=True)

    def _uncertainty(self, policy: LearningPolicy) -> float:
        """Posterior standard deviation of Beta distribution."""
        a, b = policy.alpha, policy.beta
        return math.sqrt(a * b / ((a + b) ** 2 * (a + b + 1)))

    def _evidence_summary(self, policies: list[LearningPolicy]) -> str:
        """Brief text summary of the evidence base."""
        total = sum(p.sample_count for p in policies)
        strategies = len(policies)
        return f"{total} outcomes across {strategies} strategies"

    # ════════════════════════════════════════════════════════════
    # Confidence & Uncertainty
    # ════════════════════════════════════════════════════════════

    def get_confidence(self, student_id: str, concept_id: str,
                        strategy: str) -> dict:
        """Return confidence bounds for a specific strategy."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        policy = self.db.query(LearningPolicy).filter(
            LearningPolicy.student_id == sid,
            LearningPolicy.concept_id == cid,
            LearningPolicy.strategy == strategy,
        ).first()

        if not policy:
            return {"strategy": strategy, "exists": False}

        a, b = policy.alpha, policy.beta
        mean = a / (a + b)
        std = self._uncertainty(policy)
        # 95% credible interval (approximate)
        lower = max(0, mean - 1.96 * std)
        upper = min(1, mean + 1.96 * std)

        return {
            "strategy": strategy,
            "exists": True,
            "expected_elg": round(mean, 4),
            "std": round(std, 4),
            "ci_95_lower": round(lower, 4),
            "ci_95_upper": round(upper, 4),
            "samples": policy.sample_count,
            "alpha": policy.alpha,
            "beta": policy.beta,
        }

    # ════════════════════════════════════════════════════════════
    # Policy State
    # ════════════════════════════════════════════════════════════

    def get_policy_state(self, student_id: str, concept_id: str) -> dict:
        """Full policy state for a student+concept."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        policies = self.db.query(LearningPolicy).filter(
            LearningPolicy.student_id == sid,
            LearningPolicy.concept_id == cid,
        ).all()

        if not policies:
            return {"student_id": student_id, "concept_id": concept_id,
                    "policies": [], "message": "No policy data"}

        total_samples = sum(p.sample_count for p in policies)
        best = max(policies, key=lambda p: self._expected_value(p))

        return {
            "student_id": student_id,
            "concept_id": concept_id,
            "total_samples": total_samples,
            "best_strategy": best.strategy,
            "best_expected_elg": round(self._expected_value(best), 4),
            "exploration_rate": round(self._exploration_rate(policies), 3),
            "policies": [
                {
                    "strategy": p.strategy,
                    "expected_elg": round(self._expected_value(p), 4),
                    "uncertainty": round(self._uncertainty(p), 4),
                    "samples": p.sample_count,
                    "alpha": p.alpha,
                    "beta": p.beta,
                }
                for p in sorted(policies,
                                key=lambda x: self._expected_value(x),
                                reverse=True)
            ],
        }

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def dashboard(self) -> dict:
        """System-wide policy learner status."""
        total_policies = self.db.query(LearningPolicy).count()
        total_students = self.db.query(
            LearningPolicy.student_id.distinct()
        ).count()
        total_concepts = self.db.query(
            LearningPolicy.concept_id.distinct()
        ).count()
        total_samples = self.db.query(
            LearningPolicy.sample_count
        ).all()
        total = sum(s[0] for s in total_samples)

        # Most common recommended strategy globally
        policies = self.db.query(LearningPolicy).all()
        by_strategy = defaultdict(list)
        by_strategy_samples = defaultdict(int)
        for p in policies:
            by_strategy[p.strategy].append(self._expected_value(p))
            by_strategy_samples[p.strategy] += p.sample_count

        strategy_ranking = sorted(
            [
                {
                    "strategy": s,
                    "avg_expected_elg": round(sum(v) / len(v), 4),
                    "total_samples": by_strategy_samples[s],
                    "distinct_students": len(v),
                }
                for s, v in by_strategy.items()
            ],
            key=lambda x: x["avg_expected_elg"],
            reverse=True,
        )

        return {
            "total_policies": total_policies,
            "total_students": total_students,
            "total_concepts": total_concepts,
            "total_samples": total,
            "strategy_ranking": strategy_ranking,
            "default_strategy": strategy_ranking[0]["strategy"] if strategy_ranking else "teaching_session",
        }
