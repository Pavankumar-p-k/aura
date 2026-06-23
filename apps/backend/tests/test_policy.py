# Test Phase 8.3 — Personalized Teaching Policies
import sys, os, json, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.teaching_policy import TeachingPolicyEngine
import models

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
import uuid
CONCEPT_ID = str(uuid.UUID("51d7910c-852f-48c1-9ee4-779a52b191f1"))

engine = TeachingPolicyEngine()

# ── Test 1: Get initial policy ────────────────────────────────
print("=" * 60)
print("Test 1: Get initial policy")
policy = engine.get_policy(DEFAULT_STUDENT)
print(f"  Policy: {json.dumps(policy, indent=2)}")
assert "policy_id" in policy
assert policy["exploration_rate"] == 0.20
print("  PASSED")

# ── Test 2: Make a decision ───────────────────────────────────
print()
print("=" * 60)
print("Test 2: Make first policy decision")
result = engine.decide(DEFAULT_STUDENT, CONCEPT_ID)
decision = result.get("decision", result)
print(f"  Chosen style:  {decision['chosen_style']}")
print(f"  Chosen difficulty: {decision['chosen_difficulty']}")
print(f"  Is exploration: {decision['is_exploration']}")
print(f"  Reasoning: {decision['reasoning']}")
assert "decision_id" in decision
assert decision["chosen_style"] in ["analogy", "visual", "technical", "socratic", "practice"]
assert decision["chosen_difficulty"] in ["easy", "medium", "hard"]
print("  PASSED")

# ── Test 3: Record outcome ────────────────────────────────────
print()
print("=" * 60)
print("Test 3: Record outcome")
engine.record_outcome(
    decision_id=decision["decision_id"],
    improvement=0.15,
    passed=True,
    mastery_after=0.65,
)
print("  PASSED")

# ── Test 4: Verify policy updated ─────────────────────────────
print()
print("=" * 60)
print("Test 4: Verify policy learned from outcome")
policy_after = engine.get_policy(DEFAULT_STUDENT)
print(f"  Style weights: {json.dumps(policy_after['style_weights'], indent=2)}")
print(f"  Total decisions: {policy_after['total_decisions']}")
assert policy_after["total_decisions"] >= 1
print("  PASSED")

# ── Test 5: View decision history ─────────────────────────────
print()
print("=" * 60)
print("Test 5: Decision history")
history = engine.get_decision_history(DEFAULT_STUDENT)
print(f"  Decisions found: {len(history)}")
for h in history[:3]:
    print(f"    - {h['chosen_style']}/{h['chosen_difficulty']} outcome={h['outcome_improvement']}")
assert len(history) >= 1
print("  PASSED")

# ── Test 6: Multiple decisions converge weights ───────────────
print()
print("=" * 60)
print("Test 6: Multiple decisions with outcomes converge weights")
improvement_scenarios = [
    ("analogy", 0.20, True),
    ("analogy", 0.30, True),
    ("analogy", 0.25, True),
    ("visual", -0.05, False),
    ("visual", -0.10, False),
]

for style, outcome_improvement, passed in improvement_scenarios:
    # Create a decision directly to control the chosen_style
    policy = engine._get_policy(uuid.UUID(DEFAULT_STUDENT))
    dec = models.PolicyDecision(
        id=uuid.uuid4(),
        student_id=uuid.UUID(DEFAULT_STUDENT),
        concept_id=uuid.UUID(CONCEPT_ID),
        policy_id=policy.id,
        state_snapshot={"mastery": 0.5},
        chosen_style=style,
        chosen_difficulty="medium",
        is_exploration=False,
    )
    engine.db.add(dec)
    engine.db.flush()
    # Now record outcome via the engine
    engine.record_outcome(
        decision_id=str(dec.id),
        improvement=outcome_improvement,
        passed=passed,
        mastery_after=0.6,
    )

final_policy = engine.get_policy(DEFAULT_STUDENT)
weights = final_policy["style_weights"]
print(f"  Final weights: {json.dumps(weights, indent=2)}")
# Analogy should be higher than visual after these outcomes
assert weights.get("analogy", 0) > weights.get("visual", 0), \
    f"Analogy ({weights.get('analogy')}) should be > visual ({weights.get('visual')}) after better outcomes"
print("  PASSED")

engine.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
