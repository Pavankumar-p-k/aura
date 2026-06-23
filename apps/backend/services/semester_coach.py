"""Phase 8.5 — Autonomous Semester Coach

Proactive daily coaching that observes student state, predicts risk,
generates plans, monitors adherence, and issues interventions.

The central nervous system of AURA's autonomous capability.
"""
import uuid, logging
from datetime import datetime, timezone, timedelta
from typing import Optional, List

from database import SessionLocal
from models import (
    Student, MasteryRecord, Concept, Subject,
    DailyLearningPlan, DailyLearningTask,
    SemesterCoachState, CoachIntervention,
    TeachingReflection,
)
from sqlalchemy import func as sa_func
from services.long_term_model import LongTermModel
from services.daily_planner import DailyPlanner

logger = logging.getLogger(__name__)

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"

RISK_MASTERY_THRESHOLD = 0.3
RISK_VELOCITY_THRESHOLD = -0.02
RISK_FORGETTING_THRESHOLD = 0.6
MISSED_DAY_THRESHOLD = 3


class SemesterCoach:
    """Autonomous semester coach — observe, predict, plan, monitor, intervene."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Daily check-in ────────────────────────────────────────

    def daily_checkin(self, student_id: str = DEFAULT_STUDENT,
                      subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Full morning check-in: observe state, update risk, create plan."""
        sid = uuid.UUID(student_id)
        subid = uuid.UUID(subject_id)

        # 1. Observe current state ──────────────────────────────
        state = self._observe_state(sid, subid)

        # 2. Update risk assessment ─────────────────────────────
        coach_state = self._update_risk(sid, state)

        # 3. Generate daily plan ────────────────────────────────
        planner = DailyPlanner()
        try:
            plan = planner.generate_today(student_id, subject_id)
        finally:
            planner.close()

        # 4. Check for interventions ────────────────────────────
        interventions = self._check_interventions(sid, coach_state, state)

        # 5. Update coach state ─────────────────────────────────
        coach_state.last_checkin = datetime.now(timezone.utc)
        if state.get("has_sessions_today", False):
            coach_state.streak_days = (coach_state.streak_days or 0) + 1
            coach_state.consecutive_missed_days = 0
        else:
            coach_state.consecutive_missed_days = (
                coach_state.consecutive_missed_days or 0
            ) + 1
        self.db.commit()

        return {
            "state": state,
            "at_risk": coach_state.at_risk,
            "risk_factors": coach_state.risk_factors,
            "streak_days": coach_state.streak_days,
            "plan": plan if "error" not in plan else None,
            "interventions": interventions,
        }

    def _observe_state(self, student_id, subject_id) -> dict:
        """Gather all signals about student state."""
        state = {
            "student_id": str(student_id),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        # Mastery across all concepts
        mastery_records = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id
        ).all()

        concept_count = len(mastery_records)
        if concept_count == 0:
            state["avg_mastery"] = 0.0
            state["avg_forgetting_risk"] = 0.0
            state["low_mastery_count"] = 0
            state["high_forgetting_count"] = 0
        else:
            avg_mastery = sum(r.score or 0 for r in mastery_records) / concept_count
            avg_forgetting = sum(r.forgetting_risk or 0 for r in mastery_records) / concept_count
            low_mastery = sum(1 for r in mastery_records if (r.score or 0) < RISK_MASTERY_THRESHOLD)
            high_forgetting = sum(
                1 for r in mastery_records if (r.forgetting_risk or 0) > RISK_FORGETTING_THRESHOLD
            )
            state["avg_mastery"] = round(avg_mastery, 4)
            state["avg_forgetting_risk"] = round(avg_forgetting, 4)
            state["low_mastery_count"] = low_mastery
            state["high_forgetting_count"] = high_forgetting

        # Has the student studied today?
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        sessions_today = self.db.query(TeachingReflection).filter(
            TeachingReflection.student_id == student_id,
            TeachingReflection.created_at >= today_start,
        ).count()
        state["has_sessions_today"] = sessions_today > 0
        state["sessions_today"] = sessions_today

        # Velocity trends from LTM
        ltm = LongTermModel()
        try:
            overview = ltm.student_overview(str(student_id), str(subject_id))
            if "error" not in overview:
                state["overview"] = {
                    "avg_velocity_30d": overview.get("avg_velocity_30d"),
                    "at_risk_concepts": overview.get("at_risk_concepts"),
                    "accelerating_concepts": overview.get("accelerating_concepts"),
                }
                if overview.get("at_risk_concept_count", 0) > 0:
                    state["at_risk_concepts"] = overview.get("at_risk_concepts", [])
        finally:
            ltm.close()

        return state

    def _update_risk(self, student_id, state) -> SemesterCoachState:
        """Update or create the student's coach state and risk assessment."""
        coach = self.db.query(SemesterCoachState).filter(
            SemesterCoachState.student_id == student_id
        ).first()

        if not coach:
            coach = SemesterCoachState(
                id=uuid.uuid4(),
                student_id=student_id,
            )
            self.db.add(coach)
            self.db.flush()

        # Determine risk factors
        risk_factors = []

        if state.get("low_mastery_count", 0) > 5:
            risk_factors.append("many_low_mastery_concepts")
        if state.get("avg_forgetting_risk", 0) > RISK_FORGETTING_THRESHOLD:
            risk_factors.append("high_forgetting_risk")
        if state.get("at_risk_concepts"):
            risk_factors.append("negative_velocity_trend")
        if (coach.consecutive_missed_days or 0) >= MISSED_DAY_THRESHOLD:
            risk_factors.append("missed_multiple_days")

        coach.at_risk = len(risk_factors) > 0
        coach.risk_factors = risk_factors

        return coach

    def _check_interventions(self, student_id, coach_state, state) -> list:
        """Check if any interventions are needed."""
        interventions = []
        now = datetime.now(timezone.utc)

        # ── Missed days alert ──────────────────────────────────
        if (coach_state.consecutive_missed_days or 0) >= MISSED_DAY_THRESHOLD:
            latest = self.db.query(CoachIntervention).filter(
                CoachIntervention.student_id == student_id,
                CoachIntervention.intervention_type == "missed_sessions",
            ).order_by(CoachIntervention.created_at.desc()).first()

            if not latest or (now - latest.created_at).days >= 1:
                interventions.append(self._create_intervention(
                    student_id, "missed_sessions", "warning",
                    "Missed Study Sessions",
                    f"You haven't studied in {coach_state.consecutive_missed_days} days. "
                    "Your forgetting risk is increasing. Try a 10-minute review session to restart.",
                    actionable=True,
                ))

        # ── Low mastery alert ──────────────────────────────────
        if state.get("low_mastery_count", 0) > 8:
            latest = self.db.query(CoachIntervention).filter(
                CoachIntervention.student_id == student_id,
                CoachIntervention.intervention_type == "falling_behind",
            ).order_by(CoachIntervention.created_at.desc()).first()

            if not latest or (now - latest.created_at).days >= 3:
                interventions.append(self._create_intervention(
                    student_id, "falling_behind", "critical",
                    "Falling Behind",
                    f"You have {state['low_mastery_count']} concepts below mastery threshold. "
                    "Focus on your daily plan and consider reviewing weak areas first.",
                    actionable=True,
                ))

        # ── Achievement alert ──────────────────────────────────
        if (coach_state.streak_days or 0) > 0 and (coach_state.streak_days or 0) % 5 == 0:
            latest = self.db.query(CoachIntervention).filter(
                CoachIntervention.student_id == student_id,
                CoachIntervention.intervention_type == "achievement",
            ).order_by(CoachIntervention.created_at.desc()).first()

            if not latest or (now - latest.created_at).days >= 1:
                interventions.append(self._create_intervention(
                    student_id, "achievement", "info",
                    f"{coach_state.streak_days}-Day Streak!",
                    f"Amazing consistency — {coach_state.streak_days} days in a row! "
                    "Your dedication is building long-term retention.",
                ))

        return interventions

    def _create_intervention(self, student_id, intervention_type, severity,
                              title, message, actionable=False) -> dict:
        intervention = CoachIntervention(
            id=uuid.uuid4(),
            student_id=uuid.UUID(student_id),
            intervention_type=intervention_type,
            severity=severity,
            title=title,
            message=message,
            actionable=actionable,
        )
        self.db.add(intervention)

        coach = self.db.query(SemesterCoachState).filter(
            SemesterCoachState.student_id == uuid.UUID(student_id)
        ).first()
        if coach:
            coach.intervention_count = (coach.intervention_count or 0) + 1
            coach.last_intervention_at = datetime.now(timezone.utc)
        self.db.commit()

        return {
            "id": str(intervention.id),
            "type": intervention_type,
            "severity": severity,
            "title": title,
            "message": message,
            "actionable": actionable,
        }

    # ── Semester overview ─────────────────────────────────────

    def semester_overview(self, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Dashboard view of all students' semester progress."""
        subid = uuid.UUID(subject_id)
        students = self.db.query(Student).all()
        subject = self.db.query(Subject).filter(Subject.id == subid).first()

        student_states = []
        at_risk_count = 0
        total_streak = 0

        for student in students:
            state = self.db.query(SemesterCoachState).filter(
                SemesterCoachState.student_id == student.id
            ).first()
            ltm = LongTermModel()
            try:
                overview = ltm.student_overview(str(student.id), str(subject_id))
            except Exception:
                overview = {}
            finally:
                ltm.close()

            mastery_records = self.db.query(MasteryRecord).filter(
                MasteryRecord.student_id == student.id
            ).all()
            avg_mastery = sum(r.score or 0 for r in mastery_records) / max(len(mastery_records), 1)

            is_at_risk = state.at_risk if state else False
            if is_at_risk:
                at_risk_count += 1
            total_streak += state.streak_days if state else 0

            student_states.append({
                "student_id": str(student.id),
                "name": student.name,
                "at_risk": is_at_risk,
                "risk_factors": state.risk_factors if state else [],
                "streak_days": state.streak_days if state else 0,
                "avg_mastery": round(avg_mastery, 4),
                "intervention_count": state.intervention_count if state else 0,
                "overview": overview if "error" not in overview else {},
            })

        student_states.sort(key=lambda s: s["avg_mastery"])

        return {
            "subject": subject.name if subject else "Unknown",
            "total_students": len(students),
            "at_risk_students": at_risk_count,
            "avg_streak": round(total_streak / max(len(students), 1), 1),
            "students": student_states,
        }

    def get_interventions(self, student_id: str, limit: int = 20) -> list:
        sid = uuid.UUID(student_id)
        interventions = self.db.query(CoachIntervention).filter(
            CoachIntervention.student_id == sid
        ).order_by(CoachIntervention.created_at.desc()).limit(limit).all()

        return [{
            "id": str(i.id),
            "type": i.intervention_type,
            "severity": i.severity,
            "title": i.title,
            "message": i.message,
            "actionable": i.actionable,
            "acked": i.acked,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        } for i in interventions]

    def ack_intervention(self, intervention_id: str):
        iid = uuid.UUID(intervention_id)
        intervention = self.db.query(CoachIntervention).filter(
            CoachIntervention.id == iid
        ).first()
        if intervention:
            intervention.acked = True
            intervention.acked_at = datetime.now(timezone.utc)
            self.db.commit()
            return {"ok": True}
        return {"error": "Intervention not found"}
