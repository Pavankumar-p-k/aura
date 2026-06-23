"""Phase 8.3 — Personalized Teaching Policies

A policy engine that reads student state (mastery, velocity, forgetting risk,
style success rates) and decides the optimal teaching strategy.

Transitions AURA from "recommend a style" to "execute a context-aware policy."
"""
import uuid, json, logging, random
from datetime import datetime, timezone
from typing import Optional

from database import SessionLocal
from models import (
    TeachingPolicy, PolicyDecision, Concept, MasteryRecord,
    StudentTeachingProfile, ConceptTeachingProfile,
)
from services.long_term_model import LongTermModel
from services.reflection_agent import ReflectionAgent

logger = logging.getLogger(__name__)

ALL_STYLES = ["analogy", "visual", "technical", "socratic", "practice"]
ALL_DIFFICULTIES = ["easy", "medium", "hard"]
DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"


class TeachingPolicyEngine:
    """Context-aware teaching policy that decides how to teach."""

    def __init__(self):
        self.db = SessionLocal()

    def close(self):
        self.db.close()

    # ── Core decision ─────────────────────────────────────────

    def decide(self, student_id: str, concept_id: str) -> dict:
        """Read state, apply policy, return teaching decision."""
        sid = uuid.UUID(student_id)
        cid = uuid.UUID(concept_id) if concept_id else None

        # 1. Read current state ─────────────────────────────────
        state = self._read_state(sid, cid)
        if "error" in state:
            return state

        # 2. Get or create policy ───────────────────────────────
        policy = self._get_policy(sid)

        # 3. Apply policy rules ─────────────────────────────────
        decision = self._apply_policy(policy, state)

        # 4. Log decision ───────────────────────────────────────
        decision_record = PolicyDecision(
            id=uuid.uuid4(),
            student_id=sid,
            concept_id=cid,
            policy_id=policy.id,
            state_snapshot=state,
            chosen_style=decision["chosen_style"],
            chosen_difficulty=decision["chosen_difficulty"],
            is_exploration=decision["is_exploration"],
        )
        self.db.add(decision_record)
        policy.total_decisions = (policy.total_decisions or 0) + 1
        self.db.commit()

        decision["decision_id"] = str(decision_record.id)
        decision["state"] = state
        return decision

    def record_outcome(self, decision_id: str, improvement: float,
                        passed: bool, mastery_after: float):
        """Update a policy decision with its outcome."""
        did = uuid.UUID(decision_id)
        decision = self.db.query(PolicyDecision).filter(
            PolicyDecision.id == did
        ).first()
        if not decision:
            return

        decision.outcome_improvement = improvement
        decision.outcome_passed = passed
        decision.outcome_mastery_after = mastery_after
        self.db.commit()

        # Update policy based on outcome
        if decision.policy_id:
            self._update_policy_from_outcome(decision)

    def _update_policy_from_outcome(self, decision):
        """Adjust policy parameters based on outcome."""
        policy = self.db.query(TeachingPolicy).filter(
            TeachingPolicy.id == decision.policy_id
        ).first()
        if not policy:
            return

        improvement = decision.outcome_improvement or 0
        weights = dict(policy.style_weights or {})

        style = decision.chosen_style
        current = weights.get(style, 0.5)
        delta = improvement * 0.1
        new_weight = max(0.05, min(0.95, current + delta))
        weights[style] = round(new_weight, 4)

        total = sum(weights.values()) or 1
        for s in weights:
            weights[s] = round(weights[s] / total, 4)

        policy.style_weights = weights
        self.db.commit()

    # ── State reader ──────────────────────────────────────────

    def _read_state(self, student_id, concept_id) -> dict:
        """Read current student + concept state."""
        state = {"student_id": str(student_id)}

        if concept_id:
            state["concept_id"] = str(concept_id)

            # Current mastery
            mr = self.db.query(MasteryRecord).filter(
                MasteryRecord.student_id == student_id,
                MasteryRecord.concept_id == concept_id,
            ).first()
            state["mastery"] = mr.score if mr and mr.score else 0.0
            state["forgetting_risk"] = mr.forgetting_risk if mr and mr.forgetting_risk else 0.0
            state["interval_days"] = mr.interval_days if mr else 1

            # Longitudinal metrics
            ltm = LongTermModel()
            try:
                metrics = ltm.concept_metrics(str(student_id), str(concept_id))
                if "error" not in metrics:
                    state["velocity_30d"] = metrics["velocity_30d"]
                    state["acceleration"] = metrics["acceleration"]
                    state["retention_stability"] = metrics["retention_stability"]
                    state["projected_30d"] = metrics["projected_30d"]
                    state["session_count"] = metrics["session_count"]
                else:
                    state["velocity_30d"] = 0.0
                    state["acceleration"] = 0.0
                    state["retention_stability"] = 0.5
                    state["projected_30d"] = state["mastery"]
                    state["session_count"] = 0
            finally:
                ltm.close()

            # Student teaching profile
            ref = ReflectionAgent()
            try:
                sp = ref.get_student_profile(str(student_id))
                cp = ref.get_concept_profile(str(concept_id))
                state["student_profile"] = sp
                state["concept_profile"] = cp
            finally:
                ref.close()

        else:
            state["mastery"] = 0.0
            state["forgetting_risk"] = 0.0
            state["velocity_30d"] = 0.0

        return state

    # ── Policy application ────────────────────────────────────

    def _get_policy(self, student_id) -> TeachingPolicy:
        policy = self.db.query(TeachingPolicy).filter(
            TeachingPolicy.student_id == student_id
        ).first()

        if not policy:
            policy = TeachingPolicy(
                id=uuid.uuid4(),
                student_id=student_id,
                style_weights={"analogy": 0.20, "visual": 0.20,
                               "technical": 0.20, "socratic": 0.20,
                               "practice": 0.20},
            )
            self.db.add(policy)
            self.db.commit()
            self.db.flush()

        return policy

    def _apply_policy(self, policy: TeachingPolicy, state: dict) -> dict:
        """Apply policy rules to state → decision."""
        mastery = state.get("mastery", 0.0)
        forgetting_risk = state.get("forgetting_risk", 0.0)
        velocity = state.get("velocity_30d", 0.0)
        weights = policy.style_weights or {}

        # ── Context-based adjustments ──────────────────────────
        # Low mastery → prefer analogy (gentle introduction)
        if mastery < 0.3 and policy.low_mastery_strategy == "analogy_first":
            weights["analogy"] = (weights.get("analogy", 0.2) + 0.3)
            weights["technical"] = (weights.get("technical", 0.2) - 0.1)

        # High forgetting risk → prefer practice
        if forgetting_risk > 0.6 and policy.high_forgetting_strategy == "practice_heavy":
            weights["practice"] = (weights.get("practice", 0.2) + 0.3)
            weights["socratic"] = (weights.get("socratic", 0.2) - 0.1)

        # Negative velocity → increase review-style teaching
        if velocity < -0.01:
            weights["recall"] = (weights.get("practice", 0.2) + 0.2)

        # Normalize weights
        for s in ALL_STYLES:
            if s not in weights:
                weights[s] = 0.2
        total = sum(weights.values()) or 1
        for s in weights:
            weights[s] = max(0.01, weights[s] / total)

        # ── Choose style (exploit or explore) ──────────────────
        is_exploration = random.random() < (policy.exploration_rate or 0.20)

        if is_exploration:
            chosen_style = random.choice(ALL_STYLES)
        else:
            # Weighted random choice (softmax)
            r = random.random()
            cumsum = 0.0
            chosen_style = ALL_STYLES[0]
            for s in ALL_STYLES:
                cumsum += weights.get(s, 0.2)
                if r <= cumsum:
                    chosen_style = s
                    break

        # ── Choose difficulty ──────────────────────────────────
        if mastery < 0.3:
            chosen_difficulty = "easy"
        elif mastery > 0.7:
            chosen_difficulty = policy.difficulty_bias or "hard"
        else:
            chosen_difficulty = "medium"

        return {
            "chosen_style": chosen_style,
            "chosen_difficulty": chosen_difficulty,
            "is_exploration": is_exploration,
            "policy_id": str(policy.id),
            "style_probabilities": {s: round(w, 4) for s, w in weights.items()},
            "reasoning": self._explain_decision(mastery, forgetting_risk, velocity, chosen_style),
        }

    def _explain_decision(self, mastery, forgetting_risk, velocity, chosen_style) -> str:
        parts = []
        if mastery < 0.3:
            parts.append(f"mastery is low ({mastery:.0%}), using gentle introduction")
        if forgetting_risk > 0.6:
            parts.append(f"forgetting risk is high ({forgetting_risk:.0%}), reinforcing with practice")
        if velocity < -0.01:
            parts.append(f"velocity is negative ({velocity:.4f}), increasing review")
        if not parts:
            parts.append("standard policy applied")
        return f"Chose '{chosen_style}' because " + "; ".join(parts)

    # ── Policy introspection ───────────────────────────────────

    def get_policy(self, student_id: str) -> dict:
        policy = self._get_policy(uuid.UUID(student_id))
        return {
            "policy_id": str(policy.id),
            "exploration_rate": policy.exploration_rate,
            "style_weights": policy.style_weights,
            "difficulty_bias": policy.difficulty_bias,
            "low_mastery_strategy": policy.low_mastery_strategy,
            "high_forgetting_strategy": policy.high_forgetting_strategy,
            "total_decisions": policy.total_decisions,
        }

    def get_decision_history(self, student_id: str, limit: int = 20) -> list:
        sid = uuid.UUID(student_id)
        decisions = self.db.query(PolicyDecision).filter(
            PolicyDecision.student_id == sid
        ).order_by(PolicyDecision.created_at.desc()).limit(limit).all()

        return [{
            "id": str(d.id),
            "concept_id": str(d.concept_id) if d.concept_id else None,
            "chosen_style": d.chosen_style,
            "chosen_difficulty": d.chosen_difficulty,
            "is_exploration": d.is_exploration,
            "outcome_improvement": d.outcome_improvement,
            "outcome_passed": d.outcome_passed,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        } for d in decisions]
