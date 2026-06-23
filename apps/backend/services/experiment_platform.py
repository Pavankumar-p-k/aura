"""Phase 8.8 — Learning Experiment Platform

Enables A/B testing of teaching strategies.

Flow:
  1. Create Experiment (define control vs treatment)
  2. Assign students randomly to arms
  3. Deliver treatment via existing intervention system
  4. Measure outcome (ELG, mastery gain, retention)
  5. Analyze statistical significance
  6. Declare winner or continue collecting

Experiments designed for this system:
  - Teaching style: Analogy-first vs Technical-first
  - Diagram usage: Lesson+Diagram vs Lesson Only
  - Quiz timing: Quiz Before vs Quiz After
  - Session format: Socratic vs Lecture
  - Content density: Short vs Long
"""
import uuid, math, random, logging
from datetime import datetime, timezone
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningExperiment, ExperimentAssignment, ExperimentResult,
    LearningIntervention,
)

logger = logging.getLogger(__name__)


class ExperimentPlatform:
    """A/B testing platform for teaching strategies."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Experiment Lifecycle
    # ════════════════════════════════════════════════════════════

    def create_experiment(
        self,
        name: str,
        control_arm: str,
        treatment_arm: str,
        description: str = "",
        hypothesis: str = "",
        min_samples: int = 30,
        confidence_threshold: float = 0.05,
        concept_filter: Optional[str] = None,
        cohort_filter: Optional[str] = None,
    ) -> dict:
        """Create a new experiment."""
        exp = LearningExperiment(
            id=uuid.uuid4(),
            name=name,
            description=description,
            hypothesis=hypothesis,
            control_arm=control_arm,
            treatment_arm=treatment_arm,
            status="draft",
            min_samples=min_samples,
            confidence_threshold=confidence_threshold,
            concept_filter=concept_filter,
            cohort_filter=cohort_filter,
        )
        self.db.add(exp)
        self.db.commit()

        return {
            "id": str(exp.id),
            "name": exp.name,
            "status": exp.status,
            "control_arm": exp.control_arm,
            "treatment_arm": exp.treatment_arm,
        }

    def start_experiment(self, experiment_id: str) -> dict:
        """Activate an experiment for assignments."""
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == uuid.UUID(experiment_id)
        ).first()
        if not exp:
            return {"error": "Experiment not found"}
        if exp.status != "draft":
            return {"error": f"Cannot start experiment in status '{exp.status}'"}

        exp.status = "running"
        self.db.commit()
        return {"ok": True, "id": experiment_id, "status": "running"}

    def stop_experiment(self, experiment_id: str) -> dict:
        """Stop an experiment early."""
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == uuid.UUID(experiment_id)
        ).first()
        if not exp:
            return {"error": "Experiment not found"}

        exp.status = "stopped"
        self.db.commit()
        return {"ok": True, "id": experiment_id, "status": "stopped"}

    def complete_experiment(self, experiment_id: str) -> dict:
        """Complete an experiment and compute final analysis."""
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == uuid.UUID(experiment_id)
        ).first()
        if not exp:
            return {"error": "Experiment not found"}

        # Compute final results
        analysis = self.analyze(experiment_id)

        exp.status = "completed"
        exp.completed_at = datetime.now(timezone.utc)
        self.db.commit()

        return {"ok": True, "id": experiment_id, "status": "completed", "analysis": analysis}

    # ════════════════════════════════════════════════════════════
    # Assignment
    # ════════════════════════════════════════════════════════════

    def assign(self, experiment_id: str, student_id: str,
               concept_id: str,
               intervention_type: Optional[str] = None) -> dict:
        """Assign a student+concept to an experiment arm."""
        eid = uuid.UUID(experiment_id)
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == eid
        ).first()
        if not exp:
            return {"error": "Experiment not found"}
        if exp.status != "running":
            return {"error": f"Experiment is '{exp.status}', not accepting assignments"}

        # Check filters
        if exp.concept_filter and concept_id != exp.concept_filter:
            return {"error": "Concept does not match experiment filter"}

        # Check if already assigned
        existing = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.student_id == sid,
            ExperimentAssignment.concept_id == cid,
        ).first()
        if existing:
            return {
                "ok": True,
                "assignment_id": str(existing.id),
                "arm": existing.arm,
                "message": "Already assigned",
            }

        # Random assignment (balanced)
        control_count = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "control",
        ).count()
        treatment_count = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "treatment",
        ).count()

        # Balance: assign to the arm with fewer assignments
        if control_count <= treatment_count:
            arm = "control"
        else:
            arm = "treatment"

        assignment = ExperimentAssignment(
            id=uuid.uuid4(),
            experiment_id=eid,
            student_id=sid,
            concept_id=cid,
            arm=arm,
            intervention_type=intervention_type,
        )
        self.db.add(assignment)
        self.db.commit()

        return {
            "ok": True,
            "assignment_id": str(assignment.id),
            "arm": arm,
            "experiment": exp.name,
        }

    def record_outcome(self, assignment_id: str, intervention_id: str) -> dict:
        """Link an intervention to an assignment after it completes.

        Idempotent guard: prevents double-linking on both the assignment
        and the intervention side to avoid inflating experiment counts.
        """
        aid = uuid.UUID(assignment_id)
        iid = uuid.UUID(intervention_id)

        assignment = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.id == aid
        ).first()
        if not assignment:
            return {"error": "Assignment not found"}
        if assignment.intervention_id is not None:
            return {"error": "Assignment already has an outcome recorded",
                    "existing_intervention_id": str(assignment.intervention_id)}

        intervention = self.db.query(LearningIntervention).filter(
            LearningIntervention.id == iid
        ).first()
        if not intervention:
            return {"error": "Intervention not found"}

        # Ensure this intervention isn't already linked to a different assignment
        existing_link = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.intervention_id == iid,
            ExperimentAssignment.id != aid,
        ).first()
        if existing_link:
            return {"error": "Intervention already linked to a different assignment",
                    "existing_assignment_id": str(existing_link.id)}

        assignment.intervention_id = iid
        self.db.commit()

        return {"ok": True, "assignment_id": assignment_id, "intervention_id": intervention_id}

    # ════════════════════════════════════════════════════════════
    # Analysis
    # ════════════════════════════════════════════════════════════

    def analyze(self, experiment_id: str) -> dict:
        """Analyze experiment results: compare arms, compute significance."""
        eid = uuid.UUID(experiment_id)
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == eid
        ).first()
        if not exp:
            return {"error": "Experiment not found"}

        # Get all assignments with outcomes
        assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.intervention_id.isnot(None),
        ).all()

        if not assignments:
            return {
                "experiment": exp.name,
                "status": exp.status,
                "total_assignments": self.db.query(ExperimentAssignment).filter(
                    ExperimentAssignment.experiment_id == eid
                ).count(),
                "completed_assignments": 0,
                "message": "No completed assignments yet",
            }

        # Collect outcomes per arm
        control_outcomes = []
        treatment_outcomes = []
        for a in assignments:
            iv = self.db.query(LearningIntervention).filter(
                LearningIntervention.id == a.intervention_id
            ).first()
            if iv and iv.success_score is not None:
                outcome = {
                    "elg": iv.success_score,
                    "mastery_gain": (iv.post_mastery or iv.pre_mastery) - iv.pre_mastery,
                }
                if a.arm == "control":
                    control_outcomes.append(outcome)
                else:
                    treatment_outcomes.append(outcome)

        # Store/fetch per-arm results
        self._store_result(eid, "control", control_outcomes)
        self._store_result(eid, "treatment", treatment_outcomes)

        # Only compute significance if minimum reached
        total = len(control_outcomes) + len(treatment_outcomes)
        can_analyze = total >= exp.min_samples and len(control_outcomes) >= 5 and len(treatment_outcomes) >= 5

        analysis = {
            "experiment": exp.name,
            "status": exp.status,
            "total_assignments": len(assignments),
            "completed_with_outcomes": total,
            "control": {
                "n": len(control_outcomes),
                "avg_elg": round(
                    sum(o["elg"] for o in control_outcomes) / len(control_outcomes), 4
                ) if control_outcomes else 0,
                "avg_mastery_gain": round(
                    sum(o["mastery_gain"] for o in control_outcomes) / len(control_outcomes), 4
                ) if control_outcomes else 0,
            },
            "treatment": {
                "n": len(treatment_outcomes),
                "avg_elg": round(
                    sum(o["elg"] for o in treatment_outcomes) / len(treatment_outcomes), 4
                ) if treatment_outcomes else 0,
                "avg_mastery_gain": round(
                    sum(o["mastery_gain"] for o in treatment_outcomes) / len(treatment_outcomes), 4
                ) if treatment_outcomes else 0,
            },
        }

        if can_analyze:
            p_value = self._mann_whitney_u(
                [o["elg"] for o in control_outcomes],
                [o["elg"] for o in treatment_outcomes],
            )
            effect = self._cohens_d(
                [o["elg"] for o in control_outcomes],
                [o["elg"] for o in treatment_outcomes],
            )
            sig = p_value < exp.confidence_threshold

            ctrl_mean = sum(o["elg"] for o in control_outcomes) / len(control_outcomes)
            trt_mean = sum(o["elg"] for o in treatment_outcomes) / len(treatment_outcomes)

            winner = exp.treatment_arm if trt_mean > ctrl_mean else exp.control_arm
            if not sig:
                winner = "inconclusive"

            analysis["statistical_test"] = {
                "test": "Mann-Whitney U",
                "p_value": round(p_value, 6),
                "effect_size_cohens_d": round(effect, 4),
                "statistically_significant": sig,
                "winner": winner,
                "confidence_level": 1.0 - exp.confidence_threshold,
            }

            # Update result records with significance
            self._update_significance(eid, sig, p_value, effect)

        return analysis

    def _store_result(self, experiment_id, arm, outcomes):
        """Store or update aggregated result for an arm."""
        existing = self.db.query(ExperimentResult).filter(
            ExperimentResult.experiment_id == experiment_id,
            ExperimentResult.arm == arm,
        ).first()

        if not outcomes:
            return

        elgs = [o["elg"] for o in outcomes]
        mgs = [o["mastery_gain"] for o in outcomes]

        if existing:
            existing.sample_size = len(outcomes)
            existing.avg_elg = round(sum(elgs) / len(elgs), 4)
            existing.avg_mastery_gain = round(sum(mgs) / len(mgs), 4)
            existing.computed_at = datetime.now(timezone.utc)
        else:
            result = ExperimentResult(
                id=uuid.uuid4(),
                experiment_id=experiment_id,
                arm=arm,
                sample_size=len(outcomes),
                avg_elg=round(sum(elgs) / len(elgs), 4),
                avg_mastery_gain=round(sum(mgs) / len(mgs), 4),
                completion_rate=round(len(outcomes) / max(len(outcomes), 1), 4),
            )
            self.db.add(result)

        self.db.commit()

    def _update_significance(self, experiment_id, significant, p_value, effect_size):
        """Update significance flags on result records."""
        self.db.query(ExperimentResult).filter(
            ExperimentResult.experiment_id == experiment_id,
        ).update({
            "statistically_significant": significant,
            "p_value": round(p_value, 6),
            "effect_size": round(effect_size, 4),
        })
        self.db.commit()

    # ════════════════════════════════════════════════════════════
    # Statistical Tests
    # ════════════════════════════════════════════════════════════

    def _mann_whitney_u(self, group1: list[float], group2: list[float]) -> float:
        """Approximate Mann-Whitney U p-value using normal approximation.

        Used for comparing ELG distributions between arms.
        """
        n1, n2 = len(group1), len(group2)

        # Combine and rank
        combined = [(val, 0, i) for i, val in enumerate(group1)] + \
                   [(val, 1, i) for i, val in enumerate(group2)]
        combined.sort(key=lambda x: x[0])

        # Assign ranks (with tie correction)
        ranks = [0] * len(group1) + [0] * len(group2)
        i = 0
        while i < len(combined):
            j = i
            while j < len(combined) and combined[j][0] == combined[i][0]:
                j += 1
            avg_rank = (i + j + 1) / 2.0
            for k in range(i, j):
                group_idx, orig_idx = combined[k][1], combined[k][2]
                if group_idx == 0:
                    ranks[orig_idx] = avg_rank
                else:
                    ranks[len(group1) + orig_idx] = avg_rank
            i = j

        # U statistic
        r1 = sum(ranks[:n1])
        u1 = r1 - n1 * (n1 + 1) / 2.0
        u2 = n1 * n2 - u1
        u = min(u1, u2)

        # Normal approximation
        mu = n1 * n2 / 2.0
        # Tie correction
        tie_counts = defaultdict(int)
        for val, _, _ in combined:
            tie_counts[val] += 1
        N = n1 + n2
        tie_adjustment = sum(t**3 - t for t in tie_counts.values() if t > 1) / (
            N * (N - 1)
        )
        sigma = math.sqrt(n1 * n2 / 12.0 * ((N + 1) - tie_adjustment))

        if sigma == 0:
            return 1.0

        z = (u - mu) / sigma
        # Two-tailed p-value using approximation
        p = 2 * (1 - self._norm_cdf(abs(z)))
        return min(max(p, 0.0), 1.0)

    def _norm_cdf(self, z: float) -> float:
        """Standard normal CDF approximation (Abramowitz and Stegun)."""
        if z < -6:
            return 0.0
        if z > 6:
            return 1.0
        b1, b2, b3, b4, b5 = 0.31938153, -0.356563782, 1.781477937, -1.821255978, 1.330274429
        t = 1.0 / (1.0 + 0.2316419 * abs(z))
        cdf = 1.0 - 0.3989423 * math.exp(-z * z / 2.0) * (
            b1 * t + b2 * t**2 + b3 * t**3 + b4 * t**4 + b5 * t**5
        )
        return cdf if z >= 0 else 1.0 - cdf

    def _cohens_d(self, group1: list[float], group2: list[float]) -> float:
        """Cohen's d effect size."""
        n1, n2 = len(group1), len(group2)
        m1, m2 = sum(group1) / n1, sum(group2) / n2

        v1 = sum((x - m1) ** 2 for x in group1) / n1
        v2 = sum((x - m2) ** 2 for x in group2) / n2
        pooled = math.sqrt((v1 * n1 + v2 * n2) / (n1 + n2))

        if pooled < 0.001:
            return 0.0  # negligible variance = undetectable effect
        return (m2 - m1) / pooled

    # ════════════════════════════════════════════════════════════
    # Queries
    # ════════════════════════════════════════════════════════════

    def list_experiments(self, status: Optional[str] = None) -> list[dict]:
        q = self.db.query(LearningExperiment)
        if status:
            q = q.filter(LearningExperiment.status == status)

        experiments = q.order_by(LearningExperiment.created_at.desc()).all()
        return [
            {
                "id": str(e.id),
                "name": e.name,
                "status": e.status,
                "control_arm": e.control_arm,
                "treatment_arm": e.treatment_arm,
                "min_samples": e.min_samples,
                "total_assignments": self.db.query(ExperimentAssignment).filter(
                    ExperimentAssignment.experiment_id == e.id
                ).count(),
                "created_at": e.created_at.isoformat() if e.created_at else None,
            }
            for e in experiments
        ]

    def get_experiment(self, experiment_id: str) -> dict:
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == uuid.UUID(experiment_id)
        ).first()
        if not exp:
            return {"error": "Not found"}

        assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == exp.id
        ).all()

        by_arm = defaultdict(list)
        for a in assignments:
            by_arm[a.arm].append(a)

        return {
            "id": str(exp.id),
            "name": exp.name,
            "description": exp.description,
            "hypothesis": exp.hypothesis,
            "control_arm": exp.control_arm,
            "treatment_arm": exp.treatment_arm,
            "status": exp.status,
            "min_samples": exp.min_samples,
            "confidence_threshold": exp.confidence_threshold,
            "assignments": {
                "total": len(assignments),
                "control": len(by_arm.get("control", [])),
                "treatment": len(by_arm.get("treatment", [])),
            },
            "results": self._get_results(experiment_id),
            "analysis": self.analyze(experiment_id) if len(assignments) > 0 else None,
        }

    def _get_results(self, experiment_id: str) -> list[dict]:
        results = self.db.query(ExperimentResult).filter(
            ExperimentResult.experiment_id == uuid.UUID(experiment_id)
        ).all()
        return [
            {
                "arm": r.arm,
                "sample_size": r.sample_size,
                "avg_elg": r.avg_elg,
                "avg_mastery_gain": r.avg_mastery_gain,
                "statistically_significant": r.statistically_significant,
                "p_value": r.p_value,
                "effect_size": r.effect_size,
            }
            for r in results
        ]
