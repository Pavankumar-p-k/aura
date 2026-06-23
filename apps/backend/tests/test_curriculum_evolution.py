# Test Phase 8.4 — Adaptive Curriculum Evolution
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.curriculum_evolution import CurriculumEvolution
from services.curriculum_engine import CurriculumEngine
import uuid

DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"

engine = CurriculumEvolution()
ce = CurriculumEngine()

# Get or build curriculum
curricula = ce.list_curricula(DEFAULT_SUBJECT)
if curricula:
    curriculum_id = curricula[0]["id"]
else:
    result = ce.build_curriculum(DEFAULT_SUBJECT, name="Test Curriculum")
    curriculum_id = result["id"]
    curricula = [result]

print(f"Using curriculum: {curricula[0]['name']} (id: {curriculum_id})")
print(f"  Concepts: {curricula[0]['concept_count']}")
print(f"  Total minutes: {curricula[0]['total_minutes']}")

# ── Test 1: Analyze outcomes ──────────────────────────────────
print()
print("=" * 60)
print("Test 1: Analyze concept outcomes")
result = engine.analyze_concept_outcomes(curriculum_id)
assert "error" not in result, str(result)
print(f"  Analysis: {result['summary']}")
print(f"  Concepts analyzed: {len(result['concept_outcomes'])}")
for c in result["concept_outcomes"][:3]:
    print(f"    - #{c['sequence_order']} {c['concept_name']}: "
          f"pass={c['pass_rate']:.0%} fail={c['failure_rate']:.0%} "
          f"issues={c['issues']}")
print("  PASSED")

# ── Test 2: Suggest mutations ─────────────────────────────────
print()
print("=" * 60)
print("Test 2: Suggest mutations")
suggestions = engine.suggest_mutations(curriculum_id)
assert "error" not in suggestions, str(suggestions)
print(f"  Suggestions: {suggestions['summary']}")
for s in suggestions["suggestions"][:3]:
    print(f"    - [{s['priority']}] {s['suggestion'][:100]}...")
print("  PASSED")

# ── Test 3: Apply a mutation ──────────────────────────────────
print()
print("=" * 60)
print("Test 3: Apply time adjustment mutation")
if suggestions["suggestions"]:
    s = suggestions["suggestions"][0]
    s["curriculum_id"] = curriculum_id
    result = engine.apply_mutation(s)
    assert "error" not in result, str(result)
    print(f"  Mutation applied: {result['mutation_id']}")
    print(f"  Type: {result['mutation_type']}")
    print(f"  Changes: {result['changes']}")
    print("  PASSED")
else:
    print("  SKIPPED (no suggestions)")

# ── Test 4: View mutation history ─────────────────────────────
print()
print("=" * 60)
print("Test 4: Mutation history")
mutations = engine.get_mutations(curriculum_id)
print(f"  Mutations found: {len(mutations)}")
for m in mutations[:3]:
    print(f"    - {m['mutation_type']} applied={m['applied']}")
print("  PASSED")

engine.close()
ce.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
