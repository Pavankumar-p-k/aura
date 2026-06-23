"""Phase 8.96 — Learning Data Warehouse

ETL pipeline that transforms operational data into an analytics-ready dimensional model.

Source tables → Warehouse tables:
  LearningIntervention  → FactIntervention
  ExperimentAssignment  → FactExperimentAssignment
  LearningPolicy        → FactPolicyDecision
  Student, Concept      → DimStudent, DimConcept

Enables cross-dimensional queries:
  "Show me ELG by strategy for beginner students on Paging"
  "Which policy type has the lowest calibration error?"
  "What is the average mastery gain per experiment arm?"
"""
import uuid, logging
from datetime import datetime, timezone
from collections import defaultdict

from database import SessionLocal
from models import (
    LearningIntervention, ExperimentAssignment, LearningExperiment,
    LearningPolicy, Student, Concept,
    DimStudent, DimConcept, DimStrategy,
    FactIntervention, FactExperimentAssignment, FactPolicyDecision,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)


class LearningWarehouse:
    """ETL and query engine for the learning data warehouse."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    def refresh_all(self) -> dict:
        """Run full ETL pipeline (facts first to respect FK constraints)."""
        counts = {}
        # Delete facts first, then dimensions
        self.db.query(FactIntervention).delete()
        self.db.query(FactExperimentAssignment).delete()
        self.db.query(FactPolicyDecision).delete()
        self.db.query(DimStrategy).delete()
        self.db.query(DimConcept).delete()
        self.db.query(DimStudent).delete()
        self.db.commit()

        counts["dim_students"] = self._load_dim_students()
        counts["dim_concepts"] = self._load_dim_concepts()
        counts["dim_strategies"] = self._load_dim_strategies()
        counts["fact_interventions"] = self._load_fact_interventions()
        counts["fact_experiment_assignments"] = self._load_fact_experiments()
        counts["fact_policy_decisions"] = self._load_fact_policies()
        return {"ok": True, "loaded": counts}

    def _load_dim_students(self) -> int:
        for s in self.db.query(Student).all():
            self.db.add(DimStudent(id=s.id, name=s.name, degree=s.degree,
                                    semester=s.semester, created_at=s.created_at))
        self.db.commit()
        return self.db.query(DimStudent).count()

    def _load_dim_concepts(self) -> int:
        for c in self.db.query(Concept).all():
            self.db.add(DimConcept(id=c.id, name=c.name, subject_id=c.subject_id,
                                    difficulty=getattr(c, 'difficulty_score', None)))
        self.db.commit()
        return self.db.query(DimConcept).count()

    def _load_dim_strategies(self) -> int:
        pairs = self.db.query(
            LearningIntervention.intervention_type,
            LearningIntervention.intervention_source,
        ).filter(LearningIntervention.intervention_source.isnot(None)).distinct().all()

        known = {("teaching_session", "agent"), ("teaching_session", "planner"),
                 ("lesson", "planner"), ("lesson", "orchestrator"),
                 ("quiz", "planner"), ("quiz", "orchestrator"),
                 ("diagram", "planner"), ("review", "policy_engine"),
                 ("study", "planner"), ("revision_plan", "planner")}
        all_pairs = set((p[0], p[1]) for p in pairs) | known

        for itype, isrc in sorted(all_pairs):
            self.db.add(DimStrategy(id=uuid.uuid4(), intervention_type=itype,
                                     intervention_source=isrc))
        self.db.commit()
        return len(all_pairs)

    def _load_fact_interventions(self) -> int:
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None),
            LearningIntervention.post_mastery.isnot(None),
        ).all()

        for iv in interventions:
            mg = iv.post_mastery - iv.pre_mastery
            rg = -(iv.post_forgetting_risk - iv.pre_forgetting_risk) if iv.post_forgetting_risk else 0
            vg = (iv.post_velocity or 0) - (iv.pre_velocity or 0)

            strategy = self.db.query(DimStrategy).filter(
                DimStrategy.intervention_type == iv.intervention_type,
                DimStrategy.intervention_source == (iv.intervention_source or "unknown"),
            ).first()
            strategy_id = strategy.id if strategy else None

            cohort = "beginner" if iv.pre_mastery < 0.3 else "intermediate" if iv.pre_mastery < 0.6 else "advanced"
            duration = None
            if iv.started_at and iv.completed_at:
                duration = (iv.completed_at - iv.started_at).total_seconds() / 60.0

            pt = "experiment" if iv.intervention_source == "experiment" else \
                 "bayesian" if iv.intervention_source == "agent" else \
                 "rule" if iv.intervention_source == "policy_engine" else "unknown"

            self.db.add(FactIntervention(
                id=uuid.uuid4(), intervention_id=iv.id,
                student_id=iv.student_id, concept_id=iv.concept_id,
                strategy_id=strategy_id,
                intervention_type=iv.intervention_type, intervention_source=iv.intervention_source,
                policy_type=pt,
                pre_mastery=iv.pre_mastery, pre_forgetting_risk=iv.pre_forgetting_risk,
                pre_velocity=iv.pre_velocity,
                post_mastery=iv.post_mastery, post_forgetting_risk=iv.post_forgetting_risk,
                post_velocity=iv.post_velocity,
                mastery_gain=round(mg, 4), retention_gain=round(rg, 4),
                velocity_gain=round(vg, 6), quiz_accuracy_gain=iv.quiz_accuracy_gain,
                elg=iv.success_score, cohort=cohort,
                duration_minutes=round(duration, 2) if duration else None,
                started_at=iv.started_at, completed_at=iv.completed_at,
            ))
        self.db.commit()
        return len(interventions)

    def _load_fact_experiments(self) -> int:
        for a in self.db.query(ExperimentAssignment).filter(
                ExperimentAssignment.intervention_id.isnot(None)).all():
            exp = self.db.query(LearningExperiment).filter(
                LearningExperiment.id == a.experiment_id).first()
            iv = self.db.query(LearningIntervention).filter(
                LearningIntervention.id == a.intervention_id).first()
            elg = iv.success_score if iv else None
            mg = (iv.post_mastery - iv.pre_mastery) if iv and iv.post_mastery else None

            self.db.add(FactExperimentAssignment(
                id=uuid.uuid4(), experiment_id=a.experiment_id,
                assignment_id=a.id, student_id=a.student_id, concept_id=a.concept_id,
                arm=a.arm, experiment_name=exp.name if exp else "Unknown",
                intervention_type=a.intervention_type, elg=elg, mastery_gain=mg,
                assigned_at=a.assigned_at,
            ))
        self.db.commit()
        return self.db.query(FactExperimentAssignment).count()

    def _load_fact_policies(self) -> int:
        for p in self.db.query(LearningPolicy).filter(LearningPolicy.sample_count > 0).all():
            expected = p.avg_elg if p.avg_elg else 0.5
            actual = p.total_elg / p.sample_count if p.sample_count > 0 else 0
            self.db.add(FactPolicyDecision(
                id=uuid.uuid4(), policy_id=p.id,
                student_id=p.student_id, concept_id=p.concept_id,
                strategy=p.strategy, policy_type=p.policy_type or "bayesian",
                expected_elg=round(expected, 4), actual_elg=round(actual, 4),
                calibration_error=round(abs(expected - actual), 4),
                was_exploration=False, decided_at=p.last_updated,
            ))
        self.db.commit()
        return self.db.query(FactPolicyDecision).count()

    def query_interventions(self, student_id=None, concept_id=None,
                            intervention_type=None, cohort=None,
                            policy_type=None, min_elg=None, max_elg=None,
                            limit=100) -> list[dict]:
        q = self.db.query(FactIntervention)
        if student_id:
            q = q.filter(FactIntervention.student_id == uuid.UUID(student_id))
        if concept_id:
            q = q.filter(FactIntervention.concept_id == uuid.UUID(concept_id))
        if intervention_type:
            q = q.filter(FactIntervention.intervention_type == intervention_type)
        if cohort:
            q = q.filter(FactIntervention.cohort == cohort)
        if policy_type:
            q = q.filter(FactIntervention.policy_type == policy_type)
        if min_elg is not None:
            q = q.filter(FactIntervention.elg >= min_elg)
        if max_elg is not None:
            q = q.filter(FactIntervention.elg <= max_elg)

        return [
            {"id": str(f.id), "intervention_type": f.intervention_type,
             "policy_type": f.policy_type, "elg": f.elg,
             "mastery_gain": f.mastery_gain, "cohort": f.cohort,
             "pre_mastery": f.pre_mastery, "post_mastery": f.post_mastery,
             "duration_minutes": f.duration_minutes}
            for f in q.order_by(FactIntervention.created_at.desc()).limit(limit).all()
        ]

    def aggregate_by_dimension(self, dimension: str, metric: str = "elg") -> list[dict]:
        dim_col = getattr(FactIntervention, dimension, None)
        if not dim_col:
            return []
        metric_col = getattr(FactIntervention, metric, FactIntervention.elg)
        rows = self.db.query(
            dim_col, sa_func.count(FactIntervention.id), sa_func.avg(metric_col),
            sa_func.min(metric_col), sa_func.max(metric_col),
        ).group_by(dim_col).order_by(sa_func.avg(metric_col).desc()).all()
        return [
            {dimension: r[0], "count": r[1], f"avg_{metric}": round(float(r[2]), 4) if r[2] else 0,
             f"min_{metric}": round(float(r[3]), 4) if r[3] else 0,
             f"max_{metric}": round(float(r[4]), 4) if r[4] else 0}
            for r in rows
        ]

    def cross_dimension(self, dim1: str, dim2: str) -> list[dict]:
        d1 = getattr(FactIntervention, dim1, None)
        d2 = getattr(FactIntervention, dim2, None)
        if not d1 or not d2:
            return []
        rows = self.db.query(d1, d2, sa_func.avg(FactIntervention.elg),
                              sa_func.count(FactIntervention.id)).group_by(d1, d2).all()
        pivot = defaultdict(dict)
        for r in rows:
            pivot[r[0]][r[1]] = {"avg_elg": round(float(r[2]), 4) if r[2] else 0, "count": r[3]}
        result = []
        for key, subs in pivot.items():
            row = {dim1: key}
            for sk, sv in subs.items():
                row[f"{sk}_elg"] = sv["avg_elg"]
                row[f"{sk}_n"] = sv["count"]
            result.append(row)
        return result

    def experiment_arm_comparison(self, experiment_id=None) -> list[dict]:
        q = self.db.query(FactExperimentAssignment)
        if experiment_id:
            q = q.filter(FactExperimentAssignment.experiment_id == uuid.UUID(experiment_id))
        by_key = defaultdict(list)
        for f in q.all():
            by_key[(str(f.experiment_id), f.experiment_name, f.arm)].append(f.elg)
        results = []
        for (eid, ename, arm), elgs in by_key.items():
            clean = [e for e in elgs if e is not None]
            results.append({"experiment_id": eid, "experiment_name": ename, "arm": arm,
                            "count": len(clean),
                            "avg_elg": round(sum(clean)/len(clean), 4) if clean else 0})
        return sorted(results, key=lambda x: (x["experiment_id"], x["arm"]))

    def policy_calibration(self) -> list[dict]:
        rows = self.db.query(
            FactPolicyDecision.policy_type,
            sa_func.avg(FactPolicyDecision.calibration_error),
            sa_func.count(FactPolicyDecision.id),
            sa_func.avg(FactPolicyDecision.expected_elg),
            sa_func.avg(FactPolicyDecision.actual_elg),
        ).group_by(FactPolicyDecision.policy_type).all()
        return [{"policy_type": r[0], "avg_calibration_error": round(float(r[1]), 4) if r[1] else 0,
                 "count": r[2],
                 "avg_expected_elg": round(float(r[3]), 4) if r[3] else 0,
                 "avg_actual_elg": round(float(r[4]), 4) if r[4] else 0} for r in rows]

    def dashboard(self) -> dict:
        elg_s = self.db.query(sa_func.avg(FactIntervention.elg),
                              sa_func.min(FactIntervention.elg),
                              sa_func.max(FactIntervention.elg)).first()
        mg_s = self.db.query(sa_func.avg(FactIntervention.mastery_gain)).first()
        return {
            "warehouse_tables": {
                "dim_students": self.db.query(sa_func.count(DimStudent.id)).scalar() or 0,
                "dim_concepts": self.db.query(sa_func.count(DimConcept.id)).scalar() or 0,
                "dim_strategies": self.db.query(sa_func.count(DimStrategy.id)).scalar() or 0,
                "fact_interventions": self.db.query(sa_func.count(FactIntervention.id)).scalar() or 0,
                "fact_experiment_assignments": self.db.query(
                    sa_func.count(FactExperimentAssignment.id)).scalar() or 0,
                "fact_policy_decisions": self.db.query(
                    sa_func.count(FactPolicyDecision.id)).scalar() or 0,
            },
            "aggregates": {
                "avg_elg": round(float(elg_s[0]), 4) if elg_s and elg_s[0] else 0,
                "min_elg": round(float(elg_s[1]), 4) if elg_s and elg_s[1] else 0,
                "max_elg": round(float(elg_s[2]), 4) if elg_s and elg_s[2] else 0,
                "avg_mastery_gain": round(float(mg_s[0]), 4) if mg_s and mg_s[0] else 0,
            },
            "dimensions": {
                "by_cohort": self.aggregate_by_dimension("cohort"),
                "by_strategy": self.aggregate_by_dimension("intervention_type"),
                "by_policy": self.aggregate_by_dimension("policy_type"),
            },
        }
