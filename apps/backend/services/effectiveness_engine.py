"""Phase 8.6 — Learning Effectiveness Engine

Measures whether teaching interventions actually improve learning outcomes.

Core metric: Expected Learning Gain (ELG)
  ELG = 0.45 * mastery_gain + 0.33 * retention_gain + 0.22 * quiz_gain

(v2: velocity_gain removed per 8.96B.1 weight audit — contributed 0% variance)

This is the foundation for:
  8.7 Outcome Analytics
  8.8 Experiment Platform
  10.1 Tool-Using Teaching Agent
"""
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict
import math

from database import SessionLocal
from models import (
    MasteryRecord, LearningTrajectory, LearningIntervention,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

# ELG Weights (v2: velocity removed per 8.96B.1 weight audit)
W_MASTERY = 0.45
W_RETENTION = 0.33
W_QUIZ = 0.22
W_VELOCITY = 0.0  # stored as diagnostic, not used in score


class EffectivenessEngine:
    """Records interventions, computes outcomes, and answers effectiveness questions."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ════════════════════════════════════════════════════════════
    # Recording
    # ════════════════════════════════════════════════════════════

    def record_intervention(
        self,
        student_id: str,
        concept_id: str,
        intervention_type: str,
        intervention_source: str = "planner",
    ) -> dict:
        """Record the start of an intervention with pre-state snapshot."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        # Capture pre-state
        pre_mastery = self._get_mastery(sid, cid)
        pre_forgetting_risk = self._get_forgetting_risk(sid, cid)
        pre_velocity = self._get_velocity(sid, cid)

        intervention = LearningIntervention(
            id=uuid.uuid4(),
            student_id=sid,
            concept_id=cid,
            intervention_type=intervention_type,
            intervention_source=intervention_source,
            started_at=datetime.now(timezone.utc),
            pre_mastery=pre_mastery,
            pre_forgetting_risk=pre_forgetting_risk,
            pre_velocity=pre_velocity,
        )
        self.db.add(intervention)
        self.db.commit()

        return {
            "id": str(intervention.id),
            "student_id": student_id,
            "concept_id": concept_id,
            "intervention_type": intervention_type,
            "pre_mastery": pre_mastery,
            "pre_forgetting_risk": pre_forgetting_risk,
            "pre_velocity": pre_velocity,
        }

    def complete_intervention(
        self,
        intervention_id: str,
        quiz_accuracy_gain: Optional[float] = None,
        session_id: Optional[str] = None,
        lesson_id: Optional[str] = None,
        quiz_id: Optional[str] = None,
    ) -> dict:
        """Complete an intervention: capture post-state and compute ELG.

        Idempotent guard: returns error if already completed to prevent
        downstream corruption of ELG, rankings, experiments, and policies.
        """
        iid = uuid.UUID(intervention_id)
        intervention = self.db.query(LearningIntervention).filter(
            LearningIntervention.id == iid
        ).first()
        if not intervention:
            return {"error": "Intervention not found"}
        if intervention.completed_at is not None:
            return {"error": "Intervention already completed", "id": intervention_id}

        # Capture post-state
        post_mastery = self._get_mastery(intervention.student_id, intervention.concept_id)
        post_forgetting_risk = self._get_forgetting_risk(
            intervention.student_id, intervention.concept_id
        )
        post_velocity = self._get_velocity(intervention.student_id, intervention.concept_id)

        intervention.post_mastery = post_mastery
        intervention.post_forgetting_risk = post_forgetting_risk
        intervention.post_velocity = post_velocity
        intervention.completed_at = datetime.now(timezone.utc)
        intervention.quiz_accuracy_gain = quiz_accuracy_gain
        if session_id:
            intervention.session_id = session_id
        if lesson_id:
            intervention.lesson_id = lesson_id
        if quiz_id:
            intervention.quiz_id = quiz_id

        # Compute ELG
        elg_result = self._compute_elg(
            pre_mastery=intervention.pre_mastery,
            post_mastery=post_mastery,
            pre_risk=intervention.pre_forgetting_risk,
            post_risk=post_forgetting_risk,
            pre_velocity=intervention.pre_velocity,
            post_velocity=post_velocity,
            quiz_gain=quiz_accuracy_gain or 0.0,
        )

        intervention.success_score = elg_result["normalized"]
        intervention.raw_elg = elg_result["raw"]
        intervention.elg_component_mastery = elg_result["component_mastery"]
        intervention.elg_component_retention = elg_result["component_retention"]
        intervention.elg_component_velocity = elg_result["component_velocity"]
        intervention.elg_component_quiz = elg_result["component_quiz"]

        self.db.commit()

        return {
            "ok": True,
            "id": intervention_id,
            "success_score": intervention.success_score,
            "raw_elg": elg_result["raw"],
            "components": {
                "mastery": elg_result["component_mastery"],
                "retention": elg_result["component_retention"],
                "velocity": elg_result["component_velocity"],
                "quiz": elg_result["component_quiz"],
            },
            "mastery_gain": round(post_mastery - intervention.pre_mastery, 4),
            "retention_gain": round(-(post_forgetting_risk - intervention.pre_forgetting_risk), 4),
            "velocity_gain": round(post_velocity - intervention.pre_velocity, 4),
            "quiz_gain": quiz_accuracy_gain,
        }

    def _compute_elg(
        self,
        pre_mastery: float,
        post_mastery: float,
        pre_risk: float,
        post_risk: float,
        pre_velocity: float,
        post_velocity: float,
        quiz_gain: float,
        calibration_min: float = -0.1,
        calibration_max: float = 0.5,
    ) -> dict:
        """Compute Expected Learning Gain with full component breakdown.

        Normalization uses a fixed educational range [calibration_min, calibration_max]
        centered on zero. This is stable across time and datasets (unlike min/max scaling).

        Args:
            calibration_min: raw ELG value mapped to 0.0 (default -0.3)
            calibration_max: raw ELG value mapped to 1.0 (default +0.3)

        Returns dict with raw, normalized, and component values.
        """
        mastery_gain = post_mastery - pre_mastery
        retention_gain = -(post_risk - pre_risk)
        velocity_gain = post_velocity - pre_velocity

        comp_mastery = W_MASTERY * mastery_gain
        comp_retention = W_RETENTION * retention_gain
        comp_velocity = 0.0  # stored for diagnostics, excluded from ELG
        comp_quiz = W_QUIZ * quiz_gain

        raw = comp_mastery + comp_retention + comp_quiz

        # Fixed-range calibration: raw in [calibration_min, calibration_max] -> [0, 1]
        cal_range = calibration_max - calibration_min
        if cal_range <= 0:
            cal_range = 0.6
        normalized = (raw - calibration_min) / cal_range
        normalized = max(0.0, min(1.0, normalized))

        return {
            "raw": round(raw, 6),
            "normalized": round(normalized, 4),
            "calibration_min": calibration_min,
            "calibration_max": calibration_max,
            "component_mastery": round(comp_mastery, 6),
            "component_retention": round(comp_retention, 6),
            "component_velocity": 0.0,  # diagnostic only
            "component_quiz": round(comp_quiz, 6),
            "mastery_gain": round(mastery_gain, 6),
            "retention_gain": round(retention_gain, 6),
            "velocity_gain": round(velocity_gain, 6),
        }

    # ════════════════════════════════════════════════════════════
    # State Helpers
    # ════════════════════════════════════════════════════════════

    def _get_mastery(self, student_id, concept_id) -> float:
        rec = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.concept_id == concept_id,
        ).first()
        return rec.score if rec else 0.0

    def _get_forgetting_risk(self, student_id, concept_id) -> float:
        rec = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.concept_id == concept_id,
        ).first()
        return rec.forgetting_risk if rec and rec.forgetting_risk is not None else 1.0

    def _get_velocity(self, student_id, concept_id) -> float:
        traj = self.db.query(LearningTrajectory).filter(
            LearningTrajectory.student_id == student_id,
            LearningTrajectory.concept_id == concept_id,
        ).first()
        return traj.velocity_30d if traj else 0.0

    # ════════════════════════════════════════════════════════════
    # Effectiveness Queries
    # ════════════════════════════════════════════════════════════

    def compute_effectiveness(self, intervention_type: Optional[str] = None) -> dict:
        """Aggregate ELG across all interventions, optionally filtered by type."""
        q = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None)
        )
        if intervention_type:
            q = q.filter(LearningIntervention.intervention_type == intervention_type)

        interventions = q.all()
        if not interventions:
            return {"avg_elg": 0.0, "count": 0}

        avg_elg = sum(i.success_score for i in interventions) / len(interventions)
        return {
            "avg_elg": round(avg_elg, 4),
            "count": len(interventions),
            "intervention_type": intervention_type or "all",
        }

    def compute_by_student(self, student_id: str) -> dict:
        """Per-student effectiveness across all intervention types."""
        sid = uuid.UUID(student_id)
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.student_id == sid,
            LearningIntervention.success_score.isnot(None),
        ).all()

        if not interventions:
            return {"student_id": student_id, "avg_elg": 0.0, "count": 0, "by_type": {}}

        by_type = defaultdict(list)
        for i in interventions:
            by_type[i.intervention_type].append(i.success_score)

        avg_elg = sum(i.success_score for i in interventions) / len(interventions)
        type_summary = {
            t: {
                "avg_elg": round(sum(scores) / len(scores), 4),
                "count": len(scores),
            }
            for t, scores in by_type.items()
        }

        # Find best intervention type
        best_type = max(type_summary, key=lambda t: type_summary[t]["avg_elg"])

        return {
            "student_id": student_id,
            "avg_elg": round(avg_elg, 4),
            "count": len(interventions),
            "best_intervention": best_type,
            "by_type": type_summary,
        }

    def compute_by_concept(self, concept_id: str) -> dict:
        """Per-concept effectiveness across all students and intervention types."""
        cid = uuid.UUID(concept_id)
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.concept_id == cid,
            LearningIntervention.success_score.isnot(None),
        ).all()

        if not interventions:
            return {"concept_id": concept_id, "avg_elg": 0.0, "count": 0, "by_type": {}}

        by_type = defaultdict(list)
        for i in interventions:
            by_type[i.intervention_type].append(i.success_score)

        avg_elg = sum(i.success_score for i in interventions) / len(interventions)
        type_summary = {
            t: {
                "avg_elg": round(sum(scores) / len(scores), 4),
                "count": len(scores),
            }
            for t, scores in by_type.items()
        }

        best_type = max(type_summary, key=lambda t: type_summary[t]["avg_elg"])

        return {
            "concept_id": concept_id,
            "avg_elg": round(avg_elg, 4),
            "count": len(interventions),
            "best_intervention": best_type,
            "by_type": type_summary,
        }

    def compute_by_strategy(self, intervention_type: str) -> dict:
        """Effectiveness of a specific intervention type across all students/concepts."""
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.intervention_type == intervention_type,
            LearningIntervention.success_score.isnot(None),
        ).all()

        if not interventions:
            return {"intervention_type": intervention_type, "avg_elg": 0.0, "count": 0}

        scores = [i.success_score for i in interventions]
        mastery_gains = [
            (i.post_mastery if i.post_mastery is not None else i.pre_mastery) - i.pre_mastery
            for i in interventions
            if i.post_mastery is not None
        ]
        retention_gains = [
            -((i.post_forgetting_risk if i.post_forgetting_risk is not None else i.pre_forgetting_risk) - i.pre_forgetting_risk)
            for i in interventions
            if i.post_forgetting_risk is not None
        ]

        return {
            "intervention_type": intervention_type,
            "avg_elg": round(sum(scores) / len(scores), 4),
            "count": len(interventions),
            "avg_mastery_gain": round(sum(mastery_gains) / len(mastery_gains), 4) if mastery_gains else 0,
            "avg_retention_gain": round(sum(retention_gains) / len(retention_gains), 4) if retention_gains else 0,
            "distribution": {
                "high": sum(1 for s in scores if s >= 0.7),
                "medium": sum(1 for s in scores if 0.4 <= s < 0.7),
                "low": sum(1 for s in scores if s < 0.4),
            },
        }

    def compute_by_source(self, intervention_source: str) -> dict:
        """Effectiveness of a specific intervention source."""
        interventions = self.db.query(LearningIntervention).filter(
            LearningIntervention.intervention_source == intervention_source,
            LearningIntervention.success_score.isnot(None),
        ).all()

        if not interventions:
            return {"intervention_source": intervention_source, "avg_elg": 0.0, "count": 0}

        scores = [i.success_score for i in interventions]
        return {
            "intervention_source": intervention_source,
            "avg_elg": round(sum(scores) / len(scores), 4),
            "count": len(interventions),
            "by_type": self._type_breakdown(interventions),
        }

    def _type_breakdown(self, interventions: list) -> dict:
        by_type = defaultdict(list)
        for i in interventions:
            by_type[i.intervention_type].append(i.success_score)
        return {
            t: {
                "avg_elg": round(sum(s) / len(s), 4),
                "count": len(s),
            }
            for t, s in by_type.items()
        }

    # ════════════════════════════════════════════════════════════
    # Phase 8.96B — ELG Calibration Diagnostics
    # ════════════════════════════════════════════════════════════

    def elg_diagnostics(self) -> dict:
        """Analyze ELG component variance to identify compression sources."""
        completed = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None),
            LearningIntervention.raw_elg.isnot(None),
        ).all()

        total = len(completed)
        if not total:
            return {"count": 0, "message": "No ELG data with raw components found"}

        def percentile(data, p):
            sorted_d = sorted(data)
            k = (len(sorted_d) - 1) * p
            f = math.floor(k)
            c = math.ceil(k)
            if f == c:
                return sorted_d[int(k)]
            return sorted_d[f] * (c - k) + sorted_d[c] * (k - f)

        fields = [
            ("success_score", lambda i: i.success_score),
            ("raw_elg", lambda i: i.raw_elg),
            ("mastery_gain", lambda i: (i.post_mastery if i.post_mastery is not None else i.pre_mastery) - i.pre_mastery),
            ("retention_gain", lambda i: -((i.post_forgetting_risk if i.post_forgetting_risk is not None else i.pre_forgetting_risk) - i.pre_forgetting_risk)),
            ("velocity_gain", lambda i: (i.post_velocity if i.post_velocity is not None else 0) - (i.pre_velocity if i.pre_velocity is not None else 0)),
        ]

        components = {
            "elg_component_mastery": lambda i: i.elg_component_mastery or 0,
            "elg_component_retention": lambda i: i.elg_component_retention or 0,
            "elg_component_velocity": lambda i: i.elg_component_velocity or 0,
            "elg_component_quiz": lambda i: i.elg_component_quiz or 0,
        }

        diagnostics = {}
        for label, extractor in fields:
            values = [extractor(i) for i in completed]
            mean = sum(values) / len(values)
            variance = sum((v - mean) ** 2 for v in values) / len(values)
            diagnostics[label] = {
                "mean": round(mean, 6),
                "std": round(math.sqrt(variance), 6),
                "variance": round(variance, 8),
                "p10": round(percentile(values, 0.1), 6),
                "p50": round(percentile(values, 0.5), 6),
                "p90": round(percentile(values, 0.9), 6),
                "spread_p90_p10": round(percentile(values, 0.9) - percentile(values, 0.1), 6),
                "min": round(min(values), 6),
                "max": round(max(values), 6),
            }

        component_diagnostics = {}
        for label, extractor in components.items():
            values = [extractor(i) for i in completed]
            variance = sum((v - sum(values)/len(values)) ** 2 for v in values) / len(values)
            component_diagnostics[label.replace("elg_component_", "")] = {
                "mean": round(sum(values) / len(values), 6),
                "variance": round(variance, 8),
                "std": round(math.sqrt(variance), 6),
            }

        # Weight contribution analysis
        total_variance = sum(
            component_diagnostics[c]["variance"]
            for c in ["mastery", "retention", "velocity", "quiz"]
        )
        variance_shares = {}
        if total_variance > 0:
            for c in ["mastery", "retention", "velocity", "quiz"]:
                variance_shares[c] = round(component_diagnostics[c]["variance"] / total_variance * 100, 2)

        weight_audit = self._weight_audit(variance_shares)

        return {
            "count": total,
            "distributions": diagnostics,
            "component_variance": component_diagnostics,
            "variance_share_pct": variance_shares,
            "flattening_signature": self._flattening_signature(diagnostics, total_variance),
            "weight_audit": weight_audit,
        }

    def _weight_audit(self, variance_shares: dict) -> dict:
        """Audit whether each ELG component weight is justified by its variance contribution."""
        nominal_weights = {
            "mastery": 0.45,
            "retention": 0.33,
            "velocity": 0.0,
            "quiz": 0.22,
        }
        audit = {}
        for comp in ["mastery", "retention", "velocity", "quiz"]:
            share = variance_shares.get(comp, 0)
            nominal = nominal_weights[comp]
            effective_ratio = share / (nominal * 100) if nominal > 0 else 0

            if share < 2.0:
                recommendation = "DROP — contributes negligible variance"
            elif effective_ratio < 0.5:
                recommendation = f"OVERWEIGHTED — effective contribution ({share:.1f}%) is far below nominal weight ({nominal*100:.0f}%)"
            elif effective_ratio > 2.0:
                recommendation = f"UNDERWEIGHTED — effective contribution ({share:.1f}%) exceeds nominal weight ({nominal*100:.0f}%)"
            else:
                recommendation = "OK — contribution matches nominal weight"

            audit[comp] = {
                "nominal_weight": nominal,
                "effective_variance_share_pct": round(share, 2),
                "effective_vs_nominal_ratio": round(effective_ratio, 3),
                "recommendation": recommendation,
            }
        return audit

    def _flattening_signature(self, diagnostics: dict, total_variance: float) -> dict:
        """Identify which component is compressing ELG."""
        sig = {"primary_culprit": None, "reason": None}
        elg_std = diagnostics.get("success_score", {}).get("std", 0)
        raw_std = diagnostics.get("raw_elg", {}).get("std", 0)
        mg_std = diagnostics.get("mastery_gain", {}).get("std", 0)
        rg_std = diagnostics.get("retention_gain", {}).get("std", 0)
        vg_std = diagnostics.get("velocity_gain", {}).get("std", 0)

        if elg_std < 0.05 and raw_std < 0.2:
            sig["reason"] = "All components near-zero variance — interventions genuinely have similar outcomes"
            sig["primary_culprit"] = "none"
        elif elg_std < 0.05 and raw_std > 0.2:
            sig["reason"] = "Raw ELG has variance but normalization compresses — consider wider normalization range"
            sig["primary_culprit"] = "normalization"
        elif mg_std < 0.03:
            sig["primary_culprit"] = "mastery_gain"
            sig["reason"] = "Mastery gain variance is too low — per-intervention mastery delta is tiny"
        elif rg_std < 0.03:
            sig["primary_culprit"] = "retention_gain"
            sig["reason"] = "Retention gain variance is too low — forgetting risk barely changes per intervention"
        else:
            sig["reason"] = "Spread is distributed across components — formula adjustment needed"
            sig["primary_culprit"] = "formula"

        sig["elg_spread_p90_p10"] = diagnostics.get("success_score", {}).get("spread_p90_p10", 0)
        sig["velocity_std"] = round(vg_std, 4)
        sig["velocity_contributes_signal"] = vg_std > 0.01
        return sig

    # ════════════════════════════════════════════════════════════
    # Dashboard
    # ════════════════════════════════════════════════════════════

    def dashboard(self) -> dict:
        """System-wide effectiveness overview."""
        completed = self.db.query(LearningIntervention).filter(
            LearningIntervention.success_score.isnot(None)
        ).all()

        total = len(completed)
        if not total:
            return {
                "total_interventions": 0,
                "completed": 0,
                "avg_elg": 0,
                "message": "No effectiveness data yet. Start recording interventions.",
            }

        # Overall ELG
        avg_elg = sum(i.success_score for i in completed) / total

        # By type
        by_type = defaultdict(list)
        for i in completed:
            by_type[i.intervention_type].append(i.success_score)

        type_ranking = sorted(
            [
                {
                    "type": t,
                    "avg_elg": round(sum(s) / len(s), 4),
                    "count": len(s),
                }
                for t, s in by_type.items()
            ],
            key=lambda x: x["avg_elg"],
            reverse=True,
        )

        # By source
        by_source = defaultdict(list)
        for i in completed:
            by_source[i.intervention_source].append(i.success_score)

        source_ranking = sorted(
            [
                {
                    "source": s,
                    "avg_elg": round(sum(v) / len(v), 4),
                    "count": len(v),
                }
                for s, v in by_source.items()
            ],
            key=lambda x: x["avg_elg"],
            reverse=True,
        )

        # Active (started but not completed)
        active = self.db.query(LearningIntervention).filter(
            LearningIntervention.completed_at.is_(None)
        ).count()

        # Best and worst performing types
        best_type = type_ranking[0] if type_ranking else None
        worst_type = type_ranking[-1] if len(type_ranking) > 1 else None

        return {
            "total_interventions": self.db.query(sa_func.count(LearningIntervention.id)).scalar() or 0,
            "completed": total,
            "active": active,
            "avg_elg": round(avg_elg, 4),
            "type_ranking": type_ranking,
            "source_ranking": source_ranking,
            "best_intervention_type": best_type,
            "worst_intervention_type": worst_type,
        }

    def list_interventions(
        self,
        student_id: Optional[str] = None,
        concept_id: Optional[str] = None,
        intervention_type: Optional[str] = None,
        limit: int = 50,
    ) -> list:
        """List interventions with optional filters."""
        q = self.db.query(LearningIntervention)
        if student_id:
            q = q.filter(LearningIntervention.student_id == uuid.UUID(student_id))
        if concept_id:
            q = q.filter(LearningIntervention.concept_id == uuid.UUID(concept_id))
        if intervention_type:
            q = q.filter(LearningIntervention.intervention_type == intervention_type)

        interventions = q.order_by(
            LearningIntervention.started_at.desc()
        ).limit(limit).all()

        return [
            {
                "id": str(i.id),
                "student_id": str(i.student_id),
                "concept_id": str(i.concept_id),
                "intervention_type": i.intervention_type,
                "intervention_source": i.intervention_source,
                "started_at": i.started_at.isoformat() if i.started_at else None,
                "completed_at": i.completed_at.isoformat() if i.completed_at else None,
                "pre_mastery": i.pre_mastery,
                "post_mastery": i.post_mastery,
                "success_score": i.success_score,
                "session_id": i.session_id,
            }
            for i in interventions
        ]
