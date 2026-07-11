"""Phase 8.96C — Evidence Acquisition Program

Three workstreams for generating evidence, not features:

  8.96C.1 — Exposure Controller: directed exploration (not random)
  8.96C.2 — Experiment Completion Engine: monitor + power tracking
  8.96C.3 — Evidence Health Dashboard: unified status
"""
import uuid, math, random, statistics, logging
from datetime import datetime, timezone, timedelta
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningExperiment, ExperimentAssignment, LearningIntervention,
    LearningPolicy,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

STRATEGIES = [
    "teaching_session", "lesson", "quiz", "diagram",
    "review", "study", "revision_plan",
]

MIN_SAMPLES_THRESHOLD = 20


# ──────────────────────────────────────────────────────────
# 8.96C.1 — Exposure Controller
# ──────────────────────────────────────────────────────────

class ExposureController:
    """Directed exploration: allocates traffic to under-observed cells.

    Priority score = uncertainty * evidence_gap * experiment_priority

    Not random exploration — each assignment is scored and the highest-priority
    strategy is chosen.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_priority_scores(self, student_id: str, concept_id: str) -> dict:
        """Compute exploration priority scores for each strategy.

        Score = uncertainty * evidence_gap * expected_info_gain * experiment_priority

        Power-aware: expected_info_gain = expected reduction in posterior std
        from one additional observation.

        Returns:
            scores: dict of {strategy: {score, uncertainty, evidence_gap, info_gain, priority}}
            selected: the highest-scoring strategy
        """
        counts = self._get_global_sample_counts()
        policies = self._get_policies(student_id, concept_id)
        campaign_strategies = self._get_campaign_strategies()

        scores = {}
        for s in STRATEGIES:
            n = counts.get(s, 0)
            evidence_gap = max(0, (MIN_SAMPLES_THRESHOLD - n) / MIN_SAMPLES_THRESHOLD)
            if n >= MIN_SAMPLES_THRESHOLD:
                evidence_gap = 0.0

            # Uncertainty + expected information gain from Beta posterior
            policy = policies.get(s)
            if policy and policy.get("samples", 0) > 0:
                a = policy.get("alpha", 1)
                b = policy.get("beta", 1)
                current_var = a * b / ((a + b) ** 2 * (a + b + 1))
                uncertainty = math.sqrt(current_var) if current_var > 0 else 0.01

                # Expected info gain: expected reduction in std from one more sample
                p_success = a / (a + b)
                # Posterior std if success
                var_success = (a + 1) * b / ((a + b + 1) ** 2 * (a + b + 2))
                # Posterior std if failure
                var_failure = a * (b + 1) / ((a + b + 1) ** 2 * (a + b + 2))
                expected_posterior_std = p_success * math.sqrt(var_success) + (1 - p_success) * math.sqrt(var_failure)
                info_gain = uncertainty - expected_posterior_std
            else:
                uncertainty = 0.5
                info_gain = 0.5  # max possible gain for unseen strategies

            # Experiment priority: 1.0 if in active campaign, 0.5 otherwise
            exp_priority = 1.0 if s in campaign_strategies else 0.5

            score = uncertainty * evidence_gap * info_gain * exp_priority

            scores[s] = {
                "score": round(score, 4),
                "uncertainty": round(uncertainty, 4),
                "evidence_gap": round(evidence_gap, 4),
                "expected_info_gain": round(info_gain, 4),
                "experiment_priority": exp_priority,
                "samples": n,
            }

        selected = max(scores, key=lambda s: scores[s]["score"])
        return {"scores": scores, "selected": selected}

    def recommend_exposure(self, student_id: str, concept_id: str) -> dict:
        """Recommend a strategy based on exposure priority.

        If the highest-priority strategy has a meaningful gap, recommend it.
        Otherwise, fall through to normal Thompson Sampling.
        """
        result = self.get_priority_scores(student_id, concept_id)
        scores = result["scores"]
        top_score = max(v["score"] for v in scores.values())

        if top_score > 0.01:
            return {
                "strategy": result["selected"],
                "method": "exposure_controller",
                "priority_score": top_score,
                "all_scores": scores,
            }

        # Fallback to Thompson Sampling via policy learner
        from services.policy_learner import PolicyLearner
        base = PolicyLearner()
        try:
            ts = base.recommend(student_id, concept_id)
            return {
                "strategy": ts["strategy"],
                "method": "thompson_sampling",
                "confidence": ts.get("confidence"),
                "all_scores": scores,
            }
        finally:
            base.close()

    def exposure_dashboard(self) -> dict:
        """Top-level exposure controller status."""
        counts = self._get_global_sample_counts()
        campaign_strategies = self._get_campaign_strategies()

        priorities = {}
        for s in STRATEGIES:
            n = counts.get(s, 0)
            gap = max(0, (MIN_SAMPLES_THRESHOLD - n) / MIN_SAMPLES_THRESHOLD)
            priorities[s] = {
                "samples": n,
                "evidence_gap": round(gap, 4),
                "in_campaign": s in campaign_strategies,
                "priority_label": "critical" if gap > 0.7 else "high" if gap > 0.4 else "medium" if gap > 0 else "saturated",
            }

        return {
            "min_threshold": MIN_SAMPLES_THRESHOLD,
            "strategies": priorities,
            "critical_count": sum(1 for v in priorities.values() if v["priority_label"] == "critical"),
            "saturated_count": sum(1 for v in priorities.values() if v["priority_label"] == "saturated"),
        }

    def _get_global_sample_counts(self) -> dict:
        rows = self.db.query(
            LearningIntervention.intervention_type,
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).all()
        counts = defaultdict(int)
        for (itype,) in rows:
            counts[itype] += 1
        return dict(counts)

    def _get_policies(self, student_id: str, concept_id: str) -> dict:
        policies = {}
        rows = self.db.query(LearningPolicy).filter(
            LearningPolicy.student_id == uuid.UUID(student_id),
            LearningPolicy.concept_id == uuid.UUID(concept_id),
        ).all()
        for p in rows:
            policies[p.strategy] = {
                "alpha": p.alpha,
                "beta": p.beta,
                "samples": p.sample_count,
            }
        return policies

    def _get_campaign_strategies(self) -> set:
        from services.experiment_expansion import CAMPAIGN_DEFINITIONS
        strategies = set()
        for c in CAMPAIGN_DEFINITIONS:
            strategies.add(c["control_arm"])
            strategies.add(c["treatment_arm"])
        return strategies


# ──────────────────────────────────────────────────────────
# 8.96C.2 — Experiment Completion Engine
# ──────────────────────────────────────────────────────────

class ExperimentMonitor:
    """Tracks experiment progress, power, and completion forecasts."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_experiment_status(self, experiment_id: Optional[str] = None) -> list[dict]:
        """Detailed status for one or all experiments."""
        q = self.db.query(LearningExperiment)
        if experiment_id:
            q = q.filter(LearningExperiment.id == uuid.UUID(experiment_id))

        results = []
        for exp in q.all():
            results.append(self._experiment_detail(exp))
        return sorted(results, key=lambda x: x["name"])

    def get_experiment_detail(self, experiment_id: str) -> dict:
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == uuid.UUID(experiment_id)
        ).first()
        if not exp:
            return {"error": "Experiment not found"}
        return self._experiment_detail(exp)

    def _experiment_detail(self, exp) -> dict:
        eid = exp.id
        # All assignments
        total_assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
        ).count()

        # By arm
        control_total = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "control",
        ).count()
        treatment_total = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "treatment",
        ).count()

        # With outcomes
        completed_assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.intervention_id.isnot(None),
        ).count()

        control_completed = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "control",
            ExperimentAssignment.intervention_id.isnot(None),
        ).count()
        treatment_completed = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.arm == "treatment",
            ExperimentAssignment.intervention_id.isnot(None),
        ).count()

        target = exp.min_samples or 30
        sample_deficit = max(0, target - min(control_completed, treatment_completed))

        # Completion rate estimate
        completion_pct = min(100, round(min(control_completed, treatment_completed) / target * 100, 1)) if target > 0 else 0

        # Power analysis (using Cohen's d from current data)
        power_info = self._estimate_power(eid, control_completed, treatment_completed, target)

        # Accumulation rate (assignments/day)
        accumulation = self._accumulation_rate(eid)

        # Expected completion date
        eta = None
        if accumulation > 0 and sample_deficit > 0:
            days_needed = sample_deficit / accumulation
            eta = (datetime.now(timezone.utc) + timedelta(days=days_needed)).isoformat()

        # Experiment classification for auto-termination
        classification = self._classify_experiment(exp, power_info, control_completed, treatment_completed, target)

        return {
            "id": str(eid),
            "name": exp.name,
            "status": exp.status,
            "classification": classification,
            "control_arm": exp.control_arm,
            "treatment_arm": exp.treatment_arm,
            "target_per_arm": target,
            "assignments": {
                "total": total_assignments,
                "completed": completed_assignments,
                "control_total": control_total,
                "treatment_total": treatment_total,
                "control_completed": control_completed,
                "treatment_completed": treatment_completed,
            },
            "progress": {
                "completion_pct": completion_pct,
                "sample_deficit": sample_deficit,
                "accumulation_rate_per_day": round(accumulation, 2),
                "eta": eta,
            },
            "power": power_info,
        }

    def _classify_experiment(self, exp, power_info: dict,
                              control_n: int, treatment_n: int, target: int) -> dict:
        """Classify experiment and determine if it should auto-terminate.

        Classes: underpowered, active, powered, conclusive
        """
        power = power_info.get("power", 0)
        effect_size = abs(power_info.get("observed_effect_size", 0))
        total_completed = control_n + treatment_n

        if total_completed < 10:
            return {"class": "underpowered", "auto_terminate": False,
                    "reason": f"Only {total_completed} outcomes collected"}

        if power >= 0.8 and total_completed >= target * 2:
            # Check effect size stability
            stable = self._check_effect_stability(exp.id)
            if stable and effect_size > 0.01:
                return {"class": "conclusive", "auto_terminate": True,
                        "reason": f"Power={power:.0%}, effect_size={effect_size:.3f}, stable"}
            elif stable:
                return {"class": "conclusive", "auto_terminate": True,
                        "reason": f"Power={power:.0%}, no meaningful effect (d={effect_size:.3f})"}
            else:
                return {"class": "powered", "auto_terminate": False,
                        "reason": "Effect size not yet stable"}

        if power >= 0.5:
            return {"class": "powered", "auto_terminate": False,
                    "reason": f"Power={power:.0%}, need more samples for stability"}

        return {"class": "active", "auto_terminate": False,
                "reason": f"Power={power:.0%}, deficit={max(0, target - min(control_n, treatment_n))}"}

    def _check_effect_stability(self, eid) -> bool:
        """Check if effect size has stabilized over recent assignments.

        Compares effect size from all data vs. last 50% of assignments.
        If they differ by less than 0.1, effect is stable.
        """
        assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.intervention_id.isnot(None),
        ).order_by(ExperimentAssignment.assigned_at).all()

        if len(assignments) < 20:
            return False

        def _effect(rows):
            c, t = [], []
            for a in rows:
                iv = self.db.query(LearningIntervention).filter(
                    LearningIntervention.id == a.intervention_id,
                ).first()
                if iv and iv.success_score is not None:
                    if a.arm == "control":
                        c.append(iv.success_score)
                    else:
                        t.append(iv.success_score)
            if len(c) < 2 or len(t) < 2:
                return 0
            cm = sum(c)/len(c); tm = sum(t)/len(t)
            cs = statistics.stdev(c); ts = statistics.stdev(t)
            pooled = math.sqrt(((len(c)-1)*cs**2 + (len(t)-1)*ts**2) / (len(c)+len(t)-2))
            return (tm - cm) / pooled if pooled > 0 else 0

        full_d = _effect(assignments)
        half = len(assignments) // 2
        recent_d = _effect(assignments[-half:])

        return abs(full_d - recent_d) < 0.1

    def _estimate_power(self, eid, control_n: int, treatment_n: int, target: int) -> dict:
        """Estimate statistical power from current effect size."""
        if control_n < 2 or treatment_n < 2:
            return {"power": 0, "observed_effect_size": 0,
                    "message": "Not enough data for power analysis"}

        # Load experiment to get confidence threshold
        exp = self.db.query(LearningExperiment).filter(
            LearningExperiment.id == eid
        ).first()
        alpha = exp.confidence_threshold if exp else 0.05

        control_scores = []
        treatment_scores = []
        assignments = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.intervention_id.isnot(None),
        ).all()

        for a in assignments:
            iv = self.db.query(LearningIntervention).filter(
                LearningIntervention.id == a.intervention_id,
            ).first()
            if iv and iv.success_score is not None:
                if a.arm == "control":
                    control_scores.append(iv.success_score)
                else:
                    treatment_scores.append(iv.success_score)

        n1 = len(control_scores)
        n2 = len(treatment_scores)
        if n1 < 2 or n2 < 2:
            return {"power": 0, "observed_effect_size": 0,
                    "message": "Not enough completed outcomes"}

        c_mean = sum(control_scores) / n1
        t_mean = sum(treatment_scores) / n2
        c_std = statistics.stdev(control_scores)
        t_std = statistics.stdev(treatment_scores)

        # Pooled std
        pooled_std = math.sqrt(
            ((n1 - 1) * c_std ** 2 +
             (n2 - 1) * t_std ** 2) /
            (n1 + n2 - 2)
        )
        cohens_d = (t_mean - c_mean) / pooled_std if pooled_std > 0 else 0

        # Approximate power using normal approximation
        # Non-centrality parameter uses actual current sample sizes, not target
        ncp = abs(cohens_d) * math.sqrt(n1 * n2 / (n1 + n2))
        # Dynamic z_crit from experiment's confidence threshold
        z_crit = self._norm_ppf(1.0 - alpha / 2)
        z_power = ncp - z_crit
        # Convert z-score to probability (approximation)
        power = self._normal_cdf(z_power) if z_power > -4 else 0

        return {
            "power": round(power, 4),
            "observed_effect_size": round(cohens_d, 4),
            "control_mean": round(c_mean, 4),
            "treatment_mean": round(t_mean, 4),
            "control_std": round(c_std, 4),
            "treatment_std": round(t_std, 4),
            "message": None,
        }

    def _accumulation_rate(self, eid) -> float:
        """Assignments per day over the last 7 days."""
        seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
        recent = self.db.query(ExperimentAssignment).filter(
            ExperimentAssignment.experiment_id == eid,
            ExperimentAssignment.assigned_at >= seven_days_ago,
        ).count()
        return recent / 7.0

    def _normal_cdf(self, z: float) -> float:
        """Approximate standard normal CDF (Abramowitz and Stegun)."""
        if z < -6:
            return 0
        if z > 6:
            return 1
        b1, b2, b3, b4, b5 = 0.31938153, -0.35656378, 1.78147794, -1.82125598, 1.33027443
        t = 1.0 / (1.0 + 0.2316419 * abs(z))
        phi = math.exp(-z * z / 2) / math.sqrt(2 * math.pi)
        cdf = 1.0 - phi * (b1 * t + b2 * t ** 2 + b3 * t ** 3 + b4 * t ** 4 + b5 * t ** 5)
        return cdf if z >= 0 else 1.0 - cdf

    def _norm_ppf(self, p: float) -> float:
        """Approximate standard normal PPF (inverse CDF).

        Uses Peter Acklam's rational approximation with the same
        Abramowitz & Stegun coefficients as _normal_cdf for consistency.
        """
        if p <= 0.0:
            return -6.0
        if p >= 1.0:
            return 6.0
        a = [-3.969683028665376e+01, 2.209460984245205e+02,
             -2.759285104469687e+02, 1.383577518672690e+02,
             -3.066479806614716e+01, 2.506628277459239e+00]
        b = [-5.447609879822406e+01, 1.615858368580409e+02,
             -1.556989798598866e+02, 6.680131188771972e+01,
             -1.328068155288572e+01]
        c = [-7.784894002430293e-03, -3.223964580411365e-01,
             -2.400758277161838e+00, -2.549732539343734e+00,
             4.374664141464968e+00, 2.938163982698783e+00]
        d = [7.784695709041462e-03, 3.224671290700398e-01,
             2.445134137142996e+00, 3.754408661907416e+00]
        if p < 0.02425:
            q = math.sqrt(-2.0 * math.log(p))
            z = (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
        elif p <= 0.97575:
            q = p - 0.5
            r = q * q
            z = (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r + 1.0)
        else:
            q = math.sqrt(-2.0 * math.log(1.0 - p))
            z = -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q + 1.0)
        return z

    def overview(self) -> dict:
        """Summary across all experiments."""
        experiments = self.get_experiment_status()
        running = [e for e in experiments if e["status"] == "running"]
        completed = [e for e in experiments if e["status"] == "completed"]

        total_deficit = sum(e["progress"]["sample_deficit"] for e in running)
        total_power = sum(e["power"]["power"] * 100 for e in running)
        avg_power = round(total_power / len(running), 1) if running else 0

        return {
            "total_experiments": len(experiments),
            "running": len(running),
            "completed": len(completed),
            "total_sample_deficit": total_deficit,
            "average_power_pct": avg_power,
            "experiments": experiments,
        }


# ──────────────────────────────────────────────────────────
# 8.96C.3 — Evidence Health Dashboard
# ──────────────────────────────────────────────────────────

WEEKLY_REPORT_TEMPLATE = """Week Ending: {date}

Interventions: {total_iv} (+{delta_iv})
Debt Remaining: {prev_debt} -> {debt}

ESS:
{ess_lines}

Experiments:
  Running: {running_xp}
  Completed: {completed_xp}

ELG:
  Mean: {elg_mean}
  Spread: {elg_spread}

Top Risks:
{risks}
"""

ALPHA_THRESHOLDS = {
    "interventions": 300,
    "min_per_strategy": 20,
    "min_completed_experiments": 1,
}

PRODUCTION_THRESHOLDS = {
    "interventions": 500,
    "min_per_strategy": 50,
    "min_completed_experiments": 3,
}


class EvidenceDashboard:
    """Unified health dashboard for the entire evidence system."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def weekly_report(self, prev_debt: int = 0) -> dict:
        """Generate a structured weekly evidence report.

        Args:
            prev_debt: evidence debt from previous week for delta calculation.
        """
        from services.evidence_operations import ExposureScheduler, EvidenceForecast
        from services.effectiveness_engine import EffectivenessEngine

        full = self.full_dashboard()
        strategy_counts = full["balance"]["strategy_counts"]
        ess = full["balance"]["effective_sample_sizes"]
        elg_mean = full["elg_calibration"].get("variance_share_pct", {}).get("mastery", 0)

        total_iv = full["coverage"]["total_interventions"]
        running_xp = full["experiments"]["running"]
        completed_xp = full["experiments"]["completed"]

        sched = ExposureScheduler()
        debt = sum(max(0, 20 - strategy_counts.get(s, 0)) for s in STRATEGIES)
        delta_iv = sched.get_daily_acquisition_rate() * 7
        sched.close()

        engine = EffectivenessEngine()
        diag = engine.elg_diagnostics()
        elg_mean_val = diag.get("distributions", {}).get("success_score", {}).get("mean", 0)
        elg_spread = diag.get("distributions", {}).get("success_score", {}).get("spread_p90_p10", 0)
        engine.close()

        ess_lines = []
        deficits = []
        for s in sorted(strategy_counts.keys()):
            n = strategy_counts.get(s, 0)
            e = ess.get(s, {}).get("ess", n)
            deficit = max(0, 20 - n)
            ess_lines.append(f"  {s:20s}: {n:3d} samples, ESS={e:.1f}")
            if deficit > 0:
                deficits.append(f"  - {s} underpowered (need {deficit} more)")

        risks = deficits
        if completed_xp == 0:
            risks.append("  - no completed experiments")
        if not risks:
            risks.append("  - none — all strategies adequately sampled")

        report = WEEKLY_REPORT_TEMPLATE.format(
            date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            total_iv=total_iv,
            delta_iv=round(delta_iv),
            prev_debt=prev_debt,
            debt=debt,
            ess_lines="\n".join(ess_lines),
            running_xp=running_xp,
            completed_xp=completed_xp,
            elg_mean=f"{elg_mean_val:.3f}",
            elg_spread=f"{elg_spread:.3f}",
            risks="\n".join(risks),
        )

        return {
            "report": report,
            "structured": {
                "date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                "total_interventions": total_iv,
                "interventions_this_week": round(delta_iv),
                "evidence_debt": debt,
                "debt_change": debt - prev_debt,
                "strategies_below_20": sum(1 for s in STRATEGIES if strategy_counts.get(s, 0) < 20),
                "experiments_running": running_xp,
                "experiments_completed": completed_xp,
                "elg_mean": elg_mean_val,
                "elg_spread": elg_spread,
                "ess": ess,
                "strategy_counts": strategy_counts,
                "top_risks": risks,
            },
        }

    def get_readiness(self) -> dict:
        """Compute 8.97 readiness percentages."""
        from services.learning_warehouse import LearningWarehouse
        from services.effectiveness_engine import EffectivenessEngine

        # Data collection
        total_interventions = self.db.query(sa_func.count(LearningIntervention.id)).filter(
            LearningIntervention.success_score.isnot(None),
        ).scalar() or 0

        strategy_counts_raw = self.db.query(
            LearningIntervention.intervention_type,
            sa_func.count(LearningIntervention.id),
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).group_by(LearningIntervention.intervention_type).all()
        strategy_counts = {s: c for s, c in strategy_counts_raw}

        completed_experiments = self.db.query(LearningExperiment).filter(
            LearningExperiment.status == "completed",
        ).count()

        running_experiments = self.db.query(LearningExperiment).filter(
            LearningExperiment.status == "running",
        ).count()

        # ESS
        fe = __import__("services.experiment_expansion", fromlist=["ForcedExploration"])
        ess = fe.ForcedExploration().get_effective_sample_sizes()

        # ELG diagnostics
        engine = EffectivenessEngine()
        diag = engine.elg_diagnostics()
        elg_spread = diag.get("distributions", {}).get("success_score", {}).get("spread_p90_p10", 0) or 0
        engine.close()

        # Coverage check
        warehouse = LearningWarehouse()
        wd = warehouse.dashboard()
        warehouse.close()
        total_fact = wd.get("warehouse_tables", {}).get("fact_interventions", 0)

        # Alpha readiness
        alpha_checks = {
            "interventions": total_interventions >= ALPHA_THRESHOLDS["interventions"],
            "strategy_balance": all(
                strategy_counts.get(s, 0) >= ALPHA_THRESHOLDS["min_per_strategy"]
                for s in STRATEGIES
            ),
            "completed_experiments": completed_experiments >= ALPHA_THRESHOLDS["min_completed_experiments"],
            "elg_signal": elg_spread > 0.25,
            "coverage": total_fact > 0,
        }
        alpha_pct = round(sum(1 for v in alpha_checks.values() if v) / len(alpha_checks) * 100, 1)

        # Production readiness
        prod_checks = {
            "interventions": total_interventions >= PRODUCTION_THRESHOLDS["interventions"],
            "strategy_balance": all(
                strategy_counts.get(s, 0) >= PRODUCTION_THRESHOLDS["min_per_strategy"]
                for s in STRATEGIES
            ),
            "completed_experiments": completed_experiments >= PRODUCTION_THRESHOLDS["min_completed_experiments"],
            "elg_signal": elg_spread > 0.25,
            "coverage": total_fact > 0,
        }
        prod_pct = round(sum(1 for v in prod_checks.values() if v) / len(prod_checks) * 100, 1)

        return {
            "alpha": {
                "readiness_pct": alpha_pct,
                "checks": alpha_checks,
                "thresholds": ALPHA_THRESHOLDS,
            },
            "production": {
                "readiness_pct": prod_pct,
                "checks": prod_checks,
                "thresholds": PRODUCTION_THRESHOLDS,
            },
            "current_values": {
                "total_interventions": total_interventions,
                "strategy_counts": strategy_counts,
                "completed_experiments": completed_experiments,
                "running_experiments": running_experiments,
                "elg_spread_p90_p10": elg_spread,
                "effective_sample_sizes": ess,
            },
        }

    def get_evidence_debt(self, target: int = 20) -> dict:
        """Evidence debt: how many more samples each strategy needs.

        Like technical debt, but for statistical power.
        """
        strategy_counts_raw = self.db.query(
            LearningIntervention.intervention_type,
            sa_func.count(LearningIntervention.id),
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).group_by(LearningIntervention.intervention_type).all()
        counts = {s: c for s, c in strategy_counts_raw}

        debt = {}
        total_debt = 0
        for s in STRATEGIES:
            n = counts.get(s, 0)
            needed = max(0, target - n)
            debt[s] = {
                "samples": n,
                "needed": needed,
                "status": "saturated" if n >= target else "deficient",
            }
            total_debt += needed

        return {
            "target_per_strategy": target,
            "total_evidence_debt": total_debt,
            "strategies": debt,
        }

    def get_policy_confidence(self, student_id: str, concept_id: str) -> dict:
        """Policy recommendation with confidence gating.

        Refuses strong recommendations when ESS < threshold.
        """
        from services.experiment_expansion import ForcedExploration
        fe = ForcedExploration()
        ess_data = fe.get_effective_sample_sizes()
        fe.close()

        from services.policy_learner import PolicyLearner
        base = PolicyLearner()
        try:
            rec = base.recommend(student_id, concept_id)
        finally:
            base.close()

        top_strategy = rec.get("strategy", "unknown")
        top_ess = ess_data.get(top_strategy, {}).get("ess", 0)

        if top_ess < 5:
            rec["confidence_gate"] = "low"
            rec["confidence_message"] = (
                f"ESS={top_ess:.0f} for {top_strategy}. "
                "Recommendation is preliminary — treat as exploratory, not prescriptive."
            )
        elif top_ess < 15:
            rec["confidence_gate"] = "medium"
            rec["confidence_message"] = (
                f"ESS={top_ess:.0f} for {top_strategy}. "
                "Moderate confidence — effect size may shift with more data."
            )
        else:
            rec["confidence_gate"] = "high"
            rec["confidence_message"] = (
                f"ESS={top_ess:.0f} for {top_strategy}. "
                "Sufficient evidence for policy confidence."
            )

        rec["all_ess"] = ess_data
        return rec

    def full_dashboard(self) -> dict:
        """One-page summary of the entire evidence system."""
        from services.learning_warehouse import LearningWarehouse
        from services.effectiveness_engine import EffectivenessEngine
        from services.experiment_expansion import ForcedExploration, ExperimentCampaigns

        readiness = self.get_readiness()
        engine = EffectivenessEngine()
        diag = engine.elg_diagnostics()
        engine.close()

        warehouse = LearningWarehouse()
        wd = warehouse.dashboard()
        warehouse.close()

        fe = ForcedExploration()
        exploration = fe.get_exploration_override()
        ess = fe.get_effective_sample_sizes()
        fe.close()

        ec = ExperimentCampaigns()
        campaigns = ec.get_campaign_progress()
        ec.close()

        monitor = ExperimentMonitor()
        experiment_overview = monitor.overview()
        monitor.close()

        controller = ExposureController()
        exposure = controller.exposure_dashboard()
        controller.close()

        elg_spread = diag.get("distributions", {}).get("success_score", {}).get("spread_p90_p10", 0) or 0
        total_iv = readiness["current_values"]["total_interventions"]
        below_20 = sum(1 for s in STRATEGIES if readiness["current_values"]["strategy_counts"].get(s, 0) < 20)

        return {
            "gates": {
                "gate1_coverage": "PASS" if readiness["current_values"]["total_interventions"] > 0 else "FAIL",
                "gate2_elg_signal": "PASS" if elg_spread > 0.25 else "FAIL",
                "gate3_balance": "PASS" if (total_iv >= 500 and below_20 == 0) else "FAIL",
            },
            "readiness": {
                "alpha_8_97_preview_pct": readiness["alpha"]["readiness_pct"],
                "production_8_97_pct": readiness["production"]["readiness_pct"],
            },
            "coverage": {
                "total_interventions": total_iv,
                "alpha_target": ALPHA_THRESHOLDS["interventions"],
                "production_target": PRODUCTION_THRESHOLDS["interventions"],
            },
            "balance": {
                "strategy_counts": readiness["current_values"]["strategy_counts"],
                "effective_sample_sizes": ess,
                "strategies_below_20": below_20,
                "strategies_below_50": sum(1 for s in STRATEGIES if readiness["current_values"]["strategy_counts"].get(s, 0) < 50),
            },
            "elg_calibration": {
                "version": "v2",
                "formula": "0.45 * mastery + 0.33 * retention + 0.22 * quiz",
                "spread_p90_p10": elg_spread,
                "variance_share_pct": diag.get("variance_share_pct", {}),
                "weight_audit": diag.get("weight_audit", {}),
            },
            "experiments": {
                "running": experiment_overview["running"],
                "completed": experiment_overview["completed"],
                "total_deficit": experiment_overview["total_sample_deficit"],
                "average_power_pct": experiment_overview["average_power_pct"],
            },
            "exposure_controller": exposure,
            "campaigns": {
                "completed": campaigns.get("completed_campaigns", 0),
                "total": campaigns.get("total_campaigns", 0),
                "overall_progress_pct": campaigns.get("overall_progress_pct", 0),
            },
            "warehouse": {
                "fact_interventions": wd.get("warehouse_tables", {}).get("fact_interventions", 0),
                "fact_experiments": wd.get("warehouse_tables", {}).get("fact_experiment_assignments", 0),
            },
        }
