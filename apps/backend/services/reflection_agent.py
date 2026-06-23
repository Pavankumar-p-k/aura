"""Phase 8.0 — Reflection Agent

Analyzes teaching session outcomes and improves future teaching strategy.

Three data stores:
  - TeachingReflection: per-session record with effectiveness metrics
  - StudentTeachingProfile: learned preferences per student
  - ConceptTeachingProfile: learned best practices per concept

Cycle:
  Session ends → analyze → store reflection → update profiles → future lessons adapt
"""
import uuid, logging
from datetime import datetime, timezone
from typing import Optional

from database import SessionLocal
from models import (
    TeachingReflection, StudentTeachingProfile, ConceptTeachingProfile,
    TeachingExperiment, Concept, MasteryRecord,
)

logger = logging.getLogger(__name__)

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"

# Maps session tiers to teaching styles
TIER_STYLE_MAP = {
    "recall": "recall",
    "understanding": "analogy",
    "application": "practice",
    "analysis": "socratic",
    "exam_style": "practice",
}

TIER_DIFFICULTY_MAP = {
    "recall": "easy",
    "understanding": "easy",
    "application": "medium",
    "analysis": "hard",
    "exam_style": "hard",
}

ALL_STYLES = ["analogy", "visual", "technical", "socratic", "practice"]
ALL_DIFFICULTIES = ["easy", "medium", "hard"]

# Exploration rate: 20% of the time try something new
EPSILON = 0.20


class ReflectionAgent:
    """Analyzes teaching outcomes and updates strategy profiles."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Public entry point ────────────────────────────────────

    def analyze_session(self, session_result: dict) -> dict:
        """Analyze a completed teaching session and update all profiles."""
        student_id = session_result.get("student_id") or session_result.get("student_id", DEFAULT_STUDENT)
        concept_id = session_result.get("concept_id", "")
        session_id = session_result.get("session_id", "")
        experiment_id = session_result.get("experiment_id")

        if not concept_id:
            return {"error": "No concept_id in session result"}

        sid = uuid.UUID(student_id) if isinstance(student_id, str) else student_id
        cid = uuid.UUID(concept_id) if isinstance(concept_id, str) else concept_id

        # Extract session metrics
        mastery_before = session_result.get("mastery_before", 0)
        mastery_after = session_result.get("mastery_after", 0)
        improvement = session_result.get("mastery_change", 0) / 100.0  # was percentage
        passed = session_result.get("passed", False)
        attempts = session_result.get("attempts", 0)
        correct = session_result.get("correct", 0)
        accuracy = session_result.get("accuracy", 0) / 100.0 if session_result.get("accuracy") else 0
        strengths = session_result.get("strengths", [])
        misconceptions = session_result.get("misconceptions", [])
        duration = session_result.get("duration_minutes", 0)

        # Determine dominant teaching style from strengths (highest tier reached)
        tier_order = ["recall", "understanding", "application", "analysis", "exam_style"]
        max_tier_idx = -1
        dominant_style = "balanced"
        for s in strengths:
            if s in tier_order:
                idx = tier_order.index(s)
                if idx > max_tier_idx:
                    max_tier_idx = idx
                    dominant_style = TIER_STYLE_MAP.get(s, "balanced")

        # Determine difficulty from session
        difficulty = self._estimate_difficulty(strengths, attempts, passed)

        # Store reflection record
        reflection = TeachingReflection(
            id=uuid.uuid4(),
            student_id=sid,
            concept_id=cid,
            session_id=session_id,
            mastery_before=round(mastery_before, 4),
            mastery_after=round(mastery_after, 4),
            improvement_score=round(improvement, 4),
            tiers_reached=max_tier_idx + 1,
            total_attempts=attempts,
            correct_answers=correct,
            accuracy=round(accuracy, 4),
            teaching_style=dominant_style,
            difficulty_level=difficulty,
            session_passed=passed,
            misconceptions=misconceptions or None,
            duration_minutes=round(duration, 1),
        )
        self.db.add(reflection)

        # Update student profile
        student_profile = self._update_student_profile(sid, reflection)

        # Update concept profile
        concept_profile = self._update_concept_profile(cid, reflection)

        # Flush so reflection has an ID for experiment FK
        self.db.flush()

        # If this session had an experiment, update its outcome
        if experiment_id:
            self._update_experiment_outcome(experiment_id, reflection)

        self.db.commit()

        return {
            "reflection_id": str(reflection.id),
            "improvement": round(improvement, 4),
            "teaching_style": dominant_style,
            "difficulty": difficulty,
            "effectiveness": round(improvement * accuracy, 4) if accuracy > 0 else round(improvement, 4),
            "misconceptions": misconceptions,
            "student_profile": {
                "preferred_style": student_profile.preferred_style if student_profile else dominant_style,
                "preferred_difficulty": student_profile.preferred_difficulty if student_profile else difficulty,
                "total_sessions": student_profile.total_sessions if student_profile else 1,
                "avg_improvement": round(student_profile.avg_improvement, 4) if student_profile else improvement,
                "confidence": round(student_profile.confidence, 4) if student_profile else 0.5,
            },
            "concept_profile": {
                "best_style": concept_profile.best_style if concept_profile else dominant_style,
                "best_difficulty": concept_profile.best_difficulty if concept_profile else difficulty,
                "success_rate": round(concept_profile.success_rate, 4) if concept_profile else 0,
                "total_sessions": concept_profile.total_sessions if concept_profile else 1,
            },
        }

    # ── Student Profile ───────────────────────────────────────

    def get_student_profile(self, student_id: str) -> dict:
        """Get the teaching profile for a student."""
        sid = uuid.UUID(student_id)
        profile = self.db.query(StudentTeachingProfile).filter(
            StudentTeachingProfile.student_id == sid
        ).first()

        if not profile:
            return {
                "student_id": student_id,
                "preferred_style": "balanced",
                "preferred_difficulty": "medium",
                "style_scores": {
                    "analogy": 0.5,
                    "visual": 0.5,
                    "technical": 0.5,
                    "socratic": 0.5,
                    "practice": 0.5,
                },
                "total_sessions": 0,
                "avg_improvement": 0.0,
                "confidence": 0.0,
            }

        return {
            "student_id": student_id,
            "preferred_style": profile.preferred_style,
            "preferred_difficulty": profile.preferred_difficulty,
            "style_scores": {
                "analogy": profile.analogy_score,
                "visual": profile.visual_score,
                "technical": profile.technical_score,
                "socratic": profile.socratic_score,
                "practice": profile.practice_score,
            },
            "total_sessions": profile.total_sessions,
            "avg_improvement": round(profile.avg_improvement, 4),
            "confidence": round(profile.confidence, 4),
        }

    def get_concept_profile(self, concept_id: str) -> dict:
        """Get the teaching profile for a concept."""
        cid = uuid.UUID(concept_id)
        profile = self.db.query(ConceptTeachingProfile).filter(
            ConceptTeachingProfile.concept_id == cid
        ).first()

        if not profile:
            return {
                "concept_id": concept_id,
                "best_style": "balanced",
                "best_difficulty": "medium",
                "success_rate": 0.0,
                "total_sessions": 0,
            }

        return {
            "concept_id": concept_id,
            "best_style": profile.best_style,
            "best_difficulty": profile.best_difficulty,
            "success_rate": round(profile.success_rate, 4),
            "total_sessions": profile.total_sessions,
        }

    # ── Recommendations ───────────────────────────────────────

    def recommend(self, student_id: str, concept_id: str) -> dict:
        """Get teaching recommendation using blended profiles (no exploration)."""
        student_profile = self.get_student_profile(student_id)
        concept_profile = self.get_concept_profile(concept_id)
        return self._blend_recommendation(student_profile, concept_profile)

    def recommend_with_exploration(self, student_id: str, concept_id: str) -> dict:
        """Get recommendation with epsilon-greedy exploration.
        80% exploit (blended preference), 20% explore (random style).
        """
        student_profile = self.get_student_profile(student_id)
        concept_profile = self.get_concept_profile(concept_id)

        blended = self._blend_recommendation(student_profile, concept_profile)

        is_exploration = self._should_explore()
        chosen_style = blended["recommended_style"]
        chosen_difficulty = blended["recommended_difficulty"]

        if is_exploration:
            # Pick a random style different from the preferred one
            alternatives = [s for s in ALL_STYLES if s != chosen_style]
            chosen_style = alternatives[self._rand_idx(len(alternatives))]
            chosen_difficulty = ALL_DIFFICULTIES[self._rand_idx(3)]

        # Store the experimental choice (will update with outcome after session)
        experiment_id = self._create_experiment(
            student_id, concept_id,
            chosen_style, chosen_difficulty,
            is_exploration, blended["recommended_style"],
        )

        return {
            **blended,
            "chosen_style": chosen_style,
            "chosen_difficulty": chosen_difficulty,
            "is_exploration": is_exploration,
            "experiment_id": experiment_id,
        }

    def _blend_recommendation(self, student_profile: dict, concept_profile: dict) -> dict:
        """Blend student and concept profiles based on confidence."""
        # Confidence weights: more sessions = more weight
        student_weight = min(1.0, (student_profile.get("total_sessions", 0) / 5) * 0.5 + 0.3)
        concept_weight = min(1.0, (concept_profile.get("total_sessions", 0) / 3) * 0.6)
        total = student_weight + concept_weight
        if total > 0:
            student_weight /= total
            concept_weight /= total
        else:
            student_weight = 0.7
            concept_weight = 0.3

        # Compute style scores
        all_styles = ["analogy", "visual", "technical", "socratic", "practice"]
        student_scores = student_profile.get("style_scores", {})
        style_scores = {}
        for style in all_styles:
            s_score = student_scores.get(style, 0.5)
            c_score = 0.5
            if concept_profile.get("best_style") == style:
                c_score = concept_profile.get("success_rate", 0.5)
            style_scores[style] = s_score * student_weight + c_score * concept_weight

        recommended_style = max(style_scores, key=style_scores.get)

        # Difficulty
        s_diff = student_profile.get("preferred_difficulty", "medium")
        c_diff = concept_profile.get("best_difficulty", "medium")
        recommended_difficulty = c_diff if concept_weight > student_weight else s_diff

        # Avoid low-scoring styles
        avoid = [s for s in all_styles if style_scores.get(s, 0.5) < 0.3]

        # Overall confidence
        confidence = max(
            student_profile.get("confidence", 0) * student_weight +
            concept_profile.get("success_rate", 0) * concept_weight,
            0.1,
        )

        return {
            "recommended_style": recommended_style,
            "recommended_difficulty": recommended_difficulty,
            "style_scores": style_scores,
            "avoid": avoid,
            "confidence": round(confidence, 4),
            "blend_weights": {
                "student": round(student_weight, 3),
                "concept": round(concept_weight, 3),
            },
        }

    @staticmethod
    def _should_explore() -> bool:
        import random
        return random.random() < EPSILON

    @staticmethod
    def _rand_idx(n: int) -> int:
        import random
        return random.randint(0, n - 1) if n > 0 else 0

    def _create_experiment(self, student_id, concept_id, chosen_style,
                           chosen_difficulty, is_exploration, baseline_style) -> str:
        """Create a pending experiment record (outcome filled in later)."""
        sid = uuid.UUID(student_id) if isinstance(student_id, str) else student_id
        cid = uuid.UUID(concept_id) if isinstance(concept_id, str) else concept_id
        exp = TeachingExperiment(
            id=uuid.uuid4(),
            student_id=sid,
            concept_id=cid,
            chosen_style=chosen_style,
            chosen_difficulty=chosen_difficulty,
            is_exploration=is_exploration,
            baseline_style=baseline_style,
        )
        self.db.add(exp)
        self.db.commit()
        return str(exp.id)

    # ── Reflection history ─────────────────────────────────────

    def get_reflections(self, student_id: str, limit: int = 20) -> list:
        """Get recent teaching reflections for a student."""
        sid = uuid.UUID(student_id)
        reflections = self.db.query(TeachingReflection).filter(
            TeachingReflection.student_id == sid
        ).order_by(TeachingReflection.created_at.desc()).limit(limit).all()

        return [{
            "id": str(r.id),
            "concept_id": str(r.concept_id),
            "session_id": r.session_id,
            "improvement": r.improvement_score,
            "style": r.teaching_style,
            "difficulty": r.difficulty_level,
            "accuracy": r.accuracy,
            "passed": r.session_passed,
            "misconceptions": r.misconceptions,
            "duration_minutes": r.duration_minutes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        } for r in reflections]

    # ── Internal profile updates ──────────────────────────────

    def _update_student_profile(self, student_id, reflection) -> StudentTeachingProfile:
        profile = self.db.query(StudentTeachingProfile).filter(
            StudentTeachingProfile.student_id == student_id
        ).first()

        if not profile:
            profile = StudentTeachingProfile(student_id=student_id)
            self.db.add(profile)

        # Decay old scores slightly, add new evidence
        style = reflection.teaching_style or "balanced"
        improvement = reflection.improvement_score or 0
        accuracy = reflection.accuracy or 0
        effectiveness = improvement * max(accuracy, 0.1)

        # Helper to safely decay a score (handle None)
        def _safe_decay(current, decay=0.95, learning_rate=0.05):
            current = current if current is not None else 0.5
            return current * decay + effectiveness * learning_rate

        # Update style scores based on which style was used
        if style == "analogy":
            profile.analogy_score = _safe_decay(profile.analogy_score)
        elif style == "socratic":
            profile.socratic_score = _safe_decay(profile.socratic_score)
        elif style == "practice":
            profile.practice_score = _safe_decay(profile.practice_score)

        # Update aggregate metrics
        profile.total_sessions = (profile.total_sessions or 0) + 1
        n = profile.total_sessions
        profile.avg_improvement = ((profile.avg_improvement or 0) * (n - 1) + improvement) / n

        # Confidence increases with more sessions
        profile.confidence = min(0.95, (profile.confidence or 0) + 0.05)

        # Determine preferred style from highest score
        scores = {
            "analogy": profile.analogy_score or 0.5,
            "socratic": profile.socratic_score or 0.5,
            "practice": profile.practice_score or 0.5,
            "technical": profile.technical_score or 0.5,
            "visual": profile.visual_score or 0.5,
        }
        profile.preferred_style = max(scores, key=scores.get)

        # Determine preferred difficulty
        if reflection.difficulty_level:
            profile.preferred_difficulty = reflection.difficulty_level

        return profile

    def _update_concept_profile(self, concept_id, reflection) -> ConceptTeachingProfile:
        profile = self.db.query(ConceptTeachingProfile).filter(
            ConceptTeachingProfile.concept_id == concept_id
        ).first()

        if not profile:
            profile = ConceptTeachingProfile(concept_id=concept_id)
            self.db.add(profile)

        # Update with session data
        profile.total_sessions = (profile.total_sessions or 0) + 1
        n = profile.total_sessions
        improvement = reflection.improvement_score or 0

        profile.avg_improvement = ((profile.avg_improvement or 0) * (n - 1) + improvement) / n
        profile.success_rate = ((profile.success_rate or 0) * (n - 1) + (1.0 if reflection.session_passed else 0.0)) / n

        # If this style worked well, record it
        if reflection.teaching_style and improvement > 0.1:
            profile.best_style = reflection.teaching_style
        if reflection.difficulty_level:
            profile.best_difficulty = reflection.difficulty_level

        return profile

    # ── Experiment tracking ────────────────────────────────────

    def _update_experiment_outcome(self, experiment_id: str, reflection):
        """Update an experiment record with the session outcome."""
        try:
            eid = uuid.UUID(experiment_id)
            exp = self.db.query(TeachingExperiment).filter(
                TeachingExperiment.id == eid
            ).first()
            if not exp:
                return

            exp.reflection_id = reflection.id
            exp.improvement_score = reflection.improvement_score or 0.0
            exp.outperformed_baseline = False

            # Check if experimental style beat the baseline
            baseline_sessions = self.db.query(TeachingReflection).join(
                TeachingExperiment,
                TeachingReflection.id == TeachingExperiment.reflection_id,
            ).filter(
                TeachingReflection.student_id == reflection.student_id,
                TeachingReflection.concept_id == reflection.concept_id,
                TeachingExperiment.chosen_style == exp.baseline_style,
                TeachingExperiment.outperformed_baseline == None,
            ).limit(5).all()

            if baseline_sessions:
                avg_baseline = sum(s.improvement_score or 0 for s in baseline_sessions) / len(baseline_sessions)
                if exp.improvement_score > avg_baseline:
                    exp.outperformed_baseline = True

        except Exception as e:
            logger.warning(f"Experiment update failed: {e}")

    def analyze_experiments(self, student_id: str, concept_id: str = "") -> dict:
        """Analyze experiment results to discover what works best."""
        query = self.db.query(TeachingExperiment)
        if student_id:
            query = query.filter(TeachingExperiment.student_id == uuid.UUID(student_id))
        if concept_id:
            query = query.filter(TeachingExperiment.concept_id == uuid.UUID(concept_id))

        experiments = query.order_by(TeachingExperiment.created_at.desc()).all()

        # Group by style
        style_results = {}
        for exp in experiments:
            style = exp.chosen_style
            if style not in style_results:
                style_results[style] = {
                    "attempts": 0,
                    "explorations": 0,
                    "exploitations": 0,
                    "total_improvement": 0.0,
                    "outperform_count": 0,
                }
            r = style_results[style]
            r["attempts"] += 1
            r["total_improvement"] += exp.improvement_score or 0
            if exp.is_exploration:
                r["explorations"] += 1
            else:
                r["exploitations"] += 1
            if exp.outperformed_baseline:
                r["outperform_count"] += 1

        # Compute averages
        for style, data in style_results.items():
            data["avg_improvement"] = round(
                data["total_improvement"] / max(data["attempts"], 1), 4
            )
            data["outperform_rate"] = round(
                data["outperform_count"] / max(data["attempts"], 1), 4
            )

        # Find best style by avg improvement
        best = None
        best_score = -1
        for style, data in style_results.items():
            if data["attempts"] >= 2 and data["avg_improvement"] > best_score:
                best = style
                best_score = data["avg_improvement"]

        return {
            "total_experiments": len(experiments),
            "best_discovered_style": best,
            "best_avg_improvement": best_score if best else None,
            "style_results": style_results,
            "recommendation": (
                f"Consider switching to '{best}' based on experiment data"
                if best else "Not enough data yet"
            ),
        }

    # ── Helpers ───────────────────────────────────────────────

    def _estimate_difficulty(self, strengths: list, attempts: int, passed: bool) -> str:
        if not passed:
            return "easy"
        if "exam_style" in strengths or "analysis" in strengths:
            return "hard"
        if "application" in strengths:
            return "medium"
        return "easy"
