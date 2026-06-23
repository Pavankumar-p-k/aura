# Test Phase 8.5 — Autonomous Semester Coach
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.semester_coach import SemesterCoach

DEFAULT_STUDENT = "00000000-0000-0000-0000-000000000000"
DEFAULT_SUBJECT = "00000000-0000-0000-0000-000000000000"

coach = SemesterCoach()

# ── Test 1: Daily check-in ───────────────────────────────────
print("=" * 60)
print("Test 1: Daily check-in")
result = coach.daily_checkin(DEFAULT_STUDENT, DEFAULT_SUBJECT)
assert "error" not in result, str(result)
print(f"  At risk: {result['at_risk']}")
print(f"  Risk factors: {result['risk_factors']}")
print(f"  Streak days: {result['streak_days']}")
print(f"  Has sessions today: {result['state']['has_sessions_today']}")
print(f"  Avg mastery: {result['state'].get('avg_mastery', 'N/A')}")
print(f"  Plan generated: {result.get('plan') is not None}")
print(f"  Interventions: {len(result.get('interventions', []))}")
for inv in result.get("interventions", []):
    print(f"    - [{inv['severity']}] {inv['title']}: {inv['message'][:80]}...")
assert "state" in result
assert "plan" in result
print("  PASSED")

# ── Test 2: Semester overview ────────────────────────────────
print()
print("=" * 60)
print("Test 2: Semester overview")
overview = coach.semester_overview(DEFAULT_SUBJECT)
assert "error" not in overview, str(overview)
print(f"  Total students: {overview['total_students']}")
print(f"  At risk: {overview['at_risk_students']}")
print(f"  Avg streak: {overview['avg_streak']}")
for s in overview["students"][:3]:
    print(f"    - {s['name']}: at_risk={s['at_risk']}, streak={s['streak_days']}, "
          f"mastery={s['avg_mastery']}")
print("  PASSED")

# ── Test 3: Get interventions ────────────────────────────────
print()
print("=" * 60)
print("Test 3: Get interventions")
interventions = coach.get_interventions(DEFAULT_STUDENT)
print(f"  Interventions found: {len(interventions)}")
for inv in interventions[:3]:
    print(f"    - [{inv['severity']}] {inv['title']} (acked={inv['acked']})")
print("  PASSED")

# ── Test 4: Ack intervention ─────────────────────────────────
print()
print("=" * 60)
print("Test 4: Acknowledge intervention")
if interventions:
    iid = interventions[0]["id"]
    result = coach.ack_intervention(iid)
    assert "error" not in result, str(result)
    print(f"  Acked: {iid}")
    updated = coach.get_interventions(DEFAULT_STUDENT, limit=1)
    assert updated[0]["acked"] == True
    print("  PASSED")
else:
    print("  SKIPPED (no interventions)")

coach.close()
print()
print("=" * 60)
print("ALL TESTS PASSED")
