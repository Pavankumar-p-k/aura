"""Phase 7.1 — Autonomous Learning Agent

Observe → Plan → Act → Reflect cycle that makes AURA behave like an AI professor.

The agent runs autonomously (on-demand or scheduled) to:
  - Scan student state across all subsystems
  - Decide the highest-impact next actions
  - Execute automated actions (queue sessions, generate quizzes, update memory)
  - Reflect on outcomes and adjust priorities
"""
import uuid, json, logging
from datetime import datetime, timezone, timedelta
from typing import Optional

from database import SessionLocal
from models import (
    Concept, Subject, MasteryRecord, MemoryInsight, ConfusionPattern,
    ConceptMasterySnapshot, ExamTopicFrequency, LearningEvent,
)
from services.mastery_computer import MasteryComputer
from services.event_logger import EventLogger
from config import settings
import httpx

logger = logging.getLogger(__name__)

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"
MAX_AUTO_ACTIONS = 5


class AgentState:
    """Snapshot of the student's current learning state."""
    def __init__(self):
        self.due_reviews: list = []
        self.expiring_reviews: list = []
        self.confused_concepts: list = []
        self.low_mastery_concepts: list = []
        self.high_priority_exam: list = []
        self.stale_concepts: list = []
        self.recent_activity: list = []
        self.concept_count: int = 0
        self.overall_mastery: float = 0.0
        self.timestamp: datetime = datetime.now(timezone.utc)


class ActionPlan:
    """Prioritized list of actions the agent will take."""
    def __init__(self):
        self.actions: list = []
        self.summary: dict = {}


class LearningAgent:
    """Autonomous agent that observes, plans, acts, and reflects."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Public entry point ────────────────────────────────────

    def run_cycle(self, student_id: str = DEFAULT_STUDENT,
                  subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Execute a full Observe → Plan → Act → Reflect cycle."""
        sid = uuid.UUID(student_id)
        subid = uuid.UUID(subject_id)

        start = datetime.now(timezone.utc)

        # 1. Observe ─────────────────────────────────────────────
        state = self._observe(sid, subid)
        logger.info(f"Agent observe: {state.concept_count} concepts, "
                     f"{len(state.due_reviews)} due reviews, "
                     f"{len(state.confused_concepts)} confused")

        # 2. Plan ────────────────────────────────────────────────
        plan = self._plan(state, sid, subid)
        logger.info(f"Agent plan: {len(plan.actions)} actions generated")

        # 3. Act ─────────────────────────────────────────────────
        results = self._act(plan, sid, subid)

        # 4. Reflect ─────────────────────────────────────────────
        reflection = self._reflect(state, plan, results)

        duration = (datetime.now(timezone.utc) - start).total_seconds()

        # Log the agent cycle
        self._log_event(sid, subid, "agent_cycle_completed", {
            "duration_seconds": round(duration, 1),
            "concepts_scanned": state.concept_count,
            "actions_taken": len(results),
            "actions_planned": len(plan.actions),
            "due_reviews_found": len(state.due_reviews),
            "confused_found": len(state.confused_concepts),
            "overall_mastery": round(state.overall_mastery, 4),
        })

        return {
            "cycle_id": str(uuid.uuid4()),
            "student_id": student_id,
            "subject_id": subject_id,
            "duration_seconds": round(duration, 1),
            "state": {
                "concept_count": state.concept_count,
                "overall_mastery": round(state.overall_mastery, 4),
                "due_reviews": len(state.due_reviews),
                "expiring_reviews": len(state.expiring_reviews),
                "confused_concepts": len(state.confused_concepts),
                "low_mastery": len(state.low_mastery_concepts),
                "high_priority_exam": len(state.high_priority_exam),
                "stale_concepts": len(state.stale_concepts),
            },
            "plan_summary": plan.summary,
            "actions_taken": results,
            "reflection": reflection,
            "timestamp": state.timestamp.isoformat(),
        }

    # ── Observe ────────────────────────────────────────────────

    def _observe(self, student_id: uuid.UUID, subject_id: uuid.UUID) -> AgentState:
        """Scan all subsystems and build a state snapshot."""
        state = AgentState()
        now = datetime.now(timezone.utc)

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subject_id
        ).all()
        state.concept_count = len(concepts)
        concept_map = {c.id: c for c in concepts}
        concept_ids = [c.id for c in concepts]

        # Mastery records
        mrs = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.concept_id.in_(concept_ids),
        ).all()

        total_score = 0.0
        scored_count = 0
        for mr in mrs:
            if mr.score is not None:
                total_score += mr.score
                scored_count += 1

            c = concept_map.get(mr.concept_id)
            cname = c.name if c else str(mr.concept_id)[:8]

            # Due reviews (next_review_at <= now)
            if mr.next_review_at and mr.next_review_at <= now:
                state.due_reviews.append({
                    "concept_id": str(mr.concept_id),
                    "concept_name": cname,
                    "score": mr.score,
                    "next_review": mr.next_review_at.isoformat() if mr.next_review_at else None,
                    "interval_days": mr.interval_days,
                })

            # Expiring reviews (within 24h)
            if mr.next_review_at and now < mr.next_review_at <= now + timedelta(hours=24):
                state.expiring_reviews.append({
                    "concept_id": str(mr.concept_id),
                    "concept_name": cname,
                    "score": mr.score,
                    "next_review": mr.next_review_at.isoformat() if mr.next_review_at else None,
                })

            # Low mastery
            if mr.score is not None and mr.score < 0.4:
                state.low_mastery_concepts.append({
                    "concept_id": str(mr.concept_id),
                    "concept_name": cname,
                    "score": mr.score,
                })

            # Stale (not reviewed in 14+ days)
            if mr.last_reviewed_at and (now - mr.last_reviewed_at).days >= 14:
                state.stale_concepts.append({
                    "concept_id": str(mr.concept_id),
                    "concept_name": cname,
                    "last_reviewed": mr.last_reviewed_at.isoformat(),
                    "score": mr.score,
                })

        state.overall_mastery = total_score / max(scored_count, 1)

        # Confusion patterns
        confusions = self.db.query(ConfusionPattern).filter(
            ConfusionPattern.student_id == student_id,
        ).all()
        for cp in confusions:
            c = concept_map.get(cp.concept_id)
            cname = c.name if c else str(cp.concept_id)[:8]
            state.confused_concepts.append({
                "concept_id": str(cp.concept_id),
                "concept_name": cname,
                "failures": cp.consecutive_failures,
                "reason": cp.detected_reason,
            })

        # Exam topic frequency (high-priority exam topics)
        for c in concepts:
            freq = self.db.query(ExamTopicFrequency).filter(
                ExamTopicFrequency.concept_id == c.id,
            ).all()
            total_freq = sum(f.frequency_count for f in freq)
            if total_freq >= 2:
                state.high_priority_exam.append({
                    "concept_id": str(c.id),
                    "concept_name": c.name,
                    "frequency": total_freq,
                })

        # Recent activity (last 7 days)
        week_ago = now - timedelta(days=7)
        recent = self.db.query(LearningEvent).filter(
            LearningEvent.student_id == student_id,
            LearningEvent.occurred_at >= week_ago,
        ).count()
        state.recent_activity = [{"events_last_7d": recent}]

        return state

    # ── Plan ───────────────────────────────────────────────────

    def _plan(self, state: AgentState, student_id: uuid.UUID,
              subject_id: uuid.UUID) -> ActionPlan:
        """Decide what actions to take based on observed state."""
        plan = ActionPlan()
        now = datetime.now(timezone.utc)

        # Priority tiers (matches LearningOrchestrator)
        # A: Due reviews (highest priority)
        for item in state.due_reviews[:MAX_AUTO_ACTIONS]:
            plan.actions.append({
                "priority": "A",
                "action_type": "due_review",
                "concept_id": item["concept_id"],
                "concept_name": item["concept_name"],
                "reason": f"Review overdue (interval: {item.get('interval_days', '?')}d, score: {item.get('score', 0):.2f})",
                "estimated_minutes": max(5, min(15, (item.get('interval_days', 1) or 1) * 3)),
                "auto_executable": False,
            })

        # B: Confused concepts
        for item in state.confused_concepts[:MAX_AUTO_ACTIONS]:
            if not any(a["concept_id"] == item["concept_id"] for a in plan.actions):
                plan.actions.append({
                    "priority": "B",
                    "action_type": "confusion_remediation",
                    "concept_id": item["concept_id"],
                    "concept_name": item["concept_name"],
                    "reason": f"Confusion detected: {item.get('failures', '?')} consecutive failures. {item.get('reason', '')}",
                    "estimated_minutes": 15,
                    "auto_executable": False,
                })

        # C: Expiring reviews (due within 24h)
        for item in state.expiring_reviews[:MAX_AUTO_ACTIONS]:
            if not any(a["concept_id"] == item["concept_id"] for a in plan.actions):
                expires_in = (datetime.fromisoformat(item["next_review"]) - now).total_seconds() / 3600 if item.get("next_review") else 0
                plan.actions.append({
                    "priority": "C",
                    "action_type": "expiring_review",
                    "concept_id": item["concept_id"],
                    "concept_name": item["concept_name"],
                    "reason": f"Review due in {expires_in:.0f}h (score: {item.get('score', 0):.2f})",
                    "estimated_minutes": 8,
                    "auto_executable": False,
                })

        # D: Low mastery + high exam frequency
        for item in state.low_mastery_concepts[:MAX_AUTO_ACTIONS]:
            if not any(a["concept_id"] == item["concept_id"] for a in plan.actions):
                exam_match = [e for e in state.high_priority_exam if e["concept_id"] == item["concept_id"]]
                freq = exam_match[0].get("frequency", 0) if exam_match else 0
                extra = f" (appears in {freq} exam papers)" if freq else ""
                plan.actions.append({
                    "priority": "D",
                    "action_type": "mastery_gap",
                    "concept_id": item["concept_id"],
                    "concept_name": item["concept_name"],
                    "reason": f"Low mastery: {item.get('score', 0):.2f}{extra}",
                    "estimated_minutes": 20,
                    "auto_executable": False,
                })

        # E: Stale concepts (not reviewed in 14+ days)
        for item in state.stale_concepts[:MAX_AUTO_ACTIONS]:
            if not any(a["concept_id"] == item["concept_id"] for a in plan.actions):
                days_ago = (now - datetime.fromisoformat(item["last_reviewed"])).days if item.get("last_reviewed") else 14
                plan.actions.append({
                    "priority": "E",
                    "action_type": "stale_review",
                    "concept_id": item["concept_id"],
                    "concept_name": item["concept_name"],
                    "reason": f"Not reviewed in {days_ago} days (score: {item.get('score', 0):.2f})",
                    "estimated_minutes": 10,
                    "auto_executable": False,
                })

        # F: Auto-update predictions (always executable)
        plan.actions.append({
            "priority": "F",
            "action_type": "update_predictions",
            "concept_id": "",
            "concept_name": "All concepts",
            "reason": "Recompute prediction scores based on latest data",
            "estimated_minutes": 0,
            "auto_executable": True,
        })

        # G: Generate memory insights (auto)
        plan.actions.append({
            "priority": "G",
            "action_type": "generate_insights",
            "concept_id": "",
            "concept_name": "All concepts",
            "reason": "Generate memory insights from recent activity",
            "estimated_minutes": 0,
            "auto_executable": True,
        })

        plan.summary = {
            "total_actions": len(plan.actions),
            "by_priority": {
                "A_due": len([a for a in plan.actions if a["priority"] == "A"]),
                "B_confused": len([a for a in plan.actions if a["priority"] == "B"]),
                "C_expiring": len([a for a in plan.actions if a["priority"] == "C"]),
                "D_mastery_gap": len([a for a in plan.actions if a["priority"] == "D"]),
                "E_stale": len([a for a in plan.actions if a["priority"] == "E"]),
                "F_auto": len([a for a in plan.actions if a["priority"] in ("F", "G")]),
            },
            "total_estimated_minutes": sum(a["estimated_minutes"] for a in plan.actions),
            "auto_executable_count": len([a for a in plan.actions if a.get("auto_executable")]),
        }

        return plan

    # ── Act ────────────────────────────────────────────────────

    def _act(self, plan: ActionPlan, student_id: uuid.UUID,
             subject_id: uuid.UUID) -> list:
        """Execute planned actions. Auto-actions run immediately."""
        results = []

        for action in plan.actions:
            if action["action_type"] == "update_predictions":
                result = self._act_update_predictions(student_id, subject_id)
                results.append(result)

            elif action["action_type"] == "generate_insights":
                result = self._act_generate_insights(student_id, subject_id)
                results.append(result)

            else:
                # Non-auto actions: queue as MemoryInsight for student
                result = self._act_queue_action(action, student_id, subject_id)
                results.append(result)

        return results

    def _act_update_predictions(self, student_id: uuid.UUID,
                                subject_id: uuid.UUID) -> dict:
        """Recompute prediction scores and create snapshots."""
        try:
            concepts = self.db.query(Concept).filter(
                Concept.subject_id == subject_id
            ).all()
            updated = 0
            for c in concepts:
                mr = self.db.query(MasteryRecord).filter(
                    MasteryRecord.student_id == student_id,
                    MasteryRecord.concept_id == c.id,
                ).first()
                if not mr:
                    continue
                # Take a snapshot of current state
                self.db.add(ConceptMasterySnapshot(
                    id=uuid.uuid4(),
                    student_id=student_id,
                    concept_id=c.id,
                    score=mr.score or 0.0,
                ))
                updated += 1
            self.db.commit()
            return {
                "action": "update_predictions",
                "status": "completed",
                "snapshots_created": updated,
            }
        except Exception as e:
            logger.error(f"update_predictions failed: {e}")
            return {"action": "update_predictions", "status": "failed", "error": str(e)}

    def _act_generate_insights(self, student_id: uuid.UUID,
                               subject_id: uuid.UUID) -> dict:
        """Auto-generate memory insights from current state."""
        try:
            now = datetime.now(timezone.utc)

            # Find due reviews for insight generation
            mrs = self.db.query(MasteryRecord).filter(
                MasteryRecord.student_id == student_id,
            ).all()

            generated = 0
            for mr in mrs:
                c = self.db.query(Concept).filter(Concept.id == mr.concept_id).first()
                if not c:
                    continue

                # Check if insight already exists for this concept today
                existing = self.db.query(MemoryInsight).filter(
                    MemoryInsight.student_id == student_id,
                    MemoryInsight.concept_id == mr.concept_id,
                    MemoryInsight.generated_at >= now - timedelta(hours=24),
                ).first()
                if existing:
                    continue

                # Generate insight based on state
                if mr.next_review_at and mr.next_review_at <= now:
                    insight = MemoryInsight(
                        id=uuid.uuid4(),
                        student_id=student_id,
                        concept_id=mr.concept_id,
                        insight_type="review_due",
                        payload={"score": mr.score, "interval_days": mr.interval_days},
                        surface_text=f"Review overdue: {c.name} (score: {mr.score:.0%})",
                        shown_to_student=False,
                    )
                    self.db.add(insight)
                    generated += 1

                elif mr.score is not None and mr.score < 0.3 and mr.total_review_count and mr.total_review_count >= 3:
                    cp = self.db.query(ConfusionPattern).filter(
                        ConfusionPattern.student_id == student_id,
                        ConfusionPattern.concept_id == mr.concept_id,
                    ).first()
                    if cp:
                        insight = MemoryInsight(
                            id=uuid.uuid4(),
                            student_id=student_id,
                            concept_id=mr.concept_id,
                            insight_type="confusion_detected",
                            payload={"score": mr.score, "failures": cp.consecutive_failures},
                            surface_text=f"Still struggling with {c.name}. Consider reviewing the fundamentals.",
                            shown_to_student=False,
                        )
                        self.db.add(insight)
                        generated += 1

            self.db.commit()
            return {
                "action": "generate_insights",
                "status": "completed",
                "insights_generated": generated,
            }
        except Exception as e:
            logger.error(f"generate_insights failed: {e}")
            return {"action": "generate_insights", "status": "failed", "error": str(e)}

    def _act_queue_action(self, action: dict, student_id: uuid.UUID,
                          subject_id: uuid.UUID) -> dict:
        """Queue a non-auto action as a MemoryInsight for the student."""
        try:
            cid = uuid.UUID(action["concept_id"]) if action.get("concept_id") else None

            # Check if already queued
            existing = self.db.query(MemoryInsight).filter(
                MemoryInsight.student_id == student_id,
                MemoryInsight.concept_id == cid,
                MemoryInsight.insight_type == "action_queued",
                MemoryInsight.shown_to_student == False,
            ).first()
            if existing:
                return {
                    "action": "queue_action",
                    "status": "skipped",
                    "reason": "Already queued",
                    "concept_id": action["concept_id"],
                    "action_type": action["action_type"],
                }

            insight = MemoryInsight(
                id=uuid.uuid4(),
                student_id=student_id,
                concept_id=cid,
                insight_type="action_queued",
                payload={
                    "action_type": action["action_type"],
                    "priority": action["priority"],
                    "estimated_minutes": action["estimated_minutes"],
                    "reason": action["reason"],
                },
                surface_text=f"[{action['priority']}] {action['concept_name']}: {action['reason']}",
                shown_to_student=False,
            )
            self.db.add(insight)
            self.db.commit()
            return {
                "action": "queue_action",
                "status": "queued",
                "concept_id": action["concept_id"],
                "concept_name": action["concept_name"],
                "action_type": action["action_type"],
                "priority": action["priority"],
                "estimated_minutes": action["estimated_minutes"],
            }
        except Exception as e:
            logger.error(f"queue_action failed: {e}")
            return {"action": "queue_action", "status": "failed", "error": str(e)}

    # ── Reflect ────────────────────────────────────────────────

    def _reflect(self, state: AgentState, plan: ActionPlan,
                 results: list) -> dict:
        """Evaluate the cycle outcomes and generate insights."""
        completed = [r for r in results if r.get("status") == "completed"]
        failed = [r for r in results if r.get("status") == "failed"]
        queued = [r for r in results if r.get("status") == "queued"]

        findings = []

        if state.due_reviews:
            findings.append(f"{len(state.due_reviews)} concept(s) have overdue reviews")

        if state.confused_concepts:
            findings.append(f"{len(state.confused_concepts)} concept(s) show confusion patterns")

        if state.overall_mastery < 0.5:
            findings.append(f"Overall mastery is low ({state.overall_mastery:.0%})")
        elif state.overall_mastery > 0.8:
            findings.append(f"Overall mastery is strong ({state.overall_mastery:.0%})")

        return {
            "actions_completed": len(completed),
            "actions_failed": len(failed),
            "actions_queued": len(queued),
            "findings": findings,
            "recommendation": (
                "Student should review queued actions"
                if queued else
                "No pending actions. Student is on track."
                if not state.due_reviews and not state.confused_concepts else
                "Review due items first, then address confusion patterns"
            ),
        }

    # ── Helpers ────────────────────────────────────────────────

    def _log_event(self, student_id, subject_id, event_type, metadata):
        try:
            el = EventLogger(self.db)
            el.log(
                student_id=student_id,
                subject_id=subject_id,
                event_type=event_type,
                metadata=metadata,
            )
        except Exception as e:
            logger.warning(f"Event logging failed: {e}")

    def get_queued_actions(self, student_id: str = DEFAULT_STUDENT) -> list:
        """Get all queued (unseen) actions for a student."""
        sid = uuid.UUID(student_id)
        insights = self.db.query(MemoryInsight).filter(
            MemoryInsight.student_id == sid,
            MemoryInsight.insight_type == "action_queued",
            MemoryInsight.shown_to_student == False,
        ).order_by(MemoryInsight.generated_at.desc()).all()

        return [{
            "id": str(i.id),
            "concept_id": str(i.concept_id) if i.concept_id else None,
            "insight_type": i.insight_type,
            "surface_text": i.surface_text,
            "payload": i.payload,
            "generated_at": i.generated_at.isoformat() if i.generated_at else None,
        } for i in insights]

    def mark_action_seen(self, insight_id: str) -> bool:
        """Mark a queued action as shown to the student."""
        try:
            iid = uuid.UUID(insight_id)
            insight = self.db.query(MemoryInsight).filter(
                MemoryInsight.id == iid
            ).first()
            if insight:
                insight.shown_to_student = True
                self.db.commit()
                return True
            return False
        except Exception as e:
            logger.warning(f"mark_action_seen failed: {e}")
            return False
