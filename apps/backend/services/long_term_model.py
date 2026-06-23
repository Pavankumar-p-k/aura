"""Phase 8.2 — Long-Term Learning Model

Longitudinal analytics that track learning velocity, acceleration,
retention stability, concept difficulty, and mastery projections.

Transforms AURA from session-reactive to trajectory-predictive.
"""
import uuid, logging, math
from datetime import datetime, timezone, timedelta
from typing import Optional

from database import SessionLocal
from models import (
    ConceptMasterySnapshot, MasteryRecord, TeachingReflection,
    LearningTrajectory, ConceptDifficulty, Concept, Subject,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"


class LongTermModel:
    """Computes longitudinal learning metrics and projections."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Student overview ──────────────────────────────────────

    def student_overview(self, student_id: str, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Full longitudinal profile for a student across all concepts."""
        sid = uuid.UUID(student_id)
        subid = uuid.UUID(subject_id)

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        total_velocity_30d = 0.0
        total_retention = 0.0
        concept_metrics = []
        concept_count = 0

        for c in concepts:
            metrics = self._concept_metrics(sid, c.id)
            if metrics:
                concept_metrics.append(metrics)
                total_velocity_30d += metrics["velocity_30d"]
                total_retention += metrics["retention_stability"]
                concept_count += 1

        # Aggregate
        avg_velocity = total_velocity_30d / max(concept_count, 1)
        avg_retention = total_retention / max(concept_count, 1)

        # Sort: weakest first (lowest velocity)
        concept_metrics.sort(key=lambda x: x["velocity_30d"])

        # Compute risk indicators
        at_risk = [m for m in concept_metrics if m["velocity_30d"] < 0]
        accelerating = [m for m in concept_metrics if m["acceleration"] > 0]

        return {
            "student_id": student_id,
            "subject_id": subject_id,
            "overall_velocity": round(avg_velocity, 4),
            "overall_retention_stability": round(avg_retention, 4),
            "concepts_tracked": concept_count,
            "projected_overall_30d": self._project_all(concept_metrics, 30),
            "projected_overall_90d": self._project_all(concept_metrics, 90),
            "at_risk_concepts": len(at_risk),
            "accelerating_concepts": len(accelerating),
            "weakest_concepts": [
                {"concept_id": str(m["concept_id"]), "concept_name": m["concept_name"],
                 "velocity": round(m["velocity_30d"], 4)}
                for m in concept_metrics[:5]
            ],
            "strongest_concepts": [
                {"concept_id": str(m["concept_id"]), "concept_name": m["concept_name"],
                 "velocity": round(m["velocity_30d"], 4)}
                for m in concept_metrics[-5:][::-1]
            ],
            "recommendation": self._overview_recommendation(avg_velocity, at_risk, concept_count),
        }

    def _project_all(self, concept_metrics: list, days: int) -> float:
        """Project average mastery across all concepts."""
        if not concept_metrics:
            return 0.0
        total_proj = 0.0
        for m in concept_metrics:
            total_proj += min(1.0, m["current_mastery"] + m["velocity_30d"] * days)
        return round(total_proj / len(concept_metrics), 4)

    def _overview_recommendation(self, avg_velocity, at_risk, total):
        if avg_velocity < 0:
            return f"Learning is declining (velocity={avg_velocity:.4f}). {len(at_risk)} concepts need immediate review."
        if len(at_risk) > total * 0.3:
            return f"Significant decay in {len(at_risk)} concepts. Increase review frequency."
        if avg_velocity < 0.005:
            return "Learning is stable but slow. Consider increasing daily study time."
        return f"Positive trajectory (velocity={avg_velocity:.4f}). Maintain current pace."

    # ── Per-concept metrics ───────────────────────────────────

    def concept_metrics(self, student_id: str, concept_id: str) -> dict:
        """Get detailed longitudinal metrics for one concept."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)
        return self._concept_metrics(sid, cid) or {"error": "No data"}

    def _concept_metrics(self, student_id, concept_id) -> Optional[dict]:
        """Compute all longitudinal metrics for a (student, concept) pair."""
        now = datetime.now(timezone.utc)

        concept = self.db.query(Concept).filter(Concept.id == concept_id).first()
        if not concept:
            return None

        # Get mastery snapshots
        snapshots = self.db.query(ConceptMasterySnapshot).filter(
            ConceptMasterySnapshot.student_id == student_id,
            ConceptMasterySnapshot.concept_id == concept_id,
        ).order_by(ConceptMasterySnapshot.timestamp).all()

        # Get current mastery
        mr = self.db.query(MasteryRecord).filter(
            MasteryRecord.student_id == student_id,
            MasteryRecord.concept_id == concept_id,
        ).first()
        current_mastery = mr.score if mr and mr.score else 0.0

        # Get session data
        reflections = self.db.query(TeachingReflection).filter(
            TeachingReflection.student_id == student_id,
            TeachingReflection.concept_id == concept_id,
        ).order_by(TeachingReflection.created_at).all()

        # ── Compute velocity ────────────────────────────────────
        # 7-day velocity
        mastery_7d_ago = self._mastery_at(snapshots, now - timedelta(days=7))
        velocity_7d = (current_mastery - mastery_7d_ago) / 7 if mastery_7d_ago >= 0 else 0.0

        # 30-day velocity
        mastery_30d_ago = self._mastery_at(snapshots, now - timedelta(days=30))
        velocity_30d = (current_mastery - mastery_30d_ago) / 30 if mastery_30d_ago >= 0 else 0.0

        # ── Acceleration ────────────────────────────────────────
        # velocity_30d over last 60 days minus last 30 days
        mastery_60d_ago = self._mastery_at(snapshots, now - timedelta(days=60))
        if mastery_60d_ago >= 0 and mastery_30d_ago >= 0:
            velocity_early = (mastery_30d_ago - mastery_60d_ago) / 30
            acceleration = velocity_30d - velocity_early
        else:
            acceleration = 0.0

        # ── Retention stability ─────────────────────────────────
        retention = self._retention_stability(snapshots, mr)

        # ── Projections ─────────────────────────────────────────
        projected_30d = min(1.0, max(0.0, current_mastery + velocity_30d * 30))
        projected_90d = min(1.0, max(0.0, current_mastery + velocity_30d * 90))

        # ── Session stats ──────────────────────────────────────
        session_count = len(reflections)
        avg_improvement = 0.0
        if reflections:
            avg_improvement = sum(
                r.improvement_score or 0 for r in reflections
            ) / len(reflections)

        return {
            "concept_id": str(concept_id),
            "concept_name": concept.name,
            "current_mastery": round(current_mastery, 4),
            "velocity_7d": round(velocity_7d, 6),
            "velocity_30d": round(velocity_30d, 6),
            "acceleration": round(acceleration, 6),
            "retention_stability": round(retention, 4),
            "projected_30d": round(projected_30d, 4),
            "projected_90d": round(projected_90d, 4),
            "session_count": session_count,
            "avg_improvement": round(avg_improvement, 4),
            "snapshot_count": len(snapshots),
        }

    @staticmethod
    def _mastery_at(snapshots: list, target_time: datetime) -> float:
        """Get mastery score closest to target_time (before it)."""
        if not snapshots:
            return -1
        best = None
        best_delta = None
        for s in snapshots:
            if not s.timestamp:
                continue
            delta = abs((s.timestamp - target_time).total_seconds())
            if best is None or delta < best_delta:
                best = s.score
                best_delta = delta
        return best if best is not None else -1

    @staticmethod
    def _retention_stability(snapshots: list, mr) -> float:
        """Compare actual mastery trajectory vs expected SM-2 retention."""
        if not mr or not mr.score:
            return 0.5

        # Simple heuristic: how recent snapshots compare to current
        if len(snapshots) < 2:
            return 0.5

        recent = [s for s in snapshots[-5:] if s.score is not None]
        if len(recent) < 2:
            return 0.5

        # Compute trend: are later snapshots higher?
        scores = [s.score for s in recent]
        upward = sum(1 for i in range(1, len(scores)) if scores[i] > scores[i - 1])
        stability = upward / max(len(scores) - 1, 1)

        # Penalize if current is much lower than peak
        peak = max(scores)
        if mr.score and peak > mr.score + 0.15:
            stability *= 0.5

        return stability

    # ── Compute & cache trajectories ──────────────────────────

    def compute_trajectories(self, student_id: str, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Compute and cache trajectories for all concepts for a student."""
        sid = uuid.UUID(student_id)
        subid = uuid.UUID(subject_id)

        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        # Clear old trajectories
        self.db.query(LearningTrajectory).filter(
            LearningTrajectory.student_id == sid
        ).delete(synchronize_session=False)
        self.db.commit()

        computed = 0
        for c in concepts:
            metrics = self._concept_metrics(sid, c.id)
            if not metrics:
                continue

            traj = LearningTrajectory(
                id=uuid.uuid4(),
                student_id=sid,
                concept_id=c.id,
                velocity_7d=metrics["velocity_7d"],
                velocity_30d=metrics["velocity_30d"],
                acceleration=metrics["acceleration"],
                retention_stability=metrics["retention_stability"],
                projected_30d=metrics["projected_30d"],
                projected_90d=metrics["projected_90d"],
                session_count=metrics["session_count"],
                avg_improvement=metrics["avg_improvement"],
            )
            self.db.add(traj)
            computed += 1

        self.db.commit()
        return {
            "student_id": student_id,
            "trajectories_computed": computed,
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }

    def get_cached_trajectories(self, student_id: str) -> list:
        """Get cached trajectories for a student."""
        sid = uuid.UUID(student_id)
        trajs = self.db.query(LearningTrajectory).filter(
            LearningTrajectory.student_id == sid
        ).all()

        return [{
            "concept_id": str(t.concept_id),
            "velocity_7d": t.velocity_7d,
            "velocity_30d": t.velocity_30d,
            "acceleration": t.acceleration,
            "retention_stability": t.retention_stability,
            "projected_30d": t.projected_30d,
            "projected_90d": t.projected_90d,
            "session_count": t.session_count,
        } for t in trajs]

    # ── Concept difficulty ────────────────────────────────────

    def compute_concept_difficulties(self, subject_id: str = DEFAULT_SUBJECT) -> dict:
        """Compute objective difficulty for each concept from aggregate outcomes."""
        subid = uuid.UUID(subject_id)
        concepts = self.db.query(Concept).filter(
            Concept.subject_id == subid
        ).all()

        # Clear old difficulties
        self.db.query(ConceptDifficulty).filter(
            ConceptDifficulty.concept_id.in_([c.id for c in concepts])
        ).delete(synchronize_session=False)
        self.db.commit()

        computed = 0
        for c in concepts:
            # Get all reflections for this concept
            reflections = self.db.query(TeachingReflection).filter(
                TeachingReflection.concept_id == c.id
            ).all()

            if not reflections:
                continue

            # Compute metrics from aggregate
            total_attempts = sum(r.total_attempts or 0 for r in reflections)
            total_sessions = len(reflections)
            avg_attempts = total_attempts / max(total_sessions, 1)

            # Retention: average improvement
            improvements = [r.improvement_score or 0 for r in reflections]
            avg_improvement = sum(improvements) / max(len(improvements), 1)

            # Pass rate
            passes = sum(1 for r in reflections if r.session_passed)
            pass_rate = passes / max(total_sessions, 1)

            # Difficulty: low pass rate + high attempts = harder
            # Normalize to 0-1
            attempt_factor = min(1.0, avg_attempts / 5)
            pass_factor = 1.0 - pass_rate
            difficulty = 0.5 + 0.25 * attempt_factor + 0.25 * pass_factor

            # Unique students
            student_ids = set(str(r.student_id) for r in reflections)
            student_count = len(student_ids)

            diff = ConceptDifficulty(
                concept_id=c.id,
                difficulty_score=round(min(1.0, max(0.0, difficulty)), 4),
                avg_attempts=round(avg_attempts, 2),
                avg_retention=round(avg_improvement, 4),
                student_count=student_count,
            )
            self.db.add(diff)
            computed += 1

        self.db.commit()
        return {
            "subject_id": subject_id,
            "difficulties_computed": computed,
            "computed_at": datetime.now(timezone.utc).isoformat(),
        }

    def get_concept_difficulties(self, subject_id: str = DEFAULT_SUBJECT) -> list:
        """Get all concept difficulties sorted hardest first."""
        subid = uuid.UUID(subject_id)
        difficulties = self.db.query(ConceptDifficulty).join(
            Concept, ConceptDifficulty.concept_id == Concept.id
        ).filter(
            Concept.subject_id == subid
        ).order_by(ConceptDifficulty.difficulty_score.desc()).all()

        return [{
            "concept_id": str(d.concept_id),
            "concept_name": self.db.query(Concept.name).filter(
                Concept.id == d.concept_id
            ).scalar() or "Unknown",
            "difficulty_score": d.difficulty_score,
            "avg_attempts": d.avg_attempts,
            "avg_retention": d.avg_retention,
            "student_count": d.student_count,
        } for d in difficulties]

    # ── Retention curve ───────────────────────────────────────

    def retention_curve(self, student_id: str, concept_id: str, days: int = 90) -> dict:
        """Get the retention curve (snapshot history) for a concept."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id)
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        snapshots = self.db.query(ConceptMasterySnapshot).filter(
            ConceptMasterySnapshot.student_id == sid,
            ConceptMasterySnapshot.concept_id == cid,
            ConceptMasterySnapshot.timestamp >= cutoff,
        ).order_by(ConceptMasterySnapshot.timestamp).all()

        concept = self.db.query(Concept).filter(Concept.id == cid).first()

        points = [{
            "timestamp": s.timestamp.isoformat() if s.timestamp else None,
            "score": s.score,
        } for s in snapshots]

        return {
            "concept_id": concept_id,
            "concept_name": concept.name if concept else "Unknown",
            "data_points": len(points),
            "curve": points,
        }
