"""Phase 8.96D — Evidence Operations Layer

Four operational components (not new intelligence):

  D1 — Exposure Scheduler: nightly boost for under-sampled strategies
  D2 — Experiment Traffic Router: route requests through experiments first
  D3 — Evidence Forecasting: ETA to Alpha/Production gates
  D4 — Drift Monitoring: track ELG/strategy/policy changes over time
"""
import uuid, math, statistics, logging
from datetime import datetime, timezone, timedelta
from typing import Optional
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningIntervention, LearningExperiment, ExperimentAssignment,
    LearningPolicy,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

STRATEGIES = [
    "teaching_session", "lesson", "quiz", "diagram",
    "review", "study", "revision_plan",
]

ALPHA_TARGET = 300
ALPHA_MIN_PER_STRATEGY = 20
ALPHA_MIN_EXPERIMENTS = 1

PROD_TARGET = 500
PROD_MIN_PER_STRATEGY = 50
PROD_MIN_EXPERIMENTS = 3

DEBT_TARGET = 20  # per-strategy target for evidence debt


# ──────────────────────────────────────────────────────────
# D1 — Exposure Scheduler
# ──────────────────────────────────────────────────────────

class ExposureScheduler:
    """Nightly scheduling: computes which strategies need a boost and by how much.

    Allocation = proportional to evidence gap.
    Strategies at or above target get zero allocation.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def compute_schedule(self, total_daily_capacity: int = 20) -> dict:
        """Compute how many of the next N interventions should go to each strategy.

        Args:
            total_daily_capacity: estimated interventions per day (default 20)

        Returns allocation plan that drives debt to zero fastest.
        """
        counts = self._get_sample_counts()
        deficits = {}
        total_deficit = 0
        for s in STRATEGIES:
            n = counts.get(s, 0)
            deficit = max(0, DEBT_TARGET - n)
            if deficit > 0:
                deficits[s] = deficit
                total_deficit += deficit

        if total_deficit == 0:
            return {
                "all_saturated": True,
                "message": "All strategies meet target. No scheduling needed.",
                "allocation": {s: 0 for s in STRATEGIES},
            }

        # Proportional allocation: strategies with larger deficits get more slots
        allocation = {}
        remaining = total_daily_capacity
        for s in STRATEGIES:
            deficit = deficits.get(s, 0)
            if deficit == 0:
                allocation[s] = 0
            else:
                share = deficit / total_deficit
                alloc = max(1, round(share * total_daily_capacity))
                alloc = min(alloc, deficit)  # don't overshoot
                allocation[s] = alloc
                remaining -= alloc

        # Distribute any remaining slots
        if remaining > 0:
            needy = [s for s in STRATEGIES if deficits.get(s, 0) > 0]
            for s in needy:
                if remaining <= 0:
                    break
                cap = deficits[s] - allocation.get(s, 0)
                give = min(remaining, cap)
                allocation[s] = allocation.get(s, 0) + give
                remaining -= give

        return {
            "all_saturated": False,
            "total_daily_capacity": total_daily_capacity,
            "total_deficit": total_deficit,
            "allocation": allocation,
            "projected_days_to_zero": math.ceil(total_deficit / total_daily_capacity) if total_daily_capacity > 0 else None,
        }

    def get_daily_acquisition_rate(self) -> float:
        """Average completed interventions per day over the last 7 days."""
        seven_days_ago = datetime.now(timezone.utc) - timedelta(days=7)
        recent = self.db.query(LearningIntervention).filter(
            LearningIntervention.completed_at >= seven_days_ago,
        ).count()
        return round(recent / 7.0, 2)

    def _get_sample_counts(self) -> dict:
        rows = self.db.query(
            LearningIntervention.intervention_type,
        ).filter(
            LearningIntervention.success_score.isnot(None),
        ).all()
        counts = defaultdict(int)
        for (itype,) in rows:
            counts[itype] += 1
        return dict(counts)


# ──────────────────────────────────────────────────────────
# D2 — Experiment Traffic Router
# ──────────────────────────────────────────────────────────

class ExperimentTrafficRouter:
    """Routes each intervention request through an experiment before strategy selection.

    Flow:
      1. Is there a running experiment that matches this student+concept?
      2. If yes, assign to experiment arm → use that arm's strategy.
      3. If no, fall back to exposure controller → policy learner.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def route(self, student_id: str, concept_id: str,
              intervention_type: Optional[str] = None) -> dict:
        """Route an intervention request.

        Returns which experiment (if any) the request was assigned to,
        the chosen strategy, and the routing method.
        """
        # Find running experiments that match
        experiments = self.db.query(LearningExperiment).filter(
            LearningExperiment.status == "running",
        ).all()

        for exp in experiments:
            # Check experiment filters
            if exp.concept_filter and concept_id != exp.concept_filter:
                continue
            if exp.cohort_filter:
                continue  # skip cohort-filtered for now (would need student cohort)

            # Check if student already assigned
            existing = self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.experiment_id == exp.id,
                ExperimentAssignment.student_id == uuid.UUID(student_id),
                ExperimentAssignment.concept_id == uuid.UUID(concept_id),
            ).first()

            if existing:
                # Already in an experiment — route to that arm's strategy
                strategy = exp.control_arm if existing.arm == "control" else exp.treatment_arm
                return {
                    "routed": True,
                    "experiment_id": str(exp.id),
                    "experiment_name": exp.name,
                    "arm": existing.arm,
                    "strategy": strategy,
                    "method": "experiment_route",
                    "is_new_assignment": False,
                }

        # Try to assign to a running experiment
        for exp in experiments:
            if exp.concept_filter and concept_id != exp.concept_filter:
                continue

            # Check target not yet met
            control_count = self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.experiment_id == exp.id,
                ExperimentAssignment.arm == "control",
            ).count()
            treatment_count = self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.experiment_id == exp.id,
                ExperimentAssignment.arm == "treatment",
            ).count()

            if control_count >= exp.min_samples and treatment_count >= exp.min_samples:
                continue  # experiment has enough samples

            # Check experiment's concept/cohort filter
            from services.experiment_platform import ExperimentPlatform
            platform = ExperimentPlatform()
            try:
                result = platform.assign(
                    experiment_id=str(exp.id),
                    student_id=student_id,
                    concept_id=concept_id,
                    intervention_type=intervention_type,
                )
            finally:
                platform.close()

            if "error" not in result:
                strategy = exp.control_arm if result["arm"] == "control" else exp.treatment_arm
                return {
                    "routed": True,
                    "experiment_id": str(exp.id),
                    "experiment_name": exp.name,
                    "arm": result["arm"],
                    "strategy": strategy,
                    "method": "experiment_route",
                    "is_new_assignment": True,
                }

        # No matching experiment — fall through to exposure controller
        from services.evidence_acquisition import ExposureController
        ctrl = ExposureController()
        try:
            rec = ctrl.recommend_exposure(student_id, concept_id)
        finally:
            ctrl.close()

        return {
            "routed": False,
            "experiment_id": None,
            "experiment_name": None,
            "arm": None,
            "strategy": rec.get("strategy", "teaching_session"),
            "method": rec.get("method", "exposure_controller"),
            "is_new_assignment": True,
        }

    def router_status(self) -> dict:
        """Current routing configuration and experiment capacity."""
        experiments = self.db.query(LearningExperiment).filter(
            LearningExperiment.status == "running",
        ).all()

        exp_summary = []
        for exp in experiments:
            control_count = self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.experiment_id == exp.id,
                ExperimentAssignment.arm == "control",
            ).count()
            treatment_count = self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.experiment_id == exp.id,
                ExperimentAssignment.arm == "treatment",
            ).count()
            exp_summary.append({
                "id": str(exp.id),
                "name": exp.name,
                "control_arm": exp.control_arm,
                "treatment_arm": exp.treatment_arm,
                "control_count": control_count,
                "treatment_count": treatment_count,
                "target": exp.min_samples,
                "accepting": control_count < exp.min_samples or treatment_count < exp.min_samples,
            })

        return {
            "running_experiments": len(experiments),
            "accepting_assignments": sum(1 for e in exp_summary if e["accepting"]),
            "experiments": exp_summary,
        }


# ──────────────────────────────────────────────────────────
# D3 — Evidence Forecasting
# ──────────────────────────────────────────────────────────

class EvidenceForecast:
    """Forecast ETA to Alpha and Production gates.

    Uses current acquisition rate to project when debt will be cleared.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def get_forecast(self) -> dict:
        """Compute ETA to each gate."""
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

        # Daily acquisition rate
        scheduler = ExposureScheduler()
        daily_rate = scheduler.get_daily_acquisition_rate()
        scheduler.close()

        daily_rate = max(0.1, daily_rate)  # avoid division by zero

        # — Alpha gate —
        alpha_deficit = max(0, ALPHA_TARGET - total_interventions)
        alpha_strategy_deficit = sum(
            max(0, ALPHA_MIN_PER_STRATEGY - strategy_counts.get(s, 0))
            for s in STRATEGIES
        )
        alpha_exp_deficit = max(0, ALPHA_MIN_EXPERIMENTS - completed_experiments)
        alpha_eta_days = self._eta_days(
            [alpha_deficit, alpha_strategy_deficit, alpha_exp_deficit * 50],
            daily_rate,
        )

        # — Production gate —
        prod_deficit = max(0, PROD_TARGET - total_interventions)
        prod_strategy_deficit = sum(
            max(0, PROD_MIN_PER_STRATEGY - strategy_counts.get(s, 0))
            for s in STRATEGIES
        )
        prod_exp_deficit = max(0, PROD_MIN_EXPERIMENTS - completed_experiments)
        prod_eta_days = self._eta_days(
            [prod_deficit, prod_strategy_deficit, prod_exp_deficit * 100],
            daily_rate,
        )

        # — Debt ETA —
        total_debt = sum(max(0, DEBT_TARGET - strategy_counts.get(s, 0)) for s in STRATEGIES)
        debt_eta_days = math.ceil(total_debt / daily_rate) if total_debt > 0 else 0

        return {
            "daily_acquisition_rate": daily_rate,
            "current_interventions": total_interventions,
            "evidence_debt": total_debt,
            "forecasts": {
                "debt_free": {
                    "eta_days": debt_eta_days,
                    "eta_date": (datetime.now(timezone.utc) + timedelta(days=debt_eta_days)).date().isoformat(),
                    "deficit": total_debt,
                    "target": DEBT_TARGET,
                },
                "alpha_gate": {
                    "eta_days": alpha_eta_days,
                    "eta_date": (datetime.now(timezone.utc) + timedelta(days=alpha_eta_days)).date().isoformat(),
                    "deficits": {
                        "interventions": alpha_deficit,
                        "strategy_samples": alpha_strategy_deficit,
                        "experiments": alpha_exp_deficit,
                    },
                    "targets": {
                        "interventions": ALPHA_TARGET,
                        "min_per_strategy": ALPHA_MIN_PER_STRATEGY,
                        "experiments": ALPHA_MIN_EXPERIMENTS,
                    },
                    "readiness_pct": self._readiness_pct(alpha_deficit, alpha_strategy_deficit, alpha_exp_deficit),
                },
                "production_gate": {
                    "eta_days": prod_eta_days,
                    "eta_date": (datetime.now(timezone.utc) + timedelta(days=prod_eta_days)).date().isoformat(),
                    "deficits": {
                        "interventions": prod_deficit,
                        "strategy_samples": prod_strategy_deficit,
                        "experiments": prod_exp_deficit,
                    },
                    "targets": {
                        "interventions": PROD_TARGET,
                        "min_per_strategy": PROD_MIN_PER_STRATEGY,
                        "experiments": PROD_MIN_EXPERIMENTS,
                    },
                    "readiness_pct": self._readiness_pct(prod_deficit, prod_strategy_deficit, prod_exp_deficit),
                },
            },
        }

    def _eta_days(self, deficits: list, daily_rate: float) -> int:
        total = sum(deficits)
        if total <= 0:
            return 0
        return math.ceil(total / daily_rate)

    def _readiness_pct(self, int_deficit: int, strat_deficit: int, exp_deficit: int) -> float:
        """Approximate readiness percentage from deficits."""
        max_vals = [ALPHA_TARGET, ALPHA_MIN_PER_STRATEGY * len(STRATEGIES), ALPHA_MIN_EXPERIMENTS * 50]
        scores = []
        for deficit, max_val in [(int_deficit, ALPHA_TARGET),
                                  (strat_deficit, ALPHA_MIN_PER_STRATEGY * len(STRATEGIES)),
                                  (exp_deficit, ALPHA_MIN_EXPERIMENTS * 50)]:
            if max_val <= 0:
                scores.append(1.0)
            else:
                scores.append(max(0, 1 - deficit / max_val))
        return round(sum(scores) / len(scores) * 100, 1)


# ──────────────────────────────────────────────────────────
# D4 — Drift Monitoring
# ──────────────────────────────────────────────────────────

class DriftMonitor:
    """Track changes in ELG, strategy rankings, and policy recommendations.

    Stores weekly snapshots and computes deltas to detect drift.
    """

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def compute_drift(self) -> dict:
        """Compare current metrics to 7-day-old metrics to detect drift.

        Returns:
            drift_summary: list of detected drifts with severity
            current_state: current metric values
        """
        now = datetime.now(timezone.utc)
        week_ago = now - timedelta(days=7)

        current = self._snapshot(now)
        historical = self._snapshot(week_ago)

        # Detect drift
        drifts = self._detect_drift(historical, current)

        return {
            "drifts": drifts,
            "drift_count": len(drifts),
            "current": current,
            "historical": historical,
        }

    def _snapshot(self, as_of: datetime) -> dict:
        """Take a snapshot of key metrics as of a point in time."""
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.completed_at <= as_of,
            LearningIntervention.success_score.isnot(None),
        ).all()

        if not interventions:
            return {"count": 0, "elg_mean": None, "elg_std": None, "strategy_elg": {}}

        elgs = [i.success_score for i in interventions if i.success_score is not None]
        by_strategy = defaultdict(list)
        for i in interventions:
            by_strategy[i.intervention_type].append(i.success_score)

        strategy_elg = {}
        for s in STRATEGIES:
            scores = by_strategy.get(s, [])
            if scores:
                strategy_elg[s] = {
                    "mean": round(sum(scores) / len(scores), 4),
                    "std": round(statistics.stdev(scores), 4) if len(scores) > 1 else 0,
                    "count": len(scores),
                }

        return {
            "count": len(elgs),
            "elg_mean": round(sum(elgs) / len(elgs), 4),
            "elg_std": round(statistics.stdev(elgs), 4) if len(elgs) > 1 else 0,
            "strategy_elg": strategy_elg,
        }

    def _detect_drift(self, old: dict, current: dict) -> list[dict]:
        """Compare snapshots and flag significant changes."""
        drifts = []

        if old.get("count", 0) < 10 or current.get("count", 0) < 10:
            return [{"metric": "sample_size", "severity": "info",
                     "message": f"Insufficient data for drift detection ({old['count']} -> {current['count']})"}]

        # ELG mean drift
        old_mean = old.get("elg_mean")
        cur_mean = current.get("elg_mean")
        if old_mean and cur_mean:
            delta = cur_mean - old_mean
            if abs(delta) > 0.03:
                drifts.append({
                    "metric": "elg_mean",
                    "severity": "warning" if abs(delta) > 0.05 else "info",
                    "delta": round(delta, 4),
                    "old": old_mean,
                    "current": cur_mean,
                    "message": f"ELG mean shifted {delta:+.4f} ({old_mean:.4f} -> {cur_mean:.4f})",
                })

        # Per-strategy drift
        old_strats = old.get("strategy_elg", {})
        cur_strats = current.get("strategy_elg", {})

        for s in STRATEGIES:
            old_s = old_strats.get(s, {})
            cur_s = cur_strats.get(s, {})
            old_m = old_s.get("mean")
            cur_m = cur_s.get("mean")
            if old_m and cur_m and old_s.get("count", 0) >= 5 and cur_s.get("count", 0) >= 5:
                delta = cur_m - old_m
                if abs(delta) > 0.05:
                    drifts.append({
                        "metric": f"strategy_elg.{s}",
                        "severity": "warning" if abs(delta) > 0.08 else "info",
                        "delta": round(delta, 4),
                        "old": old_m,
                        "current": cur_m,
                        "message": f"{s} ELG shifted {delta:+.4f} ({old_m:.4f} -> {cur_m:.4f})",
                    })

        # Strategy ranking drift
        old_ranking = sorted(
            [(s, v["mean"]) for s, v in old_strats.items() if v.get("count", 0) >= 5],
            key=lambda x: -x[1],
        )
        cur_ranking = sorted(
            [(s, v["mean"]) for s, v in cur_strats.items() if v.get("count", 0) >= 5],
            key=lambda x: -x[1],
        )
        old_top = [s for s, _ in old_ranking[:3]]
        cur_top = [s for s, _ in cur_ranking[:3]]
        if old_top and cur_top and old_top != cur_top:
            drifts.append({
                "metric": "strategy_ranking",
                "severity": "info",
                "old_top3": old_top,
                "current_top3": cur_top,
                "message": f"Top 3 strategies changed: {old_top} -> {cur_top}",
            })

        return drifts

    def status(self) -> dict:
        """Quick health check of drift monitor."""
        result = self.compute_drift()
        warnings = [d for d in result["drifts"] if d["severity"] == "warning"]
        return {
            "snapshot_count": result["current"]["count"],
            "drift_count": result["drift_count"],
            "warnings": len(warnings),
            "has_drift": len(warnings) > 0,
        }
