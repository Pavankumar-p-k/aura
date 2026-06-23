"""Phase 6I — Teaching Session Engine

The closed-loop tutor that turns AURA from a learning platform into an AI tutor.

State machine:
  START -> TEACH -> QUESTION -> EVALUATE -> {RETEACH | ADVANCE} -> ... -> END

Integrates:
  - Lesson Generator (initial lesson)
  - Quiz Generator (adaptive questions)
  - MasteryComputer (SM-2 updates)
  - ConfusionDetector (diagnosis)
  - EventLogger (audit trail)
"""
import uuid, json, logging
from datetime import datetime, timezone
from typing import Optional

from database import SessionLocal
from models import (
    Concept, MasteryRecord, ConfusionPattern, LearningEvent,
    ConceptMasterySnapshot,
)
from services.lesson_generator import LessonGenerator
from services.quiz_generator import QuizGenerator
from services.mastery_computer import MasteryComputer
from services.confusion_detector import ConfusionDetector
from services.event_logger import EventLogger
from config import settings
import httpx

logger = logging.getLogger(__name__)

TIERS = ["recall", "understanding", "application", "analysis", "exam_style"]

_sessions: dict = {}


class TeachingSession:
    def __init__(self, student_id: str, concept_id: str):
        self.session_id = str(uuid.uuid4())
        self.student_id = student_id
        self.concept_id = concept_id
        self.stage = "start"
        self.tier_index = 0
        self.attempt_count = 0
        self.correct_count = 0
        self.misconceptions = []
        self.session_history = []
        self.start_time = datetime.now(timezone.utc)
        self.mastery_before = None
        self.mastery_after = None
        self.active = True


class TeachingSessionEngine:
    """Manages the teaching state machine for a single session."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Session lifecycle ──────────────────────────────────────

    async def start_session(self, student_id: str, concept_id: str) -> dict:
        """Start a new teaching session. Returns lesson + first question."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)

        concept = self.db.query(Concept).filter(Concept.id == cid).first()
        if not concept:
            return {"error": "Concept not found"}

        mr = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == sid,
            MasteryRecord.concept_id == cid,
        ).first()
        mastery_before = mr.score if mr else 0.0

        session = TeachingSession(student_id, concept_id)
        session.mastery_before = mastery_before
        _sessions[session.session_id] = session

        lesson_gen = LessonGenerator()
        try:
            lesson = lesson_gen.generate(concept_id, student_id)
        finally:
            lesson_gen.close()

        questions = await self._generate_questions(concept_id, student_id, TIERS[0], 1)
        first_q = questions[0] if questions else {}

        self._log_event(sid, cid, "teaching_session_started", {
            "session_id": session.session_id,
            "mastery_before": mastery_before,
            "tier": TIERS[0],
        })

        session.stage = "question"

        return {
            "session_id": session.session_id,
            "concept_name": concept.name,
            "lesson": lesson,
            "mastery_before": mastery_before,
            "question": first_q,
            "tier": TIERS[0],
            "tier_index": 0,
        }

    async def respond(self, session_id: str, student_answer: str) -> dict:
        """Process a student's answer. Returns evaluation + next question."""
        session = _sessions.get(session_id)
        if not session:
            return {"error": "Session not found"}
        if not session.active:
            return {"error": "Session already ended"}

        sid = uuid.UUID(session.student_id)
        cid = uuid.UUID(session.concept_id)

        session.attempt_count += 1

        evaluation = await self._evaluate(session, student_answer)
        score = evaluation.get("score", 0.0)
        understood = evaluation.get("understood", False)
        misconception = evaluation.get("misconception", "")

        session.session_history.append({
            "tier": TIERS[session.tier_index],
            "attempt": session.attempt_count,
            "score": score,
            "understood": understood,
            "misconception": misconception,
        })

        if understood:
            session.correct_count += 1

            self._log_event(sid, cid, "question_answered", {
                "session_id": session_id,
                "tier": TIERS[session.tier_index],
                "score": score,
                "understood": True,
            })

            if session.tier_index < len(TIERS) - 1:
                session.tier_index += 1
                session.stage = "question"
                questions = await self._generate_questions(
                    session.concept_id, session.student_id,
                    TIERS[session.tier_index], 1
                )
                next_q = questions[0] if questions else {}

                self._log_event(sid, cid, "teaching_tier_advanced", {
                    "session_id": session_id,
                    "from_tier": TIERS[session.tier_index - 1],
                    "to_tier": TIERS[session.tier_index],
                })

                return {
                    "evaluation": {**evaluation, "feedback": "Correct! Let's try a harder question."},
                    "question": next_q,
                    "tier": TIERS[session.tier_index],
                    "tier_index": session.tier_index,
                    "session_progress": self._progress(session),
                    "session_active": True,
                }
            else:
                return await self._end_session(session, passed=True)

        else:
            session.correct_count = 0

            if misconception and misconception not in session.misconceptions:
                session.misconceptions.append(misconception)

            if session.attempt_count >= 3:
                self._log_event(sid, cid, "teaching_session_stuck", {
                    "session_id": session_id,
                    "attempt_count": session.attempt_count,
                    "misconceptions": session.misconceptions,
                })
                return await self._end_session(session, passed=False)

            questions = await self._generate_questions(
                session.concept_id, session.student_id,
                TIERS[session.tier_index], 1,
                easier=True,
            )
            next_q = questions[0] if questions else {}

            feedback = evaluation.get("feedback", "")
            reteach_hint = evaluation.get("hint", "")
            if reteach_hint:
                feedback = f"Not quite. {reteach_hint} Try this:"

            return {
                "evaluation": {**evaluation, "feedback": feedback},
                "question": next_q,
                "tier": TIERS[session.tier_index],
                "tier_index": session.tier_index,
                "session_progress": self._progress(session),
                "session_active": True,
                "reteach_hint": reteach_hint,
            }

    async def end_session(self, session_id: str) -> dict:
        """Manually end a session."""
        session = _sessions.get(session_id)
        if not session:
            return {"error": "Session not found"}
        return await self._end_session(session, passed=False)

    # ── Internal methods ───────────────────────────────────────

    async def _end_session(self, session, passed: bool) -> dict:
        """Finalize a session, update mastery, return summary."""
        session.active = False
        sid = uuid.UUID(session.student_id)
        cid = uuid.UUID(session.concept_id)

        duration = (datetime.now(timezone.utc) - session.start_time).total_seconds() / 60
        self._log_event(sid, cid, "teaching_session_ended", {
            "session_id": session.session_id,
            "duration_minutes": round(duration, 1),
            "attempts": session.attempt_count,
            "correct": session.correct_count,
            "misconceptions": session.misconceptions,
            "passed": passed,
        })

        score = min(1.0, session.correct_count / max(session.attempt_count, 1))
        if passed:
            score = max(score, 0.7)

        mastery = MasteryComputer(self.db)
        mr = mastery.update(
            student_id=sid,
            concept_id=cid,
            event_type="quiz_passed" if passed else "quiz_failed",
            score=score,
        )

        if not passed and session.attempt_count >= 2:
            detector = ConfusionDetector(self.db)
            detector.detect(sid, cid)

        self.db.add(ConceptMasterySnapshot(
            id=uuid.uuid4(),
            student_id=sid,
            concept_id=cid,
            score=mr.score or 0.0,
        ))
        self.db.commit()

        mastery_after = mr.score
        mastery_change = (mastery_after or 0) - (session.mastery_before or 0)

        strengths = list(set(h["tier"] for h in session.session_history if h["understood"]))
        weaknesses = session.misconceptions[:3]
        if not session.misconceptions and not passed:
            weaknesses.append("Core understanding needs reinforcement")

        next_review = mr.next_review_at
        if next_review:
            next_review = next_review.isoformat()

        _sessions.pop(session.session_id, None)

        return {
            "session_id": session.session_id,
            "passed": passed,
            "mastery_before": round(session.mastery_before or 0, 4),
            "mastery_after": round(mastery_after or 0, 4),
            "mastery_change": round(mastery_change * 100, 1),
            "attempts": session.attempt_count,
            "correct": session.correct_count,
            "accuracy": round(score * 100, 1) if session.attempt_count > 0 else 0,
            "strengths": strengths,
            "weaknesses": weaknesses,
            "misconceptions": session.misconceptions,
            "duration_minutes": round(duration, 1),
            "next_review": next_review,
            "session_active": False,
        }

    async def _generate_questions(self, concept_id: str, student_id: str,
                                  tier: str, count: int, easier: bool = False) -> list:
        tier_type_map = {
            "recall": "mcq",
            "understanding": "mcq",
            "application": "short_answer",
            "analysis": "long_answer",
            "exam_style": "long_answer",
        }

        tier_diff = {
            "recall": "easy",
            "understanding": "easy",
            "application": "medium",
            "analysis": "hard",
            "exam_style": "hard",
        }

        if easier:
            idx = TIERS.index(tier)
            diff = tier_diff.get(TIERS[max(0, idx - 1)], "easy")
        else:
            diff = tier_diff.get(tier, "medium")

        qg = QuizGenerator()
        try:
            result = await qg.generate(
                concept_id=concept_id,
                student_id=student_id,
                question_type=tier_type_map.get(tier, "mcq"),
                count=count,
                difficulty=diff,
            )
            return result.get("questions", [])
        except Exception as e:
            logger.warning(f"Question generation failed: {e}")
            return [{
                "id": 1,
                "question": "What is the key concept related to this topic?",
                "answer": "Review the lesson material.",
                "explanation": "Focus on the main ideas covered in the lesson.",
            }]
        finally:
            qg.close()

    async def _evaluate(self, session, student_answer: str) -> dict:
        prompt = f"""You are evaluating a student's answer in a teaching session.

Concept: {session.concept_id}
The student is at the "{TIERS[session.tier_index]}" level.

Student answer: {student_answer}

Evaluate the student's understanding. Return JSON:
{{"score": 0.0-1.0, "understood": true/false, "misconception": "specific misconception detected, or empty string", "feedback": "brief constructive feedback (1 sentence)", "hint": "a hint to help them, or empty if correct"}}"""
        try:
            res = await self._async_llm(prompt)
            result = json.loads(res)
            if "score" not in result:
                result["score"] = 0.5
            if "understood" not in result:
                result["understood"] = result.get("score", 0) > 0.6
            return result
        except Exception as e:
            logger.warning(f"Evaluation failed: {e}")
            if len(student_answer.strip()) < 3:
                return {"score": 0.0, "understood": False, "misconception": "Answer too short", "feedback": "Please provide a complete answer.", "hint": "Review the lesson above."}
            return {"score": 0.5, "understood": True, "misconception": "", "feedback": "Good attempt. Let's continue.", "hint": ""}

    async def _async_llm(self, prompt: str) -> str:
        async with httpx.AsyncClient(timeout=30.0) as client:
            res = await client.post(
                f"{settings.OLLAMA_BASE_URL}/api/generate",
                json={
                    "model": settings.LLM_MODEL,
                    "prompt": prompt,
                    "options": {"num_predict": 512},
                    "format": "json",
                    "stream": False,
                }
            )
            res.raise_for_status()
            return res.json().get("response", "{}")

    def _log_event(self, student_id, concept_id, event_type, metadata):
        try:
            el = EventLogger(self.db)
            el.log(
                student_id=student_id,
                event_type=event_type,
                concept_id=concept_id,
                metadata=metadata,
            )
        except Exception as e:
            logger.warning(f"Event logging failed: {e}")

    def _progress(self, session):
        return {
            "current_tier": TIERS[session.tier_index],
            "tier_index": session.tier_index,
            "total_tiers": len(TIERS),
            "progress_pct": round(session.tier_index / len(TIERS) * 100, 1),
            "attempts": session.attempt_count,
            "misconceptions": session.misconceptions,
        }
