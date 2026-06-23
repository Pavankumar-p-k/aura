"""Phase 8.4 — Adaptive Curriculum Evolution

Evidence-driven curriculum mutation based on aggregate student outcomes.
Detects problematic concepts and recommends actionable mutations.
"""
import uuid, logging, json
from datetime import datetime, timezone
from typing import Optional, List
from collections import defaultdict

from database import SessionLocal
from models import (
    Concept, ConceptDependency, Curriculum, CurriculumConcept,
    CurriculumMutation, TeachingReflection, MasteryRecord,
    ConceptDifficulty, Subject, GraphVersion,
)
from sqlalchemy import func as sa_func

logger = logging.getLogger(__name__)

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"
DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"

FAILURE_THRESHOLD = 0.4  # Concepts with >40% failure rate are problematic
DROPOUT_THRESHOLD = 0.3  # Concepts where >30% of students drop are problematic


class CurriculumEvolution:
    """Analyzes student outcomes and evolves curricula adaptively."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Outcome analysis ──────────────────────────────────────

    def analyze_concept_outcomes(self, curriculum_id: str) -> dict:
        """Analyze student outcomes per concept in a curriculum."""
        cid = uuid.UUID(curriculum_id)
        curriculum = self.db.query(Curriculum).filter(Curriculum.id == cid).first()
        if not curriculum:
            return {"error": "Curriculum not found"}

        concepts = self.db.query(CurriculumConcept).filter(
            CurriculumConcept.curriculum_id == cid
        ).order_by(CurriculumConcept.sequence_order).all()

        results = []
        for cc in concepts:
            reflections = self.db.query(TeachingReflection).filter(
                TeachingReflection.concept_id == cc.concept_id
            ).all()

            n_total = len(reflections)
            n_passed = sum(1 for r in reflections if r.session_passed)
            n_failed = n_total - n_passed
            avg_improvement = (
                sum(r.improvement_score or 0 for r in reflections) / max(n_total, 1)
            )
            accuracies = [r.accuracy or 0 for r in reflections]
            avg_accuracy = sum(accuracies) / max(len(accuracies), 1)

            # Dropout estimate: students who started but never reached this concept
            total_students = len(set(
                str(r.student_id) for r in self.db.query(TeachingReflection).all()
            )) or 1
            students_reached = len(set(
                str(r.student_id) for r in reflections
            ))
            dropout_rate = 1.0 - (students_reached / total_students)

            # Difficulty from ConceptDifficulty table
            diff = self.db.query(ConceptDifficulty).filter(
                ConceptDifficulty.concept_id == cc.concept_id
            ).first()

            # Prerequisite info
            prereqs = self.db.query(ConceptDependency).filter(
                ConceptDependency.to_concept_id == cc.concept_id
            ).all()
            prereq_success = 0.0
            prereq_names = []
            for p in prereqs:
                prereq_refs = self.db.query(TeachingReflection).filter(
                    TeachingReflection.concept_id == p.from_concept_id
                ).all()
                prereq_pass_rate = sum(
                    1 for r in prereq_refs if r.session_passed
                ) / max(len(prereq_refs), 1)
                prereq_success += prereq_pass_rate
                prereq_names.append(
                    self.db.query(Concept).filter(
                        Concept.id == p.from_concept_id
                    ).first().name if self.db.query(Concept).filter(
                        Concept.id == p.from_concept_id
                    ).first() else "Unknown"
                )
            avg_prereq_success = prereq_success / max(len(prereq_names), 1)

            failure_rate = n_failed / max(n_total, 1)

            results.append({
                "concept_id": str(cc.concept_id),
                "concept_name": self.db.query(Concept).filter(
                    Concept.id == cc.concept_id
                ).first().name if self.db.query(Concept).filter(
                    Concept.id == cc.concept_id
                ).first() else "Unknown",
                "sequence_order": cc.sequence_order,
                "estimated_minutes": cc.estimated_minutes,
                "total_sessions": n_total,
                "failure_rate": round(failure_rate, 4),
                "pass_rate": round(n_passed / max(n_total, 1), 4),
                "avg_improvement": round(avg_improvement, 4),
                "avg_accuracy": round(avg_accuracy, 4),
                "dropout_rate": round(dropout_rate, 4),
                "difficulty_score": round(diff.difficulty_score, 4) if diff else None,
                "avg_prereq_success": round(avg_prereq_success, 4),
                "prerequisites": prereq_names,
                "is_problematic": (
                    failure_rate > FAILURE_THRESHOLD or
                    dropout_rate > DROPOUT_THRESHOLD
                ),
                "issues": self._detect_issues(
                    failure_rate, dropout_rate, avg_improvement,
                    avg_prereq_success, cc.estimated_minutes or 15,
                    n_total,
                ),
            })

        return {
            "curriculum_id": curriculum_id,
            "curriculum_name": curriculum.name,
            "total_concepts": len(results),
            "concept_outcomes": results,
            "summary": self._summary(results),
        }

    def _detect_issues(self, failure_rate, dropout_rate, avg_improvement,
                        avg_prereq_success, estimated_minutes, n_sessions) -> list:
        issues = []
        if n_sessions < 3:
            issues.append("insufficient_data")
            return issues
        if failure_rate > FAILURE_THRESHOLD:
            issues.append("high_failure_rate")
        if dropout_rate > DROPOUT_THRESHOLD:
            issues.append("high_dropout")
        if avg_improvement < 0.05:
            issues.append("low_improvement")
        if avg_prereq_success < 0.5 and failure_rate > FAILURE_THRESHOLD:
            issues.append("weak_prerequisites")
        if failure_rate > FAILURE_THRESHOLD and estimated_minutes < 20:
            issues.append("underestimated_time")
        return issues

    def _summary(self, results: list) -> dict:
        total = len(results)
        with_data = [r for r in results if r["total_sessions"] >= 3]
        problematic = [r for r in with_data if r["is_problematic"]]

        return {
            "total_concepts": total,
            "concepts_with_data": len(with_data),
            "problematic_concepts": len(problematic),
            "overall_health": (
                "good" if len(problematic) == 0 else
                "needs_attention" if len(problematic) <= total * 0.2 else
                "critical"
            ),
            "avg_pass_rate": round(
                sum(r["pass_rate"] for r in with_data) / max(len(with_data), 1), 4
            ) if with_data else 0,
            "avg_failure_rate": round(
                sum(r["failure_rate"] for r in with_data) / max(len(with_data), 1), 4
            ) if with_data else 0,
        }

    # ── Mutation generation ────────────────────────────────────

    def suggest_mutations(self, curriculum_id: str) -> dict:
        """Generate evidence-based curriculum mutation suggestions."""
        analysis = self.analyze_concept_outcomes(curriculum_id)
        if "error" in analysis:
            return analysis

        suggestions = []
        for c in analysis["concept_outcomes"]:
            if not c["is_problematic"]:
                continue
            if "insufficient_data" in c["issues"]:
                continue

            for issue in c["issues"]:
                suggestion = self._mutation_for_issue(issue, c, curriculum_id)
                if suggestion:
                    suggestions.append(suggestion)

        return {
            "curriculum_id": curriculum_id,
            "curriculum_name": analysis.get("curriculum_name"),
            "suggestions": suggestions,
            "summary": {
                "total_suggestions": len(suggestions),
                "high_priority": sum(
                    1 for s in suggestions if s["priority"] == "high"
                ),
                "medium_priority": sum(
                    1 for s in suggestions if s["priority"] == "medium"
                ),
            },
        }

    def _mutation_for_issue(self, issue: str, concept: dict,
                             curriculum_id: str) -> Optional[dict]:
        cid = uuid.UUID(curriculum_id)
        concid = uuid.UUID(concept["concept_id"])

        if issue == "high_failure_rate":
            return {
                "mutation_type": "adjust_time",
                "concept_id": concept["concept_id"],
                "suggestion": (
                    f"Increase time allocation for '{concept['concept_name']}' "
                    f"from {concept['estimated_minutes']} to "
                    f"{concept['estimated_minutes'] + 10} min (high failure rate)"
                ),
                "priority": "high",
                "evidence": {
                    "failure_rate": concept["failure_rate"],
                    "pass_rate": concept["pass_rate"],
                    "estimated_minutes": concept["estimated_minutes"],
                    "suggested_minutes": concept["estimated_minutes"] + 10,
                },
            }

        elif issue == "high_dropout":
            return {
                "mutation_type": "add_review_node",
                "concept_id": concept["concept_id"],
                "suggestion": (
                    f"Add review node before '{concept['concept_name']}' "
                    f"(high dropout rate: {concept['dropout_rate']:.0%})"
                ),
                "priority": "high",
                "evidence": {
                    "dropout_rate": concept["dropout_rate"],
                },
            }

        elif issue == "weak_prerequisites":
            prereqs = concept.get("prerequisites", [])
            return {
                "mutation_type": "add_prerequisite",
                "concept_id": concept["concept_id"],
                "suggestion": (
                    f"Strengthen prerequisites for '{concept['concept_name']}': "
                    f"prerequisite success rate is {concept['avg_prereq_success']:.0%}. "
                    f"Current: {', '.join(prereqs) if prereqs else 'none'}. "
                    "Add more prerequisite reinforcement."
                ),
                "priority": "medium",
                "evidence": {
                    "avg_prereq_success": concept["avg_prereq_success"],
                    "prerequisites": prereqs,
                    "failure_rate": concept["failure_rate"],
                },
            }

        elif issue == "low_improvement":
            return {
                "mutation_type": "reorder",
                "concept_id": concept["concept_id"],
                "suggestion": (
                    f"Consider moving '{concept['concept_name']}' later in the "
                    f"curriculum (avg improvement only {concept['avg_improvement']:.2f})"
                ),
                "priority": "medium",
                "evidence": {
                    "avg_improvement": concept["avg_improvement"],
                    "avg_accuracy": concept["avg_accuracy"],
                },
            }

        elif issue == "underestimated_time":
            return {
                "mutation_type": "adjust_time",
                "concept_id": concept["concept_id"],
                "suggestion": (
                    f"Increase time for '{concept['concept_name']}' "
                    f"from {concept['estimated_minutes']} to "
                    f"{concept['estimated_minutes'] + 15} min "
                    "(underestimated for observed failure rate)"
                ),
                "priority": "medium",
                "evidence": {
                    "failure_rate": concept["failure_rate"],
                    "estimated_minutes": concept["estimated_minutes"],
                    "suggested_minutes": concept["estimated_minutes"] + 15,
                },
            }

        return None

    # ── Mutation application ──────────────────────────────────

    def apply_mutation(self, suggestion: dict) -> dict:
        """Apply a curriculum mutation. Records previous state for rollback."""
        cid = uuid.UUID(suggestion.get("curriculum_id", ""))
        if not cid:
            return {"error": "No curriculum_id in suggestion"}

        concid = uuid.UUID(suggestion["concept_id"]) if suggestion.get("concept_id") else None

        mutation = CurriculumMutation(
            id=uuid.uuid4(),
            curriculum_id=cid,
            concept_id=concid,
            mutation_type=suggestion["mutation_type"],
            evidence=suggestion.get("evidence"),
            previous_state=self._capture_state(cid, concid),
        )
        self.db.add(mutation)
        self.db.flush()

        # Apply the change
        result = self._execute_mutation(mutation, suggestion)
        if "error" in result:
            self.db.rollback()
            return result

        mutation.applied = True
        mutation.applied_at = datetime.now(timezone.utc)
        mutation.new_state = result.get("new_state")
        self.db.commit()

        return {
            "ok": True,
            "mutation_id": str(mutation.id),
            "mutation_type": suggestion["mutation_type"],
            "description": suggestion["suggestion"],
            "changes": result.get("changes", []),
        }

    def _capture_state(self, curriculum_id, concept_id=None):
        """Capture current curriculum state for rollback."""
        state = {"curriculum_id": str(curriculum_id)}

        concepts = self.db.query(CurriculumConcept).filter(
            CurriculumConcept.curriculum_id == curriculum_id
        ).order_by(CurriculumConcept.sequence_order).all()

        state["concepts"] = [
            {
                "id": str(cc.id),
                "concept_id": str(cc.concept_id),
                "sequence_order": cc.sequence_order,
                "estimated_minutes": cc.estimated_minutes,
                "required": cc.required,
            }
            for cc in concepts
        ]

        if concept_id:
            state["target_concept"] = str(concept_id)

        return state

    def _execute_mutation(self, mutation, suggestion) -> dict:
        """Execute a single mutation."""
        mtype = mutation.mutation_type
        concid = mutation.concept_id
        cid = mutation.curriculum_id
        evidence = suggestion.get("evidence", {})

        if mtype == "adjust_time":
            suggested = evidence.get("suggested_minutes", 25)
            cc = self.db.query(CurriculumConcept).filter(
                CurriculumConcept.curriculum_id == cid,
                CurriculumConcept.concept_id == concid,
            ).first()
            if not cc:
                return {"error": "Concept not found in curriculum"}
            old = cc.estimated_minutes
            cc.estimated_minutes = suggested
            return {
                "changes": [{
                    "type": "time_adjustment",
                    "concept_id": str(concid),
                    "from": old,
                    "to": suggested,
                }],
                "new_state": self._capture_state(cid, concid),
            }

        elif mtype == "add_review_node":
            # Insert a review concept before this one
            cc = self.db.query(CurriculumConcept).filter(
                CurriculumConcept.curriculum_id == cid,
                CurriculumConcept.concept_id == concid,
            ).first()
            if not cc:
                return {"error": "Concept not found in curriculum"}
            new_order = cc.sequence_order

            # Shift following concepts down
            self.db.query(CurriculumConcept).filter(
                CurriculumConcept.curriculum_id == cid,
                CurriculumConcept.sequence_order >= new_order,
            ).update(
                {CurriculumConcept.sequence_order: CurriculumConcept.sequence_order + 1},
                synchronize_session=False,
            )

            # Create review node (same concept, marked as review)
            review = CurriculumConcept(
                id=uuid.uuid4(),
                curriculum_id=cid,
                concept_id=concid,
                sequence_order=new_order,
                required=False,
                estimated_minutes=10,
            )
            self.db.add(review)

            return {
                "changes": [{
                    "type": "review_node_added",
                    "concept_id": str(concid),
                    "inserted_at_order": new_order,
                }],
                "new_state": self._capture_state(cid, concid),
            }

        elif mtype == "add_prerequisite":
            # Flag concept as needing stronger prereqs (marker only)
            # In a real system this would link to additional content
            return {
                "changes": [{
                    "type": "prerequisite_flagged",
                    "concept_id": str(concid),
                    "message": "Prerequisite reinforcement needed",
                }],
                "new_state": self._capture_state(cid, concid),
            }

        elif mtype == "reorder":
            # Move concept 2 positions later
            cc = self.db.query(CurriculumConcept).filter(
                CurriculumConcept.curriculum_id == cid,
                CurriculumConcept.concept_id == concid,
            ).first()
            if not cc:
                return {"error": "Concept not found in curriculum"}
            old_order = cc.sequence_order
            new_order = min(
                old_order + 2,
                self.db.query(sa_func.max(CurriculumConcept.sequence_order)).filter(
                    CurriculumConcept.curriculum_id == cid
                ).scalar() or old_order,
            )

            if old_order != new_order:
                # Shift intermediate concepts up
                self.db.query(CurriculumConcept).filter(
                    CurriculumConcept.curriculum_id == cid,
                    CurriculumConcept.sequence_order > old_order,
                    CurriculumConcept.sequence_order <= new_order,
                ).update(
                    {CurriculumConcept.sequence_order: CurriculumConcept.sequence_order - 1},
                    synchronize_session=False,
                )
                cc.sequence_order = new_order

            return {
                "changes": [{
                    "type": "reorder",
                    "concept_id": str(concid),
                    "from_order": old_order,
                    "to_order": new_order,
                }],
                "new_state": self._capture_state(cid, concid),
            }

        return {"error": f"Unknown mutation type: {mtype}"}

    # ── Introspection ─────────────────────────────────────────

    def get_mutations(self, curriculum_id: str) -> list:
        cid = uuid.UUID(curriculum_id)
        mutations = self.db.query(CurriculumMutation).filter(
            CurriculumMutation.curriculum_id == cid
        ).order_by(CurriculumMutation.created_at.desc()).all()

        return [{
            "id": str(m.id),
            "mutation_type": m.mutation_type,
            "concept_id": str(m.concept_id) if m.concept_id else None,
            "applied": m.applied,
            "outcome_score": m.outcome_score,
            "applied_at": m.applied_at.isoformat() if m.applied_at else None,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        } for m in mutations]

    def evaluate_mutation_outcome(self, mutation_id: str) -> dict:
        """Check if a mutation improved outcomes."""
        mid = uuid.UUID(mutation_id)
        mutation = self.db.query(CurriculumMutation).filter(
            CurriculumMutation.id == mid
        ).first()
        if not mutation:
            return {"error": "Mutation not found"}

        if not mutation.applied:
            return {"error": "Mutation not yet applied"}

        # Compare pass rates before and after
        concid = mutation.concept_id
        applied_at = mutation.applied_at

        if not concid or not applied_at:
            return {"error": "No concept or timestamp data"}

        before = self.db.query(TeachingReflection).filter(
            TeachingReflection.concept_id == concid,
            TeachingReflection.created_at < applied_at,
        ).all()
        after = self.db.query(TeachingReflection).filter(
            TeachingReflection.concept_id == concid,
            TeachingReflection.created_at >= applied_at,
        ).all()

        before_pass_rate = sum(
            1 for r in before if r.session_passed
        ) / max(len(before), 1)
        after_pass_rate = sum(
            1 for r in after if r.session_passed
        ) / max(len(after), 1)

        improvement = after_pass_rate - before_pass_rate

        # Store outcome
        mutation.outcome_score = improvement
        self.db.commit()

        return {
            "mutation_id": mutation_id,
            "concept_id": str(concid),
            "before_pass_rate": round(before_pass_rate, 4),
            "after_pass_rate": round(after_pass_rate, 4),
            "improvement": round(improvement, 4),
            "sessions_before": len(before),
            "sessions_after": len(after),
        }
