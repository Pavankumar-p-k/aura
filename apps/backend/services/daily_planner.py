"""Phase 7.2 — Daily Learning Planner

Generates a structured daily mission from the Learning Agent's observations.

Turns agent decisions into a persistent student experience:
  "Today's Plan: Review Paging (12m), Study Authentication (20m), Quiz (10m)"
"""
import uuid, logging
from datetime import datetime, timezone, date as date_module
from typing import Optional

from database import SessionLocal
from models import (
    DailyLearningPlan, DailyLearningTask, Concept, MasteryRecord,
    ConfusionPattern, ExamTopicFrequency,
)
from services.learning_agent import LearningAgent

logger = logging.getLogger(__name__)

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"
MAX_PLAN_MINUTES = 90


class DailyPlanner:
    """Generates and manages daily learning missions."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Plan generation ───────────────────────────────────────

    def generate_today(self, student_id: str = DEFAULT_STUDENT,
                       subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Generate today's learning plan. Uses agent to observe state."""
        # Check if plan already exists for today
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start.replace(hour=23, minute=59, second=59)

        existing = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.student_id == uuid.UUID(student_id),
            DailyLearningPlan.date >= today_start,
            DailyLearningPlan.date <= today_end,
            DailyLearningPlan.status == "active",
        ).first()

        if existing:
            # Return existing plan with updated progress
            return self._plan_to_dict(existing)

        # Run agent to observe state and generate plan
        agent = LearningAgent()
        try:
            state = agent._observe(
                uuid.UUID(student_id), uuid.UUID(subject_id)
            )
        finally:
            agent.close()

        # Build tasks from state observations
        tasks = []

        # Priority A: Due reviews
        for item in state.due_reviews[:3]:
            tasks.append(self._make_task(
                concept_id=item["concept_id"],
                action_type="review",
                title=f"Review {item['concept_name']}",
                description=f"Spaced repetition review. Current score: {item.get('score', 0):.0%}. "
                            f"Interval: {item.get('interval_days', '?')} days.",
                minutes=max(5, min(15, (item.get('interval_days', 1) or 1) * 3)),
                priority="A",
            ))

        # Priority B: Confused concepts
        for item in state.confused_concepts[:2]:
            # Skip if already planned as due review
            if any(t["concept_id"] == item["concept_id"] for t in tasks):
                continue
            tasks.append(self._make_task(
                concept_id=item["concept_id"],
                action_type="study",
                title=f"Relearn {item['concept_name']}",
                description=f"Confusion detected: {item.get('failures', '?')} consecutive failures. "
                            f"{item.get('reason', '')}",
                minutes=20,
                priority="B",
            ))

        # Priority C: High frequency exam topics with low mastery
        for item in state.high_priority_exam[:2]:
            if any(t["concept_id"] == item["concept_id"] for t in tasks):
                continue
            tasks.append(self._make_task(
                concept_id=item["concept_id"],
                action_type="quiz",
                title=f"Quiz {item['concept_name']}",
                description=f"High exam frequency ({item.get('frequency', '?')} occurrences). Test your knowledge.",
                minutes=10,
                priority="C",
            ))

        # Priority D: Low mastery concepts
        for item in state.low_mastery_concepts[:2]:
            if any(t["concept_id"] == item["concept_id"] for t in tasks):
                continue
            tasks.append(self._make_task(
                concept_id=item["concept_id"],
                action_type="study",
                title=f"Study {item['concept_name']}",
                description=f"Mastery is low ({item.get('score', 0):.0%}). Build foundational understanding.",
                minutes=25,
                priority="D",
            ))

        # Priority E: Stale concepts
        for item in state.stale_concepts[:1]:
            if any(t["concept_id"] == item["concept_id"] for t in tasks):
                continue
            tasks.append(self._make_task(
                concept_id=item["concept_id"],
                action_type="review",
                title=f"Refresh {item['concept_name']}",
                description=f"Not reviewed in a long time. Current score: {item.get('score', 0):.0%}.",
                minutes=8,
                priority="E",
            ))

        # Cap total minutes
        total_minutes = sum(t["estimated_minutes"] for t in tasks)
        if total_minutes > MAX_PLAN_MINUTES:
            # Trim lowest priority tasks
            tasks.sort(key=lambda t: t["priority"])
            while sum(t["estimated_minutes"] for t in tasks) > MAX_PLAN_MINUTES and len(tasks) > 1:
                tasks.pop()

        # Persist plan
        plan = DailyLearningPlan(
            id=uuid.uuid4(),
            student_id=uuid.UUID(student_id),
            date=datetime.now(timezone.utc),
            status="active",
            total_minutes=sum(t["estimated_minutes"] for t in tasks),
            completion_percent=0.0,
        )
        self.db.add(plan)
        self.db.flush()

        for t in tasks:
            task = DailyLearningTask(
                id=uuid.uuid4(),
                plan_id=plan.id,
                concept_id=uuid.UUID(t["concept_id"]),
                action_type=t["action_type"],
                title=t["title"],
                description=t.get("description", ""),
                estimated_minutes=t["estimated_minutes"],
                priority=t["priority"],
                completed=False,
            )
            self.db.add(task)

        self.db.commit()

        return self._plan_to_dict(plan)

    # ── Read ──────────────────────────────────────────────────

    def get_plan(self, student_id: str, date_str: Optional[str] = None) -> dict:
        """Get the learning plan for a specific date (default: today)."""
        sid = uuid.UUID(student_id)

        if date_str:
            dt = datetime.fromisoformat(date_str)
        else:
            dt = datetime.now(timezone.utc)

        day_start = dt.replace(hour=0, minute=0, second=0, microsecond=0)
        day_end = day_start.replace(hour=23, minute=59, second=59)

        plan = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.student_id == sid,
            DailyLearningPlan.date >= day_start,
            DailyLearningPlan.date <= day_end,
        ).order_by(DailyLearningPlan.created_at.desc()).first()

        if not plan:
            return {"error": "No plan found for this date"}
        return self._plan_to_dict(plan)

    def get_plans(self, student_id: str, limit: int = 7) -> list:
        """Get recent plans for a student."""
        sid = uuid.UUID(student_id)
        plans = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.student_id == sid,
        ).order_by(DailyLearningPlan.date.desc()).limit(limit).all()
        return [self._plan_to_dict(p) for p in plans]

    # ── Task completion ───────────────────────────────────────

    def complete_task(self, task_id: str) -> dict:
        """Mark a task as completed and update plan progress."""
        tid = uuid.UUID(task_id)
        task = self.db.query(DailyLearningTask).filter(
            DailyLearningTask.id == tid
        ).first()
        if not task:
            return {"error": "Task not found"}

        task.completed = True
        task.completed_at = datetime.now(timezone.utc)

        # Update plan completion percent
        plan = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.id == task.plan_id
        ).first()
        if plan:
            all_tasks = self.db.query(DailyLearningTask).filter(
                DailyLearningTask.plan_id == plan.id
            ).all()
            completed = sum(1 for t in all_tasks if t.completed)
            total = len(all_tasks)
            plan.completion_percent = round(completed / total * 100, 1) if total > 0 else 0.0

            if plan.completion_percent >= 100.0:
                plan.status = "completed"

        self.db.commit()

        if plan:
            return self._plan_to_dict(plan)
        return {"status": "task_completed"}

    # ── Replan ────────────────────────────────────────────────

    def replan(self, student_id: str, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Cancel incomplete tasks and regenerate the plan for today."""
        sid = uuid.UUID(student_id)
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today_end = today_start.replace(hour=23, minute=59, second=59)

        # Cancel existing incomplete tasks
        existing = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.student_id == sid,
            DailyLearningPlan.date >= today_start,
            DailyLearningPlan.date <= today_end,
            DailyLearningPlan.status == "active",
        ).first()

        if existing:
            uncompleted = self.db.query(DailyLearningTask).filter(
                DailyLearningTask.plan_id == existing.id,
                DailyLearningTask.completed == False,
            ).all()
            for t in uncompleted:
                t.completed = True  # mark as skipped
                t.completed_at = datetime.now(timezone.utc)

            existing.status = "cancelled"
            self.db.commit()

        return self.generate_today(student_id, subject_id)

    # ── Summary ───────────────────────────────────────────────

    def get_weekly_summary(self, student_id: str) -> dict:
        """Get a summary of the past 7 days of learning."""
        sid = uuid.UUID(student_id)
        week_ago = datetime.now(timezone.utc) - __import__("datetime").timedelta(days=7)

        plans = self.db.query(DailyLearningPlan).filter(
            DailyLearningPlan.student_id == sid,
            DailyLearningPlan.date >= week_ago,
        ).all()

        total_minutes_planned = sum(p.total_minutes or 0 for p in plans)
        completed_tasks = 0
        total_tasks = 0
        days_active = len(plans)

        for p in plans:
            tasks = self.db.query(DailyLearningTask).filter(
                DailyLearningTask.plan_id == p.id
            ).all()
            total_tasks += len(tasks)
            completed_tasks += sum(1 for t in tasks if t.completed)

        return {
            "days_active": days_active,
            "total_minutes_planned": total_minutes_planned,
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "completion_rate": round(completed_tasks / max(total_tasks, 1) * 100, 1),
            "average_minutes_per_day": round(total_minutes_planned / max(days_active, 1), 1),
        }

    # ── Internals ─────────────────────────────────────────────

    def _make_task(self, concept_id: str, action_type: str, title: str,
                   description: str, minutes: int, priority: str) -> dict:
        return {
            "concept_id": concept_id,
            "action_type": action_type,
            "title": title,
            "description": description,
            "estimated_minutes": minutes,
            "priority": priority,
        }

    def _plan_to_dict(self, plan: DailyLearningPlan) -> dict:
        tasks = self.db.query(DailyLearningTask).filter(
            DailyLearningTask.plan_id == plan.id
        ).order_by(DailyLearningTask.priority, DailyLearningTask.created_at).all()

        return {
            "id": str(plan.id),
            "student_id": str(plan.student_id),
            "date": plan.date.isoformat() if plan.date else None,
            "status": plan.status,
            "total_minutes": plan.total_minutes,
            "completion_percent": plan.completion_percent,
            "created_at": plan.created_at.isoformat() if plan.created_at else None,
            "tasks": [{
                "id": str(t.id),
                "concept_id": str(t.concept_id),
                "action_type": t.action_type,
                "title": t.title,
                "description": t.description,
                "estimated_minutes": t.estimated_minutes,
                "priority": t.priority,
                "completed": t.completed,
                "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            } for t in tasks],
        }
